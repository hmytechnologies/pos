from rest_framework.authentication import SessionAuthentication
from rest_framework.request import Request


class SessionAuth401(SessionAuthentication):
    """Session auth that answers 401 (not 403) when there is no valid session."""

    def authenticate_header(self, request: Request) -> str:
        return "Session"


class CsrfOnlyAuthentication(SessionAuthentication):
    """For anonymous POSTs such as login: enforce CSRF, authenticate nobody."""

    def authenticate(self, request: Request) -> None:
        self.enforce_csrf(request)
        return None

    def authenticate_header(self, request: Request) -> str:
        return "Session"
