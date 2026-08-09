from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import (
    APIKey,
    Actor,
    ActorInputSchema,
    ActorReview,
    ActorRun,
    ActorVersion,
    AuditLog,
    Contact,
    ContactChange,
    ContactList,
    Dataset,
    DatasetItem,
    Membership,
    Organization,
    Plan,
    RefreshRun,
    RefreshTask,
    Schedule,
    Subscription,
    UsageAggregate,
    Webhook,
    WebhookDelivery,
)
from .services import encrypt_secret, validate_actor_input

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "locale",
            "timezone",
            "is_platform_admin",
            "date_joined",
        )
        read_only_fields = ("id", "is_platform_admin", "date_joined")


class RegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=12)
    organization_name = serializers.CharField(
        write_only=True, min_length=2, max_length=120
    )

    class Meta:
        model = User
        fields = ("email", "password", "first_name", "last_name", "organization_name")

    def create(self, validated_data):  # type: ignore[no-untyped-def]
        organization_name = validated_data.pop("organization_name")
        user = User.objects.create_user(
            username=validated_data["email"], **validated_data
        )
        return user, organization_name


class OrganizationSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        fields = ("id", "name", "slug", "settings", "is_active", "role", "created_at")
        read_only_fields = ("id", "is_active", "role", "created_at")

    def get_role(self, instance):  # type: ignore[no-untyped-def]
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        membership = instance.memberships.filter(user=request.user).first()
        return (
            membership.role
            if membership
            else ("platform_admin" if request.user.is_platform_admin else None)
        )


class MembershipSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    user_id = serializers.UUIDField(write_only=True, required=False)
    email = serializers.EmailField(write_only=True, required=False)

    class Meta:
        model = Membership
        fields = ("id", "user", "user_id", "email", "role", "created_at")
        read_only_fields = ("id", "user", "created_at")

    def validate(self, attrs):  # type: ignore[no-untyped-def]
        if not attrs.get("user_id") and not attrs.get("email"):
            raise serializers.ValidationError("Provide user_id or email.")
        return attrs


class APIKeySerializer(serializers.ModelSerializer):
    raw_key = serializers.CharField(read_only=True)
    active = serializers.BooleanField(read_only=True)

    class Meta:
        model = APIKey
        fields = (
            "id",
            "name",
            "prefix",
            "scopes",
            "expires_at",
            "last_used_at",
            "revoked_at",
            "active",
            "raw_key",
            "created_at",
        )
        read_only_fields = (
            "id",
            "prefix",
            "last_used_at",
            "revoked_at",
            "active",
            "raw_key",
            "created_at",
        )


class ActorInputSchemaSerializer(serializers.ModelSerializer):
    class Meta:
        model = ActorInputSchema
        fields = ("schema", "ui_schema")


class ActorVersionSerializer(serializers.ModelSerializer):
    input_schema = ActorInputSchemaSerializer(read_only=True)

    class Meta:
        model = ActorVersion
        fields = (
            "id",
            "version",
            "manifest",
            "readme",
            "is_default",
            "cpu_limit",
            "memory_limit_mb",
            "timeout_seconds",
            "max_dataset_items",
            "network_egress_enabled",
            "input_schema",
            "created_at",
        )
        read_only_fields = ("id", "created_at")


class ActorSerializer(serializers.ModelSerializer):
    versions = ActorVersionSerializer(many=True, read_only=True)
    store_handle = serializers.CharField(read_only=True)

    class Meta:
        model = Actor
        fields = (
            "id",
            "slug",
            "name",
            "description",
            "status",
            "visibility",
            "tags",
            "icon",
            "namespace",
            "author_name",
            "store_handle",
            "categories",
            "accent_color",
            "pricing_model",
            "price_cents_per_1k",
            "maintained_by_platform",
            "published_at",
            "versions",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class StoreActorSerializer(serializers.ModelSerializer):
    """The compact card shown in the Store grid, with usage stats folded in."""

    store_handle = serializers.CharField(read_only=True)
    total_runs = serializers.IntegerField(read_only=True)
    monthly_users = serializers.IntegerField(read_only=True)
    recent_runs = serializers.IntegerField(read_only=True)
    rating_count = serializers.IntegerField(read_only=True)
    rating_average = serializers.SerializerMethodField()
    requires_interactive_signin = serializers.SerializerMethodField()

    class Meta:
        model = Actor
        fields = (
            "id",
            "slug",
            "name",
            "description",
            "tags",
            "icon",
            "namespace",
            "author_name",
            "store_handle",
            "categories",
            "accent_color",
            "pricing_model",
            "price_cents_per_1k",
            "maintained_by_platform",
            "published_at",
            "total_runs",
            "monthly_users",
            "recent_runs",
            "rating_average",
            "rating_count",
            "requires_interactive_signin",
        )

    def get_rating_average(self, instance) -> float | None:  # type: ignore[no-untyped-def]
        value = getattr(instance, "rating_average", None)
        return round(float(value), 1) if value is not None else None

    def get_requires_interactive_signin(self, instance) -> bool:  # type: ignore[no-untyped-def]
        version = next(
            (item for item in instance.versions.all() if item.is_default),
            None,
        ) or next(iter(instance.versions.all()), None)
        return bool(
            version and version.manifest.get("requires_interactive_signin", False)
        )


class ActorReviewSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="user.email", read_only=True, default="")

    class Meta:
        model = ActorReview
        fields = ("id", "rating", "comment", "author", "created_at")
        read_only_fields = ("id", "author", "created_at")

    def validate_rating(self, value: int) -> int:
        if not 1 <= value <= 5:
            raise serializers.ValidationError("Rating must be between 1 and 5.")
        return value


class RunLogSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    level = serializers.CharField(read_only=True)
    message = serializers.CharField(read_only=True)
    context = serializers.JSONField(read_only=True)
    sequence = serializers.IntegerField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class ActorRunSerializer(serializers.ModelSerializer):
    actor_slug = serializers.CharField(
        source="actor_version.actor.slug", read_only=True
    )
    actor_name = serializers.CharField(
        source="actor_version.actor.name", read_only=True
    )
    actor_version = ActorVersionSerializer(read_only=True)
    logs = RunLogSerializer(many=True, read_only=True)
    dataset_id = serializers.UUIDField(
        source="dataset.id", read_only=True, allow_null=True
    )

    class Meta:
        model = ActorRun
        fields = (
            "id",
            "actor_slug",
            "actor_name",
            "actor_version",
            "status",
            "input",
            "idempotency_key",
            "priority",
            "attempt",
            "max_retries",
            "estimated_cost_cents",
            "started_at",
            "finished_at",
            "duration_ms",
            "cpu_seconds",
            "memory_gb_seconds",
            "error_code",
            "error_message",
            "abort_requested_at",
            "dataset_id",
            "logs",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class CreateRunSerializer(serializers.Serializer):
    version = serializers.CharField(required=False)
    input = serializers.JSONField()
    priority = serializers.IntegerField(min_value=0, max_value=10, default=5)
    max_retries = serializers.IntegerField(min_value=0, max_value=3, default=2)
    secrets = serializers.JSONField(required=False, default=dict, write_only=True)

    def validate(self, attrs):  # type: ignore[no-untyped-def]
        actor = self.context["actor"]
        version = attrs.get("version")
        version_obj = (
            actor.versions.filter(version=version).first()
            if version
            else actor.versions.filter(is_default=True).first()
        )
        version_obj = version_obj or actor.versions.order_by("-created_at").first()
        if not version_obj:
            raise serializers.ValidationError("This actor has no runnable version.")
        try:
            validate_actor_input(version_obj, attrs["input"])
        except ValueError as exc:
            raise serializers.ValidationError({"input": str(exc)}) from exc
        attrs["actor_version"] = version_obj
        return attrs


class ContactListSerializer(serializers.ModelSerializer):
    contact_count = serializers.IntegerField(read_only=True)
    stale_count = serializers.IntegerField(read_only=True)
    never_refreshed_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ContactList
        fields = (
            "id",
            "name",
            "description",
            "legal_basis",
            "retention_days",
            "contact_count",
            "stale_count",
            "never_refreshed_count",
            "created_at",
        )
        read_only_fields = ("id", "created_at")

    def validate_legal_basis(self, value: str) -> str:
        if len(value.strip()) < 10:
            raise serializers.ValidationError(
                "State why this organization may hold and refresh these records."
            )
        return value.strip()


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = Contact
        fields = (
            "id",
            "profile_url",
            "profile_key",
            "external_id",
            "data",
            "state",
            "revision",
            "quality_score",
            "last_refreshed_at",
            "last_changed_at",
            "erased_at",
        )
        read_only_fields = fields


class ContactImportSerializer(serializers.Serializer):
    """One chunk of an import; large lists are sent as repeated chunks."""

    records = serializers.ListField(
        child=serializers.DictField(), allow_empty=False, max_length=5000
    )


class ContactChangeSerializer(serializers.ModelSerializer):
    contact_id = serializers.UUIDField(source="contact.id", read_only=True)
    profile_key = serializers.CharField(source="contact.profile_key", read_only=True)
    reviewer = serializers.CharField(
        source="reviewed_by.email", read_only=True, default=""
    )

    class Meta:
        model = ContactChange
        fields = (
            "id",
            "contact_id",
            "profile_key",
            "field",
            "old_value",
            "new_value",
            "applied",
            "reviewer",
            "reviewed_at",
            "created_at",
        )
        read_only_fields = fields


class RefreshRunSerializer(serializers.ModelSerializer):
    contact_list_id = serializers.UUIDField(write_only=True)
    contact_list_name = serializers.CharField(
        source="contact_list.name", read_only=True
    )
    completed_tasks = serializers.IntegerField(read_only=True)
    max_tasks = serializers.IntegerField(
        write_only=True, required=False, min_value=1, max_value=50_000, default=500
    )
    only_stale_days = serializers.IntegerField(
        write_only=True, required=False, min_value=0, max_value=3650, allow_null=True
    )

    class Meta:
        model = RefreshRun
        fields = (
            "id",
            "name",
            "contact_list_id",
            "contact_list_name",
            "status",
            "merge_policy",
            "min_seconds_between_profiles",
            "daily_limit",
            "cursor",
            "total_tasks",
            "completed_tasks",
            "updated_count",
            "unchanged_count",
            "skipped_count",
            "failed_count",
            "paused_reason",
            "last_task_at",
            "started_at",
            "finished_at",
            "max_tasks",
            "only_stale_days",
            "created_at",
        )
        read_only_fields = (
            "id",
            "status",
            "cursor",
            "total_tasks",
            "completed_tasks",
            "updated_count",
            "unchanged_count",
            "skipped_count",
            "failed_count",
            "paused_reason",
            "last_task_at",
            "started_at",
            "finished_at",
            "created_at",
        )

    def validate_min_seconds_between_profiles(self, value: int) -> int:
        if value < 5:
            raise serializers.ValidationError(
                "Leave at least 5 seconds between profiles."
            )
        return value


class RefreshTaskSerializer(serializers.ModelSerializer):
    contact = ContactSerializer(read_only=True)

    class Meta:
        model = RefreshTask
        fields = (
            "id",
            "position",
            "status",
            "attempts",
            "detail",
            "contact",
            "started_at",
            "finished_at",
        )
        read_only_fields = fields


class DatasetItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = DatasetItem
        fields = ("id", "item_index", "data", "created_at")


class DatasetSerializer(serializers.ModelSerializer):
    run_id = serializers.UUIDField(source="run.id", read_only=True, allow_null=True)

    class Meta:
        model = Dataset
        fields = (
            "id",
            "name",
            "run_id",
            "item_count",
            "size_bytes",
            "expires_at",
            "created_at",
        )


class ScheduleSerializer(serializers.ModelSerializer):
    actor_version_id = serializers.UUIDField(write_only=True)

    class Meta:
        model = Schedule
        fields = (
            "id",
            "name",
            "actor_version_id",
            "input",
            "cron_expression",
            "run_at",
            "timezone",
            "enabled",
            "next_run_at",
            "failure_alert",
            "created_at",
        )
        read_only_fields = ("id", "next_run_at", "created_at")


class WebhookSerializer(serializers.ModelSerializer):
    secret = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = Webhook
        fields = (
            "id",
            "name",
            "url",
            "events",
            "secret",
            "enabled",
            "last_triggered_at",
            "created_at",
        )
        read_only_fields = ("id", "last_triggered_at", "created_at")

    def create(self, validated_data):  # type: ignore[no-untyped-def]
        secret = validated_data.pop("secret", None)
        if not secret:
            raise serializers.ValidationError(
                {"secret": "A signing secret is required."}
            )
        validated_data["secret_ciphertext"] = encrypt_secret(secret)
        return super().create(validated_data)

    def update(self, instance, validated_data):  # type: ignore[no-untyped-def]
        secret = validated_data.pop("secret", None)
        if secret:
            instance.secret_ciphertext = encrypt_secret(secret)
        return super().update(instance, validated_data)


class WebhookDeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = WebhookDelivery
        fields = (
            "id",
            "event",
            "payload",
            "attempt",
            "status_code",
            "response_body",
            "delivered_at",
            "next_attempt_at",
            "error",
            "created_at",
        )


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ("id", "code", "name", "price_cents", "limits", "is_active")


class SubscriptionSerializer(serializers.ModelSerializer):
    plan = PlanSerializer(read_only=True)
    plan_code = serializers.SlugField(write_only=True, required=False)

    class Meta:
        model = Subscription
        fields = (
            "id",
            "plan",
            "plan_code",
            "provider",
            "status",
            "current_period_start",
            "current_period_end",
        )
        read_only_fields = (
            "id",
            "provider",
            "status",
            "current_period_start",
            "current_period_end",
        )


class UsageAggregateSerializer(serializers.ModelSerializer):
    class Meta:
        model = UsageAggregate
        fields = ("period_start", "period_end", "metrics", "created_at")


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = (
            "id",
            "action",
            "target_type",
            "target_id",
            "metadata",
            "ip_address",
            "created_at",
        )
