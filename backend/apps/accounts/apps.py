from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"

    def ready(self) -> None:
        from . import schema  # noqa: F401  (registers the OpenAPI auth schemes)
