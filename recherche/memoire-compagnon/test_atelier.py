"""Tests rapides de l'Atelier, sans modèle ni index vectoriel.

Le raisonnement et le stockage natif sont simulés ; la base SQLite de l'Atelier
est réelle et temporaire, sous ``D:/temp/kiara-compagnon-lab``. Aucun service
n'est lancé, aucune donnée réelle n'est lue ni écrite.
"""

from __future__ import annotations

import contextlib
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import raisonnement  # noqa: E402
from atelier import Atelier  # noqa: E402

LAB = Path("D:/temp/kiara-compagnon-lab")


class _Espace:
    """Workspace minimal : une base SQLite réelle dans le banc."""

    def __init__(self, racine):
        self.racine = Path(racine)
        self.racine.mkdir(parents=True, exist_ok=True)
        self.fichier = self.racine / "atelier.sqlite3"

    @contextlib.contextmanager
    def db(self):
        connexion = sqlite3.connect(str(self.fichier), timeout=10)
        connexion.row_factory = sqlite3.Row
        try:
            yield connexion
            connexion.commit()
        except Exception:
            connexion.rollback()
            raise
        finally:
            connexion.close()


class _Stockage:
    """Stockage natif simulé, adossé au workspace SQLite réel."""

    def __init__(self, racine):
        self.workspace = _Espace(Path(racine) / "home")
        self.ecrire = mock.Mock()
        self.oublier = mock.Mock()
        self.chercher = mock.Mock(return_value=[])


class BaseAtelier(unittest.TestCase):
    def setUp(self):
        LAB.mkdir(parents=True, exist_ok=True)
        self.racine = Path(tempfile.mkdtemp(
            prefix="atelier-tests-", dir=str(LAB)))
        self.stockage = _Stockage(self.racine)
        self.atelier = Atelier(self.stockage, "demo")
        self.moment = datetime(2026, 12, 21, 9, 0)
        # Aucun test ne doit joindre le modèle local : un oubli de simulation
        # échoue net au lieu d'appeler le réseau.
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    def tearDown(self):
        shutil.rmtree(self.racine, ignore_errors=True)

    def _parler(self, texte, propositions=(), reponse="D'accord.",
                moment=None, atelier=None):
        sortie = {"reponse": reponse, "propositions": list(propositions)}
        instance = atelier or self.atelier
        with mock.patch.object(raisonnement, "interpreter", return_value=sortie):
            return instance.agir("parler", {"texte": texte},
                                 moment or self.moment)

    @staticmethod
    def _proposition(titre, contenu="Faire le point.", etapes=(),
                     echeance="", cible=""):
        return {"type": "methode", "titre": titre, "contenu": contenu,
                "etapes": list(etapes), "echeance": echeance, "cible": cible}

    def _seule(self, etat, genre):
        fiches = [f for f in etat["fiches"] if f["etat"] == genre]
        self.assertEqual(len(fiches), 1, etat["fiches"])
        return fiches[0]

    def _activer(self, proposition, moment=None):
        moment = moment or self.moment
        etat = self._parler(proposition["titre"], [proposition], moment=moment)
        fiche = self._seule(etat, "proposition")
        etat = self.atelier.agir(
            "valider", {"id": fiche["id"], "revision": fiche["revision"]},
            moment)
        self.assertNotIn("erreur", etat)
        actives = [f for f in etat["fiches"] if f["etat"] == "actif"]
        return next(f for f in actives if f["id"] == fiche["id"])

    def _tick(self, moment, question="Où en est ce point ?",
              atelier=None, choisir=None):
        instance = atelier or self.atelier

        def repondre(fiches, historique, maintenant):
            if choisir is not None:
                return choisir(fiches, historique, maintenant)
            if not fiches:
                return {"id": "", "question": ""}
            return {"id": fiches[0]["id"], "question": question}

        with mock.patch.object(raisonnement, "initiative",
                               side_effect=repondre) as initiative:
            resultat = instance.tick(moment)
        return resultat, initiative


class AtelierTest(BaseAtelier):
    def test_methode_limitee_a_seize_etapes(self):
        etapes = ["Étape %d" % nombre for nombre in range(1, 19)]
        etat = self._parler(
            "Ma méthode.", [self._proposition("Méthode", etapes=etapes)])
        fiche = self._seule(etat, "proposition")
        self.assertEqual(len(fiche["etapes"]), 16)
        self.assertEqual(fiche["etapes"][0], "Étape 1")
        self.assertEqual(fiche["etapes"][-1], "Étape 16")
        etat = self.atelier.agir(
            "valider", {"id": fiche["id"], "revision": 0}, self.moment)
        self.assertNotIn("erreur", etat)
        texte = self.stockage.ecrire.call_args[0][2]
        self.assertIn("16. Étape 16", texte)
        self.assertNotIn("17.", texte)

    def test_report_identique_apres_redemarrage(self):
        fiche = self._activer(self._proposition("Bilan"))
        self._parler("Bonjour.", [], reponse="Salut.")
        question = "Avez-vous fait le bilan ?"
        _, initiative = self._tick(self.moment, question)
        initiative.assert_called_once()
        etat = self.atelier.etat()
        self.assertEqual(etat["question"], question)
        self.assertEqual(etat["source"], fiche["id"])
        textes = [m["texte"] for m in etat["messages"]]
        self.assertEqual(
            textes, ["Bilan", "D'accord.", "Bonjour.", "Salut.", question])
        nombre = len(textes)
        self.assertEqual(nombre, 5)
        self.assertEqual(textes.count(question), 1)

        etat = self.atelier.agir(
            "plus_tard", {}, self.moment + timedelta(minutes=1))
        self.assertNotIn("erreur", etat)
        self.assertEqual(etat["question"], "")

        relance = Atelier(self.stockage, "demo")
        resultat, initiative = self._tick(
            self.moment + timedelta(minutes=30), atelier=relance)
        self.assertIsNone(resultat)
        initiative.assert_not_called()
        self.assertEqual(relance.etat()["question"], "")

        resultat, initiative = self._tick(
            self.moment + timedelta(hours=2), atelier=relance)
        self.assertIsNone(resultat)
        initiative.assert_not_called()
        etat = relance.etat()
        self.assertEqual(etat["question"], question)
        self.assertEqual(etat["source"], fiche["id"])
        textes = [m["texte"] for m in etat["messages"]]
        self.assertEqual(len(textes), nombre)
        self.assertEqual(textes.count(question), 1)

    def test_classer_persistant_et_seconde_source(self):
        premiere = self._activer(self._proposition("Bilan"))
        seconde = self._activer(
            self._proposition("Réunion", contenu="Préparer la réunion."))
        _, initiative = self._tick(
            self.moment, "Bilan fait ?",
            choisir=lambda fiches, historique, maintenant: {
                "id": premiere["id"], "question": "Bilan fait ?"})
        initiative.assert_called_once()
        etat = self.atelier.agir("classer", {}, self.moment)
        self.assertNotIn("erreur", etat)
        self.assertEqual(etat["question"], "")

        relance = Atelier(self.stockage, "demo")
        _, initiative = self._tick(
            self.moment + timedelta(hours=2), atelier=relance)
        initiative.assert_called_once()
        candidats = initiative.call_args[0][0]
        self.assertEqual([f["id"] for f in candidats], [seconde["id"]])
        etat = relance.etat()
        self.assertEqual(etat["source"], seconde["id"])
        self.assertNotEqual(etat["question"], "Bilan fait ?")
        self.assertTrue(etat["question"])

    def test_refus_coupe_historique_en_gardant_dialogue(self):
        self._parler("Premier échange.", [], reponse="Noté.")
        etat = self._parler(
            "Nouvelle règle.", [self._proposition("Règle")])
        fiche = self._seule(etat, "proposition")
        etat = self.atelier.agir(
            "refuser", {"id": fiche["id"], "revision": 0}, self.moment)
        self.assertNotIn("erreur", etat)
        self.assertEqual(len(etat["messages"]), 4)
        self.assertEqual(self.atelier._historique(), [])

        self._parler("Suite.", [], reponse="Entendu.")
        self.assertEqual(
            [m["texte"] for m in self.atelier._historique()],
            ["Suite.", "Entendu."])

    def test_oubli_coupe_historique_en_gardant_dialogue(self):
        fiche = self._activer(self._proposition("Bilan"))
        self._parler("Question.", [], reponse="Réponse.")
        avant = len(self.atelier.etat()["messages"])
        etat = self.atelier.agir(
            "oublier", {"id": fiche["id"], "revision": fiche["revision"]},
            self.moment)
        self.assertNotIn("erreur", etat)
        self.assertEqual(len(etat["messages"]), avant)
        self.assertEqual(etat["fiches"], [])
        self.assertEqual(self.atelier._historique(), [])

    def test_revision_coupe_historique_en_gardant_dialogue(self):
        fiche = self._activer(
            self._proposition("Bilan", contenu="Faire le bilan"))
        revision = self._proposition(
            "Bilan", contenu="Faire le bilan", echeance="2026-12-24T09:00",
            cible=fiche["id"])
        etat = self._parler("Désormais le 24.", [revision])
        proposition = self._seule(etat, "proposition")
        avant = len(etat["messages"])
        etat = self.atelier.agir(
            "valider",
            {"id": proposition["id"], "revision": proposition["revision"]},
            self.moment)
        self.assertNotIn("erreur", etat)
        self.assertEqual(len(etat["messages"]), avant)
        self.assertEqual(self.atelier._historique(), [])

    def test_revision_echeance_seule(self):
        fiche = self._activer(self._proposition(
            "Bilan", contenu="Faire le bilan", etapes=["Lire", "Noter"]))
        revision = self._proposition(
            "Bilan", contenu="Faire le bilan", etapes=["Lire", "Noter"],
            echeance="2026-12-24T09:00", cible=fiche["id"])
        etat = self._parler("Désormais à 9 h.", [revision])
        proposition = self._seule(etat, "proposition")
        self.assertEqual(proposition["revision"], fiche["revision"])

        etat = self.atelier.agir(
            "valider",
            {"id": proposition["id"], "revision": proposition["revision"]},
            self.moment)
        self.assertNotIn("erreur", etat)
        actives = [f for f in etat["fiches"] if f["etat"] == "actif"]
        self.assertEqual(len(actives), 1)
        fusion = actives[0]
        self.assertEqual(fusion["id"], fiche["id"])
        self.assertEqual(fusion["revision"], fiche["revision"] + 1)
        self.assertEqual(fusion["titre"], "Bilan")
        self.assertEqual(fusion["contenu"], "Faire le bilan")
        self.assertEqual(fusion["etapes"], ["Lire", "Noter"])
        self.assertEqual(fusion["echeance"], "2026-12-24T09:00")

    def test_panne_en_repondant_sans_perte_ni_doublon(self):
        self._parler("Bonjour.", [], reponse="Salut.")
        avant = self.atelier.etat()["messages"]
        with mock.patch.object(
                raisonnement, "interpreter",
                side_effect=RuntimeError("modèle local injoignable")):
            resultat = self.atelier.agir(
                "parler", {"texte": "Deuxième."}, self.moment)
        self.assertIn("erreur", resultat)
        self.assertEqual(self.atelier.etat()["messages"], avant)

        etat = self._parler("Deuxième.", [], reponse="Bien reçu.")
        textes = [m["texte"] for m in etat["messages"]]
        self.assertEqual(
            textes, ["Bonjour.", "Salut.", "Deuxième.", "Bien reçu."])
        self.assertEqual(textes.count("Deuxième."), 1)

    def test_panne_native_rejouee_une_fois(self):
        etat = self._parler("Règle.", [self._proposition("Bilan")])
        fiche = self._seule(etat, "proposition")
        self.stockage.ecrire.side_effect = RuntimeError("stockage indisponible")
        resultat = self.atelier.agir(
            "valider", {"id": fiche["id"], "revision": 0}, self.moment)
        self.assertIn("erreur", resultat)
        self.assertEqual(self._seule(self.atelier.etat(), "actif")["id"],
                         fiche["id"])

        self.stockage.ecrire.side_effect = None
        self.stockage.ecrire.reset_mock()
        relance = Atelier(self.stockage, "demo")
        self.assertEqual(self.stockage.ecrire.call_count, 1)
        self.assertEqual(len(relance.etat()["messages"]), 2)

    def test_question_purgee_apres_terminaison(self):
        fiche = self._activer(self._proposition("Bilan"))
        self._tick(self.moment, "Bilan fait ?")
        self.assertEqual(self.atelier.etat()["question"], "Bilan fait ?")
        etat = self.atelier.agir(
            "terminer", {"id": fiche["id"], "revision": fiche["revision"]},
            self.moment)
        self.assertNotIn("erreur", etat)
        self.assertEqual(etat["question"], "")
        self.assertEqual(etat["source"], "")

    def test_question_orpheline_purgee_au_redemarrage(self):
        self._activer(self._proposition("Bilan"))
        self._tick(self.moment, "Bilan fait ?")
        with self.stockage.workspace.db() as db:
            db.execute(
                "UPDATE atelier_etat SET source='fdisparu' WHERE owner=?",
                ("demo",))
        relance = Atelier(self.stockage, "demo")
        self.assertEqual(relance.etat()["question"], "")

    def test_nuit_et_pause(self):
        self._activer(self._proposition("Bilan"))
        _, initiative = self._tick(datetime(2026, 12, 21, 23, 30))
        initiative.assert_not_called()

        self.atelier.agir("pause", {"pause": True}, self.moment)
        _, initiative = self._tick(self.moment + timedelta(minutes=5))
        initiative.assert_not_called()
        self.assertEqual(self.atelier.etat()["question"], "")

        self.atelier.agir(
            "pause", {"pause": False}, self.moment + timedelta(minutes=6))
        self._tick(self.moment + timedelta(minutes=7), "Où en est le bilan ?")
        self.assertEqual(self.atelier.etat()["question"],
                         "Où en est le bilan ?")

    def test_cloisonnement_des_proprietaires(self):
        beta = Atelier(self.stockage, "beta")
        fiche = self._activer(self._proposition("Bilan"))
        self.assertEqual(beta.etat()["fiches"], [])
        self.assertEqual(beta.etat()["messages"], [])
        resultat = beta.agir(
            "valider", {"id": fiche["id"], "revision": 1}, self.moment)
        self.assertIn("erreur", resultat)
        _, initiative = self._tick(self.moment, atelier=beta)
        initiative.assert_not_called()


if __name__ == "__main__":
    unittest.main()
