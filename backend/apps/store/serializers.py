from typing import Any

from django.core.validators import RegexValidator
from rest_framework import serializers

from .models import FiscalProviderConfig, PaymentMethod, Setting, Store


class FiscalProviderSerializer(serializers.ModelSerializer[FiscalProviderConfig]):
    label = serializers.CharField(source="get_provider_display", read_only=True)  # type: ignore[assignment]

    class Meta:
        model = FiscalProviderConfig
        fields = ["provider", "label"]


class StoreProfileSerializer(serializers.ModelSerializer[Store]):
    tin = serializers.CharField(
        max_length=9,
        allow_blank=True,
        required=False,
        validators=[RegexValidator(r"^[0-9]{9}$", "TIN must be exactly 9 digits.")],
    )
    fiscal_provider = FiscalProviderSerializer(read_only=True)

    class Meta:
        model = Store
        fields = [
            "legal_name",
            "trading_name",
            "address",
            "phone",
            "tin",
            "vat_registered",
            "vrn",
            "zra_registration_number",
            "jurisdiction",
            "fiscal_provider",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        merged = {
            "vat_registered": attrs.get(
                "vat_registered", getattr(self.instance, "vat_registered", False)
            ),
            "vrn": attrs.get("vrn", getattr(self.instance, "vrn", "")),
        }
        if merged["vat_registered"] and not merged["vrn"].strip():
            raise serializers.ValidationError({"vrn": ["VRN is required when VAT registered."]})
        return attrs


class SettingSerializer(serializers.ModelSerializer[Setting]):
    class Meta:
        model = Setting
        fields = [
            "receipt_header",
            "receipt_footer",
            "lipa_namba",
            "variance_threshold",
            "cashier_discount_limit_pct",
            "allow_negative_stock",
        ]
        extra_kwargs = {
            "variance_threshold": {"min_value": 0},
            "cashier_discount_limit_pct": {"min_value": 0, "max_value": 100},
        }


class PaymentMethodSerializer(serializers.ModelSerializer[PaymentMethod]):
    class Meta:
        model = PaymentMethod
        fields = ["id", "type", "name", "is_active"]
        read_only_fields = ["id", "type", "name"]
