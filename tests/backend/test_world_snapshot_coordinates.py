from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from backend.app.dependencies import datasets
from backend.app.services import dataset_currency, global_intelligence_service as service


def test_snapshot_preserves_unknown_source_positions_and_only_documented_arcs(monkeypatch):
    dataset_id = uuid4()
    company_id = uuid4()
    dataset = SimpleNamespace(id=dataset_id, name="delivery.csv", rows_count=2, uploaded_at=None, mapping=None)
    rows = [
        {"delivery_id": "A", "latitude": -49.25, "longitude": 69.16,
         "origin_latitude": None, "origin_longitude": None, "city": "Source locality", "country": "TF"},
        {"delivery_id": "B", "latitude": -54.8, "longitude": -68.3,
         "origin_latitude": -53.8, "origin_longitude": -67.3,
         "city": "Ushuaia", "country": "Argentina"},
    ]
    session = Mock()
    session.scalar.return_value = dataset
    session.in_transaction.return_value = False
    monkeypatch.setattr(dataset_currency, "get_dataset_declared_currency", lambda *_: None)
    monkeypatch.setattr(datasets, "build_company_dataset_ingestion_service",
                        lambda *_: SimpleNamespace(get_cleaned_rows=lambda *_: rows))
    monkeypatch.setattr(service, "resolve_coordinates", lambda *_: None)
    result = service.GlobalIntelligenceService(session)._build_single_dataset_view(
        SimpleNamespace(company_id=company_id), dataset_id)
    assert result["selected_dataset"]["valid_coords_count"] == 2
    assert len(result["markers"]) == 2
    assert all(m["precision"] == "source_coordinates_unresolved" for m in result["markers"])
    assert all(m["timezone"] is None for m in result["markers"])
    assert {tuple((op["latitude"], op["longitude"])) for op in result["operations"]["items"]} == {(-49.25, 69.16), (-54.8,-68.3)}
    assert len(result["arcs"]) == 1
    arc = result["arcs"][0]
    assert (arc["fromLat"], arc["fromLng"], arc["toLat"], arc["toLng"]) == (-53.8,-67.3,-54.8,-68.3)
    assert arc["label"] == "B"
