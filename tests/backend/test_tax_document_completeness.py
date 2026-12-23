from io import BytesIO
from docx import Document
from pypdf import PdfReader
from backend.app.services.tax_export_service import TaxExportService
from backend.app.services.tax_document_presentation import presentation_rows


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


def test_presentation_labels_locale_missing_values_and_machine_export_stability():
    detail = {"summary": {"legal_name": "Synthetic Test Inc.", "business_number_masked": None,
                          "gl_revenue": 1357.25, "imported_unposted_sales": 0,
                          "unknown_future_field": "001234", "sensitive_raw": "excluded"}}
    fr = dict(presentation_rows(detail, "fr-CA"))
    en = dict(presentation_rows(detail, "en"))
    assert fr["Revenus du Grand Livre"] == "1 357,25"
    assert en["General Ledger revenue"] == "1,357.25"
    assert fr["Numéro d’entreprise fédéral (masqué)"] == "Non renseigné"
    assert en["Unknown future field"] == "001234"
    assert all("_" not in label for label in fr)
    assert "excluded" not in fr.values()
    from backend.app.services.tax_export_service import _flatten_rows
    assert dict(_flatten_rows(detail))["gl_revenue"] == "1357.25"
