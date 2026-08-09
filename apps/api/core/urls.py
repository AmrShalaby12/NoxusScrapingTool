from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import refresh_views, views

router = DefaultRouter()
router.register("schedules", views.ScheduleViewSet, basename="schedule")
router.register("webhooks", views.WebhookViewSet, basename="webhook")

urlpatterns = [
    path("auth/register", views.RegisterView.as_view()),
    path("auth/login", views.LoginView.as_view()),
    path("auth/refresh", views.RefreshView.as_view()),
    path("auth/logout", views.LogoutView.as_view()),
    path("me", views.MeView.as_view()),
    path("organizations", views.OrganizationListView.as_view()),
    path(
        "organizations/<uuid:organization_id>/members",
        views.OrganizationMemberView.as_view(),
    ),
    path("api-keys", views.APIKeyView.as_view()),
    path("api-keys/<uuid:pk>", views.APIKeyDetailView.as_view()),
    path("store", views.StoreListView.as_view()),
    path("store/home", views.StoreHomeView.as_view()),
    path("actors", views.ActorListView.as_view()),
    path("actors/<slug:slug>", views.ActorDetailView.as_view()),
    path("actors/<slug:slug>/versions", views.ActorVersionView.as_view()),
    path("actors/<slug:slug>/runs", views.ActorRunListView.as_view()),
    path("actors/<slug:slug>/reviews", views.ActorReviewView.as_view()),
    path(
        "actors/<slug:slug>/browser-captures",
        views.BrowserCaptureStartView.as_view(),
    ),
    path(
        "browser-captures/<uuid:capture_id>/complete",
        views.BrowserCaptureCompleteView.as_view(),
    ),
    path("runs", views.RunListView.as_view()),
    path("runs/<uuid:pk>", views.RunDetailView.as_view()),
    path("runs/<uuid:run_id>/abort", views.RunAbortView.as_view()),
    path("runs/<uuid:run_id>/retry", views.RunRetryView.as_view()),
    path("runs/<uuid:run_id>/logs", views.RunLogView.as_view()),
    path("runs/<uuid:run_id>/dataset", views.RunDatasetView.as_view()),
    # Re-data-entry: keep an imported list of people up to date.
    path("contact-lists", refresh_views.ContactListView.as_view()),
    path("contact-lists/<uuid:pk>", refresh_views.ContactListDetailView.as_view()),
    path(
        "contact-lists/<uuid:list_id>/import",
        refresh_views.ContactImportView.as_view(),
    ),
    path(
        "contact-lists/<uuid:list_id>/contacts",
        refresh_views.ContactPageView.as_view(),
    ),
    path("contacts/<uuid:contact_id>/erase", refresh_views.ContactEraseView.as_view()),
    path("refresh-runs", refresh_views.RefreshRunListView.as_view()),
    path("refresh-runs/<uuid:pk>", refresh_views.RefreshRunDetailView.as_view()),
    path(
        "refresh-runs/<uuid:run_id>/local-session",
        refresh_views.RefreshLocalSessionView.as_view(),
    ),
    path(
        "refresh-runs/<uuid:run_id>/collect-local",
        refresh_views.RefreshLocalCollectView.as_view(),
    ),
    path("refresh-runs/<uuid:run_id>/next", refresh_views.RefreshNextView.as_view()),
    path("refresh-runs/<uuid:run_id>/skip", refresh_views.RefreshSkipView.as_view()),
    path(
        "refresh-runs/<uuid:run_id>/changes",
        refresh_views.RefreshChangeView.as_view(),
    ),
    # Must stay last: this matches pause/resume/cancel and would otherwise
    # swallow the named routes above.
    path(
        "refresh-runs/<uuid:run_id>/<str:action>",
        refresh_views.RefreshControlView.as_view(),
    ),
    path(
        "contact-changes/<uuid:change_id>/approve",
        refresh_views.ContactChangeApproveView.as_view(),
    ),
    path("datasets", views.DatasetListView.as_view()),
    path("datasets/<uuid:dataset_id>/items", views.DatasetItemsView.as_view()),
    path("datasets/<uuid:dataset_id>/export", views.DatasetExportView.as_view()),
    path("usage", views.UsageView.as_view()),
    path("billing/plans", views.BillingPlanView.as_view()),
    path("billing/subscription", views.BillingSubscriptionView.as_view()),
    path("dashboard", views.DashboardView.as_view()),
    path("admin/overview", views.PlatformAdminOverviewView.as_view()),
    path("health", views.HealthView.as_view()),
    path("ready", views.ReadyView.as_view()),
    path("metrics", views.MetricsView.as_view()),
    path("", include(router.urls)),
]
