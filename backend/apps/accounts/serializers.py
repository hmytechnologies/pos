import re
from typing import Any

from rest_framework import serializers

from .backends import normalize_phone
from .models import User
from .permissions import PERMISSION_CODES, Role, effective_permissions

PHONE_LIKE = re.compile(r"^[+0-9\s()-]+$")

USERNAME_FIELD = serializers.RegexField(
    r"^[\w.@+-]+$",
    max_length=150,
    error_messages={"invalid": "Letters, digits and @/./+/-/_ only."},
)


class LoginSerializer(serializers.Serializer[Any]):
    identifier = serializers.CharField(help_text="Username or phone number")
    password = serializers.CharField(trim_whitespace=False)


class SessionUserSerializer(serializers.ModelSerializer[User]):
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "role", "permissions"]

    def get_permissions(self, user: User) -> list[str]:
        return sorted(effective_permissions(user))


class UserSerializer(serializers.ModelSerializer[User]):
    effective_permissions = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "phone",
            "role",
            "is_active",
            "permission_grants",
            "permission_revokes",
            "discount_limit_pct",
            "effective_permissions",
            "last_login",
        ]
        read_only_fields = fields

    def get_effective_permissions(self, user: User) -> list[str]:
        return sorted(effective_permissions(user))


class _UserWriteSerializer(serializers.Serializer[Any]):
    phone = serializers.CharField(max_length=20, required=False, allow_null=True, allow_blank=True)
    role = serializers.ChoiceField(choices=Role.choices)
    permission_grants = serializers.ListField(
        child=serializers.ChoiceField(choices=PERMISSION_CODES), required=False
    )
    permission_revokes = serializers.ListField(
        child=serializers.ChoiceField(choices=PERMISSION_CODES), required=False
    )
    discount_limit_pct = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False
    )

    instance: User | None

    def validate_phone(self, value: str | None) -> str | None:
        if not value or not value.strip():
            return None
        phone = normalize_phone(value)
        if not phone.lstrip("+").isdigit() or not 9 <= len(phone.lstrip("+")) <= 15:
            raise serializers.ValidationError("Enter a valid phone number.")
        clash = User.objects.filter(phone=phone)
        if User.objects.filter(username__iexact=phone).exists():
            raise serializers.ValidationError("This phone number clashes with a username.")
        if getattr(self, "instance", None):
            clash = clash.exclude(pk=self.instance.pk)  # type: ignore[union-attr]
        if clash.exists():
            raise serializers.ValidationError("A user with this phone number already exists.")
        return phone

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        # A partial update compares against the stored list it leaves unchanged.
        current = self.instance
        grants = set(attrs.get("permission_grants", current.permission_grants if current else []))
        revokes = set(
            attrs.get("permission_revokes", current.permission_revokes if current else [])
        )
        if grants & revokes:
            raise serializers.ValidationError(
                {"permission_revokes": "A permission cannot be both granted and revoked."}
            )
        return attrs


class UserCreateSerializer(_UserWriteSerializer):
    username = USERNAME_FIELD
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_username(self, value: str) -> str:
        if PHONE_LIKE.match(value):
            # Sign-in tries usernames first; a phone-shaped username could shadow a phone.
            raise serializers.ValidationError("A username cannot look like a phone number.")
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("A user with this username already exists.")
        if User.objects.filter(phone=normalize_phone(value)).exists():
            raise serializers.ValidationError("This username clashes with a phone number.")
        return value


class UserUpdateSerializer(_UserWriteSerializer):
    role = serializers.ChoiceField(choices=Role.choices, required=False)


class PasswordResetSerializer(serializers.Serializer[Any]):
    password = serializers.CharField(trim_whitespace=False)
