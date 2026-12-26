"""API root view for /api/v1/ (authenticated, deny-by-default)."""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def api_root_view(request: Request) -> Response:
    return Response(
        {
            "name": "StoneCrusher ERP API",
            "version": "v1",
            "status": "foundation",
        }
    )
