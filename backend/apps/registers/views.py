from django.db.models import Exists, OuterRef
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import SignedIn
from apps.accounts.models import User
from apps.core.exceptions import Conflict

from . import services
from .models import Register, RegisterSession, SessionStatus
from .serializers import RegisterSerializer, RegisterSessionSerializer, SessionOpenSerializer


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)
    return request.user


class RegisterListView(APIView):
    """Active tills, for choosing one when opening a session."""

    permission_classes = [SignedIn]

    @extend_schema(responses=RegisterSerializer(many=True))
    def get(self, request: Request) -> Response:
        open_here = RegisterSession.objects.filter(
            register=OuterRef("pk"), status=SessionStatus.OPEN
        )
        tills = Register.objects.filter(is_active=True).annotate(in_use=Exists(open_here))
        return Response(RegisterSerializer(tills, many=True).data)


class SessionOpenView(APIView):
    permission_classes = [SignedIn]

    @extend_schema(
        request=SessionOpenSerializer,
        responses={
            201: RegisterSessionSerializer,
            409: OpenApiResponse(
                description="You already have an open session, or the till is in use"
            ),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = SessionOpenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            session = services.open_session(
                _actor(request),
                serializer.validated_data["register"],
                serializer.validated_data["opening_float"],
            )
        except services.SessionConflictError as exc:
            raise Conflict(str(exc)) from exc
        session = RegisterSession.objects.select_related("register", "cashier").get(pk=session.pk)
        return Response(RegisterSessionSerializer(session).data, status=status.HTTP_201_CREATED)


class CurrentSessionView(APIView):
    """The signed-in user's open session. 404 means the POS screen must open one first."""

    permission_classes = [SignedIn]

    @extend_schema(
        responses={
            200: RegisterSessionSerializer,
            404: OpenApiResponse(description="No open register session"),
        }
    )
    def get(self, request: Request) -> Response:
        session = services.current_session(_actor(request))
        if session is None:
            raise NotFound("No open register session.")
        return Response(RegisterSessionSerializer(session).data)
