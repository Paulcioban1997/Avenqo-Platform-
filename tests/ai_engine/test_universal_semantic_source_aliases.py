"""Sector-diverse schemas: semantic mappings depend on the columns, not filenames."""
import pytest
from shared.ai_engine.dataset_ingestion.column_mapper import SemanticColumnMapper
from shared.ai_engine.dataset_ingestion.quality_requirements import detect_source_quality_type


@pytest.mark.parametrize("row,order,amount", [
    ({"ticket_number": "R-1", "menu_item": "Soup", "total_amount": 12, "currency": "CAD"}, "ticket_number", "total_amount"),
    ({"work_order_id": "G-1", "service_name": "Repair", "gross_amount": 100, "currency_code": "EUR"}, "work_order_id", "gross_amount"),
    ({"booking_id": "B-1", "nom_service": "Coupe", "montant_total": 40, "devise": "CAD"}, "booking_id", "montant_total"),
    ({"checkout_id": "E-1", "sku": "P-1", "total_price": 20, "currency": "USD"}, "checkout_id", "total_price"),
    ({"numero_facture": "F-1", "id_client": "C-1", "total_ttc": 50, "monnaie": "EUR"}, "numero_facture", "total_ttc"),
    ({"job_number": "J-1", "service_name": "Travaux", "invoice_total": 100, "currency": "CAD"}, "job_number", "invoice_total"),
    ({"delivery_id": "D-1", "delivery_status": "delivered", "extended_amount": 30, "currency": "GBP"}, "delivery_id", "extended_amount"),
])
def test_semantic_mappings_across_sectors(row, order, amount):
    other = dict(row)
    other[order] = "SECOND-2"
    mapped = {s.original_column: s.suggested_field for s in SemanticColumnMapper().suggest(tuple(row), [row, other])}
    assert mapped[order] == "order_id"
    assert mapped[amount] == "total_amount"


def test_filename_does_not_force_benchmark_quality_type():
    columns = ("unknown_a", "unknown_b")
    assert detect_source_quality_type(dataset_name="Superstore-utf8.csv", columns=columns) == detect_source_quality_type(dataset_name="upload.csv", columns=columns)
