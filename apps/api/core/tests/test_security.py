import pytest
from rest_framework.test import APIClient

from core.models import APIKey, Membership, Organization, User
from core.services import (
    assert_public_url,
    decrypt_secret,
    encrypt_secret,
    validate_actor_input,
)


@pytest.mark.django_db
def test_api_keys_are_hashed_and_raw_value_is_not_stored():
    user = User.objects.create_user(
        email="key@example.com",
        password="long-enough-password",
        username="key@example.com",
    )
    organization = Organization.objects.create(name="Keys", slug="keys")
    Membership.objects.create(
        organization=organization, user=user, role=Membership.Role.OWNER
    )
    key, raw = APIKey.issue(organization, user, "automation", ["runs:read"])
    assert raw.startswith("nox_")
    assert key.key_hash != raw
    assert raw not in str(key.__dict__)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost",
        "http://127.0.0.1",
        "http://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
    ],
)
def test_ssrf_targets_are_rejected(url):
    with pytest.raises(ValueError):
        assert_public_url(url)


def test_webhook_secret_round_trip_is_encrypted(settings):
    encrypted = encrypt_secret("test-signing-secret")
    assert encrypted != "test-signing-secret"
    assert decrypt_secret(encrypted) == "test-signing-secret"


def test_cors_allows_tenant_and_idempotency_headers():
    response = APIClient().options(
        "/api/v1/actors",
        HTTP_ORIGIN="http://localhost:3000",
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,content-type,x-organization-id,idempotency-key",
    )
    allowed = response["Access-Control-Allow-Headers"].lower()
    assert response.status_code == 200
    assert "x-organization-id" in allowed
    assert "idempotency-key" in allowed


@pytest.mark.django_db
def test_linkedin_actor_rejects_non_profile_urls():
    from core.models import Actor, ActorInputSchema, ActorVersion

    actor = Actor.objects.create(
        slug="linkedin-profile-collector",
        name="LinkedIn Profile Collector",
        description="",
        status=Actor.Status.PUBLISHED,
        visibility=Actor.Visibility.PUBLIC,
    )
    version = ActorVersion.objects.create(
        actor=actor, version="test", image="noxus/linkedin", is_default=True
    )
    ActorInputSchema.objects.create(
        actor_version=version,
        schema={
            "type": "object",
            "properties": {"urls": {"type": "array", "items": {"type": "string"}}},
            "required": ["urls"],
        },
    )

    with pytest.raises(ValueError, match="LinkedIn Profile Collector"):
        validate_actor_input(
            version, {"urls": ["https://www.linkedin.com/company/noxus"]}
        )
