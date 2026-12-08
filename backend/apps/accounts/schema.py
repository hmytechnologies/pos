from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.openapi import AutoSchema


class SessionAuth401Scheme(OpenApiAuthenticationExtension):
    target_class = "apps.accounts.authentication.SessionAuth401"
    name = "sessionAuth"

    def get_security_definition(self, auto_schema: AutoSchema) -> dict[str, str]:
        return {"type": "apiKey", "in": "cookie", "name": "sessionid"}


class CsrfOnlyScheme(OpenApiAuthenticationExtension):
    target_class = "apps.accounts.authentication.CsrfOnlyAuthentication"
    name = "csrfOnly"

    def get_security_definition(self, auto_schema: AutoSchema) -> dict[str, str]:
        return {"type": "apiKey", "in": "cookie", "name": "csrftoken"}
