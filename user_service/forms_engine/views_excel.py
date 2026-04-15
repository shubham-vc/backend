# forms/views_excel.py
from rest_framework.views import APIView
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework import status, permissions

from .excel_importer import excel_to_schema


class FormExcelPreviewAPIView(APIView):
    """
    POST /users/forms/excel/preview/
    multipart/form-data with "file": <excel>
    → returns: { "schema": { ... } }
    """

    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, *args, **kwargs):
        excel_file = request.FILES.get("file")
        if not excel_file:
            return Response(
                {"detail": "No file uploaded. Use 'file' field."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            schema = excel_to_schema(excel_file)
        except Exception as exc:
            return Response(
                {
                    "detail": "Failed to parse Excel file.",
                    "error": str(exc),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({"schema": schema}, status=status.HTTP_200_OK)
