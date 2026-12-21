"""Tests de style et de pertinence des consignes, hors réseau et sans service.

Le modèle local n'est jamais joint : les réponses sont simulées et le garde-fou
local de l'initiative est vérifié directement. Ces tests complètent
``test_signaux`` et ``test_arbitrages`` sans les remplacer : les champs, le
signal de rythme, le second contrôle de portée, les priorités, les échéances et
les preuves restent soumis à leurs tests existants.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import raisonnement  # noqa: E402

MOMENT = datetime(2026, 12, 21, 9, 0)


class ConsignesTest(unittest.TestCase):
    """Les consignes compactes et de référence portent les mêmes garde-fous."""

    def test_consigne_compacte_bornee_et_complete(self):
        texte = raisonnement.CONSIGNE_COMPACTE
        self.assertLess(len(texte), 2600)
        forme = texte.casefold()
        # Pertinence du dialogue : pas de sujet parasite, pas de relance creuse.
        self.assertIn("ne sors pas du message", forme)
        self.assertIn("merci", forme)
        self.assertIn("clôture", forme)
        self.assertIn("salutation", forme)
        self.assertIn("sans nouveauté", forme)
        # Le retard n'est pas récité : il n'est signalé que sur rappel explicite.
        self.assertIn("ne répète pas machinalement", forme)
        self.assertIn("rappel est explicitement demandé", forme)
        self.assertIn("échéance passée", forme)
        self.assertIn("sans inventer d'action", forme)
        # « Classer » seulement sur demande explicite, jamais sur un mot isolé.
        self.assertIn("classer", forme)
        self.assertIn("jamais sur un mot isolé", forme)
        # Le contrat de signal reste annoncé tel quel.
        self.assertIn("signal de rythme", forme)
        self.assertIn("10080", forme)

    def test_consigne_reference_porte_les_memes_regles(self):
        forme = raisonnement.CONSIGNE_INTERPRETER.casefold()
        self.assertIn("sans rapport", forme)
        self.assertIn("merci", forme)
        self.assertIn("clôture", forme)
        self.assertIn("salutation", forme)
        self.assertIn("sans nouveauté", forme)
        self.assertIn("machinalement", forme)
        self.assertIn("rappel", forme)
        self.assertIn("échéance passée", forme)
        self.assertIn("mot isolé", forme)
        self.assertIn("classer", forme)

    def test_initiative_compacte_une_seule_question_utile(self):
        forme = raisonnement.CONSIGNE_INITIATIVE_COMPACTE.casefold()
        self.assertIn("tutoye", forme)
        self.assertIn("un seul sujet", forme)
        self.assertIn("une seule question", forme)
        self.assertIn("choix", forme)
        self.assertIn("prochaine étape", forme)
        self.assertIn("question vides", forme)
        self.assertIn("confirmer le créneau", forme)
        self.assertIn("ajustement", forme)
        self.assertIn("futur périmé", forme)

    def test_initiative_reference_une_seule_question_utile(self):
        forme = raisonnement.CONSIGNE_INITIATIVE.casefold()
        self.assertIn("tutoie", forme)
        self.assertIn("une seule question", forme)
        self.assertIn("un seul sujet", forme)
        self.assertIn("choix", forme)
        self.assertIn("prochaine étape", forme)
        self.assertIn("silence", forme)
        self.assertIn("confirmer le créneau", forme)
        self.assertIn("futur périmé", forme)

    def test_aucun_exemple_specialise_ni_mot_cle_thematique(self):
        textes = " ".join((
            raisonnement.CONSIGNE_INTERPRETER,
            raisonnement.CONSIGNE_COMPACTE,
            raisonnement.CONSIGNE_INITIATIVE,
            raisonnement.CONSIGNE_INITIATIVE_COMPACTE)).casefold()
        for motif in ("courrier", "courir", "10 km", "levain", "plongée"):
            self.assertNotIn(motif, textes)

    def test_contrat_json_et_second_controle_preserves(self):
        for compact in (False, True):
            schema = raisonnement._schema_interpretation([], compact)
            self.assertEqual(
                schema["required"],
                ["reponse", "propositions", "rythme", "minutes", "preuve"])
        self.assertLess(len(raisonnement.CONSIGNE_PORTEE), 900)
        self.assertTrue(callable(raisonnement._controler_rythme))


class InitiativeGardeTest(unittest.TestCase):
    """Le garde-fou local écarte les initiatives creuses ou parasites."""

    def setUp(self):
        self._env = mock.patch.dict(
            os.environ, {"KIARA_COMPAGNON_MODE": raisonnement.MODE_COMPACT})
        self._env.start()
        self.addCleanup(self._env.stop)

    def _fiche(self, ident="f1"):
        return {
            "id": ident,
            "type": "objectif",
            "titre": "Dossier en cours",
            "contenu": "Terminer le dossier.",
            "etapes": ["Relire les pièces", "Envoyer le dossier"],
            "echeance": "2027-01-05T09:00",
            "etat": "actif",
        }

    def _appeler(self, question, ident="f1", historique=None):
        reponse = {"id": ident, "question": question}
        with mock.patch.object(
                raisonnement, "_demander",
                return_value=json.dumps(reponse, ensure_ascii=False)) as appel:
            resultat = raisonnement.initiative(
                [self._fiche()], list(historique or []), MOMENT)
        self.assertEqual(appel.call_count, 1)
        return resultat

    def test_question_unique_et_utile_retenue(self):
        resultat = self._appeler("Où en est le dossier ?")
        self.assertEqual(resultat, {"id": "f1", "question": "Où en est le dossier ?"})

    def test_date_iso_dans_la_question_n_est_pas_un_identifiant(self):
        question = "Où en est le dossier au 2027-01-05 ?"
        self.assertEqual(self._appeler(question)["id"], "f1")

    def test_repetition_stricte_d_une_question_recente_ecartee(self):
        # Le rôle réellement transmis est « assistant » ; l'ancien « compagnon »
        # reste reconnu pour un historique déjà enregistré.
        for role in ("assistant", "compagnon"):
            historique = [{"role": role, "texte": "Où en est le dossier ?"}]
            self.assertEqual(
                self._appeler("Où en est le dossier ?", historique=historique),
                {"id": "", "question": ""})

    def test_question_utilisateur_n_est_pas_une_repetition(self):
        historique = [{"role": "user", "texte": "Où en est le dossier ?"}]
        self.assertEqual(
            self._appeler("Où en est le dossier ?", historique=historique)["id"],
            "f1")

    def test_clause_redoublee_ecartee(self):
        self.assertEqual(
            self._appeler("Où en est le dossier, où en est le dossier ?"),
            {"id": "", "question": ""})

    def test_multiquestion_ecartee(self):
        for question in ("Où en est le dossier ? As-tu relu les pièces ?",
                         "Où en est le dossier ? Et ensuite ?"):
            self.assertEqual(
                self._appeler(question), {"id": "", "question": ""})

    def test_absence_de_question_ecartee(self):
        for question in ("Où en est le dossier", "Le dossier avance."):
            self.assertEqual(
                self._appeler(question), {"id": "", "question": ""})

    def test_identifiant_technique_ecarte(self):
        for question in ("Où en est le dossier a1b2c3d4 ?",
                         "Où en est le dossier dossier_2027 ?",
                         "Où en est le dossier f1 ?"):
            self.assertEqual(
                self._appeler(question), {"id": "", "question": ""})

    def test_metadonnee_interne_ecartee(self):
        for question in ('Quel est le champ preuve ?',
                         "Où est la clé « contenu » ?",
                         "Que dit le suivi personnel — priorité depuis ?"):
            self.assertEqual(
                self._appeler(question), {"id": "", "question": ""})

    def test_langage_courant_retenu(self):
        # Phrases françaises, années, montants et simples mots métier restent
        # des questions recevables : aucun n'est un identifiant ni une clé.
        for question in ("As-tu relu les pièces ?",
                         "Peux-tu me confirmer le rendez-vous ?",
                         "Le rendez-vous de 2027 est-il confirmé ?",
                         "Quelle cible reste à traiter ?",
                         "Le budget de 1 500 € tient-il ?",
                         "As-tu vérifié le contenu du dossier ?",
                         "Quelle preuve reste à réunir ?"):
            self.assertEqual(self._appeler(question)["id"], "f1")

    def test_question_trop_longue_ecartee(self):
        question = ("Peux-tu me dire où en est le dossier et ce qu'il reste à "
                    "faire avant l'échéance prévue, en détaillant les étapes "
                    "restantes et les pièces à relire avant l'envoi final ?")
        self.assertGreater(len(question), raisonnement.QUESTION_BREVE_MAX)
        self.assertLessEqual(len(question), raisonnement.QUESTION_MAX)
        self.assertEqual(self._appeler(question), {"id": "", "question": ""})

    def test_fiche_inconnue_leve_toujours(self):
        with mock.patch.object(
                raisonnement, "_demander",
                return_value=json.dumps(
                    {"id": "inconnue", "question": "Où en est le dossier ?"})):
            with self.assertRaises(RuntimeError):
                raisonnement.initiative([self._fiche()], [], MOMENT)


class PorteeTest(unittest.TestCase):
    """Le second contrôle de portée reste branché sur chaque calme validé."""

    def test_portee_ciblee_retire_le_calme_et_invite_a_classer(self):
        with mock.patch.object(
                raisonnement, "_portee", return_value=("ciblee", "", "")):
            signal, reponse, propositions = raisonnement._controler_rythme(
                {"rythme": "calme", "minutes": 0}, "laisse-moi tranquille",
                "Laisse-moi tranquille.", "D'accord.", [{"preuve": "autre"}],
                MOMENT)
        self.assertEqual(signal, {})
        self.assertEqual(reponse, raisonnement.INVITATION_CLASSER)
        self.assertEqual(propositions, [{"preuve": "autre"}])


if __name__ == "__main__":
    unittest.main()
