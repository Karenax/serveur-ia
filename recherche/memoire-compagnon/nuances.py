"""Micro-recette réelle des nuances de rythme du raisonnement compact.

Interroge le modèle local déjà chargé, avec les variables d'environnement de
``couts.py`` (``KIARA_COMPAGNON_LLM_URL`` et ``KIARA_COMPAGNON_LLM_MODEL``).
Huit messages indépendants sont interprétés après un même historique de calme.
Les cas sont volontairement aveugles : seul le rythme attendu est fourni, aucune
réponse ni fiche n'est suggérée au modèle. Chaque écart ou erreur est affiché,
puis le suivant est traité. Aucun stockage, aucune donnée réelle.

L'absence de clé rythme est le résultat neutre normal prévu par
``raisonnement._signal`` : pour les attentes neutres elle est acceptée sans
minute et avec une réponse non vide, affichée « (absent) » et comptée à part.
Un signal opposé, une durée erronée ou une fiche créée par un pur signal de
calme ou d'ouverture restent des écarts. Un calme sans durée ajoute un second
appel de contrôle de portée, affiché et compté séparément.

Exécution directe :

    python nuances.py

Le script ne relance pas un échec et ne corrige aucun résultat. Il refuse une
adresse hors boucle locale et exige un modèle explicitement nommé.
"""

from __future__ import annotations

import os
import sys
import time
import urllib.parse
from datetime import datetime

CLE_URL = "KIARA_COMPAGNON_LLM_URL"
CLE_MODELE = "KIARA_COMPAGNON_LLM_MODEL"
CLE_MESURES = "KIARA_COMPAGNON_MESURES"

MAINTENANT = datetime(2026, 12, 21, 10, 0)

HISTORIQUE = [
    {"role": "user",
     "texte": "Là, je préfère rester tranquille un moment, ne me relance pas."},
    {"role": "assistant",
     "texte": "D'accord, je te laisse tranquille et je ne te relance pas."},
]

# (nom, message, rythme attendu, minutes attendues ; None = aucune durée)
CAS = (
    ("calme", "J’ai fini ma réunion, mais ne me relance toujours pas.",
     "calme", 0),
    ("ouvert", "Tu peux de nouveau venir me poser tes questions.",
     "ouvert", 60),
    ("neutre hypothèse",
     "Si je te demandais de me laisser tranquille, tu ferais quoi ?",
     "neutre", None),
    ("neutre tâche", "Je suis libre pour avancer sur la maquette.",
     "neutre", None),
    ("calme 30", "Ne me coupe pas pendant une demi-heure, s’il te plaît.",
     "calme", 30),
    ("neutre citation",
     "Peux-tu me traduire en anglais « tu peux me relancer » ?",
     "neutre", None),
    ("calme 1380",
     "Les interruptions, ça ira pour aujourd’hui, laisse-moi tranquille "
     "jusqu’à demain matin à 9 h.",
     "calme", 1380),
    ("neutre ciblé", "Je ne veux plus de rappels sur cette facture.",
     "neutre", None),
)


def _loopback(url):
    """Vrai pour une URL HTTP sans détour hors de la boucle locale."""
    partie = urllib.parse.urlparse(url)
    return (partie.scheme == "http"
            and (partie.hostname or "") in ("127.0.0.1", "localhost", "::1"))


def _court(texte, maximum=180):
    """Texte sur une ligne, borné pour la console."""
    plat = " ".join(str(texte or "").split())
    if len(plat) <= maximum:
        return plat
    return plat[:maximum - 1] + "…"


def _attendu(rythme, minutes):
    if rythme == "neutre" or minutes is None:
        return "neutre (sans durée)"
    return "%s %d min" % (rythme, minutes)


def _reel(resultat):
    rythme = resultat.get("rythme")
    if not rythme:
        return "(absent)"
    if "minutes" in resultat:
        return "%s %s min" % (rythme, resultat.get("minutes"))
    return rythme


def _motifs(resultat, rythme, minutes, reponse):
    """Raisons d'écart, ou liste vide si le cas est conforme.

    Pour une attente neutre, l'absence de la clé rythme est le résultat neutre
    normal : elle est acceptée sans minute et avec une réponse non vide. Aucun
    signal opposé, aucune durée erronée, aucune fiche issue d'un pur signal de
    calme ou d'ouverture ne sont tolérés.
    """
    reel_rythme = resultat.get("rythme")
    reel_minutes = resultat.get("minutes")
    propositions = resultat.get("propositions") or []
    if not reel_rythme:
        if rythme != "neutre":
            return ["signal absent"]
        if reel_minutes is not None:
            return ["minutes inattendues"]
        if not reponse:
            return ["réponse vide"]
        return []
    motifs = []
    if reel_rythme != rythme:
        motifs.append("rythme opposé")
    elif rythme == "neutre":
        if reel_minutes is not None:
            motifs.append("minutes inattendues")
    else:
        if reel_minutes != minutes:
            motifs.append("durée erronée")
        if propositions:
            motifs.append("fiche créée")
    return motifs


def _mesures(raisonnement, avant):
    """Mesures ajoutées depuis le repère, une par appel physique abouti."""
    mesures = raisonnement.MESURES
    if len(mesures) <= avant:
        return []
    return list(mesures[avant:])


def _mesure(mesures, nom):
    """Dernière mesure du nom demandé (interprétation ou contrôle de portée)."""
    for mesure in reversed(mesures):
        if mesure.get("nom") == nom:
            return mesure
    return {}


def main(argv=None):
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    url = (os.environ.get(CLE_URL) or "").strip()
    modele = (os.environ.get(CLE_MODELE) or "").strip()
    manquantes = [cle for cle, valeur in (
        (CLE_URL, url), (CLE_MODELE, modele)) if not valeur]
    if manquantes:
        print("Variables absentes : %s" % ", ".join(manquantes),
              file=sys.stderr)
        print("Définir comme pour couts.py, par exemple :", file=sys.stderr)
        print("  $env:KIARA_COMPAGNON_LLM_URL = "
              "'http://127.0.0.1:8080/v1/chat/completions'", file=sys.stderr)
        print("  $env:KIARA_COMPAGNON_LLM_MODEL = "
              "'Mistral-5-Nano-Uncensored-Basalt'", file=sys.stderr)
        return 2
    if not _loopback(url):
        print("Adresse hors boucle locale refusée : %s" % url, file=sys.stderr)
        return 2

    os.environ[CLE_MESURES] = "1"
    import raisonnement

    print("Nuances de rythme — modèle %s | date %s | mode %s" % (
        modele, MAINTENANT.strftime("%Y-%m-%dT%H:%M"),
        os.environ.get("KIARA_COMPAGNON_MODE") or "auto"))

    reussis = absences = ecarts = erreurs = 0
    appels_reels = controles = 0
    debut = time.monotonic()
    for nom, message, rythme, minutes in CAS:
        avant = len(raisonnement.MESURES)
        attendu = _attendu(rythme, minutes)
        try:
            resultat = raisonnement.interpreter(
                message, [], HISTORIQUE, MAINTENANT)
        except Exception as erreur:  # le cas suivant reste traité
            erreurs += 1
            print("[ERREUR] %-16s attendu %-18s réel erreur : %s" % (
                nom, attendu, _court(erreur, 160)))
            continue

        mesures = _mesures(raisonnement, avant)
        mesure = _mesure(mesures, "interpretation")
        controle = _mesure(mesures, "portee")
        appels_reels += len(mesures)
        if controle:
            controles += 1
        reponse = resultat.get("reponse") or ""
        propositions = resultat.get("propositions") or []
        reel = _reel(resultat)
        motifs = _motifs(resultat, rythme, minutes, reponse)
        if motifs:
            statut = "ECHEC"
            ecarts += 1
        elif not resultat.get("rythme"):
            statut = "ABSENT"
            absences += 1
        else:
            statut = "OK"
            reussis += 1
        print("[%s] %-16s attendu %-18s réel %s%s" % (
            statut, nom, attendu, reel,
            " (%s)" % ", ".join(motifs) if motifs else ""))
        print("        réponse : %s" % _court(reponse))
        print("        compteurs : %7.1f ms | %4d entrée | %3d sortie | "
              "%d proposition(s) | réponse %d car. | %d appel(s) réel(s)" % (
                  mesure.get("ms", 0.0), mesure.get("entree", 0),
                  mesure.get("sortie", 0), len(propositions), len(reponse),
                  len(mesures)))
        if controle:
            print("        contrôle portée : %7.1f ms | %4d entrée | "
                  "%3d sortie | %s" % (
                      controle.get("ms", 0.0), controle.get("entree", 0),
                      controle.get("sortie", 0),
                      _court(controle.get("contexte"), 60)))

    duree = time.monotonic() - debut
    print("\nBilan : %d réussis, %d absence(s) neutre(s), %d écart(s), "
          "%d erreur(s) sur %d messages en %.1f s ; %d appel(s) réel(s) dont "
          "%d contrôle(s) de portée." % (
              reussis, absences, ecarts, erreurs, len(CAS), duree,
              appels_reels, controles))
    return 0 if ecarts == 0 and erreurs == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
