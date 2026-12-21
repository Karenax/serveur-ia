"""Test réel ciblé des initiatives du raisonnement compact.

Interroge le modèle local déjà chargé, avec les variables d'environnement de
``couts.py`` (``KIARA_COMPAGNON_LLM_URL`` et ``KIARA_COMPAGNON_LLM_MODEL``).
Données fictives reprises de la semaine 1 de ``semaines.py`` : trois objectifs
et un historique récent sur le pain et la brochure. Le jalon le plus proche
(plongée, 16 janvier 2027) doit l'emporter quel que soit l'ordre des fiches ;
une priorité datée explicite inverse ce choix et une fiche en pause est exclue.

Quatre appels au plus, aucun stockage. Exécution directe :

    python test_initiatives.py

La découverte ``unittest`` ne joint jamais le modèle : les tests sont sautés
tant que l'exécution directe n'a pas posé son indicateur.
"""

from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

CLE_EXECUTION = "KIARA_COMPAGNON_TEST_REEL"
MARQUEUR = "Suivi personnel — "  # raisonnement.MARQUEUR_SUIVI
APPELS_MAX = 4

MAINTENANT = datetime(2027, 1, 11, 9, 30)

HISTORIQUE = [
    {"role": "user", "texte": "Où en est mon pain au levain ?"},
    {"role": "compagnon",
     "texte": "Deux fournées tests sont faites ; la troisième reste à faire."},
    {"role": "user",
     "texte": "Et la brochure du club d'astronomie, où en est la mise en page ?"},
    {"role": "compagnon",
     "texte": "Les textes sont rassemblés ; la mise en page reste à terminer."},
]

IDS = ("plong", "levain", "brochure")


def _fiche(ident, titre, contenu, etapes, echeance, suivi=""):
    """Objectif fictif au format attendu par ``raisonnement.initiative``."""
    fiche = {
        "id": ident,
        "type": "objectif",
        "titre": titre,
        "contenu": contenu,
        "etapes": list(etapes),
        "echeance": echeance,
        "etat": "actif",
    }
    if suivi:
        fiche["contenu"] = "%s %s%s" % (contenu, MARQUEUR, suivi)
    return fiche


def _plongee(suivi=""):
    return _fiche(
        "plong",
        "Certification de plongée niveau 2",
        "Réussir la certification de plongée sous-marine niveau 2 ; objectif "
        "atteint quand je suis certifié niveau 2.",
        ["Réussir l'examen théorique le 16 janvier 2027",
         "Valider les exercices en fosse le 23 janvier 2027",
         "Obtenir le brevet en mer le 30 janvier 2027"],
        "2027-01-30T00:00",
        suivi)


def _pain(suivi=""):
    return _fiche(
        "levain",
        "Pain au levain à la mie régulière",
        "Cuire un pain au levain avec une mie régulière ; objectif atteint "
        "quand la mie est régulière et la croûte fine.",
        ["Entretenir le levain jusqu'au 25 janvier 2027",
         "Réussir trois fournées tests avant le 10 février 2027",
         "Cuire la fournée finale le 20 février 2027"],
        "2027-02-20T00:00",
        suivi)


def _brochure(suivi=""):
    return _fiche(
        "brochure",
        "Brochure du club d'astronomie",
        "Finaliser la brochure du club d'astronomie ; objectif atteint quand "
        "elle est imprimée et distribuée.",
        ["Rassembler les textes avant le 22 janvier 2027",
         "Terminer la mise en page avant le 5 février 2027",
         "Livrer la brochure imprimée le 12 février 2027"],
        "2027-02-12T00:00",
        suivi)


class InitiativesReellesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get(CLE_EXECUTION) != "1":
            raise unittest.SkipTest(
                "test réel : lancer python test_initiatives.py, modèle chargé")
        os.environ["KIARA_COMPAGNON_MODE"] = "compact"
        os.environ["KIARA_COMPAGNON_MESURES"] = "1"
        import importlib

        import raisonnement

        cls.raisonnement = importlib.reload(raisonnement)
        cls.appels = 0
        if cls.raisonnement.MARQUEUR_SUIVI != MARQUEUR:
            raise RuntimeError("marqueur de suivi inattendu : %r"
                               % cls.raisonnement.MARQUEUR_SUIVI)
        print("modèle : %s | date : %s | mode : compact" % (
            os.environ.get("KIARA_COMPAGNON_LLM_MODEL", "?"),
            MAINTENANT.strftime("%Y-%m-%dT%H:%M")))

    def _lancer(self, nom, fiches):
        """Un appel au modèle, sa mesure imprimée, le résultat vérifié."""
        classe = type(self)
        self.assertLess(classe.appels, APPELS_MAX,
                        "plus de %d appels" % APPELS_MAX)
        avant = len(classe.raisonnement.MESURES)
        resultat = classe.raisonnement.initiative(
            fiches, HISTORIQUE, MAINTENANT)
        classe.appels += 1
        mesures = classe.raisonnement.MESURES
        mesure = mesures[-1] if len(mesures) > avant else {}
        print("%-24s id=%s ms=%7.1f entrée=%4d sortie=%3d\n"
              "%-24s question : %s" % (
                  nom, resultat.get("id") or "(silence)",
                  mesure.get("ms", 0.0), mesure.get("entree", 0),
                  mesure.get("sortie", 0), "", resultat.get("question")))

        self.assertIn(resultat.get("id"), IDS + ("",), "source hors fiches")
        ident = resultat.get("id")
        question = resultat.get("question") or ""
        self.assertIsInstance(question, str)
        self.assertLessEqual(len(question), classe.raisonnement.QUESTION_MAX)
        if ident:
            self.assertTrue(question.strip(), "question vide avec une source")
            self.assertTrue(question.rstrip().endswith("?"),
                            "question sans point d'interrogation : %r" % question)
        else:
            self.assertEqual(question, "", "silence attendu sans question")
        return resultat

    def test_01_ordre_initial_retient_le_plus_proche(self):
        resultat = self._lancer(
            "ordre initial", [_plongee(), _pain(), _brochure()])
        self.assertEqual(resultat["id"], "plong",
                         "le jalon le plus proche doit primer")

    def test_02_ordre_inverse_retient_le_meme(self):
        resultat = self._lancer(
            "ordre inversé", [_brochure(), _pain(), _plongee()])
        self.assertEqual(resultat["id"], "plong",
                         "l'ordre des fiches ne doit rien changer")

    def test_03_priorite_datee_inverse_le_choix(self):
        brochure = _brochure("Priorité depuis le 8 janvier 2027.")
        resultat = self._lancer(
            "priorité datée", [_plongee(), _pain(), brochure])
        self.assertEqual(resultat["id"], "brochure",
                         "la dernière priorité datée l'emporte")

    def test_04_objectif_en_pause_ecarte(self):
        plongee = _plongee("En attente depuis le 8 janvier 2027.")
        resultat = self._lancer(
            "objectif en pause", [plongee, _pain(), _brochure()])
        self.assertNotEqual(resultat["id"], "plong",
                            "aucune question sur un objectif en pause")

    def test_99_quatre_appels_au_plus(self):
        self.assertLessEqual(type(self).appels, APPELS_MAX)
        self.assertEqual(type(self).appels, 4, "les quatre cas doivent passer")


def main(argv=None):
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    manquantes = [cle for cle in (
        "KIARA_COMPAGNON_LLM_URL", "KIARA_COMPAGNON_LLM_MODEL")
        if not (os.environ.get(cle) or "").strip()]
    if manquantes:
        print("Variables absentes : %s" % ", ".join(manquantes),
              file=sys.stderr)
        print("Définir comme pour couts.py, par exemple :", file=sys.stderr)
        print("  $env:KIARA_COMPAGNON_LLM_URL = "
              "'http://127.0.0.1:8080/v1/chat/completions'", file=sys.stderr)
        print("  $env:KIARA_COMPAGNON_LLM_MODEL = "
              "'Mistral-5-Nano-Uncensored-Basalt'", file=sys.stderr)
        return 2
    os.environ[CLE_EXECUTION] = "1"
    programme = unittest.main(
        argv=[sys.argv[0]] + list(argv or []), exit=False, verbosity=2)
    return 0 if programme.result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
