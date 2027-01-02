"""Inventaire générique : périmètre, classement, empreintes et confinement."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app.services import project_folder_inventory as inventory_module
from backend.app.services.project_folder_inventory import (
    InventoryError,
    inventory,
    safe_file,
)


def write(root: Path, relative: str, content: bytes = b"contenu") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def by_path(root: Path) -> dict[str, dict]:
    return {entry["path"]: entry for entry in inventory(root)}


def assert_shape(entry: dict) -> None:
    assert set(entry) == {"path", "size", "kind", "sha256", "duplicate_of", "reason", "mtime_ns"}
    assert isinstance(entry["path"], str)
    assert isinstance(entry["size"], int)
    assert isinstance(entry["sha256"], str) and len(entry["sha256"]) in (0, 64)
    assert isinstance(entry["duplicate_of"], str)
    assert isinstance(entry["reason"], str)
    assert isinstance(entry["mtime_ns"], int)


def test_classes_are_extension_based_and_paths_posix(tmp_path):
    root = tmp_path / "Affaire"
    cases = {
        "devis/Proposition.PDF": "document",
        "devis/note.TXT": "document",
        "devis/donnees.csv": "document",
        "devis/compte.ods": "document",
        "devis/ancien.doc": "document",
        "cao/plan.CATPart": "cad",
        "cao/ensemble.CATProduct": "cad",
        "cao/trace.dxf": "cad",
        "cao/modele.stp": "cad",
        "medias/photo.JPG": "media",
        "medias/film.mp4": "media",
        "archives/lot.ZIP": "archive",
        "archives/sauvegarde.7z": "archive",
        "office/~$devis.docx": "temporary",
        "office/verrou.tmp": "temporary",
        "divers/inconnu.bin": "unsupported",
        # Un nom de dossier ne doit jamais exclure un document.
        "temporaire/rapport.pdf": "document",
        "archives/ancien.pdf": "document",
        "brouillons/analyse.md": "document",
    }
    for relative in cases:
        # Contenu distinct par fichier : ce test porte sur le classement, pas
        # sur le dédoublonnage (les empreintes identiques sont couvertes plus bas).
        write(root, relative, f"contenu {relative}".encode())

    entries = list(inventory(root))
    assert len(entries) == len(cases)
    assert len({entry["path"] for entry in entries}) == len(cases)
    result = {entry["path"]: entry for entry in entries}
    for relative, kind in cases.items():
        entry = result[relative]
        assert_shape(entry)
        assert entry["kind"] == kind
        source = root / relative
        assert entry["size"] == source.stat().st_size
        assert entry["mtime_ns"] == source.stat().st_mtime_ns
        if kind == "document":
            assert entry["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
        else:
            assert entry["sha256"] == ""
        assert entry["duplicate_of"] == ""
    assert result["cao/plan.CATPart"]["reason"] == ""
    assert "\\" not in "".join(entry["path"] for entry in entries)


def test_traversal_is_complete_deterministic_and_deep(tmp_path):
    root = tmp_path / "Projet"
    deep = root
    for level in range(8):
        deep = deep / f"niveau{level}"
    write(deep, "profond.pdf", b"profond")
    write(root, "surface.txt")
    write(root, "a/b/c/d/e/f/document.docx", b"docx")
    write(root, "a/autre.pdf", b"autre")

    first = list(inventory(root))
    second = list(inventory(root))
    assert first == second
    paths = [entry["path"] for entry in first]
    assert len(paths) == len(set(paths)) == 4
    assert "surface.txt" in paths
    assert "a/autre.pdf" in paths
    assert "a/b/c/d/e/f/document.docx" in paths
    assert "niveau0/niveau1/niveau2/niveau3/niveau4/niveau5/niveau6/niveau7/profond.pdf" in paths


def test_binary_documents_are_deduplicated_with_provenance(tmp_path):
    root = tmp_path / "Projet"
    payload = b"%PDF-1.7 meme contenu"
    write(root, "a/copie.pdf", payload)
    write(root, "b/copie.pdf", payload)
    write(root, "c/copie.pdf", payload)
    write(root, "a/version.pdf", b"%PDF-1.7 autre version")
    write(root, "a/version2.pdf", b"%PDF-1.7 autre version")
    write(root, "modele/modele.docx", b"PK identique")
    write(root, "modele/duplicata.docx", b"PK identique")

    result = by_path(root)
    assert result["a/copie.pdf"]["kind"] == "document"
    assert result["a/copie.pdf"]["duplicate_of"] == ""
    for copy in ("b/copie.pdf", "c/copie.pdf"):
        assert result[copy]["kind"] == "duplicate"
        assert result[copy]["duplicate_of"] == "a/copie.pdf"
        assert result[copy]["sha256"] == result["a/copie.pdf"]["sha256"]
        assert copy in result[copy]["reason"]
    assert result["a/version.pdf"]["kind"] == "document"
    assert result["a/version2.pdf"]["duplicate_of"] == "a/version.pdf"
    assert result["modele/duplicata.docx"]["duplicate_of"] == ""
    assert result["modele/modele.docx"]["duplicate_of"] == "modele/duplicata.docx"


def test_versions_and_non_documents_are_never_confused(tmp_path):
    root = tmp_path / "Projet"
    write(root, "x/plan.catpart", b"CAO un")
    write(root, "y/plan.catpart", b"CAO un")
    write(root, "x/image.png", b"\x89PNG identique")
    write(root, "y/image.png", b"\x89PNG identique")
    write(root, "x/texte.txt", "même texte".encode())
    write(root, "y/texte.txt", "même texte".encode())
    write(root, "x/archive.zip", b"PK factice")
    write(root, "y/archive.zip", b"PK factice")

    result = by_path(root)
    for relative in ("x/plan.catpart", "y/plan.catpart"):
        assert result[relative]["kind"] == "cad"
        assert result[relative]["sha256"] == ""
        assert result[relative]["duplicate_of"] == ""
    for relative in ("x/image.png", "y/image.png"):
        assert result[relative]["kind"] == "media"
        assert result[relative]["sha256"] == ""
    for relative in ("x/texte.txt", "y/texte.txt"):
        assert result[relative]["kind"] == "document"
        assert result[relative]["sha256"]
        assert result[relative]["duplicate_of"] == ""
    for relative in ("x/archive.zip", "y/archive.zip"):
        assert result[relative]["kind"] == "archive"
        assert result[relative]["sha256"] == ""

    write(root, "x/rapport.docx", b"version 1")
    write(root, "x/rapport-revise.docx", b"version 2")
    result = by_path(root)
    assert result["x/rapport.docx"]["kind"] == "document"
    assert result["x/rapport-revise.docx"]["kind"] == "document"
    assert result["x/rapport-revise.docx"]["duplicate_of"] == ""


def test_copy_envelope_limits_the_perimeter(tmp_path):
    root = tmp_path / "Affaire 42"
    write(root, "affaire 42/Documents/devis.pdf", b"%PDF perimetre")
    write(root, "affaire 42/Documents/sous/plan.catpart", b"CATIA")
    write(root, "analyses/rapport.pdf", b"%PDF voisin")
    write(root, "analyses/notes.txt", b"notes voisines")
    write(root, "hors.txt", b"hors")

    entries = list(inventory(root))
    result = {entry["path"]: entry for entry in entries}
    assert "affaire 42/Documents/devis.pdf" in result
    assert result["affaire 42/Documents/devis.pdf"]["kind"] == "document"
    assert result["affaire 42/Documents/sous/plan.catpart"]["kind"] == "cad"
    # Le reste de l'enveloppe est signalé sans être parcouru.
    assert result["analyses"]["kind"] == "outside"
    assert result["hors.txt"]["kind"] == "outside"
    assert "analyses/rapport.pdf" not in result
    assert "analyses/notes.txt" not in result
    assert {entry["path"] for entry in entries} == {
        "affaire 42/Documents/devis.pdf",
        "affaire 42/Documents/sous/plan.catpart",
        "analyses",
        "hors.txt",
    }
    for name in ("analyses", "hors.txt"):
        assert result[name]["size"] == 0
        assert result[name]["sha256"] == ""


def test_absent_envelope_keeps_full_traversal(tmp_path):
    root = tmp_path / "Projet"
    write(root, "docs/devis.pdf", b"pdf")
    write(root, "autre/notes.txt", b"notes")
    result = by_path(root)
    assert set(result) == {"docs/devis.pdf", "autre/notes.txt"}
    assert all(entry["kind"] != "outside" for entry in result.values())


def test_reparse_points_are_reported_never_followed(tmp_path):
    root = tmp_path / "Projet"
    outside = tmp_path / "Ailleurs"
    write(outside, "secret.pdf", b"%PDF secret")
    root.mkdir()
    try:
        (root / "raccourci").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Création de lien non autorisée sur ce poste")
    entries = list(inventory(root))
    result = {entry["path"]: entry for entry in entries}
    assert result["raccourci"]["kind"] == "error"
    assert "non suivi" in result["raccourci"]["reason"]
    assert not any(path.startswith("raccourci/") for path in result)


def test_unreadable_directory_is_explicit(tmp_path, monkeypatch):
    root = tmp_path / "Projet"
    write(root, "lisible.pdf", b"%PDF lisible")
    write(root, "prive/secret.pdf", b"%PDF secret")
    original = inventory_module._children

    def guarded(directory):
        if directory.name == "prive":
            return OSError(13, "Accès refusé")
        return original(directory)

    monkeypatch.setattr(inventory_module, "_children", guarded)
    result = by_path(root)
    assert result["lisible.pdf"]["kind"] == "document"
    assert result["prive"]["kind"] == "error"
    assert "illisible" in result["prive"]["reason"]


def test_more_than_five_thousand_files_and_deep_levels(tmp_path):
    root = tmp_path / "Volume"
    folders = [root / "n1" / f"n2-{index}" / "n3" / "n4" for index in range(5)]
    for folder in folders:
        folder.mkdir(parents=True)
    total = 5100
    for index in range(total):
        (folders[index % len(folders)] / f"f{index:05d}.txt").write_bytes(b"")
    entries = list(inventory(root))
    assert len(entries) == total
    assert len({entry["path"] for entry in entries}) == total
    assert all(entry["kind"] == "document" for entry in entries)
    deepest = max(len(Path(entry["path"]).parts) for entry in entries)
    assert deepest >= 5


def test_invalid_root_is_rejected(tmp_path):
    missing = tmp_path / "absent"
    with pytest.raises(InventoryError):
        list(inventory(missing))
    file_root = write(tmp_path, "fichier.txt")
    with pytest.raises(InventoryError):
        list(inventory(file_root))


def test_safe_file_revalidates_confinement(tmp_path):
    root = tmp_path / "Projet"
    target = write(root, "documents/sous/devis.pdf", b"%PDF")
    assert safe_file(root, "documents/sous/devis.pdf") == target
    assert safe_file(root, Path("documents") / "sous" / "devis.pdf") == target
    assert safe_file(root, "documents\\sous\\devis.pdf") == target

    for invalid in (
        "",
        ".",
        "..",
        "../evasion.pdf",
        "documents/../../evasion.pdf",
        str(target),
        "/etc/passwd",
        "C:/Windows/win.ini",
        "documents/sous",
        "documents/absent.pdf",
        "documents/sous/devis.pdf:flux",
    ):
        with pytest.raises(InventoryError):
            safe_file(root, invalid)

    try:
        (root / "lien").symlink_to(target)
    except (OSError, NotImplementedError):
        return
    with pytest.raises(InventoryError):
        safe_file(root, "lien")


class EntryState:
    """État annoncé d'une entrée, avec surcharges synthétiques.

    Reproduit le cas Windows où ``DirEntry.stat()`` annonce ``st_ino`` et
    ``st_dev`` à zéro alors que ``Path.lstat()`` connaît l'identité réelle.
    """

    def __init__(self, source, overrides=None):
        self._source = source
        self._overrides = dict(overrides or {})

    def __getattr__(self, name):
        if name in self._overrides:
            return self._overrides[name]
        return getattr(self._source, name)


class BiasedEntry:
    """Entrée de dossier dont l'état annoncé est celui de ``EntryState``."""

    def __init__(self, entry, overrides=None):
        self._entry = entry
        self._overrides = dict(overrides or {})
        self.name = entry.name
        self.path = entry.path

    def stat(self, *, follow_symlinks=True):
        return EntryState(self._entry.stat(follow_symlinks=follow_symlinks), self._overrides)


def bias_children(monkeypatch, overrides=None) -> None:
    """Fait annoncer aux entrées de dossier un état choisi par le test."""
    original = inventory_module._children

    def biased(directory):
        items = original(directory)
        if isinstance(items, OSError):
            return items
        return [BiasedEntry(item, overrides) for item in items]

    monkeypatch.setattr(inventory_module, "_children", biased)


def test_windows_zero_entry_identity_never_looks_replaced(tmp_path, monkeypatch):
    root = tmp_path / "Projet"
    payload = b"%PDF contenu identique"
    write(root, "copie/offre.pdf", payload)
    write(root, "devis/offre.pdf", payload)
    write(root, "notes/suivi.docx", b"PK docx")
    bias_children(monkeypatch, {"st_ino": 0, "st_dev": 0})

    result = by_path(root)
    for relative in ("copie/offre.pdf", "notes/suivi.docx"):
        entry = result[relative]
        assert_shape(entry)
        assert entry["kind"] != "error", entry["reason"]
        assert entry["reason"] == ""
        assert entry["sha256"] == hashlib.sha256((root / relative).read_bytes()).hexdigest()
    duplicate = result["devis/offre.pdf"]
    assert_shape(duplicate)
    assert duplicate["kind"] != "error", duplicate["reason"]
    assert duplicate["reason"] == "devis/offre.pdf : copie identique de copie/offre.pdf"
    assert result["copie/offre.pdf"]["kind"] == "document"
    assert result["devis/offre.pdf"]["kind"] == "duplicate"
    assert result["devis/offre.pdf"]["duplicate_of"] == "copie/offre.pdf"


def test_zero_identity_state_is_still_hashed_from_real_lstat(tmp_path):
    path = write(tmp_path, "devis.pdf", b"%PDF identite")
    announced = EntryState(path.lstat(), {"st_ino": 0, "st_dev": 0})

    assert inventory_module._sha256(path, announced) == hashlib.sha256(b"%PDF identite").hexdigest()


def test_stale_announced_state_is_reported_as_replaced(tmp_path):
    path = write(tmp_path, "devis.pdf", b"%PDF stable")
    real = path.lstat()
    stale = [
        SimpleNamespace(st_size=real.st_size + 1, st_mtime_ns=real.st_mtime_ns,
                        st_ino=real.st_ino, st_dev=real.st_dev),
        SimpleNamespace(st_size=real.st_size, st_mtime_ns=real.st_mtime_ns + 1,
                        st_ino=real.st_ino, st_dev=real.st_dev),
        # Une identité absente ne doit pas annuler les autres contrôles.
        SimpleNamespace(st_size=real.st_size + 1, st_mtime_ns=real.st_mtime_ns,
                        st_ino=0, st_dev=0),
    ]
    if inventory_module._identity(real) is not None:
        stale.append(SimpleNamespace(st_size=real.st_size, st_mtime_ns=real.st_mtime_ns,
                                     st_ino=real.st_ino + 1, st_dev=real.st_dev))
    for announced in stale:
        assert not inventory_module._matches_observed(real, announced)
        with pytest.raises(inventory_module.InventoryError):
            inventory_module._sha256(path, announced)


def test_document_swapped_before_opening_is_refused(tmp_path, monkeypatch):
    root = tmp_path / "Projet"
    observed = write(root, "devis.pdf", b"%PDF original")
    replacement = write(root, "devis-revise.pdf", b"%PDF remplacant plus long")
    announced = observed.lstat()
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    monkeypatch.setattr(
        inventory_module, "_open_readonly", lambda path: os.open(replacement, flags)
    )

    with pytest.raises(inventory_module.InventoryError):
        inventory_module._sha256(observed, announced)
