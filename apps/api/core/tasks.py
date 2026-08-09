from datetime import datetime, timedelta

import httpx
from asgiref.sync import async_to_sync
from celery import shared_task
from channels.layers import get_channel_layer
from croniter import croniter
from django.db import transaction
from django.utils import timezone

from .models import ActorRun, RunLog, Schedule, UsageEvent, Webhook, WebhookDelivery
from .services import (
    actor_runner,
    decrypt_secret,
    sign_payload,
    write_dataset_from_jsonl,
)


def publish_run(run: ActorRun, event: str) -> None:
    layer = get_channel_layer()
    async_to_sync(layer.group_send)(
        f"run_{run.id}",
        {
            "type": "run.event",
            "event": event,
            "run_id": str(run.id),
            "status": run.status,
        },
    )


def append_log(run: ActorRun, level: str, message: str, context=None) -> RunLog:  # type: ignore[no-untyped-def]
    log = RunLog.objects.create(
        run=run,
        level=level,
        message=message[:10000],
        context=context or {},
        sequence=run.logs.count() + 1,
    )
    layer = get_channel_layer()
    async_to_sync(layer.group_send)(
        f"run_{run.id}",
        {
            "type": "run.log",
            "log": {
                "level": level,
                "message": log.message,
                "sequence": log.sequence,
                "created_at": log.created_at.isoformat(),
            },
        },
    )
    return log


def enqueue_retry(run: ActorRun) -> None:
    """Create a clean retry run using capped exponential backoff."""
    if run.attempt > run.max_retries:
        return
    retry = ActorRun.objects.create(
        organization=run.organization,
        actor_version=run.actor_version,
        created_by=run.created_by,
        input=run.input,
        input_secrets=run.input_secrets,
        priority=run.priority,
        attempt=run.attempt + 1,
        max_retries=run.max_retries,
        estimated_cost_cents=run.estimated_cost_cents,
    )
    delay = min(300, 15 * (2 ** (run.attempt - 1)))
    append_log(run, "warning", f"Retry {retry.attempt} queued after {delay} seconds.")
    execute_run.apply_async(
        args=[str(retry.id)],
        countdown=delay,
        queue="priority" if retry.priority <= 2 else "default",
    )


@shared_task(bind=True, autoretry_for=(), queue="default")
def execute_run(self, run_id: str) -> None:  # type: ignore[no-untyped-def]
    with transaction.atomic():
        run = (
            ActorRun.objects.select_for_update()
            .select_related("actor_version__actor", "organization")
            .get(id=run_id)
        )
        if run.abort_requested_at:
            run.status = ActorRun.Status.ABORTED
            run.finished_at = timezone.now()
            run.save(update_fields=["status", "finished_at", "updated_at"])
            append_log(run, "warning", "Run aborted before execution.")
            publish_run(run, "run.aborted")
            return
        if run.status != ActorRun.Status.QUEUED:
            return
        run.status = ActorRun.Status.RUNNING
        run.started_at = timezone.now()
        run.save(update_fields=["status", "started_at", "updated_at"])
    append_log(run, "info", "Actor run started.")
    publish_run(run, "run.started")
    try:
        status_code = actor_runner().run(
            run, lambda level, message: append_log(run, level, message)
        )
        run.refresh_from_db()
        if run.abort_requested_at:
            run.status = ActorRun.Status.ABORTED
            event = "run.aborted"
        elif status_code == 0:
            dataset = write_dataset_from_jsonl(run)
            run.status = ActorRun.Status.SUCCEEDED
            UsageEvent.objects.create(
                organization=run.organization,
                type=UsageEvent.Type.RUN,
                quantity=1,
                run=run,
            )
            UsageEvent.objects.create(
                organization=run.organization,
                type=UsageEvent.Type.COMPUTE,
                quantity=run.duration_ms / 1000,
                run=run,
            )
            UsageEvent.objects.create(
                organization=run.organization,
                type=UsageEvent.Type.DATASET,
                quantity=dataset.item_count,
                run=run,
            )
            dispatch_webhooks.delay(
                str(run.organization_id),
                "dataset.created",
                {"dataset_id": str(dataset.id), "run_id": str(run.id)},
            )
            event = "run.succeeded"
        else:
            run.status = ActorRun.Status.FAILED
            run.error_code = "actor_exit_nonzero"
            run.error_message = f"Actor container exited with status {status_code}."
            event = "run.failed"
        run.finished_at = timezone.now()
        run.save(
            update_fields=[
                "status",
                "error_code",
                "error_message",
                "finished_at",
                "updated_at",
            ]
        )
        append_log(
            run,
            "info" if run.status == ActorRun.Status.SUCCEEDED else "error",
            f"Actor run {run.status}.",
        )
        publish_run(run, event)
        dispatch_webhooks.delay(
            str(run.organization_id),
            event,
            {
                "run_id": str(run.id),
                "status": run.status,
                "dataset_id": str(run.dataset.id) if hasattr(run, "dataset") else None,
            },
        )
        if run.status == ActorRun.Status.FAILED:
            enqueue_retry(run)
    except TimeoutError as exc:
        run.status = ActorRun.Status.TIMED_OUT
        run.error_code = "timeout"
        run.error_message = str(exc)
        run.finished_at = timezone.now()
        run.save(
            update_fields=[
                "status",
                "error_code",
                "error_message",
                "finished_at",
                "updated_at",
            ]
        )
        append_log(run, "error", run.error_message)
        publish_run(run, "run.failed")
        dispatch_webhooks.delay(
            str(run.organization_id),
            "run.failed",
            {"run_id": str(run.id), "status": run.status},
        )
        enqueue_retry(run)
    except Exception as exc:
        run.status = ActorRun.Status.FAILED
        run.error_code = "runner_error"
        run.error_message = str(exc)[:1000]
        run.finished_at = timezone.now()
        run.save(
            update_fields=[
                "status",
                "error_code",
                "error_message",
                "finished_at",
                "updated_at",
            ]
        )
        append_log(run, "error", "The actor runner failed.", {"error": str(exc)[:500]})
        publish_run(run, "run.failed")
        dispatch_webhooks.delay(
            str(run.organization_id),
            "run.failed",
            {"run_id": str(run.id), "status": run.status},
        )
        enqueue_retry(run)


@shared_task(queue="priority")
def dispatch_webhooks(organization_id: str, event: str, payload: dict) -> None:
    # Python membership keeps local SQLite development compatible; PostgreSQL
    # deployments can optimize this through a JSONB/Gin index when volume warrants it.
    webhooks = [
        webhook
        for webhook in Webhook.objects.filter(
            organization_id=organization_id, enabled=True
        )
        if event in webhook.events
    ]
    for webhook in webhooks:
        delivery = WebhookDelivery.objects.create(
            webhook=webhook, event=event, payload=payload
        )
        deliver_webhook.delay(str(delivery.id))


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def deliver_webhook(self, delivery_id: str) -> None:  # type: ignore[no-untyped-def]
    delivery = WebhookDelivery.objects.select_related("webhook").get(id=delivery_id)
    webhook = delivery.webhook
    body = {
        "id": str(delivery.id),
        "event": delivery.event,
        "created_at": delivery.created_at.isoformat(),
        "data": delivery.payload,
    }
    signature = sign_payload(decrypt_secret(webhook.secret_ciphertext), body)
    try:
        response = httpx.post(
            webhook.url,
            json=body,
            headers={
                "X-Noxus-Signature": f"sha256={signature}",
                "X-Noxus-Event": delivery.event,
            },
            timeout=10,
            follow_redirects=False,
        )
        delivery.status_code = response.status_code
        delivery.response_body = response.text[:4000]
        if 200 <= response.status_code < 300:
            delivery.delivered_at = timezone.now()
            webhook.last_triggered_at = timezone.now()
            webhook.save(update_fields=["last_triggered_at", "updated_at"])
            delivery.save(
                update_fields=[
                    "status_code",
                    "response_body",
                    "delivered_at",
                    "updated_at",
                ]
            )
            return
        raise RuntimeError(f"Endpoint returned {response.status_code}")
    except Exception as exc:
        delivery.attempt += 1
        delivery.error = str(exc)[:1000]
        delivery.next_attempt_at = timezone.now() + timedelta(
            seconds=min(300, 30 * (2 ** (delivery.attempt - 1)))
        )
        delivery.save(
            update_fields=["attempt", "error", "next_attempt_at", "updated_at"]
        )
        if self.request.retries < self.max_retries:
            raise self.retry(
                exc=exc, countdown=min(300, 30 * (2**self.request.retries))
            )


@shared_task
def enqueue_due_schedules() -> None:
    now = timezone.now()
    for schedule in Schedule.objects.select_related(
        "actor_version", "organization", "created_by"
    ).filter(enabled=True, next_run_at__lte=now):
        run = ActorRun.objects.create(
            organization=schedule.organization,
            actor_version=schedule.actor_version,
            created_by=schedule.created_by,
            input=schedule.input,
            priority=5,
        )
        execute_run.delay(str(run.id))
        if schedule.cron_expression:
            schedule.next_run_at = croniter(schedule.cron_expression, now).get_next(
                datetime
            )
        else:
            schedule.enabled = False
        schedule.save(update_fields=["next_run_at", "enabled", "updated_at"])
