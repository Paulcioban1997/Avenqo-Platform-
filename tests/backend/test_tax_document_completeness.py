from io import BytesIO
from docx import Document
from pypdf import PdfReader
from backend.app.services.tax_export_service import TaxExportService


def test_full_document_retains_all_rows_and_nested_values():
    service = TaxExportService(None)
    detail = {
        "preparatory_banner": "PREPARATORY DRAFT - ACCOUNTANT REVIEW REQUIRED",
        "title": "TEST ONLY - completeness", "fiscal_year": 2026,
        "authority": "TEST", "rule_version": "fixture-v1", "version": 3,
        "status": "draft", "currency_code": "CAD", "form_code": "TEST",
        "summary": {"slips": [{"name": f"TEST-{i}", "amount": "12299.28", "nested": {"evidence": f"source-{i}"}} for i in range(125)]},
        "missing_fields": [{"field": "tax_identifier", "label_en": "Missing identifier"}],
        "justifications": [{"basis": "TEST source imported"}],
    }
    pdf = PdfReader(BytesIO(service._build_pdf(detail, compact=False, locale="en")))
    assert len(pdf.pages) > 1
    text = "\n".join(page.extract_text() for page in pdf.pages)
    assert "TEST-124" in text and "source-124" in text and "12299.28" in text
    assert "Missing identifier" in text and "TEST source imported" in text
    document = Document(BytesIO(service._build_docx(detail)))
    word_text = "\n".join(cell.text for table in document.tables for row in table.rows for cell in row.cells)
    assert "TEST-124" in word_text and "source-124" in word_text
    assert "tax_identifier" in word_text
    assert "source-124" in service._build_txt(detail).decode("utf-8")
    detail["summary"]["untrusted_label"] = "<script>alert(1)</script>"
    html = service._build_word_preview(detail).decode("utf-8")
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "source-124" in html
