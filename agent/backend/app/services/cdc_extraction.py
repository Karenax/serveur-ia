"""Moteur d'analyse CDC repris de XPilot (extraction document + citations).

Port fidèle de `backend/app/services/cdc_document_extraction.py` (XPilot) :
mêmes formats, mêmes seuils de qualité, même détection du texte barré.

Les pages PDF qui portent un tableau de livraison ou de commande sont relues en
mode « layout » : le texte courant de pypdf fusionne la quantité et le reste à
livrer dans l'article, ce qui rend les colonnes et les citations ambiguës.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from pypdf import PdfReader
from pypdf.errors import PdfReadError

ALLOWED_CDC_SUFFIXES = {".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".txt", ".md"}
MAX_EXTRACTED_CELLS = 200_000
MAX_PDF_PAGES = 2000
WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# Sentinelle des limites optionnelles : la valeur par défaut reste celle du CDC,
# un appelant explicite peut passer une borne plus haute ou `None` (sans limite).
# `None` désigne une lecture volontairement non bornée, réservée à la lecture
# d'un fichier déjà présent dans le dossier projet.
_DEFAULT_LIMIT = object()

# En-têtes de tableaux de livraison (BL) et de lignes de commande client.
COSTING_COLUMNS = (
    "poste", "article", "designation", "qte", "quantite", "reste a livrer",
    "commande", "prix unitaire", "montant", "total ht", "total ttc", "remise",
    "tva", "reference", "bon de livraison", "ligne",
)
# Un seul de ces libellés suffit, avec un autre, à reconnaître un tableau :
# les mots « article », « poste » ou « commande » apparaissent aussi en prose.
COSTING_COLUMN_MARKERS = frozenset({
    "qte", "quantite", "reste a livrer", "prix unitaire", "montant",
    "total ht", "total ttc", "remise", "tva", "bon de livraison",
})

# Documents dont le texte courant met un champ par ligne : la page est relue en
# mode « layout » même quand aucun en-tête de tableau n'est reconnu, sinon les
# colonnes (quantité, reste à livrer, prix) se confondent avec les libellés.
PURCHASE_ORDER_MARKERS = ("purchase order", "po number", "total net value excluding")
PURCHASE_ORDER_PAIR = ("each", "work specifications")
DELIVERY_NOTE_MARKERS = ("bon de livraison", "reste a livrer", "livraison n°")


class CdcExtractionError(ValueError):
    """Document illisible ou format non pris en charge."""


@dataclass(frozen=True)
class ExtractedPage:
    physical_page: int
    printed_page: str | None
    text: str
    quality: float
    visual_review_required: bool


def validate_cdc_filename(file_name: str) -> str:
    normalized = Path(file_name).name.strip()
    if not normalized or normalized in {".", ".."}:
        raise CdcExtractionError("Le nom du document CDC est invalide.")
    if Path(normalized).suffix.casefold() not in ALLOWED_CDC_SUFFIXES:
        allowed = ", ".join(sorted(ALLOWED_CDC_SUFFIXES))
        raise CdcExtractionError(
            f"Format CDC non pris en charge. Formats autorises : {allowed}.")
    return normalized


def extract_document(path: Path, file_name: str) -> list[ExtractedPage]:
    from app.services.document_sandbox import extract_cdc
    return extract_cdc(path, file_name)


def _extract_document_local(path: Path, file_name: str) -> list[ExtractedPage]:
    suffix = Path(file_name).suffix.casefold()
    try:
        if suffix in {".docx", ".xlsx", ".xlsm"}:
            with ZipFile(path) as archive:
                entries = archive.infolist()
                if len(entries) > 10000 or sum(x.file_size for x in entries) > 100 * 1024 * 1024:
                    raise CdcExtractionError("Document décompressé trop volumineux")
        if suffix == ".pdf":
            return _extract_pdf(path)
        if suffix == ".docx":
            return _extract_docx(path)
        if suffix in {".xlsx", ".xlsm"}:
            return _extract_xlsx(path)
        if suffix in {".csv", ".txt", ".md"}:
            return [_text_page(_decode_text(path.read_bytes()), 1)]
    except (BadZipFile, OSError, ValueError, KeyError, PdfReadError) as exc:
        raise CdcExtractionError(f"Le document ne peut pas etre extrait : {exc}") from exc
    raise CdcExtractionError("Le format du document CDC n'est pas pris en charge.")


def _extract_pdf(path: Path, max_pages: int | None | object = _DEFAULT_LIMIT) -> list[ExtractedPage]:
    """Texte du PDF, page par page.

    `max_pages` borne la lecture ; la valeur par défaut est celle du CDC. La
    lecture d'un fichier du dossier projet passe `None` : aucun plafond de pages,
    les autres protections (sandbox, archives, mémoire) restant en place.
    """
    limit = MAX_PDF_PAGES if max_pages is _DEFAULT_LIMIT else max_pages
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:  # pypdf expose des erreurs moteur spécifiques
            raise CdcExtractionError("Le PDF est chiffre et ne peut pas etre analyse.") from exc
    pages: list[ExtractedPage] = []
    if limit is not None and len(reader.pages) > limit:
        raise CdcExtractionError(f"Document limité à {limit} pages")
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = _pdf_page_text(page)
        except Exception:  # une page malformée reste visible pour revue
            text = ""
        pages.append(_text_page(text, index))
    if not pages:
        raise CdcExtractionError("Le PDF ne contient aucune page.")
    return pages


def _fold_label(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _is_costing_header(line: str) -> bool:
    """Reconnaît une ligne d'en-tête de tableau de livraison ou de commande."""
    folded = " ".join(_fold_label(line).split())
    if len(folded) < 4 or len(folded) > 120 or folded.endswith("."):
        return False
    hits = {label for label in COSTING_COLUMNS if label in folded}
    if len(hits) < 2:
        return False
    # Une phrase de prose contient beaucoup plus de mots que de libellés de
    # colonnes ; un en-tête de tableau est presque uniquement composé de ceux-ci.
    if len(folded.split()) > 2 * len(hits):
        return False
    return len(hits) >= 3 or bool(hits & COSTING_COLUMN_MARKERS)


def _column_starts(line: str) -> list[int]:
    """Retourne les débuts de colonnes, séparées par au moins deux espaces.

    Le premier bloc commence à 0 pour ne perdre aucun libellé situé avant la
    première colonne de l'en-tête.
    """
    starts: list[int] = []
    gap = 0
    for index, char in enumerate(line):
        if char == " ":
            gap += 1
            continue
        if not starts:
            starts.append(0)
        elif gap >= 2:
            starts.append(index)
        gap = 0
    return starts


def _layout_rows(layout: str) -> str:
    """Recompose le tableau en lignes « cellule<TAB>cellule ».

    Le texte est identique à celui de la page, à la ponctuation d'espacement
    près : les citations qui traversent plusieurs colonnes restent donc
    retrouvables. Une cellule vide garde sa place pour que le reste à livrer ne
    se confonde pas avec la quantité.
    """
    lines = [line.rstrip() for line in layout.splitlines()]
    header = next((index for index, line in enumerate(lines) if _is_costing_header(line)), None)
    if header is None:
        return ""
    starts = _column_starts(lines[header])
    if len(starts) < 2:
        return ""
    rows: list[str] = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        if index < header:
            rows.append(line.strip())
            continue
        cells: list[str] = []
        start = 0
        for position, fixed in enumerate(starts):
            start = max(start, fixed)
            end = starts[position + 1] if position + 1 < len(starts) else len(line)
            end = max(end, start)
            # Un libellé plus long que sa colonne ne doit pas être coupé en deux.
            while 0 < end < len(line) and line[end - 1] != " " and line[end] != " ":
                end += 1
            cells.append(line[start:end].strip())
            start = end
        if any(cells):
            rows.append("\t".join(cells).rstrip("\t"))
    return "\n".join(rows)


_CELL_SEPARATOR = re.compile(r" {2,}")

# Un séparateur décimal accepté par les documents déjà pris en charge.
_DECIMAL_SEPARATORS = frozenset(",.")


def _layout_lines(layout: str) -> str:
    """Sépare les colonnes de chaque ligne du mode « layout » par tabulation.

    Utilisé lorsqu'aucun en-tête n'est reconnu : toutes les lignes sont
    conservées, sans exiger de libellé de tableau. Un blanc unique reste dans la
    cellule ; une suite de blancs ouvre une colonne. Deux nombres séparés par des
    blancs restent deux colonnes, sauf s'ils forment un nombre groupé par
    milliers (« 1 250,00 »), seul cas où le regroupement est certain.
    """
    rows: list[str] = []
    for raw in layout.splitlines():
        line = raw.replace("\t", "  ").rstrip()
        if not line.strip():
            continue
        cells: list[str] = []
        for field in _CELL_SEPARATOR.split(line.strip()):
            if not field:
                continue
            if cells and _joins_thousands(cells[-1], field):
                cells[-1] = f"{cells[-1]} {field}"
            else:
                cells.append(field)
        if cells:
            rows.append("\t".join(cells))
    return "\n".join(rows)


def _joins_thousands(left: str, right: str) -> bool:
    """Deux champs forment un nombre groupé par milliers (« 1 250,00 »).

    Le groupement n'est retenu que s'il est démontrable : le champ de droite
    commence par un groupe de trois chiffres (suivi d'une partie décimale ou de
    la fin du champ) et le champ de gauche se termine par un entier court. Sinon
    un espacement large sépare deux colonnes numériques distinctes
    (« 10   2.50 »), qui ne doivent pas être réunies.
    """
    tokens = left.split()
    if not tokens:
        return False
    token = tokens[-1]
    if not token.isdigit() or len(token) > 3:
        return False
    return _is_thousands_group(right)


def _is_thousands_group(field: str) -> bool:
    """Un groupe de milliers : trois chiffres, puis une décimale ou rien."""
    digits = 0
    for char in field:
        if not char.isdigit():
            break
        digits += 1
        if digits > 3:
            return False
    if digits != 3:
        return False
    rest = field[3:]
    if not rest:
        return True
    if rest[0] not in _DECIMAL_SEPARATORS:
        return False
    return rest[1:].isdigit() or not rest[1:]


def _is_structured_document(plain: str) -> bool:
    """Commande anglaise ou bordereau français au texte courant éclaté par champ."""
    folded = " ".join(_fold_label(plain).split())
    if not folded:
        return False
    if any(marker in folded for marker in (*PURCHASE_ORDER_MARKERS, *DELIVERY_NOTE_MARKERS)):
        return True
    return all(marker in folded for marker in PURCHASE_ORDER_PAIR)


def _pdf_page_text(page) -> str:
    """Texte d'une page, colonnes préservées lorsqu'un tableau est reconnu.

    Une commande étrangère ou un bordereau au texte éclaté par champ est relu en
    mode « layout » même sans en-tête reconnu : chaque ligne est alors rendue en
    cellules séparées par des tabulations.
    """
    plain = page.extract_text() or ""
    structured = _is_structured_document(plain)
    if not structured and not any(_is_costing_header(line) for line in plain.splitlines()):
        return plain
    try:
        layout = page.extract_text(extraction_mode="layout") or ""
    except Exception:  # moteur pypdf sans mode layout : conserver le texte courant
        return plain
    if not layout:
        return plain
    rows = _layout_rows(layout)
    if rows:
        return rows
    if structured:
        return _layout_lines(layout) or plain
    return plain


def _extract_docx(path: Path) -> list[ExtractedPage]:
    from defusedxml import ElementTree as SafeElementTree  # noqa: PLC0415 (optionnel)

    with ZipFile(path) as archive:
        xml = archive.read("word/document.xml")
    root = SafeElementTree.fromstring(xml)
    lines: list[str] = []
    for paragraph in root.iter(f"{{{WORD_NS}}}p"):
        fragments: list[str] = []
        for run in paragraph.iter(f"{{{WORD_NS}}}r"):
            run_text = "".join(node.text or "" for node in run.iter(f"{{{WORD_NS}}}t")).strip()
            if not run_text:
                continue
            struck = run.find(f"{{{WORD_NS}}}rPr/{{{WORD_NS}}}strike") is not None
            fragments.append(f"[BARRE] {run_text}" if struck else run_text)
        line = " ".join(fragments).strip()
        if line:
            lines.append(line)
    return [_text_page("\n".join(lines), 1)]


def _extract_xlsx(path: Path, max_cells: int | None | object = _DEFAULT_LIMIT) -> list[ExtractedPage]:
    """Texte du classeur, feuille par feuille.

    `max_cells` borne les cellules renseignées ; la valeur par défaut est celle du
    CDC. La lecture d'un fichier du dossier projet passe `None` : aucun plafond de
    cellules, les autres protections (archive, sandbox) restant en place.
    """
    limit = MAX_EXTRACTED_CELLS if max_cells is _DEFAULT_LIMIT else max_cells
    workbook = load_workbook(filename=path, read_only=True, data_only=True, keep_links=False)
    pages: list[ExtractedPage] = []
    extracted_cells = 0
    try:
        for page_number, sheet in enumerate(workbook.worksheets, start=1):
            lines = [f"Feuille : {sheet.title}"]
            for row in sheet.iter_rows():
                row_values: list[str] = []
                for cell in row:
                    if cell.value is None or str(cell.value).strip() == "":
                        continue
                    extracted_cells += 1
                    if limit is not None and extracted_cells > limit:
                        raise CdcExtractionError(
                              f"Plus de {limit} cellules renseignées. "
                              f"Scindez le classeur à partir de la feuille « {sheet.title} », cellule {cell.coordinate}, "
                              "puis importez les parties.")
                    row_values.append(f"{cell.coordinate} = {_cell_text(cell.value)}")
                if row_values:
                    lines.append(" | ".join(row_values))
            pages.append(_text_page("\n".join(lines), page_number, sheet.title))
    finally:
        workbook.close()
    return pages or [_text_page("", 1)]


def _cell_text(value: object) -> str:
    """Valeur d'une cellule sur la ligne de sa coordonnée.

    Une observation saisie sur plusieurs lignes est repliée en espaces : la
    ligne du classeur reste ainsi repérable par ses coordonnées, et une
    citation qui traverse la cellule garde les mêmes mots.
    """
    return " ".join(str(value).replace("\r\n", "\n").replace("\r", "\n").split())


def _text_page(text: str, physical_page: int, printed_page: str | None = None) -> ExtractedPage:
    cleaned = "\n".join(line.strip() for line in text.replace("\r", "\n").splitlines())
    cleaned = "\n".join(line for line in cleaned.splitlines() if line)
    length = len(cleaned)
    quality = 1.0 if length >= 200 else 0.5 if length >= 30 else 0.2 if length else 0.0
    return ExtractedPage(physical_page=physical_page, printed_page=printed_page, text=cleaned,
                         quality=quality, visual_review_required=quality < 0.5)


def _decode_text(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")
