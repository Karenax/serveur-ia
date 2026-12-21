"""Tests rapides de réactivité du Bureau, hors réseau et sans service.

Le raisonnement et le stockage natif sont simulés ; la base SQLite de l'Atelier
est réelle et temporaire, sous ``D:/temp/kiara-compagnon-lab``. Aucun service
n'est lancé, aucune donnée réelle n'est lue ni écrite. L'horloge et l'instant
sont injectés pour vérifier les temporisations sans attendre.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import raisonnement  # noqa: E402
from atelier import Atelier  # noqa: E402
from bureau import (  # noqa: E402
    REPOS_ACTION, REPOS_ERREUR, REPOS_SILENCE, Bureau, Gestionnaire, Serveur,
)
import bureau as module_bureau  # noqa: E402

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


class _Horloge:
    """Horloge monotone factice, avancée à la demande par les tests."""

    def __init__(self, valeur=0.0):
        self.valeur = valeur

    def __call__(self):
        return self.valeur

    def avancer(self, secondes):
        self.valeur += secondes


class ReactiviteTest(unittest.TestCase):
    def setUp(self):
        LAB.mkdir(parents=True, exist_ok=True)
        self.racine = Path(tempfile.mkdtemp(
            prefix="reactivite-tests-", dir=str(LAB)))
        self.stockage = _Stockage(self.racine)
        self.atelier = Atelier(self.stockage, "demo")
        self.moment = datetime(2026, 12, 21, 9, 0)
        self.horloge = _Horloge()
        self.bureau = Bureau(self.stockage, self.atelier, horloge=self.horloge)
        # Aucun test ne doit joindre le modèle local : un oubli de simulation
        # échoue net au lieu d'appeler le réseau.
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    def tearDown(self):
        shutil.rmtree(self.racine, ignore_errors=True)

    def _activer(self):
        """Une fiche active, par le chemin normal des actions du Bureau."""
        sortie = {"reponse": "D'accord.", "propositions": [{
            "type": "methode", "titre": "Bilan", "contenu": "Faire le point.",
            "etapes": [], "echeance": "", "cible": ""}]}
        with mock.patch.object(raisonnement, "interpreter", return_value=sortie):
            etat = self.bureau.agir("parler", {"texte": "Bilan"}, self.moment)
        fiche = etat["fiches"][0]
        etat = self.bureau.agir(
            "valider", {"id": fiche["id"], "revision": fiche["revision"]},
            self.moment)
        self.assertNotIn("erreur", etat)
        return next(f for f in etat["fiches"] if f["etat"] == "actif")

    def _lancer_cycle(self, fiche, demarre, libere):
        """Cycle de fond dont l'appel au modèle attend ``libere``."""
        def initiative(fiches, historique, maintenant):
            demarre.set()
            libere.wait(5.0)
            return {"id": fiche["id"], "question": "Où en est le bilan ?"}

        self._patch_initiative = mock.patch.object(
            raisonnement, "initiative", side_effect=initiative)
        self._patch_initiative.start()
        self.addCleanup(self._patch_initiative.stop)
        fil = threading.Thread(
            target=self.bureau._cycle, args=(self.moment,), daemon=True)
        fil.start()
        self.assertTrue(demarre.wait(5.0), "le modèle n'a pas démarré")
        return fil

    def _serveur_ephemere(self):
        """Serveur loopback sur un port éphémère, pour un vrai GET de test."""
        serveur = Serveur(("127.0.0.1", 0), self.bureau)
        port = serveur.server_address[1]
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        # Le contrôle d'en-tête du service n'accepte que son adresse fixe :
        # on l'ouvre au port éphémère du test, jamais à une autre machine.
        hote = "127.0.0.1:%d" % port
        entetes = mock.patch.object(
            module_bureau, "HOTES", {hote, "localhost:%d" % port})
        entetes.start()
        self.addCleanup(entetes.stop)
        journal = mock.patch.object(
            Gestionnaire, "log_message", return_value=None)
        journal.start()
        self.addCleanup(journal.stop)
        threading.Thread(
            target=serveur.serve_forever,
            kwargs={"poll_interval": 0.05}, daemon=True).start()
        return port

    def test_lecture_et_pause_pendant_le_modele(self):
        fiche = self._activer_fiche()
        self.horloge.avancer(REPOS_ACTION)  # le repos d'action est écoulé
        demarre, libere = threading.Event(), threading.Event()
        fil = self._lancer_cycle(fiche, demarre, libere)

        debut = time.monotonic()
        instantane = self.bureau.etat()
        resultat = self.bureau.agir("pause", {"pause": True}, self.moment)
        duree = time.monotonic() - debut
        libere.set()
        fil.join(5.0)

        self.assertFalse(fil.is_alive(), "le cycle de fond ne s'est pas terminé")
        self.assertLess(duree, 3.0, "l'action a attendu la fin du modèle")
        self.assertFalse(instantane["pause"], "instantané non cohérent")
        self.assertNotIn("erreur", resultat)
        self.assertTrue(resultat["pause"])

    def test_pause_puis_reprise_pendant_le_modele(self):
        """Pause puis reprise : l'état final est identique, l'appel est périmé."""
        fiche = self._activer_fiche()
        self.horloge.avancer(REPOS_ACTION)
        demarre, libere = threading.Event(), threading.Event()
        fil = self._lancer_cycle(fiche, demarre, libere)

        etat = self.bureau.agir("pause", {"pause": True}, self.moment)
        self.assertNotIn("erreur", etat)
        self.assertTrue(etat["pause"])
        etat = self.bureau.agir("pause", {"pause": False}, self.moment)
        self.assertNotIn("erreur", etat)
        self.assertFalse(etat["pause"])

        libere.set()
        fil.join(5.0)

        self.assertFalse(fil.is_alive(), "le cycle de fond ne s'est pas terminé")
        etat = self.bureau.etat()
        self.assertFalse(etat["pause"])
        self.assertEqual(etat["question"], "")
        textes = [message["texte"] for message in etat["messages"]]
        self.assertNotIn("Où en est le bilan ?", textes)

    def test_etat_repond_pendant_une_generation_bloquee(self):
        """GET /etat pendant un parler bloqué : réponse immédiate, en ms."""
        self._activer_fiche()
        port = self._serveur_ephemere()
        demarre, libere = threading.Event(), threading.Event()

        def interpreter(texte, fiches, historique, maintenant):
            demarre.set()
            libere.wait(5.0)
            return {"reponse": "Plus tard.", "propositions": []}

        with mock.patch.object(
                raisonnement, "interpreter", side_effect=interpreter):
            fil = threading.Thread(
                target=self.bureau.agir,
                args=("parler", {"texte": "Bilan"}, self.moment),
                daemon=True)
            fil.start()
            self.assertTrue(demarre.wait(5.0), "la génération n'a pas démarré")

            debut = time.monotonic()
            connexion = http.client.HTTPConnection(
                "127.0.0.1", port, timeout=10)
            try:
                connexion.request("GET", "/etat")
                reponse = connexion.getresponse()
                corps = json.loads(reponse.read().decode("utf-8"))
            finally:
                connexion.close()
            duree = (time.monotonic() - debut) * 1000.0
            print("GET /etat pendant parler bloqué : %.0f ms" % duree)

            self.assertEqual(reponse.status, 200)
            self.assertIn("fiches", corps)
            self.assertLess(
                duree, 3000.0, "GET /etat a attendu la génération en cours")

            libere.set()
            fil.join(5.0)
        self.assertFalse(fil.is_alive(), "le parler ne s'est pas terminé")

    def test_aucune_question_perimee_apres_action(self):
        fiche = self._activer_fiche()
        self.horloge.avancer(REPOS_ACTION)
        demarre, libere = threading.Event(), threading.Event()
        fil = self._lancer_cycle(fiche, demarre, libere)

        sortie = {"reponse": "Noté.", "propositions": []}
        with mock.patch.object(raisonnement, "interpreter", return_value=sortie):
            self.bureau.agir("parler", {"texte": "Autre chose."}, self.moment)
        libere.set()
        fil.join(5.0)

        self.assertFalse(fil.is_alive())
        etat = self.bureau.etat()
        self.assertEqual(etat["question"], "")
        textes = [message["texte"] for message in etat["messages"]]
        self.assertNotIn("Où en est le bilan ?", textes)
        self.assertIn("Autre chose.", textes)

    def test_repos_apres_intervention(self):
        self._activer_fiche()  # action à l'horloge 0 -> repos jusqu'à 60 s
        initiative = mock.Mock(return_value={"id": "", "question": ""})
        with mock.patch.object(raisonnement, "initiative", initiative):
            self.horloge.avancer(REPOS_ACTION - 1.0)
            self.bureau._cycle(self.moment)
            self.assertEqual(initiative.call_count, 0)
            self.horloge.avancer(1.0)
            self.bureau._cycle(self.moment)
            self.assertEqual(initiative.call_count, 1)

    def test_temporisation_apres_silence(self):
        self._activer_fiche()
        initiative = mock.Mock(return_value={"id": "", "question": ""})
        with mock.patch.object(raisonnement, "initiative", initiative):
            self.horloge.avancer(REPOS_ACTION)
            self.bureau._cycle(self.moment)
            self.assertEqual(initiative.call_count, 1)

            # Dix minutes suffiraient à l'Atelier : le Bureau attend une heure.
            self.horloge.avancer(REPOS_SILENCE - 1.0)
            self.bureau._cycle(
                self.moment + timedelta(seconds=REPOS_SILENCE - 1.0))
            self.assertEqual(initiative.call_count, 1)

            self.horloge.avancer(1.0)
            self.bureau._cycle(
                self.moment + timedelta(seconds=REPOS_SILENCE))
            self.assertEqual(initiative.call_count, 2)

    def test_temporisation_apres_erreur_modele(self):
        self._activer_fiche()
        initiative = mock.Mock(
            side_effect=RuntimeError("modèle local injoignable"))
        with mock.patch.object(raisonnement, "initiative", initiative):
            self.horloge.avancer(REPOS_ACTION)
            self.bureau._cycle(self.moment)
            self.assertEqual(initiative.call_count, 1)

            # Les actions restent immédiates malgré l'attente du fond.
            etat = self.bureau.agir("pause", {"pause": False}, self.moment)
            self.assertNotIn("erreur", etat)

            self.horloge.avancer(REPOS_ERREUR - 1.0)
            self.bureau._cycle(self.moment)
            self.assertEqual(initiative.call_count, 1)

            self.horloge.avancer(1.0)
            self.bureau._cycle(self.moment)
            self.assertEqual(initiative.call_count, 2)

    def _activer_fiche(self):
        if not hasattr(self, "_fiche"):
            self._fiche = self._activer()
        return self._fiche


if __name__ == "__main__":
    unittest.main()
