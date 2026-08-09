import base64
import csv
import hashlib
import hmac
import ipaddress
import json
import os
import socket
import subprocess
import sys
import time
from datetime import date
from io import StringIO
from urllib.parse import urlparse

import docker
import requests
from cryptography.fernet import Fernet
from django.conf import settings
from jsonschema import ValidationError, validate

from .models import ActorRun, Dataset, DatasetItem, Plan, Subscription, UsageEvent


def encryption_key() -> bytes:
    digest = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_secret(value: str) -> str:
    return Fernet(encryption_key()).encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    return Fernet(encryption_key()).decrypt(value.encode()).decode()


def assert_public_url(raw_url: str) -> None:
    parsed = urlparse(raw_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Only plain http(s) public URLs are allowed.")
    hostname = parsed.hostname.rstrip(".").lower()
    if hostname in {"localhost", "metadata.google.internal"} or hostname.endswith(
        ".local"
    ):
        raise ValueError("Local and cloud-metadata hosts are not allowed.")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(hostname, None)}
    except socket.gaierror as exc:
        raise ValueError("Host could not be resolved.") from exc
    for raw_address in addresses:
        address = ipaddress.ip_address(raw_address)
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
        ):
            raise ValueError(
                "Private, local, and reserved network targets are not allowed."
            )


def validate_actor_input(actor_version, actor_input: dict) -> None:  # type: ignore[no-untyped-def]
    try:
        validate(instance=actor_input, schema=actor_version.input_schema.schema)
    except ValidationError as exc:
        raise ValueError(f"Invalid actor input: {exc.message}") from exc
    urls = actor_input.get("urls", [])
    if isinstance(urls, list):
        if len(urls) > 100:
            raise ValueError("A run may contain at most 100 URLs.")
        for item in urls:
            if actor_version.actor.slug == "linkedin-profile-collector":
                parsed = urlparse(item)
                if (
                    parsed.scheme != "https"
                    or parsed.hostname not in {"linkedin.com", "www.linkedin.com"}
                    or not parsed.path.rstrip("/").startswith("/in/")
                ):
                    raise ValueError(
                        "LinkedIn Profile Collector accepts only explicit "
                        "https://www.linkedin.com/in/... profile URLs."
                    )
            assert_public_url(item)


def quota_check(organization) -> tuple[bool, str]:  # type: ignore[no-untyped-def]
    subscription = (
        Subscription.objects.filter(
            organization=organization, status=Subscription.Status.ACTIVE
        )
        .select_related("plan")
        .first()
    )
    plan = (
        subscription.plan if subscription else Plan.objects.filter(code="free").first()
    )
    if not plan:
        return False, "No active plan is available."
    month_start = date.today().replace(day=1)
    runs = UsageEvent.objects.filter(
        organization=organization,
        type=UsageEvent.Type.RUN,
        created_at__date__gte=month_start,
    ).count()
    maximum = int(plan.limits.get("runs_per_month", 0))
    return (runs < maximum, f"The {plan.name} plan run quota has been reached.")


def estimate_cost(actor_version) -> int:  # type: ignore[no-untyped-def]
    return max(
        1, int(float(actor_version.cpu_limit) * actor_version.timeout_seconds / 60)
    )


def redact(value):  # type: ignore[no-untyped-def]
    if isinstance(value, dict):
        return {
            key: (
                "[REDACTED]"
                if any(
                    term in key.lower()
                    for term in (
                        "secret",
                        "token",
                        "password",
                        "authorization",
                        "cookie",
                    )
                )
                else redact(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def write_dataset_from_jsonl(run: ActorRun) -> Dataset:
    dataset, _ = Dataset.objects.get_or_create(
        organization=run.organization,
        run=run,
        defaults={
            "name": f"{run.actor_version.actor.name} - {run.created_at:%Y-%m-%d %H:%M}"
        },
    )
    path = run.output_path
    if not os.path.exists(path):
        return dataset
    item_count = 0
    size_bytes = os.path.getsize(path)
    with open(path, encoding="utf-8") as stream:
        for index, line in enumerate(stream):
            if index >= run.actor_version.max_dataset_items:
                break
            try:
                DatasetItem.objects.get_or_create(
                    dataset=dataset,
                    item_index=index,
                    defaults={"data": json.loads(line)},
                )
                item_count += 1
            except json.JSONDecodeError:
                continue
    dataset.item_count = item_count
    dataset.size_bytes = size_bytes
    dataset.save(update_fields=["item_count", "size_bytes", "updated_at"])
    return dataset


class DockerActorRunner:
    """Creates a short-lived, unprivileged actor container with bounded resources."""

    def run(self, run: ActorRun, log) -> int:  # type: ignore[no-untyped-def]
        actor_version = run.actor_version
        image = actor_version.image
        client = docker.from_env()
        try:
            client.images.get(image)
        except docker.errors.ImageNotFound:
            actor_dir = os.path.join(
                settings.ACTOR_BUILD_ROOT, actor_version.actor.slug
            )
            log("info", "Building trusted actor image.")
            client.images.build(path=actor_dir, tag=image, rm=True)
        env = {
            "ACTOR_INPUT": json.dumps(redact(run.input)),
            "ACTOR_SECRET_HEADERS": json.dumps(run.input_secrets.get("headers", {})),
            "DATASET_PATH": run.output_path,
            "RUN_ID": str(run.id),
            "PYTHONUNBUFFERED": "1",
        }
        container = client.containers.run(
            image,
            detach=True,
            environment=env,
            user="10001:10001",
            read_only=True,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            mem_limit=f"{actor_version.memory_limit_mb}m",
            nano_cpus=int(float(actor_version.cpu_limit) * 1_000_000_000),
            pids_limit=256,
            network="noxus-scrape-cloud_default"
            if actor_version.network_egress_enabled
            else "none",
            volumes={settings.ACTOR_OUTPUT_VOLUME: {"bind": "/output", "mode": "rw"}},
            tmpfs={"/tmp": "rw,noexec,nosuid,size=64m"},
            labels={
                "com.noxus.run": str(run.id),
                "com.noxus.actor": actor_version.actor.slug,
            },
        )
        run.container_id = container.id
        run.save(update_fields=["container_id", "updated_at"])
        started = time.monotonic()
        try:
            result = container.wait(timeout=actor_version.timeout_seconds)
            for raw_line in container.logs(stdout=True, stderr=True, stream=True):
                log("info", raw_line.decode("utf-8", errors="replace").strip())
            return int(result.get("StatusCode", 1))
        except requests.exceptions.ReadTimeout:  # type: ignore[name-defined]
            container.kill()
            raise TimeoutError("Actor execution exceeded its configured timeout.")
        finally:
            run.duration_ms = int((time.monotonic() - started) * 1000)
            run.save(update_fields=["duration_ms", "updated_at"])
            container.remove(force=True)


class LocalActorRunner:
    """Development-only runner for machines where Docker Desktop is unavailable."""

    def run(self, run: ActorRun, log) -> int:  # type: ignore[no-untyped-def]
        actor_version = run.actor_version
        actor_dir = os.path.join(settings.ACTOR_BUILD_ROOT, actor_version.actor.slug)
        script = os.path.join(actor_dir, "src", "main.py")
        if not os.path.exists(script):
            raise FileNotFoundError(f"Actor entrypoint was not found: {script}")
        os.makedirs(os.path.dirname(run.output_path), exist_ok=True)
        environment = {
            **os.environ,
            "ACTOR_INPUT": json.dumps(redact(run.input)),
            "ACTOR_SECRET_HEADERS": json.dumps(run.input_secrets.get("headers", {})),
            "DATASET_PATH": run.output_path,
            "RUN_ID": str(run.id),
            "PYTHONUNBUFFERED": "1",
        }
        if actor_version.actor.slug in {
            "linkedin-profile-collector",
            "linkedin-jobs-search",
            "linkedin-people-search",
        }:
            environment["ACTOR_INTERACTIVE_LOGIN"] = "true"
            environment["ACTOR_BROWSER_PROFILE_DIR"] = os.path.join(
                settings.ACTOR_LOCAL_BROWSER_PROFILE_DIR, "linkedin"
            )
        process = subprocess.Popen(
            [sys.executable, script],
            cwd=actor_dir,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        run.container_id = f"local:{process.pid}"
        run.save(update_fields=["container_id", "updated_at"])
        started = time.monotonic()
        try:
            stdout, _ = process.communicate(timeout=actor_version.timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.communicate()
            raise TimeoutError(
                "Actor execution exceeded its configured timeout."
            ) from exc
        finally:
            run.duration_ms = int((time.monotonic() - started) * 1000)
            run.save(update_fields=["duration_ms", "updated_at"])
        for line in stdout.splitlines():
            log("info", line)
        return process.returncode


def actor_runner() -> DockerActorRunner | LocalActorRunner:
    if settings.ACTOR_RUNNER_MODE == "local":
        return LocalActorRunner()
    return DockerActorRunner()


def export_dataset_csv(dataset: Dataset) -> str:
    items = list(dataset.items.values_list("data", flat=True))
    headers = sorted({key for item in items if isinstance(item, dict) for key in item})
    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=headers)
    writer.writeheader()
    for item in items:
        writer.writerow(
            {
                key: json.dumps(value) if isinstance(value, (dict, list)) else value
                for key, value in item.items()
            }
        )
    return buffer.getvalue()


def sign_payload(secret: str, payload: dict) -> str:
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
