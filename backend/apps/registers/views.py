from dataclasses import asdict

from django.db.models import Exists, OuterRef
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import SignedIn
from apps.accounts.models import ApprovalAction, User
from apps.accounts.permissions import has_permission
from apps.core.dates import eat_day_bounds
from apps.core.exceptions import Conflict
from apps.core.pagination import Pagination, paginated
from apps.sales.serializers import ApprovalProblemSerializer
from apps.store.models import Setting

from . import services
from .models import Register, RegisterSession, SessionStatus
from .reports import session_report
from .serializers import (
    RegisterSerializer,
    RegisterSessionDetailSerializer,
    RegisterSessionSerializer,
    SessionCashierSerializer,
    SessionCloseSerializer,
    SessionOpenSerializer,
    SessionQuerySerializer,
    XReportQuerySerializer,
    XReportSerializer,
)


def _actor(request: Request) -> User:
    assert isinstance(request.user, User)
    return request.user


NO_SUCH_SESSION = OpenApiResponse(description="No such session, or not one of yours")


def _visible_session(request: Request, pk: int) -> RegisterSession:
    session = (
        services.visible_sessions(_actor(request)).select_related("summary").filter(pk=pk).first()
    )
    if session is None:
        raise NotFound("No such register session.")
    return session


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


class SessionCashierListView(APIView):
    """Who opened the sessions you can see, by username: the session history's cashier
    filter. Cashiers get only themselves."""

    permission_classes = [SignedIn]

    @extend_schema(
        operation_id="register_sessions_cashiers_list",
        responses=SessionCashierSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        sessions = services.visible_sessions(_actor(request))
        cashiers = User.objects.filter(pk__in=sessions.values("cashier")).order_by("username")
        return Response(SessionCashierSerializer(cashiers, many=True).data)


class SessionListView(APIView):
    permission_classes = [SignedIn]

    @extend_schema(
        operation_id="register_sessions_list",
        parameters=[SessionQuerySerializer],
        responses=paginated("PaginatedRegisterSessionList", RegisterSessionSerializer(many=True)),
    )
    def get(self, request: Request) -> Response:
        """Session history, newest first. Cashiers see only their own sessions; users with
        view_reports see everyone's."""
        query = SessionQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        sessions = services.visible_sessions(_actor(request))
        if "status" in params:
            sessions = sessions.filter(status=params["status"])
        if "cashier" in params:
            sessions = sessions.filter(cashier_id=params["cashier"])
        if "register" in params:
            sessions = sessions.filter(register_id=params["register"])
        if "date_from" in params:
            start, _ = eat_day_bounds(params["date_from"], params["date_from"])
            sessions = sessions.filter(opened_at__gte=start)
        if "date_to" in params:
            _, end = eat_day_bounds(params["date_to"], params["date_to"])
            sessions = sessions.filter(opened_at__lt=end)
        paginator = Pagination()
        page = paginator.paginate_queryset(sessions, request)
        return paginator.get_paginated_response(RegisterSessionSerializer(page, many=True).data)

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
        """Open a session on a till with the counted opening float (FR-050)."""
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


class SessionDetailView(APIView):
    """One session; a closed one comes with its closing summary, for reprinting."""

    permission_classes = [SignedIn]

    @extend_schema(responses={200: RegisterSessionDetailSerializer, 404: NO_SUCH_SESSION})
    def get(self, request: Request, pk: int) -> Response:
        return Response(RegisterSessionDetailSerializer(_visible_session(request, pk)).data)


class XReportView(APIView):
    """Running totals of an open session (FR-052); the session stays open. With
    counted_cash it also gives the variance the close screen shows."""

    permission_classes = [SignedIn]

    @extend_schema(
        parameters=[XReportQuerySerializer],
        responses={
            200: XReportSerializer,
            404: NO_SUCH_SESSION,
            409: OpenApiResponse(description="The session is closed; read its closing summary"),
        },
    )
    def get(self, request: Request, pk: int) -> Response:
        query = XReportQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        counted = query.validated_data.get("counted_cash")
        session = _visible_session(request, pk)
        if session.status == SessionStatus.CLOSED:
            raise Conflict("This session is closed. Its closing summary has the final figures.")
        report = session_report(session)
        threshold = Setting.load().variance_threshold
        variance = None if counted is None else counted - report.expected_cash
        needs_note = None if variance is None else services.needs_note(variance, threshold)
        body = {
            **asdict(report),
            "session": session.pk,
            "register_code": session.register.code,
            "cashier_username": session.cashier.username,
            "opened_at": session.opened_at,
            "generated_at": timezone.now(),
            "variance_threshold": threshold,
            "counted_cash": counted,
            "variance": variance,
            "needs_note": needs_note,
            "needs_approval": None
            if needs_note is None
            else needs_note and not has_permission(session.cashier, "approve"),
        }
        return Response(XReportSerializer(body).data)


class SessionCloseView(APIView):
    """Close your session with the counted cash (FR-053..055). It becomes read-only and
    its closing summary is frozen. A variance above the threshold needs a note and,
    unless you hold approve, a manager's register_variance approval."""

    permission_classes = [SignedIn]

    @extend_schema(
        request=SessionCloseSerializer,
        responses={
            200: RegisterSessionDetailSerializer,
            400: OpenApiResponse(description="Bad count, or a note is needed for the variance"),
            403: OpenApiResponse(
                ApprovalProblemSerializer,
                description="A manager's approval of the variance is needed (ask for a "
                "register_variance approval with POST /api/approvals and resend with its "
                "token), the token was refused, or the session is someone else's",
            ),
            404: NO_SUCH_SESSION,
            409: OpenApiResponse(description="The session is already closed"),
        },
    )
    def post(self, request: Request, pk: int) -> Response:
        serializer = SessionCloseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            services.close_session(
                _actor(request), pk, data["counted_cash"], data["note"], data["approval"]
            )
        except services.SessionNotFoundError as exc:
            raise NotFound(str(exc)) from exc
        except services.NotYourSessionError as exc:
            raise PermissionDenied(str(exc)) from exc
        except services.SessionConflictError as exc:
            raise Conflict(str(exc)) from exc
        except (
            services.VarianceApprovalRequiredError,
            services.VarianceApprovalInvalidError,
        ) as exc:
            code = (
                "approval_required"
                if isinstance(exc, services.VarianceApprovalRequiredError)
                else "approval_invalid"
            )
            problem = {
                "detail": str(exc),
                "code": code,
                "approvals": [
                    {
                        "action": ApprovalAction.REGISTER_VARIANCE,
                        "line": None,
                        "product": None,
                        "qty": None,
                        "sale_total": None,
                    }
                ],
            }
            return Response(
                ApprovalProblemSerializer(problem).data, status=status.HTTP_403_FORBIDDEN
            )
        return Response(RegisterSessionDetailSerializer(_visible_session(request, pk)).data)
