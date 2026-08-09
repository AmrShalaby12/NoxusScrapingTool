import json
from pathlib import Path

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from core.linkedin import job_search_url, people_search_url
from core.models import (
    Actor,
    ActorInputSchema,
    ActorRun,
    ActorVersion,
    Membership,
    Organization,
    Plan,
    Subscription,
    User,
)


def build_actor(slug: str, **overrides):  # type: ignore[no-untyped-def]
    """Seeds one Actor from its real on-disk manifest and input schema."""
    actor_dir = Path(settings.ACTOR_BUILD_ROOT) / slug
    manifest = json.loads((actor_dir / "manifest.json").read_text(encoding="utf-8"))
    schema = json.loads((actor_dir / "input_schema.json").read_text(encoding="utf-8"))
    actor = Actor.objects.create(
        slug=slug,
        name=manifest["name"],
        description=manifest["description"],
        status=Actor.Status.PUBLISHED,
        visibility=Actor.Visibility.PUBLIC,
        **overrides,
    )
    version = ActorVersion.objects.create(
        actor=actor,
        version=manifest["version"],
        image=f"noxus/{slug}",
        manifest=manifest,
        is_default=True,
    )
    ActorInputSchema.objects.create(actor_version=version, schema=schema)
    return actor


@pytest.fixture
def workspace(db):  # type: ignore[no-untyped-def]
    user = User.objects.create_user(
        email="searcher@example.com",
        password="long-enough-password",
        username="searcher@example.com",
    )
    organization = Organization.objects.create(name="Searcher", slug="searcher")
    Membership.objects.create(
        organization=organization, user=user, role=Membership.Role.DEVELOPER
    )
    plan = Plan.objects.create(
        code="search-free", name="Free", limits={"runs_per_month": 50}
    )
    Subscription.objects.create(organization=organization, plan=plan)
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


def test_job_search_url_maps_every_filter_onto_linkedin_facets():
    url = job_search_url(
        {
            "keywords": "Backend Developer",
            "city": "Cairo",
            "country": "Egypt",
            "date_posted": "past_week",
            "experience_levels": ["mid_senior", "director"],
            "employment_types": ["full_time"],
            "workplace_types": ["remote", "hybrid"],
            "easy_apply_only": True,
            "sort_by": "most_recent",
        }
    )
    assert url.startswith("https://www.linkedin.com/jobs/search/?")
    assert "keywords=Backend+Developer" in url
    assert "location=Cairo%2C+Egypt" in url
    assert "f_TPR=r604800" in url
    assert "f_E=4%2C5" in url
    assert "f_JT=F" in url
    assert "f_WT=2%2C3" in url
    assert "f_AL=true" in url
    assert "sortBy=DD" in url


def test_people_search_url_folds_skills_company_and_location_into_the_query():
    url = people_search_url(
        {
            "keywords": "Flutter Developer",
            "skills": ["Dart", "Firebase"],
            "current_company": "Example Co",
            "city": "Cairo",
            "country": "Egypt",
            "network_depth": ["S", "O"],
        }
    )
    assert url.startswith("https://www.linkedin.com/search/results/people/?")
    assert (
        "keywords=Flutter+Developer+Dart+Firebase+Example+Co+Cairo%2C+Egypt" in url
    )
    assert "network=%5B%22S%22%2C%22O%22%5D" in url


@pytest.mark.django_db
def test_job_search_capture_collects_many_visible_results(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    actor = build_actor("linkedin-jobs-search")
    started = client.post(
        f"/api/v1/actors/{actor.slug}/browser-captures",
        {
            "input": {
                "keywords": "Backend Developer",
                "city": "Cairo",
                "country": "Egypt",
                "limit": 3,
            }
        },
        format="json",
    )
    assert started.status_code == 201, started.data
    assert started.data["capture_kind"] == "jobs"
    assert started.data["max_items"] == 3
    assert started.data["summary"] == "Backend Developer in Cairo, Egypt"
    target = started.data["target_url"]
    assert started.data["login_url"].startswith(
        "https://www.linkedin.com/login?session_redirect="
    )

    records = [
        {
            "source_url": target,
            "collection_status": "collected_visible_content",
            "job_url": f"https://www.linkedin.com/jobs/view/{index}",
            "title": f"Backend Developer {index}",
        }
        for index in range(3)
    ]
    completed = client.post(
        f"/api/v1/browser-captures/{started.data['capture_id']}/complete",
        {"records": records},
        format="json",
        HTTP_X_NOXUS_CAPTURE_TOKEN=started.data["capture_token"],
    )
    assert completed.status_code == 200, completed.data
    assert completed.data["item_count"] == 3
    run = ActorRun.objects.get(id=started.data["run_id"])
    assert run.status == ActorRun.Status.SUCCEEDED
    assert run.dataset.items.count() == 3


@pytest.mark.django_db
def test_capture_rejects_results_from_a_different_page(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    actor = build_actor("linkedin-people-search")
    started = client.post(
        f"/api/v1/actors/{actor.slug}/browser-captures",
        {"input": {"keywords": "Flutter Developer", "country": "Egypt", "limit": 5}},
        format="json",
    )
    assert started.status_code == 201, started.data
    rejected = client.post(
        f"/api/v1/browser-captures/{started.data['capture_id']}/complete",
        {"records": [{"source_url": "https://example.com/elsewhere"}]},
        format="json",
        HTTP_X_NOXUS_CAPTURE_TOKEN=started.data["capture_token"],
    )
    assert rejected.status_code == 400
    assert rejected.data["error"]["code"] == "invalid_capture"


@pytest.mark.django_db
def test_capture_rejects_more_results_than_were_requested(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    actor = build_actor("linkedin-jobs-search")
    started = client.post(
        f"/api/v1/actors/{actor.slug}/browser-captures",
        {"input": {"keywords": "Backend Developer", "limit": 2}},
        format="json",
    )
    target = started.data["target_url"]
    over = client.post(
        f"/api/v1/browser-captures/{started.data['capture_id']}/complete",
        {"records": [{"source_url": target} for _ in range(5)]},
        format="json",
        HTTP_X_NOXUS_CAPTURE_TOKEN=started.data["capture_token"],
    )
    assert over.status_code == 400


@pytest.mark.django_db
def test_capture_rejects_a_wrong_token(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    actor = build_actor("linkedin-jobs-search")
    started = client.post(
        f"/api/v1/actors/{actor.slug}/browser-captures",
        {"input": {"keywords": "Backend Developer", "limit": 1}},
        format="json",
    )
    denied = client.post(
        f"/api/v1/browser-captures/{started.data['capture_id']}/complete",
        {"records": [{"source_url": started.data["target_url"]}]},
        format="json",
        HTTP_X_NOXUS_CAPTURE_TOKEN="wrong-token",
    )
    assert denied.status_code == 404


@pytest.mark.django_db
def test_capture_is_single_use(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    actor = build_actor("linkedin-jobs-search")
    started = client.post(
        f"/api/v1/actors/{actor.slug}/browser-captures",
        {"input": {"keywords": "Backend Developer", "limit": 1}},
        format="json",
    )
    body = {"records": [{"source_url": started.data["target_url"]}]}
    headers = {"HTTP_X_NOXUS_CAPTURE_TOKEN": started.data["capture_token"]}
    first = client.post(
        f"/api/v1/browser-captures/{started.data['capture_id']}/complete",
        body,
        format="json",
        **headers,
    )
    second = client.post(
        f"/api/v1/browser-captures/{started.data['capture_id']}/complete",
        body,
        format="json",
        **headers,
    )
    assert first.status_code == 200
    assert second.status_code == 410


@pytest.mark.django_db
def test_store_home_returns_categories_and_shelves(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    build_actor(
        "linkedin-jobs-search",
        categories=["Jobs"],
        maintained_by_platform=True,
    )
    build_actor(
        "linkedin-people-search",
        categories=["Jobs", "Lead generation"],
        maintained_by_platform=False,
    )
    response = client.get("/api/v1/store/home")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert {item["name"] for item in body["categories"]} >= {"Jobs", "AI"}
    assert next(item for item in body["categories"] if item["name"] == "Jobs")["count"] == 2
    assert {card["slug"] for card in body["all"]} == {
        "linkedin-jobs-search",
        "linkedin-people-search",
    }
    # Newly created Actors count as rising; only the non-platform one is community.
    assert {card["slug"] for card in body["community"]} == {"linkedin-people-search"}
    assert body["all"][0]["requires_interactive_signin"] is True


@pytest.mark.django_db
def test_store_search_and_category_filters(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    build_actor("linkedin-jobs-search", categories=["Jobs"])
    build_actor("website-metadata-collector", categories=["SEO tools"])
    only_jobs = client.get("/api/v1/store?category=Jobs")
    assert [card["slug"] for card in only_jobs.json()["results"]] == [
        "linkedin-jobs-search"
    ]
    by_name = client.get("/api/v1/store?search=metadata")
    assert [card["slug"] for card in by_name.json()["results"]] == [
        "website-metadata-collector"
    ]
    assert client.get("/api/v1/store?category=AI").json()["results"] == []


@pytest.mark.django_db
def test_store_stats_count_real_runs_and_ratings(workspace):  # type: ignore[no-untyped-def]
    client, organization, user = workspace
    actor = build_actor("linkedin-jobs-search")
    version = actor.versions.first()
    for _ in range(3):
        ActorRun.objects.create(
            organization=organization,
            actor_version=version,
            created_by=user,
            input={},
            status=ActorRun.Status.SUCCEEDED,
        )
    review = client.post(
        f"/api/v1/actors/{actor.slug}/reviews",
        {"rating": 4, "comment": "Solid."},
        format="json",
    )
    assert review.status_code == 201, review.data
    card = client.get("/api/v1/store").json()["results"][0]
    assert card["total_runs"] == 3
    assert card["monthly_users"] == 1
    assert card["rating_average"] == 4.0
    assert card["rating_count"] == 1


@pytest.mark.django_db
def test_review_requires_a_previous_run(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    actor = build_actor("linkedin-jobs-search")
    denied = client.post(
        f"/api/v1/actors/{actor.slug}/reviews", {"rating": 5}, format="json"
    )
    assert denied.status_code == 403
    assert denied.data["error"]["code"] == "run_required"


@pytest.mark.django_db
def test_browser_capture_is_refused_for_non_interactive_actors(workspace):  # type: ignore[no-untyped-def]
    client, _, _ = workspace
    actor = build_actor("website-metadata-collector")
    response = client.post(
        f"/api/v1/actors/{actor.slug}/browser-captures",
        {"input": {"urls": ["https://example.com"]}},
        format="json",
    )
    assert response.status_code == 404
