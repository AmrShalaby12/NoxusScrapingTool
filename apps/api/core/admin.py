from django.contrib import admin

from . import models


@admin.register(models.User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "is_platform_admin", "is_staff", "date_joined")
    search_fields = ("email", "username")


for model in [
    models.Organization,
    models.Membership,
    models.APIKey,
    models.Actor,
    models.ActorVersion,
    models.ActorInputSchema,
    models.ActorEnvironmentVariable,
    models.ActorRun,
    models.RunLog,
    models.Dataset,
    models.DatasetItem if hasattr(models, "DatasetItem") else models.Dataset,
    models.KeyValueStore,
    models.KeyValueRecord,
    models.StorageFile,
    models.Schedule,
    models.Webhook,
    models.WebhookDelivery,
    models.UsageEvent,
    models.UsageAggregate,
    models.Plan,
    models.Subscription,
    models.AuditLog,
]:
    try:
        admin.site.register(model)
    except admin.sites.AlreadyRegistered:
        pass
