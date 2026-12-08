from typing import Any

from rest_framework import serializers

from .models import Register, RegisterSession


class RegisterSerializer(serializers.ModelSerializer[Register]):
    in_use = serializers.BooleanField(read_only=True, help_text="A session is open on this till.")

    class Meta:
        model = Register
        fields = ["id", "code", "name", "in_use"]
        read_only_fields = fields


class SessionOpenSerializer(serializers.Serializer[dict[str, Any]]):
    register = serializers.IntegerField(min_value=1)
    opening_float = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0)


class RegisterSessionSerializer(serializers.ModelSerializer[RegisterSession]):
    register_code = serializers.CharField(source="register.code", read_only=True)
    register_name = serializers.CharField(source="register.name", read_only=True)
    cashier_username = serializers.CharField(source="cashier.username", read_only=True)

    class Meta:
        model = RegisterSession
        fields = [
            "id",
            "register",
            "register_code",
            "register_name",
            "cashier",
            "cashier_username",
            "opening_float",
            "status",
            "opened_at",
            "closed_at",
        ]
        read_only_fields = fields
