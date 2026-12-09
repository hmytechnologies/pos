import re
from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.catalog.models import PriceTier
from apps.inventory.models import AdjustmentReason
from apps.sales.pricing import DiscountKind, is_whole_tzs

from .approvals import APPROVAL_TTL, PIN_PATTERN
from .backends import normalize_phone
from .models import ApprovalAction, User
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


def _has_pin(user: User) -> bool:
    return bool(user.pin_hash)


class SessionUserSerializer(serializers.ModelSerializer[User]):
    permissions = serializers.SerializerMethodField()
    has_pin = serializers.SerializerMethodField(help_text="Whether an approval PIN is set.")

    class Meta:
        model = User
        fields = ["id", "username", "role", "permissions", "has_pin"]

    def get_permissions(self, user: User) -> list[str]:
        return sorted(effective_permissions(user))

    def get_has_pin(self, user: User) -> bool:
        return _has_pin(user)


class UserSerializer(serializers.ModelSerializer[User]):
    effective_permissions = serializers.SerializerMethodField()
    has_pin = serializers.SerializerMethodField(help_text="Whether an approval PIN is set.")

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
            "has_pin",
            "pin_locked_until",
            "last_login",
        ]
        read_only_fields = fields

    def get_effective_permissions(self, user: User) -> list[str]:
        return sorted(effective_permissions(user))

    def get_has_pin(self, user: User) -> bool:
        return _has_pin(user)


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


PIN_FIELD = serializers.RegexField(
    PIN_PATTERN,
    trim_whitespace=False,
    error_messages={"invalid": "A PIN is 4 to 6 digits."},
)


class PinSetSerializer(serializers.Serializer[Any]):
    password = serializers.CharField(trim_whitespace=False, help_text="Your current password.")
    pin = PIN_FIELD


_MONEY: dict[str, Any] = {"max_digits": 14, "decimal_places": 2}


class DiscountSpecSerializer(serializers.Serializer[Any]):
    kind = serializers.ChoiceField(choices=DiscountKind.choices)
    value = serializers.DecimalField(
        **_MONEY,
        min_value=Decimal("0.01"),
        help_text="Percent: up to 100, 2 decimals. Amount: whole TZS.",
    )
    reason = serializers.CharField(
        max_length=200, help_text='Free text; the till may offer presets such as "Damaged".'
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["kind"] == DiscountKind.PERCENT and attrs["value"] > 100:
            raise serializers.ValidationError({"value": ["A discount cannot be more than 100%."]})
        if attrs["kind"] == DiscountKind.AMOUNT and not is_whole_tzs(attrs["value"]):
            raise serializers.ValidationError({"value": ["Enter the discount in whole shillings."]})
        return attrs


class PriceOverrideSpecSerializer(serializers.Serializer[Any]):
    unit_price = serializers.DecimalField(**_MONEY, min_value=Decimal("0.01"))
    reason = serializers.CharField(max_length=200)


class VoidSpecSerializer(serializers.Serializer[Any]):
    sale = serializers.IntegerField(min_value=1, help_text="Id of the sale to void.")
    reason = serializers.CharField(max_length=200)


class VarianceSpecSerializer(serializers.Serializer[Any]):
    session = serializers.IntegerField(
        min_value=1,
        help_text="Id of your open session. The approval also covers its expected cash as of "
        "now, so a sale or void before the close makes it fail.",
    )
    counted_cash = serializers.DecimalField(**_MONEY, min_value=0)
    note = serializers.CharField(max_length=500, help_text="Why the cash is over or short.")


class AdjustmentSpecSerializer(serializers.Serializer[Any]):
    product = serializers.IntegerField(min_value=1, help_text="Id of the product to adjust.")
    counted_qty = serializers.DecimalField(
        max_digits=12, decimal_places=3, min_value=Decimal(0), required=False, allow_null=True
    )
    expected_qty = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        required=False,
        allow_null=True,
        help_text="With `counted_qty`: the qty the stock showed when counting. The stock "
        "changes by counted − expected, so sales since the count are kept.",
    )
    delta = serializers.DecimalField(
        max_digits=12, decimal_places=3, required=False, allow_null=True
    )
    reason = serializers.ChoiceField(choices=AdjustmentReason.choices)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if (attrs.get("counted_qty") is None) == (attrs.get("delta") is None):
            raise serializers.ValidationError(
                {"counted_qty": ["Give either the counted qty or the change (delta)."]}
            )
        if (attrs.get("counted_qty") is None) != (attrs.get("expected_qty") is None):
            raise serializers.ValidationError(
                {"expected_qty": ["Send expected_qty with counted_qty, and not with delta."]}
            )
        return attrs


class ApprovalRequestSerializer(serializers.Serializer[Any]):
    """What the manager approves must match, value for value, what the till then sends
    with the cart or the void: the same product, discount, price or sale, and reason."""

    approver = serializers.IntegerField(min_value=1, help_text="User id from GET /api/approvers.")
    pin = PIN_FIELD
    action = serializers.ChoiceField(choices=ApprovalAction.choices)
    product = serializers.IntegerField(
        min_value=1,
        required=False,
        allow_null=True,
        help_text="The cart line's product. Leave out for a discount on the whole sale.",
    )
    qty = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        required=False,
        allow_null=True,
        help_text="The cart line's qty, with `product`.",
    )
    sale_total = serializers.DecimalField(
        **_MONEY,
        required=False,
        allow_null=True,
        help_text="For a sale discount: the total before it, as the 403 from the quote lists it.",
    )
    price_tier = serializers.ChoiceField(
        choices=PriceTier.choices,
        required=False,
        allow_null=True,
        help_text="The sale's price tier, with `product`, as the 403 from the quote lists it. "
        "Left out: retail.",
    )
    discount = DiscountSpecSerializer(required=False, allow_null=True)
    price_override = PriceOverrideSpecSerializer(required=False, allow_null=True)
    void = VoidSpecSerializer(
        required=False,
        allow_null=True,
        help_text="For a void_sale approval: the sale and the reason, as the void request "
        "sends them. Nothing else is given with it.",
    )
    variance = VarianceSpecSerializer(
        required=False,
        allow_null=True,
        help_text="For a register_variance approval: the session, counted cash and note, as "
        "the close request sends them. Nothing else is given with it.",
    )

    adjustment = AdjustmentSpecSerializer(
        required=False,
        allow_null=True,
        help_text="For a stock_adjust approval: the product, counted qty or delta, reason and "
        "note, as the adjustment request sends them. Nothing else is given with it.",
    )

    # Actions approved with one spec of their own: the spec's field and what it holds.
    OWN_SPEC = {
        ApprovalAction.VOID_SALE: ("void", "the sale and the reason"),
        ApprovalAction.REGISTER_VARIANCE: ("variance", "the session, count and note"),
        ApprovalAction.STOCK_ADJUST: ("adjustment", "the product, qty and reason"),
    }
    FIELDS = (
        "product",
        "qty",
        "sale_total",
        "price_tier",
        "discount",
        "price_override",
        "void",
        "variance",
        "adjustment",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        own = self.OWN_SPEC.get(attrs["action"])
        if own is not None:
            spec, need = own
            if attrs.get(spec) is None:
                raise serializers.ValidationError({spec: [f"Give {need}."]})
            for name in self.FIELDS:
                if name != spec and attrs.get(name) is not None:
                    raise serializers.ValidationError(
                        {name: [f"A {attrs['action']} approval gives only `{spec}`."]}
                    )
            return attrs
        for action, (spec, _) in self.OWN_SPEC.items():
            if attrs.get(spec) is not None:
                raise serializers.ValidationError(
                    {spec: [f"Only a {action.value} approval gives `{spec}`."]}
                )
        discount, override = attrs.get("discount"), attrs.get("price_override")
        if attrs.get("product") is not None:
            if attrs.get("qty") is None:
                raise serializers.ValidationError({"qty": ["Give the line's qty."]})
            if attrs.get("sale_total") is not None:
                raise serializers.ValidationError(
                    {"sale_total": ["Only a sale discount has a sale total."]}
                )
        elif attrs.get("sale_total") is None:
            raise serializers.ValidationError(
                {"product": ["Give the product and qty, or the sale total."]}
            )
        elif attrs.get("price_tier") is not None:
            raise serializers.ValidationError(
                {"price_tier": ["Only a cart line approval has a price tier."]}
            )
        if attrs["action"] == ApprovalAction.DISCOUNT_ABOVE_LIMIT:
            if discount is None:
                raise serializers.ValidationError({"discount": ["Give the discount to approve."]})
            if override is not None:
                raise serializers.ValidationError(
                    {"price_override": ["Approve a price override separately."]}
                )
        else:
            if override is None:
                raise serializers.ValidationError(
                    {"price_override": ["Give the price to approve."]}
                )
            if attrs.get("product") is None:
                raise serializers.ValidationError({"product": ["Give the product."]})
            if discount is not None:
                raise serializers.ValidationError({"discount": ["Approve a discount separately."]})
        return attrs


class ApprovalSerializer(serializers.Serializer[Any]):
    token = serializers.CharField(
        help_text="Send it with the discount, price override, void, register close or stock "
        "adjustment it "
        "approves. Single use; "
        f"expires after {APPROVAL_TTL.seconds // 60} minutes."
    )
    action = serializers.ChoiceField(choices=ApprovalAction.choices)
    approver = serializers.IntegerField()
    approver_username = serializers.CharField()
    expires_at = serializers.DateTimeField()


class ApproverSerializer(serializers.Serializer[Any]):
    id = serializers.IntegerField()
    username = serializers.CharField()
    actions = serializers.ListField(
        child=serializers.ChoiceField(choices=ApprovalAction.choices),
        help_text="What this user can approve.",
    )
