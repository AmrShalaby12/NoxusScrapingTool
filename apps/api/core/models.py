import hashlib
import secrets
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


def default_subscription_period_end():  # type: ignore[no-untyped-def]
    return timezone.now() + timedelta(days=30)


class UUIDModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class User(AbstractUser, UUIDModel):
    email = models.EmailField(unique=True)
    locale = models.CharField(max_length=10, default="en")
    timezone = models.CharField(max_length=64, default="UTC")
    is_platform_admin = models.BooleanField(default=False)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def save(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        if not self.username:
            self.username = self.email
        return super().save(*args, **kwargs)


class Organization(UUIDModel):
    name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    settings = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self) -> str:
        return self.name


class OrganizationScopedModel(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)

    class Meta:
        abstract = True


class Membership(UUIDModel):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMIN = "admin", "Admin"
        DEVELOPER = "developer", "Developer"
        VIEWER = "viewer", "Viewer"

    organization = models.ForeignKey(
        Organization, related_name="memberships", on_delete=models.CASCADE
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="memberships", on_delete=models.CASCADE
    )
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.VIEWER)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "user"], name="unique_membership"
            )
        ]


class APIKey(OrganizationScopedModel):
    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=16, db_index=True)
    key_hash = models.CharField(max_length=128, unique=True)
    scopes = models.JSONField(default=list)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    @classmethod
    def issue(
        cls,
        organization: Organization,
        user: User,
        name: str,
        scopes: list[str],
        expires_at=None,
    ):  # type: ignore[no-untyped-def]
        raw = f"nox_{secrets.token_urlsafe(32)}"
        return cls.objects.create(
            organization=organization,
            created_by=user,
            name=name,
            prefix=raw[:12],
            key_hash=hashlib.sha256(raw.encode()).hexdigest(),
            scopes=scopes,
            expires_at=expires_at,
        ), raw

    @property
    def active(self) -> bool:
        return not self.revoked_at and (
            not self.expires_at or self.expires_at > timezone.now()
        )


class Actor(UUIDModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        DEPRECATED = "deprecated", "Deprecated"
        DISABLED = "disabled", "Disabled"

    class Visibility(models.TextChoices):
        PRIVATE = "private", "Private"
        ORGANIZATION = "organization", "Organization"
        PUBLIC = "public", "Public"

    class Pricing(models.TextChoices):
        FREE = "free", "Free"
        PER_RESULT = "pay_per_result", "Pay per result"
        PER_RUN = "pay_per_run", "Pay per run"
        MONTHLY = "monthly", "Monthly rental"

    organization = models.ForeignKey(
        Organization,
        null=True,
        blank=True,
        related_name="actors",
        on_delete=models.CASCADE,
    )
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=140)
    description = models.TextField()
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.DRAFT
    )
    visibility = models.CharField(
        max_length=16, choices=Visibility.choices, default=Visibility.PRIVATE
    )
    tags = models.JSONField(default=list, blank=True)
    icon = models.CharField(max_length=64, default="workflow")

    # Store presentation and publisher identity.
    namespace = models.SlugField(max_length=80, default="noxus")
    author_name = models.CharField(max_length=120, default="Noxus")
    categories = models.JSONField(default=list, blank=True)
    accent_color = models.CharField(max_length=9, default="#2f6df6")
    pricing_model = models.CharField(
        max_length=20, choices=Pricing.choices, default=Pricing.FREE
    )
    price_cents_per_1k = models.PositiveIntegerField(default=0)
    maintained_by_platform = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.namespace}/{self.slug}"

    @property
    def store_handle(self) -> str:
        return f"{self.namespace}/{self.slug}"


class ActorReview(UUIDModel):
    """A rating left by one member of an organization that has used the Actor."""

    actor = models.ForeignKey(Actor, related_name="reviews", on_delete=models.CASCADE)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True, max_length=2000)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "user"], name="unique_actor_review_per_user"
            )
        ]


class ActorVersion(UUIDModel):
    actor = models.ForeignKey(Actor, related_name="versions", on_delete=models.CASCADE)
    version = models.CharField(max_length=32)
    image = models.CharField(max_length=255)
    manifest = models.JSONField(default=dict)
    readme = models.TextField(blank=True)
    is_default = models.BooleanField(default=False)
    cpu_limit = models.DecimalField(max_digits=4, decimal_places=2, default=1)
    memory_limit_mb = models.PositiveIntegerField(default=512)
    timeout_seconds = models.PositiveIntegerField(default=300)
    max_dataset_items = models.PositiveIntegerField(default=1000)
    network_egress_enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "version"], name="unique_actor_version"
            )
        ]
        ordering = ["-created_at"]


class ActorInputSchema(UUIDModel):
    actor_version = models.OneToOneField(
        ActorVersion, related_name="input_schema", on_delete=models.CASCADE
    )
    schema = models.JSONField(default=dict)
    ui_schema = models.JSONField(default=dict, blank=True)


class ActorEnvironmentVariable(UUIDModel):
    actor_version = models.ForeignKey(
        ActorVersion, related_name="environment_variables", on_delete=models.CASCADE
    )
    name = models.CharField(max_length=100)
    is_secret = models.BooleanField(default=True)
    required = models.BooleanField(default=False)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["actor_version", "name"],
                name="unique_actor_environment_variable",
            )
        ]


class Dataset(OrganizationScopedModel):
    name = models.CharField(max_length=160)
    run = models.OneToOneField(
        "ActorRun",
        null=True,
        blank=True,
        related_name="dataset",
        on_delete=models.SET_NULL,
    )
    item_count = models.PositiveIntegerField(default=0)
    size_bytes = models.BigIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class DatasetItem(UUIDModel):
    dataset = models.ForeignKey(Dataset, related_name="items", on_delete=models.CASCADE)
    item_index = models.PositiveIntegerField()
    data = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["dataset", "item_index"], name="unique_dataset_item_index"
            )
        ]
        ordering = ["item_index"]


class ActorRun(OrganizationScopedModel):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        ABORTED = "aborted", "Aborted"
        TIMED_OUT = "timed_out", "Timed out"
        QUOTA_EXCEEDED = "quota_exceeded", "Quota exceeded"

    actor_version = models.ForeignKey(
        ActorVersion, related_name="runs", on_delete=models.PROTECT
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.QUEUED, db_index=True
    )
    input = models.JSONField(default=dict)
    input_secrets = models.JSONField(default=dict, blank=True)
    idempotency_key = models.CharField(max_length=255, null=True, blank=True)
    priority = models.PositiveSmallIntegerField(
        default=5, validators=[MinValueValidator(0), MaxValueValidator(10)]
    )
    attempt = models.PositiveIntegerField(default=1)
    max_retries = models.PositiveIntegerField(default=2)
    estimated_cost_cents = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.PositiveBigIntegerField(default=0)
    cpu_seconds = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    memory_gb_seconds = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    error_code = models.CharField(max_length=80, blank=True)
    error_message = models.TextField(blank=True)
    container_id = models.CharField(max_length=128, blank=True)
    abort_requested_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "idempotency_key"],
                condition=models.Q(idempotency_key__isnull=False),
                name="unique_org_idempotency_key",
            )
        ]

    @property
    def output_path(self) -> str:
        return str(Path(settings.ACTOR_OUTPUT_DIR) / f"{self.id}.jsonl")


class BrowserCapture(UUIDModel):
    """One-time capability for a user-mediated browser collection.

    A run holds many captures so a refresh queue can step through contacts one
    at a time while still belonging to a single run and dataset.
    """

    class Kind(models.TextChoices):
        PROFILE = "profile", "Profile"
        JOBS = "jobs", "Job search results"
        PEOPLE = "people", "People search results"

    run = models.ForeignKey(
        ActorRun, related_name="browser_captures", on_delete=models.CASCADE
    )
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.PROFILE)
    target_url = models.URLField(max_length=2000, blank=True)
    max_items = models.PositiveIntegerField(default=1)
    # Set when the capture is one step of a refresh queue rather than a one-off.
    task = models.OneToOneField(
        "RefreshTask",
        null=True,
        blank=True,
        related_name="capture",
        on_delete=models.CASCADE,
    )
    token_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    completed_at = models.DateTimeField(null=True, blank=True)


class ContactList(OrganizationScopedModel):
    """An imported set of people whose public data is kept up to date.

    The legal basis is required rather than optional: holding a list of real
    people is the part of this feature that carries obligations, so the record
    of why it may be held lives with the list itself.
    """

    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    legal_basis = models.TextField(
        max_length=1000,
        help_text="Why this organization may hold and refresh these records.",
    )
    retention_days = models.PositiveIntegerField(
        default=365, help_text="0 keeps records until they are erased by hand."
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.name


class Contact(UUIDModel):
    """One person in a list, with the snapshot Noxus currently believes."""

    class State(models.TextChoices):
        NEVER_REFRESHED = "never_refreshed", "Never refreshed"
        FRESH = "fresh", "Fresh"
        STALE = "stale", "Stale"
        UNREACHABLE = "unreachable", "Unreachable"
        ERASED = "erased", "Erased"

    contact_list = models.ForeignKey(
        ContactList, related_name="contacts", on_delete=models.CASCADE
    )
    profile_url = models.URLField(max_length=500)
    # Normalized `/in/<slug>` handle; the deduplication key within a list.
    profile_key = models.CharField(max_length=200, db_index=True)
    external_id = models.CharField(max_length=120, blank=True, db_index=True)
    data = models.JSONField(default=dict, blank=True)
    state = models.CharField(
        max_length=20, choices=State.choices, default=State.NEVER_REFRESHED
    )
    revision = models.PositiveIntegerField(default=0)
    quality_score = models.PositiveSmallIntegerField(default=0)
    last_refreshed_at = models.DateTimeField(null=True, blank=True)
    last_changed_at = models.DateTimeField(null=True, blank=True)
    erased_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["profile_key"]
        constraints = [
            models.UniqueConstraint(
                fields=["contact_list", "profile_key"], name="unique_contact_per_list"
            )
        ]
        indexes = [
            models.Index(fields=["contact_list", "last_refreshed_at"]),
            models.Index(fields=["contact_list", "state"]),
        ]

    def __str__(self) -> str:
        return self.profile_key


class RefreshRun(OrganizationScopedModel):
    """One pass over part of a list, worked through the operator's browser.

    Progress lives in `cursor` and in per-task rows, so closing the tab and
    coming back tomorrow resumes exactly where it stopped.
    """

    class Status(models.TextChoices):
        READY = "ready", "Ready"
        RUNNING = "running", "Running"
        PAUSED = "paused", "Paused"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class MergePolicy(models.TextChoices):
        NEWEST_WINS = "newest_wins", "Newest value wins"
        FILL_EMPTY_ONLY = "fill_empty_only", "Only fill missing fields"
        MANUAL_REVIEW = "manual_review", "Record changes for manual review"

    contact_list = models.ForeignKey(
        ContactList, related_name="refresh_runs", on_delete=models.CASCADE
    )
    actor_run = models.ForeignKey(
        ActorRun, null=True, blank=True, related_name="refresh_runs",
        on_delete=models.SET_NULL,
    )
    name = models.CharField(max_length=160)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.READY, db_index=True
    )
    merge_policy = models.CharField(
        max_length=20, choices=MergePolicy.choices, default=MergePolicy.NEWEST_WINS
    )
    # Pacing is a courtesy to the source, not a way around anything: the
    # operator is present for every profile and the queue simply waits.
    min_seconds_between_profiles = models.PositiveIntegerField(default=20)
    daily_limit = models.PositiveIntegerField(default=200)
    cursor = models.PositiveIntegerField(default=0)
    total_tasks = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    unchanged_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    paused_reason = models.CharField(max_length=255, blank=True)
    last_task_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )

    class Meta:
        ordering = ["-created_at"]

    @property
    def completed_tasks(self) -> int:
        return (
            self.updated_count
            + self.unchanged_count
            + self.skipped_count
            + self.failed_count
        )


class RefreshTask(UUIDModel):
    """One contact's place in the queue."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In progress"
        UPDATED = "updated", "Updated"
        UNCHANGED = "unchanged", "Unchanged"
        SKIPPED = "skipped", "Skipped"
        ACCESS_LIMITED = "access_limited", "Access limited"
        FAILED = "failed", "Failed"

    run = models.ForeignKey(RefreshRun, related_name="tasks", on_delete=models.CASCADE)
    contact = models.ForeignKey(
        Contact, related_name="refresh_tasks", on_delete=models.CASCADE
    )
    position = models.PositiveIntegerField()
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    attempts = models.PositiveIntegerField(default=0)
    detail = models.CharField(max_length=500, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["run", "position"], name="unique_refresh_task_position"
            ),
            models.UniqueConstraint(
                fields=["run", "contact"], name="unique_refresh_task_contact"
            ),
        ]


class ContactChange(UUIDModel):
    """Audit row for one field that the refresh saw change on one contact."""

    contact = models.ForeignKey(
        Contact, related_name="changes", on_delete=models.CASCADE
    )
    run = models.ForeignKey(
        RefreshRun, null=True, blank=True, related_name="changes",
        on_delete=models.SET_NULL,
    )
    field = models.CharField(max_length=120)
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    applied = models.BooleanField(default=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["run", "applied"])]


class RunLog(UUIDModel):
    class Level(models.TextChoices):
        DEBUG = "debug", "Debug"
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        ERROR = "error", "Error"

    run = models.ForeignKey(ActorRun, related_name="logs", on_delete=models.CASCADE)
    level = models.CharField(max_length=12, choices=Level.choices, default=Level.INFO)
    message = models.TextField()
    context = models.JSONField(default=dict, blank=True)
    sequence = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sequence", "created_at"]


class KeyValueStore(OrganizationScopedModel):
    name = models.CharField(max_length=160)
    run = models.ForeignKey(ActorRun, null=True, blank=True, on_delete=models.SET_NULL)


class KeyValueRecord(UUIDModel):
    store = models.ForeignKey(
        KeyValueStore, related_name="records", on_delete=models.CASCADE
    )
    key = models.CharField(max_length=255)
    value = models.JSONField(default=dict)
    content_type = models.CharField(max_length=100, default="application/json")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["store", "key"], name="unique_store_key")
        ]


class StorageFile(OrganizationScopedModel):
    key = models.CharField(max_length=512, unique=True)
    filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size_bytes = models.BigIntegerField(default=0)
    checksum = models.CharField(max_length=128, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    expires_at = models.DateTimeField(null=True, blank=True)


class Schedule(OrganizationScopedModel):
    actor_version = models.ForeignKey(ActorVersion, on_delete=models.PROTECT)
    name = models.CharField(max_length=160)
    input = models.JSONField(default=dict)
    cron_expression = models.CharField(max_length=100, blank=True)
    run_at = models.DateTimeField(null=True, blank=True)
    timezone = models.CharField(max_length=64, default="UTC")
    enabled = models.BooleanField(default=True)
    next_run_at = models.DateTimeField(null=True, blank=True)
    failure_alert = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )


class Webhook(OrganizationScopedModel):
    name = models.CharField(max_length=160)
    url = models.URLField()
    events = models.JSONField(default=list)
    secret_ciphertext = models.TextField()
    enabled = models.BooleanField(default=True)
    last_triggered_at = models.DateTimeField(null=True, blank=True)


class WebhookDelivery(UUIDModel):
    webhook = models.ForeignKey(
        Webhook, related_name="deliveries", on_delete=models.CASCADE
    )
    event = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    attempt = models.PositiveIntegerField(default=1)
    status_code = models.PositiveIntegerField(null=True, blank=True)
    response_body = models.TextField(blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class UsageEvent(OrganizationScopedModel):
    class Type(models.TextChoices):
        RUN = "actor_run", "Actor run"
        COMPUTE = "compute_seconds", "Compute seconds"
        MEMORY = "memory_gb_seconds", "Memory GB seconds"
        DATASET = "dataset_records", "Dataset records"
        STORAGE = "storage_bytes", "Storage bytes"
        PROXY = "proxy_bytes", "Proxy bytes"

    type = models.CharField(max_length=32, choices=Type.choices)
    quantity = models.DecimalField(max_digits=18, decimal_places=3)
    run = models.ForeignKey(ActorRun, null=True, blank=True, on_delete=models.SET_NULL)
    metadata = models.JSONField(default=dict, blank=True)


class UsageAggregate(OrganizationScopedModel):
    period_start = models.DateField()
    period_end = models.DateField()
    metrics = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "period_start", "period_end"],
                name="unique_usage_period",
            )
        ]


class Plan(UUIDModel):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=80)
    price_cents = models.PositiveIntegerField(default=0)
    limits = models.JSONField(default=dict)
    is_active = models.BooleanField(default=True)


class Subscription(OrganizationScopedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PAST_DUE = "past_due", "Past due"
        CANCELED = "canceled", "Canceled"

    plan = models.ForeignKey(Plan, on_delete=models.PROTECT)
    provider = models.CharField(max_length=32, default="mock")
    provider_subscription_id = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.ACTIVE
    )
    current_period_start = models.DateTimeField(default=timezone.now)
    current_period_end = models.DateTimeField(default=default_subscription_period_end)


class AuditLog(OrganizationScopedModel):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    action = models.CharField(max_length=128)
    target_type = models.CharField(max_length=64, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
