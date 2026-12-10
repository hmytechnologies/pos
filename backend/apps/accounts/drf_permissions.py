"""DRF permission classes. Every endpoint must declare one; the default denies."""

from typing import Any

from rest_framework.permissions import SAFE_METHODS, AllowAny, BasePermission, IsAuthenticated
from rest_framework.request import Request

from .permissions import PERMISSION_CODES, has_permission


class Undeclared(BasePermission):
    """Default. An endpoint that forgets to declare its permission is denied."""

    def has_permission(self, request: Request, view: Any) -> bool:
        return False


class SignedIn(IsAuthenticated):
    code = None


class Public(AllowAny):
    code = None


_cache: dict[str, type[BasePermission]] = {}


def require(code: str) -> type[BasePermission]:
    """Permission class requiring the resolved permission `code`."""
    if code not in PERMISSION_CODES:
        raise ValueError(f"Unknown permission code {code!r}")
    if code not in _cache:

        class Required(BasePermission):
            def has_permission(self, request: Request, view: Any) -> bool:
                user = request.user
                return bool(user and user.is_authenticated and has_permission(user, code))

        Required.code = code  # type: ignore[attr-defined]
        Required.__name__ = f"Require_{code}"
        _cache[code] = Required
    return _cache[code]


_writes_cache: dict[str, type[BasePermission]] = {}


def require_for_writes(code: str) -> type[BasePermission]:
    """Any signed-in user may read (GET, HEAD, OPTIONS); other methods need `code`."""
    if code not in PERMISSION_CODES:
        raise ValueError(f"Unknown permission code {code!r}")
    if code not in _writes_cache:
        required = require(code)

        class RequiredForWrites(BasePermission):
            def has_permission(self, request: Request, view: Any) -> bool:
                if request.method in SAFE_METHODS:
                    return bool(request.user and request.user.is_authenticated)
                return required().has_permission(request, view)

        RequiredForWrites.code = code  # type: ignore[attr-defined]
        RequiredForWrites.reads_signed_in = True  # type: ignore[attr-defined]
        RequiredForWrites.__name__ = f"RequireForWrites_{code}"
        _writes_cache[code] = RequiredForWrites
    return _writes_cache[code]


__all__ = ["Public", "SignedIn", "Undeclared", "require", "require_for_writes"]
