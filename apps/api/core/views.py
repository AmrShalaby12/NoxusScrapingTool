import hashlib
import hmac
import json
import secrets
from datetime import date, timedelta
from io import BytesIO
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.conf import settings
from django.db.models import (
    Avg,
    Count,
    FloatField,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Sum,
)
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
from drf_spectacular.utils import extend_schema
from openpyxl import Workbook
from rest_framework import generics, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from .enrichment import apply_capture
from .linkedin import (
    BROWSER_CAPTURE_SLUGS,
    CAPTURE_KIND_BY_SLUG,
    summarize,
    target_url_for,
)
from .models import (
    APIKey,
    Actor,
    ActorReview,
    ActorRun,
    ActorVersion,
    BrowserCapture,
    Contact,
    Dataset,
    DatasetItem,
    Membership,
    Organization,
    Plan,
    RefreshRun,
    RefreshTask,
    Schedule,
    Subscription,
    UsageEvent,
    Webhook,
    WebhookDelivery,
)
from .permissions import (
    HasAdminAccess,
    HasDeveloperAccess,
    HasOrganizationAccess,
    membership_for,
)
from .serializers import (
    APIKeySerializer,
    ActorReviewSerializer,
    ActorRunSerializer,
    ActorSerializer,
    ActorVersionSerializer,
    CreateRunSerializer,
    DatasetItemSerializer,
    DatasetSerializer,
    MembershipSerializer,
    OrganizationSerializer,
    PlanSerializer,
    RegistrationSerializer,
    ScheduleSerializer,
    StoreActorSerializer,
    SubscriptionSerializer,
    UserSerializer,
    WebhookDeliverySerializer,
    WebhookSerializer,
)
from .services import (
    estimate_cost,
    export_dataset_csv,
    quota_check,
    validate_actor_input,
)
from .tasks import (
    append_log,
    deliver_webhook,
    dispatch_webhooks,
    execute_run,
    publish_run,
)

User = get_user_model()


def organization_for(request):  # type: ignore[no-untyped-def]
    return request.organization


def actor_queryset_for(request):  # type: ignore[no-untyped-def]
    organization = getattr(request, "organization", None)
    query = Q(visibility=Actor.Visibility.PUBLIC, status=Actor.Status.PUBLISHED)
    if organization:
        query |= Q(organization=organization)
    return Actor.objects.filter(query).prefetch_related("versions__input_schema")


class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(request=RegistrationSerializer, responses=UserSerializer)
    def post(self, request):  # type: ignore[no-untyped-def]
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, organization_name = serializer.save()
        base_slug = slugify(organization_name)
        slug = base_slug
        index = 2
        while Organization.objects.filter(slug=slug).exists():
            slug = f"{base_slug}-{index}"
            index += 1
        organization = Organization.objects.create(name=organization_name, slug=slug)
        Membership.objects.create(
            organization=organization, user=user, role=Membership.Role.OWNER
        )
        free_plan = Plan.objects.filter(code="free").first()
        if free_plan:
            Subscription.objects.create(organization=organization, plan=free_plan)
        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "user": UserSerializer(user).data,
                "organization": OrganizationSerializer(
                    organization, context={"request": request}
                ).data,
                "access": str(refresh.access_token),
                "refresh": str(refresh),
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(TokenObtainPairView):
    permission_classes = [permissions.AllowAny]


class RefreshView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):  # type: ignore[no-untyped-def]
        serializer = TokenRefreshSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data)


class LogoutView(APIView):
    def post(self, request):  # type: ignore[no-untyped-def]
        raw_token = request.data.get("refresh")
        if raw_token:
            try:
                RefreshToken(raw_token).blacklist()
            except Exception:
                pass
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request):  # type: ignore[no-untyped-def]
        organizations = Organization.objects.filter(
            memberships__user=request.user
        ).distinct()
        return Response(
            {
                "user": UserSerializer(request.user).data,
                "organizations": OrganizationSerializer(
                    organizations, many=True, context={"request": request}
                ).data,
            }
        )


class OrganizationListView(generics.ListCreateAPIView):
    serializer_class = OrganizationSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return Organization.objects.filter(
            memberships__user=self.request.user
        ).distinct()

    def perform_create(self, serializer):  # type: ignore[no-untyped-def]
        organization = serializer.save()
        Membership.objects.create(
            organization=organization,
            user=self.request.user,
            role=Membership.Role.OWNER,
        )
        free = Plan.objects.filter(code="free").first()
        if free:
            Subscription.objects.get_or_create(
                organization=organization, defaults={"plan": free}
            )


class OrganizationMemberView(APIView):
    def _organization(self, request, organization_id):  # type: ignore[no-untyped-def]
        organization = get_object_or_404(Organization, id=organization_id)
        membership = membership_for(request, organization)
        if not membership or (
            membership is not True and membership.role not in {"owner", "admin"}
        ):
            self.permission_denied(request)
        request.organization = organization
        return organization

    def get(self, request, organization_id):  # type: ignore[no-untyped-def]
        organization = self._organization(request, organization_id)
        return Response(
            MembershipSerializer(
                organization.memberships.select_related("user"), many=True
            ).data
        )

    def post(self, request, organization_id):  # type: ignore[no-untyped-def]
        organization = self._organization(request, organization_id)
        serializer = MembershipSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = (
            get_object_or_404(User, id=serializer.validated_data["user_id"])
            if serializer.validated_data.get("user_id")
            else get_object_or_404(User, email=serializer.validated_data["email"])
        )
        membership, created = Membership.objects.update_or_create(
            organization=organization,
            user=user,
            defaults={"role": serializer.validated_data["role"]},
        )
        return Response(
            MembershipSerializer(membership).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class APIKeyView(generics.ListCreateAPIView):
    permission_classes = [HasDeveloperAccess]
    serializer_class = APIKeySerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return APIKey.objects.filter(
            organization=organization_for(self.request)
        ).order_by("-created_at")

    def create(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key, raw = APIKey.issue(
            organization_for(request),
            request.user,
            serializer.validated_data["name"],
            serializer.validated_data.get("scopes", ["runs:read", "runs:write"]),
            serializer.validated_data.get("expires_at"),
        )
        payload = self.get_serializer(key).data
        payload["raw_key"] = raw
        return Response(payload, status=status.HTTP_201_CREATED)


class APIKeyDetailView(generics.DestroyAPIView):
    permission_classes = [HasDeveloperAccess]
    serializer_class = APIKeySerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return APIKey.objects.filter(organization=organization_for(self.request))

    def perform_destroy(self, instance):  # type: ignore[no-untyped-def]
        instance.revoked_at = timezone.now()
        instance.save(update_fields=["revoked_at", "updated_at"])


STORE_CATEGORIES = [
    "Jobs",
    "Lead generation",
    "Social media",
    "AI",
    "Agents",
    "E-commerce",
    "SEO tools",
    "Developer tools",
    "Business data",
    "Automation",
]
STORE_SORTS = {
    "popularity": ("-total_runs", "-monthly_users", "name"),
    "trending": ("-recent_runs", "-total_runs", "name"),
    "rating": ("-rating_average", "-rating_count", "name"),
    "newest": ("-published_at", "-created_at"),
    "name": ("name",),
}


def store_queryset(request):  # type: ignore[no-untyped-def]
    """Store cards annotated with real usage and rating statistics."""
    cutoff = timezone.now() - timedelta(days=30)
    runs = ActorRun.objects.filter(actor_version__actor=OuterRef("pk")).order_by()
    reviews = ActorReview.objects.filter(actor=OuterRef("pk")).order_by()

    def scalar(queryset, group, expression, output_field):  # type: ignore[no-untyped-def]
        return Subquery(
            queryset.values(group).annotate(value=expression).values("value")[:1],
            output_field=output_field,
        )

    return (
        actor_queryset_for(request)
        .annotate(
            total_runs=Coalesce(
                scalar(runs, "actor_version__actor", Count("id"), IntegerField()), 0
            ),
            recent_runs=Coalesce(
                scalar(
                    runs.filter(created_at__gte=cutoff),
                    "actor_version__actor",
                    Count("id"),
                    IntegerField(),
                ),
                0,
            ),
            monthly_users=Coalesce(
                scalar(
                    runs.filter(created_at__gte=cutoff),
                    "actor_version__actor",
                    Count("organization", distinct=True),
                    IntegerField(),
                ),
                0,
            ),
            rating_average=scalar(reviews, "actor", Avg("rating"), FloatField()),
            rating_count=Coalesce(
                scalar(reviews, "actor", Count("id"), IntegerField()), 0
            ),
        )
        .prefetch_related("versions")
    )


def apply_store_filters(queryset, params):  # type: ignore[no-untyped-def]
    search = (params.get("search") or "").strip()
    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(description__icontains=search)
            | Q(slug__icontains=search)
            | Q(namespace__icontains=search)
            | Q(author_name__icontains=search)
        )
    category = (params.get("category") or "").strip()
    if category:
        # JSONField `contains` is unavailable on SQLite, so match the rendered list.
        queryset = queryset.filter(categories__icontains=category)
    pricing = (params.get("pricing") or "").strip()
    if pricing:
        queryset = queryset.filter(pricing_model=pricing)
    maintainer = (params.get("maintainer") or "").strip()
    if maintainer == "platform":
        queryset = queryset.filter(maintained_by_platform=True)
    elif maintainer == "community":
        queryset = queryset.filter(maintained_by_platform=False)
    order = STORE_SORTS.get((params.get("sort") or "popularity").strip(), None)
    return queryset.order_by(*(order or STORE_SORTS["popularity"]))


class StorePagination(PageNumberPagination):
    page_size = 24
    page_size_query_param = "page_size"
    max_page_size = 96


class StoreListView(generics.ListAPIView):
    """Public Store listing with search, category, pricing, and sort controls."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = StoreActorSerializer
    pagination_class = StorePagination

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return apply_store_filters(
            store_queryset(self.request), self.request.query_params
        )


class StoreHomeView(APIView):
    """The Store landing page: categories plus the three curated shelves."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):  # type: ignore[no-untyped-def]
        base = store_queryset(request)
        limit = min(int(request.query_params.get("limit", 8) or 8), 24)
        search = (request.query_params.get("search") or "").strip()
        category = (request.query_params.get("category") or "").strip()
        filtered = apply_store_filters(base, request.query_params)
        rising_cutoff = timezone.now() - timedelta(days=90)
        sections = {
            "all": filtered[:limit],
            "rising_stars": apply_store_filters(
                base.filter(
                    Q(published_at__gte=rising_cutoff) | Q(created_at__gte=rising_cutoff)
                ),
                {"search": search, "category": category, "sort": "trending"},
            )[:limit],
            "community": apply_store_filters(
                base.filter(maintained_by_platform=False),
                {"search": search, "category": category, "sort": "popularity"},
            )[:limit],
        }
        counts = {name: 0 for name in STORE_CATEGORIES}
        for names in base.values_list("categories", flat=True):
            for name in names or []:
                if name in counts:
                    counts[name] += 1
        return Response(
            {
                "categories": [
                    {"name": name, "count": counts[name]} for name in STORE_CATEGORIES
                ],
                "total": filtered.count(),
                **{
                    key: StoreActorSerializer(value, many=True).data
                    for key, value in sections.items()
                },
            }
        )


class ActorReviewView(generics.ListCreateAPIView):
    """Ratings from organizations that have actually run the Actor."""

    serializer_class = ActorReviewSerializer

    def get_permissions(self):  # type: ignore[no-untyped-def]
        if self.request.method == "POST":
            return [HasOrganizationAccess()]
        return [permissions.IsAuthenticated()]

    def get_actor(self):  # type: ignore[no-untyped-def]
        return get_object_or_404(actor_queryset_for(self.request), slug=self.kwargs["slug"])

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return self.get_actor().reviews.select_related("user")

    def create(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        actor = self.get_actor()
        organization = organization_for(request)
        if not ActorRun.objects.filter(
            organization=organization, actor_version__actor=actor
        ).exists():
            return Response(
                {
                    "error": {
                        "code": "run_required",
                        "message": "Run this Actor once before rating it.",
                    }
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review, created = ActorReview.objects.update_or_create(
            actor=actor,
            user=request.user,
            defaults={
                "organization": organization,
                "rating": serializer.validated_data["rating"],
                "comment": serializer.validated_data.get("comment", ""),
            },
        )
        return Response(
            self.get_serializer(review).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ActorListView(generics.ListAPIView):
    serializer_class = ActorSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return actor_queryset_for(self.request)


class ActorDetailView(generics.RetrieveAPIView):
    serializer_class = ActorSerializer
    lookup_field = "slug"

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return actor_queryset_for(self.request)


class ActorVersionView(generics.ListAPIView):
    serializer_class = ActorVersionSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        actor = get_object_or_404(
            actor_queryset_for(self.request), slug=self.kwargs["slug"]
        )
        return actor.versions.all()


class ActorRunListView(APIView):
    permission_classes = [HasOrganizationAccess]

    def get(self, request, slug):  # type: ignore[no-untyped-def]
        actor = get_object_or_404(actor_queryset_for(request), slug=slug)
        runs = (
            ActorRun.objects.filter(
                organization=organization_for(request), actor_version__actor=actor
            )
            .select_related("actor_version__actor")
            .prefetch_related("logs")
        )
        return Response(ActorRunSerializer(runs[:50], many=True).data)

    def post(self, request, slug):  # type: ignore[no-untyped-def]
        actor = get_object_or_404(actor_queryset_for(request), slug=slug)
        membership = membership_for(request, organization_for(request))
        if membership is not True and membership.role not in {
            "owner",
            "admin",
            "developer",
        }:
            self.permission_denied(request)
        serializer = CreateRunSerializer(data=request.data, context={"actor": actor})
        serializer.is_valid(raise_exception=True)
        idempotency_key = request.headers.get("Idempotency-Key")
        if idempotency_key:
            existing = (
                ActorRun.objects.filter(
                    organization=organization_for(request),
                    idempotency_key=idempotency_key,
                )
                .select_related("actor_version__actor")
                .first()
            )
            if existing:
                return Response(ActorRunSerializer(existing).data)
        allowed, message = quota_check(organization_for(request))
        if not allowed:
            return Response(
                {"error": {"code": "quota_exceeded", "message": message}},
                status=status.HTTP_402_PAYMENT_REQUIRED,
            )
        run = ActorRun.objects.create(
            organization=organization_for(request),
            actor_version=serializer.validated_data["actor_version"],
            created_by=request.user,
            input=serializer.validated_data["input"],
            input_secrets=serializer.validated_data.get("secrets", {}),
            priority=serializer.validated_data["priority"],
            max_retries=serializer.validated_data["max_retries"],
            idempotency_key=idempotency_key,
            estimated_cost_cents=estimate_cost(
                serializer.validated_data["actor_version"]
            ),
        )
        execute_run.apply_async(
            args=[str(run.id)], queue="priority" if run.priority <= 2 else "default"
        )
        if settings.CELERY_TASK_ALWAYS_EAGER:
            run.refresh_from_db()
        return Response(ActorRunSerializer(run).data, status=status.HTTP_201_CREATED)


class BrowserCaptureStartView(APIView):
    """Start a one-time user-mediated browser capture in the operator's own browser.

    The operator's browser tab does all navigating and signing in. Noxus only
    hands it the search URL it should open and a single-use token to return the
    visible results with.
    """

    permission_classes = [HasOrganizationAccess]

    def post(self, request, slug):  # type: ignore[no-untyped-def]
        actor = get_object_or_404(actor_queryset_for(request), slug=slug)
        if actor.slug not in BROWSER_CAPTURE_SLUGS:
            raise Http404
        membership = membership_for(request, organization_for(request))
        if membership is not True and membership.role not in {
            "owner",
            "admin",
            "developer",
        }:
            self.permission_denied(request)
        version = (
            actor.versions.filter(is_default=True).first() or actor.versions.first()
        )
        if not version:
            return Response(
                {
                    "error": {
                        "code": "actor_version_missing",
                        "message": "No Actor version is available.",
                    }
                },
                status=status.HTTP_409_CONFLICT,
            )
        actor_input = request.data.get("input", {})
        try:
            validate_actor_input(version, actor_input)
        except ValueError as exc:
            return Response(
                {"error": {"code": "invalid_input", "message": str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        kind = CAPTURE_KIND_BY_SLUG[actor.slug]
        if kind == BrowserCapture.Kind.PROFILE and len(actor_input.get("urls", [])) != 1:
            return Response(
                {
                    "error": {
                        "code": "single_profile_required",
                        "message": "Browser collection starts one explicit LinkedIn profile at a time.",
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            target_url = target_url_for(actor.slug, actor_input)
        except (KeyError, IndexError, ValueError):
            return Response(
                {
                    "error": {
                        "code": "invalid_input",
                        "message": "The search could not be turned into a LinkedIn URL.",
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        allowed, message = quota_check(organization_for(request))
        if not allowed:
            return Response(
                {"error": {"code": "quota_exceeded", "message": message}},
                status=status.HTTP_402_PAYMENT_REQUIRED,
            )
        max_items = (
            1
            if kind == BrowserCapture.Kind.PROFILE
            else min(int(actor_input.get("limit", 25)), version.max_dataset_items)
        )
        run = ActorRun.objects.create(
            organization=organization_for(request),
            actor_version=version,
            created_by=request.user,
            input=actor_input,
            status=ActorRun.Status.RUNNING,
            started_at=timezone.now(),
            estimated_cost_cents=estimate_cost(version),
        )
        raw_token = secrets.token_urlsafe(32)
        capture = BrowserCapture.objects.create(
            run=run,
            kind=kind,
            target_url=target_url,
            max_items=max_items,
            token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        append_log(
            run,
            "info",
            f"Waiting for the browser tab to open {summarize(actor.slug, actor_input)}.",
        )
        publish_run(run, "run.started")
        return Response(
            {
                "run_id": str(run.id),
                "capture_id": str(capture.id),
                "capture_token": raw_token,
                "capture_kind": kind,
                "target_url": target_url,
                "max_items": max_items,
                "summary": summarize(actor.slug, actor_input),
                # Kept for the existing profile helper contract.
                "profile_url": target_url,
                "login_url": "https://www.linkedin.com/login?session_redirect="
                + quote(target_url, safe=""),
                "expires_at": capture.expires_at.isoformat(),
            },
            status=status.HTTP_201_CREATED,
        )


def record_refresh_result(capture, record, dataset):  # type: ignore[no-untyped-def]
    """Fold one captured profile into its contact and advance the queue.

    An `access_limited` capture pauses the whole queue rather than counting as a
    failure and moving on: the right response to LinkedIn saying no is to stop
    and let the operator sort it out.
    """
    task = capture.task
    refresh_run = task.run
    contact = task.contact
    now = timezone.now()

    if record.get("collection_status") == "access_limited":
        task.status = RefreshTask.Status.ACCESS_LIMITED
        task.detail = str(record.get("reason", "linkedin_access_restricted"))[:500]
        task.finished_at = now
        task.save(update_fields=["status", "detail", "finished_at", "updated_at"])
        contact.state = Contact.State.UNREACHABLE
        contact.save(update_fields=["state", "updated_at"])
        refresh_run.status = RefreshRun.Status.PAUSED
        refresh_run.paused_reason = (
            "LinkedIn presented a sign-in wall, checkpoint, or CAPTCHA. "
            "Resolve it in the browser tab, then resume."
        )
        refresh_run.last_task_at = now
        refresh_run.save(
            update_fields=["status", "paused_reason", "last_task_at", "updated_at"]
        )
        append_log(capture.run, "warning", refresh_run.paused_reason)
        return {
            "status": "access_limited",
            "paused": True,
            "reason": refresh_run.paused_reason,
        }

    summary = apply_capture(contact, record, refresh_run)
    task.status = (
        RefreshTask.Status.UPDATED if summary["updated"] else RefreshTask.Status.UNCHANGED
    )
    task.detail = ", ".join(summary["changed_fields"])[:500]
    task.finished_at = now
    task.save(update_fields=["status", "detail", "finished_at", "updated_at"])

    if summary["updated"]:
        refresh_run.updated_count += 1
    else:
        refresh_run.unchanged_count += 1
    refresh_run.last_task_at = now
    fields = ["updated_count", "unchanged_count", "last_task_at", "updated_at"]
    if not refresh_run.tasks.filter(
        status__in=[RefreshTask.Status.PENDING, RefreshTask.Status.IN_PROGRESS]
    ).exists():
        refresh_run.status = RefreshRun.Status.COMPLETED
        refresh_run.finished_at = now
        fields += ["status", "finished_at"]
    refresh_run.save(update_fields=fields)
    return {
        "status": task.status,
        "contact_id": str(contact.id),
        "profile_key": contact.profile_key,
        "changed_fields": summary["changed_fields"],
        "applied_fields": summary["applied_fields"],
        "pending_review": summary["pending_review"],
        "revision": contact.revision,
        "quality_score": contact.quality_score,
        "dataset_id": str(dataset.id),
        "run_status": refresh_run.status,
    }


class BrowserCaptureCompleteView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request, capture_id):  # type: ignore[no-untyped-def]
        capture = get_object_or_404(
            BrowserCapture.objects.select_related(
                "run__organization", "run__actor_version__actor"
            ),
            id=capture_id,
        )
        raw_token = request.headers.get("X-Noxus-Capture-Token", "")
        expected_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        if not raw_token or not hmac.compare_digest(capture.token_hash, expected_hash):
            raise Http404
        if capture.completed_at or capture.expires_at <= timezone.now():
            return Response(
                {
                    "error": {
                        "code": "capture_expired",
                        "message": "This browser capture has expired.",
                    }
                },
                status=status.HTTP_410_GONE,
            )
        raw_records = request.data.get("records")
        if raw_records is None:
            raw_records = [request.data.get("record")]
        expected_url = capture.target_url or capture.run.input.get("urls", [None])[0]
        if (
            not isinstance(raw_records, list)
            or not raw_records
            or len(raw_records) > capture.max_items
            or any(not isinstance(item, dict) for item in raw_records)
            or any(item.get("source_url") != expected_url for item in raw_records)
        ):
            return Response(
                {
                    "error": {
                        "code": "invalid_capture",
                        "message": "The captured results do not match this run.",
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        encoded = json.dumps(raw_records)
        if len(encoded) > 2_000_000:
            return Response(
                {
                    "error": {
                        "code": "capture_too_large",
                        "message": "Captured data exceeds 2 MB.",
                    }
                },
                status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )
        run = capture.run
        # A refresh queue sends many captures against one run, so the dataset is
        # appended to rather than recreated.
        dataset, _ = Dataset.objects.get_or_create(
            organization=run.organization,
            run=run,
            defaults={
                "name": f"{run.actor_version.actor.name} - {run.created_at:%Y-%m-%d %H:%M}"
            },
        )
        offset = dataset.item_count
        DatasetItem.objects.bulk_create(
            DatasetItem(dataset=dataset, item_index=offset + index, data=item)
            for index, item in enumerate(raw_records)
        )
        dataset.item_count = offset + len(raw_records)
        dataset.size_bytes += len(encoded.encode())
        dataset.save(update_fields=["item_count", "size_bytes", "updated_at"])
        capture.completed_at = timezone.now()
        capture.save(update_fields=["completed_at", "updated_at"])

        if capture.task_id:
            return Response(record_refresh_result(capture, raw_records[0], dataset))

        run.status = ActorRun.Status.SUCCEEDED
        run.finished_at = timezone.now()
        run.duration_ms = int((run.finished_at - run.started_at).total_seconds() * 1000)
        run.save(update_fields=["status", "finished_at", "duration_ms", "updated_at"])
        UsageEvent.objects.create(
            organization=run.organization, type=UsageEvent.Type.RUN, quantity=1, run=run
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
        append_log(
            run,
            "info",
            f"{dataset.item_count} visible LinkedIn {capture.kind} "
            "result(s) were received from the local browser helper.",
        )
        publish_run(run, "run.succeeded")
        dispatch_webhooks.delay(
            str(run.organization_id),
            "run.succeeded",
            {
                "run_id": str(run.id),
                "status": run.status,
                "dataset_id": str(dataset.id),
            },
        )
        return Response(
            {
                "run_id": str(run.id),
                "dataset_id": str(dataset.id),
                "item_count": dataset.item_count,
            }
        )


class RunListView(generics.ListAPIView):
    permission_classes = [HasOrganizationAccess]
    serializer_class = ActorRunSerializer
    filterset_fields = ("status", "actor_version__actor__slug")
    ordering_fields = ("created_at", "started_at", "finished_at", "duration_ms")
    search_fields = ("actor_version__actor__name", "error_message")

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return (
            ActorRun.objects.filter(organization=organization_for(self.request))
            .select_related("actor_version__actor")
            .prefetch_related("logs", "dataset")
        )


class RunDetailView(generics.RetrieveAPIView):
    permission_classes = [HasOrganizationAccess]
    serializer_class = ActorRunSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return (
            ActorRun.objects.filter(organization=organization_for(self.request))
            .select_related("actor_version__actor")
            .prefetch_related("logs", "dataset")
        )


class RunAbortView(APIView):
    permission_classes = [HasDeveloperAccess]

    def post(self, request, run_id):  # type: ignore[no-untyped-def]
        run = get_object_or_404(
            ActorRun, id=run_id, organization=organization_for(request)
        )
        if run.status not in {ActorRun.Status.QUEUED, ActorRun.Status.RUNNING}:
            return Response(
                {
                    "error": {
                        "code": "not_abortable",
                        "message": "Only queued or running runs can be aborted.",
                    }
                },
                status=status.HTTP_409_CONFLICT,
            )
        run.abort_requested_at = timezone.now()
        run.save(update_fields=["abort_requested_at", "updated_at"])
        return Response(ActorRunSerializer(run).data)


class RunRetryView(APIView):
    permission_classes = [HasDeveloperAccess]

    def post(self, request, run_id):  # type: ignore[no-untyped-def]
        previous = get_object_or_404(
            ActorRun, id=run_id, organization=organization_for(request)
        )
        run = ActorRun.objects.create(
            organization=previous.organization,
            actor_version=previous.actor_version,
            created_by=request.user,
            input=previous.input,
            input_secrets=previous.input_secrets,
            priority=previous.priority,
            max_retries=previous.max_retries,
            attempt=previous.attempt + 1,
            estimated_cost_cents=previous.estimated_cost_cents,
        )
        execute_run.delay(str(run.id))
        return Response(ActorRunSerializer(run).data, status=status.HTTP_201_CREATED)


class RunLogView(generics.ListAPIView):
    permission_classes = [HasOrganizationAccess]

    def get(self, request, run_id):  # type: ignore[no-untyped-def]
        run = get_object_or_404(
            ActorRun, id=run_id, organization=organization_for(request)
        )
        from .serializers import RunLogSerializer

        return Response(RunLogSerializer(run.logs.all(), many=True).data)


class RunDatasetView(APIView):
    permission_classes = [HasOrganizationAccess]

    def get(self, request, run_id):  # type: ignore[no-untyped-def]
        run = get_object_or_404(
            ActorRun, id=run_id, organization=organization_for(request)
        )
        dataset = get_object_or_404(
            Dataset, run=run, organization=organization_for(request)
        )
        return Response(DatasetSerializer(dataset).data)


class DatasetListView(generics.ListAPIView):
    permission_classes = [HasOrganizationAccess]
    serializer_class = DatasetSerializer
    search_fields = ("name",)
    ordering_fields = ("created_at", "item_count", "size_bytes")

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return Dataset.objects.filter(organization=organization_for(self.request))


class DatasetItemsView(generics.ListAPIView):
    permission_classes = [HasOrganizationAccess]
    serializer_class = DatasetItemSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        dataset = get_object_or_404(
            Dataset,
            id=self.kwargs["dataset_id"],
            organization=organization_for(self.request),
        )
        return dataset.items.all()


class DatasetExportView(APIView):
    permission_classes = [HasOrganizationAccess]

    def get(self, request, dataset_id):  # type: ignore[no-untyped-def]
        dataset = get_object_or_404(
            Dataset, id=dataset_id, organization=organization_for(request)
        )
        export_format = request.query_params.get("format", "json")
        items = list(dataset.items.values_list("data", flat=True))
        filename = f"{slugify(dataset.name) or 'dataset'}.{export_format}"
        if export_format == "json":
            response = HttpResponse(
                json.dumps(items, indent=2), content_type="application/json"
            )
        elif export_format == "csv":
            response = HttpResponse(
                export_dataset_csv(dataset), content_type="text/csv"
            )
        elif export_format == "xlsx":
            workbook = Workbook()
            worksheet = workbook.active
            headers = sorted(
                {key for item in items if isinstance(item, dict) for key in item}
            )
            worksheet.append(headers)
            for item in items:
                worksheet.append(
                    [
                        json.dumps(item.get(key))
                        if isinstance(item.get(key), (dict, list))
                        else item.get(key)
                        for key in headers
                    ]
                )
            stream = BytesIO()
            workbook.save(stream)
            response = HttpResponse(
                stream.getvalue(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            return Response(
                {
                    "error": {
                        "code": "invalid_format",
                        "message": "format must be json, csv, or xlsx.",
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class ScheduleViewSet(viewsets.ModelViewSet):
    permission_classes = [HasDeveloperAccess]
    serializer_class = ScheduleSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return Schedule.objects.filter(organization=organization_for(self.request))

    def perform_create(self, serializer):  # type: ignore[no-untyped-def]
        actor_version = get_object_or_404(
            ActorVersion, id=serializer.validated_data.pop("actor_version_id")
        )
        if (
            not actor_queryset_for(self.request)
            .filter(id=actor_version.actor_id)
            .exists()
        ):
            raise Http404
        if not actor_version.manifest.get("supports_scheduling", True):
            raise ValidationError(
                "This Actor requires a user-mediated browser session and cannot be scheduled."
            )
        schedule = serializer.save(
            organization=organization_for(self.request),
            created_by=self.request.user,
            actor_version=actor_version,
        )
        if schedule.run_at:
            schedule.next_run_at = schedule.run_at
        elif schedule.cron_expression:
            from croniter import croniter
            from datetime import datetime

            schedule.next_run_at = croniter(
                schedule.cron_expression, timezone.now()
            ).get_next(datetime)
        schedule.save(update_fields=["next_run_at", "updated_at"])

    @action(detail=True, methods=["post"])
    def toggle(self, request, pk=None):  # type: ignore[no-untyped-def]
        schedule = self.get_object()
        schedule.enabled = not schedule.enabled
        schedule.save(update_fields=["enabled", "updated_at"])
        return Response(self.get_serializer(schedule).data)


class WebhookViewSet(viewsets.ModelViewSet):
    permission_classes = [HasAdminAccess]
    serializer_class = WebhookSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return Webhook.objects.filter(organization=organization_for(self.request))

    def perform_create(self, serializer):  # type: ignore[no-untyped-def]
        serializer.save(organization=organization_for(self.request))

    @action(detail=True, methods=["get"])
    def deliveries(self, request, pk=None):  # type: ignore[no-untyped-def]
        return Response(
            WebhookDeliverySerializer(
                self.get_object().deliveries.all(), many=True
            ).data
        )

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):  # type: ignore[no-untyped-def]
        webhook = self.get_object()
        delivery = WebhookDelivery.objects.create(
            webhook=webhook,
            event="run.succeeded",
            payload={"test": True, "sent_at": timezone.now().isoformat()},
        )
        deliver_webhook.delay(str(delivery.id))
        return Response({"queued": True}, status=status.HTTP_202_ACCEPTED)


class UsageView(APIView):
    permission_classes = [HasOrganizationAccess]

    def get(self, request):  # type: ignore[no-untyped-def]
        organization = organization_for(request)
        events = UsageEvent.objects.filter(
            organization=organization, created_at__date__gte=date.today().replace(day=1)
        )
        usage = {
            row["type"]: float(row["total"] or 0)
            for row in events.values("type").annotate(total=Sum("quantity"))
        }
        subscription = (
            Subscription.objects.filter(organization=organization)
            .select_related("plan")
            .first()
        )
        return Response(
            {
                "usage": usage,
                "plan": PlanSerializer(subscription.plan).data
                if subscription
                else None,
            }
        )


class BillingPlanView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = PlanSerializer
    queryset = Plan.objects.filter(is_active=True)


class BillingSubscriptionView(APIView):
    permission_classes = [HasAdminAccess]

    def get(self, request):  # type: ignore[no-untyped-def]
        subscription = (
            Subscription.objects.filter(organization=organization_for(request))
            .select_related("plan")
            .first()
        )
        return Response(
            SubscriptionSerializer(subscription).data if subscription else None
        )

    def post(self, request):  # type: ignore[no-untyped-def]
        plan = get_object_or_404(
            Plan, code=request.data.get("plan_code"), is_active=True
        )
        subscription, _ = Subscription.objects.update_or_create(
            organization=organization_for(request),
            defaults={
                "plan": plan,
                "provider": "mock",
                "status": Subscription.Status.ACTIVE,
            },
        )
        return Response(SubscriptionSerializer(subscription).data)


class DashboardView(APIView):
    permission_classes = [HasOrganizationAccess]

    def get(self, request):  # type: ignore[no-untyped-def]
        runs = ActorRun.objects.filter(organization=organization_for(request))
        total = runs.count()
        success = runs.filter(status=ActorRun.Status.SUCCEEDED).count()
        datasets = Dataset.objects.filter(organization=organization_for(request))
        return Response(
            {
                "runs": total,
                "success_rate": round(success / total * 100, 1) if total else 0,
                "dataset_records": sum(datasets.values_list("item_count", flat=True)),
                "compute_seconds": sum(
                    float(value) for value in runs.values_list("cpu_seconds", flat=True)
                ),
                "recent_runs": ActorRunSerializer(
                    runs.select_related("actor_version__actor")[:5], many=True
                ).data,
            }
        )


class HealthView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):  # type: ignore[no-untyped-def]
        return Response({"status": "ok", "service": "noxus-api"})


class ReadyView(HealthView):
    def get(self, request):  # type: ignore[no-untyped-def]
        try:
            Organization.objects.exists()
            return Response({"status": "ready"})
        except Exception:
            return Response(
                {"status": "not_ready"}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )


class MetricsView(HealthView):
    def get(self, request):  # type: ignore[no-untyped-def]
        return HttpResponse(
            "# HELP noxus_up API process is available\n# TYPE noxus_up gauge\nnoxus_up 1\n",
            content_type="text/plain; version=0.0.4",
        )


class PlatformAdminOverviewView(APIView):
    def get(self, request):  # type: ignore[no-untyped-def]
        if not request.user.is_platform_admin:
            self.permission_denied(request)
        return Response(
            {
                "users": User.objects.count(),
                "organizations": Organization.objects.count(),
                "runs": ActorRun.objects.count(),
                "failed_runs": ActorRun.objects.filter(
                    status=ActorRun.Status.FAILED
                ).count(),
            }
        )
