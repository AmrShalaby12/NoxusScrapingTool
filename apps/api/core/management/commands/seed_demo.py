import json
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.models import (
    Actor,
    ActorInputSchema,
    ActorVersion,
    Membership,
    Organization,
    Plan,
    Subscription,
    User,
)


class Command(BaseCommand):
    help = "Create the local administrator, demo workspace, plans, and approved reference Actors."

    @transaction.atomic
    def handle(self, *args, **options):  # type: ignore[no-untyped-def]
        plans = [
            (
                "free",
                "Free",
                0,
                {
                    "runs_per_month": 25,
                    "compute_seconds": 1800,
                    "storage_bytes": 1_000_000_000,
                },
            ),
            (
                "pro",
                "Pro",
                4900,
                {
                    "runs_per_month": 1000,
                    "compute_seconds": 36_000,
                    "storage_bytes": 50_000_000_000,
                },
            ),
            (
                "business",
                "Business",
                19900,
                {
                    "runs_per_month": 10_000,
                    "compute_seconds": 360_000,
                    "storage_bytes": 500_000_000_000,
                },
            ),
        ]
        for code, name, price, limits in plans:
            Plan.objects.update_or_create(
                code=code,
                defaults={
                    "name": name,
                    "price_cents": price,
                    "limits": limits,
                    "is_active": True,
                },
            )

        email = os.getenv("SEED_ADMIN_EMAIL", "admin@noxus.local")
        password = os.getenv("SEED_ADMIN_PASSWORD", "ChangeMe123!")
        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "username": email,
                "is_staff": True,
                "is_superuser": True,
                "is_platform_admin": True,
            },
        )
        if created:
            user.set_password(password)
            user.save()
        elif not user.is_platform_admin:
            user.is_platform_admin = True
            user.is_staff = True
            user.save(update_fields=["is_platform_admin", "is_staff"])

        organization, _ = Organization.objects.get_or_create(
            slug="noxus-demo", defaults={"name": "Noxus Demo Workspace"}
        )
        Membership.objects.update_or_create(
            organization=organization,
            user=user,
            defaults={"role": Membership.Role.OWNER},
        )
        Subscription.objects.get_or_create(
            organization=organization, defaults={"plan": Plan.objects.get(code="pro")}
        )

        # Store presentation for each reference Actor: categories, icon, accent.
        store_metadata = {
            "linkedin-jobs-search": {
                "categories": ["Jobs", "Lead generation"],
                "icon": "briefcase",
                "accent_color": "#0a66c2",
                "tags": ["linkedin", "jobs", "hiring", "search"],
            },
            "linkedin-people-search": {
                "categories": ["Jobs", "Lead generation", "Business data"],
                "icon": "users",
                "accent_color": "#0a66c2",
                "tags": ["linkedin", "talent", "developers", "recruiting"],
            },
            "linkedin-profile-collector": {
                "categories": ["Lead generation", "Business data"],
                "icon": "user-round",
                "accent_color": "#0a66c2",
                "tags": ["linkedin", "profile", "enrichment"],
            },
            "business-directory-collector": {
                "categories": ["Lead generation", "Business data"],
                "icon": "building-2",
                "accent_color": "#16a34a",
                "tags": ["directory", "companies", "leads"],
            },
            "website-metadata-collector": {
                "categories": ["SEO tools", "Developer tools"],
                "icon": "globe",
                "accent_color": "#f97316",
                "tags": ["seo", "metadata", "crawler"],
            },
            "http-json-collector": {
                "categories": ["Developer tools", "Automation"],
                "icon": "braces",
                "accent_color": "#8b5cf6",
                "tags": ["api", "json", "http"],
            },
        }

        actors_root = Path(settings.ACTOR_BUILD_ROOT)
        for slug, store in store_metadata.items():
            actor_dir = actors_root / slug
            manifest = json.loads(
                (actor_dir / "manifest.json").read_text(encoding="utf-8")
            )
            input_schema = json.loads(
                (actor_dir / "input_schema.json").read_text(encoding="utf-8")
            )
            actor, _ = Actor.objects.update_or_create(
                slug=slug,
                defaults={
                    "name": manifest["name"],
                    "description": manifest["description"],
                    "status": Actor.Status.PUBLISHED,
                    "visibility": Actor.Visibility.PUBLIC,
                    "namespace": "noxus",
                    "author_name": "Noxus",
                    "maintained_by_platform": True,
                    "pricing_model": Actor.Pricing.FREE,
                    "published_at": timezone.now(),
                    "categories": store["categories"],
                    "icon": store["icon"],
                    "accent_color": store["accent_color"],
                    "tags": store["tags"],
                },
            )
            version, _ = ActorVersion.objects.update_or_create(
                actor=actor,
                version=manifest["version"],
                defaults={
                    "image": f"noxus/{slug}:{manifest['version']}",
                    "manifest": manifest,
                    "readme": (actor_dir / "README.md").read_text(encoding="utf-8"),
                    "is_default": True,
                    "cpu_limit": "1.00",
                    "memory_limit_mb": 512,
                    "timeout_seconds": 300,
                    "max_dataset_items": 1000,
                    "network_egress_enabled": True,
                },
            )
            # Only the manifest's current version stays default when it changes.
            actor.versions.exclude(pk=version.pk).update(is_default=False)
            ActorInputSchema.objects.update_or_create(
                actor_version=version,
                defaults={"schema": input_schema, "ui_schema": {}},
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {email}, workspace {organization.slug}, plans, and 6 actors."
            )
        )
