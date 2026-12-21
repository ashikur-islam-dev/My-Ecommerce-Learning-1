from django.apps import AppConfig


class CustomDesignConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.custom_design"
    label = "custom_design"
    verbose_name = "Custom Design"
