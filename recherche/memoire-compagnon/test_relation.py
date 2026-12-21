"""Tests hors réseau du rythme relationnel et du frein appris.

Le raisonnement est simulé ; la base SQLite de l'Atelier et de la Relation est
réelle et temporaire, sous ``D:/temp/kiara-compagnon-lab``. Aucun service n'est
lancé, aucune donnée réelle n'est lue ni écrite.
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
MIDI = datetime(2026, 12, 21, 12, 0)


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


class BaseRelation(unittest.TestCase):
    def setUp(self):
        LAB.mkdir(parents=True, exist_ok=True)
        self.racine = Path(tempfile.mkdtemp(
            prefix="relation-tests-", dir=str(LAB)))
        self.addCleanup(shutil.rmtree, self.racine, ignore_errors=True)
        self.stockage = _Stockage(self.racine)
        self.atelier = Atelier(self.stockage, "demo")
        self.moment = datetime(2026, 12, 21, 9, 0)
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    # ------------------------------------------------------------- outils

    def _parler(self, texte, propositions=(), reponse="D'accord.",
                rythme=None, minutes=None, moment=None, atelier=None):
        sortie = {"reponse": reponse, "propositions": list(propositions)}
        if rythme is not None:
            sortie["rythme"] = rythme
        if minutes is not None:
            sortie["minutes"] = minutes
        instance = atelier or self.atelier
        with mock.patch.object(raisonnement, "interpreter", return_value=sortie):
            return instance.agir("parler", {"texte": texte},
                                 moment or self.moment)

    def _capturer(self, texte, moment=None):
        """Échange simulé en gardant l'historique exact transmis au modèle."""
        vus = []

        def intercepter(texte_modele, fiches, historique, maintenant):
            vus.append(historique)
            return {"reponse": "Bonjour.", "propositions": [],
                    "rythme": "neutre"}

        with mock.patch.object(raisonnement, "interpreter",
                               side_effect=intercepter):
            etat = self.atelier.agir(
                "parler", {"texte": texte}, moment or self.moment)
        self.assertNotIn("erreur", etat)
        self.assertEqual(len(vus), 1)
        return vus[0], etat

    @staticmethod
    def _proposition(titre, contenu="Faire le point."):
        return {"type": "methode", "titre": titre, "contenu": contenu,
                "etapes": [], "echeance": "", "cible": ""}

    def _seule(self, etat, genre):
        fiches = [f for f in etat["fiches"] if f["etat"] == genre]
        self.assertEqual(len(fiches), 1, etat["fiches"])
        return fiches[0]

    def _activer(self, titre="Bilan", moment=None):
        moment = moment or self.moment
        etat = self._parler(titre, [self._proposition(titre)], moment=moment)
        fiche = self._seule(etat, "proposition")
        etat = self.atelier.agir(
            "valider", {"id": fiche["id"], "revision": fiche["revision"]},
            moment)
        self.assertNotIn("erreur", etat)
        return next(f for f in etat["fiches"]
                    if f["id"] == fiche["id"] and f["etat"] == "actif")

    def _tick(self, moment, question="Bilan fait ?", atelier=None):
        instance = atelier or self.atelier

        def repondre(fiches, historique, maintenant):
            if not fiches:
                return {"id": "", "question": ""}
            return {"id": fiches[0]["id"], "question": question}

        with mock.patch.object(raisonnement, "initiative",
                               side_effect=repondre) as initiative:
            resultat = instance.tick(moment)
        return resultat, initiative

    def _question(self, moment, question="Bilan fait ?", atelier=None,
                  modele=True):
        resultat, initiative = self._tick(moment, question, atelier=atelier)
        if modele:
            initiative.assert_called_once()
        else:
            initiative.assert_not_called()  # report présenté sans nouvel appel
        self.assertIsNone(resultat)
        etat = (atelier or self.atelier).etat()
        self.assertEqual(etat["question"], question)
        return etat

    def _plus_tard(self, moment, atelier=None):
        etat = (atelier or self.atelier).agir("plus_tard", {}, moment)
        self.assertNotIn("erreur", etat)
        return etat

    def _preuves(self):
        with self.stockage.workspace.db() as db:
            return db.execute(
                "SELECT jour, tranche, poids FROM relation_preuves"
                " WHERE owner='demo' ORDER BY jour, tranche").fetchall()


class FreinTest(BaseRelation):
    def test_deux_plus_tard_meme_tranche_forment_le_frein(self):
        self._activer()
        self._question(datetime(2026, 12, 21, 9, 0))
        self._plus_tard(datetime(2026, 12, 21, 9, 30))
        # Le lendemain, le report en attente est présenté de nouveau.
        self._question(datetime(2026, 12, 22, 9, 0), modele=False)
        self._plus_tard(datetime(2026, 12, 22, 9, 20))

        relation = self.atelier.relation(datetime(2026, 12, 22, 9, 25))
        self.assertTrue(relation["frein"])
        _, initiative = self._tick(datetime(2026, 12, 22, 9, 40))
        initiative.assert_not_called()
        self.assertEqual(self.atelier.etat()["question"], "")

        # Persistance : une nouvelle instance relit la même habitude.
        relance = Atelier(self.stockage, "demo")
        self.assertTrue(
            relance.relation(datetime(2026, 12, 22, 9, 25))["frein"])

        # Les autres tranches restent libres.
        self.assertFalse(
            self.atelier.relation(datetime(2026, 12, 22, 13, 0))["frein"])

    def test_non_cumul_meme_jour_et_meme_tranche(self):
        self._activer()
        self._question(datetime(2026, 12, 21, 9, 0))
        self._plus_tard(datetime(2026, 12, 21, 9, 10))
        self._question(datetime(2026, 12, 21, 10, 15), modele=False)
        self._plus_tard(datetime(2026, 12, 21, 10, 20))

        self.assertFalse(
            self.atelier.relation(datetime(2026, 12, 21, 10, 25))["frein"])
        self.assertEqual(len(self._preuves()), 1)

    def test_expiration_par_demi_vie(self):
        debut = datetime(2026, 12, 21, 9, 0)
        self.atelier._relations.plus_tard(debut)
        self.atelier._relations.plus_tard(debut + timedelta(days=1))
        self.assertTrue(
            self.atelier.relation(debut + timedelta(days=1, minutes=5))["frein"])
        # Quatorze jours plus tard, la somme des deux preuves est revenue à 1.
        tard = debut + timedelta(days=15, minutes=5)
        self.assertFalse(self.atelier.relation(tard)["frein"])

    def test_ouverture_explicite_contrebalance(self):
        debut = datetime(2026, 12, 21, 9, 0)
        self.atelier._relations.plus_tard(debut)
        self.atelier._relations.plus_tard(debut + timedelta(days=1))
        self.assertTrue(
            self.atelier.relation(debut + timedelta(days=1))["frein"])

        self._parler("Je suis disponible.", rythme="ouvert",
                     moment=debut + timedelta(days=1, minutes=10))
        relation = self.atelier.relation(
            debut + timedelta(days=1, minutes=15))
        self.assertFalse(relation["frein"])
        self.assertTrue(relation["ouvert"])

    def test_ouverture_autorise_le_tick_malgre_le_frein(self):
        debut = datetime(2026, 12, 21, 9, 0)
        for jour in range(3):
            self.atelier._relations.plus_tard(debut + timedelta(days=jour))
        self._activer(moment=debut)
        self.assertTrue(
            self.atelier.relation(debut + timedelta(days=2, minutes=5))["frein"])

        self._parler("Vas-y, tu peux reprendre.", rythme="ouvert",
                     moment=debut + timedelta(days=3, minutes=10))
        relation = self.atelier.relation(debut + timedelta(days=3, minutes=15))
        self.assertTrue(relation["frein"])   # l'habitude reste mesurée
        self.assertTrue(relation["ouvert"])  # mais la fenêtre autorise
        _, initiative = self._tick(debut + timedelta(days=3, minutes=20))
        initiative.assert_called_once()

    def test_isolement_des_proprietaires(self):
        debut = datetime(2026, 12, 21, 9, 0)
        self.atelier._relations.plus_tard(debut)
        self.atelier._relations.plus_tard(debut + timedelta(days=1))
        beta = Atelier(self.stockage, "beta")
        relation = beta.relation(debut + timedelta(days=1))
        self.assertFalse(relation["frein"])
        self.assertFalse(relation["calme"])
        self.assertFalse(relation["ouvert"])

    def test_plus_tard_attribue_a_heure_de_presentation(self):
        self._activer()
        self._question(datetime(2026, 12, 21, 9, 0))
        # Clic très tardif : la contribution reste dans la tranche 8–12.
        self._plus_tard(datetime(2026, 12, 21, 13, 10))
        preuves = self._preuves()
        self.assertEqual(len(preuves), 1)
        self.assertEqual(preuves[0]["jour"], "2026-12-21")
        self.assertEqual(int(preuves[0]["tranche"]), 8)

    def test_historique_borne_et_oubli_de_fiche(self):
        debut = datetime(2026, 1, 1, 9, 0)
        for jour in range(100):
            self.atelier._relations.plus_tard(debut + timedelta(days=jour))
        self.assertLessEqual(len(self._preuves()), 64)

        fiche = self._activer(moment=debut + timedelta(days=100))
        self.assertTrue(
            self.atelier.relation(
                debut + timedelta(days=100, minutes=5))["frein"])
        etat = self.atelier.agir(
            "oublier", {"id": fiche["id"], "revision": fiche["revision"]},
            debut + timedelta(days=100, minutes=10))
        self.assertNotIn("erreur", etat)
        self.assertTrue(
            self.atelier.relation(
                debut + timedelta(days=100, minutes=15))["frein"])


class ReposTest(BaseRelation):
    """Un tick qui ne change rien ne doit rien écrire dans SQLite."""

    def _veille(self):
        connexion = sqlite3.connect(
            str(self.stockage.workspace.fichier), timeout=10)
        self.addCleanup(connexion.close)
        connexion.execute("PRAGMA data_version").fetchone()
        return connexion

    @staticmethod
    def _version(veille):
        return veille.execute("PRAGMA data_version").fetchone()[0]

    def test_tick_au_repos_n_ecrit_rien(self):
        debut = datetime(2026, 12, 21, 9, 0)
        self._activer(moment=debut)
        self._question(debut)
        self._plus_tard(debut + timedelta(minutes=5))

        veille = self._veille()
        avant = self._version(veille)
        for seconde in range(0, 120, 12):
            moment = debut + timedelta(minutes=6, seconds=seconde)
            self._tick(moment)             # lecture de l'état relationnel
            self.atelier.etat()            # aperçu du dernier échange
            self.atelier.relation(moment)  # état courant, sans transition
        self.assertEqual(self._version(veille), avant)

    def test_expiration_ecrit_une_seule_fois(self):
        debut = datetime(2026, 12, 21, 9, 0)
        self._activer(moment=debut)
        self._parler("Silence.", rythme="calme", minutes=10, moment=debut)

        # L'expiration est une transition durable : elle s'écrit une fois.
        self.assertFalse(
            self.atelier.relation(debut + timedelta(minutes=11))["calme"])
        veille = self._veille()
        avant = self._version(veille)
        for minute in (12, 13, 14):
            self.atelier.relation(debut + timedelta(minutes=minute))
        self.assertEqual(self._version(veille), avant)


class CalmeTest(BaseRelation):
    def test_calme_retire_la_question_et_confirme(self):
        self._activer()
        self._question(datetime(2026, 12, 21, 9, 0))

        etat = self._parler(
            "Silence, s'il te plaît.", rythme="calme", minutes=20,
            moment=datetime(2026, 12, 21, 9, 10))
        self.assertNotIn("erreur", etat)
        self.assertEqual(etat["question"], "")
        self.assertTrue(etat["relation"]["calme"])
        confirmation = etat["messages"][-1]["texte"]
        self.assertIn("20 minutes", confirmation)
        self.assertIn("reprends", confirmation)
        self.assertEqual(
            [m["texte"] for m in etat["messages"]].count("Bilan fait ?"), 1)

        _, initiative = self._tick(datetime(2026, 12, 21, 9, 20))
        initiative.assert_not_called()
        self.assertEqual(self.atelier.etat()["question"], "")

        # Fin du calme : la question reportée revient, sans doublon.
        _, initiative = self._tick(datetime(2026, 12, 21, 9, 31))
        initiative.assert_not_called()
        etat = self.atelier.etat()
        self.assertEqual(etat["question"], "Bilan fait ?")
        self.assertEqual(
            [m["texte"] for m in etat["messages"]].count("Bilan fait ?"), 1)
        self.assertFalse(etat["relation"]["calme"])

    def test_calme_sans_duree_jusqua_reprise_explicite(self):
        self._activer()
        self._question(datetime(2026, 12, 21, 9, 0))
        self._parler("Silence.", rythme="calme",
                     moment=datetime(2026, 12, 21, 9, 10))

        plus_tard = datetime(2027, 1, 10, 9, 0)
        self.assertTrue(self.atelier.relation(plus_tard)["calme"])
        _, initiative = self._tick(plus_tard)
        initiative.assert_not_called()

        self._parler("Reprends.", rythme="ouvert", moment=plus_tard)
        self.assertFalse(
            self.atelier.relation(plus_tard + timedelta(minutes=1))["calme"])
        _, initiative = self._tick(plus_tard + timedelta(minutes=2))
        initiative.assert_not_called()  # le report revient d'abord
        self.assertEqual(self.atelier.etat()["question"], "Bilan fait ?")

    def test_pause_manuelle_absolue_puis_levee_revoque_le_calme(self):
        self._activer()
        self._question(datetime(2026, 12, 21, 9, 0))
        self._parler("Silence.", rythme="calme", minutes=20,
                     moment=datetime(2026, 12, 21, 9, 10))
        self.atelier.agir(
            "pause", {"pause": True}, datetime(2026, 12, 21, 9, 15))

        # Bien après la durée demandée, la pause manuelle garde le calme.
        self.assertTrue(
            self.atelier.relation(datetime(2026, 12, 21, 11, 0))["calme"])
        _, initiative = self._tick(datetime(2026, 12, 21, 11, 0))
        initiative.assert_not_called()

        etat = self.atelier.agir(
            "pause", {"pause": False}, datetime(2026, 12, 21, 11, 5))
        self.assertNotIn("erreur", etat)
        self.assertFalse(etat["relation"]["calme"])
        _, initiative = self._tick(datetime(2026, 12, 21, 11, 10))
        initiative.assert_not_called()  # le report en attente est présenté
        self.assertEqual(self.atelier.etat()["question"], "Bilan fait ?")

    def test_pas_de_fausse_reprise_sous_pause_manuelle(self):
        self._activer()
        self._question(datetime(2026, 12, 21, 9, 0))
        self.atelier.agir(
            "pause", {"pause": True}, datetime(2026, 12, 21, 9, 5))
        etat = self._parler(
            "Silence.", rythme="calme", minutes=5,
            moment=datetime(2026, 12, 21, 9, 10))
        self.assertIn("pause manuelle", etat["messages"][-1]["texte"])

        self.assertTrue(
            self.atelier.relation(datetime(2026, 12, 21, 9, 30))["calme"])
        _, initiative = self._tick(datetime(2026, 12, 21, 9, 30))
        initiative.assert_not_called()

    def test_report_conserve_pendant_le_calme_sans_repetition(self):
        self._activer()
        self._question(datetime(2026, 12, 21, 9, 0))
        self._plus_tard(datetime(2026, 12, 21, 9, 5))

        self._parler("Silence.", rythme="calme", minutes=20,
                     moment=datetime(2026, 12, 21, 9, 10))
        # Le calme finit avant le délai du report : rien n'est encore présenté.
        _, initiative = self._tick(datetime(2026, 12, 21, 9, 31))
        initiative.assert_not_called()
        self.assertEqual(self.atelier.etat()["question"], "")

        # Après le délai, le report d'origine revient une seule fois.
        _, initiative = self._tick(datetime(2026, 12, 21, 10, 10))
        initiative.assert_not_called()
        etat = self.atelier.etat()
        self.assertEqual(etat["question"], "Bilan fait ?")
        self.assertEqual(
            [m["texte"] for m in etat["messages"]].count("Bilan fait ?"), 1)


    def test_calme_pur_une_seule_confirmation_locale(self):
        self._activer()
        etat = self._parler(
            "Silence, s'il te plaît.",
            reponse="Je te promets de ne plus te relancer avant 10 minutes.",
            rythme="calme", minutes=10,
            moment=datetime(2026, 12, 21, 9, 10))
        texte = etat["messages"][-1]["texte"]
        self.assertEqual(
            texte,
            "Je te laisse tranquille pendant 10 minutes. Dis-moi « reprends »"
            " si tu veux écourter ce temps de silence.")
        self.assertNotIn("promets", texte)
        self.assertNotIn("vous", texte.casefold())
        self.assertEqual(etat["messages"][-2]["role"], "user")

    def test_ouverture_pure_confirme_sans_promesse(self):
        self._activer()
        etat = self._parler(
            "Vas-y, tu peux reprendre.",
            reponse="Je vais te relancer dans 5 minutes.",
            rythme="ouvert", moment=datetime(2026, 12, 21, 9, 10))
        texte = etat["messages"][-1]["texte"]
        self.assertTrue(etat["relation"]["ouvert"])
        self.assertNotIn("5 minutes", texte)
        self.assertIn("si elle peut t'aider", texte)
        self.assertNotIn("reprends", texte)
        self.assertNotIn("vous", texte.casefold())

    def test_ouverture_sous_pause_rappelle_la_priorite(self):
        self._activer()
        self.atelier.agir(
            "pause", {"pause": True}, datetime(2026, 12, 21, 9, 5))
        etat = self._parler(
            "Tu peux reprendre.", reponse="C'est noté.",
            rythme="ouvert", moment=datetime(2026, 12, 21, 9, 10))
        texte = etat["messages"][-1]["texte"]
        self.assertIn("pause manuelle reste prioritaire", texte)
        self.assertNotIn("vous", texte.casefold())

    def test_signal_mixte_remplace_la_promesse_par_confirmation_locale(self):
        self._activer()
        etat = self._parler(
            "Note ceci et laisse-moi tranquille.",
            propositions=[self._proposition("Nouvelle méthode")],
            reponse="Je te promets de te relancer après 15 minutes.",
            rythme="calme", minutes=15,
            moment=datetime(2026, 12, 21, 9, 10))
        texte = etat["messages"][-1]["texte"]
        self.assertNotIn("promets", texte)
        self.assertNotIn("relancer après", texte)
        self.assertIn("15 minutes", texte)
        self.assertIn("Vérifie la fiche « Nouvelle méthode »", texte)
        self.assertTrue(any(
            f["titre"] == "Nouvelle méthode" for f in etat["fiches"]))

    def test_signal_mixte_invite_aux_fiches_distinctes(self):
        self._activer()
        etat = self._parler(
            "Note ces deux points puis laisse-moi tranquille.",
            propositions=[self._proposition("Premier point"),
                          self._proposition("Second point")],
            reponse="Je vais te relancer bientôt.",
            rythme="calme", minutes=10,
            moment=datetime(2026, 12, 21, 9, 10))
        texte = etat["messages"][-1]["texte"]
        self.assertIn("fiches distinctes", texte)
        self.assertNotIn("relancer bientôt", texte)
        titres = {f["titre"] for f in etat["fiches"]}
        self.assertTrue({"Premier point", "Second point"} <= titres)

    def test_echange_pendant_calme_guide_sans_question_ni_relance(self):
        self._activer()
        self._parler("Silence.", rythme="calme",
                     moment=datetime(2026, 12, 21, 9, 5))
        historique, etat = self._capturer(
            "Bonjour, et pour l'échéance de demain ?",
            datetime(2026, 12, 21, 9, 10))
        contexte = [m for m in historique if m.get("role") == "contexte"]
        self.assertEqual(len(contexte), 1)
        self.assertIn("sans poser de question", contexte[0]["texte"])
        self.assertIn("sans relancer", contexte[0]["texte"])
        self.assertIn("pas libéré", contexte[0]["texte"])
        self.assertFalse(any(
            "Silence en cours" in m["texte"] for m in etat["messages"]))

    def test_echange_sous_pause_guide_de_la_meme_facon(self):
        self.atelier.agir(
            "pause", {"pause": True}, datetime(2026, 12, 21, 9, 5))
        historique, etat = self._capturer(
            "Bonjour.", datetime(2026, 12, 21, 9, 10))
        contexte = [m for m in historique if m.get("role") == "contexte"]
        self.assertEqual(len(contexte), 1)
        self.assertIn("calme ou pause", contexte[0]["texte"])
        self.assertFalse(any(
            "Silence en cours" in m["texte"] for m in etat["messages"]))

    def test_echange_hors_silence_sans_contexte_local(self):
        historique, _ = self._capturer(
            "Bonjour.", datetime(2026, 12, 21, 9, 5))
        self.assertFalse(any(
            m.get("role") == "contexte" for m in historique))


if __name__ == "__main__":
    unittest.main()
