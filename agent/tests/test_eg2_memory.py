"""Production EG2 contract: persistence, ownership, atomic failure and profile isolation."""
import asyncio
from contextlib import closing
from datetime import date
import sqlite3
import uuid

import pytest

from app.db import SessionLocal
from app.models import Project, Source, SourceArtifact
from app.services.eg2_memory import (EG2MemoryAdapter, _structure_scores, eg2_passages,
                                    hybrid_rank, passage_date, split_passages)


class Channel:
    profile = "eg2-test"
    model = "text-embedding-embeddinggemma-2"

    async def embed(self, texts, query=False):
        return [[1.0, 0.0] if "316L" in t else [0.0, 1.0] for t in texts]


def seed():
    with SessionLocal() as db:
        p = Project(code="EG2-" + uuid.uuid4().hex, name="Isolation")
        db.add(p)
        db.flush()
        s = Source(project_id=p.id, status="resolved", source_type="email",
                   original_uri="test://eg2", sha256=uuid.uuid4().hex)
        db.add(s)
        db.flush()
        db.add(SourceArtifact(source_id=s.id, kind="body_text", content_text="Inox 316L"))
        db.commit()
        return p.id, s.id


@pytest.mark.parametrize(("version", "fixed"), [
    ((3, 44, 5), False), ((3, 44, 6), True), ((3, 49, 2), False),
    ((3, 50, 4), False), ((3, 50, 7), True), ((3, 51, 2), False),
    ((3, 51, 3), True), ((3, 53, 1), True),
])
def test_wal_reset_fix_versions(version, fixed):
    from app.db_support import wal_reset_is_fixed

    assert wal_reset_is_fixed(version) is fixed


def test_legacy_eg2_index_changes_journal_and_retains_passages(tmp_path, monkeypatch):
    from app.db_support import backup_sqlite

    async def exercise():
        project, source = seed()
        path = tmp_path / "index.db"
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=path)
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        with monkeypatch.context() as override:
            override.setattr(sqlite3, "sqlite_version_info", (3, 53, 1))
            await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})

        with monkeypatch.context() as override:
            override.setattr(sqlite3, "sqlite_version_info", (3, 50, 4))
            assert (await adapter.recall(project, "316L", ["evidence"]))[0]["text"] == "Inox 316L"
            with adapter._connect() as db:
                assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
                assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)

        restored = tmp_path / "backup.db"
        backup_sqlite(path, restored)
        with closing(sqlite3.connect(restored)) as db:
            assert db.execute("SELECT text FROM passages").fetchall() == [("Inox 316L",)]

    asyncio.run(exercise())


def test_persistent_index_provenance_project_filter_and_canonical_invalidation(tmp_path):
    async def run():
        project, source = seed()
        path = tmp_path / "index.db"
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=path)
        ref = await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=path)
        assert not await adapter.recall("foreign", "316L", ["evidence"])
        hits = await adapter.recall(project, "316L", ["evidence"])
        assert hits[0]["source_id"] == source and hits[0]["level"] == "proposed"
        with SessionLocal() as db:
            db.get(Source, source).status = "discarded"
            db.commit()
        assert not await adapter.recall(project, "316L", ["evidence"])
        assert await adapter.forget_projection("foreign", ref)
        assert (await adapter.health())["passages"] == 1
        assert await adapter.forget_projection(project, ref)
        assert (await adapter.health())["passages"] == 0
    asyncio.run(run())


def test_failed_replacement_preserves_old_index_and_profile_change_fails_closed(tmp_path):
    async def run():
        project, source = seed()
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=tmp_path / "index.db")
        await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})
        class Failing(Channel):
            async def embed(self, texts, query=False):
                raise RuntimeError("server unavailable")
        failing = EG2MemoryAdapter(SessionLocal, channel=Failing(), path=adapter.path)
        with pytest.raises(RuntimeError):
            await failing.remember_evidence(project, "Updated material", {"source_id": source})
        assert (await adapter.recall(project, "316L", ["evidence"]))[0]["text"] == "Inox 316L"
        class Different(Channel):
            profile = "new-profile"
        changed = EG2MemoryAdapter(SessionLocal, channel=Different(), path=adapter.path)
        with pytest.raises(ValueError, match="reconstruction"):
            await changed.recall(project, "316L", ["evidence"])
    asyncio.run(run())


def test_long_chunking_retains_every_word_including_final_decision():
    text = " ".join(f"word{i}" for i in range(2000)) + "\n\nDécision finale inox 316L."
    chunks = split_passages(text)
    assert len(chunks) > 10 and all(len(c.split()) <= 160 for c in chunks)
    assert set(text.split()) <= set(" ".join(chunks).split())
    assert chunks[-1] == "Décision finale inox 316L."


def test_recall_uses_only_migrated_sources_and_reports_partial_index(tmp_path):
    async def run():
        project, old_source = seed()
        _, ready_source = seed()
        with SessionLocal() as db:
            db.get(Source, ready_source).project_id = project
            db.commit()
        old = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=tmp_path / 'index.db')
        await old.remember_evidence(project, 'Inox 316L', {'source_id': old_source})
        channel = Channel()
        channel.profile = 'new-profile'
        current = EG2MemoryAdapter(SessionLocal, channel=channel, path=old.path)
        await current.remember_evidence(project, 'Inox 316L', {'source_id': ready_source})
        results = await current.recall(project, '316L', ['evidence'])
        assert [item['source_id'] for item in results if 'source_id' in item] == [ready_source]
        assert any('reconstruction' in item.get('error', '') for item in results)

    asyncio.run(run())


def test_eg2_chunks_a_long_run_without_losing_characters():
    text = 'a1' * 21000 + ' fin'
    passages = eg2_passages(text)
    assert all(len(passage) <= 1536 for passage in passages)
    assert ''.join(passages) == text


def test_replaced_artifact_is_excluded_before_reindexing(tmp_path):
    async def run():
        project, source = seed()
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=tmp_path / "index.db")
        await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})
        with SessionLocal() as db:
            db.query(SourceArtifact).filter_by(source_id=source).one().content_text = "Document remplacé"
            db.commit()
        assert not await adapter.recall(project, "316L", ["evidence"])
    asyncio.run(run())


def test_remote_failure_keeps_validated_truth_available(tmp_path):
    async def run():
        from app.models import KnowledgeItem
        project, source = seed()
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=tmp_path / "index.db")
        await adapter.remember_evidence(project, "Inox 316L", {"source_id": source})
        with SessionLocal() as db:
            db.add(KnowledgeItem(project_id=project, status="validated", kind="requirement",
                                 subject="Matière", value="Inox 316L", validated_by="human"))
            db.commit()
        class Failing(Channel):
            async def embed(self, texts, query=False):
                raise RuntimeError("remote unavailable")
        failed = EG2MemoryAdapter(SessionLocal, channel=Failing(), path=adapter.path)
        hits = await failed.recall(project, "316L", ["truth", "evidence"])
        assert hits[0]["value"] == "Inox 316L" and hits[0]["level"] == "validated"
        assert hits[-1]["error"]
    asyncio.run(run())


def test_memory_probe_never_contacts_server_in_fixture_mode(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    async def forbidden(self):
        raise AssertionError("External probe in isolated tests")

    monkeypatch.setattr(EG2MemoryAdapter, "probe", forbidden)
    with TestClient(app) as client:
        response = client.post('/v1/settings/memory/test')
        assert response.status_code == 200 and response.json()['status'] == 'skipped'


def test_memory_index_settings_guard_only_new_paths(tmp_path, monkeypatch):
    from pathlib import Path

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.config import settings
    from app.models import AppSetting
    from app.routers import settings as routes

    storage = tmp_path / "storage"
    monkeypatch.setattr(settings, "storage_dir", str(storage))
    old_index = tmp_path / "ancien" / "index.db"
    engine = create_engine(f"sqlite:///{tmp_path / 'settings.db'}")
    AppSetting.__table__.create(engine)
    session = sessionmaker(bind=engine)
    with session.begin() as db:
        db.add(AppSetting(key="memory", value={"index_path": str(old_index)}))

    def isolated_db():
        with session() as db:
            yield db

    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[routes.get_db] = isolated_db

    try:
        with TestClient(app) as client:
            url = "/v1/settings/memory"
            assert client.put(url, json={"index_path": str(old_index)}).status_code == 200
            assert client.put(url, json={"index_path": str(storage / "autre.db")}).status_code == 422
            outside = storage / "eg2" / ".." / "hors-index.db"
            assert client.put(url, json={"index_path": str(outside)}).status_code == 422
            invalid_name = storage / "eg2" / "invalid\x00.db"
            assert client.put(url, json={"index_path": str(invalid_name)}).status_code == 422
            colon = storage / "eg2" / "index:second.db"
            assert client.put(url, json={"index_path": str(colon)}).status_code == 422
            assert client.get("/v1/settings").json()["memory"]["index_path"] == str(old_index)

            managed = storage / "eg2" / "profil" / "index.db"
            accepted = client.put(url, json={"index_path": str(managed)})
            assert accepted.status_code == 200, accepted.text
            assert Path(accepted.json()["index_path"]) == managed.resolve()
            assert not managed.exists()
            assert client.put(url, json={"index_path": ""}).json()["index_path"] == ""
    finally:
        engine.dispose()


def _passage(source, ordinal, text, vector):
    return {"source": source, "ordinal": ordinal, "text": text, "vector": vector}


def test_hybrid_ranking_prefers_the_newest_dated_delivery_note():
    rows = [
        _passage("s-new", 0, "BON DE LIVRAISON BL-2026-014 du 12/11/2026", [0.8, 0.6]),
        _passage("s-new", 1, "Reste à livrer : 4 vannes inox.", [0.8, 0.6]),
        _passage("s-old", 0, "BON DE LIVRAISON BL-2024-002 du 05/03/2024", [0.8, 0.6]),
        _passage("s-old", 1, "Reste à livrer : 1 vanne inox.", [0.8, 0.6]),
        _passage("s-note", 0, "Note interne sur l'organisation des congés 2027.", [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quel est le dernier reliquat resté à livrer ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "s-new"
    assert hits[0]["text"] == "Reste à livrer : 4 vannes inox."
    assert hits[-1]["source"] == "s-note"


def test_hybrid_ranking_reaches_added_lines_in_orders_and_change_proposals():
    rows = [
        _passage("po", 0, "PURCHASE ORDER 4711\nAdded Lines: supplémentaire câblage salle de contrôle.",
                 [1.0, 0.0]),
        _passage("change", 0,
                 "CHANGE PROPOSAL CP-12\nAdded Lines: supplémentaire et ajout de chemins de câbles.",
                 [1.0, 0.0]),
        _passage("base", 0, "PURCHASE ORDER 4712\nBase scope: armoires salle de contrôle.",
                 [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quelles prestations complémentaires ont été commandées ?", rows, [1.0, 0.0])
    assert [hit["source"] for hit in hits] == ["po", "change", "base"]


def test_hybrid_ranking_keeps_procedure_sections_and_open_point_identifiers():
    rows = [
        _passage("manual", 0, "Mode opératoire de mise en place : purger le circuit puis raccorder.",
                 [1.0, 0.0]),
        _passage("lop", 0, "Synthèse LOP : points ouverts 4 et 5 clos.", [1.0, 0.0]),
        _passage("commercial", 0, "Synthèse commerciale annuelle des ventes.", [1.0, 0.0]),
        _passage("install", 0, "La mise en place des équipements est planifiée.", [1.0, 0.0]),
    ]
    hits = hybrid_rank("Où trouver le mode opératoire de mise en place et la synthèse LOP ?",
                       rows, [1.0, 0.0])
    assert {hit["source"] for hit in hits[:2]} == {"manual", "lop"}
    assert all(hit["source"] != "commercial" for hit in hits[:3])


def test_hybrid_ranking_keeps_an_exact_reference_ahead_of_similar_wording():
    rows = [
        _passage("target", 0, "Référence BL-2026-014 expédiée.", [0.6, 0.8]),
        _passage("wording", 0, "Bon de livraison et reliquat à livrer confirmés.", [1.0, 0.0]),
    ]
    hits = hybrid_rank("BL-2026-014", rows, [1.0, 0.0])
    assert hits[0]["source"] == "target"


def test_hybrid_ranking_is_bounded_and_deterministic():
    rows = [_passage(f"s{index}", 0, f"Note technique numéro {index} sur les vannes.", [1.0, 0.0])
            for index in range(30)]
    first = hybrid_rank("vannes", rows, [1.0, 0.0])
    second = hybrid_rank("vannes", rows, [1.0, 0.0])
    assert len(first) == 24
    assert [hit["id"] for hit in first] == [hit["id"] for hit in second]


def test_hybrid_ranking_spreads_a_repeated_folder_without_dropping_a_passage():
    rows = [_passage("classeur", index, f"Procédure de montage, étape {index} : vannes inox 316L.",
                     [1.0, 0.0]) for index in range(40)]
    rows += [_passage(f"plan-{index}", 0, f"Vanne inox 316L : plan de recollement {index}.",
                      [1.0, 0.0]) for index in range(4)]
    hits = hybrid_rank("vannes inox 316L montage", rows, [1.0, 0.0], 44)
    assert len(hits) == 44
    assert len({hit["text"] for hit in hits}) == 44
    sources = [hit["source"] for hit in hits]
    assert sources[2] != "classeur"
    assert sum(1 for source in sources if source == "classeur") == 40
    longest = run = 1
    for head, source in zip(sources[:12], sources[1:12]):
        run = run + 1 if source == head else 1
        longest = max(longest, run)
    assert longest <= 2


def test_hybrid_ranking_keeps_a_reference_cluster_ahead_of_diversification():
    rows = [_passage("classeur", index, f"Vanne inox 316L repère {index}.", [1.0, 0.0])
            for index in range(10)]
    rows += [_passage("reference", ordinal, text, [1.0, 0.0]) for ordinal, text in enumerate((
        "Bon de livraison BL-2026-014 : vannes inox 316L.",
        "BL-2026-014 reçu : vannes inox 316L conformes.",
        "BL-2026-014 : reliquat de vannes inox 316L."))]
    hits = hybrid_rank("BL-2026-014 vannes inox 316L", rows, [1.0, 0.0], 13)
    assert [hit["source"] for hit in hits[:3]] == ["reference"] * 3
    assert [hit["source"] for hit in hits[3:]] == ["classeur"] * 10


def test_french_question_reaches_added_lines_and_change_proposals():
    rows = [
        _passage("po", 0, "PURCHASE ORDER 8123\nAdded Lines: câblage et armoires complémentaires.",
                 [1.0, 0.0]),
        _passage("change", 0, "CHANGE PROPOSAL CP-77\nAdded Lines: évolutions hors marché initial.",
                 [1.0, 0.0]),
        _passage("base", 0, "PURCHASE ORDER 8120\nBase scope: armoires de la salle de contrôle.",
                 [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quelles prestations ou évolutions complémentaires ont été commandées ?",
                       rows, [1.0, 0.0])
    assert {hit["source"] for hit in hits[:2]} == {"po", "change"}
    assert hits[-1]["source"] == "base"


def test_french_spare_parts_question_reaches_english_spare_lists():
    rows = [
        _passage("spares", 0, "SPARE PARTS LIST\nSpare Category: filters and seals.", [1.0, 0.0]),
        _passage("proposal", 0, "Proposition commerciale : fourniture de matériels divers.",
                 [1.0, 0.0]),
        _passage("manual", 0, "Notice d'utilisation et d'entretien courant.", [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quelles pièces de rechange sont proposées ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "spares"


def test_french_site_setup_question_reaches_the_operating_procedure_sheet():
    rows = [
        _passage("procedure", 0, "MODE OPERATOIRE\nPréparation et balisage du chantier avant pose.",
                 [1.0, 0.0]),
        _passage("notice", 0, "NOTICE DE MONTAGE\nMise en place des équipements sur site.",
                 [1.0, 0.0]),
        _passage("commercial", 0, "Synthèse commerciale annuelle des ventes.", [1.0, 0.0]),
    ]
    hits = hybrid_rank("Où est la feuille de chantier pour la mise en place ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "procedure"


def test_french_latest_remaining_question_reaches_the_newest_delivery_note():
    rows = [
        _passage("bl-2027", 0, "BON DE LIVRAISON BL-2027-003 du 08/01/2027\nReste à livrer : 2 vannes.",
                 [1.0, 0.0]),
        _passage("bl-2025", 0, "BON DE LIVRAISON BL-2025-041 du 09/01/2025\nReste à livrer : 6 vannes.",
                 [1.0, 0.0]),
        _passage("mail", 0, "Relance de la livraison des vannes, sans date.", [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quel est le dernier reste à livrer ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "bl-2027"


def test_french_ce_and_serial_question_ignores_the_determiner():
    rows = [
        _passage("ce", 0, "DÉCLARATION CE DE CONFORMITÉ\nMachine SN-4471.", [1.0, 0.0]),
        _passage("chatter", 0, "Ce document rappelle ce que ce service a reçu ce mois.", [1.0, 0.0]),
        _passage("warranty", 0, "Certificat de garantie de deux ans.", [1.0, 0.0]),
    ]
    hits = hybrid_rank("Où sont les déclarations CE et les numéros de série ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "ce"
    assert hits[0]["hybrid_score"] > max(hit["hybrid_score"] for hit in hits[1:])


def test_passage_date_reads_iso_french_and_written_dates():
    assert passage_date("Livraison du 12/11/2026, rappel 03/02/2024") == date(2026, 11, 12)
    assert passage_date("Publié le 5 mars 2025") == date(2025, 3, 5)
    assert passage_date("Échéance 2027-01-09") == date(2027, 1, 9)
    assert passage_date("Aucune date dans ce passage") is None


def test_recall_caps_evidence_and_never_crosses_projects(tmp_path):
    async def run():
        project, _ = seed()
        _, foreign_source = seed()
        contents = {}
        with SessionLocal() as db:
            for index in range(30):
                source = Source(project_id=project, status="resolved", source_type="document",
                                original_uri=f"test://cap/{index}", sha256=uuid.uuid4().hex)
                db.add(source)
                db.flush()
                text = f"Vanne inox 316L repère {index}."
                db.add(SourceArtifact(source_id=source.id, kind="body_text", content_text=text))
                contents[source.id] = text
            db.commit()
        adapter = EG2MemoryAdapter(SessionLocal, channel=Channel(), path=tmp_path / "index.db")
        for source_id, text in contents.items():
            await adapter.remember_evidence(project, text, {"source_id": source_id})
        hits = await adapter.recall(project, "316L vanne", ["evidence"])
        assert len(hits) == 24
        assert {hit["source_id"] for hit in hits} <= set(contents)
        assert foreign_source not in {hit["source_id"] for hit in hits}

    asyncio.run(run())


def test_spare_table_outranks_a_dominant_document_of_incidental_mentions():
    rows = [_passage("gros-dossier", index,
                     f"Compte rendu {index} : les pièces de rechange sont évoquées sans liste.",
                     [1.0, 0.0]) for index in range(811)]
    rows.append(_passage("table", 0,
                         "SPARE PARTS LIST\nSpare Category | Part Type | Part No\n"
                         "Seals | Mechanical | 4471", [0.7, 0.7]))
    hits = hybrid_rank("Quelles pièces de rechange sont proposées ?", rows, [1.0, 0.0])
    assert len(hits) == 24
    assert hits[0]["source"] == "table"


def test_a_title_alone_awards_no_structural_evidence():
    query = "Quelles pièces de rechange sont proposées ?"
    assert _structure_scores(query, ["SPARE PARTS LIST\nNotre offre reste à confirmer."]) == [0.0]
    assert _structure_scores(query, ["Spare Category | Part Type | Part No\nSeals"]) == [1.0]


def test_a_titled_spare_page_does_not_beat_the_table_it_announces():
    rows = [
        _passage("titre", 0, "SPARE PARTS LIST\nNotre offre reste à confirmer.", [1.0, 0.0]),
        _passage("table", 0, "Spare Category | Part Type | Part No\nSeals | Mechanical | 4471",
                 [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quelles pièces de rechange sont proposées ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "table"
    assert hits[0]["hybrid_score"] > hits[1]["hybrid_score"]


def test_site_question_promotes_the_operating_procedure_sheet():
    rows = [_passage(f"notice-{index}", 0,
                     f"Préparation du chantier : mise en place des équipements, fiche {index}.",
                     [1.0, 0.0]) for index in range(200)]
    rows.append(_passage("procedure", 0,
                         "MODE OPERATOIRE\nBalisage et préparation du chantier avant pose.",
                         [1.0, 0.0]))
    hits = hybrid_rank("Où est la feuille de chantier pour la mise en place ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "procedure"


def test_added_lines_stay_attached_to_the_purchase_order_that_carries_them():
    rows = [
        _passage("po-base", 0, "PURCHASE ORDER 8120\nBase scope: armoires salle de contrôle.",
                 [1.0, 0.0]),
        _passage("po-added", 0, "PURCHASE ORDER 8123\nAdded Lines: câblage complémentaire.",
                 [1.0, 0.0]),
        _passage("change", 0, "CHANGE PROPOSAL CP-77\nAutres évolutions complémentaires.",
                 [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quelles prestations complémentaires ont été commandées ?",
                       rows, [1.0, 0.0])
    assert hits[0]["source"] == "po-added"
    assert len(hits) == 3


def test_contract_addition_reaches_the_change_proposal_form():
    rows = [
        _passage("form", 0, "CHANGE PROPOSAL FORM CP-14\nComplément de commande : câblage "
                            "supplémentaire.", [1.0, 0.0]),
        _passage("po", 0, "PURCHASE ORDER 8099\nBase scope: armoires salle de contrôle.",
                 [1.0, 0.0]),
        _passage("mail", 0, "Échange sur les prestations complémentaires, sans formulaire.",
                 [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quel complément de commande a été formalisé ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "form"


def test_latest_delivery_question_reads_the_dated_delivery_field():
    rows = [
        _passage("bl-2027", 0, "BON DE LIVRAISON BL-2027-003\nDate de livraison : 08/01/2027\n"
                               "Reste à livrer : 2 vannes.", [1.0, 0.0]),
        _passage("bl-2026", 0, "BON DE LIVRAISON BL-2026-041\nDate de livraison : 09/01/2026\n"
                               "Reste à livrer : 6 vannes.", [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quel est le dernier reste à livrer ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "bl-2027"


def test_planning_question_uses_the_milestone_labels_requested_together():
    rows = [
        _passage("planning", 0, "PLANNING DES JALONS\nFAT 03/2027 puis SAT 05/2027.", [1.0, 0.0]),
        _passage("fat", 0, "Compte rendu FAT : tests en usine réussis.", [1.0, 0.0]),
        _passage("sat", 0, "Compte rendu SAT : réception sur site.", [1.0, 0.0]),
    ]
    hits = hybrid_rank("Quel est le planning des jalons FAT et SAT ?", rows, [1.0, 0.0])
    assert hits[0]["source"] == "planning"


def test_many_similar_candidates_without_headers_stay_stable_and_unboosted():
    from concurrent.futures import ThreadPoolExecutor

    rows = [_passage(f"note-{index}", 0,
                     f"PIÈCES DE RECHANGE évoquées dans la note {index}.", [1.0, 0.0])
            for index in range(300)]
    rows.append(_passage("table", 0, "Spare Category | Part Type | Part No\nSeals", [1.0, 0.0]))
    query = "Quelles pièces de rechange sont proposées ?"
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: hybrid_rank(query, rows, [1.0, 0.0]), range(8)))
    assert all(len(result) == 24 for result in results)
    assert all([hit["id"] for hit in result] == [hit["id"] for hit in results[0]]
               for result in results)
    assert results[0][0]["source"] == "table"
    assert results[0][1]["source"] != "table"


def test_excel_export_cell_headers_are_read_as_spare_table_columns():
    text = ("Page 1 Feuille : Final Copy\n"
            "A7 = Item No. | D7 = Spare Category (E/P/H/M/S/T) | I7 = Part Type (SP/DP/ASP)")
    assert _structure_scores("Quelles pièces de rechange sont proposées ?", [text]) == [1.0]


def test_excel_export_cell_header_is_read_as_a_procedure_title():
    text = "D2 = MODE OPERATOIRE\nB12 = Préparation | D12 = Balisage du chantier"
    scores = _structure_scores("Où est la feuille de chantier pour la mise en place ?", [text])
    assert scores == [pytest.approx(0.9)]


def test_excel_export_mid_row_procedure_title_is_still_a_title():
    text = ("Page 1 Feuille : MODE OP\n"
            "B2 = Date de création: | D2 = MODE OPERATOIRE\n"
            "B12 = Préparation | D12 = Balisage du chantier autour du poste")
    scores = _structure_scores("Où est la feuille de chantier pour la mise en place ?", [text])
    assert scores == [pytest.approx(0.9)]


def test_excel_export_headers_accept_multi_letter_columns_and_sheet_titles():
    text = ("Page 12 Feuille : Spare Parts List\n"
            "AA12 = Part Type | AB103 = Spare Category | C7 = Part No")
    assert _structure_scores("Quelles pièces de rechange sont proposées ?", [text]) == [1.0]


def test_ordinary_prose_about_a_cell_is_not_a_header():
    text = ("A7 correspond à Item No. | D7 correspond à Spare Category "
            "| I7 correspond à Part Type")
    assert _structure_scores("Quelles pièces de rechange sont proposées ?", [text]) == [0.0]
