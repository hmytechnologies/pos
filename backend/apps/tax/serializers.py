from decimal import Decimal

from rest_framework import serializers

from apps.store.models import Jurisdiction

from .models import FiscalTaxCodeMap, TaxCategory, TaxRate


class TaxRateSerializer(serializers.ModelSerializer[TaxRate]):
    class Meta:
        model = TaxRate
        fields = ["id", "jurisdiction", "category", "rate", "effective_from", "effective_to"]
        read_only_fields = ["id", "effective_to"]
        validators: list[object] = []  # overlaps are checked in services.add_rate
        extra_kwargs = {"rate": {"min_value": 0, "max_value": 100}}


class TaxRateQuerySerializer(serializers.Serializer[dict[str, str]]):
    jurisdiction = serializers.ChoiceField(choices=Jurisdiction.choices, required=False)
    category = serializers.ChoiceField(choices=TaxCategory.choices, required=False)


class FiscalTaxCodeSerializer(serializers.ModelSerializer[FiscalTaxCodeMap]):
    class Meta:
        model = FiscalTaxCodeMap
        fields = ["authority", "category", "code"]


class TaxRateUpdateSerializer(serializers.Serializer[dict[str, Decimal]]):
    rate = serializers.DecimalField(max_digits=6, decimal_places=4, min_value=0, max_value=100)
