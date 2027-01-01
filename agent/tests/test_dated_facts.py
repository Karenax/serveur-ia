"""Une date reste un fait cité : plus de classification automatique en jalons."""
from app.services.ai_client import CLASSIFY_SYSTEM, ITEM_KINDS, normalize_item_kind
from app.services.ingestion import extract_candidates


def test_date_heuristique_reste_un_fait_cite():
    items = extract_candidates("Le lot 3 est livré le 15/01/2027.", "Suivi lot 3")
    dated = [item for item in items if "15/01/2027" in item["value"]]
    assert dated, items
    assert dated[0]["kind"] == "fact"
    assert dated[0]["quote"] == "15/01/2027"
    assert all(item["kind"] != "milestone" for item in items)


def test_kind_herite_milestone_devient_fact():
    assert normalize_item_kind("milestone") == "fact"
    assert "milestone" not in ITEM_KINDS
    assert "milestone" not in CLASSIFY_SYSTEM
