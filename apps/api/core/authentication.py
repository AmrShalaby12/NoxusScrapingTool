import hashlib

from django.utils import timezone
from rest_framework import authentication, exceptions

from .models import APIKey


class APIKeyAuthentication(authentication.BaseAuthentication):
    keyword = "ApiKey"

    def authenticate(self, request):  # type: ignore[no-untyped-def]
        header = authentication.get_authorization_header(request).decode("utf-8")
        if not header.startswith(f"{self.keyword} "):
            return None
        raw_key = header.removeprefix(f"{self.keyword} ").strip()
        digest = hashlib.sha256(raw_key.encode()).hexdigest()
        try:
            api_key = APIKey.objects.select_related("created_by").get(key_hash=digest)
        except APIKey.DoesNotExist as exc:
            raise exceptions.AuthenticationFailed("Invalid API key.") from exc
        if not api_key.active:
            raise exceptions.AuthenticationFailed("This API key is expired or revoked.")
        if api_key.created_by is None:
            raise exceptions.AuthenticationFailed(
                "This API key has no active principal."
            )
        api_key.last_used_at = timezone.now()
        api_key.save(update_fields=["last_used_at", "updated_at"])
        request.api_key = api_key
        return api_key.created_by, api_key
