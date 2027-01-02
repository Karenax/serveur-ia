"""Lecture des classeurs : lignes entières indexées, repli verbatim et version de lecture."""
import json
from types import SimpleNamespace

import pytest

from backend.app.services import project_autonomy as worker
from backend.app.services import project_autonomy_inputs as inputs

ROWS = ("Lot\tÉtat\tObservation\n"
        "M74\tLivré\tConforme après réserves. Levée confirmée le 15 janvier 2027. Statut : clôturé.\n"
        "M75\tEn cours\tEssais à planifier. Statut : ouvert.")
LINES = ROWS.splitlines()


def test_workbook_lot_uses_the_workbook_label_or_the_sheet_locator():
    assert inputs.workbook_lot({"label": "LOP 2026.xlsx"})
    assert inputs.workbook_lot({"label": "Suivi.XLSM"})
    assert inputs.workbook_lot({"locator": {"sheet": "LOP", "range": "A1:K9"}})
    assert not inputs.workbook_lot({"label": "Compte rendu.pdf", "locator": {"physical_page": 2}})
    assert not inputs.workbook_lot({"locator": {}})
    assert not inputs.workbook_lot({})


def test_indexed_retry_offers_every_workbook_row_whole_by_identifier():
    lot = {"text": ROWS, "label": "LOP 2026.xlsx", "locator": {"sheet": "LOP"}}
    messages, passages = inputs.indexed_retry(lot, "unknown")
    # One whole row per index, including the internal periods and the status.
    assert passages == LINES
    assert passages[1].endswith("Statut : clôturé.")
    assert json.loads(messages[1]["content"])["passages"] == {
        f"L{number}": line for number, line in enumerate(LINES, 1)}
    assert '"id":"L1"' in messages[0]["content"] and "sans recopier" in messages[0]["content"]
    # The selection stays closed: only an offered identifier is accepted, and
    # the legacy zero-based integer index remains valid.
    proof = {"artifact_id": "att-lop", "text": ROWS}
    items = inputs.checked_selection('{"items":[{"kind":"actions","id":"L2"}]}',
                                     proof, ROWS, passages=passages)
    assert items[0]["quote"] == passages[1]
    legacy = inputs.checked_selection('{"items":[{"kind":"actions","index":1}]}',
                                      proof, ROWS, passages=passages)
    assert legacy[0]["quote"] == passages[1]
    for stray in ('{"items":[{"kind":"facts","id":"L4"}]}',
                  '{"items":[{"kind":"facts","id":"L0"}]}',
                  '{"items":[{"kind":"facts","id":"1"}]}',
                  '{"items":[{"kind":"facts","id":1}]}',
                  '{"items":[{"kind":"facts","index":3}]}',
                  '{"items":[{"kind":"facts","index":"1"}]}'):
        with pytest.raises(inputs.InvalidResult):
            inputs.checked_selection(stray, proof, ROWS, passages=passages)


def test_a_148_row_workbook_is_selected_by_its_own_identifier():
    """Mistral regression: 24 identifiers among 148 rows, none out of range.

    The former zero-based object made the last row ambiguous (147 or 148); the
    explicit L1..L148 identifier names the row itself, so the 148th row is L148
    and no identifier is offset by a guessed count.
    """
    rows = ["Lot\tÉtat"] + [f"M{index}\tLivré\tStatut : clôturé."
                            for index in range(1, 148)]
    text = "\n".join(rows)
    lot = {"text": text, "label": "LOP 2026.xlsx", "locator": {"sheet": "LOP"}}
    messages, passages = inputs.indexed_retry(lot, "unknown")
    offered = json.loads(messages[1]["content"])["passages"]
    assert len(passages) == 148 and len(offered) == 148
    assert list(offered)[0] == "L1" and list(offered)[-1] == "L148"
    assert offered["L148"] == "M147\tLivré\tStatut : clôturé."
    proof = {"artifact_id": "att-lop", "text": text}
    raw = json.dumps({"items": [{"kind": "actions", "id": "L148"},
                                {"kind": "actions", "id": "L1"}]})
    items = inputs.checked_selection(raw, proof, text, passages=passages)
    assert [item["quote"] for item in items] == ["M147\tLivré\tStatut : clôturé.", "Lot\tÉtat"]
    # The legacy zero-based index stays strictly inside the offered list: 147
    # names the last of the 148 rows. The row count read as an offset and an
    # identifier one past the end are simply refused.
    last = inputs.checked_selection('{"items":[{"kind":"actions","index":147}]}',
                                    proof, text, passages=passages)
    assert [item["quote"] for item in last] == ["M147\tLivré\tStatut : clôturé."]
    for stray in ('{"items":[{"kind":"facts","id":"L149"}]}',
                  '{"items":[{"kind":"facts","index":148}]}'):
        with pytest.raises(inputs.InvalidResult):
            inputs.checked_selection(stray, proof, text, passages=passages)


def test_workbook_prompt_keeps_the_dated_row_whole_and_can_omit_it():
    lot = {"text": ROWS, "label": "LOP 2026.xlsx", "locator": {"sheet": "LOP"}}
    data = json.loads(inputs.prompt_for(lot, "observe", "unknown")[1]["content"])
    assert data["passages"] == [ROWS]
    # The dated cue is the complete row, never the sentence alone.
    assert data["phrases_datees"] == [LINES[1]]
    without = json.loads(inputs.prompt_for(lot, "observe", "unknown", with_dates=False)[1]["content"])
    assert "phrases_datees" not in without and without["passages"] == [ROWS]
    # A non-workbook piece keeps its exact sentences.
    prose = json.loads(inputs.prompt_for(
        {"text": "Réunion du 15 janvier 2027. Décision reportée."}, "observe", "unknown")[1]["content"])
    assert prose["phrases_datees"] == ["Réunion du 15 janvier 2027."]


def test_model_lot_prefers_indexed_rows_then_falls_back_to_verbatim(monkeypatch):
    lot = {"text": ROWS, "label": "LOP 2026.xlsx", "locator": {"sheet": "LOP"}}
    messages, passages = worker._lot_messages(lot, "observe", "unknown", False)
    assert passages == LINES
    assert json.loads(messages[1]["content"])["passages"]["L2"] == LINES[1]
    # A request that no longer fits the transport bound goes verbatim, without
    # duplicating the dated rows already carried by the passage.
    monkeypatch.setattr(worker, "_transport_fits", lambda messages: False)
    messages, passages = worker._lot_messages(lot, "observe", "unknown", False)
    assert passages is None
    assert "phrases_datees" not in json.loads(messages[1]["content"])
    # The second path after a failed first pass stays verbatim as well.
    messages, passages = worker._lot_messages(lot, "observe", "unknown", True)
    assert passages is None
    data = json.loads(messages[1]["content"])
    assert "phrases_datees" not in data and data["passages"] == [ROWS]
    # A prose piece keeps its existing order: verbatim first, indices on retry.
    prose = {"text": "Le client demande la reprise.\nLe plan sera revu en atelier."}
    _, first = worker._lot_messages(prose, "observe", "unknown", False)
    assert first is None
    _, retried = worker._lot_messages(prose, "observe", "unknown", True)
    assert retried == ["Le client demande la reprise.", "Le plan sera revu en atelier."]


def test_transport_bound_is_the_private_route_body():
    from kiara_shared.agent_http import PROJECT_PROGRESS_MAX_BYTES

    assert worker._transport_fits([{"role": "user", "content": "x"}])
    oversized = [{"role": "user", "content": "x" * (PROJECT_PROGRESS_MAX_BYTES + 1)}]
    assert not worker._transport_fits(oversized)


def _ref():
    return {"artifact_id": "att-lop", "text_chars": inputs.LOT_CHARS * 2}


def _observation(version):
    return {"mode": "observe", "refs": [_ref()], "policy_version": inputs.POLICY_VERSION,
            "reading_version": version,
            "business_audit": {"phase": {"id": "unknown"}}}


def test_reading_version_invalidates_only_the_frozen_selections(monkeypatch):
    assert inputs.READING_VERSION != inputs.POLICY_VERSION
    ref = _ref()
    old_key = inputs.lot_key(ref, "observe", "unknown", 0)
    previous = {"results": {old_key: {"valid": True, "items": []}}}
    # Unchanged version: the verified selection is reused as a cache candidate.
    assert worker._plan(_observation(inputs.READING_VERSION), previous, True)["results"] == previous["results"]
    monkeypatch.setattr(inputs, "READING_VERSION", inputs.READING_VERSION + 1)
    new_key = inputs.lot_key(ref, "observe", "unknown", 0)
    assert new_key != old_key
    plan = worker._plan(_observation(inputs.READING_VERSION), previous, True)
    assert plan["results"] == {} and new_key in plan["keys"]
    # The observation fingerprint changes too, so worker._observed replans.
    assert inputs.digest([_observation(inputs.READING_VERSION - 1)]) != inputs.digest(
        [_observation(inputs.READING_VERSION)])


def test_model_lot_refuses_a_plan_frozen_under_another_reading_version():
    work = {"observation": {"reading_version": inputs.READING_VERSION - 1}}
    with pytest.raises(inputs.InputsChanged):
        worker._model_lot(None, lambda: 0.0, work, 0, None)


def test_observation_carries_the_reading_version(monkeypatch):
    from backend.app.services import project_audit_checks, project_dashboard, xproji

    monkeypatch.setattr(project_dashboard, "read_dashboard",
                        lambda *args, **kwargs: {"tasks": {}, "hours": {}, "planning_revision": None})
    monkeypatch.setattr(xproji, "project_source_health",
                        lambda *args, **kwargs: {"source_health": {}, "forecast_revision": None})
    monkeypatch.setattr(project_audit_checks, "observe",
                        lambda *args, **kwargs: {"phase": {"id": "unknown"}, "checks": []})
    scope = SimpleNamespace(project_id="erp-a", brain_project_id="brain-a", active=True, stamp="s")
    result = inputs.observation(None, None, scope, "observe", today="2027-01-01", families=[])
    assert result["reading_version"] == inputs.READING_VERSION
    monkeypatch.setattr(inputs, "READING_VERSION", inputs.READING_VERSION + 1)
    bumped = inputs.observation(None, None, scope, "observe", today="2027-01-01", families=[])
    assert inputs.digest([result]) != inputs.digest([bumped])
