import logging

from .models import AuditLog

logger = logging.getLogger(__name__)


class RequestAuditMiddleware:
    def __init__(self, get_response):  # type: ignore[no-untyped-def]
        self.get_response = get_response

    def __call__(self, request):  # type: ignore[no-untyped-def]
        response = self.get_response(request)
        if request.method not in {
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        } or not request.path.startswith("/api/v1/"):
            return response
        user = getattr(request, "user", None)
        organization = getattr(request, "organization", None)
        if user and user.is_authenticated and organization:
            try:
                AuditLog.objects.create(
                    organization=organization,
                    actor=user,
                    action=f"{request.method} {request.path}",
                    metadata={"status_code": response.status_code},
                    ip_address=self._ip(request),
                )
            except Exception:  # Audit must not make a successful API request fail.
                logger.exception("audit_log_write_failed")
        return response

    @staticmethod
    def _ip(request):  # type: ignore[no-untyped-def]
        return (
            request.META.get(
                "HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "")
            ).split(",")[0]
            or None
        )
