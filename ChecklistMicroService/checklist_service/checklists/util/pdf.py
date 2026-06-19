from django.template.loader import render_to_string
from xhtml2pdf import pisa
from io import BytesIO


def render_html_to_pdf(template_path, context):
    """
    Render Django template to HTML, then convert to PDF using xhtml2pdf.
    Returns bytes.
    """
    html_string = render_to_string(template_path, context)
    pdf_buffer = BytesIO()
    pisa.pisaDocument(BytesIO(html_string.encode("utf-8")), pdf_buffer)
    return pdf_buffer.getvalue()
