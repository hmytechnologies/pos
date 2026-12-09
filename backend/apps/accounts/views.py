import math
from typing import Any

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.middleware.csrf import get_token
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import PriceTier
from apps.registers.services import variance_approval_payload

from . import approvals, services
from .authentication import CsrfOnlyAuthentication
from .drf_permissions import Public, SignedIn, require
from .models import ApprovalAction, User
from .serializers import (
    ApprovalRequestSerializer,
    ApprovalSerializer,
    ApproverSerializer,
    LoginSerializer,
    PasswordResetSerializer,
    PinSetSerializer,
    SessionUserSerializer,
    UserCreateSerializer,
    UserSerializer,
    UserUpdateSerializer,
)


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)
    return request.user


class CsrfView(APIView):
    """Sets the csrftoken cookie for the SPA. Call once before the first POST."""

    permission_classes = [Public]
    authentication_classes: list[type] = []

    @extend_schema(responses={204: None})
    def get(self, request: Request) -> Response:
        get_token(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class LoginView(APIView):
    permission_classes = [Public]
    authentication_classes = [CsrfOnlyAuthentication]

    @extend_schema(
        request=LoginSerializer,
        responses={
            200: SessionUserSerializer,
            400: OpenApiResponse(description="Invalid credentials"),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request._request,
            username=serializer.validated_data["identifier"],
            password=serializer.validated_data["password"],
        )
        if user is None:
            return Response({"detail": "Invalid credentials"}, status=status.HTTP_400_BAD_REQUEST)
        login(request._request, user)
        return Response(SessionUserSerializer(user).data)


class LogoutView(APIView):
    permission_classes = [SignedIn]

    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """The signed-in user and their resolved permissions. Not for polling (D2)."""

    permission_classes = [SignedIn]

    @extend_schema(responses=SessionUserSerializer)
    def get(self, request: Request) -> Response:
        return Response(SessionUserSerializer(_actor(request)).data)


class UserListCreateView(APIView):
    permission_classes = [require("manage_users")]

    @extend_schema(responses=UserSerializer(many=True))
    def get(self, request: Request) -> Response:
        return Response(UserSerializer(User.objects.order_by("username"), many=True).data)

    @extend_schema(request=UserCreateSerializer, responses={201: UserSerializer})
    def post(self, request: Request) -> Response:
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.create_user(_actor(request), **serializer.validated_data)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    permission_classes = [require("manage_users")]

    def _get(self, pk: int) -> User:
        return get_object_or_404(User, pk=pk)

    @extend_schema(responses=UserSerializer)
    def get(self, request: Request, pk: int) -> Response:
        return Response(UserSerializer(self._get(pk)).data)

    @extend_schema(request=UserUpdateSerializer, responses=UserSerializer)
    def patch(self, request: Request, pk: int) -> Response:
        user = self._get(pk)
        serializer = UserUpdateSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = services.update_user(_actor(request), user, **serializer.validated_data)
        return Response(UserSerializer(user).data)


class _UserActionView(APIView):
    permission_classes = [require("manage_users")]

    def _user(self, pk: int) -> User:
        try:
            return User.objects.get(pk=pk)
        except User.DoesNotExist:
            raise NotFound from None


class UserDeactivateView(_UserActionView):
    @extend_schema(request=None, responses=UserSerializer)
    def post(self, request: Request, pk: int) -> Response:
        actor = _actor(request)
        user = services.set_active(
            actor, self._user(pk), False, keep_session_key=request.session.session_key
        )
        if user.pk == actor.pk:
            logout(request._request)
        return Response(UserSerializer(user).data)


class UserActivateView(_UserActionView):
    @extend_schema(request=None, responses=UserSerializer)
    def post(self, request: Request, pk: int) -> Response:
        user = services.set_active(_actor(request), self._user(pk), True)
        return Response(UserSerializer(user).data)


class UserResetPasswordView(_UserActionView):
    @extend_schema(request=PasswordResetSerializer, responses={204: None})
    def post(self, request: Request, pk: int) -> Response:
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        actor = _actor(request)
        user = services.reset_password(actor, self._user(pk), serializer.validated_data["password"])
        if user.pk == actor.pk:
            update_session_auth_hash(request._request, user)  # keep the owner signed in
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserResetPinView(_UserActionView):
    """Owner only: clear a user's PIN and lift a lockout; they then set a new one."""

    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request, pk: int) -> Response:
        services.reset_pin(_actor(request), self._user(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class OwnPinView(APIView):
    """Set your own approval PIN (4–6 digits). Needs your password."""

    permission_classes = [require("approve")]

    @extend_schema(request=PinSetSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = PinSetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        approvals.set_own_pin(_actor(request), **serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ApproverListView(APIView):
    """Who can approve at the till: active users with a PIN, for the PIN prompt."""

    permission_classes = [SignedIn]

    @extend_schema(responses=ApproverSerializer(many=True))
    def get(self, request: Request) -> Response:
        rows = [
            {"id": u.pk, "username": u.username, "actions": actions}
            for u, actions in approvals.approvers()
        ]
        return Response(ApproverSerializer(rows, many=True).data)


class ApprovalCreateView(APIView):
    """A manager approves one discount, price override, void, register variance or stock
    adjustment with their PIN (D4).

    Five wrong PINs within 5 minutes lock that manager's PIN for 15 minutes.
    """

    permission_classes = [SignedIn]

    @extend_schema(
        request=ApprovalRequestSerializer,
        responses={
            201: ApprovalSerializer,
            403: OpenApiResponse(
                description="Wrong PIN, no PIN set, or the user cannot approve this"
            ),
            429: OpenApiResponse(description="The approver's PIN is locked; see Retry-After"),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = ApprovalRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        action = data["action"]
        product = data.get("product")
        target = approvals.Target(
            product=product,
            qty=data.get("qty"),
            sale_total=data.get("sale_total"),
            price_tier=(data.get("price_tier") or PriceTier.RETAIL) if product else None,
        )
        if action == ApprovalAction.VOID_SALE:
            v = data["void"]
            payload = approvals.void_payload(v["sale"], v["reason"])
        elif action == ApprovalAction.STOCK_ADJUST:
            a = data["adjustment"]
            payload = approvals.adjustment_payload(
                a["product"],
                a.get("counted_qty"),
                a.get("expected_qty"),
                a.get("delta"),
                a["reason"],
                a["note"],
            )
        elif action == ApprovalAction.REGISTER_VARIANCE:
            r = data["variance"]
            payload = variance_approval_payload(
                _actor(request), r["session"], r["counted_cash"], r["note"]
            )
        elif action == ApprovalAction.DISCOUNT_ABOVE_LIMIT:
            d = data["discount"]
            payload = approvals.discount_payload(target, d["kind"], d["value"], d["reason"])
        else:
            o = data["price_override"]
            payload = approvals.price_override_payload(target, o["unit_price"], o["reason"])
        try:
            issued = approvals.grant(
                _actor(request),
                approver_id=data["approver"],
                pin=data["pin"],
                action=action,
                payload=payload,
            )
        except approvals.ApprovalRefusedError as exc:
            raise PermissionDenied(str(exc)) from exc
        except approvals.PinLockedError as exc:
            wait = max(1, math.ceil((exc.until - timezone.now()).total_seconds()))
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(wait)},
            )
        approval = issued.approval
        body = {
            "token": issued.token,
            "action": approval.action,
            "approver": approval.approver.pk,
            "approver_username": approval.approver.username,
            "expires_at": approval.expires_at,
        }
        return Response(ApprovalSerializer(body).data, status=status.HTTP_201_CREATED)


__all__: list[Any] = []
