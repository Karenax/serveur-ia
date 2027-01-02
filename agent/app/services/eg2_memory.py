"""Persistent EG2 evidence index; SQL remains the authority for ownership and truth."""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import time
import unicodedata
import uuid
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path
from threading import Lock

from . import eg2_packed
from .embedding_channel import EmbeddingChannel, normalize, shared_api_key
from .current_evidence import current_contents


def dataset_name_for(project_id: str, purpose: str, prefix: str = "pb") -> str:
    if purpose not in {"evidence", "truth"}:
        raise ValueError("Unknown memory scope")
    return f"{prefix}_{project_id}__{purpose}"


def split_passages(content: str, words: int = 160, overlap: int = 32) -> list[str]:
    """Keep every character; split oversized paragraphs with overlapping word windows."""
    chunks = []
    for paragraph in re.split(r"\n\s*\n", content):
        if not paragraph.strip():
            continue
        spans = list(re.finditer(r"\S+", paragraph))
        if len(spans) <= words:
            chunks.append(paragraph)
            continue
        start = 0
        while start < len(spans):
            end = min(start + words, len(spans))
            chunks.append(paragraph[0 if start == 0 else spans[start].start():
                                    len(paragraph) if end == len(spans) else spans[end].start()])
            if end == len(spans):
                break
            start = end - overlap
    return chunks


def eg2_passages(content: str) -> list[str]:
    """Bound dense passages while preserving all text and preferring word breaks."""
    char_limit = 1536
    parts = []
    for passage in split_passages(content):
        start = 0
        while len(passage) - start > char_limit:
            end = start + char_limit
            boundary = passage.rfind(' ', start + char_limit // 2, end)
            if boundary >= 0:
                end = boundary + 1
            parts.append(passage[start:end])
            start = end
        parts.append(passage[start:])
    return parts


# A canonical combining mark is never ASCII, so only the non-ASCII characters
# of a folded text need the ``combining`` test: one substitution visits them and
# keeps ASCII prose out of a Python character loop entirely.
_NON_ASCII = re.compile(r"[^\x00-\x7f]")


def _keep_non_combining(match: re.Match) -> str:
    char = match.group()
    return "" if unicodedata.combining(char) else char


def _fold(text: str) -> str:
    """Casefold and strip accents; the result is the same on every call.

    ASCII text needs neither the ``NFKD`` pass nor a combining test, and a
    caller ranking many passages folds each one only once (see ``hybrid_rank``).
    Beyond ASCII, the marks left by ``NFKD`` are dropped by a single regex
    substitution over the non-ASCII characters, which yields exactly the text a
    per-character generator would keep.
    """
    if text.isascii():
        return text.casefold()
    normalized = unicodedata.normalize("NFKD", text.casefold())
    if normalized.isascii():
        return normalized
    return _NON_ASCII.sub(_keep_non_combining, normalized)


_STOPWORDS = frozenset("""
a ai as au aux avec ce ces cet cette combien comme comment dans de des du elle elles en est et ete etre
eux il ils je la le les leur lui ma mais me meme mes moi mon ne nos notre nous on ont ou par pas plus pour
qu que quel quelle quelles quels qui sa se ses son sont sur ta te tes toi ton tu un une vos votre vous y
""".split())

# Generic trade vocabulary: a question phrased with one wording must still reach
# the labels used by the source documents (delivery note, purchase order, ...).
_CONCEPTS = (
    ("delivery", ("livraison", "livrer", "delivery", "expedition", "shipment",
                  "bon de livraison", "delivery note", "packing list", "bordereau")),
    ("remaining", ("reliquat", "reste", "restant", "solde", "outstanding", "remaining",
                   "backlog", "a livrer")),
    ("order", ("commande", "purchase order", "bon de commande", "order")),
    ("additional", ("complementaire", "complement", "supplementaire", "additionnel", "additional",
                    "extra", "added line", "ligne ajoutee", "ajout", "prestation",
                    "evolution", "hors marche", "en supplement")),
    ("change", ("change proposal", "change order", "avenant", "variation",
                "proposition de modification")),
    ("procedure", ("mode operatoire", "procedure", "protocole", "method statement",
                   "work instruction", "instruction de travail", "mise en place",
                   "installation", "implementation")),
    ("summary", ("synthese", "summary", "resume", "recapitulatif", "bilan", "overview")),
    ("openpoints", ("lop", "list of open points", "liste des points ouverts", "points ouverts",
                    "open points", "open items")),
    # Same trade objects are often titled in English inside French files: query
    # wording and document wording must meet on the shared vocabulary.
    ("spare", ("piece de rechange", "pieces de rechange", "rechange", "spare", "spare part",
               "spare category", "replacement part")),
    ("conformity", ("declaration ce", "declaration de conformite", "declaration of conformity",
                    "conformity declaration", "certificat de conformite", "marquage ce",
                    "ce marking")),
    ("serial", ("numero de serie", "numeros de serie", "serial number", "serial", "sn")),
    ("sitework", ("chantier", "balisage", "preparation de chantier", "preparation chantier",
                  "travaux preparatoires", "site preparation", "mise en place sur site")),
)

# Two-letter technical abbreviations that still carry a document label ("SN").
_SHORT_SURFACES = frozenset({"sn"})

_RECENCY_WORDS = ("dernier", "derniere", "derniers", "dernieres", "plus recent",
                  "plus recente", "latest", "most recent", "recent")

# Words a question uses when it asks for a task schedule, and the short labels
# (FAT, SAT, ...) that name the milestones of that schedule.
_PLANNING_WORDS = ("planning", "jalon", "jalons", "echeancier", "echeance", "schedule",
                   "milestone", "calendrier", "plan de charge")
_NOT_ACRONYMS = frozenset("""au aux ce ces cet cette de des du en et il la le les leur lui
                             ma mes mon nos notre ou par pour qu sa se ses son sur ta te tes
                             toi ton tu un une vos votre vous""".split())

_MONTHS = {name: number
           for number, names in enumerate((
               ("janvier", "january"), ("fevrier", "february"), ("mars", "march"),
               ("avril", "april"), ("mai", "may"), ("juin", "june"), ("juillet", "july"),
               ("aout", "august"), ("septembre", "september"), ("octobre", "october"),
               ("novembre", "november"), ("decembre", "december")), start=1)
           for name in names}

_RRF_K = 8
# One document should not fill the head of a long answer: a source may keep at most
# _SOURCE_RUN consecutive slots before the best candidate from another source takes
# the next one, and only while that candidate stays within _SOURCE_GATE of the score
# it displaces. Nothing is filtered and no source is capped.
_SOURCE_RUN = 2
_SOURCE_GATE = 0.25


def _surface_pattern(surface: str) -> re.Pattern:
    words = surface.split()
    if len(words) > 1:
        body = r"\s+".join(re.escape(word) for word in words)
        return re.compile(r"(?<!\w)" + body + r"(?:s|es)?(?!\w)")
    return re.compile(r"(?<!\w)" + re.escape(surface) + r"(?:s|es)?(?!\w)")


def _concept_hints() -> dict[tuple[str, int], str]:
    """The longest word of each concept surface, keyed by its compiled pattern.

    A surface is a plain sequence of words, so its longest word appears verbatim
    in every match of the pattern ``_surface_pattern`` builds from it: that word
    can prefilter this one pattern. No literal is ever extracted from an
    arbitrary regex source, because a scanner misreads a hexadecimal escape as
    plain text and would then skip real hits; any pattern absent from this table
    is tested on every text.
    """
    hints: dict[tuple[str, int], str] = {}
    for _name, surfaces in _CONCEPTS:
        for surface in surfaces:
            pattern = _surface_pattern(surface)
            hints[(pattern.pattern, pattern.flags)] = max(surface.split(), key=len)
    return hints


_CONCEPT_HINTS = _concept_hints()


def _contains(folded_text: str, surface: str) -> bool:
    return _surface_pattern(surface).search(folded_text) is not None


# One compiled tokenizer for every passage of a ranking: the pattern object is
# shared, so a large corpus does not recompile it per text.
_TOKENS = re.compile(r"[a-z0-9]+")


def _terms(text: str, folded: str | None = None) -> list[str]:
    folded = _fold(text) if folded is None else folded
    return [term for term in _TOKENS.findall(folded)
            if len(term) >= 3 and term not in _STOPWORDS]


def _identifiers(query: str) -> set[str]:
    """Keep invoice, article and section references the embedding cannot preserve.

    A bare two-letter word is ordinary prose ("CE" is also a French determiner),
    so only numbered tokens or spelled-out labels count as a reference.
    """
    found = set()
    for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9._/-]*", query):
        token = token.strip("._/-")
        if len(token) < 2:
            continue
        if any(character.isdigit() for character in token) or (
                token.isupper() and 3 <= len(token) <= 6):
            found.add(_fold(token))
    return found


def _active_concepts(query: str, folded: str | None = None) -> list[tuple[str, list[re.Pattern]]]:
    folded = _fold(query) if folded is None else folded
    active = []
    for name, surfaces in _CONCEPTS:
        patterns = [_surface_pattern(surface) for surface in surfaces
                    if " " in surface or len(surface) >= 3 or surface in _SHORT_SURFACES]
        if any(pattern.search(folded) for pattern in patterns):
            active.append((name, patterns))
    return active


def _wants_recency(query: str, folded: str | None = None) -> bool:
    folded = _fold(query) if folded is None else folded
    return any(_contains(folded, word) for word in _RECENCY_WORDS)


def passage_date(text: str) -> date | None:
    """Latest calendar date written in a passage, in ISO or French notation."""
    return _passage_date(_fold(text))


def _passage_date(folded: str) -> date | None:
    """Same reading on a text already folded by the caller."""
    found = []
    for match in re.finditer(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", folded):
        found.append(_safe_date(int(match[1]), int(match[2]), int(match[3])))
    for match in re.finditer(r"(?<!\d)(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})(?!\d)", folded):
        year = int(match[3])
        found.append(_safe_date(year + 2000 if year < 100 else year, int(match[2]), int(match[1])))
    for match in re.finditer(r"(?<!\d)(\d{1,2})(?:er)?\s+([a-z]+)\s+(\d{4})(?!\d)", folded):
        month = _MONTHS.get(match[2])
        if month:
            found.append(_safe_date(int(match[3]), month, int(match[1])))
    dates = [item for item in found if item is not None]
    return max(dates) if dates else None


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _lexical_scores(query: str, texts: list[str], *,
                    folded: list[str] | None = None,
                    query_folded: str | None = None) -> list[float]:
    """BM25-style overlap plus adjacent query words; references rank separately.

    Each passage is tokenised once and only the query terms are counted: no
    counter is kept for a token outside the query, and no bigram tuple is built
    for one, so a long passage costs one pass over its tokens and a count.
    Adjacent query words are matched in the same pass. The rarity, saturation
    and bigram terms keep the
    exact expression and the exact term order they always had, so every score is
    bit-for-bit the previous one.
    """
    terms = _terms(query, query_folded)
    if not terms:
        return [0.0] * len(texts)
    folded = [_fold(text) for text in texts] if folded is None else folded
    wanted = set(terms)
    bigrams = set(zip(terms, terms[1:]))
    total = len(texts)
    counts_by_text: list[dict[str, int]] = []
    lengths: list[int] = []
    matched_bigrams: list[int] = []
    for text in folded:
        tokens = _TOKENS.findall(text)
        counts: dict[str, int] = {}
        pairs: set[tuple[str, str]] = set()
        previous: str | None = None
        for token in tokens:
            if token not in wanted:
                # Any pair containing this token is absent from ``bigrams``, which
                # only holds query terms: no tuple is built and the run breaks.
                previous = None
                continue
            counts[token] = counts.get(token, 0) + 1
            if previous is not None and (previous, token) in bigrams:
                pairs.add((previous, token))
            previous = token
        counts_by_text.append(counts)
        lengths.append(len(tokens))
        matched_bigrams.append(len(pairs))
    frequency: dict[str, int] = {}
    for counts in counts_by_text:
        for term in counts:
            frequency[term] = frequency.get(term, 0) + 1
    average = sum(lengths) / max(1, total)
    scores = []
    for counts, size, pairs in zip(counts_by_text, lengths, matched_bigrams, strict=True):
        score = 0.0
        for term in terms:
            hits = counts.get(term, 0)
            if not hits:
                continue
            seen = frequency[term]
            rarity = math.log(1 + (total - seen + 0.5) / (seen + 0.5))
            score += rarity * hits * 2.2 / (hits + 1.2 * (
                0.25 + 0.75 * size / max(1.0, average)))
        score += 0.8 * pairs
        scores.append(score)
    return scores


def _identifier_scores(query: str, texts: list[str], *,
                       folded: list[str] | None = None) -> tuple[list[float], list[bool]]:
    """An exact reference in the question must reach the passage carrying it.

    A token shared by every passage separates nothing (a grade, a project code), so
    only narrowing references score, and only they protect a cluster from
    diversification.

    The identifier is a literal, so its plain presence is a necessary condition:
    a passage that does not even contain the characters skips the regex entirely,
    and the test can never miss a hit the regex would have found.
    """
    identifiers = sorted(_identifiers(query))
    if not identifiers:
        return [0.0] * len(texts), [False] * len(texts)
    patterns = [(identifier, re.compile(r"(?<!\w)" + re.escape(identifier) + r"(?!\w)"))
                for identifier in identifiers]
    folded = [_fold(text) for text in texts] if folded is None else folded
    scores = [0.0] * len(texts)
    protected = [False] * len(texts)
    for identifier, pattern in patterns:
        matched = [identifier in text and pattern.search(text) is not None
                   for text in folded]
        hits = sum(matched)
        if not hits or hits == len(texts):
            continue
        for index, hit in enumerate(matched):
            if hit:
                scores[index] += 1.0
                protected[index] = True
    return scores, protected


def _concept_scores(texts: list[str],
                    active: list[tuple[str, list[re.Pattern]]], *,
                    folded: list[str] | None = None) -> list[float]:
    """How many concept patterns of the question each passage carries.

    A concept pattern only runs on a text that already contains the longest word
    of the surface it was built from, so a folder of unrelated passages pays one
    substring test instead of a regex search per concept. Only the patterns
    compiled by ``_surface_pattern`` from a ``_CONCEPTS`` surface are in the
    table; any other regex is tested on every passage, because no literal can be
    extracted from an arbitrary source (a hexadecimal escape would be misread).
    """
    if folded is None:
        folded = [_fold(text) for text in texts]
    planned = [(pattern, _CONCEPT_HINTS.get((pattern.pattern, pattern.flags)))
               for _name, patterns in active for pattern in patterns]
    scores = []
    for text in folded:
        hits = 0
        for pattern, hint in planned:
            if hint is not None and hint not in text:
                continue
            if pattern.search(text):
                hits += 1
        scores.append(float(hits))
    return scores


# A specialised structure is read on the lines that carry it: a titled line
# ("MODE OPERATOIRE"), or a labelled field / table column ("Added Lines:",
# "| Part No |"). An Excel export prefixes a real title or column with its
# sheet line ("Page 1 Feuille :") and its cell address ("D7 = ", multi-letter
# columns and any row accepted), so these markers are read as label syntax
# rather than as text of their own. Ordinary prose never satisfies these
# patterns on its own.
_SEPARATOR_BEFORE = r"(?:^|[\n|;\t]|[ \t]{2,})"
_SHEET_MARK = r"(?:page[ \t]+\d+[ \t]*(?:feuille|sheet)[ \t]*:[ \t]*)?"
_CELL_MARK = r"(?:[a-z]{1,3}\d{1,7}[ \t]*=[ \t]*)?"


def _header(folded_text: str, surface: str) -> bool:
    body = r"\s+".join(re.escape(word) for word in surface.split())
    pattern = re.compile(r"(?m)^[ \t]*(?:[>#*•·\-–—]+[ \t]*|\d{1,3}[.)][ \t]+)?"
                         + _SHEET_MARK + _CELL_MARK
                         + body + r"(?:s|es)?(?![a-z0-9])")
    return pattern.search(folded_text) is not None


def _labelled(folded_text: str, surface: str) -> bool:
    body = r"\s+".join(re.escape(word) for word in surface.split())
    pattern = re.compile(_SEPARATOR_BEFORE + r"[ \t]*(?:\d{1,3}[.)][ \t]+)?"
                         + _SHEET_MARK + _CELL_MARK
                         + body + r"(?:s|es)?(?![a-z0-9])", re.M)
    return pattern.search(folded_text) is not None


def _acronyms(query: str) -> list[str]:
    """Short capitals a question names on purpose (milestones, not determiners)."""
    found: list[str] = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9]*", query):
        if not 2 <= len(token) <= 6 or not token.isupper():
            continue
        folded = _fold(token)
        if folded not in _NOT_ACRONYMS and folded not in found:
            found.append(folded)
    return found


def _structure_scores(query: str, texts: list[str], *,
                      folded: list[str] | None = None,
                      concepts: set[str] | None = None,
                      acronyms: list[str] | None = None,
                      folded_query: str | None = None) -> list[float]:
    """Reward the specialised header a question clearly targets.

    Each rule pairs two independent cues the source really carries (table
    columns, a labelled dated field, a section title with site wording, added
    lines under a purchase order, milestone labels in a schedule). A title is
    never accepted as evidence by itself, and no passage is ever excluded.

    ``folded`` and the query facts may be supplied by ``hybrid_rank``, which has
    already normalised every passage and read the question once.
    """
    folded_query = _fold(query) if folded_query is None else folded_query
    if concepts is None:
        concepts = {name for name, _ in _active_concepts(query, folded_query)}
    site = any(_contains(folded_query, word) for word in ("chantier", "balisage"))
    if acronyms is None:
        acronyms = _acronyms(query)
    rules = {
        "spare": "spare" in concepts,
        "order": "order" in concepts and ("additional" in concepts or "change" in concepts),
        "change": "change" in concepts or ("additional" in concepts and "order" in concepts),
        "procedure": "procedure" in concepts and site,
        "dated": "delivery" in concepts and _wants_recency(query, folded_query),
        "planning": (len(acronyms) >= 2
                     and any(_contains(folded_query, word) for word in _PLANNING_WORDS)),
    }
    if not any(rules.values()):
        return [0.0] * len(texts)
    if folded is None:
        folded = [_fold(text) for text in texts]
    scores = []
    for text, folded_text in zip(texts, folded, strict=True):
        value = 0.0
        if rules["spare"]:
            table = (_header(folded_text, "spare category") or _header(folded_text, "spare parts")
                     or _header(folded_text, "spare parts list")
                     or _labelled(folded_text, "spare category"))
            columns = (_labelled(folded_text, "part type") or _labelled(folded_text, "part no")
                       or _labelled(folded_text, "part number"))
            if table and columns:
                value += 1.0
        if rules["order"]:
            if _header(folded_text, "purchase order") and (
                    _labelled(folded_text, "added line")
                    or _labelled(folded_text, "added item")):
                value += 0.9
        if rules["change"]:
            proposal = (_header(folded_text, "change proposal")
                        or _labelled(folded_text, "change proposal"))
            if proposal and (_labelled(folded_text, "added line")
                             or _labelled(folded_text, "complement")
                             or _labelled(folded_text, "supplement")
                             or _contains(folded_text, "change proposal form")):
                value += 0.9
        if rules["procedure"]:
            if (_header(folded_text, "mode operatoire")
                    or _labelled(folded_text, "mode operatoire")) and any(
                    _contains(folded_text, word) for word in ("chantier", "balisage")):
                value += 0.9
        if rules["dated"]:
            if any(_labelled(folded_text, surface) for surface in
                   ("date de livraison", "date livraison", "delivery date", "date d expedition")):
                if _passage_date(folded_text) is not None:
                    value += 0.8
        if rules["planning"]:
            if any(_contains(folded_text, word) for word in _PLANNING_WORDS) and all(
                    re.search(r"(?<!\w)" + re.escape(token) + r"(?!\w)", folded_text)
                    for token in acronyms):
                value += 0.9
        scores.append(min(value, 1.2))
    return scores


def _document_context(values: list[float], sources: list[str], factor: float) -> list[float]:
    """Let a document header (type, date) help its other passages without widening access."""
    best: dict[str, float] = {}
    for value, source in zip(values, sources, strict=True):
        best[source] = max(best.get(source, value), value)
    return [value + factor * (best[source] - value)
            for value, source in zip(values, sources, strict=True)]


def _rank_positions(values: list[float]) -> list[int]:
    order = sorted(range(len(values)), key=lambda index: (-values[index], index))
    positions = [0] * len(values)
    for position, index in enumerate(order, start=1):
        prior = order[position - 2] if position > 1 else None
        tied = prior is not None and values[index] == values[prior]
        positions[index] = positions[prior] if tied else position
    return positions


def _diversify(order: list[int], fused: list[float], sources: list[str],
               protected: list[bool], limit: int) -> list[int]:
    """Interleave sources gradually while keeping the fused score as the only merit.

    The fused order is consumed in place; a source that already holds the run length
    yields the next slot to the best candidate from another source, as long as that
    candidate stays close enough to the score it displaces. A dominant source comes
    back as soon as it is the only or clearly the best one left, so every passage
    stays reachable and no source is capped. Passages answering a narrowing
    reference keep their cluster: the reference outranks the diversity rule.
    """
    remaining = list(order)
    picked: list[int] = []
    last: str | None = None
    streak = 0
    while remaining and len(picked) < limit:
        head = remaining[0]
        choice = head
        if last is not None and streak >= _SOURCE_RUN and not protected[head]:
            floor = fused[head] * _SOURCE_GATE
            choice = next((index for index in remaining
                           if sources[index] != last
                           and (protected[index] or fused[index] >= floor)), head)
        remaining.remove(choice)
        picked.append(choice)
        streak = streak + 1 if sources[choice] == last else 1
        last = sources[choice]
    return picked


# ``math.sumprod`` computes a scalar product in C on the interpreters that ship
# it (3.12+); the explicit loop stays the fallback with the same contract.
_sumprod = getattr(math, "sumprod", None)


def _dot(left: list[float], right: list[float]) -> float:
    """Scalar product of two vectors already checked for equal length."""
    if _sumprod is not None:
        return _sumprod(left, right)
    return sum(a * b for a, b in zip(left, right, strict=True))


def hybrid_rank(query: str, rows: list[dict], query_vector: list[float],
                limit: int = 24, *, semantic: list[float] | None = None) -> list[dict]:
    """Fuse semantic, lexical, identifier and date signals over existing passages.

    The index carries no extra column: ranking uses the passage text, its source
    and ordinal, so ownership filtering stays exactly the caller's. Each passage
    is normalised once for the whole call and the folded texts are handed to the
    internal helpers: nothing is cached beyond this request.

    ``semantic`` lets a caller that already scored each passage while decoding its
    vector hand those scores over, instead of keeping every float vector in memory
    for the whole ranking. Without it the vectors of ``rows`` are used as before.
    """
    texts = [row["text"] for row in rows]
    if semantic is None:
        vectors = [row["vector"] for row in rows]
        if len(vectors) != len(texts) or any(len(vector) != len(query_vector) for vector in vectors):
            raise ValueError("Dimensions ou nombre de vecteurs incohérents")
        semantic = [_dot(query_vector, vector) for vector in vectors]
    elif len(semantic) != len(texts):
        raise ValueError("Dimensions ou nombre de vecteurs incohérents")
    sources = [row["source"] for row in rows]
    folded: list[str] | None = None

    def folded_texts() -> list[str]:
        nonlocal folded
        if folded is None:
            folded = [_fold(text) for text in texts]
        return folded

    folded_query = _fold(query)
    lexical = _document_context(
        _lexical_scores(query, texts, folded=folded_texts(),
                        query_folded=folded_query), sources, 0.35)
    active = _active_concepts(query, folded_query)
    concepts = (_document_context(_concept_scores(texts, active, folded=folded_texts()),
                                  sources, 0.5) if active else [])
    acronyms = _acronyms(query)
    structural = _structure_scores(query, texts, folded=folded_texts(), acronyms=acronyms,
                                   folded_query=folded_query,
                                   concepts={name for name, _ in active})
    references, protected = _identifier_scores(query, texts, folded=folded_texts())
    # A signal that does not apply to a passage must not award it a rank: only the
    # semantic signal is dense, the others are sparse and stay at zero.
    signals = [(semantic, 1.0, False)]
    if any(lexical):
        signals.append((lexical, 1.15, True))
    if any(references):
        signals.append((references, 1.6, True))
    if any(structural):
        signals.append((structural, 1.8, True))
    if _wants_recency(query, folded_query):
        passages = folded_texts()
        stamps = [found.toordinal() if (found := _passage_date(text)) else -1
                  for text in passages]
        stamps = _document_context(stamps, sources, 1.0)
        if any(stamp > 0 for stamp in stamps):
            signals.append((stamps, 0.7, True))
    fused = [0.0] * len(rows)
    for values, weight, sparse in signals:
        for index, position in enumerate(_rank_positions(values)):
            if sparse and values[index] <= 0:
                continue
            fused[index] += weight / (_RRF_K + position)
    if concepts and any(concepts):
        # Coverage rather than rank alone: a passage carrying most of the question's
        # concepts must stay clearly ahead of one carrying a single one.
        best = max(concepts)
        for index, value in enumerate(concepts):
            fused[index] += 1.2 * value / best / (_RRF_K + 1)
    if any(structural):
        # A document structure the question targets must survive a folder of
        # incidental mentions, without ever excluding the other passages.
        best = max(structural)
        for index, value in enumerate(structural):
            if value:
                fused[index] += 0.8 * value / best / (_RRF_K + 1)
    order = sorted(range(len(rows)),
                   key=lambda index: (-fused[index], sources[index], rows[index]["ordinal"]))
    return [{"id": str(index), "text": rows[index]["text"],
             "source": sources[index], "ordinal": rows[index]["ordinal"],
             "score": round(semantic[index], 6), "hybrid_score": round(fused[index], 6)}
            for index in _diversify(order, fused, sources, protected, limit)]


class InvalidIndexPath(ValueError):
    pass


def validate_index_setting(configured: str) -> str:
    """New indexes must use a managed SQLite file covered by backup and restore."""
    from ..config import settings

    if not configured:
        return ""
    message = "L’index EG2 doit être un fichier .db dans le dossier storage/eg2."
    if "\x00" in configured:
        raise InvalidIndexPath(message)
    try:
        storage = Path(os.path.abspath(settings.storage_dir))
        candidate = Path(os.path.abspath(Path(configured).expanduser()))
        relative = candidate.relative_to(storage / "eg2")
        if candidate.suffix.lower() != ".db" or any(":" in part for part in relative.parts):
            raise ValueError(message)
        resolved = candidate.resolve()
        resolved.relative_to(storage.resolve() / "eg2")
        if resolved.suffix.lower() != ".db" or resolved.is_dir():
            raise ValueError(message)
    except (OSError, RuntimeError, ValueError) as error:
        raise InvalidIndexPath(message) from error
    return str(resolved)


def index_path(memory: dict) -> Path:
    from ..config import settings
    storage = Path(settings.storage_dir)
    configured = memory.get('index_path')
    if not configured:
        return storage / 'eg2' / 'index.db'
    path = Path(configured).expanduser()
    if path.is_file():
        return path
    from .backup import restored_eg2_index
    return restored_eg2_index(configured, storage) or path


def evidence_ref(project, source, content, profile):
    return "eg2:" + hashlib.sha256(json.dumps([project, source, content, profile]).encode()).hexdigest()


def _authorized_refs(project_id: str, rows: list, contents: dict) -> dict[tuple[str, str], str]:
    """One canonical reference per distinct (source, profile) pair the rows may use.

    A long document yields thousands of passages but a single canonical version:
    hashing it once per pair keeps a recall proportional to the authorized
    sources rather than to the size of the index. Pairs are built only from rows
    whose source is still in ``contents``, so no foreign source is hashed.
    """
    pairs = {(row[1], row[5]) for row in rows if row[1] in contents}
    return {(source, profile): evidence_ref(project_id, source, contents[source], profile)
            for source, profile in pairs}


def _still_current(project_id: str, rows: list, contents: dict) -> list:
    """Keep only passages whose source is still authorized and carries the same text."""
    refs = _authorized_refs(project_id, rows, contents)
    return [row for row in rows
            if (row[1], row[5]) in refs and row[0] == refs[(row[1], row[5])]]


def _chunks(values: list, size: int = 400):
    for start in range(0, len(values), size):
        yield values[start:start + size]


def _profile_rows(db, project_id: str, profile: str, sources: set[str] | None) -> list:
    """Passages of one profile only, with their binary vector.

    Vectors of the other profiles are never loaded, and when the authorized
    sources are already known they scope the SQL scan too.
    """
    columns = "p.ref, p.source, p.ordinal, p.text, p.vector, p.profile"
    base = "SELECT " + columns + " FROM passages p WHERE p.project=? AND p.profile=?"
    if sources is None:
        return db.execute(base, (project_id, profile)).fetchall()
    if not sources:
        return []
    rows = []
    for chunk in _chunks(sorted(sources)):
        where = " AND p.source IN (" + ",".join("?" for _ in chunk) + ")"
        rows.extend(db.execute(base + where, [project_id, profile, *chunk]).fetchall())
    return rows


def _foreign_profile_count(db, project_id: str, profile: str,
                           sources: set[str] | None) -> int:
    """How many passages of the project belong to another EG2 profile.

    The count needs three columns only, and ``passages_profile_scope`` carries
    them: SQLite answers from the index and never reads a passage row, whose
    large vector blob sits right after the profile column. The result is the
    same on an index built before that index existed, only slower.
    """
    base = "SELECT count(*) FROM passages p WHERE p.project=? AND p.profile<>?"
    if sources is None:
        return db.execute(base, (project_id, profile)).fetchone()[0]
    if not sources:
        return 0
    total = 0
    for chunk in _chunks(sorted(sources)):
        where = " AND p.source IN (" + ",".join("?" for _ in chunk) + ")"
        total += db.execute(base + where, [project_id, profile, *chunk]).fetchone()[0]
    return total


_journal_mode_lock = Lock()

# A search connection may memory-map the index for reads. The mapping follows the
# real file size at open time; it is a read-only view of the file, not a cache of
# decoded data kept in RAM, and it never changes the journal mode or the durability
# rules of the write connections. No ceiling is imposed here: SQLite applies its own
# technical limit to ``mmap_size``, and a platform that cannot map the requested
# range simply reads the file, which is the normal fallback.
def mmap_budget(path: Path) -> int:
    """Bytes to map for one search connection, or 0 when mapping does not apply."""
    if sys.maxsize <= 2 ** 32:
        return 0
    try:
        size = path.stat().st_size
    except OSError:
        return 0
    return size if size > 0 else 0


class EG2MemoryAdapter:
    def __init__(self, db_factory=None, config=None, channel=None, path=None, *, ai_config=None):
        self.db_factory = db_factory
        if config is None and db_factory:
            from .settings_service import get_section
            with db_factory() as db:
                config = get_section(db, "memory")
        self.config = config or {}
        endpoint = self.config.get("embedding_endpoint") or ""
        api_key = ''
        if db_factory and channel is None and ai_config is None:
            from .settings_service import get_section
            with db_factory() as db:
                ai_config = get_section(db, 'ai')
        if channel is None:
            api_key = shared_api_key(ai_config or {}, endpoint)
        self.channel = channel or EmbeddingChannel(
            endpoint,
            self.config.get("embedding_model") or "text-embedding-embeddinggemma-2",
            timeout_s=self.config.get("timeout_s", 600), batch_size=self.config.get("batch_size", 8),
            api_key=api_key)
        self.path = Path(path) if path else index_path(self.config)

    @contextmanager
    def _connect(self, *, search: bool = False, ensure_migrated: bool = True):
        from ..db_support import wal_reset_is_fixed

        self.path.parent.mkdir(parents=True, exist_ok=True)
        mode = "wal" if wal_reset_is_fixed(sqlite3.sqlite_version_info) else "delete"
        with closing(sqlite3.connect(self.path, timeout=30)) as db:
            with _journal_mode_lock:
                current = db.execute("PRAGMA journal_mode").fetchone()[0]
                if current != mode and db.execute(f"PRAGMA journal_mode={mode}").fetchone()[0] != mode:
                    raise sqlite3.OperationalError("Impossible de régler le journal de l’index EG2")
            if search:
                budget = mmap_budget(self.path)
                if budget:
                    try:
                        db.execute(f"PRAGMA mmap_size={budget}")
                    except sqlite3.Error:
                        # A platform without memory mapping simply reads the file.
                        pass
            # Vectors live in a single BLOB column: no JSON copy, no derived table.
            db.execute(eg2_packed.PASSAGES_DDL)
            db.execute(eg2_packed.CACHE_DDL)
            db.execute(eg2_packed.STATE_DDL)
            compacted = False
            if ensure_migrated and eg2_packed.state_value(db, "migration_error") is None:
                compacted = self._migrate_once(db)
            for statement in eg2_packed.INDEX_DDL:
                db.execute(statement)
            if compacted:
                # The first successful migration frees the old JSON pages; this
                # runs after the commit, outside any transaction, and a busy file
                # only costs space until the explicit ``compact_index``.
                try:
                    eg2_packed.compact(db)
                except sqlite3.Error:
                    pass
            with db:
                yield db

    def _migrate_once(self, db) -> bool:
        """Convert a legacy index on open; a corruption only delays the migration.

        Reads accept a historical JSON vector, so a refused migration leaves the
        index fully usable. The failure is remembered to avoid rescanning the
        file on every connection; the explicit ``prepare_search`` always retries.
        """
        try:
            outcome = eg2_packed.migrate(db)
        except eg2_packed.EG2VectorCorruption as error:
            try:
                eg2_packed.block_migration(db, error)
            except sqlite3.Error:
                pass
            return False
        except Exception:
            return False
        return outcome["migrated"]

    async def remember_evidence(self, project_id: str, content: str, metadata: dict) -> str:
        source = metadata.get("source_id")
        if not source:
            raise ValueError("Source provenance required")
        ref = evidence_ref(project_id, source, content, self.channel.profile)
        passages = eg2_passages(content)
        with self._connect() as db:
            count = db.execute("SELECT count(*) FROM passages WHERE project=? AND ref=?", (project_id, ref)).fetchone()[0]
            retained = db.execute("SELECT text,vector FROM passages WHERE project=? AND source=? AND profile=?",
                                  (project_id, source, self.channel.profile)).fetchall()
        if count == len(passages) and passages:
            return ref
        # Adding attachments should not send an unchanged mail body through EG2 again.
        reusable = {}
        for text, raw in retained:
            try:
                vector = eg2_packed.decode_vector(raw)
                normalize(vector, getattr(self.channel, 'dimensions', len(vector)))
                reusable[text] = vector
            except (ValueError, TypeError, OverflowError):
                continue
        missing = list(dict.fromkeys(text for text in passages if text not in reusable))
        # Byte-identical documents recur in forwarded/replied mails. Cache only vectors,
        # never text/ownership; canonical provenance still comes exclusively from passages.
        with self._connect() as db:
            for text in missing:
                digest = hashlib.sha256(text.encode()).hexdigest()
                cached = db.execute('SELECT vector FROM embedding_cache WHERE profile=? AND digest=?',
                                    (self.channel.profile, digest)).fetchone()
                if cached:
                    try:
                        vector = eg2_packed.decode_vector(cached[0])
                        normalize(vector, getattr(self.channel, 'dimensions', len(vector)))
                        reusable[text] = vector
                    except (ValueError, TypeError, OverflowError):
                        continue
        missing = [text for text in missing if text not in reusable]
        if missing:
            batch_size = getattr(self.channel, 'batch_size', 8)
            for offset in range(0, len(missing), batch_size):
                batch = missing[offset:offset + batch_size]
                fresh = await self.channel.embed(batch)
                pairs = list(zip(batch, fresh, strict=True))
                with self._connect() as db:
                    db.executemany('INSERT OR REPLACE INTO embedding_cache VALUES (?,?,?)', [
                        (self.channel.profile, hashlib.sha256(text.encode()).hexdigest(),
                         eg2_packed.pack_vector(vector))
                        for text, vector in pairs])
                reusable.update(pairs)
        vectors = [reusable[text] for text in passages]
        with self._connect() as db:
            db.execute("DELETE FROM passages WHERE project=? AND source=?", (project_id, source))
            db.executemany("INSERT INTO passages VALUES (?,?,?,?,?,?,?)", [
                (project_id, ref, source, i, text, eg2_packed.pack_vector(vector),
                 self.channel.profile)
                for i, (text, vector) in enumerate(zip(passages, vectors, strict=True))])
        return ref

    def prepare_search(self, project_id: str, *, batch_size: int = 500) -> dict:
        """Migrate this index to binary-only vectors, in one atomic transaction.

        The migration is index-wide (a column format, not a project), the given
        project only names the caller. A file already converted is left untouched
        and reports ``migrated`` false. A vector that cannot be read raises after
        a rollback, so an older index is never truncated or rewritten on error.
        After the commit, ``VACUUM`` returns the old JSON pages to the filesystem.
        Returns ``{"project", "migrated", "passages", "cache", "discarded"}``.
        """
        with self._connect(ensure_migrated=False) as db:
            outcome = eg2_packed.migrate(db, batch_size=batch_size)
            if outcome["migrated"]:
                eg2_packed.clear_migration_block(db)
                try:
                    eg2_packed.compact(db)
                except sqlite3.Error:
                    # A reader may still map the file; ``compact_index`` retries it.
                    pass
            else:
                eg2_packed.clear_migration_block(db)
        return {"project": project_id, **outcome}

    def compact_index(self) -> dict:
        """VACUUM the index file and report the space it gave back."""
        before = self.path.stat().st_size if self.path.is_file() else 0
        with self._connect() as db:
            db.execute("VACUUM")
        after = self.path.stat().st_size if self.path.is_file() else 0
        return {"data_dir": str(self.path), "before": before, "after": after,
                "reclaimed": max(0, before - after)}

    def prune_embedding_cache(self, profile: str | None = None) -> dict:
        """Delete cache vectors that no passage of any project references any more.

        The key is ``(profile, sha256(text))``: only the entries whose text is gone
        from every passage of that profile are removed, so a text still indexed in
        another project keeps its vector. One pass over the distinct texts, then
        bounded deletes, all under a ``BEGIN IMMEDIATE`` lock: a concurrent writer
        can neither add a passage nor a cache entry in the middle of the pass.
        Returns ``{"profile", "removed"}``.
        """
        profile = profile or self.channel.profile
        removed = 0
        with self._connect() as db:
            owned = not db.in_transaction
            if owned:
                db.execute("BEGIN IMMEDIATE")
            try:
                digests = {hashlib.sha256(text.encode()).hexdigest()
                           for (text,) in db.execute(
                               "SELECT DISTINCT text FROM passages WHERE profile=?", (profile,))}
                stale = [digest for (digest,) in db.execute(
                    "SELECT digest FROM embedding_cache WHERE profile=?", (profile,))
                    if digest not in digests]
                for chunk in _chunks(stale):
                    db.executemany("DELETE FROM embedding_cache WHERE profile=? AND digest=?",
                                   [(profile, digest) for digest in chunk])
                    removed += len(chunk)
                if owned:
                    db.execute("COMMIT")
            except BaseException:
                if owned and db.in_transaction:
                    db.execute("ROLLBACK")
                raise
        return {"profile": profile, "removed": removed}

    def projection_present(self, project_id: str, ref: str, source_id: str, content: str) -> bool:
        """Whether an ``indexed`` projection really exists in this index.

        A lost index file, a changed embedding profile or a partially written
        replacement leaves the canonical projection marked ``indexed`` while no
        passage is reachable. This reads the index only: it creates no passage and
        re-embeds nothing.
        """
        expected = eg2_passages(content)
        if not expected or not ref:
            return False
        if evidence_ref(project_id, source_id, content, self.channel.profile) != ref:
            return False
        if not self.path.is_file():
            return False
        try:
            with self._connect() as db:
                rows = db.execute(
                    "SELECT profile, ordinal FROM passages WHERE project=? AND ref=? AND source=?",
                    (project_id, ref, source_id)).fetchall()
        except (OSError, sqlite3.Error):
            return False
        if len(rows) != len(expected):
            return False
        if {ordinal for _profile, ordinal in rows} != set(range(len(expected))):
            return False
        return all(profile == self.channel.profile for profile, _ordinal in rows)

    async def remember_truth(self, project_id: str, knowledge_item: dict) -> str:
        # Validated facts are read directly from the authoritative database.
        return "truth:" + str(knowledge_item["id"])

    async def recall(self, project_id: str, query: str, scopes: list[str]) -> list[dict]:
        from .memory_port import canonical_truth
        out = canonical_truth(self.db_factory, project_id, query) if "truth" in scopes and self.db_factory else []
        if "evidence" not in scopes:
            return out
        profile = self.channel.profile
        contents = None
        if self.db_factory:
            with self.db_factory() as db:
                contents = current_contents(db, [project_id])
        # A legacy index is converted to binary vectors before the scan, by bounded
        # lots in a worker thread; a failure only costs speed, never evidence.
        try:
            await asyncio.to_thread(self.prepare_search, project_id)
        except Exception:
            pass
        try:
            with self._connect(search=True) as db:
                rows = _profile_rows(db, project_id, profile,
                                     None if contents is None else set(contents))
                foreign = _foreign_profile_count(
                    db, project_id, profile, None if contents is None else set(contents))
        except Exception:
            if out:
                return out + [{"error": "Index EG2 indisponible : preuves non recherchées", "level": "proposed"}]
            raise
        if contents is not None:
            # A source can remain resolved while its text is replaced. Never recall an old revision.
            rows = _still_current(project_id, rows, contents)
        warning = "Profil EG2 incompatible pour une partie des preuves : reconstruction nécessaire"
        if not rows:
            if not foreign:
                return out
            if not out:
                raise ValueError(warning)
            out.append({"error": warning, "level": "proposed"})
            return out
        if foreign:
            out.append({"error": warning, "level": "proposed"})
        try:
            vector = (await self.channel.embed([query], query=True))[0]
        except Exception:
            if out:
                return out + [{"error": "EG2 indisponible : preuves non recherchées", "level": "proposed"}]
            raise
        # A slow query embedding must not expose a note edited while it ran.
        if self.db_factory:
            with self.db_factory() as db:
                contents = current_contents(db, [project_id])
            rows = _still_current(project_id, rows, contents)
        docs, semantic, invalid = [], [], 0
        for row in rows:
            try:
                # One vector at a time: it is scored right away and released, so a
                # large project never keeps millions of floats alive at once.
                values = eg2_packed.decode_vector(row[4], len(vector))
            except ValueError:
                # Corrupted or non-finite data yields no hit, never a false one.
                invalid += 1
                continue
            docs.append({"ref": row[0], "source": row[1], "ordinal": row[2],
                         "text": row[3]})
            semantic.append(_dot(vector, values))
        if invalid:
            out.append({"error": "Vecteurs EG2 invalides ignorés : réindexation nécessaire",
                        "level": "proposed"})
        if not docs:
            return out
        for hit in hybrid_rank(query, docs, vector, 24, semantic=semantic):
            row = docs[int(hit["id"])]
            out.append({"scope": "evidence", "level": "proposed", "engine": "eg2",
                        "source_id": row["source"], "text": hit["text"], "excerpt": hit["text"],
                        "score": hit["score"], "id": f"{row['ref']}:{row['ordinal']}"})
        return out

    async def forget_projection(self, project_id: str, projection_id: str) -> bool:
        """Drop one projection and the cache vectors it alone referenced.

        A full cache prune here would rescan every passage of the profile for a
        single source, which is quadratic over a long series of forgets. Only the
        texts carried by the removed passages are candidates, and nothing is
        pruned when the projection held no passage.
        """
        with self._connect() as db:
            removed = db.execute(
                "SELECT profile, text FROM passages WHERE project=? AND ref=?",
                (project_id, projection_id)).fetchall()
            if not removed:
                return True
            db.execute("DELETE FROM passages WHERE project=? AND ref=?",
                       (project_id, projection_id))
            candidates = {(profile, text) for profile, text in removed}
            for profile, text in candidates:
                still = db.execute(
                    "SELECT 1 FROM passages WHERE profile=? AND text=? LIMIT 1",
                    (profile, text)).fetchone()
                if still is None:
                    digest = hashlib.sha256(text.encode()).hexdigest()
                    db.execute("DELETE FROM embedding_cache WHERE profile=? AND digest=?",
                               (profile, digest))
        return True

    async def rebuild_project(self, project_id: str) -> dict:
        from .projections import rebuild_from_canon
        # remember_evidence replaces a source only after its vectors are ready.
        # Keep the older passages of sources that could not be rebuilt.
        result = await rebuild_from_canon(self.db_factory, self, project_id)
        if result['status'] == 'rebuilt':
            with self._connect() as db:
                db.execute("DELETE FROM passages WHERE project=? AND profile<>?", (project_id, self.channel.profile))
        return result

    async def health(self) -> dict:
        try:
            with self._connect() as db:
                count, profiles = db.execute("SELECT count(*), count(DISTINCT profile) FROM passages").fetchone()
                mismatch = db.execute("SELECT count(*) FROM passages WHERE profile<>?", (self.channel.profile,)).fetchone()[0]
            return {"engine": "eg2", "status": "reindex_required" if mismatch else "ok",
                    "data_dir": str(self.path), "passages": count, "profiles": profiles,
                    "embedding": {"provider": "openai_compatible", "model": self.channel.model},
                    "remote_embedding_verified": False}
        except Exception as exc:
            return {"engine": "eg2", "status": "unavailable", "error": type(exc).__name__}

    async def probe(self):
        import tempfile
        with tempfile.TemporaryDirectory(prefix="eg2-probe-") as tmp:
            adapter = EG2MemoryAdapter(channel=self.channel, path=Path(tmp) / "index.db")
            project = str(uuid.uuid4())
            started = time.perf_counter()
            ref = await adapter.remember_evidence(project, "La réception FAT de la sonde est prévue le 18 décembre.", {"source_id": "probe"})
            remember_s = time.perf_counter() - started
            started = time.perf_counter()
            hits = await adapter.recall(project, "Quand a lieu la réception FAT ?", ["evidence"])
            recall_s = time.perf_counter() - started
            await adapter.forget_projection(project, ref)
            remaining = await adapter.recall(project, "FAT", ["evidence"])
            return {"status": "ok" if hits and not remaining else "failed", "engine": "eg2",
                    "remember_s": round(remember_s, 3), "recall_s": round(recall_s, 3),
                    "recall_hits": len(hits), "cleanup_confirmed": not remaining}
