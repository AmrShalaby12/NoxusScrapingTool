import pytest
from rest_framework.test import APIClient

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


@pytest.mark.django_db
def test_idempotency_returns_the_same_run(monkeypatch):
    user = User.objects.create_user(
        email="runner@example.com",
        password="long-enough-password",
        username="runner@example.com",
    )
    organization = Organization.objects.create(name="Runner", slug="runner")
    Membership.objects.create(
        organization=organization, user=user, role=Membership.Role.DEVELOPER
    )
    plan = Plan.objects.create(code="free", name="Free", limits={"runs_per_month": 10})
    Subscription.objects.create(organization=organization, plan=plan)
    actor = Actor.objects.create(
        slug="runner-actor",
        name="Runner actor",
        description="",
        status=Actor.Status.PUBLISHED,
        visibility=Actor.Visibility.PUBLIC,
    )
    version = ActorVersion.objects.create(
        actor=actor, version="1.0.0", image="noxus/test", is_default=True
    )
    ActorInputSchema.objects.create(
        actor_version=version,
        schema={
            "type": "object",
            "properties": {"urls": {"type": "array", "items": {"type": "string"}}},
            "required": ["urls"],
        },
    )
    monkeypatch.setattr(
        "core.views.execute_run.apply_async", lambda *args, **kwargs: None
    )
    client = APIClient()
    client.force_authenticate(user)
    client.credentials(
        HTTP_X_ORGANIZATION_ID=str(organization.id), HTTP_IDEMPOTENCY_KEY="same-request"
    )
    body = {"input": {"urls": ["https://example.com"]}}
    first = client.post(f"/api/v1/actors/{actor.slug}/runs", body, format="json")
    second = client.post(f"/api/v1/actors/{actor.slug}/runs", body, format="json")
    assert first.status_code == 201, first.data
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]


@pytest.mark.django_db
def test_linkedin_browser_capture_creates_a_run_and_dataset(monkeypatch):
    user = User.objects.create_user(
        email="linkedin@example.com",
        password="long-enough-password",
        username="linkedin@example.com",
    )
    organization = Organization.objects.create(name="LinkedIn", slug="linkedin")
    Membership.objects.create(
        organization=organization, user=user, role=Membership.Role.DEVELOPER
    )
    plan = Plan.objects.create(
        code="browser-free", name="Free", limits={"runs_per_month": 10}
    )
    Subscription.objects.create(organization=organization, plan=plan)
    actor = Actor.objects.create(
        slug="linkedin-profile-collector",
        name="LinkedIn Profile Collector",
        description="",
        status=Actor.Status.PUBLISHED,
        visibility=Actor.Visibility.PUBLIC,
    )
    version = ActorVersion.objects.create(
        actor=actor, version="1.0.0", image="noxus/linkedin", is_default=True
    )
    ActorInputSchema.objects.create(
        actor_version=version,
        schema={
            "type": "object",
            "properties": {"urls": {"type": "array", "items": {"type": "string"}}},
            "required": ["urls"],
        },
    )
    monkeypatch.setattr("core.services.assert_public_url", lambda _url: None)
    monkeypatch.setattr("core.views.append_log", lambda *args, **kwargs: None)
    monkeypatch.setattr("core.views.publish_run", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "core.views.dispatch_webhooks.delay", lambda *args, **kwargs: None
    )
    client = APIClient()
    client.force_authenticate(user)
    client.credentials(HTTP_X_ORGANIZATION_ID=str(organization.id))
    profile_url = "https://www.linkedin.com/in/example"
    started = client.post(
        f"/api/v1/actors/{actor.slug}/browser-captures",
        {"input": {"urls": [profile_url]}},
        format="json",
    )
    assert started.status_code == 201, started.data
    completed = client.post(
        f"/api/v1/browser-captures/{started.data['capture_id']}/complete",
        {
            "record": {
                "source_url": profile_url,
                "collection_status": "collected_visible_content",
                "full_name": "Example Person",
            }
        },
        format="json",
        HTTP_X_NOXUS_CAPTURE_TOKEN=started.data["capture_token"],
    )
    assert completed.status_code == 200, completed.data
    assert completed.data["run_id"] == started.data["run_id"]
