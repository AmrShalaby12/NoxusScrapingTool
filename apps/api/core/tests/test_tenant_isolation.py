import pytest
from rest_framework.test import APIClient

from core.models import (
    Actor,
    ActorInputSchema,
    ActorRun,
    ActorVersion,
    Dataset,
    Membership,
    Organization,
    User,
)


@pytest.fixture
def actor_version(db):
    actor = Actor.objects.create(
        slug="test-actor",
        name="Test Actor",
        description="Test",
        status=Actor.Status.PUBLISHED,
        visibility=Actor.Visibility.PUBLIC,
    )
    version = ActorVersion.objects.create(
        actor=actor, version="1.0.0", image="noxus/test:1", is_default=True
    )
    ActorInputSchema.objects.create(
        actor_version=version,
        schema={
            "type": "object",
            "properties": {"urls": {"type": "array"}},
            "required": ["urls"],
        },
    )
    return version


@pytest.fixture
def tenant_data(db, actor_version):
    one = User.objects.create_user(
        email="one@example.com",
        password="long-enough-password",
        username="one@example.com",
    )
    two = User.objects.create_user(
        email="two@example.com",
        password="long-enough-password",
        username="two@example.com",
    )
    org_one = Organization.objects.create(name="One", slug="one")
    org_two = Organization.objects.create(name="Two", slug="two")
    Membership.objects.create(
        organization=org_one, user=one, role=Membership.Role.OWNER
    )
    Membership.objects.create(
        organization=org_two, user=two, role=Membership.Role.OWNER
    )
    run = ActorRun.objects.create(
        organization=org_one,
        actor_version=actor_version,
        created_by=one,
        input={"urls": ["https://example.com"]},
    )
    dataset = Dataset.objects.create(
        organization=org_one, run=run, name="private output"
    )
    return one, two, org_one, org_two, run, dataset


@pytest.mark.django_db
def test_organization_header_cannot_cross_tenant(tenant_data):
    _, user_two, _, org_two, run, dataset = tenant_data
    client = APIClient()
    client.force_authenticate(user_two)
    client.credentials(HTTP_X_ORGANIZATION_ID=str(org_two.id))

    assert client.get(f"/api/v1/runs/{run.id}").status_code == 404
    assert client.get(f"/api/v1/datasets/{dataset.id}/items").status_code == 404


@pytest.mark.django_db
def test_run_listing_is_tenant_scoped(tenant_data):
    user_one, user_two, org_one, org_two, run, _ = tenant_data
    client = APIClient()
    client.force_authenticate(user_one)
    client.credentials(HTTP_X_ORGANIZATION_ID=str(org_one.id))
    own = client.get("/api/v1/runs")
    assert own.status_code == 200
    assert any(item["id"] == str(run.id) for item in own.json()["results"])

    client.force_authenticate(user_two)
    client.credentials(HTTP_X_ORGANIZATION_ID=str(org_two.id))
    other = client.get("/api/v1/runs")
    assert other.status_code == 200
    assert not any(item["id"] == str(run.id) for item in other.json()["results"])
