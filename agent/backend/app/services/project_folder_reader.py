"""Lecture isolée d'un fichier de dossier projet, sans exécution ni macro.

`extract_file` remet le fichier à la sandbox documentaire
(`app.services.document_sandbox`, kind `project_folder`) : copie temporaire,
intégrité basse, mémoire et durée bornées, aucun accès réseau. La source n'est
jamais modifiée et aucun script, macro ou pièce jointe n'est exécuté.

Réponse : `{text, status, reason, pages}` avec un statut parmi
`read | partial | empty | unsupported | error | cad`. Aucune limite métier de
texte n'est appliquée : seule la capacité de la sandbox borne le résultat. La
lecture accepte donc les gros documents du dossier (aucun plafond de pages ni de
cellules), sans relâcher le confinement ni les bornes d'archive.
"""
from __future__ import annotations

import re
import unicodedata
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from zipfile import BadZipFile, ZipFile

STATUSES = ("read", "partial", "empty", "unsupported", "error", "cad")
MAX_ARCHIVE_ENTRIES = 10_000
# Seules les parties XML bornent un document Office : les médias d'un fichier
# volumineux ne doivent pas empêcher la lecture du texte métier.
MAX_XML_BYTES = 100 * 1024 * 1024

TEXT_SUFFIXES = {".txt", ".md"}
DELIMITED_SUFFIXES = {".csv", ".tsv"}
GANTT_SUFFIXES = {".gan"}
# JSON est un texte : il est restitué tel quel, jamais analysé ni interprété.
JSON_SUFFIXES = {".json"}
# En-têtes qui signent un courriel MIME égaré sous une extension PDF. Leur
# présence et leur concordance remplacent la signature « %PDF- » absente. Seul
# l'en-tête est lu à ce stade ; le corps n'est interprété qu'ensuite.
MAIL_HEADERS = ("subject", "from", "date", "to")
MAX_MAIL_HEAD_BYTES = 64 * 1024

# Indices convergents d'un dessin technique. Aucun chemin de fichier n'est
# consulté : la décision repose uniquement sur la géométrie et le texte lu.
# Cartouche français : titre, indice, visa et échelle du plan.
CAD_CARTOUCHE = (
    "cartouche", "indice", "echelle", "dessine par", "verifie par",
    "approuve par", "plan n", "numero de plan", "titre du plan", "format a0",
    "format a1", "format a2", "format a3", "cadre",
)
# Cartouche anglais : mêmes champs de plan, autre langue de bureau d'études.
CAD_TITLE_BLOCK = (
    "drawn", "checked", "approved", "sst", "scale", "sheet", "drawing no",
    "drawing number", "title block", "third angle", "first angle",
    "unless otherwise specified", "all dimensions", "dimensions in mm",
    "general tolerance", "do not scale", "projection",
)
CAD_TECHNIQUE = (
    "cao", "dao", "tolerance", "cotation", "isometrique", "soudure",
    "assemblage", "percage", "alesage", "filetage", "taraudage", "acier",
    "inox", "aluminium", "elevation", "coupe a-a", "coupe b-b",
    "vue de dessus", "vue de face", "vue laterale", "repere", "materiau",
    "section a-a", "surface finish", "heat treatment", "roughness",
    "welding", "thread", "machining", "deburr", "chamfer", "section view",
)
CAD_SCALE = re.compile(r"\b1\s*[:/]\s*(?:2|2\.5|5|10|20|25|50|100|200|500|1000|2000)\b")
CAD_TOLERANCE = re.compile(r"\bit\d{1,2}\b|\b[hg]\d{1,2}\b|±\s*\d")
# Normes de dessin (cotation, tolérances, formats) : leur mention signe un
# cartouche ou un cadre normalisé, quel que soit le pays d'origine du plan.
CAD_NORMS = (
    ("ISO 2768", re.compile(r"\biso\s*2768\b")),
    ("ISO 1101", re.compile(r"\biso\s*1101\b")),
    ("ISO 8015", re.compile(r"\biso\s*8015\b")),
    ("ISO 5455", re.compile(r"\biso\s*5455\b")),
    ("ISO 5457", re.compile(r"\biso\s*5457\b")),
    ("ISO 286", re.compile(r"\biso\s*286\b")),
    ("ASME Y14", re.compile(r"\b(?:asme|ansi)\s*y\s*14(?:\.\d+)?\b")),
    ("DIN 7168", re.compile(r"\bdin\s*7168\b")),
    ("NF E 04", re.compile(r"\bnf\s*e\s*0?4\b")),
    ("BS 8888", re.compile(r"\bbs\s*8888\b")),
    ("JIS B 0405", re.compile(r"\bjis\s*b\s*0?405\b")),
)
# Formats ISO 216 (A0 à A4) en points, portrait ou paysage : un plan porte un
# format normalisé, une notice se contente du format du traitement de texte.
CAD_FORMATS = (
    ("A4", (595.0, 842.0)),
    ("A3", (842.0, 1191.0)),
    ("A2", (1191.0, 1684.0)),
    ("A1", (1684.0, 2384.0)),
    ("A0", (2384.0, 3370.0)),
)
CAD_FORMAT_TOLERANCE = 0.04
# Cotes de plan : diamètre, rayon, filetage, cote en mm ou en degrés, tolérance
# chiffrée, répétition « 2x45 ». Leur densité distingue un plan d'une note,
# même quand le plan porte beaucoup de texte.
CAD_DIMENSION = re.compile(
    r"ø\s*\d+(?:[.,]\d+)?"
    r"|\br\s*\d+(?:[.,]\d+)?"
    r"|\bm\s?\d+(?:[x×]\d+(?:[.,]\d+)?)?"
    r"|\b\d+(?:[.,]\d+)?\s*(?:mm|cm|°)"
    r"|\b\d+(?:[.,]\d+)?\s*±\s*\d+(?:[.,]\d+)?"
    r"|\b\d+\s*[x×]\s*\d+(?:[.,]\d+)?"
)
_NUMERAL = re.compile(r"\d+(?:[.,]\d+)?")
CAD_DIM_MIN = 8
CAD_NUMERALS_MIN = 20
# Score minimal d'indices convergents : norme de dessin, cartouche et format
# normalisé se croisent ; aucun indice ne conclut seul.
CAD_SCORE_THRESHOLD = 4
# Producteurs déclarés par les logiciels de CAO/DAO. Cette identité ne sert que
# de signal complémentaire : la décision exige aussi une géométrie de dessin et
# l'absence de prose. Aucun nom de fichier ni code d'affaire n'est consulté.
CAD_SOFTWARE = (
    ("CATIA", re.compile(r"\bcatia\b")),
    ("SolidWorks", re.compile(r"\bsolid\s?works\b")),
    ("Solid Edge", re.compile(r"\bsolid\s?edge\b")),
    ("AutoCAD", re.compile(r"\bauto\s?cad\b")),
    ("Autodesk", re.compile(r"\bautodesk\b")),
    ("DraftSight", re.compile(r"\bdraftsight\b")),
    ("Creo", re.compile(r"\bcreo\b|\bpro\s?/\s?engineer\b")),
    ("Siemens NX", re.compile(r"\bsiemens\b|\bnx\b")),
    ("Inventor", re.compile(r"\binventor\b")),
    ("Dassault Systèmes", re.compile(r"\bdassault\b")),
    ("BricsCAD", re.compile(r"\bbricscad\b")),
    ("ZWCAD", re.compile(r"\bzwcad\b")),
)
# Densité de prose au-delà de laquelle il s'agit d'un texte courant, pas d'un plan.
CAD_WORDS_PER_PAGE = 250
_SENTENCE = re.compile(r"[.!?]$")
_SLIDE_PART = re.compile(r"ppt/slides/slide(\d+)\.xml$", re.IGNORECASE)
_HTML_SKIP = frozenset({"script", "style", "head", "iframe", "object", "embed", "template", "svg",
                        "noscript", "canvas"})
_HTML_BLOCK = frozenset({"p", "div", "br", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5",
                         "h6", "table", "section", "article", "header", "footer", "pre",
                         "blockquote", "ul", "ol", "dt", "dd"})


class _HtmlText(HTMLParser):
    """Texte courant d'une page web, contenu actif ignoré (rien n'est exécuté)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.skipped = 0

    def handle_starttag(self, tag, attrs):
        if tag in _HTML_SKIP:
            self.skipped += 1
        elif tag in _HTML_BLOCK:
            self.chunks.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag in _HTML_BLOCK:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in _HTML_SKIP:
            self.skipped = max(self.skipped - 1, 0)
        elif tag in _HTML_BLOCK:
            self.chunks.append("\n")

    def handle_data(self, data):
        if not self.skipped:
            self.chunks.append(data)


def extract_file(path: Path) -> dict:
    """Lit un fichier de dossier projet dans la sandbox et retourne le contrat."""
    path = Path(path)
    from app.services.document_sandbox import extract
    try:
        payload = extract(path, path.name, "project_folder")
    except (ValueError, OSError) as exc:
        return _result("", "error", _short(exc, "Fichier illisible ; original conservé."))
    return _normalise(payload)


def _extract_local(path: Path, filename: str) -> dict:
    """Point d'entrée du worker isolé ; le chemin est la copie de la sandbox."""
    try:
        return _dispatch(Path(path), Path(filename).suffix.casefold())
    except (OSError, ValueError, KeyError, BadZipFile, RuntimeError, MemoryError) as exc:
        return _result("", "error", _short(exc, "Lecture impossible ; original conservé."))


def _dispatch(path: Path, suffix: str) -> dict:
    if suffix == ".pdf":
        return _extract_pdf(path)
    if suffix in {".xlsx", ".xlsm"}:
        return _extract_workbook(path)
    if suffix in {".docx", ".docm"}:
        return _extract_word(path)
    if suffix in {".pptx", ".pptm"}:
        return _extract_slides(path)
    if suffix in GANTT_SUFFIXES:
        return _extract_gantt(path)
    if suffix == ".eml":
        return _extract_mail(path)
    if suffix in {".html", ".htm"}:
        return _extract_html(path)
    if suffix in TEXT_SUFFIXES | DELIMITED_SUFFIXES:
        return _text_result(_decode_text(path.read_bytes()))
    if suffix in JSON_SUFFIXES:
        # Texte UTF-8 inerte : le contenu est restitué sans être analysé.
        return _text_result(path.read_bytes().decode("utf-8-sig", errors="replace"))
    label = suffix or "sans extension"
    return _result("", "unsupported", f"Format non pris en charge : {label}.", 0)


def _extract_pdf(path: Path) -> dict:
    if _misnamed_mail(path):
        result = _extract_mail(path)
        note = "Format réel : courriel MIME malgré l'extension PDF."
        result["reason"] = f"{result['reason']} {note}".strip()
        return result
    light = _pdf_light(path)
    if light is not None:
        reason = _cad_reason(light)
        if reason:
            return _result("", "cad", reason, light["pages"])
    pages = _pdf_pages(path)
    if not pages:
        return _result("", "empty", "Le PDF ne contient aucune page lisible.", 0)
    return _document_result(pages, "Page")


def _misnamed_mail(path: Path) -> bool:
    """Courriel MIME rangé sous une extension PDF, sinon faux.

    Un PDF commence par « %PDF- ». Sans cette signature, les en-têtes Subject,
    From, Date et To sont lus par `BytesHeaderParser` : leur présence et leur
    concordance signent un courriel. Un en-tête dupliqué et contradictoire, un
    en-tête absent ou un contenu binaire ne concluent pas. Le corps n'est lu
    qu'après la décision, par `_extract_mail`.
    """
    try:
        with path.open("rb") as handle:
            head = handle.read(MAX_MAIL_HEAD_BYTES)
    except OSError:  # fichier inaccessible : la lecture PDF signalera l'erreur
        return False
    if b"\x00" in head or head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"%PDF-"):
        return False
    from email.parser import BytesHeaderParser
    try:
        headers = BytesHeaderParser().parsebytes(head)
    except Exception:  # en-têtes illisibles : aucun courriel n'est reconnu
        return False
    for name in MAIL_HEADERS:
        values = [_fold(str(value)) for value in headers.get_all(name, []) if str(value).strip()]
        if not values or len(set(values)) != 1:
            return False
    return True


def _pdf_light(path: Path) -> dict | None:
    """Géométrie, indices producteur et texte d'un extrait de pages.

    Aucun plafond de pages n'intervient : le tri lit trois pages au plus (début,
    milieu, fin), ce qui reconnaît aussi une liasse de plans homogènes. Un PDF
    que pypdf ne peut pas ouvrir est échantillonné par le moteur local.
    """
    light = _pdf_light_pypdf(path)
    if light is None:
        light = _pdf_light_pdfium(path)
    return light


def _pdf_light_pypdf(path: Path) -> dict | None:
    """Échantillon de pages lu par pypdf, sinon None (moteur suivant)."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            reader.decrypt("")
        pages = reader.pages
        count = len(pages)
        samples: list[dict] = []
        for index in _cad_sample_indexes(count):
            try:
                page = pages[index]
            except Exception:  # page inaccessible : les autres restent lisibles
                continue
            size = None
            try:
                box = page.mediabox
                size = (float(box.width), float(box.height))
            except Exception:  # géométrie absente : le dessin n'est pas conclu
                size = None
            try:
                text = page.extract_text() or ""
            except Exception:  # une page malformée ne bloque pas la détection
                text = ""
            samples.append(_cad_page(text, size))
        return {"pages": count, "samples": samples, "producers": _pdf_producers(reader)}
    except Exception:  # pré-lecture indicative : l'extraction réelle signale l'erreur
        return None


def _pdfium_open(path: Path):
    """Document local pypdfium2, sinon None.

    Aucun mot de passe n'est fourni : un PDF protégé reste fermé, la protection
    n'est ni devinée ni contournée. Un moteur absent ou un fichier corrompu ne
    fait pas échouer la lecture, le moteur suivant prend le relais.
    """
    try:
        import pypdfium2 as pdfium
    except ImportError:  # moteur local non installé : pas de repli de ce type
        return None
    try:
        return pdfium.PdfDocument(str(path))
    except Exception:  # document chiffré, corrompu ou moteur indisponible
        return None


def _close_quietly(resource) -> None:
    """Libère une page ou un textpage sans masquer la lecture en cours."""
    if resource is None:
        return
    try:
        resource.close()
    except Exception:  # libération best effort : rien à signaler à l'appelant
        pass


def _pdf_light_pdfium(path: Path) -> dict | None:
    """Échantillon de pages lu par pypdfium2 quand pypdf ne peut pas ouvrir.

    Le tri lit les mêmes trois pages (début, milieu, fin), une page après
    l'autre, puis referme chaque page et le document.
    """
    document = _pdfium_open(path)
    if document is None:
        return None
    try:
        count = len(document)
        samples = [_pdfium_sample(document, index) for index in _cad_sample_indexes(count)]
        return {"pages": count, "samples": samples, "producers": _pdfium_producers(document)}
    except Exception:  # échantillonnage indicatif : l'extraction réelle signalera
        return None
    finally:
        _close_quietly(document)


def _pdfium_sample(document, index: int) -> dict:
    """Indices de dessin d'une page échantillonnée, géométrie et texte compris."""
    page = textpage = None
    size = None
    text = ""
    try:
        page = document[index]
    except Exception:  # page inaccessible : les autres restent lisibles
        return _cad_page("", None)
    try:
        try:
            width, height = page.get_size()
            size = (float(width), float(height))
        except Exception:  # géométrie absente : le dessin n'est pas conclu
            size = None
        try:
            textpage = page.get_textpage()
            text = textpage.get_text_bounded() or ""
        except Exception:  # une page malformée ne bloque pas la détection
            text = ""
    finally:
        _close_quietly(textpage)
        _close_quietly(page)
    return _cad_page(text, size)


def _pdfium_producers(document) -> str:
    """Producteur et créateur déclarés, lus par pypdfium2 (identité logicielle)."""
    try:
        metadata = document.get_metadata_dict() or {}
    except Exception:  # métadonnées illisibles : le tri reste sur la géométrie
        return ""
    values: list[str] = []
    for key in ("Producer", "Creator", "/Producer", "/Creator"):
        try:
            value = metadata.get(key)
        except Exception:
            value = None
        if isinstance(value, str) and value.strip():
            values.append(value)
    return " ".join(values)


def _cad_sample_indexes(count: int) -> list[int]:
    """Pages échantillonnées : début, milieu et fin d'une liasse homogène."""
    if count <= 0:
        return []
    if count <= 3:
        return list(range(count))
    return sorted({0, count // 2, count - 1})


def _pdf_producers(reader) -> str:
    """Producteur et créateur déclarés par le PDF (identité du logiciel)."""
    try:
        metadata = reader.metadata or {}
    except Exception:  # métadonnées illisibles : le tri reste sur la géométrie
        return ""
    values: list[str] = []
    for key in ("/Producer", "/Creator"):
        try:
            value = metadata.get(key)
        except Exception:
            value = None
        if isinstance(value, str) and value.strip():
            values.append(value)
    return " ".join(values)


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(char for char in decomposed if not unicodedata.combining(char)).split())


def _cad_reason(light: dict) -> str:
    """Dessin technique probable, sans lecture détaillée, sinon chaîne vide."""
    samples = light.get("samples") or []
    if not samples:
        return ""
    software = _cad_software(light.get("producers", ""))
    analysed = [page for page in samples if page["words"]]
    if not analysed:
        # Sans texte extractible, seul un producteur CAO explicite conclut : le
        # plan est alors signalé au lieu d'être présenté comme une page vide.
        if software:
            return (f"Dessin technique probable : {_cad_geometry(samples)}, "
                    f"produit par {software}, sans texte extractible ; "
                    "lecture détaillée non effectuée.")
        return ""
    evidence = [_cad_evidence(page, software) for page in analysed]
    if not all(evidence):
        # Une page narrative dans l'échantillon : la liasse reste une notice et
        # son texte est conservé intégralement.
        return ""
    scope = (_cad_geometry(analysed) if len(analysed) == 1
             else f"liasse homogène de {len(analysed)} pages concordantes")
    details = ", ".join(dict.fromkeys(item for part in evidence for item in part.split(" | ")))
    return (f"Dessin technique probable : {scope}, {details} ; "
            "lecture détaillée non effectuée.")


def _cad_page(text: str, size) -> dict:
    """Indices de dessin mesurés sur une page : cartouche, normes, cotes."""
    folded = _fold(text)
    return {
        "size": size,
        "format": _cad_format(size),
        "words": len(folded.split()),
        "sentences": sum(1 for line in text.splitlines()
                         if len(line.split()) >= 8 and _SENTENCE.search(line.strip())),
        "cartouche": (sum(1 for marker in CAD_CARTOUCHE if marker in folded)
                      + sum(1 for marker in CAD_TITLE_BLOCK if marker in folded)),
        "technique": (sum(1 for marker in CAD_TECHNIQUE if marker in folded)
                      + (1 if CAD_SCALE.search(folded) else 0)
                      + (1 if CAD_TOLERANCE.search(folded) else 0)),
        "norms": [label for label, pattern in CAD_NORMS if pattern.search(folded)],
        "dimensions": len(CAD_DIMENSION.findall(folded)),
        "numerals": len(_NUMERAL.findall(folded)),
        "large": bool(size) and (size[0] >= 700 or size[1] >= 1000),
    }


def _cad_format(size) -> str:
    """Format ISO 216 de la page (A0 à A4), portrait ou paysage, sinon vide."""
    if not size:
        return ""
    short, long_side = sorted(size)
    for label, (ref_short, ref_long) in CAD_FORMATS:
        if (abs(short - ref_short) <= ref_short * CAD_FORMAT_TOLERANCE
                and abs(long_side - ref_long) <= ref_long * CAD_FORMAT_TOLERANCE):
            return label
    return ""


def _cad_geometry(pages) -> str:
    """Emprise de la page la plus grande de l'échantillon, pour la réponse."""
    sizes = [page["size"] for page in pages if page.get("size")]
    if not sizes:
        return "géométrie inconnue"
    width = max(size[0] for size in sizes)
    height = max(size[1] for size in sizes)
    return f"page {width:.0f}×{height:.0f} pt"


def _cad_score(page: dict) -> int:
    """Croisement d'indices indépendants : aucun ne suffit seul à conclure."""
    score = 2 if page["norms"] else 0
    score += 2 if page["cartouche"] >= 2 else (1 if page["cartouche"] else 0)
    score += 1 if page["format"] else 0
    score += 1 if page["technique"] >= 2 else 0
    score += 1 if page["dimensions"] >= CAD_DIM_MIN else 0
    return score


def _cad_evidence(page: dict, software: str) -> str:
    """Indices d'une page de plan, joints par « | », sinon chaîne vide."""
    if not page["words"]:
        return f"produit par {software}" if software else ""
    if _cad_prose(page):
        return ""
    if software and page["large"]:
        return f"produit par {software}"
    if page["cartouche"] < 1 or _cad_score(page) < CAD_SCORE_THRESHOLD:
        return ""
    parts: list[str] = []
    if page["norms"]:
        parts.append("norme " + " / ".join(page["norms"][:2]))
    if page["cartouche"] >= 2:
        parts.append("cartouche")
    if page["format"]:
        parts.append(f"format {page['format']}")
    if page["technique"] >= 2:
        parts.append("vocabulaire de dessin")
    if page["dimensions"] >= CAD_DIM_MIN:
        parts.append(f"{page['dimensions']} cotes")
    return " | ".join(parts)


def _cad_software(producers: str) -> str:
    """Logiciel de CAO déclaré par les métadonnées du PDF, sinon chaîne vide."""
    folded = _fold(producers or "")
    if not folded:
        return ""
    for label, pattern in CAD_SOFTWARE:
        if pattern.search(folded):
            return label
    return ""


def _cad_prose(page: dict) -> bool:
    """Texte courant : dense en mots ou composé de phrases, donc pas un plan.

    Un plan très coté dépasse le plafond de mots sans cesser d'être un plan : la
    densité de cotes lève alors ce plafond.
    """
    dense = page["dimensions"] >= CAD_DIM_MIN or page["numerals"] >= CAD_NUMERALS_MIN
    if dense:
        return False
    if page["words"] > CAD_WORDS_PER_PAGE:
        return True
    return page["sentences"] > 1


def _pdf_pages(path: Path) -> list:
    from backend.app.services.cdc_extraction import _extract_pdf
    error: Exception | None = None
    try:
        # Lecture du dossier projet : aucune limite de pages (lecture isolée).
        pages = _extract_pdf(path, max_pages=None)
    except Exception as exc:  # erreur pypdf : un autre moteur peut lire le texte
        pages, error = [], exc
    if pages and any(page.text.strip() for page in pages):
        return pages
    # Moteur local pypdfium2 avant PyMuPDF : mêmes repères de page que pypdf.
    pages_pdfium = _pdf_pages_pdfium(path)
    if any(page.text.strip() for page in pages_pdfium):
        return pages_pdfium
    pages_fitz = _pdf_pages_fitz(path)
    if pages_fitz:
        return pages_fitz
    if pages_pdfium:
        return pages_pdfium
    if pages:
        return pages
    if error is not None:
        # Les deux moteurs ont échoué : l'erreur pypdf reste la référence.
        raise ValueError(str(error)) from error
    return []


def _pdf_pages_pdfium(path: Path) -> list:
    """Repli pypdfium2 page après page ; moteur absent, chiffré ou invalide = [].

    Aucun mot de passe n'est fourni et aucune protection n'est contournée. Chaque
    page et son textpage sont refermés avant la page suivante ; une page
    illisible garde son repère de page, sans texte.
    """
    from backend.app.services.cdc_extraction import _text_page
    document = _pdfium_open(path)
    if document is None:
        return []
    pages: list = []
    try:
        for index in range(len(document)):
            pages.append(_text_page(_pdfium_page_text(document, index), index + 1))
    except Exception:  # document interrompu : les pages déjà lues restent valables
        pass
    finally:
        _close_quietly(document)
    return pages


def _pdfium_page_text(document, index: int) -> str:
    """Texte borné à la page, une seule page en mémoire à la fois."""
    page = textpage = None
    try:
        page = document[index]
        textpage = page.get_textpage()
        return textpage.get_text_bounded() or ""
    except Exception:  # une page malformée reste signalée sans texte
        return ""
    finally:
        _close_quietly(textpage)
        _close_quietly(page)


def _pdf_pages_fitz(path: Path) -> list:
    """Repli PyMuPDF quand pypdf ne rend aucun texte ; absent = pas de repli."""
    try:
        import fitz
    except ImportError:
        return []
    from backend.app.services.cdc_extraction import _text_page
    try:
        with fitz.open(str(path)) as document:
            return [_text_page(page.get_text("text") or "", index)
                    for index, page in enumerate(document, start=1)]
    except Exception:  # moteur indisponible : le résultat pypdf reste prioritaire
        return []


def _extract_workbook(path: Path) -> dict:
    _check_archive(path)
    from backend.app.services.cdc_extraction import _extract_xlsx
    # Lecture du dossier projet : aucune limite de cellules (lecture isolée),
    # les protections d'archive et de sandbox restent appliquées.
    return _document_result(_extract_xlsx(path, max_cells=None), "Feuille")


def _extract_word(path: Path) -> dict:
    _check_archive(path)
    from backend.app.services.cdc_extraction import _extract_docx
    result = _document_result(_extract_docx(path), "Page")
    if path.suffix.casefold() == ".docm":
        note = "Macros non exécutées."
        result["reason"] = f"{result['reason']} {note}".strip()
    return result


def _extract_slides(path: Path) -> dict:
    _check_archive(path)
    from defusedxml import ElementTree as SafeElementTree
    from backend.app.services.cdc_extraction import _text_page
    with ZipFile(path) as archive:
        parts = []
        for name in archive.namelist():
            match = _SLIDE_PART.match(name)
            if match:
                parts.append((int(match.group(1)), name))
        if not parts:
            raise ValueError("Présentation sans diapositive lisible.")
        slides = []
        for number, name in sorted(parts):
            root = SafeElementTree.fromstring(archive.read(name))
            lines = []
            for paragraph in _iter_local(root, "p"):
                text = " ".join("".join(node.text or "" for node in _iter_local(paragraph, "t")).split())
                if text:
                    lines.append(text)
            slides.append(_text_page("\n".join(lines), number))
    return _document_result(slides, "Diapositive")


def _extract_gantt(path: Path) -> dict:
    root = _gantt_root(path)
    tasks: list[str] = []

    def walk(element, depth: int) -> None:
        for child in element:
            if _local_name(child.tag) != "task":
                continue
            name = _task_field(child, "name") or "Tâche sans nom"
            start = _task_field(child, "start") or "—"
            duration = _task_field(child, "duration") or "—"
            complete = _task_field(child, "complete") or "—"
            tasks.append(f"{'  ' * depth}{name} | début : {start} | durée : {duration} | "
                         f"avancement : {complete}")
            walk(child, depth + 1)

    container = root if _local_name(root.tag) == "tasks" else next(
        (element for element in root.iter() if _local_name(element.tag) == "tasks"), None)
    if container is not None:
        walk(container, 0)
    if not tasks:
        return _result("", "empty", "Aucune tâche lisible dans le planning.", 0)
    header = root.get("name") or ""
    text = "\n".join(([f"Projet : {header}"] if header else []) + tasks)
    return _result(text, "read", f"{len(tasks)} tâche(s) hiérarchisées.", 1)


def _gantt_root(path: Path):
    from defusedxml import ElementTree as SafeElementTree
    if zipfile.is_zipfile(path):
        with ZipFile(path) as archive:
            names = [name for name in archive.namelist() if name.casefold().endswith(".xml")]
            if not names:
                raise ValueError("Planning sans partie XML lisible.")
            name = next((item for item in names
                         if Path(item).name.casefold() == "project.xml"), names[0])
            with archive.open(name) as part:
                return SafeElementTree.parse(part).getroot()
    with path.open("rb") as part:
        return SafeElementTree.parse(part).getroot()


def _task_field(element, name: str) -> str:
    value = element.get(name)
    if value is None:
        for child in element:
            if _local_name(child.tag) == name:
                value = child.text or ""
                break
    return (value or "").strip()


def _extract_mail(path: Path) -> dict:
    from email import policy
    from email.parser import BytesParser
    message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    plain: list[str] = []
    html: list[str] = []
    attachments: list[str] = []
    for part in message.walk():
        if part.is_multipart():
            continue
        filename = part.get_filename()
        if filename:
            attachments.append(Path(filename).name)
            continue
        try:
            content = part.get_content()
        except (KeyError, LookupError, ValueError):
            continue
        if not isinstance(content, str):
            continue
        if part.get_content_type() == "text/plain":
            plain.append(content)
        elif part.get_content_type() == "text/html":
            html.append(content)
    body = "\n\n".join(plain) if plain else "\n\n".join(_html_text(item) for item in html)
    # Objet et date du courriel : repères de chronologie transmis avec le texte.
    header: list[str] = []
    subject = " ".join(str(message.get("Subject") or "").split())
    if subject:
        header.append(f"Objet : {subject}")
    date = message.get("Date")
    if date is not None:
        from email.utils import parsedate_to_datetime
        try:
            moment = parsedate_to_datetime(str(date))
        except (TypeError, ValueError):
            moment = None
        label = (moment.isoformat(sep=" ", timespec="minutes") if moment
                 else " ".join(str(date).split()))
        if label:
            header.append(f"Date : {label}")
    result = _text_result("\n".join(part for part in ("\n".join(header), body) if part.strip()))
    if attachments:
        # Signalement nominatif, sans contenu actif : seule l'enveloppe est lue.
        note = f"Pièces jointes non lues : {', '.join(attachments)}."
        signal = _clean_text(f"{result['text']}\n\n{note}" if result["text"] else note)
        result["text"] = signal
        result["reason"] = f"{result['reason']} {note}".strip()
        result["status"] = "partial"
    return result


def _extract_html(path: Path) -> dict:
    return _text_result(_html_text(_decode_text(path.read_bytes())))


def _html_text(source: str) -> str:
    parser = _HtmlText()
    parser.feed(source)
    parser.close()
    return "".join(parser.chunks)


def _text_result(text: str) -> dict:
    cleaned = _clean_text(text)
    if not cleaned.strip():
        return _result("", "empty", "Aucun texte lisible dans le fichier.", 1)
    return _result(cleaned, "read", "", 1)


def _document_result(pages, unit: str) -> dict:
    if not pages:
        return _result("", "empty", f"Aucun {unit.casefold()} lisible.", 0)
    blocks: list[str] = []
    missing: list[str] = []
    for page in pages:
        label = page.printed_page or page.physical_page
        text = (page.text or "").strip()
        if text:
            blocks.append(f"--- {unit} {label} ---\n{text}")
        else:
            missing.append(str(label))
            blocks.append(f"--- {unit} {label} (sans texte) ---")
    if len(missing) == len(pages):
        # Les repères de page restent hors du texte métier : rien n'a été lu.
        return _result("", "empty",
                       f"Aucun texte extractible sur {len(pages)} {unit.casefold()}(s).", len(pages))
    reason = ""
    status = "read"
    if missing:
        status = "partial"
        reason = (f"{unit}(s) sans texte : {', '.join(missing)} "
                  f"sur {len(pages)} ; texte partiel conservé.")
    return _result("\n\n".join(blocks), status, reason, len(pages))


def _check_archive(path: Path) -> None:
    """Borne les parties XML sans compter les médias d'un document Office."""
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise ValueError(f"Archive Office : plus de {MAX_ARCHIVE_ENTRIES} parties.")
        xml_bytes = sum(entry.file_size for entry in entries if _is_xml_part(entry.filename))
    if xml_bytes > MAX_XML_BYTES:
        raise ValueError("Parties XML du document trop volumineuses.")


def _is_xml_part(name: str) -> bool:
    return name.casefold().endswith((".xml", ".rels"))


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _iter_local(root, name: str):
    """Éléments de nom local donné, quel que soit leur espace de noms."""
    return (element for element in root.iter() if _local_name(element.tag) == name)


def _clean_text(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines()]
    return "\n".join(lines).strip("\n")


def _normalise(payload) -> dict:
    if not isinstance(payload, dict):
        return _result("", "error", "Réponse du lecteur de document invalide.", 0)
    text = payload.get("text")
    status = payload.get("status")
    reason = payload.get("reason")
    pages = payload.get("pages")
    if (not isinstance(text, str) or status not in STATUSES or not isinstance(reason, str)
            or type(pages) is not int or pages < 0):
        return _result("", "error", "Résultat du lecteur de document invalide.", 0)
    return _result(text, status, reason, pages)


def _result(text: str, status: str, reason: str = "", pages: int = 0) -> dict:
    return {"text": text if isinstance(text, str) else "",
            "status": status if status in STATUSES else "error",
            "reason": reason or "", "pages": max(int(pages), 0)}


def _decode_text(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _short(exc: Exception, default: str) -> str:
    return str(exc)[:500] or default
