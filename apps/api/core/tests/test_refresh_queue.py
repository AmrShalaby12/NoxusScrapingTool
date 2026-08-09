import json
from datetime import timedelta
from pathlib import Path

import pytest
from django.conf import settings
from django.utils import timezone
from rest_framework.test import APIClient

from core.enrichment import diff_profile, normalize_profile_url, quality_score
from core.models import (
    Actor,
    ActorInputSchema,
    ActorVersion,
    Contact,
    ContactChange,
    Membership,
    Organization,
    Plan,
    RefreshRun,
    RefreshTask,
    Subscription,
    User,
)


@pytest.fixture
def workspace(db):  # type: ignore[no-untyped-def]
    user = User.objects.create_user(
        email="ops@example.com",
        password="long-enough-password",
        username="ops@example.com",
    )
    organization = Organization.objects.create(name="Ops", slug="ops")
    Membership.objects.create(
        organization=organization, user=user, role=Membership.Role.DEVELOPER
    )
    plan = Plan.objects.create(
        code="refresh-free", name="Free", limits={"runs_per_month": 100}
    )
    Subscription.objects.create(organization=organization, plan=plan)

    # The refresh queue borrows the profile collector for its captures.
    actor_dir = Path(settings.ACTOR_BUILD_ROOT) / "linkedin-profile-collector"
    manifest = json.loads((actor_dir / "manifest.json").read_text(encoding="utf-8"))
    actor = Actor.objects.create(
        slug="linkedin-profile-collector",
        name=manifest["name"],
        description=manifest["description"],
        status=Actor.Status.PUBLISHED,
        visibility=Actor.Visibility.PUBLIC,
    )
    version = ActorVersion.objects.create(
        actor=actor, version="1.0.0", image="noxus/linkedin", is_default=True
    )
    ActorInputSchema.objects.create(actor_version=version, schema={"type": "object"})

    client = APIClient()
    client.force_authenticate(user)
    client.credentials(HTTP_X_ORGANIZATION_ID=str(organization.id))
    return client, organization, user


@pytest.fixture(autouse=True)
def quiet_run_side_effects(monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr("core.views.append_log", lambda *args, **kwargs: None)
    monkeypatch.setattr("core.views.publish_run", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "core.views.dispatch_webhooks.delay", lambda *args, **kwargs: None
    )
    monkeypatch.setattr("core.refresh_views.append_log", lambda *args, **kwargs: None)
    monkeypatch.setattr("core.refresh_views.publish_run", lambda *args, **kwargs: None)


def make_list(client, **overrides):  # type: ignore[no-untyped-def]
    payload = {
        "name": "Talent pool",
        "legal_basis": "Recruitment records held under legitimate interest.",
        "retention_days": 365,
        **overrides,
    }
    response = client.post("/api/v1/contact-lists", payload, format="json")
    assert response.status_code == 201, response.data
    return response.data["id"]


def import_records(client, list_id, records):  # type: ignore[no-untyped-def]
    return client.post(
        f"/api/v1/contact-lists/{list_id}/import", {"records": records}, format="json"
    )


def start_run(client, list_id, **overrides):  # type: ignore[no-untyped-def]
    payload = {
        "name": "Nightly refresh",
        "contact_list_id": list_id,
        "min_seconds_between_profiles": 5,
        **overrides,
    }
    response = client.post("/api/v1/refresh-runs", payload, format="json")
    assert response.status_code == 201, response.data
    return response.data["id"]


def complete(client, capture, record):  # type: ignore[no-untyped-def]
    return client.post(
        f"/api/v1/browser-captures/{capture['capture_id']}/complete",
        {"records": [record]},
        format="json",
        HTTP_X_NOXUS_CAPTURE_TOKEN=capture["capture_token"],
    )


def unblock(run_id):  # type: ignore[no-untyped-def]
    """Pretend the pacing delay has already elapsed."""
    RefreshRun.objects.filter(id=run_id).update(
        last_task_at=timezone.now() - timedelta(hours=1)
    )


# --- pure helpers -----------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "https://www.linkedin.com/in/Some-Person/",
        "http://linkedin.com/in/some-person?trk=abc",
        "linkedin.com/in/SOME-PERSON",
        "https://www.linkedin.com/in/some-person/detail/contact",
    ],
)
def test_profile_urls_collapse_onto_one_key(raw):  # type: ignore[no-untyped-def]
    url, key = normalize_profile_url(raw)
    assert key == "some-person"
    assert url == "https://www.linkedin.com/in/some-person"


@pytest.mark.parametrize(
    "raw", ["", "https://example.com/in/x", "https://www.linkedin.com/company/acme"]
)
def test_non_profile_urls_are_rejected(raw):  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError):
        normalize_profile_url(raw)


def test_diff_ignores_whitespace_and_unseen_sections():
    current = {"headline": "Backend  Engineer", "about": "Long bio", "skills": ["Go"]}
    captured = {"headline": "Backend Engineer", "skills": ["Go", "Rust"]}
    changes = diff_profile(current, captured)
    # Headline is only cosmetically different, and `about` was not seen at all.
    assert [change["field"] for change in changes] == ["skills"]


def test_diff_does_not_delete_data_a_capture_could_not_see():
    changes = diff_profile({"about": "Long bio"}, {"about": ""})
    assert changes == []


def test_quality_score_rewards_completeness():
    assert quality_score({}) == 0
    assert quality_score({"full_name": "A"}) == 30
    assert quality_score({"full_name": "A", "headline": "B", "location": "C"}) == 65


# --- import -----------------------------------------------------------------


@pytest.mark.django_db
def test_import_deduplicates_and_reports_rejects(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    response = import_records(
        client,
        list_id,
        [
            {"profile_url": "https://www.linkedin.com/in/ada", "external_id": "1"},
            {"profile_url": "https://linkedin.com/in/ADA/?trk=x", "external_id": "1"},
            {"profile_url": "https://www.linkedin.com/in/grace"},
            {"profile_url": "https://example.com/in/nope"},
        ],
    )
    assert response.status_code == 200, response.data
    assert response.data["created"] == 2
    assert response.data["rejected_count"] == 2
    assert response.data["total_in_list"] == 2


@pytest.mark.django_db
def test_reimporting_the_same_chunk_is_safe(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    records = [{"profile_url": "https://www.linkedin.com/in/ada", "data": {"x": 1}}]
    first = import_records(client, list_id, records)
    second = import_records(client, list_id, records)
    assert first.data["created"] == 1
    assert second.data["created"] == 0
    assert second.data["updated"] == 1
    assert second.data["total_in_list"] == 1


@pytest.mark.django_db
def test_a_list_requires_a_stated_legal_basis(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    response = client.post(
        "/api/v1/contact-lists", {"name": "No basis", "legal_basis": "n/a"}, format="json"
    )
    assert response.status_code == 400
    assert "legal_basis" in response.data["error"]["details"]


# --- queue ------------------------------------------------------------------


@pytest.mark.django_db
def test_queue_refreshes_a_contact_and_records_each_changed_field(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [
            {
                "profile_url": "https://www.linkedin.com/in/ada",
                "data": {"full_name": "Ada L", "headline": "Engineer", "location": "UK"},
            }
        ],
    )
    run_id = start_run(client, list_id)

    claimed = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json")
    assert claimed.status_code == 200, claimed.data
    assert claimed.data["status"] == "ready"
    assert claimed.data["position"] == 1
    assert claimed.data["total"] == 1
    capture = claimed.data["capture"]
    assert capture["target_url"] == "https://www.linkedin.com/in/ada"

    done = complete(
        client,
        capture,
        {
            "source_url": capture["target_url"],
            "collection_status": "collected_visible_content",
            "full_name": "Ada Lovelace",
            "headline": "Principal Engineer",
            "location": "UK",
        },
    )
    assert done.status_code == 200, done.data
    assert done.data["status"] == "updated"
    assert sorted(done.data["changed_fields"]) == ["full_name", "headline"]
    assert done.data["revision"] == 1
    assert done.data["run_status"] == RefreshRun.Status.COMPLETED

    contact = Contact.objects.get(profile_key="ada")
    assert contact.data["full_name"] == "Ada Lovelace"
    assert contact.data["location"] == "UK"
    assert contact.state == Contact.State.FRESH
    assert set(
        ContactChange.objects.values_list("field", flat=True)
    ) == {"full_name", "headline"}


@pytest.mark.django_db
def test_next_reissues_an_in_progress_profile_after_a_dashboard_reload(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [{"profile_url": "https://www.linkedin.com/in/ada"}],
    )
    run_id = start_run(client, list_id)

    first = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json")
    resumed = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json")

    assert first.data["status"] == resumed.data["status"] == "ready"
    assert first.data["capture"]["target_url"] == resumed.data["capture"]["target_url"]
    assert first.data["capture"]["capture_id"] == resumed.data["capture"]["capture_id"]
    assert first.data["capture"]["capture_token"] != resumed.data["capture"]["capture_token"]
    task = RefreshTask.objects.get(run_id=run_id)
    assert task.status == RefreshTask.Status.IN_PROGRESS
    assert task.attempts == 2


@pytest.mark.django_db
def test_local_browser_collector_updates_the_next_profile(workspace, monkeypatch):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [{"profile_url": "https://www.linkedin.com/in/ada"}],
    )
    run_id = start_run(client, list_id)

    def fake_collect(url):  # type: ignore[no-untyped-def]
        return {
            "source_url": url,
            "collection_status": "collected_visible_content",
            "full_name": "Ada Lovelace",
            "headline": "Mathematician",
            "about": "Visible profile bio",
            "experience": ["Analytical Engine — Programmer"],
            "education": [],
            "skills": ["Mathematics"],
        }

    monkeypatch.setattr("core.local_linkedin.collect_local_profile", fake_collect)
    response = client.post(f"/api/v1/refresh-runs/{run_id}/collect-local", format="json")

    assert response.status_code == 200, response.data
    assert response.data["status"] == RefreshTask.Status.UPDATED
    contact = Contact.objects.get(profile_key="ada")
    assert contact.data["about"] == "Visible profile bio"
    assert contact.data["skills"] == ["Mathematics"]


@pytest.mark.django_db
def test_an_identical_capture_counts_as_unchanged(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [
            {
                "profile_url": "https://www.linkedin.com/in/ada",
                "data": {"full_name": "Ada Lovelace"},
            }
        ],
    )
    run_id = start_run(client, list_id)
    capture = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json").data[
        "capture"
    ]
    done = complete(
        client,
        capture,
        {
            "source_url": capture["target_url"],
            "collection_status": "collected_visible_content",
            "full_name": "Ada Lovelace",
        },
    )
    assert done.data["status"] == "unchanged"
    assert Contact.objects.get(profile_key="ada").revision == 0
    assert ContactChange.objects.count() == 0


@pytest.mark.django_db
def test_fill_empty_only_never_overwrites_a_known_value(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [
            {
                "profile_url": "https://www.linkedin.com/in/ada",
                "data": {"full_name": "Ada L"},
            }
        ],
    )
    run_id = start_run(client, list_id, merge_policy="fill_empty_only")
    capture = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json").data[
        "capture"
    ]
    complete(
        client,
        capture,
        {
            "source_url": capture["target_url"],
            "collection_status": "collected_visible_content",
            "full_name": "Ada Lovelace",
            "headline": "Principal Engineer",
        },
    )
    contact = Contact.objects.get(profile_key="ada")
    assert contact.data["full_name"] == "Ada L"
    assert contact.data["headline"] == "Principal Engineer"


@pytest.mark.django_db
def test_manual_review_holds_changes_until_approved(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [
            {
                "profile_url": "https://www.linkedin.com/in/ada",
                "data": {"headline": "Engineer"},
            }
        ],
    )
    run_id = start_run(client, list_id, merge_policy="manual_review")
    capture = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json").data[
        "capture"
    ]
    done = complete(
        client,
        capture,
        {
            "source_url": capture["target_url"],
            "collection_status": "collected_visible_content",
            "headline": "Principal Engineer",
        },
    )
    assert done.data["pending_review"] == 1
    assert Contact.objects.get(profile_key="ada").data["headline"] == "Engineer"

    pending = client.get(f"/api/v1/refresh-runs/{run_id}/changes?applied=false")
    change_id = pending.data["results"][0]["id"]
    approved = client.post(
        f"/api/v1/contact-changes/{change_id}/approve", format="json"
    )
    assert approved.status_code == 200
    assert approved.data["applied"] is True
    assert Contact.objects.get(profile_key="ada").data["headline"] == "Principal Engineer"


@pytest.mark.django_db
def test_access_limited_pauses_the_whole_queue(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [
            {"profile_url": "https://www.linkedin.com/in/ada"},
            {"profile_url": "https://www.linkedin.com/in/grace"},
        ],
    )
    run_id = start_run(client, list_id)
    capture = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json").data[
        "capture"
    ]
    done = complete(
        client,
        capture,
        {
            "source_url": capture["target_url"],
            "collection_status": "access_limited",
            "reason": "linkedin_access_restricted",
        },
    )
    assert done.data["paused"] is True
    run = RefreshRun.objects.get(id=run_id)
    assert run.status == RefreshRun.Status.PAUSED

    unblock(run_id)
    blocked = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json")
    assert blocked.status_code == 409
    assert blocked.data["error"]["code"] == "run_paused"


@pytest.mark.django_db
def test_pacing_makes_the_queue_wait_between_profiles(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [
            {"profile_url": "https://www.linkedin.com/in/ada"},
            {"profile_url": "https://www.linkedin.com/in/grace"},
        ],
    )
    run_id = start_run(client, list_id, min_seconds_between_profiles=30)
    capture = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json").data[
        "capture"
    ]
    complete(
        client,
        capture,
        {
            "source_url": capture["target_url"],
            "collection_status": "collected_visible_content",
            "full_name": "Ada",
        },
    )
    waiting = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json")
    assert waiting.data["status"] == "waiting"
    assert 0 < waiting.data["wait_seconds"] <= 31


@pytest.mark.django_db
def test_a_daily_limit_stops_the_queue_for_the_day(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [
            {"profile_url": "https://www.linkedin.com/in/ada"},
            {"profile_url": "https://www.linkedin.com/in/grace"},
        ],
    )
    run_id = start_run(client, list_id, daily_limit=1)
    capture = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json").data[
        "capture"
    ]
    complete(
        client,
        capture,
        {
            "source_url": capture["target_url"],
            "collection_status": "collected_visible_content",
            "full_name": "Ada",
        },
    )
    unblock(run_id)
    capped = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json")
    assert capped.data["status"] == "daily_limit_reached"


@pytest.mark.django_db
def test_a_queue_resumes_exactly_where_it_stopped(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [{"profile_url": f"https://www.linkedin.com/in/person-{index}"} for index in range(4)],
    )
    run_id = start_run(client, list_id)
    for _ in range(2):
        unblock(run_id)
        capture = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json").data[
            "capture"
        ]
        complete(
            client,
            capture,
            {
                "source_url": capture["target_url"],
                "collection_status": "collected_visible_content",
                "full_name": "Someone",
            },
        )
    client.post(f"/api/v1/refresh-runs/{run_id}/pause", format="json")
    client.post(f"/api/v1/refresh-runs/{run_id}/resume", format="json")

    unblock(run_id)
    resumed = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json")
    assert resumed.data["position"] == 3
    run = RefreshRun.objects.get(id=run_id)
    assert run.completed_tasks == 2
    assert run.tasks.filter(status=RefreshTask.Status.PENDING).count() == 1


@pytest.mark.django_db
def test_pausing_returns_a_claimed_contact_to_the_queue(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(client, list_id, [{"profile_url": "https://www.linkedin.com/in/ada"}])
    run_id = start_run(client, list_id)
    client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json")
    assert RefreshTask.objects.filter(status=RefreshTask.Status.IN_PROGRESS).count() == 1

    client.post(f"/api/v1/refresh-runs/{run_id}/pause", format="json")
    client.post(f"/api/v1/refresh-runs/{run_id}/resume", format="json")
    assert RefreshTask.objects.filter(status=RefreshTask.Status.PENDING).count() == 1


@pytest.mark.django_db
def test_a_run_only_queues_contacts_that_are_stale_enough(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [
            {"profile_url": "https://www.linkedin.com/in/ada"},
            {"profile_url": "https://www.linkedin.com/in/grace"},
        ],
    )
    Contact.objects.filter(profile_key="ada").update(
        last_refreshed_at=timezone.now(), state=Contact.State.FRESH
    )
    run_id = start_run(client, list_id, only_stale_days=30)
    run = RefreshRun.objects.get(id=run_id)
    assert run.total_tasks == 1
    assert run.tasks.first().contact.profile_key == "grace"


@pytest.mark.django_db
def test_erasing_a_contact_clears_its_values_and_its_history(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(
        client,
        list_id,
        [
            {
                "profile_url": "https://www.linkedin.com/in/ada",
                "data": {"full_name": "Ada L"},
            }
        ],
    )
    run_id = start_run(client, list_id)
    capture = client.post(f"/api/v1/refresh-runs/{run_id}/next", format="json").data[
        "capture"
    ]
    complete(
        client,
        capture,
        {
            "source_url": capture["target_url"],
            "collection_status": "collected_visible_content",
            "full_name": "Ada Lovelace",
        },
    )
    contact = Contact.objects.get(profile_key="ada")
    erased = client.post(f"/api/v1/contacts/{contact.id}/erase", format="json")
    assert erased.status_code == 200
    contact.refresh_from_db()
    assert contact.data == {}
    assert contact.state == Contact.State.ERASED
    assert contact.erased_at is not None
    # The audit rows survive as proof, but hold no values.
    change = ContactChange.objects.filter(contact=contact).first()
    assert change is not None
    assert change.old_value is None and change.new_value is None


@pytest.mark.django_db
def test_erased_contacts_are_never_queued_again(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(client, list_id, [{"profile_url": "https://www.linkedin.com/in/ada"}])
    contact = Contact.objects.get(profile_key="ada")
    client.post(f"/api/v1/contacts/{contact.id}/erase", format="json")
    response = client.post(
        "/api/v1/refresh-runs",
        {"name": "After erasure", "contact_list_id": list_id},
        format="json",
    )
    assert response.status_code == 400
    assert response.data["error"]["code"] == "nothing_to_refresh"


@pytest.mark.django_db
def test_another_organization_cannot_see_or_refresh_a_list(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    list_id = make_list(client)
    import_records(client, list_id, [{"profile_url": "https://www.linkedin.com/in/ada"}])

    intruder = User.objects.create_user(
        email="intruder@example.com",
        password="long-enough-password",
        username="intruder@example.com",
    )
    other = Organization.objects.create(name="Other", slug="other")
    Membership.objects.create(
        organization=other, user=intruder, role=Membership.Role.OWNER
    )
    outsider = APIClient()
    outsider.force_authenticate(intruder)
    outsider.credentials(HTTP_X_ORGANIZATION_ID=str(other.id))

    assert outsider.get("/api/v1/contact-lists").data["results"] == []
    assert (
        outsider.get(f"/api/v1/contact-lists/{list_id}/contacts").status_code == 404
    )
    assert (
        outsider.post(
            "/api/v1/refresh-runs",
            {"name": "Steal", "contact_list_id": list_id},
            format="json",
        ).status_code
        == 404
    )
