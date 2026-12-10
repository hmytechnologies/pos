from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.models import User
from apps.store.models import PaymentMethod
from apps.tax.models import TaxCategory

from .models import MONEY, Register, RegisterSession, SessionStatus

RATE: dict[str, Any] = {"max_digits": 6, "decimal_places": 4}


class RegisterSerializer(serializers.ModelSerializer[Register]):
    in_use = serializers.BooleanField(read_only=True, help_text="A session is open on this till.")

    class Meta:
        model = Register
        fields = ["id", "code", "name", "in_use"]
        read_only_fields = fields


class SessionCashierSerializer(serializers.ModelSerializer[User]):
    """Someone who opened a session, for the session history's cashier filter."""

    class Meta:
        model = User
        fields = ["id", "username"]
        read_only_fields = fields


class SessionOpenSerializer(serializers.Serializer[dict[str, Any]]):
    register = serializers.IntegerField(min_value=1)
    opening_float = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0)


class RegisterSessionSerializer(serializers.ModelSerializer[RegisterSession]):
    register_code = serializers.CharField(source="register.code", read_only=True)
    register_name = serializers.CharField(source="register.name", read_only=True)
    cashier_username = serializers.CharField(source="cashier.username", read_only=True)
    variance_approver_username = serializers.CharField(
        source="variance_approver.username",
        read_only=True,
        allow_null=True,
        default=None,
        help_text="Who accepted a variance above the threshold; null when none was needed.",
    )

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
            "expected_cash",
            "counted_cash",
            "variance",
            "close_note",
            "variance_approver_username",
        ]
        read_only_fields = fields
        extra_kwargs = {
            "expected_cash": {"help_text": "Set at close; null while open."},
            "counted_cash": {"help_text": "Set at close; null while open."},
            "variance": {"help_text": "Counted minus expected cash. Set at close."},
        }


class MethodTotalSerializer(serializers.Serializer[dict[str, Any]]):
    method = serializers.ChoiceField(choices=PaymentMethod.Type.choices)
    name = serializers.CharField()
    received = serializers.DecimalField(
        **MONEY, help_text="Applied to this session's sales (cash after change)."
    )
    reversed = serializers.DecimalField(**MONEY, help_text="Paid back by voids in this session.")
    net = serializers.DecimalField(**MONEY)


class TaxTotalSerializer(serializers.Serializer[dict[str, Any]]):
    tax_category = serializers.ChoiceField(choices=TaxCategory.choices)
    rate = serializers.DecimalField(**RATE)
    gross = serializers.DecimalField(
        **MONEY, help_text="VAT-inclusive, after discounts, of the sales made in this session."
    )
    vat = serializers.DecimalField(**MONEY)
    voided_gross = serializers.DecimalField(
        **MONEY, help_text="Of the sales voided in this session."
    )
    voided_vat = serializers.DecimalField(**MONEY)
    net_gross = serializers.DecimalField(**MONEY)
    net_vat = serializers.DecimalField(**MONEY)


class SessionFiguresSerializer(serializers.Serializer[dict[str, Any]]):
    """What a session took. A sale counts in the session that made it; a void, and the
    cash it paid back, in the session of whoever voided it (D16)."""

    opening_float = serializers.DecimalField(**MONEY)
    cash_received = serializers.DecimalField(
        **MONEY, help_text="Cash customers handed over, before change."
    )
    change_given = serializers.DecimalField(**MONEY)
    cash_voided = serializers.DecimalField(
        **MONEY, help_text="Cash paid back by voids done in this session."
    )
    expected_cash = serializers.DecimalField(
        **MONEY, help_text="Float + cash received - change given - cash voided."
    )
    sale_count = serializers.IntegerField(
        help_text="Sales made in this session, including any voided since."
    )
    sales_total = serializers.DecimalField(**MONEY)
    void_count = serializers.IntegerField(help_text="Voids done in this session.")
    voids_total = serializers.DecimalField(**MONEY)
    net_total = serializers.DecimalField(**MONEY, help_text="sales_total - voids_total.")
    by_method = MethodTotalSerializer(many=True)
    by_tax = TaxTotalSerializer(many=True)


class XReportQuerySerializer(serializers.Serializer[dict[str, Any]]):
    counted_cash = serializers.DecimalField(
        **MONEY,
        min_value=0,
        required=False,
        help_text="Optional: the cash counted so far. The report then gives the variance "
        "and whether closing with it needs a note and a manager's approval.",
    )


class XReportSerializer(SessionFiguresSerializer):
    """Running totals of an open session (FR-052). Reading it does not close anything."""

    session = serializers.IntegerField()
    register_code = serializers.CharField()
    cashier_username = serializers.CharField()
    opened_at = serializers.DateTimeField()
    generated_at = serializers.DateTimeField()
    variance_threshold = serializers.DecimalField(**MONEY)
    counted_cash = serializers.DecimalField(
        **MONEY, allow_null=True, help_text="As sent; null when not sent."
    )
    variance = serializers.DecimalField(
        **MONEY, allow_null=True, help_text="Counted minus expected; null without counted_cash."
    )
    needs_note = serializers.BooleanField(
        allow_null=True,
        help_text="The variance is above the threshold, so closing needs a note. "
        "Null without counted_cash.",
    )
    needs_approval = serializers.BooleanField(
        allow_null=True,
        help_text="Closing also needs a manager's register_variance approval, because the "
        "session's cashier cannot accept the variance themselves. Null without counted_cash.",
    )


class ClosingSummarySerializer(SessionFiguresSerializer):
    """The closing summary, frozen at close and printed on 80mm paper (fiscal-ready 8)."""

    store_name = serializers.CharField()
    branch_code = serializers.CharField()
    register_code = serializers.CharField()
    register_name = serializers.CharField()
    cashier = serializers.CharField(help_text="Username of the cashier.")
    opened_at = serializers.DateTimeField()
    closed_at = serializers.DateTimeField()
    counted_cash = serializers.DecimalField(**MONEY)
    variance = serializers.DecimalField(**MONEY)
    variance_threshold = serializers.DecimalField(**MONEY, help_text="As it was at close.")
    close_note = serializers.CharField(allow_blank=True)
    variance_approver = serializers.CharField(
        allow_blank=True, help_text="Username; empty when no approval was needed."
    )


class RegisterSessionDetailSerializer(RegisterSessionSerializer):
    summary = serializers.SerializerMethodField()

    class Meta(RegisterSessionSerializer.Meta):
        fields = [*RegisterSessionSerializer.Meta.fields, "summary"]
        read_only_fields = fields

    @extend_schema_field(ClosingSummarySerializer(allow_null=True))
    def get_summary(self, obj: RegisterSession) -> dict[str, Any] | None:
        """The closing summary of a closed session; null while it is open."""
        summary = getattr(obj, "summary", None) if obj.status == SessionStatus.CLOSED else None
        return None if summary is None else ClosingSummarySerializer(summary.data).data


class SessionCloseSerializer(serializers.Serializer[dict[str, Any]]):
    counted_cash = serializers.DecimalField(**MONEY, min_value=0)
    note = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        default="",
        help_text="Needed when the variance is above the threshold.",
    )
    approval = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        default="",
        help_text="When the X-report says needs_approval: token from POST /api/approvals "
        "(register_variance) for this session, count and note.",
    )


class SessionQuerySerializer(serializers.Serializer[dict[str, Any]]):
    """Session history filters. All are optional and combine with AND."""

    status = serializers.ChoiceField(choices=SessionStatus.choices, required=False)
    cashier = serializers.IntegerField(
        min_value=1,
        required=False,
        help_text="User id. Users who see only their own sessions get nothing for anyone else.",
    )
    register = serializers.IntegerField(min_value=1, required=False)
    date_from = serializers.DateField(required=False, help_text="First EAT day opened, inclusive.")
    date_to = serializers.DateField(required=False, help_text="Last EAT day opened, inclusive.")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        first, last = attrs.get("date_from"), attrs.get("date_to")
        if first and last and last < first:
            raise serializers.ValidationError({"date_to": ["Must not be before date_from."]})
        return attrs
