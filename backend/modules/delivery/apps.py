from django.apps import AppConfig


class DeliveryConfig(AppConfig):
    name = "modules.delivery"
    label = "delivery"
    verbose_name = "Yetkazib berish"

    def ready(self):
        from . import listeners  # noqa: F401
