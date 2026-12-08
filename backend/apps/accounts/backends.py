import re
from typing import Any

from django.contrib.auth.backends import ModelBackend
from django.http import HttpRequest

from .models import User


def normalize_phone(value: str) -> str:
    return re.sub(r"[\s\-()]", "", value)


class IdentifierBackend(ModelBackend):
    """Sign in with a username (case-insensitive) or a phone number."""

    def authenticate(
        self,
        request: HttpRequest | None,
        username: str | None = None,
        password: str | None = None,
        **kwargs: Any,
    ) -> User | None:
        if not username or not password:
            return None
        user = User.objects.filter(username__iexact=username).first()
        if user is None:
            user = User.objects.filter(phone=normalize_phone(username)).first()
        if user is None:
            User().set_password(password)  # equalize timing for unknown identifiers
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
