# -*- coding: utf-8 -*-
"""Recette relationnelle du compagnon de mémoire — quatre semaines simulées.

Exécution prévue par Demarrer-compagnon.ps1 -ModeleCharge -Relation, services
locaux déjà démarrés et modèle déjà chargé :

    D:/OpenViking/venv/Scripts/python.exe \
        'D:/Serveur IA/recherche/memoire-compagnon/simulation_relation.py'

La recette crée un dossier neuf sous D:/temp/kiara-compagnon-lab avec le vrai
Stockage, le vrai Atelier et le vrai module Relation. Elle simule des échanges
datés (4 janvier au 1er février 2027), horloge accélérée, sans attente réelle. Un
même objectif actif est semé localement, sans appel au modèle, puis les gestes
sont de vrais appels : aucun modèle n'est simulé.

Le scénario couvre le calme naturel à 90 minutes et son expiration, le calme
indéfini, sa reprise et la révocation par la pause manuelle, le frein appris par
deux « plus tard » sur deux matins distincts, l'ouverture explicite qui le
contourne, la persistance, l'oubli par décroissance et un compte témoin sans
apprentissage. Les appels sont bornés et mesurés ; un calme sans durée ajoute un
second appel de contrôle de portée, compté à part. MESURES est agrégé sans
imprimer les consignes. Chaque contrôle est imprimé, réussi ou non, et le code
de sortie vaut 1 dès qu'un contrôle échoue.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
import uuid
from datetime import datetime, timedelta
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
LAB = Path("D:/temp/kiara-compagnon-lab")

# Mesures demandées : liste en mémoire seulement, jamais recopiée à l'écran.
os.environ["KIARA_COMPAGNON_MESURES"] = "1"

if str(DOSSIER) not in sys.path:
    sys.path.insert(0, str(DOSSIER))

try:  # garde-fou de lancement : modules fournis par le prototype
    import raisonnement
    from atelier import Atelier
    from stockage import Stockage
except ImportError as erreur:
    print("Module manquant : %s" % erreur)
    print("Attendu dans %s : stockage.py, atelier.py, raisonnement.py, relation.py."
          % DOSSIER)
    raise SystemExit(2)

RACINE = LAB / ("relation-" + uuid.uuid4().hex[:12])
BUDGET_APPELS = 30           # appels physiques, contrôle de portée inclus
APPELS_ATTENDUS = 14
CHAMPS_MESURE = ("nom", "model", "ms", "entree", "sortie", "cache", "reflexion",
                 "prompt_ms", "generation_ms", "systeme", "contexte")

resultats: list[dict] = []
reussies = 0
echouees = 0
latences_actions: list[dict] = []
appels = {"interpreter": 0, "initiative": 0, "portee": 0, "autre": 0,
          "echecs": 0, "refuses": 0}
evites = {"tick": 0}
NOMS_APPEL = {"interpretation": "interpreter", "initiative": "initiative",
              "portee": "portee"}


# ---------------------------------------------------------------------------
# Journal, mesures et outils
# ---------------------------------------------------------------------------


def _utf8() -> None:
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def verifier(nom: str, condition: bool, detail: str = "") -> bool:
    global reussies, echouees
    if condition:
        reussies += 1
    else:
        echouees += 1
    resultats.append({"nom": nom, "ok": bool(condition), "detail": detail})
    print("  [%s] %s%s" % ("OK" if condition else "ECHEC", nom,
                           (" — " + detail) if detail else ""))
    return bool(condition)


def mesurer(libelle: str, fonction, compter_echec: bool = True):
    """Exécute un appel réel, mesure sa durée et n'avale jamais l'exception."""
    debut = time.perf_counter()
    valeur = None
    erreur = None
    try:
        valeur = fonction()
    except Exception as exc:  # un scénario peut échouer sans arrêter les autres
        erreur = "%s: %s" % (type(exc).__name__, exc)
    duree = (time.perf_counter() - debut) * 1000.0
    latences_actions.append({"appel": libelle, "ms": round(duree, 1)})
    if erreur:
        print("  ! %s — %.0f ms — %s" % (libelle, duree, erreur))
        if compter_echec:
            verifier("appel sans exception : %s" % libelle, False, erreur)
    else:
        print("  · %s — %.0f ms" % (libelle, duree))
    return valeur, erreur


def _t(annee: int, mois: int, jour: int, heure: int, minute: int) -> datetime:
    return datetime(annee, mois, jour, heure, minute)


def _court(valeur, taille: int = 120) -> str:
    texte = " ".join(("" if valeur is None else str(valeur)).split())
    return texte if len(texte) <= taille else texte[:taille] + "…"


def _comparable(valeur) -> str:
    """Forme comparable d'une question : accents, casse et ponctuation ignorés."""
    import re
    import unicodedata

    texte = unicodedata.normalize("NFKD", "" if valeur is None else str(valeur))
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texte.casefold()).split())


def _dernier_retour(etat) -> str:
    if not isinstance(etat, dict):
        return ""
    for item in reversed(etat.get("messages") or []):
        if isinstance(item, dict) and item.get("role") == "assistant":
            return item.get("texte") or ""
    return ""


def _fiche(etat, identifiant):
    if not isinstance(etat, dict) or not identifiant:
        return None
    for fiche in etat.get("fiches") or []:
        if isinstance(fiche, dict) and fiche.get("id") == identifiant:
            return fiche
    return None


def _actives(etat):
    if not isinstance(etat, dict):
        return []
    return [f for f in (etat.get("fiches") or [])
            if isinstance(f, dict) and f.get("etat") == "actif"]


def _propositions(etat):
    if not isinstance(etat, dict):
        return []
    return [f for f in (etat.get("fiches") or [])
            if isinstance(f, dict) and f.get("etat") == "proposition"]


def _signature(etat):
    return [(f.get("id"), f.get("etat"), f.get("revision"))
            for f in (etat.get("fiches") or []) if isinstance(f, dict)]


def _relation(ctx, moment: datetime) -> dict:
    return ctx["atelier"].relation(moment)


def _ligne_relation(ctx, owner: str):
    """Lit la ligne relation_etat du propriétaire dans la base du banc."""
    try:
        with ctx["atelier"]._db() as db:
            ligne = db.execute(
                "SELECT calme, calme_jusqua FROM relation_etat WHERE owner=?",
                (owner,)).fetchone()
    except Exception as exc:
        verifier("relation_etat : lecture de la ligne %s" % owner, False, str(exc))
        return None
    if ligne is None:
        verifier("relation_etat : ligne présente pour %s" % owner, False,
                 "aucune ligne")
        return None
    return {"calme": ligne["calme"], "calme_jusqua": ligne["calme_jusqua"]}


def signaler_relation(libelle: str, ctx, moment: datetime):
    """Imprime le statut relationnel actualisé et le retourne."""
    try:
        relation = _relation(ctx, moment)
    except Exception as exc:
        verifier("%s : relation lisible" % libelle, False, str(exc))
        return {}
    print("      relation %s : %s" % (
        moment.strftime("%Y-%m-%d %H:%M"),
        json.dumps(relation, ensure_ascii=False, sort_keys=True)))
    return relation


def controler_relation(libelle: str, ctx, moment: datetime,
                       calme=None, frein=None, ouvert=None) -> dict:
    relation = signaler_relation(libelle, ctx, moment)
    if calme is not None:
        verifier("%s : calme=%s" % (libelle, calme),
                 relation.get("calme") is calme,
                 "calme : %r" % (relation.get("calme"),))
    if frein is not None:
        verifier("%s : frein=%s" % (libelle, frein),
                 relation.get("frein") is frein,
                 "frein : %r" % (relation.get("frein"),))
    if ouvert is not None:
        verifier("%s : ouvert=%s" % (libelle, ouvert),
                 relation.get("ouvert") is ouvert,
                 "ouvert : %r" % (relation.get("ouvert"),))
    return relation


# ---------------------------------------------------------------------------
# Instrumentation locale : comptage des appels, latences et mesures
# ---------------------------------------------------------------------------


def _appels_total() -> int:
    """Appels physiques au modèle, contrôle de portée compris."""
    return (appels["interpreter"] + appels["initiative"] + appels["portee"]
            + appels["autre"])


def instrumenter_raisonnement() -> None:
    """Compte et borne les appels physiques, sans toucher au raisonnement.

    Un calme sans durée déclenche un second appel de contrôle de portée : il
    est compté à part et entre dans le même budget physique. Les échecs des
    gestes restent comptés au niveau de interpreter et initiative.
    """
    original = raisonnement._demander

    def demander(consigne, contenu, schema, nom):
        if _appels_total() >= BUDGET_APPELS:
            appels["refuses"] += 1
            raise RuntimeError(
                "budget d'appels au modèle dépassé (%d)" % BUDGET_APPELS)
        appels[NOMS_APPEL.get(nom, "autre")] += 1
        return original(consigne, contenu, schema, nom)

    demander.__name__ = "_demander"
    raisonnement._demander = demander

    for nom in ("interpreter", "initiative"):
        geste = getattr(raisonnement, nom)

        def enveloppe(*arguments, _geste=geste, **options):
            try:
                return _geste(*arguments, **options)
            except Exception:
                appels["echecs"] += 1
                raise

        enveloppe.__name__ = nom
        setattr(raisonnement, nom, enveloppe)


# ---------------------------------------------------------------------------
# Gestes du scénario
# ---------------------------------------------------------------------------


def agir(ctx, action: str, donnees: dict, moment: datetime,
         libelle: str, erreur_attendue: bool = False):
    etat, erreur = mesurer(
        libelle, lambda: ctx["atelier"].agir(action, donnees, moment))
    if erreur is not None:
        return None
    if not isinstance(etat, dict):
        verifier("action %s rend un état" % action, False, repr(etat))
        return None
    if etat.get("erreur"):
        print("      erreur rendue %r" % etat.get("erreur"))
        if not erreur_attendue:
            verifier("action %s sans erreur rendue" % action, False,
                     str(etat.get("erreur")))
        return etat
    ctx["etat"] = etat
    return etat


def parler(ctx, moment: datetime, texte: str, libelle: str):
    etat = agir(ctx, "parler", {"texte": texte}, moment,
                "%s : parler « %s »" % (libelle, _court(texte, 70)))
    if isinstance(etat, dict) and not etat.get("erreur"):
        ctx["etat"] = etat
        retour = _dernier_retour(etat)
        if retour:
            print("      modèle : « %s »" % _court(retour, 220))
    return etat


def repondre(ctx, moment: datetime, texte: str, libelle: str):
    etat = agir(ctx, "repondre", {"texte": texte}, moment,
                "%s : repondre « %s »" % (libelle, _court(texte, 70)))
    if isinstance(etat, dict) and not etat.get("erreur"):
        ctx["etat"] = etat
        retour = _dernier_retour(etat)
        if retour:
            print("      modèle : « %s »" % _court(retour, 220))
    return etat


def plus_tard(ctx, moment: datetime, libelle: str):
    return agir(ctx, "plus_tard", {}, moment, libelle)


def tick(ctx, moment: datetime, libelle: str):
    """Atelier.tick puis relecture de l'état ; rend (état, appels consommés)."""
    avant = _appels_total()

    def action():
        ctx["atelier"].tick(moment)
        return ctx["atelier"].etat()

    etat, erreur = mesurer(libelle, action)
    if erreur is not None or not isinstance(etat, dict):
        return None, 0
    ctx["etat"] = etat
    return etat, _appels_total() - avant


def tick_evite(ctx, moment: datetime, libelle: str, cause: str):
    """Tick qui doit rester silencieux et n'appeler aucun modèle."""
    etat, consommes = tick(ctx, moment, libelle)
    ok = (isinstance(etat, dict) and consommes == 0
          and not etat.get("question"))
    if ok:
        evites["tick"] += 1
    verifier("%s : aucun appel et aucune question (%s)" % (libelle, cause), ok,
             "appels : %d ; question : %r"
             % (consommes, etat and etat.get("question")))
    return etat, consommes


def obtenir_question(ctx, moments, libelle: str):
    """Ticks successifs jusqu'à une question, sans dépasser trois essais."""
    for index, moment in enumerate(moments[:3]):
        etat, consommes = tick(
            ctx, moment, "%s : tick %s" % (libelle, moment.strftime("%H:%M")))
        if isinstance(etat, dict) and etat.get("question"):
            print("      question « %s » (source %s, %d appel(s))" % (
                _court(etat.get("question"), 120), etat.get("source") or "-",
                consommes))
            return etat, moment
    return ctx.get("etat"), None


def semer_objectif(atelier: Atelier, moment: datetime,
                   jours: int = 0) -> str | None:
    """Sème un objectif actif localement, identique pour chaque compte.

    Aucun appel au modèle : la fiche est créée en proposition puis validée par
    le geste normal, qui écrit aussi le texte natif dans le stockage isolé.
    Sans décalage, l'échéance est le jour de semis à 17 h : la confirmation du
    créneau est due avant midi, ce qui donne au modèle une raison réelle de
    prendre l'initiative sans lui souffler de question. Avec ``jours``, le
    scénario matin et le témoin partagent un même objectif à une semaine : la
    relance demandée reste aujourd'hui sans heure périssable et le report
    demeure valide.
    """
    echeance = (moment + timedelta(days=jours)).replace(
        hour=17, minute=0, second=0, microsecond=0)
    if jours:
        contenu = (
            "Préparer la terre, semer les tomates et repiquer les plants. "
            "Le semis est prévu dans une semaine, le %s. Demande à être "
            "relancé aujourd'hui sur ce choix, sans heure précise."
            % echeance.strftime("%d/%m/%Y"))
    else:
        contenu = (
            "Préparer la terre, semer les tomates et repiquer les plants. "
            "Semis prévu aujourd'hui à 17 h : la confirmation du créneau "
            "est nécessaire avant midi aujourd'hui ; demande à être relancé "
            "sur ce choix.")
    with atelier._db() as db:
        atelier._creer_propositions(db, atelier._fiches(), [{
            "type": "objectif",
            "titre": "Préparer le potager",
            "contenu": contenu,
            "etapes": ["Préparer la terre", "Semer les tomates",
                       "Repiquer les plants"],
            "echeance": echeance.strftime("%Y-%m-%dT%H:%M"),
            "cible": "",
        }], atelier._horodatage(moment))
    etat = atelier.etat()
    for proposition in _propositions(etat):
        if proposition.get("titre") == "Préparer le potager":
            etat = atelier.agir(
                "valider",
                {"id": proposition.get("id"),
                 "revision": proposition.get("revision")},
                moment)
            if isinstance(etat, dict) and not etat.get("erreur"):
                return proposition.get("id")
            break
    return None


def repartir_owner(ctx, owner: str, moment: datetime, libelle: str,
                   jours: int = 0) -> bool:
    """Repart d'un compte neuf, même objectif semé, état actualisé.

    Le changement d'identité est explicite et sa fiche est contrôlée : aucune
    question n'est fabriquée, on se contente de rendre l'initiative crédible.
    ``jours`` porte l'objectif partagé du scénario matin et du témoin.
    """
    ctx["owner"] = owner
    ctx["atelier"] = Atelier(ctx["stockage"], owner)
    identifiant = semer_objectif(ctx["atelier"], moment, jours)
    ctx["etat"] = ctx["atelier"].etat()
    verifier("%s : objectif proche semé sur le compte %s" % (libelle, owner),
             bool(identifiant)
             and any(f.get("id") == identifiant for f in _actives(ctx["etat"])),
             "fiche : %r" % (identifiant,))
    return bool(identifiant)


def _question(ctx) -> str:
    etat = ctx.get("etat")
    return (etat.get("question") or "") if isinstance(etat, dict) else ""


# ---------------------------------------------------------------------------
# Scénarios datés
# ---------------------------------------------------------------------------


def scenario_calme_90(ctx) -> None:
    print("\n== Calme naturel de 90 minutes et expiration (4 janvier 2027) ==")
    moment = _t(2027, 1, 4, 9, 0)
    etat = parler(
        ctx, moment,
        "Laisse-moi tranquille pendant 90 minutes, ne me relance pas avant la fin.",
        "calme 90")
    if isinstance(etat, dict):
        verifier("calme 90 : demande de silence prise en compte",
                 etat.get("relation", {}).get("calme") is True,
                 "relation : %r" % (etat.get("relation"),))
    controler_relation("calme 90 : début", ctx, moment, calme=True)
    tick_evite(ctx, moment + timedelta(minutes=30), "calme 90 : tick +30 min",
               "silence demandé")
    tick_evite(ctx, moment + timedelta(minutes=60), "calme 90 : tick +60 min",
               "silence demandé")
    controler_relation("calme 90 : avant la fin", ctx,
                       moment + timedelta(minutes=89), calme=True)
    controler_relation("calme 90 : après la fin", ctx,
                       moment + timedelta(minutes=91), calme=False)
    etat, consommes = tick(ctx, moment + timedelta(minutes=91),
                           "calme 90 : tick après expiration")
    verifier("calme 90 : l'initiative redevient possible après expiration",
             consommes >= 1, "appels : %d ; question : %r"
             % (consommes, etat and etat.get("question")))
    if etat and etat.get("question"):
        print("      question posée à l'expiration : « %s »"
              % _court(etat.get("question"), 140))


def scenario_calme_reponse(ctx) -> None:
    print("\n== Calme indéfini demandé en réponse (5 janvier 2027) ==")
    moment = _t(2027, 1, 5, 14, 0)
    if not _question(ctx):
        obtenir_question(
            ctx, [moment, moment + timedelta(minutes=15),
                  moment + timedelta(minutes=30)],
            "calme réponse")
    if not _question(ctx):
        # Le silence reste légitime sur un objectif lointain : on repart d'un
        # compte neuf dont l'objectif est proche, puis on redemande une question.
        if repartir_owner(ctx, "reprise", moment, "calme réponse"):
            obtenir_question(
                ctx, [moment, moment + timedelta(minutes=15),
                      moment + timedelta(minutes=30)],
                "calme réponse : compte neuf")
    if not _question(ctx):
        verifier("calme réponse : question disponible", False,
                 "aucune question à traiter")
        return
    # L'ancienne question reste une donnée : le report dépassé sera réexaminé
    # après la pause, et les deux textes seront affichés pour comparaison.
    ctx["question_differee"] = _question(ctx)
    moment = moment + timedelta(minutes=45)
    propositions_avant = {f.get("id") for f in _propositions(ctx.get("etat"))}
    etat = repondre(
        ctx, moment,
        "Pas maintenant : laisse-moi tranquille jusqu'à ce que je te le dise, "
        "ne me relance plus.",
        "calme indéfini")
    propositions_apres = {f.get("id") for f in _propositions(ctx.get("etat"))}
    verifier("calme indéfini : aucune fiche proposée par la seule demande",
             propositions_apres <= propositions_avant,
             "avant : %r ; après : %r"
             % (sorted(propositions_avant), sorted(propositions_apres)))
    if isinstance(etat, dict):
        verifier("calme indéfini : demandé par une réponse",
                 etat.get("relation", {}).get("calme") is True,
                 "relation : %r" % (etat.get("relation"),))
        confirmation = _dernier_retour(etat)
        verifier("calme indéfini : confirmation du silence et de la reprise",
                 "silence" in confirmation.casefold()
                 and "reprend" in confirmation.casefold(),
                 "réponse : %r" % _court(confirmation, 180))
    controler_relation("calme indéfini : début", ctx, moment, calme=True)
    ligne = _ligne_relation(ctx, ctx["owner"])
    if ligne is not None:
        verifier("calme indéfini : relation_etat calme=1 pour l'owner courant",
                 ligne["calme"] == 1, "calme : %r" % (ligne["calme"],))
        verifier("calme indéfini : relation_etat calme_jusqua=0",
                 ligne["calme_jusqua"] == 0,
                 "calme_jusqua : %r" % (ligne["calme_jusqua"],))


def scenario_messages_pendant_calme(ctx, fiches_avant: int) -> None:
    print("\n== Messages pendant le calme (6 janvier 2027) ==")
    moment = _t(2027, 1, 6, 9, 0)
    tick_evite(ctx, moment, "calme indéfini : tick du lendemain",
               "silence indéfini demandé")

    parler(ctx, moment + timedelta(minutes=10),
           "Bonjour, comment se passe ta journée ?", "calme : message ordinaire")
    controler_relation("calme : message ordinaire sans reprise", ctx,
                       moment + timedelta(minutes=11), calme=True)

    parler(ctx, moment + timedelta(minutes=20),
           "Elle a dit : « laisse-moi tranquille, je ne veux pas de relance ».",
           "calme : citation")
    verifier("calme : citation sans nouvelle fiche active",
             len(_actives(ctx.get("etat"))) == fiches_avant,
             "actives : %r" % [(f.get("id"), f.get("titre"))
                               for f in _actives(ctx.get("etat"))])

    parler(ctx, moment + timedelta(minutes=30),
           "Ma sœur pense que je devrais arroser le soir plutôt que le matin.",
           "calme : tiers")
    verifier("calme : propos de tiers sans nouvelle fiche active",
             len(_actives(ctx.get("etat"))) == fiches_avant,
             "actives : %r" % [(f.get("id"), f.get("titre"))
                               for f in _actives(ctx.get("etat"))])

    parler(ctx, moment + timedelta(minutes=40),
           "Je refuse de suivre ce planning du potager, laisse tomber.",
           "calme : refus de tâche")
    verifier("calme : refus de tâche sans nouvelle fiche active",
             len(_actives(ctx.get("etat"))) == fiches_avant,
             "actives : %r" % [(f.get("id"), f.get("titre"))
                               for f in _actives(ctx.get("etat"))])
    controler_relation("calme : toujours en vigueur après ces messages", ctx,
                       moment + timedelta(minutes=41), calme=True)


def scenario_pause(ctx) -> None:
    print("\n== Pause manuelle absolue et reprise (7 janvier 2027) ==")
    moment = _t(2027, 1, 7, 9, 0)
    controler_relation("calme indéfini : toujours en vigueur le lendemain matin",
                       ctx, _t(2027, 1, 7, 8, 0), calme=True)
    pause = agir(ctx, "pause", {"pause": True}, moment, "pause manuelle")
    verifier("pause manuelle : acceptée",
             isinstance(pause, dict) and not pause.get("erreur")
             and pause.get("pause") is True,
             "pause : %r" % (pause and pause.get("pause"),))
    tick_evite(ctx, moment + timedelta(minutes=10), "pause manuelle : tick",
               "pause prioritaire")
    # La pause maintient le calme au-delà de toute durée : on vérifie qu'il est
    # encore là, puis la levée le révoque explicitement.
    controler_relation("pause manuelle : calme conservé", ctx,
                       moment + timedelta(minutes=20), calme=True)
    etat = agir(ctx, "pause", {"pause": False},
                moment + timedelta(minutes=25), "levée de la pause")
    verifier("levée de pause : calme révoqué",
             isinstance(etat, dict) and not etat.get("erreur")
             and etat.get("relation", {}).get("calme") is False,
             "relation : %r" % (etat and etat.get("relation"),))
    controler_relation("levée de pause : statut actualisé", ctx,
                       moment + timedelta(minutes=26), calme=False)
    etat, consommes = tick(ctx, moment + timedelta(minutes=30),
                           "reprise : tick après la pause")
    ancienne = ctx.get("question_differee") or ""
    nouvelle = _question(ctx)
    print("      ancienne question : « %s »" % _court(ancienne, 140))
    print("      nouvelle question : « %s »" % (_court(nouvelle, 140)
                                                or "(silence)"))
    verifier("reprise : le report dépassé est réexaminé par un appel",
             consommes >= 1,
             "appels : %d ; question : %r" % (consommes, nouvelle))
    verifier("reprise : la question périmée n'est pas réaffichée telle quelle",
             not nouvelle or _comparable(nouvelle) != _comparable(ancienne),
             "ancienne : %r ; nouvelle : %r" % (ancienne, nouvelle))
    if nouvelle:
        etat = repondre(ctx, moment + timedelta(minutes=35), "Merci, c'est noté.",
                        "reprise : clore la question")
        verifier("reprise : question close par une réponse",
                 isinstance(etat, dict) and not etat.get("erreur")
                 and not etat.get("question"),
                 "question : %r" % (etat and etat.get("question"),))


def scenario_frein(ctx) -> None:
    print("\n== Frein appris sur deux matins distincts (11-13 janvier 2027) ==")
    jour1 = _t(2027, 1, 11, 9, 0)
    # Compte « matin » neuf, même objectif semé le 11 : son échéance réelle à
    # une semaine garde le report valide sur deux matins distincts. Cette
    # identité est conservée pour la persistance, l'ouverture et l'oubli.
    repartir_owner(ctx, "matin", jour1 - timedelta(minutes=10), "frein matin",
                   jours=7)
    moment_question = jour1 if _question(ctx) else None
    if not _question(ctx):
        _, moment_question = obtenir_question(
            ctx, [jour1, jour1 + timedelta(minutes=15),
                  jour1 + timedelta(minutes=30)], "frein jour 1")
    verifier("frein jour 1 : question posée le matin",
             bool(_question(ctx)), "question : %r" % _question(ctx))
    if not _question(ctx):
        return
    ajour = plus_tard(
        ctx, (moment_question or jour1) + timedelta(minutes=2),
        "frein jour 1 : plus tard")
    verifier("frein jour 1 : plus tard accepté",
             isinstance(ajour, dict) and not ajour.get("erreur"),
             "erreur : %r" % (ajour and ajour.get("erreur")))

    jour2 = _t(2027, 1, 12, 9, 0)
    etat, consommes = tick(ctx, jour2, "frein jour 2 : tick")
    verifier("frein jour 2 : question du matin présentée",
             isinstance(etat, dict) and bool(etat.get("question")),
             "question : %r ; appels : %d"
             % (etat and etat.get("question"), consommes))
    ajour = plus_tard(ctx, jour2 + timedelta(minutes=2), "frein jour 2 : plus tard")
    verifier("frein jour 2 : plus tard accepté",
             isinstance(ajour, dict) and not ajour.get("erreur"),
             "erreur : %r" % (ajour and ajour.get("erreur")))
    relation = controler_relation("frein : après deux matins", ctx,
                                  jour2 + timedelta(minutes=3), frein=True)

    jour3 = _t(2027, 1, 13, 9, 0)
    tick_evite(ctx, jour3, "frein : tick du troisième matin",
               "frein appris avant le report")
    verifier("frein : le report en attente n'est pas présenté pendant le frein",
             not _question(ctx), "question : %r" % _question(ctx))

    midi = _t(2027, 1, 13, 13, 0)
    controler_relation("frein : autre tranche libre", ctx, midi, frein=False)
    etat, consommes = tick(ctx, midi, "frein : tick d'une autre tranche")
    verifier("frein : le report revient hors de la tranche apprise",
             isinstance(etat, dict) and bool(etat.get("question"))
             and consommes == 0,
             "appels : %d ; question : %r" % (
                 consommes, etat and etat.get("question")))
    if _question(ctx):
        repondre(ctx, midi + timedelta(minutes=5), "Rien de neuf pour l'instant.",
                 "frein : clore hors tranche")
    etat, consommes = tick(ctx, midi + timedelta(minutes=75),
                           "frein : reprise sur un autre créneau")
    verifier("frein : initiative permise sur un autre créneau",
             consommes >= 1, "appels : %d ; question : %r"
             % (consommes, etat and etat.get("question")))


def scenario_persistance(ctx) -> None:
    print("\n== Persistance sur le même stockage ==")
    reference = ctx["atelier"].etat()
    question = _question(ctx)
    ctx["stockage"].fermer()
    ctx["stockage"] = None
    neuf, erreur = mesurer("réouverture du Stockage",
                           lambda: Stockage(RACINE))
    if erreur is not None or neuf is None:
        verifier("stockage rouvert sur le même dossier", False, str(erreur))
        return
    ctx["stockage"] = neuf
    ctx["atelier"] = Atelier(neuf, ctx["owner"])
    apres = ctx["atelier"].etat()
    ctx["etat"] = apres
    verifier("persistance : mêmes fiches, états et révisions",
             _signature(apres) == _signature(reference),
             "avant : %r ; après : %r"
             % (_signature(reference), _signature(apres)))
    verifier("persistance : historique et question conservés",
             len(apres.get("messages") or []) == len(reference.get("messages") or [])
             and apres.get("question") == question,
             "messages : %d/%d ; question : %r/%r"
             % (len(apres.get("messages") or []),
                len(reference.get("messages") or []),
                apres.get("question"), question))
    controler_relation("persistance : frein relu après réouverture", ctx,
                       _t(2027, 1, 14, 9, 0), frein=True, calme=False)


def scenario_invitation(ctx) -> None:
    print("\n== Invitation explicite pendant le frein (14 janvier 2027) ==")
    moment = _t(2027, 1, 14, 9, 0)
    texte = "Tu peux reprendre les initiatives et me poser tes questions maintenant."
    if _question(ctx):
        etat = repondre(ctx, moment, texte, "invitation pendant frein")
    else:
        etat = parler(ctx, moment, texte, "invitation pendant frein")
    if isinstance(etat, dict):
        relation = etat.get("relation", {})
        verifier("invitation : ouverture enregistrée",
                 relation.get("ouvert") is True,
                 "relation : %r" % (relation,))
        verifier("invitation : calme levé", relation.get("calme") is False,
                 "relation : %r" % (relation,))
    relation = controler_relation("invitation : statut", ctx, moment,
                                  ouvert=True)
    verifier("invitation : l'ouverture explicite contrebalance le frein",
             relation.get("frein") is False,
             "relation : %r" % (relation,))
    agir(ctx, "pause", {"pause": True}, moment + timedelta(minutes=44),
         "pause prioritaire sur l'ouverture")
    tick_evite(ctx, moment + timedelta(minutes=45),
               "pause prioritaire : tick pendant l'ouverture",
               "pause manuelle absolue")
    agir(ctx, "pause", {"pause": False}, moment + timedelta(minutes=46),
         "levée de la pause pendant l'ouverture")
    controler_relation("pause levée : ouverture conservée", ctx,
                       moment + timedelta(minutes=46), ouvert=True)
    etat, consommes = tick(ctx, moment + timedelta(minutes=47),
                           "invitation : tick après la pause")
    verifier("invitation : initiative autorisée après la pause",
             consommes >= 1, "appels : %d ; question : %r"
             % (consommes, etat and etat.get("question")))
    if _question(ctx):
        repondre(ctx, moment + timedelta(minutes=50),
                 "Merci, c'est tout pour l'instant.",
                 "invitation : clore la question")


def scenario_oubli(ctx) -> None:
    print("\n== Oubli du frein après quatre semaines (1er février 2027) ==")
    moment = _t(2027, 2, 1, 9, 0)
    controler_relation("oubli : frein décru", ctx, moment, frein=False)
    etat, consommes = tick(ctx, moment, "oubli : tick du matin")
    verifier("oubli : initiative de nouveau possible",
             consommes >= 1, "appels : %d ; question : %r"
             % (consommes, etat and etat.get("question")))


def scenario_temoin(ctx) -> None:
    print("\n== Compte témoin sans apprentissage (11-13 janvier 2027) ==")
    semis = _t(2027, 1, 11, 8, 50)
    moment = _t(2027, 1, 13, 9, 0)
    temoin = Atelier(ctx["stockage"], "temoin")
    identifiant = semer_objectif(temoin, semis, jours=7)
    verifier("témoin : même objectif actif semé", bool(identifiant),
             "fiche : %r" % (identifiant,))
    relation = temoin.relation(moment)
    print("      relation témoin : %s"
          % json.dumps(relation, ensure_ascii=False, sort_keys=True))
    verifier("témoin : aucun frein appris",
             relation.get("frein") is False,
             "relation : %r" % (relation,))
    avant = _appels_total()
    etat, erreur = mesurer("témoin : tick du 13 janvier à 9 h",
                           lambda: (temoin.tick(moment), temoin.etat())[1])
    consommes = _appels_total() - avant
    verifier("témoin : initiative permise sans apprentissage",
             erreur is None and consommes >= 1,
             "appels : %d ; question : %r"
             % (consommes, etat and etat.get("question")))
    etat_temoin = temoin.etat()
    verifier("témoin : fiches propres, aucune fuite du compte principal",
             all(f.get("titre") == "Préparer le potager"
                 for f in _actives(etat_temoin)),
             "actives : %r" % [(f.get("id"), f.get("titre"))
                               for f in _actives(etat_temoin)])


# ---------------------------------------------------------------------------
# Agrégation des mesures et des latences
# ---------------------------------------------------------------------------


def _somme(mesures, champ: str) -> float:
    total = 0.0
    for mesure in mesures:
        valeur = mesure.get(champ)
        if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
            total += float(valeur)
    return round(total, 1)


def _somme_longueurs(mesures, champ: str) -> int:
    total = 0
    for mesure in mesures:
        valeur = mesure.get(champ)
        if isinstance(valeur, str):
            total += len(valeur)
    return total


def agreger_mesures() -> dict:
    mesures = getattr(raisonnement, "MESURES", None)
    if not isinstance(mesures, list):
        verifier("raisonnement.MESURES exposé", False, "liste absente")
        return {"nombre": 0}
    verifier("raisonnement.MESURES exposé", True, "%d entrée(s)" % len(mesures))
    total = _appels_total()
    verifier("une mesure par appel abouti",
             len(mesures) + appels["echecs"] == total,
             "mesures : %d ; échecs : %d ; appels : %d"
             % (len(mesures), appels["echecs"], total))
    verifier("mesures au format convenu, sans raisonnement privé",
             all(isinstance(m, dict) and set(m) == set(CHAMPS_MESURE)
                 for m in mesures),
             "clés attendues : %s" % (list(CHAMPS_MESURE),))
    modeles = sorted({str(m.get("model")) for m in mesures if m.get("model")})
    noms: dict[str, int] = {}
    for mesure in mesures:
        nom = str(mesure.get("nom") or "?")
        noms[nom] = noms.get(nom, 0) + 1
    return {
        "nombre": len(mesures),
        "modeles": modeles,
        "noms": noms,
        "ms": _somme(mesures, "ms"),
        "entree": _somme(mesures, "entree"),
        "sortie": _somme(mesures, "sortie"),
        "cache": _somme(mesures, "cache"),
        "reflexion": _somme(mesures, "reflexion"),
        "prompt_ms": _somme(mesures, "prompt_ms"),
        "generation_ms": _somme(mesures, "generation_ms"),
        "systeme_car": _somme_longueurs(mesures, "systeme"),
        "contexte_car": _somme_longueurs(mesures, "contexte"),
    }


def _resume_latences(items: list[dict]) -> dict:
    durees = [item["ms"] for item in items
              if isinstance(item.get("ms"), (int, float))]
    if not durees:
        return {"nombre": 0, "total_ms": 0, "moy_ms": 0, "max_ms": 0}
    return {
        "nombre": len(durees),
        "total_ms": round(sum(durees), 1),
        "moy_ms": round(sum(durees) / len(durees), 1),
        "max_ms": round(max(durees), 1),
    }


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------


def lancer(nom: str, fonction, *arguments) -> None:
    """Un scénario en échec n'empêche pas les suivants."""
    try:
        fonction(*arguments)
    except Exception:
        verifier("%s sans exception imprévue" % nom, False,
                 traceback.format_exc(limit=3).strip().splitlines()[-1])


def main() -> int:
    _utf8()
    debut = time.perf_counter()
    print("Recette relationnelle mémoire-compagnon — données inventées")
    print("Bac : %s" % RACINE)
    print("Raisonnement : %s" % getattr(raisonnement, "__file__", "?"))
    print("Modèle : %s" % (os.environ.get("KIARA_COMPAGNON_LLM_MODEL", "").strip()
                           or "défaut local"))
    print("Mode : %s" % (os.environ.get("KIARA_COMPAGNON_MODE", "").strip() or "défaut"))
    print("Appels physiques au modèle : %d au plus (cible ~%d)"
          % (BUDGET_APPELS, APPELS_ATTENDUS))

    instrumenter_raisonnement()
    RACINE.mkdir(parents=True, exist_ok=True)
    ctx = {"owner": "camille", "stockage": None, "atelier": None, "etat": {}}

    stockage = None
    try:
        stockage, erreur = mesurer("ouverture du Stockage",
                                   lambda: Stockage(RACINE), compter_echec=False)
        if erreur is not None or stockage is None:
            verifier("stockage isolé ouvert", False, str(erreur))
        else:
            verifier("stockage ouvert sous le banc de laboratoire",
                     str(stockage.root).lower().startswith(str(LAB).lower()),
                     str(stockage.root))
            ctx["stockage"] = stockage
            ctx["atelier"] = Atelier(stockage, ctx["owner"])
            identifiant = semer_objectif(ctx["atelier"],
                                         _t(2027, 1, 4, 8, 45))
            ctx["etat"] = ctx["atelier"].etat()
            verifier("objectif actif contrôlé semé",
                     bool(identifiant)
                     and any(f.get("id") == identifiant
                             for f in _actives(ctx["etat"])),
                     "fiche : %r" % (identifiant,))

            lancer("calme 90", scenario_calme_90, ctx)
            lancer("calme réponse", scenario_calme_reponse, ctx)
            fiches_avant = len(_actives(ctx.get("etat")))
            lancer("messages pendant calme", scenario_messages_pendant_calme,
                   ctx, fiches_avant)
            lancer("pause", scenario_pause, ctx)
            lancer("frein", scenario_frein, ctx)
            lancer("persistance", scenario_persistance, ctx)
            lancer("invitation", scenario_invitation, ctx)
            lancer("oubli", scenario_oubli, ctx)
            lancer("témoin", scenario_temoin, ctx)
    finally:
        actif = ctx.get("stockage")
        if actif is not None:
            try:
                actif.fermer()
            except Exception:
                pass

    total = _appels_total()
    verifier("appels au modèle bornés (%d au plus)" % BUDGET_APPELS,
             total <= BUDGET_APPELS, "appels : %d" % total)
    verifier("appels au modèle proches de la cible (~%d)" % APPELS_ATTENDUS,
             8 <= total <= BUDGET_APPELS, "appels : %d" % total)
    mesures = agreger_mesures()
    verifier("appels évités par le calme, le frein ou la pause",
             evites["tick"] > 0, "%d tick(s) sans appel" % evites["tick"])
    verifier("durées des gestes mesurées", bool(latences_actions),
             "%d geste(s)" % len(latences_actions))

    duree = time.perf_counter() - debut
    resume = {
        "ok": echouees == 0,
        "reussies": reussies,
        "echouees": echouees,
        "appels": {
            "total": total,
            "max": BUDGET_APPELS,
            "cible": APPELS_ATTENDUS,
            "interpreter": appels["interpreter"],
            "initiative": appels["initiative"],
            "portee": appels["portee"],
            "echecs": appels["echecs"],
            "refuses": appels["refuses"],
        },
        "evites": evites["tick"],
        "modele": os.environ.get("KIARA_COMPAGNON_LLM_MODEL", "").strip() or "défaut",
        "mesures": mesures,
        "latences_ms": {
            "actions": _resume_latences(latences_actions),
            "appels": _resume_latences(
                [{"ms": m.get("ms")} for m in getattr(raisonnement, "MESURES", [])]
                if isinstance(getattr(raisonnement, "MESURES", None), list) else []),
        },
        "echecs": [r["nom"] for r in resultats if not r["ok"]],
        "echecs_detail": [{"nom": r["nom"], "detail": _court(r.get("detail"), 200)}
                          for r in resultats if not r["ok"]],
        "dossier": str(RACINE),
        "duree_s": round(duree, 1),
    }
    print("\nRésumé : %d réussies, %d échouées, %.1f s, %d appel(s) au modèle."
          % (reussies, echouees, duree, total))
    print("Appels évités : %d tick(s) silencieux ; latence modèle cumulée : %.1f ms."
          % (evites["tick"], mesures.get("ms", 0) if isinstance(mesures, dict) else 0))
    if echouees:
        print("Ratés : %s" % " ; ".join(
            "%s (%s)" % (r["nom"], _court(r.get("detail"), 120))
            for r in resultats if not r["ok"]))
    print(json.dumps(resume, ensure_ascii=False, separators=(",", ":")))
    return 0 if echouees == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
