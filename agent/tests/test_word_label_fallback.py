"""Synthetic Word label fallbacks: only labelled value runs change, nothing else.

No real template, no H: drive and no Office process: every package below is a
fictional in-memory archive built from the published catalogue mappings.
"""
import hashlib
from io import BytesIO
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import pytest

from backend.app.services import document_package_preview as preview
from backend.app.services.document_package_prepare import prepare_package
from backend.app.services.document_template_catalogue import document_spec


def package(parts):
    output = BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return output.getvalue()


def word_parts(document_id, body):
    spec = document_spec(document_id)
    parts = {
        '[Content_Types].xml': f'<Types xmlns="{preview.CT}"><Override PartName="/word/document.xml" '
                               f'ContentType="{preview.CONTENT_TYPES[spec["format"]]}"/></Types>',
        'docProps/custom.xml': b'<unchanged>fictional metadata</unchanged>',
        'customXml/opaque.bin': b'\x00opaque bytes kept\xff',
        'word/document.xml': (f'<w:document xmlns:w="{preview.W}" xmlns:mc="{preview.MC}">'
                              f'<w:body>{body}</w:body></w:document>').encode('utf-8'),
        'word/styles.xml': b'<opaque-style>keep exact</opaque-style>',
    }
    if spec['format'] == 'DOCM':
        parts['word/vbaProject.bin'] = b'Fictional inert VBA payload\x00\xff'
    return parts


def spreadsheet_parts(document_id, cell_text):
    spec = document_spec(document_id)
    sheet = spec['sheet_name'] or 'Cahier des Charges'
    parts = {
        '[Content_Types].xml': f'<Types xmlns="{preview.CT}"><Override PartName="/xl/workbook.xml" '
                               f'ContentType="{preview.CONTENT_TYPES[spec["format"]]}"/></Types>',
        'xl/workbook.xml': f'<workbook xmlns="{preview.S}" xmlns:r="{preview.R}"><sheets>'
                           f'<sheet name="{sheet}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels': f'<Relationships xmlns="{preview.P}"><Relationship Id="rId1" '
                                      f'Type="{preview.R}/worksheet" Target="worksheets/sheet1.xml"/>'
                                      f'</Relationships>',
        'xl/worksheets/sheet1.xml': f'<worksheet xmlns="{preview.S}"><sheetData><row r="7">'
                                    f'<c r="M7" t="inlineStr"><is><t>{escape(cell_text)}</t></is></c>'
                                    f'</row></sheetData></worksheet>',
        'xl/styles.xml': b'<opaque-style>keep exact</opaque-style>',
        'xl/vbaProject.bin': b'Fictional inert VBA payload\x00\xff',
    }
    return parts


def runs(*texts):
    return ''.join(f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r>' for text in texts)


def ce_body(*, value='', extra=''):
    """Label split over several w:t, as observed in the real CE request form."""
    body = '<w:p><w:pPr><w:jc w:val="left"/></w:pPr>' + runs('N° d’affaire', ' : ')
    if value:
        body += f'<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{escape(value)}</w:t></w:r>'
    return body + extra + '</w:p>'


def objet(*, value='Poste de test', extra=''):
    body = '<w:p><w:pPr><w:jc w:val="both"/></w:pPr>' + runs('Objet', ' : ', value)
    return body + extra + '</w:p>'


def alternate(choice, fallback):
    return (f'<w:p><w:r><w:t>intro</w:t></w:r></w:p>'
            f'<mc:AlternateContent><mc:Choice Requires="wps">{choice}</mc:Choice>'
            f'<mc:Fallback>{fallback}</mc:Fallback></mc:AlternateContent>')


def prepare(source, document_id, values):
    return prepare_package(source, document_id, values, expected_sha256=hashlib.sha256(source).hexdigest())


def document_text(output):
    with zipfile.ZipFile(BytesIO(output)) as archive:
        return ET.fromstring(archive.read('word/document.xml'))


def paragraph_texts(xml):
    return [''.join(node.text or '' for node in paragraph.iter(f'{{{preview.W}}}t'))
            for paragraph in xml.iter(f'{{{preview.W}}}p')]


def label_target(report, field):
    return next(item for item in report['targets'] if item['kind'] == 'label' and item['field'] == field)


def test_ce_empty_label_split_over_runs_is_filled_without_rewriting_it():
    values = {'project_code': 'AIRB26LTH0205-A'}
    source = package(word_parts('ce_request', ce_body()))
    report = preview.preview_package(source, 'ce_request', values)
    target = label_target(report, 'project_code')
    assert (target['target'], target['available'], target['existing_value']) == ('N° d’affaire', True, '')
    assert report['can_prepare'] and report['missing_targets'] == []
    assert 'bookmark_missing' in report['targets'][0]['blockers']
    output, prepared = prepare(source, 'ce_request', values)
    assert prepared['changed_parts'] == ['word/document.xml']
    with zipfile.ZipFile(BytesIO(output)) as archive:
        changed = archive.read('word/document.xml')
        assert archive.read('customXml/opaque.bin') == b'\x00opaque bytes kept\xff'
    assert b'<w:jc w:val="left"/>' in changed
    assert paragraph_texts(document_text(output))[0] == 'N° d’affaire : AIRB26LTH0205-A'
    checked = preview.preview_package(output, 'ce_request', values)
    assert checked['can_prepare'] and label_target(checked, 'project_code')['existing_value'] == values['project_code']


def test_ce_existing_code_is_replaced_while_label_and_other_runs_are_preserved():
    values = {'project_code': 'DEMO-42'}
    source = package(word_parts('ce_request', ce_body(value='AIRB26LTH0205-A')))
    report = preview.preview_package(source, 'ce_request', values)
    assert label_target(report, 'project_code')['existing_value'] == 'AIRB26LTH0205-A'
    output, _ = prepare(source, 'ce_request', values)
    with zipfile.ZipFile(BytesIO(output)) as archive:
        changed = archive.read('word/document.xml')
    assert b'N\xc2\xb0 d\xe2\x80\x99affaire' in changed
    assert paragraph_texts(document_text(output))[0] == 'N° d’affaire : DEMO-42'


def test_user_manual_objet_in_choice_and_fallback_branches_is_filled_identically():
    values = {'description': 'Poste de test 2'}
    body = alternate(objet(), objet())
    source = package(word_parts('user_manual', body))
    report = preview.preview_package(source, 'user_manual', values)
    target = label_target(report, 'description')
    assert target['available'] and target['existing_value'] == 'Poste de test'
    assert report['can_prepare'] and report['blockers'] == []
    output, _ = prepare(source, 'user_manual', values)
    texts = paragraph_texts(document_text(output))
    assert texts.count('Objet : Poste de test 2') == 2
    assert preview.preview_package(output, 'user_manual', values)['can_prepare']


def test_user_manual_single_objet_paragraph_outside_branches_is_accepted():
    values = {'description': 'Poste de test 2'}
    source = package(word_parts('user_manual', objet()))
    assert label_target(preview.preview_package(source, 'user_manual', values), 'description')['available']
    output, _ = prepare(source, 'user_manual', values)
    assert paragraph_texts(document_text(output))[0] == 'Objet : Poste de test 2'


def test_duplicate_label_outside_branches_is_refused_instead_of_guessed():
    values = {'project_code': 'DEMO-42'}
    source = package(word_parts('ce_request', ce_body(value='ANCIEN') + ce_body(value='AUTRE')))
    report = preview.preview_package(source, 'ce_request', values)
    target = label_target(report, 'project_code')
    assert not target['available'] and 'label_ambiguous' in target['blockers']
    assert not report['can_prepare'] and 'label_ambiguous' in report['blockers']
    with pytest.raises(ValueError, match='bloquants'):
        prepare(source, 'ce_request', values)


def test_parallel_branches_with_different_labels_are_refused():
    source = package(word_parts('user_manual', alternate(objet(value='Poste A'), objet(value='Poste B'))))
    report = preview.preview_package(source, 'user_manual', {'description': 'Poste C'})
    assert 'label_ambiguous' in label_target(report, 'description')['blockers']
    assert not report['can_prepare']


def test_label_inside_a_complex_field_or_a_bookmark_is_refused():
    field = ('<w:p><w:fldSimple w:instr="DATE"><w:r><w:t xml:space="preserve">Objet : Poste</w:t>'
             '</w:r></w:fldSimple></w:p>')
    source = package(word_parts('user_manual', field))
    report = preview.preview_package(source, 'user_manual', {'description': 'Autre'})
    assert 'label_field' in label_target(report, 'description')['blockers'] and not report['can_prepare']
    with pytest.raises(ValueError, match='bloquants'):
        prepare(source, 'user_manual', {'description': 'Autre'})
    marked = ('<w:p><w:bookmarkStart w:id="7" w:name="Autre"/>'
              '<w:r><w:t xml:space="preserve">N° d’affaire : ANCIEN</w:t></w:r>'
              '<w:bookmarkEnd w:id="7"/></w:p>')
    source = package(word_parts('ce_request', marked))
    report = preview.preview_package(source, 'ce_request', {'project_code': 'DEMO-42'})
    assert 'label_bookmark_conflict' in label_target(report, 'project_code')['blockers']


def test_existing_bookmarks_take_precedence_and_are_never_degraded():
    values = {'project_code': 'NOUVEAU'}
    bookmark = ('<w:p><w:bookmarkStart w:id="1" w:name="Affaire"/><w:r><w:t>Ancien</w:t></w:r>'
                '<w:bookmarkEnd w:id="1"/></w:p>')
    other = ('<w:p><w:bookmarkStart w:id="9" w:name="Autre"/><w:r><w:t>Note</w:t></w:r>'
             '<w:bookmarkEnd w:id="9"/></w:p>')
    source = package(word_parts('ce_request', bookmark + ce_body(value='INTACT') + other))
    report = preview.preview_package(source, 'ce_request', values)
    assert not [item for item in report['targets'] if item['kind'] == 'label']
    output, _ = prepare(source, 'ce_request', values)
    with zipfile.ZipFile(BytesIO(output)) as archive:
        changed = archive.read('word/document.xml')
    assert b'w:name="Autre"' in changed
    texts = paragraph_texts(document_text(output))
    assert 'NOUVEAU' in texts and 'N° d’affaire : INTACT' in texts


def test_label_without_the_single_separating_space_is_not_a_fallback():
    body = '<w:p><w:r><w:t>N° d’affaire:AIRB</w:t></w:r></w:p>'
    report = preview.preview_package(package(word_parts('ce_request', body)), 'ce_request',
                                     {'project_code': 'DEMO'})
    assert not [item for item in report['targets'] if item['kind'] == 'label']
    assert not report['can_prepare'] and 'target_unavailable:project_code' in report['blockers']


def test_label_and_value_inside_one_text_run_are_sliced_exactly():
    body = '<w:p><w:r><w:t xml:space="preserve">N° d’affaire : ANCIEN</w:t></w:r></w:p>'
    values = {'project_code': 'NOUVEAU'}
    source = package(word_parts('ce_request', body))
    assert label_target(preview.preview_package(source, 'ce_request', values),
                        'project_code')['existing_value'] == 'ANCIEN'
    output, _ = prepare(source, 'ce_request', values)
    assert paragraph_texts(document_text(output))[0] == 'N° d’affaire : NOUVEAU'


def test_document_protection_still_blocks_a_label_fallback():
    parts = word_parts('ce_request', ce_body())
    parts['word/settings.xml'] = (f'<w:settings xmlns:w="{preview.W}">'
                                  f'<w:documentProtection w:enforcement="1"/></w:settings>')
    report = preview.preview_package(package(parts), 'ce_request', {'project_code': 'DEMO'})
    assert 'document_protected' in report['blockers'] and not report['can_prepare']
    with pytest.raises(ValueError, match='bloquants'):
        prepare(package(parts), 'ce_request', {'project_code': 'DEMO'})


def test_short_serial_number_never_becomes_a_tooling_number():
    values = {'equipment_number': '205', 'project_manager_phone': '0102030405',
              'project_manager_full_name': 'Jean Test', 'project_manager_email': 'jean@example.invalid'}
    source = package(spreadsheet_parts('manufacturing_specification', 'ANCIEN'))
    report = preview.preview_package(source, 'manufacturing_specification', values)
    assert 'short_serial_number_not_equipment_number' in report['blockers']
    target = next(item for item in report['targets'] if item['target'] == 'M7')
    assert not target['available'] and 'short_serial_number_not_equipment_number' in target['blockers']
    assert not report['can_prepare']
    with pytest.raises(ValueError, match='bloquants'):
        prepare(source, 'manufacturing_specification', values)
    values['equipment_number'] = 'LED-26'
    output, _ = prepare(source, 'manufacturing_specification', values)
    with zipfile.ZipFile(BytesIO(output)) as archive:
        sheet = archive.read('xl/worksheets/sheet1.xml')
    assert b'LED-26' in sheet
