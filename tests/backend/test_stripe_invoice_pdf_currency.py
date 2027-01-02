"""PDF integration tests, using fictitious persisted invoice-shaped records."""
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pypdf import PdfReader

from backend.app.services.invoice_fiscal_service import InvoiceFiscalService


def pdf_text(data):
    return '\n'.join(page.extract_text() for page in PdfReader(BytesIO(data)).pages)


@pytest.mark.parametrize(('currency', 'minor', 'invoice_text', 'summary_text'), [
    ('CAD', 6999, '69,99 CAD', '69.99 CAD'),
    ('JPY', 123456, '123 456 JPY', '123,456 JPY'),
    ('ISK', 500, '5 ISK', '5 ISK'),
    ('UGX', 500, '5 UGX', '5 UGX'),
])
def test_pdf_invoice_and_summaries_preserve_provider_amount(currency, minor, invoice_text, summary_text, monkeypatch):
    company = SimpleNamespace(id=uuid4(), name='Fictitious PDF Test')
    invoice = SimpleNamespace(
        company_id=company.id, id=uuid4(), number='TEST-1', currency=currency,
        status='paid', issued_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        period_start=None, period_end=None, billing_details={}, customer_email=None,
        plan_code='base', line_items=[{'description': 'Sample service', 'quantity': 1, 'amount': minor}],
        subtotal=minor, discount_total=0, tax_total=0, total=minor,
        amount_paid=minor, amount_due=minor, paid_at=None, due_at=None, stripe_invoice_id='in_fixture',
    )
    session = Mock()
    session.get.return_value = company
    service = InvoiceFiscalService(session)
    monkeypatch.setattr(service, 'invoice_usage', lambda _: None)
    monkeypatch.setattr(service, 'get_paid_subscription_totals', lambda *_: {
        'invoices_paid': 1, 'missing_or_unpaid_invoices': 0,
        'totals_by_currency': [{'currency': currency, 'subscription_expense': minor, 'taxes_paid': 0, 'total_paid': minor}],
    })
    assert invoice_text in pdf_text(service.generate_invoice_pdf(invoice, company)[0])
    assert summary_text in pdf_text(service.generate_invoices_summary_pdf([invoice], company)[0])
    assert summary_text in pdf_text(service.get_fiscal_summary_pdf(company.id, 2026)[0])
