"""Tests unitaires des arbitrages de priorité, hors réseau et sans service.

Les helpers de ``raisonnement`` sont éprouvés directement : aucun appel au
modèle local n'est effectué. Les contenus longs, les changements successifs et
les doublons vérifient que le suffixe daté est unique et régénéré en place.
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

MARQUEUR = raisonnement.MARQUEUR_SUIVI
BUT_LONG = " ".join(["Conserver le dossier complet."] * 30)
JOUR_1 = datetime(2026, 12, 21, 9, 0)
JOUR_2 = datetime(2026, 12, 23, 9, 0)
JOUR_3 = datetime(2026, 12, 27, 9, 0)
MESSAGE = "Je passe ce dossier en priorité dès maintenant."
PREUVE = "en priorité dès maintenant"


def _fiche(maintenant=None):
    """Fiche cible telle que la produit ``_fiches``, avec un statut existant."""
    contenu = BUT_LONG
    if maintenant is not None:
        contenu = raisonnement._contenu_arbitrage(
            contenu, "attente", maintenant)
    propres, ids = raisonnement._fiches([{
        "id": "f1",
        "type": "objectif",
        "titre": "Boucler le dossier",
        "contenu": contenu,
        "etapes": ["Relire les pièces", "Envoyer le dossier"],
        "echeance": "2027-01-05T09:00",
        "etat": "actif",
        "revision": 3,
    }])
    return propres[0], ids, {fiche["id"]: fiche for fiche in propres}


class ContenuArbitrageTest(unittest.TestCase):
    def setUp(self):
        # Aucun test ne doit joindre le modèle local.
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    def test_changements_successifs_sur_contenu_long(self):
        contenu = raisonnement._contenu_arbitrage(
            BUT_LONG, "priorite", JOUR_1)
        contenu = raisonnement._contenu_arbitrage(contenu, "attente", JOUR_2)
        contenu = raisonnement._contenu_arbitrage(contenu, "reprise", JOUR_3)

        self.assertEqual(contenu.count(MARQUEUR), 1)
        self.assertNotIn("Priorité depuis", contenu)
        self.assertNotIn("En attente depuis", contenu)
        self.assertEqual(
            contenu,
            BUT_LONG + " " + MARQUEUR
            + "Reprise prioritaire depuis le 27 décembre 2026.")
        self.assertLessEqual(len(BUT_LONG), raisonnement.CONTENU_MAX)

    def test_doublon_ne_repete_pas_le_suffixe(self):
        une_fois = raisonnement._contenu_arbitrage(
            BUT_LONG, "priorite", JOUR_1)
        deux_fois = raisonnement._contenu_arbitrage(
            une_fois, "priorite", JOUR_1)
        self.assertEqual(une_fois, deux_fois)
        self.assertEqual(deux_fois.count(MARQUEUR), 1)

    def test_texte_libre_ressemblant_au_statut_conserve(self):
        libre = BUT_LONG + " En attente depuis le 1 janvier 2020."
        contenu = raisonnement._contenu_arbitrage(libre, "normal", JOUR_1)
        self.assertIn("En attente depuis le 1 janvier 2020.", contenu)
        self.assertEqual(contenu.count(MARQUEUR), 1)
        self.assertTrue(contenu.endswith(
            MARQUEUR + "Priorité normale depuis le 21 décembre 2026."))

    def test_suffixe_sans_texte_libre(self):
        contenu = raisonnement._contenu_arbitrage("", "priorite", JOUR_1)
        self.assertEqual(
            contenu, MARQUEUR + "Priorité depuis le 21 décembre 2026.")

    def test_fiches_preserve_900_et_suffixe(self):
        long = "a" * 1200
        suffixe = MARQUEUR + "Priorité depuis le 21 décembre 2026."
        propres, _ = raisonnement._fiches([{
            "id": "f1", "titre": "Long", "contenu": long + " " + suffixe,
        }])
        contenu = propres[0]["contenu"]
        self.assertTrue(contenu.endswith(suffixe))
        self.assertEqual(
            contenu, "a" * raisonnement.CONTENU_MAX + " " + suffixe)


class PropositionArbitrageTest(unittest.TestCase):
    def setUp(self):
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    def test_copie_de_la_cible_et_etapes_preservees(self):
        fiche, ids, cibles = _fiche(JOUR_2)
        proposition = raisonnement._proposition_arbitrage(
            "reprise", "f1", ids, cibles, JOUR_3, PREUVE)

        self.assertIsNotNone(proposition)
        self.assertEqual(proposition["type"], "objectif")
        self.assertEqual(proposition["titre"], "Boucler le dossier")
        self.assertEqual(
            proposition["etapes"], ["Relire les pièces", "Envoyer le dossier"])
        self.assertEqual(proposition["echeance"], "2027-01-05T09:00")
        self.assertEqual(proposition["cible"], "f1")
        self.assertEqual(proposition["preuve"], PREUVE)
        self.assertEqual(proposition["attribution"], "utilisateur")
        self.assertEqual(
            proposition["contenu"],
            BUT_LONG + " " + MARQUEUR
            + "Reprise prioritaire depuis le 27 décembre 2026.")
        self.assertNotIn("En attente depuis", proposition["contenu"])
        self.assertEqual(fiche["contenu"].count(MARQUEUR), 1)

    def test_champs_parasites_ignores(self):
        _, ids, cibles = _fiche(JOUR_2)
        brute = {
            "type": "methode",
            "titre": "Titre inventé",
            "contenu": "Contenu inventé",
            "etapes": ["Étape inventée"],
            "echeance": "2027-02-01T10:00",
            "cible": "f1",
            "arbitrage": "priorite",
            "preuve": PREUVE,
            "attribution": "utilisateur",
        }
        proposition = raisonnement._proposition(
            brute, ids, MESSAGE, cibles, JOUR_3, compact=True)

        self.assertIsNotNone(proposition)
        self.assertEqual(proposition["titre"], "Boucler le dossier")
        self.assertEqual(
            proposition["etapes"], ["Relire les pièces", "Envoyer le dossier"])
        self.assertEqual(proposition["echeance"], "2027-01-05T09:00")
        self.assertEqual(
            proposition["contenu"],
            BUT_LONG + " " + MARQUEUR
            + "Priorité depuis le 27 décembre 2026.")
        self.assertNotIn("En attente depuis", proposition["contenu"])

    def test_cible_inconnue_refusee(self):
        _, ids, cibles = _fiche()
        self.assertIsNone(raisonnement._proposition_arbitrage(
            "priorite", "inconnue", ids, cibles, JOUR_1, PREUVE))
        brute = {
            "type": "", "titre": "", "contenu": "", "etapes": [],
            "echeance": "", "cible": "inconnue", "arbitrage": "priorite",
            "preuve": PREUVE, "attribution": "utilisateur",
        }
        self.assertIsNone(raisonnement._proposition(
            brute, ids, MESSAGE, cibles, JOUR_1, compact=True))

    def test_cible_absente_refusee(self):
        _, ids, cibles = _fiche()
        brute = {
            "type": "", "titre": "", "contenu": "", "etapes": [],
            "echeance": "", "cible": "", "arbitrage": "attente",
            "preuve": PREUVE, "attribution": "utilisateur",
        }
        self.assertIsNone(raisonnement._proposition(
            brute, ids, MESSAGE, cibles, JOUR_1, compact=True))

    def test_preuve_absente_ou_etrangere_refusee(self):
        _, ids, cibles = _fiche()
        for preuve in ("", "extrait absent du message"):
            brute = {
                "type": "", "titre": "", "contenu": "", "etapes": [],
                "echeance": "", "cible": "f1", "arbitrage": "priorite",
                "preuve": preuve, "attribution": "utilisateur",
            }
            self.assertIsNone(raisonnement._proposition(
                brute, ids, MESSAGE, cibles, JOUR_1, compact=True))

    def test_revision_classique_inchangee(self):
        _, ids, cibles = _fiche()
        brute = {
            "type": "methode",
            "titre": "Relancer le dossier",
            "contenu": "Relire puis envoyer.",
            "etapes": ["Relire", "Envoyer"],
            "echeance": "2027-01-10T08:00",
            "cible": "f1",
            "arbitrage": "",
            "preuve": PREUVE,
            "attribution": "utilisateur",
        }
        proposition = raisonnement._proposition(
            brute, ids, MESSAGE, cibles, JOUR_1, compact=True)

        self.assertEqual(proposition["titre"], "Relancer le dossier")
        self.assertEqual(proposition["contenu"], "Relire puis envoyer.")
        self.assertNotIn(MARQUEUR, proposition["contenu"])
        self.assertEqual(proposition["echeance"], "2027-01-10T08:00")
        self.assertEqual(proposition["etapes"], ["Relire", "Envoyer"])

    def test_revision_classique_sans_arbitrage_reste_hors_compact(self):
        brute = {
            "type": "autre",
            "titre": "Préférence",
            "contenu": "Travailler le matin.",
            "etapes": [],
            "echeance": "",
            "cible": "",
            "preuve": PREUVE,
            "attribution": "utilisateur",
        }
        proposition = raisonnement._proposition(
            brute, set(), MESSAGE, None, JOUR_1, compact=False)

        self.assertEqual(proposition["titre"], "Préférence")
        self.assertEqual(proposition["contenu"], "Travailler le matin.")


class InitiativePauseTest(unittest.TestCase):
    """Une fiche en pause est rappelée par interpreter, jamais relancée."""

    def setUp(self):
        # Variante compacte : seule elle porte les lignes de suivi datées.
        self._env = mock.patch.dict(
            os.environ, {"KIARA_COMPAGNON_MODE": raisonnement.MODE_COMPACT})
        self._env.start()
        self.addCleanup(self._env.stop)

    def _brute(self, ident, contenu, echeance=""):
        return {
            "id": ident,
            "type": "objectif",
            "titre": "Dossier " + ident,
            "contenu": contenu,
            "etapes": ["Relire les pièces", "Envoyer le dossier"],
            "echeance": echeance,
            "etat": "actif",
            "revision": 1,
        }

    def _en_attente(self):
        return raisonnement._contenu_arbitrage(BUT_LONG, "attente", JOUR_1)

    def _appeler(self, fiches, reponse):
        appels = []

        def demander(consigne, contenu, schema, nom):
            appels.append({"contenu": contenu, "schema": schema, "nom": nom})
            return json.dumps(reponse, ensure_ascii=False)

        with mock.patch.object(raisonnement, "_demander", side_effect=demander):
            resultat = raisonnement.initiative(fiches, [], JOUR_1)
        return resultat, appels

    def test_pause_unique_sans_appel(self):
        fiches = [self._brute("f1", self._en_attente())]
        with mock.patch.object(
                raisonnement, "_demander",
                side_effect=AssertionError("appel interdit pour une pause")):
            resultat = raisonnement.initiative(fiches, [], JOUR_1)
        self.assertEqual(resultat, {"id": "", "question": ""})

    def test_choix_mixte_exclut_la_pause(self):
        fiches = [
            self._brute("f1", self._en_attente()),
            self._brute("f2", BUT_LONG, "2027-01-05T09:00"),
        ]
        resultat, appels = self._appeler(
            fiches, {"id": "f2", "question": "Où en est le dossier ?"})

        self.assertEqual(resultat["id"], "f2")
        self.assertEqual(len(appels), 1)
        contenu = appels[0]["contenu"]
        self.assertIn("f2", contenu)
        self.assertNotIn("f1", contenu)
        self.assertEqual(appels[0]["schema"]["properties"]["id"]["enum"],
                         ["", "f2"])

    def test_choix_mixte_rejette_la_fuite_d_identifiant(self):
        fiches = [
            self._brute("f1", self._en_attente()),
            self._brute("f2", BUT_LONG, "2027-01-05T09:00"),
        ]
        resultat, appels = self._appeler(
            fiches, {"id": "f2", "question": "Où en est le dossier f2 ?"})

        self.assertEqual(resultat, {"id": "", "question": ""})
        self.assertEqual(len(appels), 1)

    def test_reprise_reeligible(self):
        contenu = raisonnement._contenu_arbitrage(
            self._en_attente(), "reprise", JOUR_2)
        fiches = [self._brute("f1", contenu)]
        resultat, appels = self._appeler(
            fiches, {"id": "f1", "question": "Où en est le dossier ?"})

        self.assertEqual(resultat["id"], "f1")
        self.assertEqual(len(appels), 1)
        self.assertIn("f1", appels[0]["contenu"])

    def test_texte_libre_ressemblant_a_la_pause_reste_eligible(self):
        contenu = BUT_LONG + " En attente depuis le 1 janvier 2020."
        fiches = [self._brute("f1", contenu)]
        resultat, appels = self._appeler(
            fiches, {"id": "f1", "question": "Où en est le dossier ?"})

        self.assertEqual(resultat["id"], "f1")
        self.assertEqual(len(appels), 1)

    def test_interpreter_garde_la_pause_pour_le_rappel(self):
        fiches = [self._brute("f1", self._en_attente())]
        with mock.patch.object(
                raisonnement, "_demander",
                return_value=json.dumps(
                    {"reponse": "Cette fiche est en pause.",
                     "propositions": []})) as demander:
            raisonnement.interpreter("Où en est le dossier ?", fiches, [], JOUR_1)

        self.assertEqual(demander.call_count, 1)
        self.assertIn("f1", demander.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
