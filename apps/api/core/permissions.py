from rest_framework.permissions import BasePermission

from .models import Membership, Organization


ROLE_ORDER = {"viewer": 0, "developer": 1, "admin": 2, "owner": 3}


def active_organization(request):  # type: ignore[no-untyped-def]
    org_id = request.headers.get("X-Organization-ID") or request.query_params.get(
        "organization_id"
    )
    if not org_id:
        return None
    try:
        return Organization.objects.get(id=org_id, is_active=True)
    except (Organization.DoesNotExist, ValueError):
        return None


def membership_for(request, organization):  # type: ignore[no-untyped-def]
    if not request.user or not request.user.is_authenticated:
        return None
    if request.user.is_platform_admin:
        return True
    return Membership.objects.filter(
        organization=organization, user=request.user
    ).first()


class HasOrganizationAccess(BasePermission):
    required_role = "viewer"

    def has_permission(self, request, view):  # type: ignore[no-untyped-def]
        api_key = getattr(request, "api_key", None)
        required_scope = getattr(
            view,
            "required_scope",
            "runs:read"
            if request.method in {"GET", "HEAD", "OPTIONS"}
            else "runs:write",
        )
        if (
            api_key
            and "*" not in api_key.scopes
            and required_scope not in api_key.scopes
        ):
            return False
        organization = active_organization(request)
        if not organization:
            return False
        membership = membership_for(request, organization)
        if not membership:
            return False
        if membership is True:
            request.organization = organization
            return True
        if ROLE_ORDER[membership.role] < ROLE_ORDER[self.required_role]:
            return False
        request.organization = organization
        return True


class HasDeveloperAccess(HasOrganizationAccess):
    required_role = "developer"


class HasAdminAccess(HasOrganizationAccess):
    required_role = "admin"


def require_scope(request, scope: str) -> bool:
    api_key = getattr(request, "api_key", None)
    return not api_key or "*" in api_key.scopes or scope in api_key.scopes
