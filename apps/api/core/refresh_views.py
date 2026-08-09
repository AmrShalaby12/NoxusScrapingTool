"""The re-data-entry queue: import a list, then refresh it one profile at a time.

Every profile is fetched by the operator's own signed-in browser tab through the
existing browser-capture flow. This module owns the queue around that: what to
visit next, how long to wait, what changed, and where to resume.
"""

import hashlib
import json
import secrets
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .enrichment import (
    ProfileUrlError,
    approve_change,
    erase_contact,
    normalize_profile_url,
    quality_score,
)
from .models import (
    Actor,
    ActorRun,
    BrowserCapture,
    Contact,
    ContactChange,
    ContactList,
    Dataset,
    DatasetItem,
    RefreshRun,
    RefreshTask,
)
from .permissions import HasDeveloperAccess, HasOrganizationAccess
from .serializers import (
    ContactChangeSerializer,
    ContactImportSerializer,
    ContactListSerializer,
    ContactSerializer,
    RefreshRunSerializer,
    RefreshTaskSerializer,
)
from .services import estimate_cost
from .tasks import append_log, publish_run

CAPTURE_MINUTES = 15


def organization_for(request):  # type: ignore[no-untyped-def]
    return request.organization


def error(code: str, message: str, http_status: int) -> Response:
    return Response({"error": {"code": code, "message": message}}, status=http_status)


def contact_lists_for(request):  # type: ignore[no-untyped-def]
    """Lists with the counts the dashboard shows on every card."""
    return ContactList.objects.filter(organization=organization_for(request)).annotate(
        contact_count=Count("contacts", distinct=True),
        never_refreshed_count=Count(
            "contacts",
            filter=Q(contacts__state=Contact.State.NEVER_REFRESHED),
            distinct=True,
        ),
        stale_count=Count(
            "contacts", filter=Q(contacts__state=Contact.State.STALE), distinct=True
        ),
    ).order_by("-created_at")


class ContactListView(generics.ListCreateAPIView):
    permission_classes = [HasOrganizationAccess]
    serializer_class = ContactListSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return contact_lists_for(self.request)

    def perform_create(self, serializer):  # type: ignore[no-untyped-def]
        serializer.save(
            organization=organization_for(self.request), created_by=self.request.user
        )


class ContactListDetailView(generics.RetrieveDestroyAPIView):
    permission_classes = [HasDeveloperAccess]
    serializer_class = ContactListSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return contact_lists_for(self.request)


class ContactImportView(APIView):
    """Upsert one chunk of records into a list, deduplicating by profile URL.

    A 200,000-row import is sent as repeated chunks so a failure costs one chunk
    rather than the whole file, and so re-sending a chunk is always safe.
    """

    permission_classes = [HasDeveloperAccess]

    def post(self, request, list_id):  # type: ignore[no-untyped-def]
        contact_list = get_object_or_404(
            ContactList, id=list_id, organization=organization_for(request)
        )
        serializer = ContactImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        created = updated = 0
        rejected: list[dict] = []
        seen: set[str] = set()
        for index, record in enumerate(serializer.validated_data["records"]):
            try:
                profile_url, profile_key = normalize_profile_url(
                    str(record.get("profile_url", ""))
                )
            except ProfileUrlError as exc:
                rejected.append({"index": index, "reason": str(exc)})
                continue
            if profile_key in seen:
                rejected.append({"index": index, "reason": "duplicate within chunk"})
                continue
            seen.add(profile_key)
            data = record.get("data") if isinstance(record.get("data"), dict) else {}
            contact, was_created = Contact.objects.update_or_create(
                contact_list=contact_list,
                profile_key=profile_key,
                defaults={
                    "profile_url": profile_url,
                    "external_id": str(record.get("external_id", ""))[:120],
                },
            )
            if was_created:
                created += 1
                contact.data = data
                contact.quality_score = quality_score(data)
                contact.save(update_fields=["data", "quality_score", "updated_at"])
            else:
                updated += 1
        return Response(
            {
                "created": created,
                "updated": updated,
                "rejected": rejected[:100],
                "rejected_count": len(rejected),
                "total_in_list": contact_list.contacts.count(),
            },
            status=status.HTTP_200_OK,
        )


class ContactPageView(generics.ListAPIView):
    permission_classes = [HasOrganizationAccess]
    serializer_class = ContactSerializer
    filterset_fields = ("state",)
    search_fields = ("profile_key", "external_id")
    ordering_fields = ("profile_key", "last_refreshed_at", "quality_score", "revision")

    def get_queryset(self):  # type: ignore[no-untyped-def]
        contact_list = get_object_or_404(
            ContactList,
            id=self.kwargs["list_id"],
            organization=organization_for(self.request),
        )
        return contact_list.contacts.all()


class ContactEraseView(APIView):
    """Erase one person's stored values on request, keeping proof of erasure."""

    permission_classes = [HasDeveloperAccess]

    def post(self, request, contact_id):  # type: ignore[no-untyped-def]
        contact = get_object_or_404(
            Contact,
            id=contact_id,
            contact_list__organization=organization_for(request),
        )
        return Response(ContactSerializer(erase_contact(contact)).data)


class RefreshRunListView(generics.ListCreateAPIView):
    permission_classes = [HasDeveloperAccess]
    serializer_class = RefreshRunSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return RefreshRun.objects.filter(
            organization=organization_for(self.request)
        ).select_related("contact_list")

    def create(self, request, *args, **kwargs):  # type: ignore[no-untyped-def]
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        contact_list = get_object_or_404(
            ContactList,
            id=serializer.validated_data.pop("contact_list_id"),
            organization=organization_for(request),
        )
        max_tasks = serializer.validated_data.pop("max_tasks", 500)
        stale_days = serializer.validated_data.pop("only_stale_days", None)

        candidates = contact_list.contacts.exclude(state=Contact.State.ERASED)
        if stale_days is not None:
            cutoff = timezone.now() - timedelta(days=stale_days)
            candidates = candidates.filter(
                Q(last_refreshed_at__isnull=True) | Q(last_refreshed_at__lt=cutoff)
            )
        # Least recently refreshed first, so a partial pass still does the work
        # that matters most.
        candidates = candidates.order_by("last_refreshed_at", "profile_key")
        contact_ids = list(candidates.values_list("id", flat=True)[:max_tasks])
        if not contact_ids:
            return error(
                "nothing_to_refresh",
                "No contact in this list matches those filters.",
                status.HTTP_400_BAD_REQUEST,
            )

        run = serializer.save(
            organization=organization_for(request),
            contact_list=contact_list,
            created_by=request.user,
            total_tasks=len(contact_ids),
        )
        RefreshTask.objects.bulk_create(
            (
                RefreshTask(run=run, contact_id=contact_id, position=position)
                for position, contact_id in enumerate(contact_ids)
            ),
            batch_size=1000,
        )
        return Response(
            self.get_serializer(run).data, status=status.HTTP_201_CREATED
        )


class RefreshRunDetailView(generics.RetrieveAPIView):
    permission_classes = [HasOrganizationAccess]
    serializer_class = RefreshRunSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        return RefreshRun.objects.filter(
            organization=organization_for(self.request)
        ).select_related("contact_list")


def refresh_run_for(request, run_id):  # type: ignore[no-untyped-def]
    return get_object_or_404(
        RefreshRun.objects.select_related("contact_list"),
        id=run_id,
        organization=organization_for(request),
    )


def ensure_actor_run(run: RefreshRun, user) -> ActorRun:  # type: ignore[no-untyped-def]
    """One ActorRun per refresh pass, so the whole batch shares a dataset."""
    if run.actor_run_id:
        return run.actor_run
    actor = get_object_or_404(Actor, slug="linkedin-profile-collector")
    version = actor.versions.filter(is_default=True).first() or actor.versions.first()
    actor_run = ActorRun.objects.create(
        organization=run.organization,
        actor_version=version,
        created_by=user,
        input={"refresh_run": str(run.id), "contact_list": run.contact_list.name},
        status=ActorRun.Status.RUNNING,
        started_at=timezone.now(),
        estimated_cost_cents=estimate_cost(version),
    )
    run.actor_run = actor_run
    run.save(update_fields=["actor_run", "updated_at"])
    append_log(actor_run, "info", f"Refresh queue '{run.name}' started.")
    publish_run(actor_run, "run.started")
    return actor_run


def tasks_finished_today(run: RefreshRun) -> int:
    since = timezone.now() - timedelta(days=1)
    return run.tasks.filter(
        finished_at__gte=since,
        status__in=[
            RefreshTask.Status.UPDATED,
            RefreshTask.Status.UNCHANGED,
            RefreshTask.Status.SKIPPED,
            RefreshTask.Status.FAILED,
        ],
    ).count()


class RefreshNextView(APIView):
    """Claim the next contact and hand the browser helper a capture for it.

    Returns `wait_seconds` rather than sleeping, so the dashboard can show a
    countdown and the operator stays in control of the pace.
    """

    permission_classes = [HasDeveloperAccess]

    def post(self, request, run_id):  # type: ignore[no-untyped-def]
        run = refresh_run_for(request, run_id)
        if run.status in {RefreshRun.Status.COMPLETED, RefreshRun.Status.CANCELLED}:
            return error(
                "run_finished", f"This queue is {run.status}.", status.HTTP_409_CONFLICT
            )
        if run.status == RefreshRun.Status.PAUSED:
            return error(
                "run_paused",
                run.paused_reason or "This queue is paused.",
                status.HTTP_409_CONFLICT,
            )
        if tasks_finished_today(run) >= run.daily_limit:
            return Response(
                {
                    "status": "daily_limit_reached",
                    "daily_limit": run.daily_limit,
                    "run": RefreshRunSerializer(run).data,
                }
            )
        if run.last_task_at:
            elapsed = (timezone.now() - run.last_task_at).total_seconds()
            remaining = run.min_seconds_between_profiles - elapsed
            if remaining > 0:
                return Response(
                    {"status": "waiting", "wait_seconds": int(remaining) + 1}
                )

        with transaction.atomic():
            # A manual browser tab can be closed or the dashboard can reload
            # before the operator saves. Re-issue that same task rather than
            # stranding it in progress or advancing to a different profile.
            task = (
                run.tasks.select_for_update(skip_locked=True)
                .filter(status=RefreshTask.Status.IN_PROGRESS)
                .select_related("contact")
                .order_by("position")
                .first()
            )
            if not task:
                task = (
                    run.tasks.select_for_update(skip_locked=True)
                    .filter(status=RefreshTask.Status.PENDING)
                    .select_related("contact")
                    .order_by("position")
                    .first()
                )
            if not task:
                run.status = RefreshRun.Status.COMPLETED
                run.finished_at = timezone.now()
                run.save(update_fields=["status", "finished_at", "updated_at"])
                return Response(
                    {"status": "completed", "run": RefreshRunSerializer(run).data}
                )
            task.status = RefreshTask.Status.IN_PROGRESS
            task.attempts += 1
            task.started_at = timezone.now()
            task.save(update_fields=["status", "attempts", "started_at", "updated_at"])

        actor_run = ensure_actor_run(run, request.user)
        if run.status == RefreshRun.Status.READY:
            run.status = RefreshRun.Status.RUNNING
            run.started_at = run.started_at or timezone.now()
        run.cursor = task.position
        run.save(update_fields=["status", "started_at", "cursor", "updated_at"])

        raw_token = secrets.token_urlsafe(32)
        # BrowserCapture is one-to-one with its refresh task. Updating it here
        # invalidates an older token when the operator resumes after a reload.
        capture, _ = BrowserCapture.objects.update_or_create(
            task=task,
            defaults={
                "run": actor_run,
                "kind": BrowserCapture.Kind.PROFILE,
                "target_url": task.contact.profile_url,
                "max_items": 1,
                "token_hash": hashlib.sha256(raw_token.encode()).hexdigest(),
                "expires_at": timezone.now() + timedelta(minutes=CAPTURE_MINUTES),
                "completed_at": None,
            },
        )
        return Response(
            {
                "status": "ready",
                "task": RefreshTaskSerializer(task).data,
                "position": task.position + 1,
                "total": run.total_tasks,
                "capture": {
                    "run_id": str(actor_run.id),
                    "capture_id": str(capture.id),
                    "capture_token": raw_token,
                    "capture_kind": capture.kind,
                    "target_url": capture.target_url,
                    "max_items": 1,
                    "summary": task.contact.profile_key,
                    "profile_url": capture.target_url,
                    "login_url": capture.target_url,
                    "expires_at": capture.expires_at.isoformat(),
                },
            }
        )


class RefreshLocalSessionView(APIView):
    """Open the dedicated local browser once so the operator can sign in."""

    permission_classes = [HasDeveloperAccess]

    def post(self, request, run_id):  # type: ignore[no-untyped-def]
        # Resolving the run first keeps this local browser operation tenant-scoped.
        refresh_run_for(request, run_id)
        from .local_linkedin import LocalLinkedInError, prepare_local_session

        try:
            message = prepare_local_session()
        except LocalLinkedInError as exc:
            return error("local_linkedin_session", str(exc), status.HTTP_409_CONFLICT)
        return Response({"connected": True, "message": message})


class RefreshLocalCollectView(APIView):
    """Collect the next queued profile through the stored local browser session."""

    permission_classes = [HasDeveloperAccess]

    def post(self, request, run_id):  # type: ignore[no-untyped-def]
        # Reuse the queue's usual claim, pacing, checkpoint, and resume logic.
        next_response = RefreshNextView().post(request, run_id)
        if next_response.status_code != status.HTTP_200_OK:
            return next_response
        payload = next_response.data
        if payload.get("status") != "ready":
            return next_response

        capture = get_object_or_404(
            BrowserCapture.objects.select_related("run__organization", "task__run"),
            id=payload["capture"]["capture_id"],
        )
        from .local_linkedin import LocalLinkedInError, collect_local_profile

        try:
            record = collect_local_profile(capture.target_url)
        except LocalLinkedInError as exc:
            # The task stays claimed so a retry continues with the same profile.
            return error("local_linkedin_collection", str(exc), status.HTTP_409_CONFLICT)

        # The same dataset and diff path used by BrowserCaptureCompleteView.
        with transaction.atomic():
            dataset, _ = Dataset.objects.get_or_create(
                organization=capture.run.organization,
                run=capture.run,
                defaults={
                    "name": (
                        f"{capture.run.actor_version.actor.name} - "
                        f"{capture.run.created_at:%Y-%m-%d %H:%M}"
                    )
                },
            )
            encoded = json.dumps([record])
            DatasetItem.objects.create(
                dataset=dataset, item_index=dataset.item_count, data=record
            )
            dataset.item_count += 1
            dataset.size_bytes += len(encoded.encode())
            dataset.save(update_fields=["item_count", "size_bytes", "updated_at"])
            capture.completed_at = timezone.now()
            capture.save(update_fields=["completed_at", "updated_at"])
            # Import lazily to avoid a module-level cycle with the general API views.
            from .views import record_refresh_result

            result = record_refresh_result(capture, record, dataset)
        return Response(result)


class RefreshSkipView(APIView):
    permission_classes = [HasDeveloperAccess]

    def post(self, request, run_id):  # type: ignore[no-untyped-def]
        run = refresh_run_for(request, run_id)
        task = run.tasks.filter(status=RefreshTask.Status.IN_PROGRESS).first()
        if not task:
            return error(
                "no_active_task",
                "No contact is currently claimed.",
                status.HTTP_409_CONFLICT,
            )
        task.status = RefreshTask.Status.SKIPPED
        task.detail = str(request.data.get("reason", ""))[:500]
        task.finished_at = timezone.now()
        task.save(update_fields=["status", "detail", "finished_at", "updated_at"])
        run.skipped_count += 1
        run.last_task_at = timezone.now()
        run.save(update_fields=["skipped_count", "last_task_at", "updated_at"])
        return Response(RefreshRunSerializer(run).data)


class RefreshControlView(APIView):
    """Pause, resume, or cancel a queue without losing its place."""

    permission_classes = [HasDeveloperAccess]

    def post(self, request, run_id, action):  # type: ignore[no-untyped-def]
        run = refresh_run_for(request, run_id)
        if action == "pause":
            run.status = RefreshRun.Status.PAUSED
            run.paused_reason = str(request.data.get("reason", "Paused by operator"))[
                :255
            ]
        elif action == "resume":
            if run.status not in {RefreshRun.Status.PAUSED, RefreshRun.Status.READY}:
                return error(
                    "not_paused",
                    "Only a paused queue can be resumed.",
                    status.HTTP_409_CONFLICT,
                )
            run.status = RefreshRun.Status.RUNNING
            run.paused_reason = ""
            # A claimed-but-unfinished contact goes back on the queue.
            run.tasks.filter(status=RefreshTask.Status.IN_PROGRESS).update(
                status=RefreshTask.Status.PENDING
            )
        elif action == "cancel":
            run.status = RefreshRun.Status.CANCELLED
            run.finished_at = timezone.now()
        else:
            raise Http404
        run.save(
            update_fields=["status", "paused_reason", "finished_at", "updated_at"]
        )
        return Response(RefreshRunSerializer(run).data)


class RefreshChangeView(generics.ListAPIView):
    permission_classes = [HasOrganizationAccess]
    serializer_class = ContactChangeSerializer
    filterset_fields = ("applied", "field")

    def get_queryset(self):  # type: ignore[no-untyped-def]
        run = refresh_run_for(self.request, self.kwargs["run_id"])
        return run.changes.select_related("contact", "reviewed_by")


class ContactChangeApproveView(APIView):
    """Apply a change a manual-review queue held back."""

    permission_classes = [HasDeveloperAccess]

    def post(self, request, change_id):  # type: ignore[no-untyped-def]
        change = get_object_or_404(
            ContactChange.objects.select_related("contact"),
            id=change_id,
            contact__contact_list__organization=organization_for(request),
        )
        if change.applied:
            return Response(ContactChangeSerializer(change).data)
        return Response(
            ContactChangeSerializer(approve_change(change, request.user)).data
        )
