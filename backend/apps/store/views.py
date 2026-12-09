from drf_spectacular.utils import extend_schema
from rest_framework.generics import get_object_or_404
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import SignedIn, require
from apps.accounts.models import User

from . import services
from .models import FiscalProviderConfig, PaymentMethod, Setting, Store
from .serializers import PaymentMethodSerializer, SettingSerializer, StoreProfileSerializer


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)
    return request.user


class StoreProfileView(APIView):
    permission_classes = [require("manage_settings")]

    def _data(self, store: Store) -> Response:
        store.fiscal_provider = FiscalProviderConfig.load()  # type: ignore[attr-defined]
        return Response(StoreProfileSerializer(store).data)

    @extend_schema(responses=StoreProfileSerializer)
    def get(self, request: Request) -> Response:
        return self._data(Store.load())

    @extend_schema(request=StoreProfileSerializer, responses=StoreProfileSerializer)
    def patch(self, request: Request) -> Response:
        store = Store.load()
        serializer = StoreProfileSerializer(store, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changes = {k: v for k, v in serializer.validated_data.items()}
        updated = services.update_row(
            _actor(request), store, changes, action="store.update", check=services.check_vrn
        )
        return self._data(updated)


class SettingsView(APIView):
    permission_classes = [require("manage_settings")]

    @extend_schema(responses=SettingSerializer)
    def get(self, request: Request) -> Response:
        return Response(SettingSerializer(Setting.load()).data)

    @extend_schema(request=SettingSerializer, responses=SettingSerializer)
    def patch(self, request: Request) -> Response:
        current = Setting.load()
        serializer = SettingSerializer(current, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = services.update_row(
            _actor(request), current, dict(serializer.validated_data), action="settings.update"
        )
        return Response(SettingSerializer(updated).data)


class PaymentMethodListView(APIView):
    """Any signed-in user may read which methods are active, so the till offers only those."""

    permission_classes = [SignedIn]

    @extend_schema(responses=PaymentMethodSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(PaymentMethodSerializer(PaymentMethod.objects.all(), many=True).data)


class PaymentMethodDetailView(APIView):
    permission_classes = [require("manage_settings")]

    @extend_schema(request=PaymentMethodSerializer, responses=PaymentMethodSerializer)
    def patch(self, request: Request, pk: int) -> Response:
        method = get_object_or_404(PaymentMethod, pk=pk)
        serializer = PaymentMethodSerializer(method, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if "is_active" in serializer.validated_data:
            method = services.set_payment_method_active(
                _actor(request), method, serializer.validated_data["is_active"]
            )
        return Response(PaymentMethodSerializer(method).data)
