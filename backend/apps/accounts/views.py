from typing import Any

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.middleware.csrf import get_token
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import get_object_or_404
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .authentication import CsrfOnlyAuthentication
from .drf_permissions import Public, SignedIn, require
from .models import User
from .serializers import (
    LoginSerializer,
    PasswordResetSerializer,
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


__all__: list[Any] = []
