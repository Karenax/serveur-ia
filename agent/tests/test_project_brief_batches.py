"""Synthetic checks of the complete brief built from several transport calls."""
import json

import pytest

from backend.app.services import project_autonomy_inputs as inputs
from backend.app.services import project_brief
from backend.app.services import project_brief_batches as batches


REQUEST = ("Fais maintenant le bilan opérationnel complet de l'affaire : couvre tous les sujets "
           "utiles du dossier, sans en choisir un seul.")
SYSTEM = {"role": "system", "content": "Tu es Kiara. Fais le bilan du dossier, sans prix."}


def prompt(data, request=REQUEST):
    return [SYSTEM, {"role": "user", "content": batches.EVIDENCE_PREFIX + "\n"
                     + json.dumps(data, ensure_ascii=False) + "\n\n" + request}]


def payload(messages):
    return json.loads(messages[-1]["content"].splitlines()[1])


def excerpts_data(count, size=70):
    extracts = [f"Observation vérifiée {index} du lot M7{index % 9} : "
                + "réserve à rapprocher du dossier et de ses pièces jointes."[:size]
                for index in range(count)]
    sources = [{"titre": f"Pièce {index}", "date": None, "repere": f"page {index}"}
               for index in range(count)]
    return {"date_du_point": "2026-12-16", "couverture_partielle": False,
            "extraits": extracts, "sources_des_extraits": sources}, extracts, sources


def source_blocks(extracts, sources):
    """Dossier aggregates as built by the brief prompt, raw texts aside."""
    return {"date_du_point": "2026-12-16", "couverture_partielle": True,
            "planning": {"task_total": 12, "task_done": 7, "overdue": 3, "blocked": 2,
                         "unassigned_tasks": 1, "perimetre": "Feuilles du planning"},
            "heures": {"budget_hours": 320, "consumed_hours": 210, "remaining_hours": 110},
            "phase": "Réalisation",
            "couverture_cdc": {"total_exigences_contraintes_fonctions": 48, "passages_retrouves": 44,
                               "localisations_ambigues": 1, "elements_confirmes": 40,
                               "elements_a_revoir": 8},
            "observations": [["Réserve électrique à lever sur le lot M72.", 2]],
            "extraits": extracts, "sources_des_extraits": sources}


def final_call(calls):
    """The single request that carries the intermediate syntheses."""
    carried = [batch for batch in calls if "syntheses" in payload(batch)]
    assert len(carried) == 1
    return carried[0]


def test_payload_size_matches_the_completion_envelope():
    messages = [SYSTEM, {"role": "user", "content": "Éléments du dossier."}]
    expected = {"model": "fred-qwen", "messages": messages, "stream": True,
                "temperature": 0.35, "reasoning_effort": "high",
                "chat_template_kwargs": {"enable_thinking": True, "reasoning_effort": "high"}}
    assert batches.envelope(messages) == expected
    assert batches.payload_size(messages) == len(
        json.dumps(expected, ensure_ascii=False).encode("utf-8"))


def test_group_requests_are_neutral_toward_any_activity():
    for request in (batches.PARTIAL_REQUEST, batches.REGROUP_REQUEST):
        # The themes to read are deduced from the evidence, never from an
        # imposed domain, sector or example list.
        assert "contenu objectif" in request
        assert "critères de réussite" in request
        assert "périmètre" in request and "structure" in request
        assert ("quels que soient le nom, l’ordre, la mise en page, les unités, "
                "le secteur et le vocabulaire") in request
        assert "aucun domaine ne t’est imposé" in request
        for example in ("LOP", "lot", "ligne", "essai", "conformité", "réserve"):
            assert example not in request, example
        # Confidentiality stays stated in full.
        assert "aucun prix, aucun montant et aucune information personnelle" in request


def test_small_evidence_keeps_the_original_single_call():
    note = {"metrics": {}, "coverage": {},
            "sections": [{"kind": "facts", "items": [{"quote": "Le lot M74 est conforme."}]}]}
    messages = project_brief.prompt(note, "2026-12-16")
    calls = []

    def complete(batch):
        calls.append(batch)
        return "Le lot M74 est conforme à la commande."

    assert batches.synthesize(messages, complete) == "Le lot M74 est conforme à la commande."
    assert calls == [messages]
    assert payload(messages)["extraits"] == ["Le lot M74 est conforme."]


def test_evidence_is_read_in_groups_that_cover_every_record():
    data, extracts, sources = excerpts_data(40)
    messages = prompt(data)
    assert batches.payload_size(messages) > 3000
    calls = []

    def complete(batch):
        calls.append(batch)
        return f"Synthèse partielle {len(calls)}."

    result = batches.synthesize(messages, complete, max_bytes=3000)
    assert len(calls) > 1
    assert all(batches.payload_size(batch) <= 3000 for batch in calls)
    groups, final = [], None
    for batch in calls:
        content = payload(batch)
        if "syntheses" in content:
            final = content["syntheses"]
            assert "bilan opérationnel complet" in batch[-1]["content"]
        else:
            groups.append(content)
            assert "groupe d’éléments du dossier" in batch[-1]["content"]
    assert final is not None and len(final) == len(calls) - 1
    read = [quote for group in groups for quote in group["extraits"]]
    assert read == extracts
    for group in groups:
        for quote, source in zip(group["extraits"], group["sources_des_extraits"]):
            assert source == sources[extracts.index(quote)]
    # The small shared context stays available to every group.
    assert all(group["date_du_point"] == "2026-12-16" for group in groups)
    assert result == f"Synthèse partielle {len(calls)}."


def test_one_long_line_is_split_without_losing_its_text():
    long_text = ("Le compte rendu détaille les essais du lot menuiserie et les réserves mineures. "
                 * 60).strip()
    data = {"date_du_point": "2026-12-16",
            "extraits": [long_text],
            "sources_des_extraits": [{"titre": "Compte rendu", "date": None, "repere": "page 12"}]}
    messages = prompt(data)
    calls = []

    def complete(batch):
        calls.append(batch)
        return f"Lecture du groupe {len(calls)}."

    batches.synthesize(messages, complete, max_bytes=1600)
    groups = [payload(batch) for batch in calls if "syntheses" not in payload(batch)]
    assert len(groups) > 1
    pieces = [quote for group in groups for quote in group["extraits"]]
    assert "".join(pieces) == long_text
    assert all(len(piece.encode("utf-8")) > 0 for piece in pieces)
    # Cuts prefer a line or word end rather than a character inside a word.
    assert all(piece.endswith((" ", "\n")) for piece in pieces[:-1])
    assert groups[0]["sources_des_extraits"] == [
        {"titre": "Compte rendu", "date": None, "repere": "page 12"}]
    assert all(batches.payload_size(batch) <= 1600 for batch in calls)


def test_partial_readings_are_regrouped_until_the_global_brief_fits():
    data, _, _ = excerpts_data(40)
    messages = prompt(data)
    calls = []

    def complete(batch):
        calls.append(batch)
        text = batch[-1]["content"]
        if "groupe d’éléments du dossier" in text:
            return "Lecture partielle détaillée des pièces et des réserves. " * 20
        if "synthèses partielles" in text:
            return "Regroupement provisoire des lectures du dossier."
        return "Bilan global rapproché de toutes les pièces du dossier."

    result = batches.synthesize(messages, complete, max_bytes=2500)
    texts = [batch[-1]["content"] for batch in calls]
    assert any("synthèses partielles" in text for text in texts)
    assert texts[-1].endswith(REQUEST)
    assert result == "Bilan global rapproché de toutes les pièces du dossier."
    assert all(batches.payload_size(batch) <= 2500 for batch in calls)


def test_unshrinkable_evidence_fails_explicitly():
    messages = [{"role": "system", "content": "Consigne très longue. " * 200},
                prompt({"extraits": ["Une seule observation."], "date_du_point": "2026-12-16"})[1]]
    with pytest.raises(batches.UnbatchableEvidence):
        batches.synthesize(messages, lambda batch: "Lecture.", max_bytes=1500)
    assert issubclass(batches.UnbatchableEvidence, inputs.InvalidResult)


def test_regrouping_that_never_shrinks_is_stopped_explicitly():
    data, _, _ = excerpts_data(40)
    messages = prompt(data)

    def complete(batch):
        return "Lecture complète mais jamais plus courte du dossier. " * 40

    with pytest.raises(batches.UnbatchableEvidence):
        batches.synthesize(messages, complete, max_bytes=2500)


def test_a_group_cannot_introduce_a_date_or_a_quotation():
    data, _, _ = excerpts_data(20)
    messages = prompt(data)

    def complete(batch):
        return "La livraison est prévue le 22."

    with pytest.raises(inputs.InvalidResult):
        batches.synthesize(messages, complete, max_bytes=2000)


def test_unstructured_prompt_is_refused():
    with pytest.raises(batches.UnbatchableEvidence):
        batches.evidence([SYSTEM, {"role": "user", "content": "Sans structure."}])


def test_final_request_shows_source_values_next_to_the_syntheses():
    _, extracts, sources = excerpts_data(40)
    blocks = source_blocks(extracts, sources)
    messages = prompt(blocks)
    max_bytes = batches.payload_size(messages) // 3
    calls = []

    def complete(batch):
        calls.append(batch)
        # A partial reading that contradicts the aggregates on purpose.
        return "La synthèse compte 40 tâches dont 2 terminées et 6 en retard."

    batches.synthesize(messages, complete, max_bytes=max_bytes)
    final = final_call(calls)
    assert calls[-1] is final and len(calls) > 2
    content = payload(final)
    # The syntheses are carried whole, in reading order, and never replaced.
    assert content["syntheses"] == ["La synthèse compte 40 tâches dont 2 terminées et 6 en retard."
                                    ] * (len(calls) - 1)
    # The original values stay visible in the same request, unaltered.
    assert content["planning"]["task_total"] == 12
    assert content["planning"]["task_done"] == 7
    assert content["heures"] == blocks["heures"]
    assert content["couverture_cdc"]["elements_confirmes"] == 40
    assert content["phase"] == "Réalisation"
    assert content["date_du_point"] == "2026-12-16"
    assert content["couverture_partielle"] is True
    assert content["observations"] == blocks["observations"]
    # The final request is the global one, sized for the transport, and both the
    # contradictory synthesis and the source values it should verify reach it.
    text = final[-1]["content"]
    assert "La synthèse compte 40 tâches" in text
    assert '"task_total": 12' in text and '"task_done": 7' in text
    assert text.endswith(REQUEST)
    assert batches.payload_size(final) <= max_bytes


def test_raw_texts_are_read_in_groups_and_not_replayed_in_the_final_request():
    _, extracts, sources = excerpts_data(40)
    messages = prompt(source_blocks(extracts, sources))
    max_bytes = batches.payload_size(messages) // 3
    calls = []

    def complete(batch):
        calls.append(batch)
        return f"Lecture partielle {len(calls)} des pièces et de leurs réserves."

    batches.synthesize(messages, complete, max_bytes=max_bytes)
    final = final_call(calls)
    assert "extraits" not in payload(final)
    assert "sources_des_extraits" not in payload(final)
    groups = [payload(batch) for batch in calls if "syntheses" not in payload(batch)]
    read = [quote for group in groups for quote in group["extraits"]]
    assert read == extracts
    for group in groups:
        for quote, source in zip(group["extraits"], group["sources_des_extraits"]):
            assert source == sources[extracts.index(quote)]


def test_a_block_that_does_not_fit_whole_stays_read_in_the_groups():
    extracts = [f"Observation du lot M7{index} à rapprocher des pièces." for index in range(5)]
    sources = [{"titre": f"Pièce {index}", "date": None, "repere": f"page {index}"}
               for index in range(5)]
    deadlines = [{"tache": f"Tâche de chantier numéro {index:03d}", "echeance": "2026-12-20",
                  "fin_calculee": "2026-12-18", "chemin_critique": index % 2 == 0}
                 for index in range(120)]
    data = source_blocks(extracts, sources)
    data["echeances_de_taches"] = deadlines
    messages = prompt(data)
    max_bytes = batches.payload_size(messages) // 3
    without_block = dict(data, extraits=[], sources_des_extraits=[], echeances_de_taches=[])
    assert batches.payload_size(prompt(without_block)) < max_bytes
    calls = []

    def complete(batch):
        calls.append(batch)
        return f"Lecture partielle {len(calls)} du dossier."

    batches.synthesize(messages, complete, max_bytes=max_bytes)
    final = final_call(calls)
    content = payload(final)
    # The block is too big for the final request: it is left whole out of it,
    # and every one of its records is still read by the group calls.
    assert "echeances_de_taches" not in content
    assert content["planning"]["task_total"] == 12
    groups = [payload(batch) for batch in calls if "syntheses" not in payload(batch)]
    assert [item for group in groups for item in group.get("echeances_de_taches", [])] == deadlines
    assert all(batches.payload_size(batch) <= max_bytes for batch in calls)


def test_final_request_inventories_observed_titles_and_annex_markers():
    long_text = ("Description des ouvrages, des essais et des réserves à lever avant réception. "
                 * 30).strip()
    offered = [
        {"titre": "Compte rendu de réunion", "repere": {"physical_page": 15},
         "texte": "Page 15 Réf. : dossier de consultation ... ANNEXE 3 - page 1/2\n"},
        {"titre": "Compte rendu de réunion", "repere": {"physical_page": 16},
         "texte": "ANNEXE 3 TABLEAU DE RECENSEMENT\n"},
        {"titre": "Marché de travaux", "repere": {"physical_page": 3},
         "texte": "Le marché renvoie à l’annexe 4 du CCTP, sans autre précision.\n"
                  "ANNEXE 3 – PIÈCES DU MARCHÉ\n"},
        {"titre": "Plans", "repere": {"physical_page": 40},
         "texte": "Appendix B: Calculations\n" + long_text},
    ]
    data = {"date_du_point": "2026-12-16", "pieces_a_auditer": offered}
    messages = prompt(data)
    max_bytes = 2400
    assert batches.payload_size(messages) > max_bytes
    calls = []

    def complete(batch):
        calls.append(batch)
        return f"Lecture partielle {len(calls)} des pièces et de leurs annexes."

    result = batches.synthesize(messages, complete, max_bytes=max_bytes)
    final = final_call(calls)
    content = payload(final)
    inventory = content[batches.INVENTORY_KEY]
    # Piece titles and explicit annex markers actually read, without repetition.
    # Each marker keeps its source piece title, and the same annex number seen in
    # two different documents stays two distinct entries.
    assert inventory["titres"] == ["Compte rendu de réunion", "Marché de travaux", "Plans"]
    assert inventory["annexes"] == [
        {"numero": "3", "titre": "Compte rendu de réunion", "page": "1/2",
         "page_physique": "15"},
        {"numero": "3", "titre": "Marché de travaux", "page_physique": "3"},
        {"numero": "B", "titre": "Plans", "page_physique": "40"},
    ]
    # The physical page stays distinct from the annex pagination.
    assert inventory["annexes"][0]["page"] == "1/2"
    assert inventory["annexes"][0]["page_physique"] == "15"
    # The raw pieces are only read in the group calls: the final request keeps
    # the inventory, never the texts themselves.
    assert batches.PIECES_KEY not in content
    assert "dossier de consultation" not in json.dumps(content, ensure_ascii=False)
    # No raw line, no amount and no additional personal name are kept.
    assert "TABLEAU" not in json.dumps(inventory, ensure_ascii=False)
    assert "Réf." not in json.dumps(inventory, ensure_ascii=False)
    # A simple reference in the text is not an observed annex title.
    assert all(item["numero"] != "4" for item in inventory["annexes"])
    # The model is warned about what the inventory does and does not prove.
    assert "ne prouve pas une absence du dossier" in inventory["avertissement"]
    assert "recoupe toute affirmation d’absence" in inventory["avertissement"]
    assert content["syntheses"] == [f"Lecture partielle {index} des pièces et de leurs annexes."
                                    for index in range(1, len(calls))]
    assert result == f"Lecture partielle {len(calls)} des pièces et de leurs annexes."
    assert all(batches.payload_size(batch) <= max_bytes for batch in calls)


def test_annex_and_appendix_titles_are_detected_but_not_simple_references():
    offered = [
        {"titre": "Pièce unique", "texte": "Page 15 Réf. : ... ANNEXE 3 - page 1/2\n"},
        {"titre": "Pièce unique", "texte": "ANNEXE 3 TABLEAU DE RECENSEMENT\n"},
        {"titre": "Pièce unique", "texte": "voir l’annexe 4 du CCTP\ncf. ANNEXE 4\n"
                                           "les annexes 2 et 3\nen annexe 5\n"},
        {"titre": "Pièce unique", "texte": "Appendix B: Calculations\nANNEXE C – PLANS\n"},
    ]
    inventory = batches._inventory({"pieces_a_auditer": offered})
    assert inventory["titres"] == ["Pièce unique"]
    assert inventory["annexes"] == [
        {"numero": "3", "titre": "Pièce unique", "page": "1/2", "page_physique": "15"},
        {"numero": "B", "titre": "Pièce unique"},
        {"numero": "C", "titre": "Pièce unique"},
    ]
    assert "avertissement" in inventory


def test_the_same_annex_number_in_two_pieces_stays_two_entries():
    offered = [
        {"titre": "Compte rendu de réunion", "repere": {"physical_page": 15},
         "texte": "Page 15 ANNEXE 3 - page 1/2\n"},
        {"titre": "Marché de travaux", "repere": {"physical_page": 3},
         "texte": "ANNEXE 3 - page 1/2\n"},
    ]
    inventory = batches._inventory({"pieces_a_auditer": offered})
    assert inventory["annexes"] == [
        {"numero": "3", "titre": "Compte rendu de réunion", "page": "1/2",
         "page_physique": "15"},
        {"numero": "3", "titre": "Marché de travaux", "page": "1/2",
         "page_physique": "3"},
    ]
    # No raw line is ever kept in the inventory.
    assert "ANNEXE" not in json.dumps(inventory, ensure_ascii=False)


def test_a_physical_page_is_never_read_as_an_annex_pagination():
    offered = [{"titre": "Pièce", "repere": {"physical_page": 15},
                "texte": "Page 15 ANNEXE 3\n"}]
    inventory = batches._inventory({"pieces_a_auditer": offered})
    assert inventory["annexes"] == [{"numero": "3", "titre": "Pièce",
                                     "page_physique": "15"}]


def test_a_title_cut_between_two_lots_is_reconstituted():
    offered = [{"titre": "Pièce", "texte": "Le dossier comprend ... ANNEXE"},
               {"titre": "Pièce", "texte": " 3 TABLEAU DE RECENSEMENT\n"}]
    inventory = batches._inventory({"pieces_a_auditer": offered})
    assert inventory["titres"] == ["Pièce"]
    assert inventory["annexes"] == [{"numero": "3", "titre": "Pièce"}]


def test_inventory_only_fills_the_room_left_by_syntheses_and_aggregates():
    parts = ["Synthèse partielle du dossier."]
    data = {"date_du_point": "2026-12-16",
            "planning": {"task_total": 12, "task_done": 7},
            "pieces_a_auditer": [{"titre": "Pièce", "texte": "ANNEXE 3 - page 1/2\n"}]}
    base = {"syntheses": parts, "date_du_point": "2026-12-16",
            "planning": data["planning"]}
    roomy = payload(batches._with_sources(SYSTEM, data, parts, REQUEST, 100000))
    assert roomy["syntheses"] == parts
    assert roomy["planning"] == data["planning"]
    assert roomy[batches.INVENTORY_KEY]["annexes"] == [
        {"numero": "3", "titre": "Pièce", "page": "1/2"}]
    # Exactly enough room for the syntheses and the aggregates: nothing is
    # displaced to make room for the inventory.
    tight = batches.payload_size(batches._compose(SYSTEM, base, REQUEST))
    fitted = payload(batches._with_sources(SYSTEM, data, parts, REQUEST, tight))
    assert fitted["syntheses"] == parts
    assert fitted["planning"] == data["planning"]
    assert batches.INVENTORY_KEY not in fitted


def test_the_annex_markers_stay_when_the_titles_do_not_fit():
    offered = [{"titre": "Pièce au titre détaillé qui pèse dans la requête finale",
                "texte": "ANNEXE 7 - page 2/3\n" + ("Détail des réserves. " * 40)}]
    data = {"date_du_point": "2026-12-16", "pieces_a_auditer": offered}
    parts = ["Synthèse."]
    full = batches._inventory(data)
    base = {"syntheses": parts, "date_du_point": "2026-12-16"}
    annex_only = {key: value for key, value in full.items() if key != "titres"}
    budget = batches.payload_size(batches._compose(
        SYSTEM, {**base, batches.INVENTORY_KEY: annex_only}, REQUEST))
    fitted = payload(batches._with_sources(SYSTEM, data, parts, REQUEST, budget))
    assert fitted["syntheses"] == parts
    assert fitted[batches.INVENTORY_KEY] == annex_only


ANNEX_TITLE = "Compte rendu de réunion"


def annex_data(pages=40):
    """A single long piece that explicitly titles annex 3, split over lots."""
    detail = ("Relevé des non-conformités, des essais et des réserves à lever avant réception. "
              * pages).strip()
    return {"date_du_point": "2026-12-16",
            "pieces_a_auditer": [
                {"titre": ANNEX_TITLE, "repere": {"physical_page": 15},
                 "texte": "Page 15 Réf. : dossier de consultation ......\n"
                          "ANNEXE 3 - page 1/2\n" + detail}]}


def is_verification(batch):
    return "repères d’annexes relevés" in batch[-1]["content"]


def test_an_annex_claimed_absent_is_checked_against_the_observed_title():
    messages = prompt(annex_data())
    max_bytes = batches.payload_size(messages) // 2
    assert batches.payload_size(messages) > max_bytes
    calls = []

    def complete(batch):
        calls.append(batch)
        text = batch[-1]["content"]
        if is_verification(batch):
            return "Bilan complet : le compte rendu traite de l’annexe 3 et de ses tableaux."
        if "groupe d’éléments du dossier" in text:
            return f"Lecture partielle {len(calls)} des pièces et de leurs annexes."
        return "L’**annexe 3**, qui recense précisément les non-conformités, est absente."

    result = batches.synthesize(messages, complete, max_bytes=max_bytes)
    reviewed = [batch for batch in calls if is_verification(batch)]
    assert len(reviewed) == 1 and reviewed[0] is calls[-1]
    # The whole dossier state is offered again, never a shortened synthesis.
    carried = [batch for batch in calls if "syntheses" in payload(batch)]
    assert len(carried) == 2
    assert payload(carried[0])["syntheses"] == payload(carried[1])["syntheses"]
    assert len(payload(carried[0])["syntheses"]) == len(calls) - 2
    # The observed marker is recalled as a locator, not as a proof.
    text = reviewed[0][-1]["content"]
    assert f"annexe 3 — pièce « {ANNEX_TITLE} »" in text
    assert "page d’annexe 1/2" in text and "page 15" in text
    assert "ne sont pas des preuves fiables" in text
    assert "distingue un titre observé, un contenu partiel et une absence" in text
    assert "dossier de consultation" not in text.replace(ANNEX_TITLE, "")
    # The verification reading replaces the unsupported claim, without dictation.
    assert result == "Bilan complet : le compte rendu traite de l’annexe 3 et de ses tableaux."
    assert "absente" not in result
    assert all(batches.payload_size(batch) <= max_bytes for batch in calls)


def test_an_absence_of_an_annex_whose_title_was_not_read_is_left_alone():
    messages = prompt(annex_data())
    max_bytes = batches.payload_size(messages) // 2
    calls = []

    def complete(batch):
        calls.append(batch)
        text = batch[-1]["content"]
        if "groupe d’éléments du dossier" in text:
            return f"Lecture partielle {len(calls)} des pièces et de leurs annexes."
        return "L’annexe 5 n’est pas fournie ; l’annexe 6 est manquante."

    result = batches.synthesize(messages, complete, max_bytes=max_bytes)
    # No markdown-free wording of another annex triggers a second reading.
    assert not any(is_verification(batch) for batch in calls)
    assert result == "L’annexe 5 n’est pas fournie ; l’annexe 6 est manquante."
    # Without any offered piece, nothing is claimed to be observed.
    assert batches.annex_absences(result, batches._inventory({"date_du_point": "2026-12-16"})) == []
    assert batches.annex_absences(result, None) == []


def test_a_persistent_contradiction_is_reported_with_its_marker():
    messages = prompt(annex_data())
    max_bytes = batches.payload_size(messages) // 2
    calls = []

    def complete(batch):
        calls.append(batch)
        text = batch[-1]["content"]
        if "groupe d’éléments du dossier" in text:
            return f"Lecture partielle {len(calls)} des pièces et de leurs annexes."
        return "L’annexe 3 est absente du dossier."

    result = batches.synthesize(messages, complete, max_bytes=max_bytes)
    # One pass only, then a factual warning instead of an unqualified certainty.
    assert len([batch for batch in calls if is_verification(batch)]) == 1
    assert result.startswith("L’annexe 3 est absente du dossier.")
    assert "À vérifier" in result
    assert f"annexe 3 — pièce « {ANNEX_TITLE} »" in result
    assert "page d’annexe 1/2" in result and "page 15" in result
    assert "ne prouve pas que l’annexe soit complète" in result
    assert "n’a pas levé cette contradiction" in result
    assert all(batches.payload_size(batch) <= max_bytes for batch in calls)


def test_absence_wordings_and_markdown_forms_are_recognised():
    inventory = {"annexes": [{"numero": "3", "titre": ANNEX_TITLE,
                              "page": "1/2", "page_physique": "15"}]}
    claimed = [
        "L’**annexe 3**, qui recense précisément les non-conformités, est absente.",
        "> - **Annexe 3** : *non fournie*",
        "### ANNEXE 3\nmanquante",
        "L’annexe nº 3 n’a pas été transmise.",
        "Le dossier est sans annexe 3.",
        "Les annexes 2 et 3 sont totalement manquantes.",
        "`Annexe 3` — introuvable à ce jour.",
        "La pièce jointe de l’annexe 3 fait défaut.",
    ]
    for text in claimed:
        assert batches.annex_absences(text, inventory), text
    untouched = [
        "L’annexe 3 n’est pas absente.",
        "L’annexe 3 est fournie et complète.",
        "L’annexe 4 est absente.",
        "Le chapitre 3 est absent du dossier.",
        "Le marché renvoie à l’annexe 3 du CCTP.",
    ]
    for text in untouched:
        assert batches.annex_absences(text, inventory) == [], text


def evidence_text(data):
    return batches.EVIDENCE_PREFIX + "\n" + json.dumps(data, ensure_ascii=False) + "\n\n" + REQUEST


def test_the_review_receives_the_brief_as_an_unreliable_draft():
    data = annex_data(pages=1)
    text = "L’**annexe 3**, qui recense les non-conformités, est absente."
    seen = []

    def complete(messages):
        seen.append(messages)
        return "Bilan revu : le titre de l’annexe 3 a été observé, son contenu reste partiel."

    result = batches._review_annex_absences(
        text, SYSTEM, data, ["Synthèse du dossier."], REQUEST, complete,
        evidence_text(data), 100000)

    carried = payload(seen[0])
    # Le bilan à réviser est fourni dans les données, marqué non fiable.
    assert carried[batches.DRAFT_KEY] == {"avertissement": batches.DRAFT_NOTICE,
                                          "texte": text}
    notice = carried[batches.DRAFT_KEY]["avertissement"]
    assert "non fiable" in notice
    # La consigne demande de garder l'étayé et de réexaminer le reste librement.
    assert "Conserve les constats qu’il étaye correctement" in notice
    assert "réexamine librement tous les autres" in notice
    assert "sans affirmer une absence" in notice
    # Rien n'est évincé : ni les synthèses, ni l'inventaire, ni les autres blocs.
    assert carried["syntheses"] == ["Synthèse du dossier."]
    assert carried["date_du_point"] == data["date_du_point"]
    assert carried[batches.INVENTORY_KEY] == batches._inventory(data)
    assert "repères d’annexes relevés" in seen[0][-1]["content"]
    assert result.startswith("Bilan revu")


def test_a_draft_that_does_not_fit_keeps_the_existing_verification_call():
    data = annex_data(pages=1)
    text = "L’annexe 3 est absente du dossier."
    inventory = batches._inventory(data)
    # The budget is measured on the exact verification call: the real markers as
    # built from annex_absences/_annex_marker, joined by the same separator.
    markers = " ; ".join(batches._annex_marker(entry)
                         for entry in batches.annex_absences(text, inventory))
    assert markers == ("annexe 3 — pièce « Compte rendu de réunion » ; "
                       "page d’annexe 1/2 ; page 15")
    verify = REQUEST + batches.VERIFY_REQUEST.format(markers=markers)
    existing = {"syntheses": ["Synthèse du dossier."],
                "date_du_point": data["date_du_point"],
                batches.INVENTORY_KEY: inventory}
    budget = batches.payload_size(batches._compose(SYSTEM, existing, verify))
    seen = []

    def complete(messages):
        seen.append(messages)
        return "Bilan revu : le titre de l’annexe 3 a été observé."

    batches._review_annex_absences(text, SYSTEM, data, ["Synthèse du dossier."],
                                   REQUEST, complete, evidence_text(data), budget)

    carried = payload(seen[0])
    assert batches.DRAFT_KEY not in carried
    assert carried[batches.INVENTORY_KEY] == inventory
    assert carried["syntheses"] == ["Synthèse du dossier."]
    assert carried["date_du_point"] == data["date_du_point"]
    text_sent = seen[0][-1]["content"]
    assert text_sent.endswith(verify)
    assert "brouillon" not in text_sent.lower()
