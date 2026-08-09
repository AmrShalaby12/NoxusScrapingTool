from rest_framework.throttling import SimpleRateThrottle


class OrganizationThrottle(SimpleRateThrottle):
    scope = "organization"

    def get_cache_key(self, request, view):  # type: ignore[no-untyped-def]
        org_id = request.headers.get("X-Organization-ID") or "unscoped"
        return self.cache_format % {"scope": self.scope, "ident": org_id}
