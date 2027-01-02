"""Explicit same-project documentary values for missing identification fields.

Read-only: nothing here writes to the ERP or the Brain database. A value is
proposed only when an authorized proof carries it in an explicit, labelled
statement for the same project code, and no other statement of the same
authority contradicts it. Emails, instructions, empty cells, unlabelled cells,
generic designations and contacts whose role or identity is not proven stay
blocked. A purchase contact (``client_buyer``) is never the requester of the
offer: an out-of-scope change proposal may lend its buyer only when it states a
capex number, repeats the exact contract reference on the buyer line, and a
delivery note of the project confirms that same reference; its provenance as an
amendment is then reported as a warning to confirm.

Spreadsheet proofs are read sheet by sheet: cells are never merged across
sheets, and only a well-identified identity block of a sheet is used. A block
is recognised by its structure, never by a cell address: the home sheet
(``Accueil`` for TDAO, ``Page d'Accueil`` for TDSP) carrying the project code,
any other sheet carrying the code and several concordant identification
labels, or an AMDEC sheet carrying its own ``AMDEC`` header. Inside a block a
role is a label cell and its value is the next useful cell of the same row: a
cell whose successor is itself a label states no value, an explicit empty marker
(``-`` and its equivalents) closes the cell for good, and nothing is read across
rows or from an isolated ambiguous sheet. Only an exact label opens a role
(``Acheteur projet`` is not ``Acheteur``), and only a key-value row (label,
value, label, value...) lends its values the block's rank: a list header or any
irregular row states them weaker, so an explicit identification label always
outranks it and two readings of equal strength stay ambiguous. A bare trigram proves no
role: the manager code needs its own CAF/RAF or chargé d'affaire label, and
``Rédigé par`` only counts with an explicit ``CAF`` suffix. Nothing caps the
number of proofs or their text: the caller pages through every primary proof
of the project.
"""
import re
import unicodedata
from contextlib import contextmanager

from sqlalchemy import inspect, select
from sqlalchemy.exc import SQLAlchemyError

from ..models import BrainLink, Project
from .document_template_catalogue import FIELD_KEYS
from .progress_evidence import primary_proofs, project_scope

PROOF_KINDS = frozenset({'document_text', 'document_page'})
PROOF_PAGE = 48
MAX_VALUE = 255
EVIDENCE_FIELDS = frozenset(FIELD_KEYS - {'project_code', 'today'})
_EMPTY_VALUES = frozenset({'', '-', '--', '—', '/', 'n/a', 'na', 'neant', 'sans objet'})
_JALON_TRIGRAMS = frozenset({'LOP'})
_HOME_SHEETS = frozenset({'accueil', 'page d accueil'})
_PERSON_WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ'’.-]{2,40}")
_EMAIL = re.compile(r'[^@\s]+@[^@\s]+\.[A-Za-z]{2,10}')
_PHONE = re.compile(r'\+?[0-9][0-9 ().-]{5,25}')
_PO = re.compile(r'\bpo\s*(?:number|numero|num[eé]ro|no\.?|n[°o])\s*[:#]?\s*'
                 r'([A-Za-z0-9][A-Za-z0-9._/-]{1,40})', re.I)
_CELL = re.compile(r'([A-Z]{1,3})([1-9][0-9]{0,6})\s*=\s*([^|\n]*)')
_PAIR = re.compile(r'^[ \t]*([^:=\t\n|]{2,60}?)[ \t]*(?::|=|\t)[ \t]*(\S[^\n|]{0,300})$', re.M)
_SHEET = re.compile(r'^[ \t]*(?:page[ \t]+\d+[ \t]*)?feuille[ \t]*:[ \t]*(.+?)[ \t]*$', re.I | re.M)
_DCE_REFERENCE = re.compile(r'\br[ée]f\s*\.?\s*:\s*([A-Za-z0-9][A-Za-z0-9._/-]{2,40})', re.I)
_SERIAL = re.compile(r'\bSN\s*:', re.I)
_EMAIL_FROM = re.compile(r'^(de|from)\s*:', re.I | re.M)
_EMAIL_SUBJECT = re.compile(r'^(objet|subject)\s*:', re.I | re.M)
_OUTILLAGE = re.compile(r'[0-9]{3,}[A-Z][0-9]{3,}')
_BARE_TRIGRAM = re.compile(r'([A-Z]{3})', re.I)
_CAF_TRIGRAM = re.compile(r'([A-Z]{3})\s+CAF\s*$', re.I)
_BUYER = re.compile(r'^[ \t]*buyer[ \t]+in[ \t]+charge[ \t]*:[ \t]*(\S[^\n|]{1,80})$', re.I | re.M)
_CONTRACT = re.compile(r'^[ \t]*contract[ \t]+reference[ \t]*:[ \t]*(\S[^\n|]{0,60})$', re.I | re.M)
_CAPEX = re.compile(r'\bcapex[ \t]*(?:n[°ºo]\.?)?[ \t]*:[ \t]*([A-Za-z0-9][A-Za-z0-9._/-]{0,30})',
                    re.I)
# An amendment names its contract on the buyer line itself: "DL12345678 Buyer in charge: X".
_AMENDMENT_BUYER = re.compile(
    r'^[ \t]*([A-Za-z0-9][A-Za-z0-9._/-]{2,40})[ \t]+buyer[ \t]+in[ \t]+charge[ \t]*:'
    r'[ \t]*(\S[^\n|]{1,80})$', re.I | re.M)
_CHANGE_PROPOSAL = re.compile(r'change[ \t]+proposal', re.I)
_CONTACT_BLOCK = re.compile(r'^[ \t]*(?:votre contact|contact)[ \t]*:[ \t]*$', re.I)
_DELIVERY_TEXT = re.compile(r'\bbon\s+de\s+livraison\b', re.I)
_AMDEC_HEADER = 'amdec'
_ADDRESS_MARK = re.compile(r'^[ \t]*(?:BU|Site)\b[ \t]*[:.\-–]?[ \t]*\S', re.I)
_STREET = re.compile(r'\b\d{1,4}[ \t]*(?:rue|avenue|av\.?|boulevard|bd|chemin|impasse|route|'
                     r'all[ée]e|place|voie|quai|cours|zone|za|zi)\b', re.I)
_POSTAL_CITY = re.compile(r'\b([0-9]{5})[ \t]+([^\W\d_][\w\'’.-]*(?:[ \t]+[^\W\d_][\w\'’.-]*){0,5})')

# Ordered label vocabulary; a line value is only trusted next to its own label.
_LABELS = (
    ('reference de l offre', 'offer_number', 'text'),
    ('reference de loffre', 'offer_number', 'text'),
    ('ref de l offre', 'offer_number', 'text'),
    ('reference offre', 'offer_number', 'text'),
    ('numero d offre', 'offer_number', 'text'),
    ('numero offre', 'offer_number', 'text'),
    ('societe client', 'client_name', 'text'),
    ('nom du client', 'client_name', 'text'),
    ('client', 'client_name', 'text'),
    ('contact achats', 'client_buyer', 'text'),
    ('contact achat', 'client_buyer', 'text'),
    ('acheteur', 'client_buyer', 'text'),
    ('demandeur de l offre', 'client_requester', 'text'),
    ('demandeur', 'client_requester', 'text'),
    ('contact technique', 'client_responsible', 'text'),
    ('responsable technique', 'client_responsible', 'text'),
    ('charge d affaire', None, 'person_chief'),
    ('charge affaire', None, 'person_chief'),
    ('caf', None, 'person_caf'),
    ('raf', None, 'person_caf'),
    ('redige par', None, 'person_redige'),
    ('votre contact', None, 'contact_name'),
    ('contact', None, 'contact_name'),
    ('telephone', None, 'contact_phone'),
    ('mobile', None, 'contact_phone'),
    ('mob', None, 'contact_phone'),
    ('mail', None, 'contact_email'),
    ('e mail', None, 'contact_email'),
    ('email', None, 'contact_email'),
    ('courriel', None, 'contact_email'),
    ('ref commande client', None, 'client_order'),
    ('reference commande client', None, 'client_order'),
    ('reference client', None, 'client_order'),
)

# A role is a label cell; its value is the next useful cell of the same row.
_IDENTITY_KINDS = frozenset({'text', 'person_chief', 'person_caf', 'person_redige'})
_ROLE_RULES = {
    'person_chief': ('labelled_project_manager', 0, False),
    'person_caf': ('labelled_caf', 1, False),
    'person_redige': ('labelled_redige_par_caf', 2, True),
}
# Only a key-value row (label, value, label, value...) gives its values the rank of
# the block. Any other row still states them, but weaker: a list header never ties
# with an explicit identification label, and equally weak contradictions stay open.
_WEAK_RANK = 10


def _label_key(text):
    folded = unicodedata.normalize('NFKD', text)
    folded = ''.join(char for char in folded if not unicodedata.combining(char)).casefold()
    return re.sub(r'[^a-z0-9]+', ' ', folded).strip()


def _code_key(text):
    return re.sub(r'[^0-9A-Z]', '', text.upper())


def _norm(value):
    return ' '.join(value.casefold().split())


def _clean(value):
    if not isinstance(value, str):
        return ''
    value = ' '.join(value.split())
    if not value or len(value) > MAX_VALUE or any(ord(char) < 32 for char in value):
        return ''
    return value


def _usable(value):
    value = _clean(value)
    return '' if value.casefold() in _EMPTY_VALUES else value


def _column(letters):
    index = 0
    for letter in letters:
        index = index * 26 + ord(letter) - 64
    return index


def _match_label(value):
    """Only an exact normalised label; ``Acheteur projet`` is never ``Acheteur``."""
    if not isinstance(value, str):
        return None
    key = _label_key(value)
    for pattern, field, kind in _LABELS:
        if key == pattern:
            return field, kind
    return None


def _trigram(value, *, caf_only=False):
    text = ' '.join(value.split())
    match = _CAF_TRIGRAM.fullmatch(text)
    if match is None and not caf_only:
        match = _BARE_TRIGRAM.fullmatch(text)
    if match is None:
        return ''
    code = match.group(1).upper()
    return '' if code in _JALON_TRIGRAMS else code


def _person(value):
    words = value.split()
    if not 2 <= len(words) <= 4 or any(not _PERSON_WORD.fullmatch(word) for word in words):
        return None
    return ' '.join(words), words[0], ' '.join(words[1:])


def _family(key):
    """Reference family: the version suffix after the last dash is not identifying."""
    return re.sub(r'-[^-]+$', '', key) or key


def _order_token(value):
    token = re.split(r'[\s\t]+', value.strip(), maxsplit=1)[0].strip('.,;:')
    return token if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{1,40}', token) else ''


def _add(candidates, field, raw, artifact, label, rule, rank=0, *, fold=False):
    value = _usable(raw)
    if field not in EVIDENCE_FIELDS or not value:
        return
    key = _label_key(value) if fold else _norm(value)
    current = candidates[field].get(key)
    if current is None or rank < current[4]:
        candidates[field][key] = (value, artifact, label, rule, rank)


def _emit(state, field, raw, artifact, label, rule, rank=0, *, caf_only=False):
    candidates, warnings = state['candidates'], state['warnings']
    if field == 'project_manager_trigram':
        trigram = _trigram(raw, caf_only=caf_only)
        if trigram:
            _add(candidates, 'project_manager_trigram', trigram, artifact, label, rule, rank)
            return
        if caf_only:
            return
        person = _person(_clean(raw))
        if person is None:
            warnings.add('project_manager_unconfirmed')
            return
        for field, value in (('project_manager_full_name', person[0]),
                             ('project_manager_first_name', person[1]),
                             ('project_manager_last_name', person[2])):
            _add(candidates, field, value, artifact, label, rule, rank, fold=True)
        state['identity'].setdefault(_label_key(person[0]), set()).add(artifact)
        return
    _add(candidates, field, raw, artifact, label, rule, rank)


def _result(values, origins, warnings):
    return {'values': dict(sorted(values.items())), 'origins': dict(sorted(origins.items())),
            'warnings': sorted(set(warnings)), 'read_only': True}


def _cell_rows(lines):
    """Yield each block row as ``{column: value}``, one extraction line at a time.

    A cell that is present but states nothing explicit (``-`` and its equivalents,
    or an unusable content) keeps its column with ``None``: an explicit empty cell
    is a frontier, never a gap that the next cell could fill.
    """
    for line in lines:
        rows = {}
        for match in _CELL.finditer(line):
            rows.setdefault(int(match.group(2)), {})[_column(match.group(1))] = (
                _usable(match.group(3)) or None)
        for row in rows.values():
            yield row


def _is_label(value):
    """A cell that is exactly a known label, never a value that only starts like one."""
    return _match_label(value) is not None


def _key_value_row(columns, row):
    """True when the row itself is a key-value block: label, value, label, value..."""
    for position, column in enumerate(columns):
        if position % 2:
            if _is_label(row[column]):
                return False
        elif not _is_label(row[column]):
            return False
    return True


def _row_pairs(row):
    """Yield ``((field, kind), value, regular)`` for a label and its next cell.

    A value is the cell right after its label on the same row. An explicit empty
    marker states no value and stops the row there: the following cell belongs to
    another column, never to this label. When that cell is itself a label the row
    states no value for the first label either, whatever the columns or the row
    number. ``regular`` is true only for a genuine key-value row.
    """
    columns = sorted(row)
    regular = _key_value_row(columns, row)
    for index in range(len(columns) - 1):
        matched = _match_label(row[columns[index]])
        if matched is None:
            continue
        value = row[columns[index + 1]]
        if value is None or _is_label(value):
            continue
        yield matched, value, regular


def _sheet_blocks(text, declared):
    """Split a proof into sheet blocks; cells are never merged across sheets."""
    markers = list(_SHEET.finditer(text))
    if markers:
        for index, marker in enumerate(markers):
            end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
            yield marker.group(1), text[marker.end():end]
    elif declared is not None:
        yield declared, text


def _amdec_block(lines):
    """An AMDEC block is recognised by its own header cell, never by its name."""
    for row in _cell_rows(lines):
        for value in row.values():
            if isinstance(value, str) and _label_key(value).split()[:1] == [_AMDEC_HEADER]:
                return True
    return False


def _block_kind(sheet, lines, code_key):
    """Only a well-identified block is read; an isolated ambiguous sheet is not."""
    if _amdec_block(lines):
        return 'amdec'
    if not code_key or code_key not in _code_key('\n'.join(lines)):
        return None
    labels = {matched for row in _cell_rows(lines)
              for matched, _value, _regular in _row_pairs(row)}
    if _label_key(sheet) in _HOME_SHEETS:
        return 'home'
    return 'identity' if len(labels) > 1 else None


def _read_cells(text, declared, code_key, emit_text, emit_person):
    """Read the identification block of a sheet, one row and one line at a time."""
    for sheet, block in _sheet_blocks(text, declared):
        lines = block.splitlines()
        kind = _block_kind(sheet, lines, code_key)
        if kind is None:
            continue
        for row in _cell_rows(lines):
            for (field, role), value, regular in _row_pairs(row):
                weak = 0 if regular else _WEAK_RANK
                if field is not None:
                    if kind != 'amdec':
                        emit_text(field, value, 'labelled_' + field, weak)
                elif role in _ROLE_RULES:
                    rule, rank, caf_only = _ROLE_RULES[role]
                    emit_person(value, rule, rank + weak, caf_only=caf_only)


def _agency_city(text):
    """Only an explicit BU/Site address, then a street, then a 5-digit postal code."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if len(line) > 120 or not _ADDRESS_MARK.match(line):
            continue
        window = [line, *lines[index + 1:index + 5]]
        street = next((position for position, item in enumerate(window) if _STREET.search(item)), None)
        if street is None:
            continue
        for item in window[street:]:
            match = _POSTAL_CITY.search(item)
            if match:
                return _clean(' '.join(match.group(2).split()))
    return ''


def _read_amendment_buyer(text, artifact, label, state):
    """An out-of-scope change proposal lends its purchase contact only when it names
    the contract exactly, states a capex number and repeats that contract on its buyer line."""
    if not _CHANGE_PROPOSAL.search(text):
        return
    contract, capex = _CONTRACT.search(text), _CAPEX.search(text)
    if contract is None or capex is None:
        state['warnings'].add('buyer_role_unconfirmed')
        return
    key = _norm(_order_token(contract.group(1)))
    accepted = False
    for match in _AMENDMENT_BUYER.finditer(text):
        person = _person(_clean(match.group(2)))
        if person is None or not key or _norm(match.group(1)) != key:
            continue
        state['amendment_buyers'].append({'name': person[0], 'contract': contract.group(1),
                                          'artifact': artifact, 'label': label})
        accepted = True
    if not accepted:
        state['warnings'].add('buyer_role_unconfirmed')


def _read_document(document, code_key, state):
    warnings = state['warnings']
    if not isinstance(document, dict):
        warnings.add('document_ignored')
        return
    label, text, artifact = document.get('label'), document.get('text'), document.get('artifact_id')
    declared = document.get('sheet')
    if (not isinstance(label, str) or not isinstance(text, str) or not isinstance(artifact, str)
            or not label.strip() or not text.strip() or not artifact.strip()
            or len(label) > 240 or len(artifact) > 128
            or not (declared is None or isinstance(declared, str))):
        warnings.add('document_ignored')
        return
    key = _label_key(label)
    if (any(token in key for token in ('courriel', 'email', 'e mail', 'mail'))
            or _EMAIL_FROM.search(text) and _EMAIL_SUBJECT.search(text)):
        warnings.add('email_ignored')
        return
    if 'instruction' in key or 'consigne' in key:
        warnings.add('instruction_ignored')
        return
    if code_key not in _code_key(text):
        # Out of scope: only its exact purchase-order number may corroborate a delivery note.
        warnings.add('out_of_scope_document')
        for match in _PO.finditer(text):
            value = _usable(match.group(1))
            if value and not value.upper().startswith('COM'):
                state['foreign_pos'].add(_norm(value))
        _read_amendment_buyer(text, artifact, label, state)
        return
    delivery = (key == 'bl' or key.startswith('bl ') or 'livraison' in key
                or _DELIVERY_TEXT.search(text) is not None)

    def emit_text(field, raw, rule, rank=0):
        _emit(state, field, raw, artifact, label, rule, rank)

    def emit_person(raw, rule, rank=0, caf_only=False):
        _emit(state, 'project_manager_trigram', raw, artifact, label, rule, rank, caf_only=caf_only)

    _read_cells(text, declared, code_key, emit_text, emit_person)
    # Identity labels of a spreadsheet are only read from an identified block.
    spreadsheet = bool(_SHEET.search(text) or _CELL.search(text))
    contact = None
    lines = text.splitlines()
    for index, line in enumerate(lines):
        block = _CONTACT_BLOCK.match(line)
        if block is not None:
            # "Votre contact :" may carry the name on the following line, and the
            # phone and mail below it belong to that same person only.
            contact = None
            name = next((item.strip() for item in lines[index + 1:index + 3] if item.strip()), '')
            person = _person(_clean(name))
            if person is not None:
                contact = {'name': name, 'artifact': artifact, 'label': label}
                state['contacts'].append(contact)
                state['identity'].setdefault(_label_key(name), set()).add(artifact)
            continue
        match = _PAIR.match(line)
        if match is None:
            continue
        matched = _match_label(match.group(1))
        if matched is None:
            continue
        field, kind = matched
        value = match.group(2)
        if spreadsheet and kind in _IDENTITY_KINDS:
            continue
        if kind == 'text':
            # An identified trame block outranks a free line label.
            emit_text(field, value, 'line_' + field,
                      1 if field in {'offer_number', 'client_name'} else 0)
        elif kind == 'person_chief':
            emit_person(value, 'line_project_manager', 3)
        elif kind == 'person_caf':
            emit_person(value, 'line_caf', 4)
        elif kind == 'person_redige':
            emit_person(value, 'line_redige_par_caf', 5, caf_only=True)
        elif kind == 'contact_name':
            contact = {'name': value, 'artifact': artifact, 'label': label}
            state['contacts'].append(contact)
            state['identity'].setdefault(_label_key(value), set()).add(artifact)
        elif kind in {'contact_phone', 'contact_email'}:
            if contact is not None:
                contact.setdefault(kind.split('_')[1], value)
        else:
            token = _order_token(value)
            if token:
                reference_key = _norm(token)
                state['client_orders'].setdefault(reference_key, (token, artifact, label, delivery))
                if delivery:
                    state['delivery_notes'].setdefault(reference_key, set()).add(artifact)
    for match in _PO.finditer(text):
        value = _usable(match.group(1))
        if not value:
            continue
        if value.upper().startswith('COM'):
            warnings.add('internal_order_ignored')
            continue
        state['purchase_orders'].setdefault(_norm(value), (value, artifact))
    for index, line in enumerate(lines):
        serial = _SERIAL.search(line)
        if serial is None:
            continue
        warnings.add('serial_number_ignored')
        reference = None
        for match in _DCE_REFERENCE.finditer(line):
            if match.end() <= serial.start() and serial.start() - match.end() <= 40:
                reference = match
        if reference is None and index:
            # A declaration of conformity states the reference on the line just above "SN :".
            found = list(_DCE_REFERENCE.finditer(lines[index - 1]))
            reference = found[-1] if found else None
        value = _usable(reference.group(1)) if reference else ''
        if value and _OUTILLAGE.fullmatch(_code_key(value)):
            _add(state['candidates'], 'equipment_number', value, artifact, label,
                 'dce_reference_near_sn', 0)
        else:
            warnings.add('equipment_reference_unconfirmed')
    if _CHANGE_PROPOSAL.search(text):
        buyer, contract = _BUYER.search(text), _CONTRACT.search(text)
        if buyer and contract:
            state['buyers'].append({'name': buyer.group(1), 'contract': contract.group(1),
                                    'artifact': artifact, 'label': label})
        else:
            warnings.add('buyer_role_unconfirmed')
    city = _agency_city(text)
    if city:
        _add(state['candidates'], 'agency_city', city, artifact, label, 'explicit_site_address', 0)


def _emit_contacts(state):
    for contact in state['contacts']:
        person = _person(_clean(contact['name']))
        if person is None or len(state['identity'].get(_label_key(person[0]), ())) < 2:
            state['warnings'].add('contact_identity_not_corroborated')
            continue
        for field, value in (('project_manager_full_name', person[0]),
                             ('project_manager_first_name', person[1]),
                             ('project_manager_last_name', person[2])):
            _add(state['candidates'], field, value, contact['artifact'], contact['label'],
                 'contact_corroborated', 0, fold=True)
        email = _usable(contact.get('email') or '')
        if _EMAIL.fullmatch(email):
            _add(state['candidates'], 'project_manager_email', email, contact['artifact'],
                 contact['label'], 'contact_corroborated', 0)
        phone = _usable(contact.get('phone') or '')
        if _PHONE.fullmatch(phone):
            _add(state['candidates'], 'project_manager_phone', phone, contact['artifact'],
                 contact['label'], 'contact_corroborated', 0)


def _emit_client_reference(state):
    candidates = state['candidates']
    purchase, clients, delivery = (state['purchase_orders'], state['client_orders'],
                                   state['delivery_notes'])
    # An out-of-scope purchase order may only lend its exact number, and only when a
    # delivery note of this project carries that same number.
    foreign = {key for key in state['foreign_pos'] if key in clients and key in delivery}
    confirmed = {key: item for key, item in clients.items() if key in purchase or key in foreign}
    if confirmed:
        if len({_family(key) for key in confirmed}) == 1 and len(confirmed) > 1:
            both = [key for key in confirmed if key in purchase and key in delivery]
            if len(both) == 1:
                confirmed = {both[0]: confirmed[both[0]]}
        if len(confirmed) == 1:
            key, (value, artifact, label, _delivery) = next(iter(confirmed.items()))
            _add(candidates, 'client_reference', value, artifact, label,
                 'po_corroborated_by_delivery_note' if key in delivery else 'po_corroborated', 0)
        else:
            state['warnings'].add('client_reference_conflict')
    elif clients:
        if len(clients) == 1:
            key, (value, artifact, label, _delivery) = next(iter(clients.items()))
            if key in delivery:
                _add(candidates, 'client_reference', value, artifact, label,
                     'delivery_note_reference', 0)
            else:
                state['warnings'].add('client_reference_unconfirmed')
        else:
            state['warnings'].add('client_reference_conflict')
    elif purchase or state['foreign_pos']:
        state['warnings'].add('client_reference_unconfirmed')
    for buyer in state['buyers']:
        contract = _order_token(buyer['contract'])
        person = _person(_clean(buyer['name']))
        if person is not None and contract and _norm(contract) in delivery:
            _add(candidates, 'client_buyer', person[0], buyer['artifact'], buyer['label'],
                 'buyer_in_charge', 0)
        else:
            state['warnings'].add('buyer_role_unconfirmed')
    # An amendment has no project code: its buyer stays a lower-authority candidate,
    # so an explicit trame contact always wins and any other contract is refused.
    for buyer in state['amendment_buyers']:
        contract = _order_token(buyer['contract'])
        person = _person(_clean(buyer['name']))
        if person is not None and contract and _norm(contract) in delivery:
            _add(candidates, 'client_buyer', person[0], buyer['artifact'], buyer['label'],
                 'buyer_in_charge_change_proposal', 1)
        else:
            state['warnings'].add('buyer_role_unconfirmed')


def _finish(state):
    values, origins = {}, {}
    for field, found in state['candidates'].items():
        if not found:
            continue
        best = min(item[4] for item in found.values())
        chosen = [item for item in found.values() if item[4] == best]
        if len(chosen) > 1:
            state['warnings'].add(field + '_conflict')
            continue
        value, artifact, label, rule, _rank = chosen[0]
        if rule == 'buyer_in_charge_change_proposal':
            state['warnings'].add('buyer_provenance_change_proposal_unconfirmed')
        values[field] = value
        origins[field] = {'artifact_id': artifact, 'label': label, 'rule': rule}
    return _result(values, origins, state['warnings'])


def derive(code, documents):
    """Return only explicit, unambiguous, same-code documentary values.

    ``documents`` is a list of ``{'label', 'text', 'artifact_id'}`` dicts; an
    optional ``sheet`` names the extracted sheet explicitly. The function is
    pure and performs no lookup, file access or database access.
    """
    if not isinstance(documents, list):
        raise ValueError('Documents documentaires invalides')
    code_key = _code_key(code) if isinstance(code, str) else ''
    if not code_key:
        return _result({}, {}, {'project_code_missing'})
    state = {'warnings': set(), 'candidates': {field: {} for field in EVIDENCE_FIELDS},
             'identity': {}, 'contacts': [], 'client_orders': {}, 'purchase_orders': {},
             'delivery_notes': {}, 'foreign_pos': set(), 'buyers': [], 'amendment_buyers': []}
    for document in documents:
        _read_document(document, code_key, state)
    _emit_contacts(state)
    _emit_client_reference(state)
    return _finish(state)


def _empty(reason):
    return {'values': {}, 'origins': {}, 'warnings': [], 'reason': reason, 'read_only': True}


@contextmanager
def _brain_session():
    """Open the Brain database only for a project that has an exact link."""
    from app.db import SessionLocal
    with SessionLocal() as brain:
        yield brain


def _brain_tables_ready(brain):
    return {'sources', 'source_artifacts'} <= set(inspect(brain.connection()).get_table_names())


def _proof_documents(brain, scope, db):
    """Page through every primary proof of the project, keeping documents only."""
    documents, after_id = [], ''
    while True:
        batch = primary_proofs(brain, scope, limit=PROOF_PAGE, after_id=after_id,
                               include_text=True, erp_db=db)
        if not batch:
            break
        for proof in batch:
            if proof.get('kind') not in PROOF_KINDS:
                continue
            locator = proof.get('locator')
            sheet = locator.get('sheet') if isinstance(locator, dict) else None
            documents.append({'label': proof.get('label'), 'text': proof.get('text'),
                              'artifact_id': proof.get('artifact_id'),
                              'sheet': sheet if isinstance(sheet, str) and sheet.strip() else None})
        last = batch[-1].get('artifact_id')
        if not isinstance(last, str) or not last or last <= after_id:
            break
        after_id = last
    return documents


def evidence_values(db, project_id):
    """Derive missing identification values from already-authorized proofs."""
    if not {'projects', 'brain_links'} <= set(inspect(db.connection()).get_table_names()):
        return _empty('brain_link_unavailable')
    scope = project_scope(db, project_id, worker=False)
    if not scope.active:
        return _empty('project_inactive')
    link = db.scalar(select(BrainLink).where(BrainLink.project_id == project_id,
                                            BrainLink.brain_project_id == scope.brain_project_id))
    if link is None or not scope.brain_project_id:
        return _empty('brain_link_missing')
    project = db.get(Project, project_id)
    if project is None:
        return _empty('project_missing')
    try:
        with _brain_session() as brain:
            if not _brain_tables_ready(brain):
                return _empty('brain_evidence_unavailable')
            documents = _proof_documents(brain, scope, db)
    except (ImportError, SQLAlchemyError):
        return _empty('brain_evidence_unavailable')
    result = derive(project.code, documents)
    result.update(reason='ok', documents_read=len(documents))
    return result
