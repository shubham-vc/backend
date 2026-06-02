from django.template.loader import render_to_string
from weasyprint import HTML
from io import BytesIO


def render_html_to_pdf(template_path, context):
    """
    Render Django template to HTML, then convert to PDF using WeasyPrint.
    Returns bytes.
    """
    html_string = render_to_string(template_path, context)
    pdf_buffer = BytesIO()
    HTML(string=html_string).write_pdf(pdf_buffer)
    return pdf_buffer.getvalue()