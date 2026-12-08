from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.drf_permissions import SignedIn
from apps.core.exceptions import Conflict
from apps.tax.services import NoTaxRateError

from . import services
from .serializers import QuoteRequestSerializer, QuoteSerializer


class CartQuoteView(APIView):
    """Stateless price of a cart (D8). Changes nothing; the till calls it after every edit."""

    permission_classes = [SignedIn]

    @extend_schema(
        request=QuoteRequestSerializer,
        responses={
            200: QuoteSerializer,
            409: OpenApiResponse(description="No tax rate is set for a product's tax category"),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = QuoteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        lines = [
            services.CartLineInput(product_id=line["product"], qty=line["qty"])
            for line in serializer.validated_data["lines"]
        ]
        try:
            result = services.quote(lines)
        except NoTaxRateError as exc:
            raise Conflict(f"{exc} Ask the owner to set it.") from exc
        return Response(QuoteSerializer(result).data)
