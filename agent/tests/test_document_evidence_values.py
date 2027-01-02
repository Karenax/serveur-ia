"""Explicit documentary values: pure derivation and read-only project integration."""
from contextlib import contextmanager
from datetime import date

from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db import Base
from backend.app.models import BrainLink, Project
from backend.app.project_identity_models import IDENTITY_TABLES
from backend.app.project_planning_models import ProjectPlanningState
from backend.app.services import document_project_values
from backend.app.services import document_evidence_values as evidence_module
from backend.app.services.document_evidence_values import EVIDENCE_FIELDS, derive, evidence_values
from backend.app.services.document_project_values import project_values
from backend.app.services.project_operator import Operator, operator_context

CODE = 'AIRB26LTH0205-A'
TDAO = ("Feuille : Accueil\n"
        "C6 = Référence de l’offre | E6 = OFFTEST-26-12345 | I6 = Société Client | K6 = CLIENT DEMO\n"
        "I8 = Contact achats | K8 = Alice Achat\n"
        "I10 = Contact technique | K10 = Théo Technique\n"
        f"E8 = {CODE}\n"
        "C15 = CAF | E15 = XYZ\n")


def document(label, text, artifact='art-1', sheet=None):
    entry = {'label': label, 'text': text, 'artifact_id': artifact}
    if sheet is not None:
        entry['sheet'] = sheet
    return entry


@pytest.fixture
def store(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "values.db"}')
    Base.metadata.create_all(engine, tables=[Project.__table__, *IDENTITY_TABLES, ProjectPlanningState.__table__])
    factory = sessionmaker(bind=engine)
    with factory() as db:
        project = Project(code=CODE, title='LED 2026', client_name='Client historique', offer_number='OFF-0205')
        other = Project(code='OTHER', title='Autre projet')
        db.add_all([project, other])
        db.commit()
        ids = project.id, other.id
    yield factory, ids
    engine.dispose()


@pytest.fixture
def linked_store(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "linked.db"}')
    Base.metadata.create_all(engine, tables=[Project.__table__, BrainLink.__table__])
    factory = sessionmaker(bind=engine)
    with factory() as db:
        project = Project(code=CODE, title='LED 2026')
        db.add(project)
        db.flush()
        db.add(BrainLink(project_id=project.id, brain_project_id='brain-1', brain_code=CODE))
        db.commit()
        project_id = project.id
    yield factory, project_id
    engine.dispose()


def test_derive_maps_labelled_trame_cells_and_separates_contacts():
    result = derive(CODE, [document('TDAO', TDAO)])
    assert result['values']['offer_number'] == 'OFFTEST-26-12345'
    assert result['values']['client_name'] == 'CLIENT DEMO'
    assert result['values']['client_buyer'] == 'Alice Achat'
    assert result['values']['client_responsible'] == 'Théo Technique'
    assert result['values']['project_manager_trigram'] == 'XYZ'
    assert result['origins']['client_buyer'] == {
        'artifact_id': 'art-1', 'label': 'TDAO', 'rule': 'labelled_client_buyer'}
    assert 'client_requester' not in result['values']
    assert set(result['values']) <= EVIDENCE_FIELDS
    assert result['read_only'] is True and result['warnings'] == []


def test_derive_needs_the_role_label_and_ignores_empty_cells():
    text = ("Feuille : Accueil\n"
            "C6 = Référence de l’offre | E6 = OFFTEST-26-12345 | I6 = Société Client | K6 = CLIENT\n"
            "K8 = Alice Achat\n"
            "I10 = Contact technique | K10 = -\n"
            f"E8 = {CODE}\n")
    result = derive(CODE, [document('TDSP', text)])
    assert result['values']['offer_number'] == 'OFFTEST-26-12345'
    assert 'client_buyer' not in result['values']
    assert 'client_requester' not in result['values']
    assert 'client_responsible' not in result['values']


def test_spreadsheet_sheets_are_never_merged():
    text = ("Feuille : Chiffrage\n"
            "C6 = Référence de l’offre | E6 = MAUVAIS-1\n"
            "I6 = Société Client | K6 = MAUVAIS CLIENT\n"
            "Feuille : Accueil\n"
            "C6 = Référence de l’offre | E6 = OFFTEST-26-12345\n"
            "I6 = Société Client | K6 = CLIENT DEMO\n"
            f"E8 = {CODE}\n")
    result = derive(CODE, [document('TDAO', text)])
    assert result['values']['offer_number'] == 'OFFTEST-26-12345'
    assert result['values']['client_name'] == 'CLIENT DEMO'
    assert 'conflict' not in ' '.join(result['warnings'])


def test_tdsp_home_sheet_and_explicit_test_sheet_are_recognised():
    tdsp = ("Page 1 Feuille : Page d'Accueil\n"
            "C6 = Référence de l’offre | E6 = OFFTEST-26-12345\n"
            f"E8 = {CODE}\n")
    explicit = (f"Affaire : {CODE}\n"
                "I6 = Société Client | K6 = CLIENT EXPERT\n")
    assert derive(CODE, [document('TDSP', tdsp)])['values']['offer_number'] == 'OFFTEST-26-12345'
    assert derive(CODE, [document('TDAO', explicit, sheet='Accueil')])['values']['client_name'] == 'CLIENT EXPERT'


def test_trame_roles_come_from_their_own_cell():
    text = ("Feuille : Accueil\n"
            "I6 = Société Client | K6 = CLIENT\n"
            "I8 = Contact achats | K8 = -\n"
            "K9 = Faux Voisin\n"
            "I10 = Contact technique | K10 = Théo Technique\n"
            f"E8 = {CODE}\n")
    result = derive(CODE, [document('TDAO', text)])
    assert 'client_buyer' not in result['values']
    assert 'client_requester' not in result['values']
    assert result['values']['client_responsible'] == 'Théo Technique'
    shifted = ("Feuille : Accueil\n"
               "I8 = Contact technique | K8 = Personne Mal Placée\n"
               f"E8 = {CODE}\n")
    assert 'client_buyer' not in derive(CODE, [document('TDAO', shifted, 'a2')])['values']


def test_identity_roles_are_read_wherever_their_row_and_column_are():
    text = ("Feuille : Accueil\n"
            "B2 = Référence de l’offre | D2 = OFFTEST-26-12345\n"
            "B9 = Société Client | F9 = CLIENT DEMO\n"
            "H4 = Contact achats | J4 = Alice Achat\n"
            "H14 = Responsable technique | J14 = Théo Technique\n"
            f"M30 = {CODE}\n")
    result = derive(CODE, [document('TDAO', text)])
    assert result['values']['offer_number'] == 'OFFTEST-26-12345'
    assert result['values']['client_name'] == 'CLIENT DEMO'
    assert result['values']['client_buyer'] == 'Alice Achat'
    assert result['values']['client_responsible'] == 'Théo Technique'
    assert result['origins']['client_name']['rule'] == 'labelled_client_name'
    assert result['warnings'] == []


def test_a_label_never_borrows_the_next_label_as_its_value():
    text = ("Feuille : Accueil\n"
            "C6 = Référence de l’offre | E6 = Société Client | K6 = CLIENT DEMO\n"
            f"E8 = {CODE}\n"
            "C20 = Contact achats | E20 = Contact technique | K20 = Théo Technique\n"
            "D24 = Référence de l’offre | F24 = Contact achats\n")
    result = derive(CODE, [document('TDAO', text)])
    assert 'offer_number' not in result['values']
    assert result['values']['client_name'] == 'CLIENT DEMO'
    assert 'client_buyer' not in result['values']
    assert result['values']['client_responsible'] == 'Théo Technique'


def test_an_explicit_empty_marker_closes_the_cell_for_good():
    text = ("Feuille : Accueil\n"
            "I6 = Société Client | K6 = CLIENT DEMO\n"
            "I8 = Contact achats | K8 = - | M8 = Alice Achat\n"
            "I10 = Contact technique | K10 = — | M10 = Théo Technique\n"
            f"E8 = {CODE}\n")
    result = derive(CODE, [document('TDAO', text)])
    assert result['values']['client_name'] == 'CLIENT DEMO'
    assert 'client_buyer' not in result['values']
    assert 'client_responsible' not in result['values']
    assert 'Alice Achat' not in result['values'].values()
    assert 'client_buyer_conflict' not in result['warnings']


def test_roles_sharing_a_prefix_are_read_on_their_exact_label_only():
    text = ("Feuille : Accueil\n"
            "B4 = Acheteur projet | D4 = Alice Projet\n"
            "B6 = Contact achats | D6 = Bob Achats\n"
            f"E8 = {CODE}\n")
    result = derive(CODE, [document('TDAO', text)])
    assert result['values']['client_buyer'] == 'Bob Achats'
    assert 'Alice Projet' not in result['values'].values()
    exact_other = ("Feuille : Accueil\n"
                   "B4 = Acheteur | D4 = Bob Achats\n"
                   "B6 = Acheteur projet | D6 = Alice Projet\n"
                   f"E8 = {CODE}\n")
    assert derive(CODE, [document('TDAO', exact_other)])['values']['client_buyer'] == 'Bob Achats'


def test_a_concatenated_header_cell_is_never_a_value():
    text = ("Feuille : Accueil\n"
            "A2 = Client | B2 = Société Client | C2 = Contact achats\n"
            "I6 = Société Client | K6 = CLIENT DEMO\n"
            "I8 = Contact achats | K8 = Alice Achat\n"
            f"E8 = {CODE}\n")
    result = derive(CODE, [document('TDAO', text)])
    assert result['values']['client_name'] == 'CLIENT DEMO'
    assert result['values']['client_buyer'] == 'Alice Achat'
    assert result['warnings'] == []


def test_a_list_header_value_never_ties_with_an_explicit_label():
    text = ("Feuille : Accueil\n"
            "A2 = Client | B2 = Adresse | C2 = Ville\n"
            "I6 = Société Client | K6 = CLIENT DEMO\n"
            f"E8 = {CODE}\n")
    result = derive(CODE, [document('TDAO', text)])
    assert result['values']['client_name'] == 'CLIENT DEMO'
    assert 'client_name_conflict' not in result['warnings']


def test_contradictory_readings_of_the_same_strength_stay_ambiguous():
    regular = ("Feuille : Accueil\n"
               "I6 = Société Client | K6 = CLIENT UN\n"
               "I10 = Société Client | K10 = CLIENT DEUX\n"
               f"E8 = {CODE}\n")
    result = derive(CODE, [document('TDAO', regular)])
    assert 'client_name' not in result['values']
    assert 'client_name_conflict' in result['warnings']
    weak = ("Feuille : Accueil\n"
            "A2 = Client | B2 = Adresse | C2 = Ville\n"
            "A4 = Client | B4 = Raison sociale | C4 = Forme\n"
            f"E8 = {CODE}\n")
    weak_result = derive(CODE, [document('TDAO', weak, 'a2')])
    assert 'client_name' not in weak_result['values']
    assert 'client_name_conflict' in weak_result['warnings']


def test_moved_label_and_value_cells_follow_their_own_row():
    text = ("Feuille : Accueil\n"
            "F30 = Société Client | H30 = CLIENT MOBILE\n"
            "B2 = Contact technique | D2 = Théo Technique\n"
            "J18 = Contact achats | P18 = - | R18 = Faux Voisin\n"
            "A40 = Référence de l’offre | C40 = OFFTEST-26-77777\n"
            f"M44 = {CODE}\n")
    result = derive(CODE, [document('TDAO', text)])
    assert result['values']['client_name'] == 'CLIENT MOBILE'
    assert result['values']['client_responsible'] == 'Théo Technique'
    assert result['values']['offer_number'] == 'OFFTEST-26-77777'
    assert 'client_buyer' not in result['values']


def test_an_isolated_ambiguous_sheet_is_never_inferred():
    without_code = ("Feuille : Données\n"
                    "C6 = Référence de l’offre | E6 = OFFTEST-26-12345\n")
    assert derive(CODE, [document('TDAO', without_code)])['values'] == {}
    single_role = ("Feuille : Données\n"
                   "C6 = Référence de l’offre | E6 = OFFTEST-26-12345\n"
                   f"E8 = {CODE}\n")
    assert derive(CODE, [document('TDAO', single_role)])['values'] == {}


def test_a_sheet_with_several_concordant_roles_and_the_code_is_read():
    text = ("Feuille : Synthèse\n"
            "C6 = Référence de l’offre | E6 = OFFTEST-26-12345\n"
            "C8 = Société Client | E8 = CLIENT DEMO\n"
            f"F12 = {CODE}\n")
    result = derive(CODE, [document('TDAO', text)])
    assert result['values']['offer_number'] == 'OFFTEST-26-12345'
    assert result['values']['client_name'] == 'CLIENT DEMO'


def test_two_identified_blocks_with_different_references_conflict():
    first = ("Feuille : Accueil\n"
             "B3 = Référence de l’offre | D3 = OFFTEST-26-12345\n"
             f"E8 = {CODE}\n")
    second = ("Feuille : Synthèse\n"
              "B30 = Référence de l’offre | D30 = OFFTEST-26-00001\n"
              "B32 = Société Client | D32 = CLIENT DEMO\n"
              f"E8 = {CODE}\n")
    result = derive(CODE, [document('TDAO', first, 'a1'), document('TDSP', second, 'a2')])
    assert 'offer_number' not in result['values']
    assert 'offer_number_conflict' in result['warnings']


def test_a_value_that_is_itself_a_known_label_is_never_taken():
    text = ("Feuille : Accueil\n"
            "C6 = Référence de l’offre | E6 = Contact achats\n"
            f"E8 = {CODE}\n")
    assert 'offer_number' not in derive(CODE, [document('TDAO', text)])['values']


def test_caf_trigram_needs_its_role_label_and_never_stays_isolated():
    labelled = f"Feuille : Accueil\nC15 = CAF | E15 = XYZ\nE8 = {CODE}\n"
    chief = f"Feuille : Accueil\nC16 = Chargé d’affaire | E16 = XYZ\nE8 = {CODE}\n"
    milestone = f"Feuille : Accueil\nC15 = CAF | E15 = LOP\nE8 = {CODE}\n"
    isolated = f"Feuille : Accueil\nC23 = XYZ CAF\nE8 = {CODE}\n"
    assert derive(CODE, [document('TDAO', labelled)])['values']['project_manager_trigram'] == 'XYZ'
    assert derive(CODE, [document('TDAO', chief)])['values']['project_manager_trigram'] == 'XYZ'
    assert 'project_manager_trigram' not in derive(CODE, [document('TDAO', milestone)])['values']
    assert 'project_manager_trigram' not in derive(CODE, [document('TDAO', isolated)])['values']


def test_generic_designation_outillage_and_dce_references_stay_ignored():
    text = (f"Affaire : {CODE}\n"
            "Désignation : Lampe LED\n"
            "Description : Produit générique\n"
            "Outillage : 12345D678901\n"
            "Nos références : OFFTEST-99-99999\n")
    result = derive(CODE, [document('DCE', text)])
    assert result['values'] == {}


def test_tdao_reference_wins_over_a_suffixed_offer_version():
    offer = document('Offre technique', f"Affaire : {CODE}\n"
                                        "Référence de l’offre : OFFTEST-26-12345-A\n", 'a2')
    assert derive(CODE, [document('TDAO', TDAO, 'a1'), offer])['values']['offer_number'] == 'OFFTEST-26-12345'
    reversed_order = derive(CODE, [offer, document('TDAO', TDAO, 'a1')])
    assert reversed_order['values']['offer_number'] == 'OFFTEST-26-12345'
    assert 'offer_number_conflict' not in reversed_order['warnings']


def test_derive_refuses_conflicting_and_out_of_scope_documents():
    first = f"Feuille : Accueil\nC6 = Référence de l’offre | E6 = OFFTEST-26-12345\nE8 = {CODE}\n"
    second = f"Feuille : Accueil\nC6 = Référence de l’offre | E6 = OFFTEST-99-00001\nE8 = {CODE}\n"
    foreign = "C6 = Référence de l’offre | E6 = OFFTEST-77-77777\nE8 = AUTRE-AFFAIRE\n"
    result = derive(CODE, [document('TDAO', first, 'a1'), document('TDSP', second, 'a2'),
                           document('TDAO', foreign, 'a3')])
    assert 'offer_number' not in result['values']
    assert 'offer_number_conflict' in result['warnings']
    assert 'out_of_scope_document' in result['warnings']


def test_derive_ignores_email_and_instruction_documents():
    email = document('Courriel du client', f"De : client@example.invalid\nObjet : offre\nE8 = {CODE}\n"
                                           "C6 = Référence de l’offre | E6 = OFFTEST-26-12345\n")
    instruction = document('Instruction interne', "C6 = Référence de l’offre | E6 = OFFTEST-26-12345\n"
                                                  f"E8 = {CODE}\n")
    result = derive(CODE, [email, instruction])
    assert result['values'] == {}
    assert {'email_ignored', 'instruction_ignored'} <= set(result['warnings'])


def test_derive_uses_a_po_only_when_a_delivery_note_confirms_it():
    order = document('Commande client', f"Affaire : {CODE}\nPo number DL12345-2\n", 'a1')
    unchecked = derive(CODE, [order])
    assert 'client_reference' not in unchecked['values']
    assert 'client_reference_unconfirmed' in unchecked['warnings']

    delivery = document('BL', f"Réf. commande client : DL12345-2\nAffaire : {CODE}\n", 'a2')
    checked = derive(CODE, [order, delivery])
    assert checked['values']['client_reference'] == 'DL12345-2'
    assert checked['origins']['client_reference']['rule'] == 'po_corroborated_by_delivery_note'

    internal = document('Commande interne', f"Affaire : {CODE}\nPo number COM12345\n", 'a3')
    refused = derive(CODE, [internal])
    assert 'client_reference' not in refused['values']
    assert 'internal_order_ignored' in refused['warnings']
    still_delivered = derive(CODE, [internal, delivery])
    assert still_delivered['values']['client_reference'] == 'DL12345-2'
    assert still_delivered['origins']['client_reference']['rule'] == 'delivery_note_reference'


def test_client_order_takes_the_first_token_and_prefers_the_exact_po_version():
    delivery = document('BL', f"Affaire : {CODE}\n"
                              "Réf. commande client\tDL12345-2\t44340\tVILLE\n"
                              "Réf. commande client : DL12345\n", 'a2')
    order = document('Commande client', f"Affaire : {CODE}\nPo number DL12345-2\n", 'a1')
    result = derive(CODE, [order, delivery])
    assert result['values']['client_reference'] == 'DL12345-2'


def test_derive_reads_the_dce_reference_only_next_to_the_serial():
    near = document('DCE', f"Affaire : {CODE}\nRéf : 11111A111111\n"
                            "Réf : 12345D12345678901 SN : 008\n")
    result = derive(CODE, [near])
    assert result['values']['equipment_number'] == '12345D12345678901'
    assert '008' not in result['values'].values()
    assert 'serial_number_ignored' in result['warnings']

    distant = derive(CODE, [document('DCE', f"Affaire : {CODE}\nRéf : 12345D12345678901\n"
                                             "Produit conforme\nSN : 008\n", 'a2')])
    assert 'equipment_number' not in distant['values']
    assert 'equipment_reference_unconfirmed' in distant['warnings']


def test_dce_reference_is_linked_to_the_serial_on_the_next_line():
    text = (f"Affaire : {CODE}\n"
            "DÉCLARATION DE CONFORMITÉ CE\n"
            "Réf : 97200D57133414202\n"
            "SN : 001\n")
    result = derive(CODE, [document('DCE', text)])
    assert result['values']['equipment_number'] == '97200D57133414202'
    assert '001' not in result['values'].values()
    assert 'serial_number_ignored' in result['warnings']
    assert 'equipment_reference_unconfirmed' not in result['warnings']


def test_amdec_sheet_trigram_is_read_after_its_redige_par_cell():
    amdec = ("Page 1 Feuille : Sheet1\n"
             "A3 = AMDEC MOYEN DE PRODUCTION\n"
             "A23 = Rédigé par : | C23 = ABC CAF\n"
             f"E8 = {CODE}\n")
    result = derive(CODE, [document('AMDEC', amdec)])
    assert result['values']['project_manager_trigram'] == 'ABC'
    assert result['origins']['project_manager_trigram']['rule'] == 'labelled_redige_par_caf'

    other_label = amdec.replace('Rédigé par', 'Vérifié par')
    assert 'project_manager_trigram' not in derive(CODE, [document('AMDEC', other_label)])['values']
    not_amdec = amdec.replace('A3 = AMDEC MOYEN DE PRODUCTION', 'A3 = SUIVI DE PRODUCTION')
    assert 'project_manager_trigram' not in derive(CODE, [document('AMDEC', not_amdec)])['values']
    bare = amdec.replace('ABC CAF', 'ABC')
    assert 'project_manager_trigram' not in derive(CODE, [document('AMDEC', bare)])['values']

    moved = ("Page 2 Feuille : Analyse\n"
             "B12 = AMDEC PROCESS\n"
             "F40 = Rédigé par | H40 = ABC CAF\n"
             f"E8 = {CODE}\n")
    moved_result = derive(CODE, [document('AMDEC', moved)])
    assert moved_result['values']['project_manager_trigram'] == 'ABC'


def test_home_trame_client_cell_outranks_a_generic_free_client_label():
    text = ("Feuille : Accueil\n"
            "C6 = Référence de l’offre | E6 = OFFTEST-26-12345\n"
            "I6 = Société Client | K6 = CLIENT TRAME\n"
            f"E8 = {CODE}\n"
            "Client : VILLE\n")
    result = derive(CODE, [document('TDAO', text)])
    assert result['values']['client_name'] == 'CLIENT TRAME'
    assert 'client_name_conflict' not in result['warnings']


def test_out_of_scope_po_only_lends_its_exact_number_when_a_delivery_note_confirms_it():
    delivery = document('BLCLIENT-26-12345.pdf',
                        f"BON DE LIVRAISON\nAffaire : {CODE}\n"
                        "Réf. commande client :\tDL12345678-2\t44340\tVILLE\n", 'a1')
    sibling = document('BLCLIENT-26-12346.pdf',
                       f"BON DE LIVRAISON\nAffaire : {CODE}\n"
                       "Réf. commande client : DL12345678\n", 'a2')
    order = document('Commande client',
                     "PO number DL12345678\n"
                     "I6 = Société Client | K6 = CLIENT FANTOME\n"
                     "BU Lyon\n12 rue des Lilas\n69003 LYON\n"
                     "Réf : 99999Z99999999999\nSN : 002\n", 'a3')
    result = derive(CODE, [delivery, sibling, order])
    assert result['values']['client_reference'] == 'DL12345678'
    assert result['origins']['client_reference']['rule'] == 'po_corroborated_by_delivery_note'
    assert 'out_of_scope_document' in result['warnings']
    assert 'client_name' not in result['values']
    assert 'agency_city' not in result['values']
    assert 'equipment_number' not in result['values']

    unconfirmed = derive(CODE, [order])
    assert 'client_reference' not in unconfirmed['values']
    assert 'client_reference_unconfirmed' in unconfirmed['warnings']


def test_out_of_scope_pos_of_two_families_conflict():
    delivery = document('BL', f"BON DE LIVRAISON\nAffaire : {CODE}\n"
                              "Réf. commande client : DL11111111-1\n"
                              "Réf. commande client : XX22222222-1\n", 'a1')
    first = document('Commande client', "PO number DL11111111\n", 'a2')
    second = document('Commande client', "PO number XX22222222\n", 'a3')
    result = derive(CODE, [delivery, first, second])
    assert 'client_reference' not in result['values']
    assert 'client_reference_conflict' in result['warnings']


def test_derive_blocks_a_contact_until_its_identity_is_corroborated():
    offer = ("Offre technique\n"
             f"Affaire : {CODE}\n"
             "Référence de l’offre : OFFTEST-26-12345\n"
             "Votre contact : Jean Dupont\n"
             "Mob : 06 12 34 56 78\n"
             "Mail : jean.dupont@example.invalid\n")
    single = derive(CODE, [document('Offre technique', offer, 'a1')])
    assert single['values']['offer_number'] == 'OFFTEST-26-12345'
    assert not {'project_manager_email', 'project_manager_phone'} & set(single['values'])
    assert 'contact_identity_not_corroborated' in single['warnings']

    accented = offer.replace('Jean Dupont', 'Théo Dupont')
    plain = offer.replace('Jean Dupont', 'Theo Dupont')
    confirmed = derive(CODE, [document('Offre technique', accented, 'a1'),
                              document('Offre technique', plain, 'a2')])
    assert confirmed['values']['project_manager_full_name'] == 'Théo Dupont'
    assert confirmed['values']['project_manager_first_name'] == 'Théo'
    assert confirmed['values']['project_manager_last_name'] == 'Dupont'
    assert confirmed['values']['project_manager_email'] == 'jean.dupont@example.invalid'
    assert confirmed['values']['project_manager_phone'] == '06 12 34 56 78'


def test_contact_block_name_below_its_label_needs_trame_corroboration():
    offer = ("Offre technique\n"
             f"Affaire : {CODE}\n"
             "Référence de l’offre : OFFTEST-26-12345\n"
             "Votre contact :\n"
             "Jean Dupont\n"
             "Mob : 07 00 00 00 00\n"
             "Mail : jean.dupont@example.org\n"
             "Objet : Proposition technique\n")
    single = derive(CODE, [document('Offre technique', offer, 'a1')])
    assert single['values']['offer_number'] == 'OFFTEST-26-12345'
    assert not {'project_manager_email', 'project_manager_phone'} & set(single['values'])
    assert 'contact_identity_not_corroborated' in single['warnings']

    trame = ("Feuille : Accueil\n"
             "C16 = Chargé d’affaire | E16 = Jean Dupont\n"
             f"E8 = {CODE}\n")
    confirmed = derive(CODE, [document('Offre technique', offer, 'a1'),
                              document('TDAO', trame, 'a2')])
    assert confirmed['values']['project_manager_full_name'] == 'Jean Dupont'
    assert confirmed['values']['project_manager_first_name'] == 'Jean'
    assert confirmed['values']['project_manager_last_name'] == 'Dupont'
    assert confirmed['values']['project_manager_email'] == 'jean.dupont@example.org'
    assert confirmed['values']['project_manager_phone'] == '07 00 00 00 00'
    assert 'contact_identity_not_corroborated' not in confirmed['warnings']

    email = document('Courriel du client',
                     "De : client@example.invalid\nObjet : offre\n"
                     "Votre contact :\nJean Dupont\nMail : jean.dupont@example.org\n"
                     f"Affaire : {CODE}\n", 'a3')
    ignored = derive(CODE, [email, document('TDAO', trame, 'a2')])
    assert 'email_ignored' in ignored['warnings']
    assert not {'project_manager_email', 'project_manager_phone'} & set(ignored['values'])


def test_buyer_in_charge_needs_a_contract_reference_backed_by_a_delivery_note():
    change = document('CHANGE PROPOSAL', f"CHANGE PROPOSAL\nAffaire : {CODE}\n"
                                         "Buyer in charge: MARTIN Paul\n"
                                         "Contract reference: DL12345-2\n", 'a1')
    delivery = document('BL', f"Affaire : {CODE}\nRéf. commande client : DL12345-2\n", 'a2')
    accepted = derive(CODE, [change, delivery])
    assert accepted['values']['client_buyer'] == 'MARTIN Paul'
    assert accepted['origins']['client_buyer']['rule'] == 'buyer_in_charge'
    assert 'client_requester' not in accepted['values']

    other_contract = document('CHANGE PROPOSAL', f"CHANGE PROPOSAL\nAffaire : {CODE}\n"
                                                 "Buyer in charge: MARTIN Paul\n"
                                                 "Contract reference: DL99999-9\n", 'a3')
    refused = derive(CODE, [other_contract, delivery])
    assert 'client_buyer' not in refused['values']
    assert 'buyer_role_unconfirmed' in refused['warnings']


def test_change_proposal_without_project_code_lends_its_buyer_only_with_an_exact_contract():
    change = document('CHANGE PROPOSAL FORM',
                      "CHANGE PROPOSAL FORM\n"
                      "Contract reference : DL12345678 Capex N° : 987\n"
                      "DL12345678 Buyer in charge: DUPONT Jean\n", 'a1')
    delivery = document('BL', f"BON DE LIVRAISON\nAffaire : {CODE}\n"
                              "Réf. commande client : DL12345678\n", 'a2')
    accepted = derive(CODE, [change, delivery])
    assert accepted['values']['client_buyer'] == 'DUPONT Jean'
    assert accepted['origins']['client_buyer'] == {
        'artifact_id': 'a1', 'label': 'CHANGE PROPOSAL FORM',
        'rule': 'buyer_in_charge_change_proposal'}
    assert 'buyer_provenance_change_proposal_unconfirmed' in accepted['warnings']
    assert 'client_requester' not in accepted['values']

    other_delivery = document('BL', f"Affaire : {CODE}\nRéf. commande client : DL99999999\n", 'a3')
    unconfirmed = derive(CODE, [change, other_delivery])
    assert 'client_buyer' not in unconfirmed['values']
    assert 'buyer_role_unconfirmed' in unconfirmed['warnings']

    no_capex = document('CHANGE PROPOSAL FORM',
                        "CHANGE PROPOSAL FORM\nContract reference : DL12345678\n"
                        "DL12345678 Buyer in charge: DUPONT Jean\n", 'a4')
    assert 'client_buyer' not in derive(CODE, [no_capex, delivery])['values']

    wrong_line = document('CHANGE PROPOSAL FORM',
                          "CHANGE PROPOSAL FORM\n"
                          "Contract reference : DL12345678 Capex N° : 987\n"
                          "DL99999999 Buyer in charge: DUPONT Jean\n", 'a5')
    assert 'client_buyer' not in derive(CODE, [wrong_line, delivery])['values']

    foreign = document('CHANGE PROPOSAL FORM', "CHANGE PROPOSAL FORM\n"
                                               "Contract reference : DL12345678 Capex N° : 987\n"
                                               "DL12345678 Buyer in charge: DUPONT Jean\n", 'a6')
    contradiction = derive(CODE, [foreign, delivery, document('TDAO', TDAO, 'a7')])
    assert contradiction['values']['client_buyer'] == 'Alice Achat'
    assert 'buyer_provenance_change_proposal_unconfirmed' not in contradiction['warnings']


def test_agency_city_requires_an_explicit_site_address():
    explicit = document('Offre technique', f"Affaire : {CODE}\nBU Lyon\n12 rue des Lilas\n69003 LYON\n", 'a1')
    assert derive(CODE, [explicit])['values']['agency_city'] == 'LYON'

    no_street = derive(CODE, [document('Offre technique', f"Affaire : {CODE}\nSite : Lyon\n69003 LYON\n", 'a2')])
    assert 'agency_city' not in no_street['values']
    no_marker = derive(CODE, [document('Offre technique', f"Affaire : {CODE}\n12 rue des Lilas\n69003 LYON\n", 'a3')])
    assert 'agency_city' not in no_marker['values']


def test_derive_stays_blocked_without_a_same_project_code_or_valid_entries():
    assert derive('', [document('TDAO', TDAO)])['warnings'] == ['project_code_missing']
    other = derive(CODE, [document('TDAO', "Feuille : Accueil\n"
                                            "C6 = Référence de l’offre | E6 = OFFTEST-26-12345\nE8 = AUTRE\n")])
    assert other['values'] == {} and other['warnings'] == ['out_of_scope_document']
    incomplete = derive(CODE, [{'label': 'TDAO'}, 'not-a-document', {'label': '', 'text': '', 'artifact_id': ''}])
    assert incomplete['warnings'] == ['document_ignored']
    with pytest.raises(ValueError):
        derive(CODE, {'label': 'TDAO'})


def test_legacy_store_without_brain_tables_is_read_without_mutation(store):
    factory, ids = store
    with factory() as db:
        assert evidence_values(db, ids[0]) == {'values': {}, 'origins': {}, 'warnings': [],
                                               'reason': 'brain_link_unavailable', 'read_only': True}
        assert not db.new and not db.dirty and not db.deleted


def test_unlinked_project_never_opens_the_brain_database(linked_store, monkeypatch):
    factory, project_id = linked_store
    with factory() as db:
        db.delete(db.get(BrainLink, project_id))
        db.commit()

        @contextmanager
        def forbidden():
            raise AssertionError('Brain must not be opened without an exact link')
            yield

        monkeypatch.setattr(evidence_module, '_brain_session', forbidden)
        result = evidence_values(db, project_id)
    assert result['values'] == {} and result['reason'] == 'brain_link_missing'


def test_linked_project_pages_every_document_proof_of_its_own_scope(linked_store, monkeypatch):
    factory, project_id = linked_store
    seen = {}
    calls = []

    @contextmanager
    def fake_brain():
        yield object()

    pages = {
        '': [{'label': 'Note de suivi', 'text': f"Affaire : {CODE}\n", 'artifact_id': 'art-1',
              'kind': 'document_text'},
             {'label': 'Courriel', 'text': f"Affaire : {CODE}\n", 'artifact_id': 'art-2',
              'kind': 'body_text'}],
        'art-2': [{'label': 'TDSP', 'text': "C6 = Référence de l’offre | E6 = OFFTEST-26-99999\n"
                                            "I6 = Société Client | K6 = CLIENT DEMO\n"
                                            f"E8 = {CODE}\n", 'artifact_id': 'art-3',
                   'kind': 'document_page', 'locator': {'sheet': 'Accueil'}}],
        'art-3': [],
    }

    def fake_proofs(brain, scope, *, limit=100, after_id='', include_text=True, recent=False,
                    erp_db=None, source_ids=None):
        seen.update(scope=scope, erp_db=erp_db, include_text=include_text)
        calls.append((limit, after_id))
        return pages.get(after_id, [])

    monkeypatch.setattr(evidence_module, '_brain_session', fake_brain)
    monkeypatch.setattr(evidence_module, '_brain_tables_ready', lambda brain: True)
    monkeypatch.setattr(evidence_module, 'primary_proofs', fake_proofs)
    with factory() as db:
        result = evidence_values(db, project_id)
        assert seen['erp_db'] is db
        assert seen['scope'].brain_project_id == 'brain-1'
        assert seen['scope'].project_id == project_id and seen['include_text'] is True
    assert calls == [(evidence_module.PROOF_PAGE, ''), (evidence_module.PROOF_PAGE, 'art-2'),
                     (evidence_module.PROOF_PAGE, 'art-3')]
    assert result['reason'] == 'ok' and result['documents_read'] == 2
    assert result['values']['offer_number'] == 'OFFTEST-26-99999'
    assert result['values']['client_name'] == 'CLIENT DEMO'


def test_evidence_respects_the_operator_project_scope(linked_store):
    factory, project_id = linked_store
    with factory() as db:
        with operator_context(Operator('reader', 'reader', frozenset({'another-project'}))):
            with pytest.raises(HTTPException) as error:
                evidence_values(db, project_id)
    assert error.value.status_code == 404


def test_project_values_fills_only_missing_non_financial_fields(store, monkeypatch):
    factory, ids = store
    values = {'offer_number': 'OFFTEST-26-12345', 'client_reference': 'DL12345-2',
              'client_name': 'CLIENT EVIDENCE', 'hourly_rate': '42', 'today': '01/01/1999'}
    monkeypatch.setattr(document_project_values, 'evidence_values', lambda db, project_id: {
        'values': values,
        'origins': {key: {'artifact_id': 'art-1', 'rule': 'po_corroborated_by_delivery_note'}
                    for key in values},
        'warnings': ['serial_number_ignored'], 'reason': 'ok', 'read_only': True})
    with factory() as db:
        result = project_values(db, ids[0])
        assert result['values']['offer_number'] == 'OFF-0205'
        assert result['values']['client_name'] == 'Client historique'
        assert result['values']['client_reference'] == 'DL12345-2'
        assert result['origins']['client_reference'] == {
            'kind': 'document_evidence', 'record_id': 'art-1',
            'attribute': 'po_corroborated_by_delivery_note'}
        assert 'hourly_rate' not in result['values']
        assert result['values']['today'] == date.today().strftime('%d/%m/%Y')
        assert 'serial_number_ignored' in result['warnings']
        assert not db.new and not db.dirty and not db.deleted


def test_explicit_document_override_still_wins_over_evidence(store, monkeypatch):
    factory, ids = store
    monkeypatch.setattr(document_project_values, 'evidence_values', lambda db, project_id: {
        'values': {'client_reference': 'DL12345-2'},
        'origins': {'client_reference': {'artifact_id': 'art-1', 'rule': 'po_corroborated_by_delivery_note'}},
        'warnings': [], 'reason': 'ok', 'read_only': True})
    with factory() as db:
        result = project_values(db, ids[0], overrides={'client_reference': 'CORRIGÉ-1'})
        assert result['values']['client_reference'] == 'CORRIGÉ-1'
        assert result['origins']['client_reference']['kind'] == 'document_override'
        assert db.get(Project, ids[0]).client_name == 'Client historique'
        assert not db.new and not db.dirty and not db.deleted
