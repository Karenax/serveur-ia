"""Bilan de livraison non financier, construit uniquement à partir des textes.

Les pièces arrivent sous forme de texte extrait par pypdf en mode ``layout`` ou
page par page. Ce module ne lit aucun fichier : il normalise les lignes, apparie
les bons de livraison (BL) aux lignes de la commande (PO) par référence et numéro
de ligne, puis expose un avancement.

La couverture est une couverture **en valeur pondérée des BL** : pour chaque
ligne, ``prix * livré / commandé`` ; on somme puis on divise par la somme des
prix, séparément pour la base commandée et pour la commande après ajouts. Ce
n'est ni un taux physique (les lignes n'ont pas le même poids) ni un taux de
facturation : une facture (FA) ne compte jamais comme une livraison, et une
quantité facturée sans BL est donc comptée comme non justifiée.

Chaque ligne de la sortie structurée garde les BL qui la concernent avec leurs
valeurs d'origine (référence, quantité livrée sur ce bon, reste indiqué sur ce
bon) : les restes indiqués ne sont jamais sommés, et le reliquat cumulé de la
ligne reste ``commandé - livré``. Elle porte aussi sa pondération en pourcentage
à six décimales, calculée en ``Decimal``, sur la base initiale (ajouts exclus) et
sur la commande modifiée. Elle porte enfin sa contribution à la couverture, en
points de pourcentage, ``contribution_base_points`` et
``contribution_modified_points`` : poids de la ligne en % multiplié par la
couverture de la ligne en %, divisé par 100, calculé en ``Decimal`` non arrondi
puis arrondi à six décimales. Ces contributions se somment sans aucun montant et
forment la couverture publiée ; elles vérifient l'arithmétique des poids fournis,
tandis que recalculer les montants validerait les valeurs lues, et cette
distinction n'impose aucune conclusion. Les clés ``recalculation`` et ``scope``
rappellent la méthode et la portée : ces chiffres ne prouvent ni réception ni
avancement physique, et aucune conclusion n'est imposée.

La clé ``livraison`` porte une table de vérification par référence de BL et
numéro de ligne, lue dans les données d'origine : code article tel qu'il figure
sur le bon (s'il n'est pas sensible), numéro de ligne du PO et du BL, quantité
livrée sur ce bon, reste inscrit sur ce bon. Le numéro de ligne du PO et celui
du BL forment la clé ; un code normalisé ne suffit pas à lui seul. Deux
lectures divergentes, sur le code ou sur le numéro de ligne, sont citées avec
leur valeur et le BL en désaccord, au lieu d'être recollées en silence.

Aucun montant, nom ou date ne figure dans le résultat. Les prix et les totaux du
PO servent seulement à distinguer les lignes de base des lignes ajoutées et à
refuser une pièce incohérente (``{}``). Les ajouts sont uniquement ceux qui sont
explicitement repérés dans la désignation ; toute autre répartition est une
ambiguïté, donc refusée. Un BL portant un prix est refusé, afin de ne jamais
confondre facturation et avancement. Les documents étrangers (autre commande,
pièce annexe) sont ignorés au lieu d'être concaténés au BL. Une feuille de
classeur n'est jamais une commande : ses cellules ne sont lues que comme faits
structurés (points LOP, déclarations CE).
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

_TOLERANCE = Decimal("0.01")

_NUMBER_MARK = r"(?:n\s*[°º]\s*|no\.?\s*|nombre\s+|number\s+|num[eé]ro\s*|num\s*|#\s*)"
_PO_START = re.compile(r"\bpurchase\s+order\b|\bbon\s+de\s+commande\b", re.I)
# Le marqueur de numéro est obligatoire : « PO non reçue » n'est pas une commande.
_PO_REF = re.compile(
    r"\bp\.?\s*o\.?\s*"
    + _NUMBER_MARK
    + r"[:#]?\s*([A-Z0-9][A-Z0-9._/-]*)",
    re.I,
)
# Préfixe de pagination toléré devant un en-tête, jamais devant une cellule.
_PAGE_PREFIX = re.compile(r"^page\s+\d+\s+", re.I)
_BL_HEADER = re.compile(
    r"\b(?:bon\s+de\s+livraison|livraison|delivery\s+note)\b\s*"
    + _NUMBER_MARK
    + r"[:#]?\s*([A-Za-z0-9][A-Za-z0-9._/-]*)",
    re.I,
)
_FA_HEADER = re.compile(
    r"\b(?:facture|invoice)\b\s*"
    + _NUMBER_MARK
    + r"[:#]?\s*([A-Za-z0-9][A-Za-z0-9._/-]*)",
    re.I,
)
# Titres de pièces qui ne sont ni une commande, ni un BL, ni une facture.
_FOREIGN_START = re.compile(
    r"^(?:conditions\s+g[eé]n[eé]rales|cgv|certificat|attestation|devis|avoir"
    r"|packing\s+list|pro\s+forma|fiche\s+de\s+s[eé]curit[eé]|douane)\b",
    re.I,
)
_ORDER_CLIENT_REF = re.compile(
    r"\br[ée]f\.?\s*commande(?:\s+client)?\s*[:#]?\s*([A-Z0-9][A-Z0-9._/-]*)",
    re.I,
)
_ORDER_ANY_REF = re.compile(
    r"\b(?:commande|order)\s*(?:n\s*[°o]?\.?|no\.?|number|num[eé]ro|num|ref)\s*[:#]?\s*"
    r"([A-Z0-9][A-Z0-9._/-]*)",
    re.I,
)
_TOTAL_LINE = re.compile(r"\b(?:total|taxes?)\b", re.I)
_DECIMAL_AMOUNT = re.compile(r"\d[.,]\d{2}(?!\d)")
_DATE = r"\d{4}-\d{2}-\d{2}|\d{1,2}[/.]\d{1,2}[/.]\d{2,4}"
_DATE_ONLY = re.compile(rf"^(?:{_DATE})$")
_PO_ITEM = re.compile(
    rf"^(\d{{1,4}})\s+(.+?)\s+({_DATE})\s+(\d+(?:[.,]\d+)?)\s+(.+)$"
)
_BL_CODED = re.compile(
    r"^([A-Za-z][A-Za-z0-9._-]*)\s+(\d{1,4})\s+(\d+(?:[.,]\d+)?)\s+"
    r"(?:([A-Za-z]+)\s+)?(\d+(?:[.,]\d+)?)$"
)
_BL_NUMBERED = re.compile(
    r"^(\d{1,4})\s+(.+?)\s+(\d+(?:[.,]\d+)?)\s+(\d+(?:[.,]\d+)?)$"
)
_AMOUNT = re.compile(
    r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?"
    r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?"
    r"|\d+(?:[.,]\d+)?"
)
# Un prix, un montant, une taxe ou une devise : jamais dans un BL.
_PRICE = re.compile(
    r"\b(?:prix|price|montant|amount|tva|taxe?s?|total|pu|p\.u\.)\b"
    r"|(?:\bEUR\b|\bUSD\b|\bGBP\b|\bCHF\b)|€|\$",
    re.I,
)
_ADDED = re.compile(r"\b(?:ajout|ajout[ée]e?|added|avenant|suppl[ée]ment)\b", re.I)
# Une ligne de commande porte aussi des jalons (dont « FA », Final Acceptance) :
# ces libellés ne sont jamais une facture.
_FINAL_ACCEPTANCE = re.compile(r"\bfinal\s+acceptance\b|\bfa\s*\(\s*final", re.I)
# Poids et colis : des totaux de BL qui ne sont jamais des prix.
_WEIGHT = re.compile(r"\b(?:poids|weight)\b", re.I)
# Mentions légales de pied de page : un montant y figure sans être un prix.
_LEGAL = re.compile(
    r"\b(?:capital|rcs|siret|siren|ape|iban|bic|t[ée]l[ée]phone|fax|e-?mail"
    r"|rue|avenue|boulevard|impasse|code\s+postal|www|http)\b|@",
    re.I,
)
# Une ligne de tableau : un code ou un numéro de ligne suivi d'une valeur.
_TABLE_ROW = re.compile(r"^(?:[A-Za-z][A-Za-z0-9._-]*\s+)?\d{1,4}\s+\S")
_NUMERIC_CELL = re.compile(r"\d[\d \u00a0\u202f]*[.,]\d{2}")
_AMOUNT_CELL = re.compile(r"\d[\d \u00a0\u202f]*(?:[.,]\d{2})(?!\d)")
_PIPE = re.compile(r"\|")
_DASH = re.compile(r"[\u2013\u2014]")


def _decimal(raw: str) -> Decimal | None:
    token = raw.replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace("'", "")
    if "," in token and "." in token:
        if token.rfind(",") > token.rfind("."):
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    else:
        token = token.replace(",", ".")
    try:
        return Decimal(token)
    except InvalidOperation:
        return None


def _lines(texts: list[str]):
    for text in texts:
        if not isinstance(text, str):
            continue
        for raw in text.splitlines():
            line = " ".join(_DASH.sub("-", _PIPE.sub(" ", raw)).split())
            if line:
                yield line


def _clean_ref(value: str | None) -> str:
    return (value or "").strip().rstrip(".,;:").upper()


def _is_reference(value: str) -> bool:
    """Un identifiant de pièce porte au moins un chiffre et n'est pas une date."""
    return bool(value) and any(char.isdigit() for char in value) and not _DATE_ONLY.match(value)


def _po_header(line: str) -> str | None:
    """En-tête de commande reconnu en début de ligne seulement.

    Un numéro de commande cité au milieu d'une phrase ou d'une cellule de
    classeur (``... D11 = issu du V&V plan, PO non reçue ...``) n'est jamais un
    en-tête : la ligne doit commencer par l'en-tête et, s'il porte un numéro,
    celui-ci doit être une référence réelle (chiffres, pas une date). La valeur
    retournée est la référence trouvée, ou une chaîne vide pour un en-tête sans
    numéro (``PURCHASE ORDER`` seul), ou ``None`` si ce n'est pas un en-tête.
    """
    header = _PAGE_PREFIX.sub("", line)
    match = _PO_REF.match(header)
    if match:
        reference = _clean_ref(match.group(1))
        return reference if _is_reference(reference) else None
    return "" if _PO_START.match(header) else None


def _is_sheet_page(lines: list[str]) -> bool:
    """Vrai pour une feuille de classeur exportée en cellules, jamais un PO.

    Un classeur arrive sous la forme ``A11 = 186 | B11 = 2026-07-01``. Ses
    feuilles ne sont lues que par les faits structurés : elles ne prolongent
    jamais une commande ni un BL, même sans titre de feuille.
    """
    return any(_SHEET_START.match(line) or _CELL_VALUE.search(line) for line in lines)


def _same_order(left: str, right: str) -> bool:
    if left == right:
        return True
    return bool(
        re.fullmatch(re.escape(left) + r"-\d+", right)
        or re.fullmatch(re.escape(right) + r"-\d+", left)
    )


def _codes_match(left: str, right: str) -> bool:
    if not left or not right:
        return False
    return left == right or left.endswith(right) or right.endswith(left)


def _segments(texts: list[str]):
    """Découpe les textes par pièce, sans jamais recoller un autre document.

    Un élément de texte est une page extraite. Un BL ou une facture ne se
    poursuit pas sur l'élément suivant sans en-tête : un fichier voisin n'est
    jamais concaténé à la pièce courante. Une commande garde en revanche ses
    pages de continuation (lignes ou totaux du PO) même sans en-tête.

    Une feuille de classeur (``Feuille : ...`` ou cellules ``A11 = ...``) n'est
    jamais une commande : elle n'alimente ni le PO, ni un BL, ni une facture, et
    n'est jamais ajoutée à la pièce précédente. Ses points et déclarations sont
    lus uniquement par :func:`_structured_facts`.

    Chaque commande reconnue garde ses propres lignes : une mention parasite
    (note, courriel, cellule) ne se mélange pas aux lignes d'une vraie commande.
    """
    po_docs: list[dict] = []
    bls: dict[str, dict] = {}
    invoices: dict[str, dict] = {}
    current: tuple[str, dict | None] | None = None
    for text in texts:
        if not isinstance(text, str):
            current = None
            continue
        lines = list(_lines([text]))
        if not lines:
            continue
        if current is not None:
            if _is_sheet_page(lines):
                current = None
            elif not _starts_document(lines):
                if current[0] != "po":
                    current = None
                elif not any(_PO_ITEM.match(line) or _TOTAL_LINE.search(line)
                             for line in lines):
                    current = None
        for line in lines:
            if _SHEET_START.match(line):
                current = ("sheet", None)
                continue
            header = _po_header(line)
            if header is not None:
                if (current is None or current[0] != "po"
                        or (header and header not in current[1]["refs"])):
                    current = ("po", {"refs": set(), "lines": []})
                    po_docs.append(current[1])
                if header:
                    current[1]["refs"].add(header)
                current[1]["lines"].append(line)
                continue
            if (current is not None and current[0] == "po"
                    and (_PO_ITEM.match(line) or _FINAL_ACCEPTANCE.search(line))):
                current[1]["lines"].append(line)
                continue
            header = _BL_HEADER.search(line)
            if header and _is_reference(_clean_ref(header.group(1))):
                ref = _clean_ref(header.group(1))
                document = bls.setdefault(ref, {"lines": []})
                current = ("bl", document)
                document["lines"].append(line)
                continue
            header = _FA_HEADER.search(line)
            if header and _is_reference(_clean_ref(header.group(1))):
                ref = _clean_ref(header.group(1))
                document = invoices.setdefault(ref, {"lines": []})
                current = ("fa", document)
                document["lines"].append(line)
                continue
            if _FOREIGN_START.match(line):
                current = ("foreign", None)
                continue
            if current is None or current[0] in ("foreign", "sheet"):
                continue
            current[1]["lines"].append(line)
    return [document["lines"] for document in po_docs], bls, invoices


def _starts_document(lines: list[str]) -> bool:
    """Vrai si la page porte l'en-tête reconnu d'une nouvelle pièce."""
    for line in lines:
        if _po_header(line) is not None or _FOREIGN_START.match(line):
            return True
        for pattern in (_BL_HEADER, _FA_HEADER):
            header = pattern.search(line)
            if header and _is_reference(_clean_ref(header.group(1))):
                return True
    return False


def _po_code(description: str) -> str:
    parts = [part.strip() for part in re.split(r"\s*-\s*", description) if part.strip()]
    if not parts:
        return ""
    if len(parts) >= 2 and not parts[0][:1].isalpha():
        code = parts[1]
    else:
        code = parts[0].split()[0]
    return re.sub(r"[^A-Z0-9]", "", code.upper())


def _bl_code_token(middle: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9.]+", middle)
    return tokens[-1] if tokens else ""


def _bl_code(middle: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", _bl_code_token(middle).upper())


_CODE_READ = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")


def _code_read(raw: str) -> str:
    """Code article tel qu'il est lu sur la pièce, jamais un nom ni un texte.

    Un identifiant recopiable porte des chiffres ou est entièrement en
    capitales. Un mot composé autrement peut être un nom : il n'est pas repris.
    """
    token = (raw or "").strip().rstrip(".,;:")
    if not _CODE_READ.match(token):
        return ""
    if any(char.isdigit() for char in token) or token.isupper():
        return token
    return ""


def _last_amount(line: str) -> Decimal | None:
    values = [value for value in (_decimal(raw) for raw in _AMOUNT.findall(line))
              if value is not None]
    return values[-1] if values else None


def _parse_po(lines: list[str]):
    refs = {value for line in lines if (value := _po_header(line))}
    refs.discard("")
    if len(refs) != 1:
        return None
    items: dict[tuple[str, str], dict] = {}
    seen_lines: set[str] = set()
    totals: list[Decimal] = []
    for line in lines:
        match = _PO_ITEM.match(line)
        if match:
            number, description, _date, quantity, rest = match.groups()
            ordered = _decimal(quantity)
            price = _last_amount(rest)
            code = _po_code(description)
            if ordered is None or ordered <= 0 or price is None or price < 0 or not code:
                return None
            key = (str(int(number)), code)
            if key[0] in seen_lines and key not in items:
                return None
            seen_lines.add(key[0])
            existing = items.get(key)
            item = {"line": key[0], "code": code, "description": description,
                    "ordered": ordered, "price": price}
            if existing is None:
                items[key] = item
            elif (abs(existing["ordered"] - ordered) > Decimal("0.001")
                  or abs(existing["price"] - price) > _TOLERANCE):
                return None
            continue
        if _TOTAL_LINE.search(line):
            amount = _last_amount(line)
            if amount is None:
                continue
            if all(abs(amount - seen) > _TOLERANCE for seen in totals):
                totals.append(amount)

    if not items or not totals:
        return None
    ordered_items = sorted(items.values(), key=lambda item: (int(item["line"]), item["code"]))
    split = _split_added(ordered_items, totals)
    if split is None:
        return None
    added, base_total, modified_total = split
    return {"ref": refs.pop(), "lines": ordered_items, "added": added,
            "base_total": base_total, "modified_total": modified_total}


def _split_added(items: list[dict], totals: list[Decimal]):
    """Sépare base et ajouts à partir des seuls ajouts explicitement repérés."""
    total_all = sum((item["price"] for item in items), Decimal(0))
    modified = next((total for total in totals if abs(total - total_all) <= _TOLERANCE), None)
    if modified is None:
        return None
    others = [total for total in totals if abs(total - modified) > _TOLERANCE]
    prices = [item["price"] for item in items]
    marked = frozenset(index for index, item in enumerate(items)
                       if _ADDED.search(item["description"]))
    if not marked:
        if others:
            return None
        return frozenset(), modified, modified
    base_computed = total_all - sum((prices[index] for index in marked), Decimal(0))
    if base_computed < 0:
        return None
    base_total = next((total for total in others
                       if abs(total - base_computed) <= _TOLERANCE), None)
    if base_total is None:
        return None
    if abs(sum((prices[index] for index in range(len(items)) if index not in marked),
               Decimal(0)) - base_total) > _TOLERANCE:
        return None
    return marked, base_total, modified


def _priced(lines: list[str]) -> bool:
    """Vrai si un tableau du document porte un prix, hors mentions légales.

    Les poids et colis (« Poids net total : 0 ») sont des totaux de BL, pas des
    prix : ils sont ignorés. Une cellule monétaire (deux décimales) dans une
    ligne de tableau révèle une colonne de prix, même écrite avec des virgules.
    """
    for line in lines:
        if _WEIGHT.search(line) or _LEGAL.search(line):
            continue
        if _TABLE_ROW.match(line):
            if _PRICE.search(line):
                return True
            cells = _AMOUNT.findall(line)
            if len(cells) >= 4 and any(_NUMERIC_CELL.fullmatch(cell) for cell in cells):
                return True
            continue
        if (_PRICE.search(line) or _TOTAL_LINE.search(line)) and (
                _DECIMAL_AMOUNT.search(line) or _AMOUNT_CELL.search(line)):
            return True
    return False


def _parse_document(document: dict):
    """Références de commande (réf. client prioritaire) et quantités d'une pièce."""
    client_refs: set[str] = set()
    other_refs: set[str] = set()
    entries: dict[str, dict] = {}
    valid = True
    for line in document["lines"]:
        for match in _ORDER_CLIENT_REF.finditer(line):
            ref = _clean_ref(match.group(1))
            if _is_reference(ref):
                client_refs.add(ref)
        for match in _ORDER_ANY_REF.finditer(line):
            ref = _clean_ref(match.group(1))
            if _is_reference(ref):
                other_refs.add(ref)
        coded = _BL_CODED.match(line)
        numbered = _BL_NUMBERED.match(line) if coded is None else None
        if coded:
            raw_code, number, delivered_raw, _unit, remaining_raw = coded.groups()
            code_read = _code_read(raw_code)
            code = re.sub(r"[^A-Z0-9]", "", raw_code.upper())
        elif numbered:
            number, middle, delivered_raw, remaining_raw = numbered.groups()
            code_read = _code_read(_bl_code_token(middle))
            code = _bl_code(middle)
        else:
            continue
        delivered = _decimal(delivered_raw)
        remaining = _decimal(remaining_raw)
        if delivered is None or remaining is None or delivered < 0 or remaining < 0:
            valid = False
            continue
        existing = entries.get(str(int(number)))
        entry = {"line": str(int(number)), "code": code, "code_read": code_read,
                 "delivered": delivered, "remaining": remaining}
        if existing is None:
            entries[str(int(number))] = entry
        elif (existing["delivered"] != delivered or existing["remaining"] != remaining
              or not _codes_match(existing["code"], code)):
            valid = False
        else:
            if len(code) > len(existing["code"]):
                existing["code"] = code
            if not existing["code_read"] and code_read:
                existing["code_read"] = code_read
    return (client_refs or other_refs), (entries if valid else None)


def _match(po: dict, entries: list[dict]):
    matched: dict[str, list[dict]] = {item["line"]: [] for item in po["lines"]}
    for entry in entries:
        candidates = [item for item in po["lines"]
                      if item["line"] == entry["line"]
                      and _codes_match(item["code"], entry["code"])]
        if len(candidates) != 1:
            same_line = [item for item in po["lines"] if item["line"] == entry["line"]]
            if same_line:
                return None
            by_code = [item for item in po["lines"]
                       if _codes_match(item["code"], entry["code"])]
            if len(by_code) != 1:
                return None
            candidates = by_code
        matched[candidates[0]["line"]].append(entry)
    return matched


def _round(value: Decimal, places: str) -> float:
    return float(value.quantize(Decimal(places), rounding=ROUND_HALF_UP))


def _percent(value: Decimal, total: Decimal) -> Decimal:
    return value / total * 100 if total > 0 else Decimal(0)


def _contribution(weight: Decimal, coverage: Decimal) -> Decimal:
    """Points de couverture d'une ligne : poids en % x couverture en % / 100.

    Le produit se fait sur les deux valeurs non arrondies, puis le résultat seul
    est arrondi à six décimales : la somme des contributions retrouve la
    couverture publiée sans repasser par un montant.
    """
    return _round(weight * coverage / 100, "0.000001")


def _collect(po: dict, documents: dict, *, refuse_price: bool):
    """Entrées appariées des pièces qui concernent réellement cette commande."""
    matched: dict[str, list[dict]] = {item["line"]: [] for item in po["lines"]}
    collected: list[str] = []
    for ref, document in sorted(documents.items()):
        refs, entries = _parse_document(document)
        if not any(_same_order(po["ref"], value) for value in refs):
            continue  # document étranger : ignoré, jamais concaténé
        if len([value for value in refs if _same_order(po["ref"], value)]) != 1:
            return None
        if entries is None:
            return None
        if not entries:
            # En-tête sans ligne exploitable : jamais compté comme livraison.
            continue
        if refuse_price and _priced(document["lines"]):
            return None
        lines = _match(po, list(entries.values()))
        if lines is None:
            return None
        for number, found in lines.items():
            # Chaque ligne garde les BL qui la concernent et les valeurs
            # d'origine de ce bon : jamais un total anonyme.
            matched[number].extend({**entry, "reference": ref} for entry in found)
        collected.append(ref)
    return matched, collected


_CE_DECLARATION = re.compile(
    r"(?is)\bd[ée]claration\s+(?:(?:CE|UE)\s+)?(?:de\s+)?conformit[ée]|"
    r"\bd[ée]claration\s+(?:CE|UE)\b|"
    r"\b(?:CE|DCE|UE)\b[^\n]{0,80}\bd[ée]claration\b")
# La valeur d'une référence CE reste sur sa propre ligne : un champ vide ne
# prend ni la ligne suivante (SN, pied de page) ni le reste du document.
_CE_REF = re.compile(
    r"\bR[ée]f[ \t]*\.?[ \t]*:[ \t]*([A-Za-z0-9][A-Za-z0-9._/-]{0,60})", re.I)
_CE_SERIAL = re.compile(r"\bSN\s*[:#]\s*(\d{1,8})\b", re.I)
# Mention DCE du document, y compris en pied de page loin de la déclaration.
_CE_DOC_REF = re.compile(r"\bDCE(?:[-\u2013][A-Z0-9][A-Z0-9._/-]*)?", re.I)
_CELL_VALUE = re.compile(r"([A-Za-z]{1,3})([1-9][0-9]{0,6})\s*=\s*([^|\n]*)")
_SHEET_START = re.compile(r"^\s*(?:Page\s+\d+\s+)?Feuille\s*:\s*(.*)$", re.I)
_SHEET_LOP = re.compile(
    r"(?i)\bLOP\b|points?\b[^\n]{0,40}\b(?:clos|ouverts?)|r[ée]serves?\b")
_LOP_SUMMARY = re.compile(r"(?i)\bpoints\s+non\s+clos\s+extraits\b")
_H_OPEN = re.compile(
    r"(?i)^(?:action\s+)?(?:identifi[ée]e?|en\s+cours\s+de\s+traitement"
    r"|en\s+cours\s+de\s+finalisation)$")
_CLOSED = re.compile(r"(?i)\bpoint\s+clos\b|(?<!non\s)\bclos\b|\bcl[oô]tur[ée]e?s?\b")


def _fold(value: str) -> str:
    return " ".join(value.split())


def _structured_facts(texts: list[str]) -> dict:
    """Faits déterministes CE et LOP, sans texte libre, nom, prix ni échéance.

    Les feuilles de classeur ne sont lues que par ce bloc : elles ne sont jamais
    une commande, un BL ou une facture. Une déclaration CE se lit sur le
    document entier, sans fenêtre de caractères :
    la référence, la série et la mention DCE du pied de page peuvent être
    éloignées. La référence doit néanmoins être un identifiant porté par sa propre
    ligne « Réf » : un champ vide ne reprend ni la ligne suivante ni un pied de
    page. Les déclarations sont identifiées par le couple (référence, série)
    pour ne compter qu'une fois les en-têtes répétés, et la série garde ses zéros
    de tête pour l'affichage. Pour une feuille LOP, toutes les lignes sont lues :
    un point reste non clos si son statut G vaut 1 à 3 ou si son action H est
    identifiée, en cours de traitement ou de finalisation. Un « point clos » en
    colonne K ne l'exclut pas quand il contredit une action encore ouverte : cet
    accord H/K est un conflit, signalé par le numéro du point.
    """
    if not isinstance(texts, list):
        return {}
    serials: dict[int, str] = {}
    declarations: set[tuple[str, int]] = set()
    non_closed: set[int] = set()
    conflicts: set[int] = set()
    b6 = None
    for text in texts:
        if not isinstance(text, str):
            continue
        if _CE_DECLARATION.search(text) and _CE_DOC_REF.search(text):
            refs = list(_CE_REF.finditer(text))
            for match in _CE_SERIAL.finditer(text):
                before = [ref for ref in refs if ref.start() < match.start()]
                if not (before or refs):
                    continue
                reference = _clean_ref((before[-1] if before else refs[0]).group(1))
                number = int(match.group(1))
                if not _is_reference(reference):
                    continue
                serials.setdefault(number, match.group(1))
                declarations.add((reference, number))
        for title, section in _sections(text):
            rows: dict[int, dict[str, str]] = {}
            label = None
            for line in section:
                cells: dict[int, dict[str, str]] = {}
                for match in _CELL_VALUE.finditer(line):
                    cells.setdefault(int(match.group(2)), {})[
                        match.group(1).upper()] = _fold(match.group(3))
                for row_number, found in cells.items():
                    row = rows.setdefault(row_number, {})
                    for column, value in found.items():
                        row.setdefault(column, value)
                if label is None and _LOP_SUMMARY.search(_fold(line)):
                    labelled = cells.get(6, {}).get("B", "")
                    others = [row.get("B", "") for row in cells.values()]
                    numeric = [value for value in others if value.isdigit()]
                    if labelled.isdigit():
                        label = int(labelled)
                    elif len(numeric) == 1:
                        label = int(numeric[0])
            open_rows = []
            recognized = bool(label is not None or _SHEET_LOP.search(title))
            for row_number, cells in rows.items():
                action = cells.get("H", "")
                closure = cells.get("K", "")
                open_action = bool(_H_OPEN.match(_fold(action)))
                closed = bool(_CLOSED.search(_fold(closure)))
                recognized = recognized or open_action or closed
                if not (open_action or cells.get("G", "") in {"1", "2", "3"}):
                    continue
                open_rows.append((cells, open_action, closed))
            if label is not None:
                b6 = label
            if not recognized:
                continue
            for cells, open_action, closed in open_rows:
                point = cells.get("A", "")
                if not point.isdigit():
                    continue
                if closed and not open_action:
                    continue
                non_closed.add(int(point))
                if closed:
                    conflicts.add(int(point))
    facts = {}
    if declarations:
        facts["ce"] = {"declarations": len(declarations),
                       "serials": [serials[number] for number in sorted(serials)]}
    if non_closed or b6 is not None:
        count = len(non_closed)
        points = sorted(conflicts)
        facts["lop"] = {"non_closed": sorted(non_closed), "count": count, "b6": b6,
                        "conflict": (b6 is not None and b6 != count) or bool(points),
                        "conflict_points": points}
    return facts


def _sections(text: str):
    """Découpe un texte en feuilles pour ne pas mélanger d'autres types."""
    title, lines = "", []
    for line in text.splitlines():
        match = _SHEET_START.match(line)
        if match:
            if title or lines:
                yield title, lines
            title, lines = _fold(match.group(1)), []
            continue
        lines.append(line)
    if title or lines:
        yield title, lines


def _delivery_summary(texts: list[str]) -> dict:
    """Résume l'avancement des livraisons d'un PO et de ses BL, ou ``{}``."""
    if not isinstance(texts, list) or not texts:
        return {}
    po_segments, bl_docs, fa_docs = _segments(texts)
    # Une seule commande doit se lire : une mention parasite ne se mêle jamais
    # aux lignes d'une vraie commande, et deux commandes restent une ambiguïté.
    parsed = [value for segment in po_segments if (value := _parse_po(segment)) is not None]
    if len(parsed) != 1:
        return {}
    po = parsed[0]

    deliveries = _collect(po, bl_docs, refuse_price=True)
    if deliveries is None:
        return {}
    matched, delivery_notes = deliveries
    invoices = _collect(po, fa_docs, refuse_price=False)
    if invoices is None:
        return {}
    invoiced_lines, _invoice_refs = invoices
    invoiced_total = sum((entry["delivered"] for entries in invoiced_lines.values()
                          for entry in entries), Decimal(0))
    if not delivery_notes and invoiced_total <= 0:
        return {}

    added = po["added"]
    computed = []
    base_ordered = modified_ordered = Decimal(0)
    base_delivered = modified_delivered = Decimal(0)
    for index, item in enumerate(po["lines"]):
        line = item["line"]
        ordered = item["ordered"]
        delivered = sum((entry["delivered"] for entry in matched[line]), Decimal(0))
        invoiced = sum((entry["delivered"] for entry in invoiced_lines[line]), Decimal(0))
        covered = min(delivered, ordered)
        remaining = max(ordered - delivered, Decimal(0))
        unjustified = max(delivered - ordered, Decimal(0)) + max(invoiced - delivered, Decimal(0))
        if len(matched[line]) == 1:
            entry = matched[line][0]
            if abs(entry["delivered"] + entry["remaining"] - ordered) > Decimal("0.001"):
                return {}
        in_base = index not in added
        modified_ordered += item["price"]
        modified_delivered += item["price"] * covered / ordered
        if in_base:
            base_ordered += item["price"]
            base_delivered += item["price"] * covered / ordered
        computed.append({
            "item": item, "in_base": in_base, "ordered": ordered,
            "covered": covered, "invoiced": invoiced,
            "remaining": remaining, "unjustified": unjustified,
            "notes": matched[line],
        })

    if base_ordered <= 0 or modified_ordered <= 0:
        return {}

    rows = []
    remaining_rows = []
    unjustified_rows = []
    for value in computed:
        item = value["item"]
        line = item["line"]
        in_base = value["in_base"]
        # Pondération de la ligne : 6 décimales de pourcentage, calculées en
        # Decimal ; une ligne ajoutée ne pèse pas dans la base initiale.
        weight_base = _percent(item["price"], base_ordered) if in_base else Decimal(0)
        weight_modified = _percent(item["price"], modified_ordered)
        coverage = _percent(value["covered"], value["ordered"])
        rows.append({
            "line": line,
            "code": item["code"],
            "scope": "base" if in_base else "added",
            "quantity": _round(value["ordered"], "0.001"),
            "delivered": _round(value["covered"], "0.001"),
            "invoiced": _round(value["invoiced"], "0.001"),
            "remaining": _round(value["remaining"], "0.001"),
            "unjustified": _round(value["unjustified"], "0.001"),
            "coverage": _round(coverage, "0.01"),
            "weight_base": _round(weight_base, "0.000001"),
            "weight_modified": _round(weight_modified, "0.000001"),
            # Contribution de la ligne à la couverture, en points : poids x
            # couverture / 100, sans aucun montant, arrondie à 6 décimales.
            "contribution_base_points": _contribution(weight_base, coverage),
            "contribution_modified_points": _contribution(weight_modified, coverage),
            # Valeurs d'origine de chaque BL, sans somme des restes indiqués.
            "delivery_notes": [
                {"reference": entry["reference"],
                 "delivered": _round(entry["delivered"], "0.001"),
                 "remaining_reported": _round(entry["remaining"], "0.001")}
                for entry in value["notes"]
            ],
        })
        if value["remaining"] > 0:
            remaining_rows.append({"line": line, "code": item["code"],
                                   "quantity": _round(value["remaining"], "0.001")})
        if value["unjustified"] > 0:
            unjustified_rows.append({"line": line, "code": item["code"],
                                     "quantity": _round(value["unjustified"], "0.001")})

    # Table de vérification : chaque ligne de BL telle qu'elle est lue, avec le
    # numéro de ligne du PO et celui du bon comme clé, la quantité livrée sur ce
    # bon et le reste inscrit sur ce bon. Un code normalisé n'est jamais repris
    # seul : le code lu sur la pièce est cité, et une lecture divergente (code
    # ou numéro de ligne) est citée avec sa valeur et le BL en désaccord.
    verification: list[dict] = []
    reading_conflicts: list[dict] = []
    for value in computed:
        item = value["item"]
        for entry in value["notes"]:
            verification.append({
                "reference": entry["reference"],
                "line_po": item["line"],
                "line_bl": entry["line"],
                "code_read": entry["code_read"] or None,
                "delivered": _round(entry["delivered"], "0.001"),
                "remaining_reported": _round(entry["remaining"], "0.001"),
            })
            if entry["line"] != item["line"]:
                reading_conflicts.append({
                    "reference": entry["reference"],
                    "line_po": item["line"],
                    "field": "line",
                    "po_value": item["line"],
                    "read_value": entry["line"],
                })
            if entry["code"] != item["code"]:
                reading_conflicts.append({
                    "reference": entry["reference"],
                    "line_po": item["line"],
                    "field": "code",
                    "po_value": item["code"],
                    "read_value": entry["code_read"] or entry["code"],
                })

    return {
        "basis": "bl_value_weighted",
        "coverage": {
            "base": _round(_percent(base_delivered, base_ordered), "0.01"),
            "modified": _round(_percent(modified_delivered, modified_ordered), "0.01"),
        },
        "recalculation": {
            "line_weight_base": "100 x valeur de la ligne / valeur de la base initiale, "
                                "ajout exclu de la base",
            "line_weight_modified": "100 x valeur de la ligne / valeur de la commande "
                                    "modifiee",
            "coverage_base": "100 x somme(valeur x livre couvert / commande) / valeur "
                             "de la base initiale",
            "coverage_modified": "100 x somme(valeur x livre couvert / commande) / valeur "
                                 "de la commande modifiee",
            "contribution_base_points": "poids de la ligne en % (base initiale) x "
                                        "couverture de la ligne en % / 100, calcule en "
                                        "Decimal non arrondi puis arrondi a 6 decimales ; "
                                        "une ligne ajoutee contribue 0 point",
            "contribution_modified_points": "poids de la ligne en % (commande modifiee) x "
                                            "couverture de la ligne en % / 100, calcule en "
                                            "Decimal non arrondi puis arrondi a 6 decimales",
            "coverage_base_sum": "somme des contribution_base_points sur toutes les lignes "
                                 "= coverage_base, aux arrondis pres : chaque ligne apporte "
                                 "son poids multiplie par sa propre couverture",
            "coverage_modified_sum": "somme des contribution_modified_points sur toutes "
                                     "les lignes = coverage_modified, aux arrondis pres",
            "checks": "recalculer les montants validerait les valeurs lues dans les "
                      "pieces ; additionner les contributions verifie seulement "
                      "l'arithmetique des poids et couvertures fournis, sans aucun "
                      "montant. Les deux verifications sont distinctes et ne concluent "
                      "ni reception ni avancement.",
            "delivery_note_remaining": "reste indique sur chaque BL, jamais somme ; "
                                       "reliquat de ligne = commande - livre cumule",
        },
        "scope": "Valeurs lues dans les pieces : ne prouve ni reception ni avancement "
                 "physique, aucune conclusion imposee.",
        "lines": rows,
        "livraison": {
            "key": "reference de BL et numero de ligne, identique sur la commande "
                   "et sur le bon",
            "reading": "code article lu sur le bon quand il n'est pas sensible, "
                       "quantite livree sur ce bon, reste inscrit sur ce bon ; un "
                       "code normalise n'est pas a lui seul probant ; deux "
                       "lectures divergentes figurent avec la valeur lue et le BL "
                       "en desaccord",
            "table": verification,
            "reading_conflicts": reading_conflicts,
        },
        "remaining": remaining_rows,
        "unjustified": unjustified_rows,
        "delivery_notes_without_price": sorted(delivery_notes),
        "complete": not remaining_rows,
    }


def summarize(texts: list[str]) -> dict:
    """Agrège la livraison quand elle est complète et les faits CE/LOP vérifiés."""
    if not isinstance(texts, list) or not texts:
        return {}
    delivery = _delivery_summary(texts)
    facts = _structured_facts(texts)
    if not delivery and not facts:
        return {}
    return {**delivery, **facts}


def _fr(value) -> str:
    if value is None:
        return "?"
    return f"{float(value):.2f}".replace(".", ",")


def _fr_quantity(value) -> str:
    text = f"{float(value):.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def format_summary(summary: dict) -> str:
    """Texte français bref, non financier, garanti même si le LLM omet le bilan.

    Seuls des identifiants numériques, des décomptes et un conflit éventuel sont
    repris : aucun nom, aucun prix, aucune date de jalon et aucun texte libre.
    """
    if not summary:
        return "Bilan de livraison indisponible : pièces ou totaux incomplets."
    parts = []
    coverage = summary.get("coverage")
    if coverage:
        parts.append(
            f"Couverture des BL en valeur : {_fr(coverage.get('base'))} % de la base "
            f"commandée et {_fr(coverage.get('modified'))} % après ajouts."
        )
        remaining = summary.get("remaining") or []
        if remaining:
            details = ", ".join(
                f"{row.get('code', '?')} {_fr_quantity(row.get('quantity'))}"
                for row in remaining
            )
            parts.append(f"Reliquat : {details}.")
        else:
            parts.append("Aucun reliquat.")
        unjustified = summary.get("unjustified") or []
        if unjustified:
            details = ", ".join(
                f"{row.get('code', '?')} {_fr_quantity(row.get('quantity'))}"
                for row in unjustified
            )
            parts.append(f"Écart non justifié : {details}.")
    ce = summary.get("ce") or {}
    if ce.get("declarations"):
        serials = ", ".join(str(value) for value in ce.get("serials") or ())
        parts.append(f"Déclarations CE : {ce['declarations']}" + (f" | SN {serials}." if serials else "."))
    lop = summary.get("lop") or {}
    if lop.get("count") is not None:
        text = f"Points non clos extraits : {lop['count']}"
        if lop.get("b6") is not None:
            text += f" | B6 = {lop['b6']}"
        points = lop.get("conflict_points") or []
        if points:
            text += " | points en conflit H/K : " + ", ".join(str(point) for point in points)
        elif lop.get("conflict"):
            text += " | conflit à vérifier"
        parts.append(text + ".")
    return " ".join(parts) or "Bilan de livraison indisponible : pièces ou totaux incomplets."
