"""Tests des signaux de rythme (calme, ouvert), hors réseau et sans service.

Le modèle local est simulé : aucun service n'est lancé, aucune donnée réelle
n'est lue ni écrite. Le signal est revérifié côté Python, comme les fiches : une
preuve absente, étrangère au message ou placée dans une citation est refusée.
Tout calme validé est ensuite contrôlé à part (portée et fin), et la durée
retenue est celle du contrôleur, convertie sur l'horloge simulée. Toute
ouverture validée reçoit un second avis indépendant d'autorisation : seule une
invitation explicite à reprendre les initiatives la conserve.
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
MESSAGE = "Là, laisse-moi tranquille jusqu'à demain matin, ne me relance pas."
PREUVE = "laisse-moi tranquille"
MESSAGE_CITE = "Elle a dit « laisse-moi tranquille » hier, sans préciser."


class SignalTest(unittest.TestCase):
    """Validation directe du signal, sans modèle."""

    def test_calme_sans_duree_vaut_jusqu_a_reprise(self):
        signal = raisonnement._signal(
            {"rythme": "calme", "preuve": PREUVE}, MESSAGE)
        self.assertEqual(signal, {"rythme": "calme", "minutes": 0})

    def test_calme_avec_duree_explicite(self):
        signal = raisonnement._signal(
            {"rythme": "calme", "minutes": 180, "preuve": PREUVE}, MESSAGE)
        self.assertEqual(signal, {"rythme": "calme", "minutes": 180})

    def test_ouvert_sans_duree_vaut_soixante(self):
        signal = raisonnement._signal(
            {"rythme": "ouvert", "preuve": PREUVE}, MESSAGE)
        self.assertEqual(
            signal, {"rythme": "ouvert", "minutes": raisonnement.OUVERT_MINUTES})

    def test_ouvert_avec_duree_explicite(self):
        signal = raisonnement._signal(
            {"rythme": "ouvert", "minutes": 45, "preuve": PREUVE}, MESSAGE)
        self.assertEqual(signal, {"rythme": "ouvert", "minutes": 45})

    def test_ouvert_zero_revient_au_defaut(self):
        signal = raisonnement._signal(
            {"rythme": "ouvert", "minutes": 0, "preuve": PREUVE}, MESSAGE)
        self.assertEqual(signal["minutes"], raisonnement.OUVERT_MINUTES)

    def test_bornes_de_duree(self):
        for minutes in (0, 1, raisonnement.MINUTES_MAX):
            signal = raisonnement._signal(
                {"rythme": "calme", "minutes": minutes, "preuve": PREUVE},
                MESSAGE)
            self.assertEqual(signal["minutes"], minutes)
        for minutes in (-1, raisonnement.MINUTES_MAX + 1, True, "30", 12.5):
            signal = raisonnement._signal(
                {"rythme": "calme", "minutes": minutes, "preuve": PREUVE},
                MESSAGE)
            self.assertEqual(signal, {})

    def test_preuve_absente_ou_etrangere_refusee(self):
        for preuve in ("", "extrait absent du message"):
            signal = raisonnement._signal(
                {"rythme": "calme", "preuve": preuve}, MESSAGE)
            self.assertEqual(signal, {})

    def test_preuve_dans_une_citation_refusee(self):
        signal = raisonnement._signal(
            {"rythme": "calme", "preuve": PREUVE}, MESSAGE_CITE)
        self.assertEqual(signal, {})

    def test_preuve_avec_guillemets_refusee(self):
        signal = raisonnement._signal(
            {"rythme": "calme", "preuve": '"%s"' % PREUVE}, MESSAGE)
        self.assertEqual(signal, {})

    def test_rythme_neutre_explicite_sans_duree_ni_preuve(self):
        signal = raisonnement._signal(
            {"rythme": "neutre", "minutes": 10, "preuve": PREUVE}, MESSAGE)
        self.assertEqual(signal, {"rythme": "neutre"})

    def test_rythme_inconnu_sans_cle(self):
        for rythme in ("", "silence", "calm"):
            signal = raisonnement._signal(
                {"rythme": rythme, "minutes": 10, "preuve": PREUVE}, MESSAGE)
            self.assertEqual(signal, {})


class SchemaTest(unittest.TestCase):
    """Les deux variantes exigent le signal, sans changer le contrat public."""

    def test_schema_obligatoire_et_borne_dans_les_deux_modes(self):
        for compact in (False, True):
            schema = raisonnement._schema_interpretation([], compact)
            proprietes = schema["properties"]
            self.assertEqual(
                schema["required"],
                ["reponse", "propositions", "rythme", "minutes", "preuve"])
            self.assertEqual(
                proprietes["rythme"]["enum"], list(raisonnement.RYTHMES))
            self.assertEqual(proprietes["minutes"]["minimum"], 0)
            self.assertEqual(
                proprietes["minutes"]["maximum"], raisonnement.MINUTES_MAX)
            self.assertEqual(
                proprietes["preuve"]["maxLength"], raisonnement.PREUVE_MAX)

    def test_consignes_annoncent_le_signal_dans_les_deux_modes(self):
        for consigne, compact in ((raisonnement.CONSIGNE_INTERPRETER, False),
                                  (raisonnement.CONSIGNE_COMPACTE, True)):
            texte = consigne.casefold()
            self.assertIn("calme", texte)
            self.assertIn("ouvert", texte)
            self.assertIn("10080", texte)
            self.assertIn("signal de rythme", texte)
            self.assertIn("citation", texte)
            self.assertNotIn("facultatif", texte)
            # Défaut neutre annoncé, durée bornée et preuve exigée.
            self.assertIn("neutre", texte)
            self.assertIn("minutes 0", texte)
            self.assertIn("preuve vide", texte)
            self.assertIn("preuve", texte)
            # Les trois clés du signal sont réellement obligatoires.
            schema = raisonnement._schema_interpretation([], compact)
            for cle in ("rythme", "minutes", "preuve"):
                self.assertIn(cle, schema["properties"])
                self.assertIn(cle, schema["required"])
            self.assertIn("neutre", schema["properties"]["rythme"]["enum"])
        self.assertLess(len(raisonnement.CONSIGNE_COMPACTE), 2600)

    def test_consigne_compacte_explicite_sur_les_durees(self):
        texte = raisonnement.CONSIGNE_COMPACTE
        self.assertIn("calme sans", texte)
        self.assertIn("0 jusqu'à autorisation", texte)
        self.assertIn("ouvert = 60", texte)
        self.assertIn("jamais une fiche", texte)
        self.assertLess(len(texte), 2600)
        # Les deux signaux prouvés sans durée rendent bien 0 et 60.
        for rythme, minutes in (
                ("calme", 0), ("ouvert", 60)):
            signal = raisonnement._signal(
                {"rythme": rythme, "preuve": PREUVE}, MESSAGE)
            self.assertEqual(signal, {"rythme": rythme, "minutes": minutes})

    def test_schema_portee_strict_et_consigne_breve(self):
        schema = raisonnement._schema_portee()
        self.assertEqual(schema["required"], ["portee", "fin", "reponse"])
        self.assertEqual(
            schema["properties"]["portee"]["enum"], list(raisonnement.PORTEES))
        self.assertEqual(schema["properties"]["fin"]["type"], "string")
        self.assertEqual(schema["properties"]["reponse"]["type"], "string")
        self.assertEqual(
            schema["properties"]["reponse"]["maxLength"],
            raisonnement.REPONSE_PORTEE_MAX)
        self.assertFalse(schema["additionalProperties"])
        texte = raisonnement.CONSIGNE_PORTEE.casefold()
        for portee in raisonnement.PORTEES:
            self.assertIn(portee, texte)
        self.assertIn("message", texte)
        self.assertIn("fin", texte)
        self.assertIn("+n", texte)
        self.assertIn("date de fin", texte)
        # Le champ reponse est annoncé, rempli seulement pour « aucune ».
        self.assertIn('"reponse"', texte)
        self.assertIn("sans question", texte)
        self.assertLess(len(raisonnement.CONSIGNE_PORTEE), 900)

    def test_consigne_portee_precise_les_formes_de_fin(self):
        texte = raisonnement.CONSIGNE_PORTEE.casefold()
        # Fin vide sans durée, durée relative sans unité, heure de fin locale,
        # et aucune soustraction de dates demandée au modèle.
        self.assertIn("chaîne vide si aucune durée demandée", texte)
        self.assertIn("nombre entier de minutes, sans unité", texte)
        self.assertIn("heure de fin", texte)
        self.assertIn("ne calcule pas la différence entre deux dates", texte)
        self.assertNotIn("écart", texte)

    def test_schema_autorisation_strict_et_consigne_distincte(self):
        schema = raisonnement._schema_autorisation()
        self.assertEqual(schema["required"], ["autorisation"])
        self.assertEqual(
            schema["properties"]["autorisation"]["enum"],
            list(raisonnement.AUTORISATIONS))
        self.assertEqual(
            schema["properties"]["autorisation"]["type"], "string")
        self.assertFalse(schema["additionalProperties"])
        texte = raisonnement.CONSIGNE_AUTORISATION.casefold()
        self.assertIn("oui", texte)
        self.assertIn("non", texte)
        self.assertIn("message", texte)
        self.assertIn("initiatives", texte)
        self.assertIn("questions", texte)
        self.assertIn("disponibilité", texte)
        self.assertIn("tiers", texte)
        self.assertNotIn("exemple", texte)
        self.assertNotEqual(
            raisonnement.CONSIGNE_AUTORISATION, raisonnement.CONSIGNE_PORTEE)
        self.assertLess(len(raisonnement.CONSIGNE_AUTORISATION), 900)


class MinutesFinTest(unittest.TestCase):
    """La fin annoncée est convertie en minutes sur l'horloge simulée."""

    def test_durees_relatives_acceptees_et_bornees(self):
        for fin, minutes in (("+1", 1), ("+120", 120),
                             ("+%d" % raisonnement.MINUTES_MAX,
                              raisonnement.MINUTES_MAX)):
            self.assertEqual(raisonnement._minutes_fin(fin, MOMENT), minutes)
        for fin in ("+0", "+%d" % (raisonnement.MINUTES_MAX + 1), "+1.5",
                    "+hier", "120", "", "   "):
            self.assertIsNone(raisonnement._minutes_fin(fin, MOMENT))

    def test_durees_relatives_avec_unite_acceptees(self):
        for fin, minutes in (("+1 minute", 1), ("+30 min", 30),
                             ("+120 minutes", 120), ("+45 minutes", 45),
                             ("+%d minutes" % raisonnement.MINUTES_MAX,
                              raisonnement.MINUTES_MAX)):
            self.assertEqual(raisonnement._minutes_fin(fin, MOMENT), minutes)

    def test_durees_ambigues_ou_hors_bornes_refusees(self):
        for fin in ("+0 minutes", "+0 min",
                    "+%d minutes" % (raisonnement.MINUTES_MAX + 1),
                    "+1.5 minutes", "+30 Minutes", "+30 MIN",
                    "+30 minutes environ", "+30 heures", "+30 s", "+30 m",
                    "+30 minute environ", "30 minutes", "30 min",
                    "minutes", "+ minutes", "+hier minutes",
                    "+\uff13\uff10 minutes", "+30minute et plus"):
            self.assertIsNone(raisonnement._minutes_fin(fin, MOMENT))

    def test_dates_locales_acceptees_et_bornees(self):
        self.assertEqual(
            raisonnement._minutes_fin("2026-12-21T09:01", MOMENT), 1)
        self.assertEqual(
            raisonnement._minutes_fin("2026-12-22T09:00", MOMENT), 1440)
        for fin in ("2026-12-21T08:59", "2026-12-21T09:00", "2026-12-22",
                    "2026-12-29T09:01", "demain matin"):
            self.assertIsNone(raisonnement._minutes_fin(fin, MOMENT))


class PorteeStricteTest(unittest.TestCase):
    """Le contrôleur doit rendre une portée connue, une fin et une réponse."""

    def test_portee_et_fin_valides(self):
        with mock.patch.object(
                raisonnement, "_demander",
                return_value=json.dumps({"portee": "ciblee", "fin": "+30"})):
            self.assertEqual(
                raisonnement._portee(MESSAGE, MOMENT), ("ciblee", "+30", ""))
        with mock.patch.object(
                raisonnement, "_demander",
                return_value=json.dumps(
                    {"portee": "aucune", "fin": "",
                     "reponse": "Je te laisse tranquille."},
                    ensure_ascii=False)):
            self.assertEqual(
                raisonnement._portee(MESSAGE, MOMENT),
                ("aucune", "", "Je te laisse tranquille."))

    def test_reponses_inexploitables_refusees(self):
        for reponse in ({"portee": "globale"},
                        {"portee": "tous", "fin": ""},
                        {"portee": "globale", "fin": 30},
                        {"portee": "globale", "fin": None},
                        {"portee": "aucune", "fin": "", "reponse": 30}):
            with mock.patch.object(
                    raisonnement, "_demander",
                    return_value=json.dumps(reponse)):
                with self.assertRaises(RuntimeError):
                    raisonnement._portee(MESSAGE, MOMENT)


class AutorisationStricteTest(unittest.TestCase):
    """Le second avis rend une autorisation connue, ou une erreur explicite."""

    def test_oui_et_non_acceptes(self):
        for valeur in raisonnement.AUTORISATIONS:
            with mock.patch.object(
                    raisonnement, "_demander",
                    return_value=json.dumps({"autorisation": valeur})):
                self.assertEqual(
                    raisonnement._autorisation(MESSAGE, MOMENT), valeur)

    def test_reponses_inexploitables_refusees(self):
        for reponse in ({}, {"autorisation": "peut-être"},
                        {"autorisation": True}, {"autorisation": None},
                        {"portee": "globale", "fin": ""}, []):
            with mock.patch.object(
                    raisonnement, "_demander",
                    return_value=json.dumps(reponse)):
                with self.assertRaises(RuntimeError):
                    raisonnement._autorisation(MESSAGE, MOMENT)


class HistoriqueTest(unittest.TestCase):
    """Le contexte local de l'Atelier accompagne l'appel sans devenir un message."""

    def test_contexte_local_rendu_dans_les_deux_variantes(self):
        historique = [
            {"role": "user", "texte": "Bonjour."},
            {"role": "contexte", "texte": "Silence en cours."},
        ]
        for rendu in (raisonnement._historique_texte(historique),
                      raisonnement._historique_compact(historique)):
            self.assertIn("utilisateur: Bonjour.", rendu)
            self.assertIn(
                "contexte (pas un message) : Silence en cours.", rendu)


class InterpreterTest(unittest.TestCase):
    """Contrat public : clés habituelles, plus le signal prouvé s'il existe."""

    def setUp(self):
        self._env = mock.patch.dict(
            os.environ, {"KIARA_COMPAGNON_MODE": raisonnement.MODE_COMPACT})
        self._env.start()
        self.addCleanup(self._env.stop)
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    def _appeler(self, reponse, message=MESSAGE, portee="globale", fin="",
                 autorisation="oui", panne=None):
        appels = []

        def demander(consigne, contenu, schema, nom):
            appels.append({
                "nom": nom, "consigne": consigne, "contenu": contenu,
                "schema": schema})
            if nom == "portee":
                if panne is not None:
                    raise panne
                if "autorisation" in schema["properties"]:
                    return json.dumps({"autorisation": autorisation})
                return json.dumps(
                    {"portee": portee, "fin": fin}, ensure_ascii=False)
            return json.dumps(reponse, ensure_ascii=False)

        with mock.patch.object(raisonnement, "_demander", side_effect=demander):
            resultat = raisonnement.interpreter(message, [], [], MOMENT)
        self.appels = appels
        self.assertEqual(appels[0]["nom"], "interpretation")
        self.assertIn("rythme", appels[0]["schema"]["properties"])
        return resultat

    def test_signal_ajoute_aux_cles_habituelles(self):
        for mode in (raisonnement.MODE_COMPACT, raisonnement.MODE_REFERENCE):
            with mock.patch.dict(
                    os.environ, {"KIARA_COMPAGNON_MODE": mode}):
                resultat = self._appeler({
                    "reponse": "D'accord, je te laisse tranquille.",
                    "propositions": [],
                    "rythme": "calme",
                    "preuve": PREUVE,
                })
            self.assertEqual(resultat["rythme"], "calme")
            self.assertEqual(resultat["minutes"], 0)
            self.assertEqual(resultat["propositions"], [])
            self.assertTrue(resultat["reponse"])

    def test_signal_pur_n_est_pas_une_fiche(self):
        resultat = self._appeler({
            "reponse": "Je reprends les questions quand tu veux.",
            "propositions": [],
            "rythme": "ouvert",
            "minutes": 90,
            "preuve": PREUVE,
        })
        self.assertEqual(resultat["propositions"], [])
        self.assertEqual(resultat["rythme"], "ouvert")
        self.assertEqual(resultat["minutes"], 90)

    def test_signal_sans_preuve_valable_ignore(self):
        resultat = self._appeler({
            "reponse": "Entendu.",
            "propositions": [],
            "rythme": "calme",
            "preuve": "phrase absente",
        })
        self.assertEqual(set(resultat), {"reponse", "propositions"})

    def test_signal_cite_ignore(self):
        resultat = self._appeler({
            "reponse": "Je note.",
            "propositions": [],
            "rythme": "calme",
            "preuve": PREUVE,
        }, MESSAGE_CITE)
        self.assertEqual(set(resultat), {"reponse", "propositions"})

    def test_duree_invalide_ignore_le_signal(self):
        resultat = self._appeler({
            "reponse": "D'accord.",
            "propositions": [],
            "rythme": "calme",
            "minutes": raisonnement.MINUTES_MAX + 1,
            "preuve": PREUVE,
        })
        self.assertEqual(set(resultat), {"reponse", "propositions"})
        self.assertEqual(resultat["reponse"], "D'accord.")

    def test_schema_obligatoire_neutre_complet(self):
        resultat = self._appeler({
            "reponse": "D'accord.",
            "propositions": [],
            "rythme": "neutre",
            "minutes": 0,
            "preuve": "",
        })
        self.assertEqual(resultat["rythme"], "neutre")
        self.assertNotIn("minutes", resultat)

    def test_rythme_neutre_explicite_sans_duree(self):
        resultat = self._appeler({
            "reponse": "Très bien.",
            "propositions": [],
            "rythme": "neutre",
        })
        self.assertEqual(resultat["rythme"], "neutre")
        self.assertNotIn("minutes", resultat)
        self.assertEqual(resultat["propositions"], [])

    def test_ancien_contrat_sans_signal_inchange(self):
        resultat = self._appeler({
            "reponse": "Oui, c'est noté.",
            "propositions": [],
        })
        self.assertEqual(set(resultat), {"reponse", "propositions"})


class ControleCalmeTest(unittest.TestCase):
    """Tout calme validé passe un contrôle de portée et de fin, message seul."""

    def setUp(self):
        self._env = mock.patch.dict(
            os.environ, {"KIARA_COMPAGNON_MODE": raisonnement.MODE_COMPACT})
        self._env.start()
        self.addCleanup(self._env.stop)
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    def _appeler(self, reponse, message=MESSAGE, portee="globale", fin="",
                 autorisation="oui", panne=None, reponse_portee=None):
        appels = []

        def demander(consigne, contenu, schema, nom):
            appels.append({
                "nom": nom, "consigne": consigne, "contenu": contenu,
                "schema": schema})
            if nom == "portee":
                if panne is not None:
                    raise panne
                if "autorisation" in schema["properties"]:
                    return json.dumps({"autorisation": autorisation})
                donnees = {"portee": portee, "fin": fin}
                if reponse_portee is not None:
                    donnees["reponse"] = reponse_portee
                return json.dumps(donnees, ensure_ascii=False)
            return json.dumps(reponse, ensure_ascii=False)

        with mock.patch.object(raisonnement, "_demander", side_effect=demander):
            resultat = raisonnement.interpreter(message, [], [], MOMENT)
        self.appels = appels
        self.assertEqual(appels[0]["nom"], "interpretation")
        return resultat

    def _calme(self, propositions=None, minutes=None):
        donnees = {
            "reponse": "D'accord, je te laisse tranquille.",
            "propositions": list(propositions or []),
            "rythme": "calme",
            "preuve": PREUVE,
        }
        if minutes is not None:
            donnees["minutes"] = minutes
        return donnees

    def _fiche(self, preuve, titre):
        return {
            "type": "autre", "titre": titre, "contenu": "Contenu mémorisé.",
            "etapes": [], "echeance": "", "cible": "", "arbitrage": "",
            "preuve": preuve, "attribution": "utilisateur",
        }

    def test_controleur_recoit_message_seul_et_instant_local(self):
        self._appeler(self._calme(), portee="globale", fin="+30")
        self.assertEqual(
            [appel["nom"] for appel in self.appels],
            ["interpretation", "portee"])
        controle = self.appels[1]
        self.assertIn(MESSAGE, controle["contenu"])
        self.assertIn("2026-12-21T09:00", controle["contenu"])
        self.assertIn("2026-12-22", controle["contenu"])
        self.assertNotIn("Fiches", controle["contenu"])
        self.assertNotIn("Historique", controle["contenu"])
        self.assertEqual(controle["consigne"], raisonnement.CONSIGNE_PORTEE)
        self.assertEqual(controle["schema"], raisonnement._schema_portee())

    def test_globale_sans_fin_garde_le_silence_indefini(self):
        resultat = self._appeler(self._calme(), portee="globale", fin="")
        self.assertEqual(resultat["rythme"], "calme")
        self.assertEqual(resultat["minutes"], 0)

    def test_duree_relative_du_controleur_est_retenue(self):
        resultat = self._appeler(self._calme(), portee="globale", fin="+120")
        self.assertEqual(resultat["rythme"], "calme")
        self.assertEqual(resultat["minutes"], 120)

    def test_duree_relative_avec_unite_du_controleur_est_retenue(self):
        for fin, minutes in (("+30 minutes", 30), ("+90 min", 90),
                             ("+1 minute", 1)):
            resultat = self._appeler(
                self._calme(), portee="globale", fin=fin)
            self.assertEqual(resultat["rythme"], "calme")
            self.assertEqual(resultat["minutes"], minutes)

    def test_duree_relative_ambigue_refusee_et_rythme_inchange(self):
        for fin in ("+30 heures", "+30 minutes environ", "30 minutes",
                    "+0 minutes"):
            resultat = self._appeler(
                self._calme([self._fiche("ne me relance pas", "Relances")]),
                portee="globale", fin=fin)
            self.assertNotIn("rythme", resultat)
            self.assertNotIn("minutes", resultat)
            self.assertEqual(
                resultat["reponse"], raisonnement.AVERTISSEMENT_PORTEE)
            self.assertEqual(
                [p["titre"] for p in resultat["propositions"]], ["Relances"])

    def test_fin_au_lendemain_convertie_en_minutes(self):
        resultat = self._appeler(
            self._calme(), portee="globale", fin="2026-12-22T09:00")
        self.assertEqual(resultat["rythme"], "calme")
        self.assertEqual(resultat["minutes"], 1440)

    def test_duree_inventee_remplacee_par_celle_du_controleur(self):
        resultat = self._appeler(
            self._calme(minutes=180), portee="globale", fin="+120")
        self.assertEqual(resultat["minutes"], 120)

    def test_fin_invalide_refusee_et_rythme_inchange(self):
        for fin in ("demain matin", "2026-12-21T08:00", "2026-12-21T09:00",
                    "+0", "+%d" % (raisonnement.MINUTES_MAX + 1),
                    "2026-12-29T09:01"):
            resultat = self._appeler(
                self._calme([self._fiche("ne me relance pas", "Relances")]),
                portee="globale", fin=fin)
            self.assertNotIn("rythme", resultat)
            self.assertNotIn("minutes", resultat)
            self.assertEqual(
                resultat["reponse"], raisonnement.AVERTISSEMENT_PORTEE)
            self.assertEqual(
                [p["titre"] for p in resultat["propositions"]], ["Relances"])

    def test_fin_vide_avec_duree_initiale_non_nulle_avertit(self):
        resultat = self._appeler(
            self._calme(minutes=180), portee="globale", fin="")
        self.assertNotIn("rythme", resultat)
        self.assertNotIn("minutes", resultat)
        self.assertEqual(resultat["reponse"], raisonnement.AVERTISSEMENT_PORTEE)

    def test_ciblee_retire_le_signal_et_invite_a_classer(self):
        proposition = self._fiche(PREUVE, "Silence")
        autre = self._fiche("jusqu'à demain matin", "Échéance")
        resultat = self._appeler(
            self._calme([proposition, autre]), portee="ciblee")
        self.assertNotIn("rythme", resultat)
        self.assertEqual(resultat["reponse"], raisonnement.INVITATION_CLASSER)
        self.assertEqual(
            [p["titre"] for p in resultat["propositions"]], ["Échéance"])

    def test_aucune_sans_reponse_ancienne_sortie_repond_d_accord(self):
        resultat = self._appeler(
            self._calme([self._fiche(PREUVE, "Silence")]), portee="aucune")
        self.assertNotIn("rythme", resultat)
        self.assertEqual(resultat["reponse"], raisonnement.REPONSE_AUCUNE)
        self.assertEqual(resultat["propositions"], [])

    def test_aucune_reponse_utile_du_controleur_est_retenue(self):
        resultat = self._appeler(
            self._calme([self._fiche(PREUVE, "Silence")]), portee="aucune",
            reponse_portee="Très bien, merci de me l'avoir dit.")
        self.assertNotIn("rythme", resultat)
        self.assertEqual(
            resultat["reponse"], "Très bien, merci de me l'avoir dit.")
        self.assertEqual(resultat["propositions"], [])

    def test_aucune_reponse_inutilisable_remplacee_par_un_accuse(self):
        for reponse_portee in (
                "Tu veux que je te rappelle demain ?",
                "Le champ reponse est vide.",
                "Je garde le rythme actuel.",
                "D'accord, je te laisse tranquille."):
            resultat = self._appeler(
                self._calme(), portee="aucune",
                reponse_portee=reponse_portee)
            self.assertNotIn("rythme", resultat)
            self.assertEqual(resultat["reponse"], raisonnement.REPONSE_AUCUNE)

    def test_panne_du_controleur_ne_retient_pas_le_silence_et_previent(self):
        resultat = self._appeler(
            self._calme([self._fiche("ne me relance pas", "Relances")]),
            panne=RuntimeError("modèle local injoignable"))
        self.assertNotIn("rythme", resultat)
        self.assertNotIn("minutes", resultat)
        self.assertEqual(len(resultat["propositions"]), 1)
        self.assertEqual(resultat["propositions"][0]["titre"], "Relances")
        self.assertEqual(resultat["reponse"], raisonnement.AVERTISSEMENT_PORTEE)

    def test_controle_pour_tout_calme_valide_meme_avec_duree(self):
        for minutes in (None, 0, 180):
            self._appeler(self._calme(minutes=minutes), fin="+90")
            self.assertEqual(
                [appel["nom"] for appel in self.appels],
                ["interpretation", "portee"])

    def test_controle_non_appele_pour_neutre_ou_signal_invalide(self):
        cas = (
            {"reponse": "Bien.", "propositions": [], "rythme": "neutre",
             "minutes": 0, "preuve": ""},
            {"reponse": "Bien.", "propositions": [], "rythme": "neutre"},
            {"reponse": "Bien.", "propositions": [], "rythme": "calme",
             "preuve": "phrase absente"},
            {"reponse": "Bien.", "propositions": []},
        )
        for donnees in cas:
            self._appeler(donnees)
            self.assertEqual(
                [appel["nom"] for appel in self.appels], ["interpretation"])

    def test_ancien_contrat_sans_signal_sans_controle(self):
        self._appeler({"reponse": "Oui, c'est noté.", "propositions": []})
        self.assertEqual(
            [appel["nom"] for appel in self.appels], ["interpretation"])


class ControleOuvertTest(unittest.TestCase):
    """Toute ouverture validée reçoit un second avis indépendant, message seul."""

    MESSAGE_OUVERT = (
        "Reprends tes questions quand tu veux, et note que je déménage à Lyon"
        " en mars.")
    PREUVE_OUVERTE = "Reprends tes questions"
    PREUVE_FAIT = "je déménage à Lyon"

    def setUp(self):
        self._env = mock.patch.dict(
            os.environ, {"KIARA_COMPAGNON_MODE": raisonnement.MODE_COMPACT})
        self._env.start()
        self.addCleanup(self._env.stop)
        self._reseau = mock.patch.object(
            raisonnement, "_demander",
            side_effect=AssertionError("appel réseau interdit en test"))
        self._reseau.start()
        self.addCleanup(self._reseau.stop)

    def _appeler(self, reponse, message=MESSAGE_OUVERT, autorisation="oui",
                 brute=None, panne=None):
        appels = []

        def demander(consigne, contenu, schema, nom):
            appels.append({
                "nom": nom, "consigne": consigne, "contenu": contenu,
                "schema": schema})
            if nom == "portee":
                if panne is not None:
                    raise panne
                if brute is not None:
                    return brute
                return json.dumps({"autorisation": autorisation})
            return json.dumps(reponse, ensure_ascii=False)

        with mock.patch.object(raisonnement, "_demander", side_effect=demander):
            resultat = raisonnement.interpreter(message, [], [], MOMENT)
        self.appels = appels
        self.assertEqual(appels[0]["nom"], "interpretation")
        return resultat

    def _ouvert(self, propositions=None, minutes=None):
        donnees = {
            "reponse": "D'accord, je reprends mes questions quand tu veux.",
            "propositions": list(propositions or []),
            "rythme": "ouvert",
            "preuve": self.PREUVE_OUVERTE,
        }
        if minutes is not None:
            donnees["minutes"] = minutes
        return donnees

    def _fiche(self, preuve, titre):
        return {
            "type": "autre", "titre": titre, "contenu": "Contenu mémorisé.",
            "etapes": [], "echeance": "", "cible": "", "arbitrage": "",
            "preuve": preuve, "attribution": "utilisateur",
        }

    def test_second_avis_recoit_message_seul_et_instant_local(self):
        self._appeler(self._ouvert())
        self.assertEqual(
            [appel["nom"] for appel in self.appels],
            ["interpretation", "portee"])
        controle = self.appels[1]
        self.assertIn(self.MESSAGE_OUVERT, controle["contenu"])
        self.assertIn("2026-12-21T09:00", controle["contenu"])
        self.assertNotIn("Fiches", controle["contenu"])
        self.assertNotIn("Historique", controle["contenu"])
        self.assertEqual(
            controle["consigne"], raisonnement.CONSIGNE_AUTORISATION)
        self.assertEqual(
            controle["schema"], raisonnement._schema_autorisation())

    def test_oui_conserve_le_signal_et_les_minutes(self):
        resultat = self._appeler(self._ouvert(minutes=90), autorisation="oui")
        self.assertEqual(resultat["rythme"], "ouvert")
        self.assertEqual(resultat["minutes"], 90)
        self.assertTrue(resultat["reponse"])

    def test_oui_sans_duree_vaut_soixante(self):
        resultat = self._appeler(self._ouvert(), autorisation="oui")
        self.assertEqual(resultat["rythme"], "ouvert")
        self.assertEqual(resultat["minutes"], raisonnement.OUVERT_MINUTES)

    def test_non_retire_le_signal_et_repond_sobrement(self):
        resultat = self._appeler(self._ouvert(minutes=90), autorisation="non")
        self.assertNotIn("rythme", resultat)
        self.assertNotIn("minutes", resultat)
        self.assertEqual(
            resultat["reponse"], raisonnement.REPONSE_REFUS_AUTORISATION)
        self.assertNotIn("?", resultat["reponse"])

    def test_non_retire_seulement_la_preuve_ecartee(self):
        proposition = self._fiche(self.PREUVE_OUVERTE, "Ouverture")
        autre = self._fiche(self.PREUVE_FAIT, "Déménagement")
        resultat = self._appeler(
            self._ouvert([proposition, autre]), autorisation="non")
        self.assertNotIn("rythme", resultat)
        self.assertEqual(
            [p["titre"] for p in resultat["propositions"]], ["Déménagement"])
        self.assertEqual(
            [p["preuve"] for p in resultat["propositions"]],
            [self.PREUVE_FAIT])

    def test_non_sans_proposition_garde_une_liste_vide(self):
        resultat = self._appeler(self._ouvert(), autorisation="non")
        self.assertEqual(resultat["propositions"], [])

    def test_panne_preserve_l_etat_et_previent(self):
        resultat = self._appeler(
            self._ouvert([self._fiche(self.PREUVE_OUVERTE, "Reprise")]),
            panne=RuntimeError("modèle local injoignable"))
        self.assertNotIn("rythme", resultat)
        self.assertNotIn("minutes", resultat)
        self.assertEqual(len(resultat["propositions"]), 1)
        self.assertEqual(resultat["propositions"][0]["titre"], "Reprise")
        self.assertEqual(
            resultat["propositions"][0]["preuve"], self.PREUVE_OUVERTE)
        self.assertEqual(
            resultat["reponse"], raisonnement.AVERTISSEMENT_AUTORISATION)

    def test_json_invalide_preserve_l_etat_et_previent(self):
        for brute in (json.dumps({"autorisation": "peut-être"}),
                      json.dumps([]), "pas un JSON"):
            resultat = self._appeler(self._ouvert(minutes=45), brute=brute)
            self.assertNotIn("rythme", resultat)
            self.assertNotIn("minutes", resultat)
            self.assertEqual(
                resultat["reponse"], raisonnement.AVERTISSEMENT_AUTORISATION)

    def test_aucun_appel_pour_neutre_ou_signal_invalide(self):
        cas = (
            {"reponse": "Bien.", "propositions": [], "rythme": "neutre",
             "minutes": 0, "preuve": ""},
            {"reponse": "Bien.", "propositions": [], "rythme": "ouvert",
             "preuve": "phrase absente"},
            {"reponse": "Bien.", "propositions": []},
        )
        for donnees in cas:
            self._appeler(donnees)
            self.assertEqual(
                [appel["nom"] for appel in self.appels], ["interpretation"])

    def test_ouvert_invalide_garde_la_reponse_du_modele(self):
        resultat = self._appeler({
            "reponse": "Entendu.",
            "propositions": [],
            "rythme": "ouvert",
            "preuve": "phrase absente",
        })
        self.assertEqual(set(resultat), {"reponse", "propositions"})
        self.assertEqual(resultat["reponse"], "Entendu.")


if __name__ == "__main__":
    unittest.main()
