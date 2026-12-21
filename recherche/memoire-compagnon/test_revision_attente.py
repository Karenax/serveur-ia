"""Tests rapides des révisions en attente de l'Atelier.

Défaut visé : une nouvelle révision valide sur une cible déjà en attente doit
remplacer l'ancienne proposition, sans jamais toucher la fiche active avant
validation.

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
from datetime import datetime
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


class BaseRevision(unittest.TestCase):
    def setUp(self):
        LAB.mkdir(parents=True, exist_ok=True)
        self.racine = Path(tempfile.mkdtemp(
            prefix="atelier-revision-", dir=str(LAB)))
        self.stockage = _Stockage(self.racine)
        self.atelier = Atelier(self.stockage, "demo")
        self.moment = datetime(2026, 12, 21, 9, 0)
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    def tearDown(self):
        shutil.rmtree(self.racine, ignore_errors=True)

    def _parler(self, texte, propositions=(), reponse="D'accord.", moment=None):
        sortie = {"reponse": reponse, "propositions": list(propositions)}
        with mock.patch.object(raisonnement, "interpreter", return_value=sortie):
            return self.atelier.agir(
                "parler", {"texte": texte}, moment or self.moment)

    @staticmethod
    def _proposition(titre, contenu="Faire le point.", etapes=(),
                     echeance="", cible=""):
        return {"type": "methode", "titre": titre, "contenu": contenu,
                "etapes": list(etapes), "echeance": echeance, "cible": cible}

    @staticmethod
    def _propositions(etat):
        return [f for f in etat["fiches"] if f["etat"] == "proposition"]

    @staticmethod
    def _actives(etat):
        return [f for f in etat["fiches"] if f["etat"] == "actif"]

    def _activer(self, proposition):
        etat = self._parler(proposition["titre"], [proposition])
        fiche = self._propositions(etat)[0]
        etat = self.atelier.agir(
            "valider", {"id": fiche["id"], "revision": fiche["revision"]},
            self.moment)
        self.assertNotIn("erreur", etat)
        return next(f for f in self._actives(etat) if f["id"] == fiche["id"])


class RevisionAttenteTest(BaseRevision):
    def test_nouvelle_revision_remplace_celle_en_attente(self):
        fiche = self._activer(self._proposition("Bilan"))
        premiere = self._proposition(
            "Bilan", echeance="2026-12-24T09:00", cible=fiche["id"])
        etat = self._parler("Report au 24.", [premiere])
        ancienne = self._propositions(etat)[0]

        seconde = self._proposition(
            "Bilan", echeance="2026-12-31T09:00", cible=fiche["id"])
        etat = self._parler("Plutôt le 31.", [seconde])
        propositions = self._propositions(etat)
        self.assertEqual(len(propositions), 1)
        nouvelle = propositions[0]
        self.assertNotEqual(nouvelle["id"], ancienne["id"])
        self.assertEqual(nouvelle["echeance"], "2026-12-31T09:00")
        self.assertEqual(nouvelle["revision"], fiche["revision"])

        # La fiche active reste intacte tant que la nouvelle révision n'est
        # pas validée.
        active = self._actives(etat)[0]
        self.assertEqual(active["id"], fiche["id"])
        self.assertEqual(active["revision"], fiche["revision"])
        self.assertEqual(active["echeance"], "")

        # L'ancienne proposition a disparu : son action échoue franchement.
        resultat = self.atelier.agir(
            "valider",
            {"id": ancienne["id"], "revision": ancienne["revision"]},
            self.moment)
        self.assertIn("erreur", resultat)

        etat = self.atelier.agir(
            "valider",
            {"id": nouvelle["id"], "revision": nouvelle["revision"]},
            self.moment)
        self.assertNotIn("erreur", etat)
        active = self._actives(etat)[0]
        self.assertEqual(active["echeance"], "2026-12-31T09:00")
        self.assertEqual(active["revision"], fiche["revision"] + 1)
        self.assertEqual(self._propositions(etat), [])

    def test_doublon_ne_supprime_pas_la_proposition_en_attente(self):
        fiche = self._activer(self._proposition("Bilan"))
        revision = self._proposition(
            "Bilan", echeance="2026-12-24T09:00", cible=fiche["id"])
        etat = self._parler("Report au 24.", [revision])
        attente = self._propositions(etat)[0]

        etat = self._parler("Toujours le 24.", [revision])
        propositions = self._propositions(etat)
        self.assertEqual(len(propositions), 1)
        self.assertEqual(propositions[0]["id"], attente["id"])

        etat = self.atelier.agir(
            "valider",
            {"id": attente["id"], "revision": attente["revision"]},
            self.moment)
        self.assertNotIn("erreur", etat)
        self.assertEqual(self._actives(etat)[0]["echeance"], "2026-12-24T09:00")

    def test_proposition_invalide_ne_supprime_pas_celle_en_attente(self):
        fiche = self._activer(self._proposition("Bilan"))
        revision = self._proposition(
            "Bilan", echeance="2026-12-24T09:00", cible=fiche["id"])
        etat = self._parler("Report au 24.", [revision])
        attente = self._propositions(etat)[0]

        # Titre vide : la proposition est ignorée sans toucher l'attente.
        vide = self._proposition(
            "", echeance="2026-12-31T09:00", cible=fiche["id"])
        etat = self._parler("Sans titre.", [vide])
        propositions = self._propositions(etat)
        self.assertEqual(len(propositions), 1)
        self.assertEqual(propositions[0]["id"], attente["id"])
        self.assertEqual(propositions[0]["echeance"], "2026-12-24T09:00")

    def test_cible_inconnue_ne_supprime_pas_celle_en_attente(self):
        fiche = self._activer(self._proposition("Bilan"))
        revision = self._proposition(
            "Bilan", echeance="2026-12-24T09:00", cible=fiche["id"])
        etat = self._parler("Report au 24.", [revision])
        attente = self._propositions(etat)[0]

        fantome = self._proposition(
            "Bilan", echeance="2026-12-31T09:00", cible="finconnue")
        etat = self._parler("Cible fantôme.", [fantome])
        propositions = self._propositions(etat)
        self.assertEqual(len(propositions), 1)
        self.assertEqual(propositions[0]["id"], attente["id"])

    def test_une_seule_revision_par_cible_et_par_reponse(self):
        fiche = self._activer(self._proposition("Bilan"))
        premiere = self._proposition(
            "Bilan", echeance="2026-12-24T09:00", cible=fiche["id"])
        seconde = self._proposition(
            "Bilan", echeance="2026-12-31T09:00", cible=fiche["id"])
        etat = self._parler("Deux reports.", [premiere, seconde])
        propositions = self._propositions(etat)
        self.assertEqual(len(propositions), 1)
        self.assertEqual(propositions[0]["echeance"], "2026-12-24T09:00")

    def test_terminer_nettoye_les_propositions_de_la_fiche(self):
        fiche = self._activer(self._proposition("Bilan"))
        revision = self._proposition(
            "Bilan", echeance="2026-12-24T09:00", cible=fiche["id"])
        etat = self._parler("Report au 24.", [revision])
        attente = self._propositions(etat)[0]

        etat = self.atelier.agir(
            "terminer", {"id": fiche["id"], "revision": fiche["revision"]},
            self.moment)
        self.assertNotIn("erreur", etat)
        self.assertEqual(self._propositions(etat), [])
        terminees = [f for f in etat["fiches"] if f["etat"] == "termine"]
        self.assertEqual([f["id"] for f in terminees], [fiche["id"]])

        resultat = self.atelier.agir(
            "valider",
            {"id": attente["id"], "revision": attente["revision"]},
            self.moment)
        self.assertIn("erreur", resultat)


if __name__ == "__main__":
    unittest.main()
