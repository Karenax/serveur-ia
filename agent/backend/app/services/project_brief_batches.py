"""Read the whole project evidence when it does not fit one transport call.

The private gateway accepts a bounded request. A large affair produces more
evidence than that bound allows, so the evidence is never truncated: it is cut
into groups of complete records, each group is read faithfully, and the partial
readings are regrouped - recursively when needed - into the global brief.
Records stay whole as long as one call can carry them. A payload that cannot be
cut, because a single record is incompressible or the instructions alone exceed
the transport, raises an explicit error rather than dropping content silently.
"""
from __future__ import annotations

import json
import re

from kiara_shared.agent_http import PROJECT_PROGRESS_MAX_BYTES

from . import project_autonomy_inputs as inputs
from . import project_brief


EVIDENCE_PREFIX = "Voici les éléments du dossier."
# A small top-level value is repeated in every group as shared context.
SHARED_BYTES = 1024
SHARED_LIMIT = 8 * 1024
# Raw texts and their source metadata are only read in the group calls: the
# final request carries the syntheses, the source aggregates and the compact
# inventory of what was read, never the pieces or the excerpts a second time.
PIECES_KEY = "pieces_a_auditer"
RAW_KEYS = ("extraits", "sources_des_extraits", PIECES_KEY)
INVENTORY_KEY = "inventaire_pieces"
# The inventory only lists what was read. It never claims to be exhaustive,
# and it warns against concluding an absence from the syntheses alone.
INVENTORY_NOTICE = (
    "Inventaire des titres de pièces et des repères d’annexes réellement observés dans les pièces "
    "du dossier. La mention d’un titre n’atteste pas qu’une pièce ou une annexe soit complète ou "
    "intégralement lue, et une absence dans les synthèses ne prouve pas une absence du dossier : "
    "recoupe toute affirmation d’absence avec les pièces et cet inventaire."
)
# Explicit annex or appendix titles, always followed by a letter or a number.
# A mere reference inside a sentence ("voir l’annexe 4") is not a title: the
# keyword must be uppercase or open its line, and must not be introduced by a
# reference wording.
ANNEX_WORD = re.compile(r"(?i)(?<![\w])(annexe|appendix)(?:s)?(?![\w])")
ANNEX_NUMBER = re.compile(
    r"[ \t]*(?:[nN][°o][ \t]*)?([0-9]{1,3}|[A-Z][0-9]{0,2}|[IVXLC]{1,5})(?![\w])")
ANNEX_PAGE = re.compile(
    r"(?i)\b(?:page|p\.)[ \t]*([0-9]{1,4})(?:[ \t]*/[ \t]*([0-9]{1,4}))?")
ANNEX_LEAD = re.compile(
    r"(?i)(?:^|[^\w])(?:voir|cf|selon|dans|en|à|au|aux|de|du|des|le|la|les|un|une|"
    r"l|d|qu|sous|par|sur|avec|et|ou|ni)[ \t]*[’'.\-–—:]*[ \t]*$")
ANNEX_DECORATION = " \t-–—•*·|:;.,()[]«»\"'"

PARTIAL_REQUEST = (
    "Voici un groupe d’éléments du dossier ({index} sur {total}). Dresse la synthèse complète et fidèle "
    "de ce groupe : reprends tous les faits utiles, les citations exactes en guillemets français « … », "
    "les repères, références et identifiants tels qu’ils figurent, les points encore ouverts, les dates "
    "lues et les écarts constatés. Déduis toi-même tes angles et tes recoupements à partir du contenu "
    "objectif, des critères de réussite, du périmètre et de la structure, quels que soient le nom, "
    "l’ordre, la mise en page, les unités, le secteur et le vocabulaire ; aucun domaine ne t’est imposé. "
    "Les agrégats pré-calculés sont des indices à vérifier : recalcule-les, conteste-les ou corrige-les "
    "d’après le texte, et signale ce qui reste incertain avec ce qui l’étaye. "
    "Ne perds aucune information : ce texte sera regroupé avec les autres pour le bilan global. "
    "N’ajoute aucun prix, aucun montant et aucune information personnelle."
)

REGROUP_REQUEST = (
    "Voici des synthèses partielles du dossier, dans l’ordre. Rapproche-les, recoupe-les et produis une "
    "synthèse globale provisoire, complète et fidèle, qui conserve tous les faits, les citations exactes en "
    "guillemets français « … », les repères, références et identifiants tels qu’ils figurent, les points "
    "encore ouverts et les dates. Déduis toi-même tes angles et tes recoupements à partir du contenu "
    "objectif, des critères de réussite, du périmètre et de la structure, quels que soient le nom, "
    "l’ordre, la mise en page, les unités, le secteur et le vocabulaire ; aucun domaine ne t’est imposé. "
    "Vérifie les agrégats pré-calculés plutôt que de les reprendre tels quels, et signale les "
    "contradictions et les incertitudes avec ce qui les étaye. Ne perds aucune information utile : cette "
    "synthèse sera regroupée avec d’autres pour le bilan final. N’ajoute aucun prix, aucun montant et "
    "aucune information personnelle."
)


class UnbatchableEvidence(inputs.InvalidResult):
    """Evidence that cannot be cut small enough for one authorized request."""


def envelope(messages):
    """Exact deep request body that ``_completion`` builds, before encoding."""
    return {"model": "fred-qwen", "messages": messages, "stream": True,
            "temperature": 0.35, "reasoning_effort": "high",
            "chat_template_kwargs": {"enable_thinking": True, "reasoning_effort": "high"}}


def payload_size(messages):
    return len(json.dumps(envelope(messages), ensure_ascii=False).encode("utf-8"))


def evidence(messages):
    """Split a brief prompt into its system message, evidence data and request."""
    if len(messages) < 2:
        raise UnbatchableEvidence("Invite de bilan incomplète")
    content = messages[-1].get("content")
    if not isinstance(content, str):
        raise UnbatchableEvidence("Preuves du bilan illisibles")
    head, separator, rest = content.partition("\n")
    if not separator or head != EVIDENCE_PREFIX:
        raise UnbatchableEvidence("Preuves du bilan non structurées")
    payload, separator, request = rest.partition("\n\n")
    if not separator:
        raise UnbatchableEvidence("Consigne de bilan absente")
    try:
        data = json.loads(payload)
    except ValueError as exc:
        raise UnbatchableEvidence("Preuves du bilan illisibles") from exc
    if not isinstance(data, dict):
        raise UnbatchableEvidence("Preuves du bilan non structurées")
    return messages[0], data, request


def _compose(system, data, request):
    return [system, {"role": "user", "content": EVIDENCE_PREFIX + "\n"
                     + json.dumps(data, ensure_ascii=False) + "\n\n" + request}]


def _split_units(data):
    """Split the evidence into whole records plus small shared context.

    Each unit is a list of ``(key, kind, value)`` where ``kind`` is ``"item"``
    for one element of a dated list and ``"value"`` for a whole value. Merging
    the units in order rebuilds the evidence exactly; excerpts keep their
    source metadata so citations and locators are never separated.
    """
    shared, units = {}, []
    shared_size = 0
    quotes = data.get("extraits")
    sources = data.get("sources_des_extraits")
    paired = (isinstance(quotes, list) and bool(quotes) and isinstance(sources, list)
              and len(quotes) == len(sources))
    for key, value in data.items():
        if paired and key == "sources_des_extraits":
            continue
        if paired and key == "extraits":
            for quote, source in zip(quotes, sources):
                units.append([("extraits", "item", quote), ("sources_des_extraits", "item", source)])
            continue
        if isinstance(value, list) and value:
            units.extend([[(key, "item", item)] for item in value])
            continue
        if not isinstance(value, list):
            size = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
            if size <= SHARED_BYTES and shared_size + size <= SHARED_LIMIT:
                shared[key] = value
                shared_size += size
                continue
        units.append([(key, "value", value)])
    return shared, units


def _merge(units):
    data = {}
    for unit in units:
        for key, kind, value in unit:
            if kind == "item":
                data.setdefault(key, []).append(value)
            elif key in data and isinstance(data[key], str) and isinstance(value, str):
                data[key] += value
            else:
                data[key] = value
    return data


def _longest_string(value, path=()):
    """Locate the longest string of a JSON value, with the path to reach it."""
    if isinstance(value, str):
        return path, value
    found = ((), None)
    items = value.items() if isinstance(value, dict) else (
        enumerate(value) if isinstance(value, list) else ())
    for key, item in items:
        child_path, text = _longest_string(item, path + (key,))
        if text is not None and (found[1] is None or len(text) > len(found[1])):
            found = (child_path, text)
    return found


def _replace(value, path, text):
    if not path:
        return text
    head, rest = path[0], path[1:]
    copy = dict(value) if isinstance(value, dict) else list(value)
    copy[head] = _replace(value[head], rest, text)
    return copy


def _chunks(text, budget):
    """Cut a text into transport-sized parts, preferring line and word ends."""
    pieces, start, index, size, boundary = [], 0, 0, 0, None
    while index < len(text):
        width = len(text[index].encode("utf-8"))
        if size and size + width > budget:
            cut = boundary if boundary and boundary > start else index
            pieces.append(text[start:cut])
            start, index, size, boundary = cut, cut, 0, None
            continue
        size += width
        if text[index] in "\n ":
            boundary = index + 1
        index += 1
    if start < len(text):
        pieces.append(text[start:])
    return [piece for piece in pieces if piece]


def _fit(unit, build, max_bytes):
    """Split one record that no single call can carry, without losing content."""
    if payload_size(build([unit])) <= max_bytes:
        return [unit]
    key, kind, value = unit[0]
    if kind == "value" and not isinstance(value, str):
        raise UnbatchableEvidence("Élément de preuve incompressible")
    trail = list(unit[1:])
    path, text = _longest_string(value)
    if text is None:
        raise UnbatchableEvidence("Élément de preuve incompressible")
    empty = [(key, kind, _replace(value, path, ""))] + trail
    budget = max_bytes - payload_size(build([empty])) - 32
    while budget > 64:
        pieces = _chunks(text, budget)
        if len(pieces) < 2:
            budget = int(budget * 0.9)
            continue
        # Locators and source metadata travel with the first part only.
        split = [[(key, kind, _replace(value, path, piece))] + (trail if rank == 0 else [])
                 for rank, piece in enumerate(pieces)]
        if all(payload_size(build([part])) <= max_bytes for part in split):
            return split
        budget = int(budget * 0.9)
    raise UnbatchableEvidence("Élément de preuve incompressible")


def _pack(units, build, max_bytes):
    """Greedy grouping in reading order; a group never cuts inside a record."""
    groups, current = [], []
    for unit in units:
        candidate = current + [unit]
        if current and payload_size(build(candidate)) > max_bytes:
            groups.append(current)
            current = [unit]
        else:
            current = candidate
    if current:
        groups.append(current)
    return groups


def _read(system, data, instruction, complete, evidence_text, max_bytes):
    """One reading per transport-sized group of records; returns cleaned parts."""
    shared, records = _split_units(data)
    if not records:
        raise UnbatchableEvidence("Preuves du bilan incompressibles")

    def build(units):
        return _compose(system, {**shared, **_merge(units)}, instruction)

    prepared = []
    for record in records:
        prepared.extend(_fit(record, build, max_bytes))
    groups = _pack(prepared, build, max_bytes)
    parts = []
    for index, group in enumerate(groups, start=1):
        request = instruction.replace("{index}", str(index)).replace("{total}", str(len(groups)))
        messages = _compose(system, {**shared, **_merge(group)}, request)
        if payload_size(messages) > max_bytes:
            raise UnbatchableEvidence("Groupe de preuves trop volumineux")
        parts.append(project_brief.clean(complete(messages), evidence_text))
    return parts


def _reconstitute(pieces):
    """Group the successive chunks of one piece back into whole texts.

    A long piece is offered lot after lot with the same title; its text is only
    restored by joining those lots, so an annex title cut at a lot boundary is
    still read once. Each run keeps the locator of its first lot, which carries
    the physical page where the title was seen.
    """
    runs = []
    for piece in pieces:
        if not isinstance(piece, dict):
            continue
        title = piece.get("titre")
        text = piece.get("texte")
        repere = piece.get("repere")
        title = title if isinstance(title, str) else ""
        text = text if isinstance(text, str) else ""
        repere = repere if isinstance(repere, dict) else {}
        if runs and runs[-1]["titre"] == title:
            runs[-1]["texte"] += text
        else:
            runs.append({"titre": title, "repere": repere, "texte": text})
    return [(run["titre"], run["repere"], run["texte"]) for run in runs]


def _physical_page(repere):
    """Physical page carried by a piece locator, as a label, when available."""
    value = repere.get("physical_page") if isinstance(repere, dict) else None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if value > 0 else None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _page_label(match):
    page = match.group(1)
    return f"{page}/{match.group(2)}" if match.group(2) else page


def _annex_pages(line):
    """Annex pagination and physical page read on the line of an annex title.

    A paginated marker ("page 1/2") is the annex pagination. A bare page marker
    ("Page 15") is the physical page of the piece, never the annex pagination.
    """
    page = physical = None
    for match in ANNEX_PAGE.finditer(line):
        if match.group(2):
            if page is None:
                page = _page_label(match)
        elif physical is None:
            physical = _page_label(match)
    return page, physical


def _annex_title(line, match, physical):
    """The number, annex page and physical page of one annex title, or nothing."""
    before = line[:match.start()]
    opening = not before.strip(ANNEX_DECORATION)
    if not opening and not match.group(0).isupper():
        return None
    if not opening and ANNEX_LEAD.search(before):
        return None
    number = ANNEX_NUMBER.match(line, match.end())
    if number is None:
        return None
    page, seen = _annex_pages(line)
    return number.group(1), page, seen or physical


def _annex_titles(text, physical=None):
    """Explicit annex or appendix titles read in a piece, in reading order."""
    found = []
    for line in text.splitlines():
        for match in ANNEX_WORD.finditer(line):
            title = _annex_title(line, match, physical)
            if title is not None:
                found.append(title)
    return found


def _remember_annex(annexes, index, titre, number, page, physical):
    """One entry per annex number of one source piece, with its piece title.

    The entry is keyed by the source piece title and the annex number, so the
    same number read in two pieces stays two distinct entries and is never
    merged across pieces. The physical page and the annex pagination are kept
    in separate fields.
    """
    entry = index.get((titre, number))
    if entry is None:
        entry = {"numero": number, "titre": titre}
        if page is not None:
            entry["page"] = page
        if physical is not None:
            entry["page_physique"] = physical
        index[(titre, number)] = entry
        annexes.append(entry)
        return
    if page is not None and "page" not in entry:
        entry["page"] = page
    if physical is not None and "page_physique" not in entry:
        entry["page_physique"] = physical


def _inventory(data):
    """Compact list of observed piece titles and explicit annex markers.

    Every annex marker keeps the title of the piece it was read in, and its
    physical page stays distinct from the annex pagination. Only titles, annex
    numbers and pages are kept: no raw line, no amount and no additional
    personal name. Nothing is returned when no piece was offered.
    """
    pieces = data.get(PIECES_KEY)
    if not isinstance(pieces, list) or not pieces:
        return None
    titles, annexes, index = [], [], {}
    known_titles = set()
    for title, repere, text in _reconstitute(pieces):
        if title and title not in known_titles:
            known_titles.add(title)
            titles.append(title)
        physical = _physical_page(repere)
        for number, page, seen in _annex_titles(text, physical):
            _remember_annex(annexes, index, title, number, page, seen)
    if not titles and not annexes:
        return None
    inventory = {"avertissement": INVENTORY_NOTICE}
    if titles:
        inventory["titres"] = titles
    if annexes:
        inventory["annexes"] = annexes
    return inventory


def _inventory_variants(inventory):
    """The full inventory, then its most useful reduced forms if room is short."""
    yield inventory
    for dropped in ("titres", "annexes"):
        if dropped not in inventory:
            continue
        variant = {key: value for key, value in inventory.items() if key != dropped}
        if len(variant) > 1:
            yield variant


def _with_sources(system, data, parts, request, max_bytes):
    """Final request messages: every synthesis, plus the source blocks that fit.

    The syntheses travel whole and are never shortened or replaced. The original
    aggregates (date_du_point, couverture_partielle, planning, livraison, heures,
    phase, couverture_cdc, taches_terminales, echeances_de_taches, observations
    ...) are added one whole block at a time, in dossier order, so the final
    reading can verify the figures against the values they summarize. Raw texts
    are not repeated here: the excerpts ("extraits") and the audited pieces
    ("pieces_a_auditer") are already read in the group calls, so only their
    compact inventory is carried. A block that does not fit whole is left out
    and stays read through the groups; a synthesis set that does not fit raises
    no candidate, so the regroupment continues as before.

    Once that request is built, a compact inventory of the piece titles and
    explicit annex markers actually read is added when room remains. It is
    purely additional: no synthesis and no aggregate is ever dropped for it. It
    warns that a mentioned title does not attest completeness and that an
    absence from the syntheses is not an absence from the dossier.
    """
    content = {"syntheses": parts}
    messages = _compose(system, content, request)
    if payload_size(messages) > max_bytes:
        return None
    for key, value in data.items():
        if key in RAW_KEYS:
            continue
        candidate = {**content, key: value}
        probe = _compose(system, candidate, request)
        if payload_size(probe) > max_bytes:
            continue
        content, messages = candidate, probe
    inventory = _inventory(data)
    if inventory is not None:
        for variant in _inventory_variants(inventory):
            candidate = {**content, INVENTORY_KEY: variant}
            probe = _compose(system, candidate, request)
            if payload_size(probe) <= max_bytes:
                content, messages = candidate, probe
                break
    return messages


def _with_draft(system, messages, draft, max_bytes):
    """The same complete verification call, plus the draft when it fits whole.

    The draft is added last, on top of the blocks and the inventory already
    placed: nothing is evicted for it. When the transport cannot carry it, the
    call is returned unchanged.
    """
    try:
        _, content, request = evidence(messages)
    except UnbatchableEvidence:
        return messages
    candidate = {**content, DRAFT_KEY: draft}
    probe = _compose(system, candidate, request)
    return probe if payload_size(probe) <= max_bytes else messages


# --- Contradictory check of an annex absence --------------------------------
# A synthesis may state that an annex is missing. That statement is only worth
# what the pieces support: when the title of that same annex was actually read,
# the two readings are confronted before the brief is returned. The check never
# rewrites the synthesis, never carries raw text and never concludes for the
# model: it asks for one more complete reading, then reports what stays
# contradictory instead of publishing an unqualified certainty.
SEGMENT_SPLIT = re.compile(r"(?<=[.!?;])\s+|\n+")
# Wordings that state an absence by themselves. A negation right before them
# ("n’est pas absente") states the opposite and is not an absence claim.
ABSENCE_WORD = re.compile(
    r"(?<!\bpas )(?<!\bjamais )(?<!\bnon )"
    r"(?i:\b(?:absent(?:e|s|es)?|manqu(?:e|ent|ant|ante|ants|antes)|introuvable(?:s)?"
    r"|inexistant(?:e|s|es)?|omis(?:e|s|es)?|(?:fait|font) défaut)\b)(?!\s+pas\b)")
# Wordings that only state an absence through their negation ("non fournie").
ABSENCE_NEGATED = re.compile(
    r"(?i:\b(?:non|pas|jamais|aucun(?:e)?)\s+(?:été\s+|etre\s+|être\s+)?"
    r"(?:fourni|transmis|communiqué|joint|présenté|disponible|livré|remis|traité|reçu|"
    r"produit|établi|versé)(?:e|s|es)?\b)")
# "sans annexe 3", "pas d’annexe 3", "aucune annexe 3": the absence is carried by
# the words that introduce the annex identification itself.
ABSENCE_BEFORE = re.compile(
    r"(?i:(?:pas|sans|aucun(?:e)?|ni|jamais|manque\s+de)\s+"
    r"(?:l['’]|l[ae]\s+|les\s+|des\s+|d['’]|de\s+|du\s+)?)$")
# Explicit annex identifications, markdown decoration included. The number must
# follow the annex word closely; letter case is only free for the keyword.
ANNEX_CLAIM_HEAD = re.compile(
    r"[ \t*_`#:–—•·|>«»\"'()\[\]]*(?:[nN][°ºo]?[ \t]*)?"
    r"([0-9]{1,3}|[A-Z][0-9]{0,2}|[IVXLC]{1,6})(?!\w)")
ANNEX_CLAIM_NEXT = re.compile(
    r"[ \t*_`]*(?:,|;|/|&|[eE][tT]|[oO][uU])[ \t*_`]*(?:[nN][°ºo]?[ \t]*)?"
    r"([0-9]{1,3}|[A-Z][0-9]{0,2}|[IVXLC]{1,6})(?!\w)")

VERIFY_REQUEST = (
    "\n\nAvant de rendre ce bilan, refais-le en entier sur l’intégralité des éléments ci-dessus, sans "
    "en retirer ni en raccourcir aucun, et recoupe-le avec l’inventaire des pièces et ces repères "
    "d’annexes relevés : {markers}. Ces repères ne sont pas des preuves fiables : un titre relevé "
    "n’atteste ni la présence du contenu ni sa complétude, et il peut ne concerner qu’une autre pièce. "
    "Pour chaque annexe concernée, distingue un titre observé, un contenu partiel et une absence, "
    "d’après ce qui a été lu, et n’affirme pas une absence que les éléments ne montrent pas."
)
# The brief that must be revised travels as data, clearly marked as an unreliable
# draft: the review can correct it, not repeat it. It is added only on top of an
# already complete verification call, so it never evicts another block or the
# inventory; when it does not fit, that call is used unchanged.
DRAFT_KEY = "bilan_a_reviser"
DRAFT_NOTICE = (
    "Brouillon de bilan non fiable, fourni seulement pour être révisé : il peut se tromper, notamment "
    "en présentant comme absente une annexe dont un titre a été lu. Conserve les constats qu’il étaye "
    "correctement et réexamine librement tous les autres, sans affirmer une absence que les éléments "
    "ne montrent pas."
)
UNVERIFIED_WARNING = (
    "\n\nÀ vérifier : le bilan présente comme absente une annexe dont un titre a été relevé dans les "
    "pièces ({markers}). Ce repère ne prouve pas que l’annexe soit complète, et la relecture n’a pas "
    "levé cette contradiction."
)


def _annex_only(clause):
    """True when a clause carries an annex identification and nothing else."""
    numbers = _annex_numbers(clause)
    if not numbers:
        return False
    rest = ANNEX_WORD.sub(" ", clause)
    rest = re.sub(r"[0-9]{1,3}|[A-Z][0-9]{0,2}|[IVXLC]{1,6}", " ", rest)
    return not re.sub(r"[^A-Za-zÀ-ÿ]", " ", rest).strip()


def _segments(text):
    """Sentences and standalone lines, annex titles kept with their wording.

    Markdown decoration and line breaks are not punctuation: a heading that only
    names an annex stays attached to the line that qualifies it, so
    "### ANNEXE 3" followed by "manquante" is read as one statement.
    """
    clauses = [part.strip() for part in SEGMENT_SPLIT.split(text or "")]
    segments, pending = [], ""
    for clause in (part for part in clauses if part):
        pending = f"{pending} {clause}".strip() if pending else clause
        if _annex_only(pending):
            continue
        segments.append(pending)
        pending = ""
    if pending:
        segments.append(pending)
    return segments


def _annex_numbers(clause):
    """Explicit annex identifications of a clause, with their start offset."""
    found = []
    for match in ANNEX_WORD.finditer(clause):
        head = ANNEX_CLAIM_HEAD.match(clause, match.end())
        if head is None:
            continue
        found.append((head.group(1), match.start()))
        cursor = head.end()
        while True:
            item = ANNEX_CLAIM_NEXT.match(clause, cursor)
            if item is None:
                break
            found.append((item.group(1), match.start()))
            cursor = item.end()
    return found


def annex_absences(text, inventory):
    """Annexes stated absent in a text although their title was observed.

    Reusable and purely factual: it compares the annex identifications of a
    synthesis with the annex numbers whose title was actually read in the pieces
    (``inventory`` as built here). It returns the matching inventory entries, in
    reading order, without modifying anything and without exposing raw text. An
    annex absent from the inventory, a mere reference to another annex, or a
    negated absence ("n’est pas absente") is never reported.
    """
    if not isinstance(text, str) or not isinstance(inventory, dict):
        return []
    entries = inventory.get("annexes")
    if not isinstance(entries, list):
        return []
    known = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        number = entry.get("numero")
        if isinstance(number, str) and number.strip():
            known.setdefault(number.strip().upper(), entry)
    if not known:
        return []
    conflicts = []
    for segment in _segments(text):
        generic = bool(ABSENCE_WORD.search(segment) or ABSENCE_NEGATED.search(segment))
        for number, start in _annex_numbers(segment):
            entry = known.get(number.strip().upper())
            if entry is None or any(entry is seen for seen in conflicts):
                continue
            lead = ABSENCE_BEFORE.search(segment[max(0, start - 48):start])
            if generic or lead:
                conflicts.append(entry)
    return conflicts


def _annex_marker(entry):
    """Factual locator of one observed annex: number, source title and pages."""
    number = entry.get("numero")
    label = f"annexe {number}" if isinstance(number, str) and number.strip() else "annexe"
    locators = []
    title = entry.get("titre")
    if isinstance(title, str) and title.strip():
        locators.append(f"pièce « {title.strip()} »")
    page = entry.get("page")
    if isinstance(page, str) and page.strip():
        locators.append(f"page d’annexe {page.strip()}")
    physical = entry.get("page_physique")
    if isinstance(physical, str) and physical.strip():
        locators.append(f"page {physical.strip()}")
    return " — ".join([label, " ; ".join(locators)]) if locators else label


def _review_annex_absences(text, system, data, parts, request, complete,
                           evidence_text, max_bytes):
    """One verification reading when the brief denies an annex that was read.

    The verification call carries the whole dossier state again, never a cut
    synthesis: the same syntheses, the aggregates that fit, the whole request
    plus a targeted instruction recalling the observed markers, and the brief
    under review as a clearly unreliable draft when the room carries it without
    evicting anything. The draft is there to be corrected, never to be repeated:
    the review keeps the findings it can support and re-examines the others
    freely. One pass only. When the conflict survives, or when the transport
    cannot carry that one call, the brief is returned with a factual warning
    naming the marker instead of an unqualified certainty. Nothing is invented
    and no raw line is exposed.
    """
    inventory = _inventory(data)
    conflicts = annex_absences(text, inventory)
    if not conflicts:
        return text
    markers = " ; ".join(_annex_marker(entry) for entry in conflicts)
    reviewed = _with_sources(system, data, parts,
                             request + VERIFY_REQUEST.format(markers=markers), max_bytes)
    if reviewed is None:
        return text + UNVERIFIED_WARNING.format(markers=markers)
    reviewed = _with_draft(system, reviewed,
                           {"avertissement": DRAFT_NOTICE, "texte": text}, max_bytes)
    text = project_brief.clean(complete(reviewed), evidence_text)
    remaining = annex_absences(text, inventory)
    if remaining:
        return text + UNVERIFIED_WARNING.format(
            markers=" ; ".join(_annex_marker(entry) for entry in remaining))
    return text


def synthesize(messages, complete, *, max_bytes=PROJECT_PROGRESS_MAX_BYTES):
    """Return the complete brief, kept whole or built from transport-sized parts.

    ``complete`` runs one deep model call and returns its raw text. Partial
    readings and the final answer are validated against the original evidence,
    so no group can introduce a quotation or a date that the dossier lacks. The
    final call also receives the source aggregates that fit next to the
    syntheses, so the last reading keeps the figures it has to verify.
    """
    evidence_text = messages[-1]["content"]
    if payload_size(messages) <= max_bytes:
        return project_brief.clean(complete(messages), evidence_text)
    system, data, request = evidence(messages)
    parts = _read(system, data, PARTIAL_REQUEST, complete, evidence_text, max_bytes)
    # Regroup until the whole brief fits one request. Each round must strictly
    # shrink the carried syntheses, so a stuck regroupment fails explicitly and
    # the loop never stops on an arbitrary number of rounds.
    while True:
        final = _with_sources(system, data, parts, request, max_bytes)
        if final is not None:
            text = project_brief.clean(complete(final), evidence_text)
            return _review_annex_absences(text, system, data, parts, request,
                                          complete, evidence_text, max_bytes)
        carried = len(json.dumps(parts, ensure_ascii=False).encode("utf-8"))
        parts = _read(system, {"syntheses": parts}, REGROUP_REQUEST,
                      complete, evidence_text, max_bytes)
        if len(json.dumps(parts, ensure_ascii=False).encode("utf-8")) >= carried:
            raise UnbatchableEvidence("Synthèses partielles incompressibles")
