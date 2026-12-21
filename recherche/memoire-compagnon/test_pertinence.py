"""Tests hors réseau de la pertinence des reports et des initiatives.

Le raisonnement est simulé ; la base SQLite de l'Atelier est réelle et
temporaire, sous ``D:/temp/kiara-compagnon-lab``. Aucun service n'est lancé,
aucune donnée réelle n'est lue ni écrite.

Couverture : report à échéance dépassée réexaminé par le vrai parcours
d'initiative (jamais réaffiché tel quel), consommation atomique unique y compris
sur silence, report encore valide inchangé, priorité concurrente validée depuis
la présentation, anti-doublon normalisé même après une réponse sans progrès, et
course avec invalidation pendant l'appel au modèle. Écart, sur signal validé,
des seules propositions qui recopient ses métadonnées techniques, sans jamais
écarter une fiche métier.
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
MATIN = datetime(2026, 12, 21, 9, 0)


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


class BasePertinence(unittest.TestCase):
    def setUp(self):
        LAB.mkdir(parents=True, exist_ok=True)
        self.racine = Path(tempfile.mkdtemp(
            prefix="pertinence-tests-", dir=str(LAB)))
        self.addCleanup(shutil.rmtree, self.racine, ignore_errors=True)
        self.stockage = _Stockage(self.racine)
        self.atelier = Atelier(self.stockage, "demo")
        self.moment = MATIN
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    # ------------------------------------------------------------- outils

    @staticmethod
    def _proposition(titre="Bilan", contenu="Faire le point.", echeance=""):
        return {"type": "methode", "titre": titre, "contenu": contenu,
                "etapes": [], "echeance": echeance, "cible": ""}

    @staticmethod
    def _copie(titre="rythme", contenu="ouvert, 60 minutes"):
        return {"type": "autre", "titre": titre, "contenu": contenu,
                "etapes": [], "echeance": "", "cible": ""}

    def _parler(self, texte, propositions=(), reponse="D'accord.",
                rythme="neutre", moment=None, minutes=0):
        sortie = {"reponse": reponse, "propositions": list(propositions),
                  "rythme": rythme, "minutes": minutes}
        with mock.patch.object(raisonnement, "interpreter", return_value=sortie):
            return self.atelier.agir(
                "parler", {"texte": texte}, moment or self.moment)

    def _activer(self, proposition=None, moment=None):
        moment = moment or self.moment
        proposition = proposition or self._proposition()
        etat = self._parler(proposition["titre"], [proposition], moment=moment)
        fiche = next(f for f in etat["fiches"]
                     if f["etat"] == "proposition")
        etat = self.atelier.agir(
            "valider", {"id": fiche["id"], "revision": fiche["revision"]},
            moment)
        self.assertNotIn("erreur", etat)
        return next(f for f in etat["fiches"]
                    if f["id"] == fiche["id"] and f["etat"] == "actif")

    def _repondre(self, texte, moment, reponse="Noté."):
        sortie = {"reponse": reponse, "propositions": [], "rythme": "neutre"}
        with mock.patch.object(raisonnement, "interpreter", return_value=sortie):
            return self.atelier.agir(
                "repondre", {"texte": texte}, moment)

    def _tick(self, moment, question="Une nouvelle question ?",
              source=None, choisir=None, fenetre=None):
        vus = {}

        def repondre(fiches, historique, maintenant):
            vus["candidats"] = [f["id"] for f in fiches]
            vus["historique"] = list(historique)
            if choisir is not None:
                return choisir(fiches, historique, maintenant)
            if not fiches:
                return {"id": "", "question": ""}
            return {"id": source or fiches[0]["id"], "question": question}

        with mock.patch.object(
                raisonnement, "initiative", side_effect=repondre) as initiative:
            resultat = self.atelier.tick(moment, fenetre=fenetre)
        return resultat, initiative, vus

    def _preparer_report(self, echeance):
        fiche = self._activer(self._proposition(echeance=echeance))
        _, initiative, _ = self._tick(
            self.moment, source=fiche["id"],
            question="La confirmation de ce soir est-elle prise ?")
        self.assertEqual(initiative.call_count, 1)
        etat = self.atelier.agir(
            "plus_tard", {}, self.moment + timedelta(minutes=5))
        self.assertNotIn("erreur", etat)
        return fiche

    def _report(self):
        with self.stockage.workspace.db() as db:
            return db.execute(
                "SELECT * FROM atelier_report WHERE owner='demo'").fetchone()

    def _messages(self):
        return self.atelier.etat()["messages"]


class SignalSansFicheTest(BasePertinence):
    """Une fiche qui recopie le signal validé n'est ni écrite ni invitée."""

    def _propositions(self, etat):
        return {f["titre"] for f in etat["fiches"]
                if f["etat"] == "proposition"}

    def test_copie_du_signal_ecartee(self):
        etat = self._parler(
            "Reprends.", [self._copie()], rythme="ouvert", minutes=60)
        self.assertEqual(self._propositions(etat), set())
        textes = [m["texte"] for m in etat["messages"]]
        self.assertNotIn("rythme", textes)
        self.assertFalse(any("Vérifie la fiche" in t for t in textes))

    def test_forme_serialisee_ecartee(self):
        serie = '{"rythme": "ouvert", "minutes": 60}'
        etat = self._parler(
            "Reprends.", [self._copie(contenu=serie)],
            rythme="ouvert", minutes=60)
        self.assertEqual(self._propositions(etat), set())

    def test_fiche_metier_intitulee_rythme_conservee(self):
        legitime = self._copie(
            contenu="Rythme ouvert : marche de 60 minutes chaque matin.")
        etat = self._parler(
            "Reprends.", [self._copie(), legitime],
            rythme="ouvert", minutes=60)
        self.assertEqual(self._propositions(etat), {"rythme"})

    def test_les_propositions_distinctes_restent(self):
        distincte = self._proposition("Bilan", "Faire le point.")
        etat = self._parler(
            "Reprends.", [self._copie(), distincte],
            rythme="ouvert", minutes=60)
        self.assertEqual(self._propositions(etat), {"Bilan"})

    def test_sans_signal_la_copie_reste_proposee(self):
        etat = self._parler("Bonjour.", [self._copie()], rythme="neutre")
        self.assertEqual(self._propositions(etat), {"rythme"})


class ReportPerimeTest(BasePertinence):
    def test_echeance_depassee_reexamine_toutes_les_candidates(self):
        premiere = self._preparer_report("2026-12-21T10:00")
        seconde = self._activer(
            self._proposition("Réunion", "Préparer la réunion."),
            moment=self.moment + timedelta(minutes=2))
        self.assertIsNotNone(self._report())

        resultat, initiative, vus = self._tick(
            self.moment + timedelta(minutes=70),
            choisir=lambda fiches, historique, maintenant: {
                "id": seconde["id"], "question": "Quel ordre du jour prévoir ?"})
        self.assertIsNone(resultat)
        self.assertEqual(initiative.call_count, 1, "le report doit être réexaminé")
        self.assertEqual(set(vus["candidats"]), {premiere["id"], seconde["id"]},
                         "tout l'arbitrage doit rester ouvert")
        contexte = [m for m in vus["historique"] if m.get("role") == "contexte"]
        self.assertEqual(len(contexte), 1)
        texte = contexte[0]["texte"]
        self.assertLessEqual(len(texte), 300)
        self.assertIn("Question différée", texte)
        self.assertIn("La confirmation de ce soir est-elle prise", texte)
        self.assertIn("échéance réelle", texte)
        self.assertIn("silence", texte)

        etat = self.atelier.etat()
        self.assertEqual(etat["question"], "Quel ordre du jour prévoir ?")
        self.assertEqual(etat["source"], seconde["id"])
        self.assertIsNone(self._report(), "le report réexaminé est consommé")
        anciennes = [m["texte"] for m in etat["messages"]
                     if m["texte"] == "La confirmation de ce soir est-elle prise ?"]
        self.assertEqual(len(anciennes), 1, "aucune copie de la question périmée")

    def test_silence_consomme_le_report_une_seule_fois(self):
        self._preparer_report("2026-12-21T10:00")
        avant = len(self._messages())

        _, initiative, vus = self._tick(
            self.moment + timedelta(minutes=70),
            choisir=lambda fiches, historique, maintenant:
            {"id": "", "question": ""})
        self.assertEqual(initiative.call_count, 1)
        self.assertEqual(self.atelier.etat()["question"], "")
        self.assertIsNone(self._report())
        self.assertEqual(len(self._messages()), avant)
        self.assertIsNotNone(vus.get("historique"))

        # Le report consommé ne peut pas resservir : le tick suivant interroge
        # de nouveau le modèle, sans réafficher l'ancienne question.
        _, initiative, _ = self._tick(
            self.moment + timedelta(minutes=95), question="Autre chose ?")
        self.assertEqual(initiative.call_count, 1)
        etat = self.atelier.etat()
        self.assertEqual(etat["question"], "Autre chose ?")
        textes = [m["texte"] for m in etat["messages"]]
        self.assertEqual(
            textes.count("La confirmation de ce soir est-elle prise ?"), 1)

    def test_question_identique_au_report_perime_devient_silence(self):
        self._preparer_report("2026-12-21T10:00")
        _, initiative, _ = self._tick(
            self.moment + timedelta(minutes=70),
            choisir=lambda fiches, historique, maintenant: {
                "id": fiches[0]["id"],
                "question": "LA CONFIRMATION DE CE SOIR EST ELLE PRISE"})
        self.assertEqual(initiative.call_count, 1)
        self.assertEqual(self.atelier.etat()["question"], "")
        self.assertIsNone(self._report())
        textes = [m["texte"] for m in self._messages()]
        self.assertEqual(
            textes.count("La confirmation de ce soir est-elle prise ?"), 1)


class ReportValideTest(BasePertinence):
    def test_echeance_future_reaffiche_sans_appel(self):
        fiche = self._preparer_report("2026-12-28T10:00")
        avant = len(self._messages())
        _, initiative, _ = self._tick(
            self.moment + timedelta(minutes=70),
            question="Une question qui ne doit pas servir")
        initiative.assert_not_called()
        etat = self.atelier.etat()
        self.assertEqual(
            etat["question"], "La confirmation de ce soir est-elle prise ?")
        self.assertEqual(etat["source"], fiche["id"])
        self.assertEqual(len(self._messages()), avant)
        self.assertIsNone(self._report())

    def test_report_sans_date_reste_inchange(self):
        fiche = self._preparer_report("")
        _, initiative, _ = self._tick(
            self.moment + timedelta(minutes=70),
            question="Une question qui ne doit pas servir")
        initiative.assert_not_called()
        etat = self.atelier.etat()
        self.assertEqual(
            etat["question"], "La confirmation de ce soir est-elle prise ?")
        self.assertEqual(etat["source"], fiche["id"])


class PrioriteConcurrenteTest(BasePertinence):
    def test_priorite_validee_depuis_la_presentation_reexamine(self):
        fiche = self._activer(self._proposition())
        _, _, _ = self._tick(
            self.moment, source=fiche["id"],
            question="Où en est le bilan ?")
        self.atelier.agir(
            "plus_tard", {}, self.moment + timedelta(minutes=5))

        concurrente = self._activer(
            self._proposition(
                "Réunion", "Préparer la réunion. Suivi personnel — Priorité "
                "depuis le 21 décembre 2026."),
            moment=self.moment + timedelta(minutes=10))
        self.assertIsNotNone(self._report())

        _, initiative, vus = self._tick(
            self.moment + timedelta(minutes=70),
            choisir=lambda fiches, historique, maintenant: {
                "id": concurrente["id"],
                "question": "Quel ordre du jour prévoir ?"})
        self.assertEqual(initiative.call_count, 1)
        contexte = [m for m in vus["historique"] if m.get("role") == "contexte"]
        self.assertEqual(len(contexte), 1)
        self.assertIn("Priorité concurrente", contexte[0]["texte"])
        self.assertIn("Où en est le bilan", contexte[0]["texte"])
        self.assertEqual(set(vus["candidats"]), {fiche["id"], concurrente["id"]})
        etat = self.atelier.etat()
        self.assertEqual(etat["source"], concurrente["id"])
        self.assertEqual(etat["question"], "Quel ordre du jour prévoir ?")
        self.assertIsNone(self._report())


class AntiDoublonTest(BasePertinence):
    def test_question_identique_apres_reponse_sans_progres(self):
        fiche = self._activer(self._proposition())
        _, initiative, _ = self._tick(
            self.moment, source=fiche["id"],
            question="Où en est le bilan ?")
        self.assertEqual(initiative.call_count, 1)
        self._repondre("Rien de neuf pour l'instant.",
                       self.moment + timedelta(minutes=40))

        _, initiative, _ = self._tick(
            self.moment + timedelta(minutes=75),
            source=fiche["id"], question="  OU EN EST LE BILAN ! ")
        self.assertEqual(initiative.call_count, 1)
        self.assertEqual(self.atelier.etat()["question"], "")
        textes = [m["texte"] for m in self._messages()]
        self.assertEqual(textes.count("Où en est le bilan ?"), 1)

        # Une question réellement différente reste possible après le silence.
        _, initiative, _ = self._tick(
            self.moment + timedelta(minutes=120), question="Autre sujet ?")
        self.assertEqual(initiative.call_count, 1)
        self.assertEqual(self.atelier.etat()["question"], "Autre sujet ?")


class CourseTest(BasePertinence):
    def test_resultat_perime_ne_consomme_pas_le_report(self):
        self._preparer_report("2026-12-21T10:00")
        question = "La confirmation de ce soir est-elle prise ?"
        _, initiative, _ = self._tick(
            self.moment + timedelta(minutes=70),
            choisir=lambda fiches, historique, maintenant:
            {"id": fiches[0]["id"], "question": "Nouvelle question ?"},
            fenetre=lambda appel: (appel(), True))
        self.assertEqual(initiative.call_count, 1)
        self.assertEqual(self.atelier.etat()["question"], "")
        self.assertIsNotNone(self._report(), "un résultat périmé ne consomme rien")
        textes = [m["texte"] for m in self._messages()]
        self.assertEqual(textes.count(question), 1)
        self.assertNotIn("Nouvelle question ?", textes)

    def test_action_pendant_l_appel_invalide_le_resultat(self):
        self._preparer_report("2026-12-21T10:00")

        def fenetre(appel):
            resultat = appel()
            self.atelier.agir(
                "classer", {}, self.moment + timedelta(minutes=70))
            return resultat, False

        _, initiative, _ = self._tick(
            self.moment + timedelta(minutes=70),
            choisir=lambda fiches, historique, maintenant:
            {"id": fiches[0]["id"], "question": "Nouvelle question ?"},
            fenetre=fenetre)
        self.assertEqual(initiative.call_count, 1)
        self.assertEqual(self.atelier.etat()["question"], "")
        self.assertIsNotNone(self._report(), "l'invalidation préserve le report")

        # Le report reste utilisable une fois la fenêtre redevenue calme.
        _, initiative, _ = self._tick(
            self.moment + timedelta(minutes=140),
            choisir=lambda fiches, historique, maintenant:
            {"id": fiches[0]["id"], "question": "Nouvelle question ?"})
        self.assertEqual(initiative.call_count, 1)
        self.assertEqual(self.atelier.etat()["question"], "Nouvelle question ?")
        self.assertIsNone(self._report())


if __name__ == "__main__":
    unittest.main()
