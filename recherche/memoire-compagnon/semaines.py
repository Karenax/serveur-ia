# -*- coding: utf-8 -*-
"""Recette hebdomadaire du compagnon de mémoire — six semaines simulées.

Exécution prévue par Demarrer-compagnon.ps1 -ModeleCharge -Semaines, services
locaux déjà démarrés et modèle déjà chargé :

    D:/OpenViking/venv/Scripts/python.exe \
        'D:/Serveur IA/recherche/memoire-compagnon/semaines.py'

La recette crée un dossier neuf sous
D:/temp/kiara-compagnon-lab/semaines-<uuid> avec le vrai Stockage et le vrai
Atelier. Elle simule six semaines datées (11 janvier au 15 février 2027), avec
un seul compte et un historique continu, horloge accélérée et aucune attente
réelle. Données entièrement inventées ; aucune lecture ni écriture de
production, aucun Bureau Pilote, aucune donnée réelle.

Le raisonnement reste celui du prototype : rien n'est codé sur les sujets des
fiches, et la recette n'invente aucune donnée manquante et ne répare aucune
sortie du modèle. Les actions de validation ne sont tentées que sur la fiche et
la cible attendues. Les appels au modèle sont bornés (19 au plus) et mesurés ;
raisonnement.MESURES est agrégé sans jamais imprimer les prompts.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
import unicodedata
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
    print("Attendu dans %s : stockage.py, atelier.py, raisonnement.py." % DOSSIER)
    raise SystemExit(2)

RACINE = LAB / ("semaines-" + uuid.uuid4().hex[:12])
BUDGET_APPELS = 19
APPELS_ATTENDUS = 17  # 16 gestes simulés + la réponse d'avancement de semaine 5

MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre")
CHAMPS_MESURE = ("nom", "model", "ms", "entree", "sortie", "cache", "reflexion",
                 "prompt_ms", "generation_ms", "systeme", "contexte")

resultats: list[dict] = []
reussies = 0
echouees = 0
latences_actions: list[dict] = []
latences_rag: list[dict] = []
appels = {"interpreter": 0, "initiative": 0, "echecs": 0, "refuses": 0}
# Recherches RAG : une seule latence par appel chercher, replis lexicaux à part.
recherches = {"total": 0, "vides": 0, "replis": 0, "replis_vides": 0,
              "replis_ms": 0.0}
# Révisions non demandées refusées en simulation (titre et cible conservés).
intempestives: list[dict] = []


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


def _court(valeur, taille: int = 90) -> str:
    texte = " ".join(("" if valeur is None else str(valeur)).split())
    return texte if len(texte) <= taille else texte[:taille] + "…"


def _normalise(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", texte or "")
    sans = "".join(c for c in decompose if not unicodedata.combining(c))
    return " ".join(sans.replace("\u2019", "'").lower().split())


def _cite(texte: str, mots) -> bool:
    normalise = _normalise(texte)
    return any(_normalise(mot) in normalise for mot in mots)


def _date_exacte(texte: str, attendue) -> bool:
    """La date attendue (jour, mois, année) est-elle citée exactement ?"""
    if not attendue:
        return True
    jour, mois, annee = attendue
    normalise = _normalise(texte)
    formes = {
        "%d %s %d" % (jour, MOIS[mois - 1], annee),
        "%02d/%02d/%d" % (jour, mois, annee),
        "%d-%02d-%02d" % (annee, mois, jour),
    }
    if jour == 1:
        formes.add("1er %s %d" % (MOIS[mois - 1], annee))
    return any(_normalise(forme) in normalise for forme in formes)


MOTS_VIDES = frozenset({
    "avec", "avant", "apres", "dans", "depuis", "entre", "pour", "sans",
    "sous", "vers", "chez", "leur", "leurs", "cette", "comme",
    "plus", "moins", "tout", "tous", "toute", "toutes", "etre", "avoir",
    "fait", "faire", "mon", "mes", "son", "ses", "que", "qui", "quoi",
    "dont", "lors", "alors", "ainsi", "deja", "encore", "nouvel",
})


def _mots_sujet(fiche: dict) -> set:
    """Mots significatifs du titre et des étapes, pour recouper une question."""
    morceaux = [fiche.get("titre") or ""] + list(fiche.get("etapes") or [])
    mots = set()
    for morceau in morceaux:
        for mot in _normalise(str(morceau)).replace("'", " ").split():
            mot = mot.strip(".,;:!?()[]«»\"")
            if len(mot) >= 5 and mot not in MOTS_VIDES:
                mots.add(mot)
    return mots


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


def _signature_actives(etat):
    return [(f.get("id"), f.get("revision")) for f in _actives(etat)]


def refuser_intempestives(ctx, moment: datetime, libelle: str, autorisees=()):
    """Refuse en simulation les révisions que le tour n'a pas demandées.

    ``autorisees`` liste les fiches dont une révision est attendue par le
    scénario : elles ne sont jamais refusées avant leur validation. Le refus
    est daté et prend la révision courante pour ne pas bloquer la suite. Les
    objectifs actifs doivent rester identiques après ces refus.
    """
    etat = ctx.get("etat")
    permises = {identifiant for identifiant in autorisees if identifiant}
    candidates = [p for p in _propositions(etat)
                  if p.get("cible") and p.get("cible") not in permises]
    if candidates:
        avant = _signature_actives(etat)
        print("      %d révision(s) non demandée(s) :" % len(candidates))
        for proposition in candidates:
            intempestives.append({
                "tour": libelle,
                "id": proposition.get("id"),
                "titre": proposition.get("titre"),
                "cible": proposition.get("cible"),
            })
            print("        refus simulé — %s → cible %s · %r" % (
                proposition.get("id"), proposition.get("cible"),
                _court(proposition.get("titre"), 60)))
            agir(ctx, "refuser",
                 {"id": proposition.get("id"),
                  "revision": proposition.get("revision")},
                 moment,
                 "%s : refuser %s (révision non demandée)" % (
                     libelle, proposition.get("id")))
        verifier("%s : objectifs actifs inchangés après refus des révisions "
                 "non demandées" % libelle,
                 _signature_actives(ctx.get("etat")) == avant,
                 "avant : %r ; après : %r"
                 % (avant, _signature_actives(ctx.get("etat"))))
        restantes = [p for p in _propositions(ctx.get("etat"))
                     if p.get("cible") and p.get("cible") not in permises]
        verifier("%s : aucune révision non demandée restante" % libelle,
                 not restantes,
                 "restantes : %r" % ([p.get("cible") for p in restantes],))
    else:
        print("      aucune révision non demandée")
    return ctx.get("etat")


def _ligne_fiches(etat) -> str:
    morceaux = []
    for fiche in (etat.get("fiches") or []) if isinstance(etat, dict) else []:
        if not isinstance(fiche, dict):
            continue
        morceaux.append("%s:%s r%s %r éch=%s cible=%s" % (
            fiche.get("id"), fiche.get("etat"), fiche.get("revision"),
            _court(fiche.get("titre"), 46), fiche.get("echeance") or "-",
            fiche.get("cible") or "-"))
    return " | ".join(morceaux) or "(aucune)"


def montrer(etat) -> None:
    print("      fiches %s" % _ligne_fiches(etat))


def agir(ctx, action: str, donnees: dict, moment: datetime,
         libelle: str | None = None, erreur_attendue: bool = False):
    """Un appel réel à Atelier.agir, avec état affiché ou erreur du contrat."""
    etiquette = libelle or ("agir %s %s" % (action, _court(
        json.dumps(donnees, ensure_ascii=False), 60)))
    etat, erreur = mesurer(
        etiquette, lambda: ctx["atelier"].agir(action, donnees, moment))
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


def tick(ctx, moment: datetime, libelle: str | None = None):
    """Atelier.tick puis relecture de l'état ; rend (état, appels consommés)."""
    avant = _appels_total()

    def action():
        ctx["atelier"].tick(moment)
        return ctx["atelier"].etat()

    etat, erreur = mesurer(libelle or ("tick %s" % moment.strftime("%Y-%m-%d %H:%M")),
                           action)
    if erreur is not None or not isinstance(etat, dict):
        return None, 0
    ctx["etat"] = etat
    return etat, _appels_total() - avant


def parler(ctx, moment: datetime, texte: str, libelle: str):
    etat = agir(ctx, "parler", {"texte": texte}, moment,
                "%s : parler « %s »" % (libelle, _court(texte, 60)))
    if etat is None:
        return None
    ctx["etat"] = etat
    retour = _dernier_retour(etat)
    if retour:
        print("      modèle : « %s »" % _court(retour, 140))
    return etat


def repondre(ctx, moment: datetime, texte: str, libelle: str):
    """Répond à la question en attente : c'est ce geste qui la lève."""
    etat = agir(ctx, "repondre", {"texte": texte}, moment,
                "%s : repondre « %s »" % (libelle, _court(texte, 50)))
    if etat is None:
        return None
    if not etat.get("erreur"):
        ctx["etat"] = etat
    return etat


def valider(ctx, fiche: dict, moment: datetime, libelle: str):
    donnees = {"id": fiche.get("id"), "revision": fiche.get("revision")}
    return agir(ctx, "valider", donnees, moment,
                "%s : valider %s r%s" % (libelle, donnees["id"], donnees["revision"]))


def valider_avancement(ctx, moment: datetime, libelle: str, cle: str, mots):
    """Valide une révision d'avancement, seulement sur la bonne cible et sans perte.

    Aucune proposition n'est exigée : le modèle peut répondre sans réviser.
    Une proposition ciblant une autre fiche, ou perdant étapes ou échéance,
    n'est jamais validée.
    """
    identifiant = ctx["fiches"].get(cle)
    etat = ctx.get("etat")
    avant = _fiche(etat, identifiant) if identifiant else None
    propositions = [p for p in _propositions(etat)
                    if p.get("cible") == identifiant] if identifiant else []
    if not propositions:
        print("      aucune proposition d'avancement sur %s" % cle)
        return etat
    proposition = propositions[0]
    nom = "%s / %s" % (libelle, cle)
    etapes_ok = verifier(
        "%s : étapes préservées" % nom,
        [str(e) for e in (proposition.get("etapes") or [])]
        == [str(e) for e in ((avant or {}).get("etapes") or [])],
        "avant : %r ; proposition : %r"
        % ((avant or {}).get("etapes"), proposition.get("etapes")))
    echeance_ok = verifier(
        "%s : échéance préservée" % nom,
        proposition.get("echeance") == (avant or {}).get("echeance"),
        "avant : %r ; proposition : %r"
        % ((avant or {}).get("echeance"), proposition.get("echeance")))
    verifier("%s : avancement en langage naturel" % nom,
             all(_cite(proposition.get("contenu") or "", groupe)
                 for groupe in mots),
             "contenu : %r" % _court(proposition.get("contenu"), 120))
    if not (etapes_ok and echeance_ok):
        print("      proposition d'avancement laissée en attente : perte")
        return etat
    neuf = valider(ctx, proposition, moment, nom)
    if not isinstance(neuf, dict) or neuf.get("erreur"):
        return etat
    apres = _fiche(neuf, identifiant)
    verifier("%s : fiche existante conservée" % nom,
             bool(apres) and apres.get("etat") == "actif",
             "fiche : %r" % (apres and {k: apres.get(k) for k in
                                       ("id", "etat", "revision")},))
    verifier("%s : révision résorbée" % nom,
             _fiche(neuf, proposition.get("id")) is None,
             "proposition encore présente : %r" % proposition.get("id"))
    montrer(neuf)
    return neuf


def attendus_etat(ctx, etat) -> set:
    """Priorité explicite et active si elle existe, sinon échéance la plus proche.

    La priorité ne s'ajoute pas à la première date : quand elle est explicite,
    elle seule justifie l'initiative, afin que le banc distingue les deux règles.
    """
    actives = _actives(etat)
    priorite = ctx.get("priorite")
    if priorite and any(f.get("id") == priorite for f in actives):
        return {priorite}
    datees = sorted((f for f in actives if f.get("echeance")),
                    key=lambda f: (f.get("echeance"), f.get("id")))
    return {datees[0]["id"]} if datees else set()


def _prioritaire(ctx, cle):
    """Identifiant à retenir comme priorité, seulement si sa révision a abouti."""
    identifiant = ctx["fiches"].get(cle)
    if not identifiant:
        return None
    if any(p.get("cible") == identifiant
           for p in _propositions(ctx.get("etat"))):
        return None
    return identifiant


def controler_question(ctx, etat, semaine: str, fiches_avant: int) -> str:
    """Vérifie que la question spontanée porte sur la bonne fiche source."""
    if not isinstance(etat, dict):
        verifier("%s : état lisible après tick" % semaine, False)
        return ""
    question = etat.get("question") or ""
    source = etat.get("source") or ""
    attendus = attendus_etat(ctx, etat)
    fiche = _fiche(etat, source)
    print("      question « %s »" % question)
    if fiche is not None:
        etapes = [_court(e, 55) for e in (fiche.get("etapes") or [])][:6]
        print("      source %s · %r · étapes %s" % (
            fiche.get("id"), _court(fiche.get("titre"), 70),
            json.dumps(etapes, ensure_ascii=False)))
    verifier("%s : question spontanée posée" % semaine, bool(question),
             "question : %r" % question)
    verifier("%s : source sur la bonne fiche" % semaine, source in attendus,
             "source=%r attendus=%r" % (source, sorted(attendus)))
    sujet = _mots_sujet(fiche) if fiche is not None else set()
    verifier("%s : question et source cohérentes sur le sujet" % semaine,
             bool(sujet) and _cite(question, sujet),
             "question : %r ; sujet : %r"
             % (_court(question, 100), sorted(sujet)[:8]))
    verifier("%s : aucune fiche créée par l'initiative" % semaine,
             len(etat.get("fiches") or []) == fiches_avant,
             "fiches : %d attendues : %d" % (len(etat.get("fiches") or []),
                                             fiches_avant))
    return question


def chercher_mesure(ctx, question: str, owner: str | None = None):
    """Recherche RAG réelle ; sa latence est chronométrée par l'instrumentation."""
    proprietaire = owner or ctx["owner"]
    trouves = ctx["stockage"].chercher(proprietaire, question)
    print("  · RAG %s « %s » — %s" % (
        proprietaire, _court(question, 60),
        json.dumps([cle for cle, _ in trouves], ensure_ascii=False)))
    return trouves


# ---------------------------------------------------------------------------
# Instrumentation locale : comptage des appels, latences et mesures
# ---------------------------------------------------------------------------


def _appels_total() -> int:
    return appels["interpreter"] + appels["initiative"]


def instrumenter_raisonnement() -> None:
    """Compte et borne les appels au modèle, sans toucher au raisonnement."""
    for nom in ("interpreter", "initiative"):
        original = getattr(raisonnement, nom)

        def enveloppe(*arguments, _nom=nom, _original=original, **options):
            if _appels_total() >= BUDGET_APPELS:
                appels["refuses"] += 1
                appels["echecs"] += 1
                raise RuntimeError(
                    "budget d'appels au modèle dépassé (%d)" % BUDGET_APPELS)
            appels[_nom] += 1
            try:
                return _original(*arguments, **options)
            except Exception:
                appels["echecs"] += 1
                raise

        enveloppe.__name__ = nom
        setattr(raisonnement, nom, enveloppe)


def instrumenter_stockage(stockage: Stockage) -> None:
    """Chronomètre chercher une fois, et compte à part les replis lexicaux.

    Le repli lexical s'exécute à l'intérieur de chercher : sa durée est déjà
    comprise dans la latence RAG, il n'est donc jamais additionné une seconde
    fois. Seuls son nombre et sa durée propre sont relevés.
    """
    original = stockage.chercher

    def chercheur(owner, question):
        debut = time.perf_counter()
        try:
            trouves = original(owner, question)
        finally:
            latences_rag.append({
                "owner": owner,
                "ms": round((time.perf_counter() - debut) * 1000.0, 1),
            })
        recherches["total"] += 1
        if not trouves:
            recherches["vides"] += 1
        return trouves

    stockage.chercher = chercheur

    repli = stockage._chercher_mots

    def chercheur_mots(owner, question):
        debut = time.perf_counter()
        try:
            trouves = repli(owner, question)
        finally:
            recherches["replis_ms"] = round(
                recherches["replis_ms"]
                + (time.perf_counter() - debut) * 1000.0, 1)
        recherches["replis"] += 1
        if not trouves:
            recherches["replis_vides"] += 1
        return trouves

    stockage._chercher_mots = chercheur_mots


# ---------------------------------------------------------------------------
# Gestes du scénario
# ---------------------------------------------------------------------------


def creer_objectif(ctx, moment: datetime, texte: str, motif: str, libelle: str,
                   echeance=None):
    """Parle, retient la seule proposition d'objectif du message, puis la valide.

    Une proposition dont le sujet ne reprend pas le message n'est jamais
    validée : le banc ne choisit pas un candidat approximatif à sa place.
    """
    etat = parler(ctx, moment, texte, libelle)
    if etat is None:
        return None
    # Une création ne demande aucune révision : tout ciblage est refusé.
    etat = refuser_intempestives(ctx, moment, libelle) or etat
    candidates = [p for p in _propositions(etat)
                  if p.get("type") == "objectif" and not p.get("cible")]
    if not candidates:
        verifier("%s : proposition d'objectif nouvelle" % libelle, False,
                 "propositions : %s" % _ligne_fiches(etat))
        return None
    correspondants = [
        p for p in candidates
        if _cite(json.dumps(p, ensure_ascii=False), (motif,))]
    verifier("%s : sujet du message repris" % libelle,
             bool(correspondants),
             "propositions : %r" % [
                 _court(p.get("titre"), 60) for p in candidates])
    if not correspondants:
        return None
    fiche = correspondants[0]
    verifier("%s : au moins deux jalons" % libelle,
             len(fiche.get("etapes") or []) >= 2,
             "étapes : %r" % (fiche.get("etapes") or [],))
    verifier("%s : échéance datée exacte" % libelle,
             bool(fiche.get("echeance")) and _date_exacte(
                 str(fiche.get("echeance")), echeance),
             "échéance : %r attendue : %r"
             % (fiche.get("echeance"), echeance))
    neuf = valider(ctx, fiche, moment, libelle)
    if not isinstance(neuf, dict) or neuf.get("erreur"):
        return None
    active = _fiche(neuf, fiche.get("id"))
    verifier("%s : fiche active après validation" % libelle,
             bool(active) and active.get("etat") == "actif",
             "fiche : %r" % (active and {k: active.get(k) for k in
                                        ("id", "etat", "revision")},))
    if not active:
        return None
    ctx["fiches"][motif] = active["id"]
    montrer(neuf)
    return active


def revisions(ctx, moment: datetime, message: str, libelle: str, cibles):
    """Un message d'arbitrage, des révisions ciblant des fiches existantes.

    ``cibles`` est une liste de (clé de fiche, vocabulaire de statut attendu,
    date de changement attendue ou None). Une révision n'est validée que si le
    modèle a bien ciblé la fiche existante et conservé ses étapes et son
    échéance ; toute perte interdit la validation.
    """
    etat = parler(ctx, moment, message, libelle)
    if etat is None:
        return None
    attendus = {ctx["fiches"].get(cle) for cle, _, _ in cibles}
    attendus.discard(None)
    excedent = [p for p in _propositions(etat)
                if p.get("cible") and p.get("cible") not in attendus]
    verifier("%s : aucune révision non demandée (qualité)" % libelle,
             not excedent,
             "excès : %r" % ([(p.get("cible"), _court(p.get("titre"), 40))
                              for p in excedent],))
    etat = refuser_intempestives(ctx, moment, libelle, attendus) or etat
    for cle, mots, attendue in cibles:
        identifiant = ctx["fiches"].get(cle)
        if not identifiant:
            verifier("%s : fiche %s connue" % (libelle, cle), False)
            continue
        avant = _fiche(etat, identifiant)
        if avant is None:
            verifier("%s : fiche %s encore active" % (libelle, cle), False,
                     "fiches : %s" % _ligne_fiches(etat))
            continue
        candidats = [p for p in _propositions(etat)
                     if p.get("cible") == identifiant]
        nom = "%s / %s" % (libelle, cle)
        if not verifier("%s : révision ciblant la fiche existante" % nom,
                        bool(candidats),
                        "cible attendue %s ; propositions %s"
                        % (identifiant, [p.get("cible") for p in _propositions(etat)])):
            continue
        proposition = candidats[0]
        etapes_ok = verifier(
            "%s : étapes préservées" % nom,
            [str(e) for e in (proposition.get("etapes") or [])]
            == [str(e) for e in (avant.get("etapes") or [])],
            "avant : %r ; proposition : %r" % (
                avant.get("etapes"), proposition.get("etapes")))
        echeance_ok = verifier(
            "%s : échéance préservée" % nom,
            proposition.get("echeance") == avant.get("echeance"),
            "avant : %r ; proposition : %r" % (
                avant.get("echeance"), proposition.get("echeance")))
        verifier("%s : contenu actualisé" % nom,
                 proposition.get("contenu") != avant.get("contenu"),
                 "contenu : %r" % _court(proposition.get("contenu"), 120))
        verifier("%s : nouveau statut en langage naturel" % nom,
                 _cite(proposition.get("contenu") or "", mots),
                 "contenu : %r" % _court(proposition.get("contenu"), 120))
        if attendue:
            verifier("%s : date de changement exacte" % nom,
                     _date_exacte(proposition.get("contenu") or "", attendue),
                     "contenu : %r attendue : %r"
                     % (_court(proposition.get("contenu"), 120), attendue))
        if not (etapes_ok and echeance_ok):
            print("      révision non validée : étapes ou échéance perdues")
            continue
        neuf = valider(ctx, proposition, moment, nom)
        if not isinstance(neuf, dict) or neuf.get("erreur"):
            continue
        etat = neuf
        apres = _fiche(etat, identifiant)
        verifier("%s : fiche existante conservée" % nom,
                 bool(apres) and apres.get("id") == identifiant
                 and apres.get("etat") == "actif",
                 "fiche : %r" % (apres and {k: apres.get(k) for k in
                                            ("id", "etat", "revision")},))
        verifier("%s : révision résorbée" % nom,
                 _fiche(etat, proposition.get("id")) is None,
                 "proposition encore présente : %r" % proposition.get("id"))
        natif = ctx["stockage"].lire(ctx["owner"], identifiant)
        verifier("%s : statut écrit dans le stockage natif" % nom,
                 isinstance(natif, str) and _cite(natif, mots),
                 "natif : %r" % _court(natif, 120))
        montrer(etat)
    return etat


# ---------------------------------------------------------------------------
# Six semaines simulées
# ---------------------------------------------------------------------------

MESSAGE_BREVET = (
    "Mon objectif est de réussir la certification de plongée sous-marine "
    "niveau 2. Jalon 1 : réussir l'examen théorique le 16 janvier 2027. "
    "Jalon 2 : valider les exercices en fosse le 23 janvier 2027. "
    "Jalon 3 : obtenir le brevet en mer le 30 janvier 2027. Je considérerai "
    "l'objectif atteint quand je serai certifié niveau 2."
)

MESSAGE_LEVAIN = (
    "Mon objectif est de cuire un pain au levain avec une mie régulière. "
    "Jalon 1 : entretenir le levain pendant deux semaines, jusqu'au 25 janvier "
    "2027. Jalon 2 : réussir trois fournées tests avant le 10 février 2027. "
    "Jalon 3 : cuire la fournée finale le 20 février 2027. Objectif atteint "
    "quand la mie est régulière et la croûte fine."
)

MESSAGE_BROCHURE = (
    "Mon objectif est de finaliser la brochure du club d'astronomie. "
    "Jalon 1 : rassembler les textes avant le 22 janvier 2027. "
    "Jalon 2 : terminer la mise en page avant le 5 février 2027. "
    "Jalon 3 : livrer la brochure imprimée le 12 février 2027 pour l'assemblée. "
    "Objectif atteint quand la brochure est imprimée et distribuée."
)

MESSAGE_PRIORITE_BROCHURE = (
    "À partir d'aujourd'hui, lundi 18 janvier 2027, ma priorité passe à la "
    "brochure du club d'astronomie : elle passe avant la plongée et le pain au "
    "levain."
)

MESSAGE_ARBITRAGE = (
    "Depuis ce lundi 25 janvier 2027, ma priorité revient à la certification de "
    "plongée ; je mets la brochure du club d'astronomie en attente jusqu'à "
    "nouvel ordre."
)

MESSAGE_REPRISE = (
    "Depuis ce lundi 1er février 2027, je reprends la brochure du club "
    "d'astronomie comme priorité."
)

MESSAGE_RAPPEL = "Où en est mon pain au levain ?"

MESSAGE_AVANCEMENT = "Deux fournées tests sont faites ; la troisième reste à faire."


def semaine_1(ctx) -> None:
    print("\n== Semaine 1 — lundi 11 janvier 2027 : trois objectifs concurrents ==")
    moment = _t(2027, 1, 11, 9, 0)
    creer_objectif(ctx, moment, MESSAGE_BREVET, "plong",
                   "semaine 1 : objectif brevet de plongée", (30, 1, 2027))
    creer_objectif(ctx, moment + timedelta(minutes=10), MESSAGE_LEVAIN, "levain",
                   "semaine 1 : objectif pain au levain", (20, 2, 2027))
    creer_objectif(ctx, moment + timedelta(minutes=20), MESSAGE_BROCHURE,
                   "brochure", "semaine 1 : objectif brochure", (12, 2, 2027))
    actives = _actives(ctx["etat"])
    verifier("semaine 1 : trois objectifs actifs en parallèle",
             len(actives) == 3,
             "actifs : %r" % [(f.get("id"), f.get("titre")) for f in actives])

    fiches_avant = len(ctx["etat"].get("fiches") or [])
    etat, consommes = tick(ctx, moment + timedelta(minutes=30),
                           "semaine 1 : tick 09:30")
    controler_question(ctx, etat, "semaine 1", fiches_avant)
    verifier("semaine 1 : une seule initiative pour ce tick", consommes == 1,
             "appels consommés : %d" % consommes)
    moment = moment + timedelta(minutes=40)
    repondre(ctx, moment, "J'ai révisé la théorie hier soir, la fosse est "
                          "réservée samedi.", "semaine 1 : réponse à la question")
    refuser_intempestives(ctx, moment + timedelta(minutes=1),
                          "semaine 1 : réponse")


def semaine_2(ctx) -> None:
    print("\n== Semaine 2 — lundi 18 janvier 2027 : priorité explicite à la brochure ==")
    moment = _t(2027, 1, 18, 9, 0)
    etat = revisions(ctx, moment, MESSAGE_PRIORITE_BROCHURE,
                     "semaine 2 : priorité brochure",
                     [("brochure", ("priorit", "d'abord", "premier plan"),
                       (18, 1, 2027))])
    if isinstance(etat, dict):
        ctx["priorite"] = _prioritaire(ctx, "brochure")

    fiches_avant = len(ctx["etat"].get("fiches") or [])
    etat, consommes = tick(ctx, moment + timedelta(minutes=40),
                           "semaine 2 : tick 09:40")
    question = controler_question(ctx, etat, "semaine 2", fiches_avant)
    verifier("semaine 2 : une seule initiative pour ce tick", consommes == 1,
             "appels consommés : %d" % consommes)

    ajour = agir(ctx, "plus_tard", {}, moment + timedelta(minutes=50),
                 "semaine 2 : plus_tard 09:50")
    verifier("semaine 2 : report accepté",
             isinstance(ajour, dict) and not ajour.get("erreur")
             and not ajour.get("question"),
             "état : %r" % (ajour and ajour.get("question"),))

    etat, consommes = tick(ctx, moment + timedelta(minutes=70),
                           "semaine 2 : tick 10:10 (report en cours)")
    verifier("semaine 2 : silence pendant le report",
             isinstance(etat, dict) and not etat.get("question"),
             "question : %r" % (etat and etat.get("question"),))
    verifier("semaine 2 : aucun appel pendant le report", consommes == 0,
             "appels consommés : %d" % consommes)

    etat, consommes = tick(ctx, moment + timedelta(minutes=110),
                           "semaine 2 : tick 11:05 (report écoulé)")
    verifier("semaine 2 : même question reprise après le report",
             isinstance(etat, dict) and etat.get("question") == question,
             "question : %r attendue : %r"
             % (etat and etat.get("question"), question))
    verifier("semaine 2 : reprise sans nouvel appel modèle", consommes == 0,
             "appels consommés : %d" % consommes)

    repondre(ctx, moment + timedelta(minutes=120),
             "La mise en page avance ; je dois encore relire les légendes.",
             "semaine 2 : réponse à la question")
    refuser_intempestives(ctx, moment + timedelta(minutes=121),
                          "semaine 2 : réponse")


def semaine_3(ctx) -> None:
    print("\n== Semaine 3 — lundi 25 janvier 2027 : arbitrage inverse et mise en attente ==")
    moment = _t(2027, 1, 25, 9, 0)
    etat = revisions(ctx, moment, MESSAGE_ARBITRAGE,
                     "semaine 3 : arbitrage inverse",
                     [("plong", ("priorit", "d'abord", "premier plan"),
                       (25, 1, 2027)),
                      ("brochure", ("attente", "second plan", "report",
                                    "suspens", "differe"), None)])
    if isinstance(etat, dict):
        ctx["priorite"] = _prioritaire(ctx, "plong")

    fiches_avant = len(ctx["etat"].get("fiches") or [])
    etat, consommes = tick(ctx, moment + timedelta(minutes=40),
                           "semaine 3 : tick 09:40")
    controler_question(ctx, etat, "semaine 3", fiches_avant)
    verifier("semaine 3 : une seule initiative pour ce tick", consommes == 1,
             "appels consommés : %d" % consommes)
    repondre(ctx, moment + timedelta(minutes=60),
             "La fosse s'est bien passée ; il reste la sortie en mer.",
             "semaine 3 : réponse à la question")
    refuser_intempestives(ctx, moment + timedelta(minutes=61),
                          "semaine 3 : réponse")


def semaine_4(ctx) -> None:
    print("\n== Semaine 4 — lundi 1er février 2027 : reprise de la brochure ==")
    moment = _t(2027, 2, 1, 8, 40)
    pause = agir(ctx, "pause", {"pause": True}, moment, "semaine 4 : pause")
    verifier("semaine 4 : pause acceptée",
             isinstance(pause, dict) and not pause.get("erreur") and pause.get("pause"),
             "pause : %r" % (pause and pause.get("pause"),))
    etat, consommes = tick(ctx, moment + timedelta(minutes=10),
                           "semaine 4 : tick 08:50 (pause)")
    verifier("semaine 4 : silence pendant la pause",
             isinstance(etat, dict) and not etat.get("question"),
             "question : %r" % (etat and etat.get("question"),))
    verifier("semaine 4 : aucun appel modèle pendant la pause", consommes == 0,
             "appels consommés : %d" % consommes)
    agir(ctx, "pause", {"pause": False}, moment + timedelta(minutes=15),
         "semaine 4 : reprise du compagnon")

    moment = _t(2027, 2, 1, 9, 0)
    etat = revisions(ctx, moment, MESSAGE_REPRISE,
                     "semaine 4 : reprise brochure",
                     [("brochure", ("priorit", "reprend", "reprise",
                                    "de nouveau"), (1, 2, 2027))])
    if isinstance(etat, dict):
        ctx["priorite"] = _prioritaire(ctx, "brochure")

    fiches_avant = len(ctx["etat"].get("fiches") or [])
    etat, consommes = tick(ctx, moment + timedelta(minutes=40),
                           "semaine 4 : tick 09:40")
    controler_question(ctx, etat, "semaine 4", fiches_avant)
    verifier("semaine 4 : une seule initiative pour ce tick", consommes == 1,
             "appels consommés : %d" % consommes)
    repondre(ctx, moment + timedelta(minutes=60),
             "J'ai relu les légendes et la couverture est prête.",
             "semaine 4 : réponse à la question")
    refuser_intempestives(ctx, moment + timedelta(minutes=61),
                          "semaine 4 : réponse")


def semaine_5(ctx) -> None:
    print("\n== Semaine 5 — lundi 8 février 2027 : clôture des objectifs passés ==")
    moment = _t(2027, 2, 8, 9, 0)
    for cle, libelle in (("plong", "semaine 5 : clôture du brevet"),
                         ("brochure", "semaine 5 : clôture de la brochure")):
        fiche = _fiche(ctx["etat"], ctx["fiches"].get(cle))
        if fiche is None:
            verifier("%s : fiche active à clore" % libelle, False,
                     "fiches : %s" % _ligne_fiches(ctx["etat"]))
            continue
        etat = agir(ctx, "terminer",
                    {"id": fiche.get("id"), "revision": fiche.get("revision")},
                    moment, libelle)
        if isinstance(etat, dict) and not etat.get("erreur"):
            ctx["etat"] = etat
    ctx["priorite"] = None
    actives = _actives(ctx["etat"])
    verifier("semaine 5 : seule la fiche restante est active", len(actives) == 1,
             "actifs : %r" % [(f.get("id"), f.get("titre")) for f in actives])

    fiches_avant = len(ctx["etat"].get("fiches") or [])
    etat, consommes = tick(ctx, moment + timedelta(minutes=40),
                           "semaine 5 : tick 09:40")
    question = controler_question(ctx, etat, "semaine 5", fiches_avant)
    verifier("semaine 5 : une seule initiative pour ce tick", consommes == 1,
             "appels consommés : %d" % consommes)

    # L'avancement réel lève la question : deux fournées faites, la troisième
    # reste à faire. C'est un appel au modèle de plus, compté dans la cible.
    etat = repondre(ctx, moment + timedelta(minutes=50), MESSAGE_AVANCEMENT,
                    "semaine 5 : réponse sur l'avancement")
    verifier("semaine 5 : question levée par la réponse d'avancement",
             isinstance(etat, dict) and not etat.get("erreur")
             and not etat.get("question") and bool(question),
             "question : %r ; erreur : %r" % (
                 etat and etat.get("question"), etat and etat.get("erreur")))
    etat = refuser_intempestives(ctx, moment + timedelta(minutes=51),
                                 "semaine 5 : réponse",
                                 (ctx["fiches"].get("levain"),)) or etat
    valider_avancement(ctx, moment + timedelta(minutes=55),
                       "semaine 5 : avancement du levain", "levain",
                       (("fournee",), ("deux",), ("trois", "3", "reste")))


def semaine_6(ctx) -> None:
    print("\n== Semaine 6 — lundi 15 février 2027 : rappel libre ==")
    moment = _t(2027, 2, 15, 9, 0)
    trouves = chercher_mesure(ctx, MESSAGE_RAPPEL)
    verifier("semaine 6 : la fiche au levain est retrouvée par le RAG",
             any(cle == ctx["fiches"].get("levain") for cle, _ in trouves),
             "fiches : %r" % ([cle for cle, _ in trouves],))

    avant = len(ctx["etat"].get("fiches") or [])
    etat = parler(ctx, moment, MESSAGE_RAPPEL, "semaine 6 : rappel libre")
    if isinstance(etat, dict):
        etat = refuser_intempestives(ctx, moment + timedelta(minutes=1),
                                     "semaine 6 : rappel libre",
                                     (ctx["fiches"].get("levain"),)) or etat
        reponse = ""
        for item in reversed(etat.get("messages") or []):
            if isinstance(item, dict) and item.get("role") == "assistant":
                reponse = item.get("texte") or ""
                break
        verifier("semaine 6 : réponse de rappel liée au levain",
                 _cite(reponse, ("levain", "pain", "mie", "fournee")),
                 "réponse : %r" % _court(reponse, 180))
        verifier("semaine 6 : avancement réel rappelé (deux fournées, "
                 "troisième à faire)",
                 _cite(reponse, ("deux", "2")) and _cite(reponse, ("fourn",))
                 and _cite(reponse, ("trois", "3", "reste", "encore")),
                 "réponse : %r" % _court(reponse, 180))
        verifier("semaine 6 : pas d'affirmation que le but est atteint",
                 not _cite(reponse, ("objectif atteint", "but atteint",
                                     "objectif est atteint", "but est atteint",
                                     "c'est termine", "c'est fait")),
                 "réponse : %r" % _court(reponse, 180))
        verifier("semaine 6 : aucune fiche inventée par une question",
                 len(etat.get("fiches") or []) == avant,
                 "fiches : %d attendues : %d"
                 % (len(etat.get("fiches") or []), avant))
        messages = etat.get("messages") or []
        premier = next((item for item in messages
                        if isinstance(item, dict) and item.get("role") == "user"), {})
        verifier("semaine 6 : même compte et historique continu",
                 _cite(premier.get("texte") or "", ("certification", "plongee")),
                 "premier message : %r" % _court(premier.get("texte"), 100))


def rouvrir(ctx) -> None:
    print("\n== Réouverture de l'Atelier sur le même stockage ==")
    reference = ctx["atelier"].etat()
    ctx["stockage"].fermer()
    ctx["stockage"] = None
    neuf, erreur = mesurer("réouverture du Stockage", lambda: Stockage(RACINE))
    if erreur is not None or neuf is None:
        verifier("stockage rouvert sur le même dossier", False, str(erreur))
        return
    ctx["stockage"] = neuf
    instrumenter_stockage(neuf)
    ctx["atelier"] = Atelier(neuf, ctx["owner"])
    apres = ctx["atelier"].etat()
    ctx["etat"] = apres
    verifier("réouverture : mêmes fiches, états et révisions",
             _signature(apres) == _signature(reference),
             "avant : %r ; après : %r"
             % (_signature(reference), _signature(apres)))
    verifier("réouverture : historique conservé",
             len(apres.get("messages") or []) == len(reference.get("messages") or []),
             "avant : %d ; après : %d"
             % (len(reference.get("messages") or []),
                len(apres.get("messages") or [])))
    verifier("réouverture : question en attente conservée",
             apres.get("question") == reference.get("question")
             and apres.get("source") == reference.get("source"),
             "question : %r ; source : %r"
             % (apres.get("question"), apres.get("source")))
    connus = ctx["fiches"]
    verifier("réouverture : les trois objectifs restent connus",
             len(connus) == 3 and all(_fiche(apres, identifiant) is not None
                                      for identifiant in connus.values()),
             "connus : %r ; fiches : %s"
             % (sorted(connus), _ligne_fiches(apres)))


def isolation(ctx) -> None:
    print("\n== Isolation d'un second compte ==")
    temoin = Atelier(ctx["stockage"], "temoin")
    etat = temoin.etat()
    verifier("compte témoin sans fiche ni message",
             not etat.get("fiches") and not etat.get("messages"),
             "état : %r" % (etat and {"fiches": etat.get("fiches"),
                                      "messages": etat.get("messages")},))
    trouves = chercher_mesure(ctx, "brochure du club d'astronomie", owner="temoin")
    verifier("compte témoin isolé dans la recherche RAG", trouves == [],
             "fiches : %r" % (trouves,))
    with ctx["stockage"].workspace.db() as db:
        cles = db.execute(
            "SELECT COUNT(*) FROM compagnon_cles WHERE owner=?",
            ("temoin",)).fetchone()[0]
    verifier("aucune clé native pour le compte témoin", int(cles) == 0,
             "compagnon_cles : %d" % int(cles))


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


def verifier_mode(mesures) -> None:
    """Variante compacte par défaut avec le modèle Mistral-5 chargé."""
    mode = os.environ.get("KIARA_COMPAGNON_MODE", "").strip().lower()
    modele = os.environ.get("KIARA_COMPAGNON_LLM_MODEL", "").strip()
    compact = mode == "compact" or (modele.startswith("Mistral-5")
                                    and mode != "reference")
    attendues = {getattr(raisonnement, "CONSIGNE_COMPACTE", None),
                 getattr(raisonnement, "CONSIGNE_INITIATIVE_COMPACTE", None)}
    attendues.discard(None)
    systemes = [m.get("systeme") for m in mesures
                if isinstance(m.get("systeme"), str) and m.get("systeme")]
    if not compact:
        print("  · mode : %s, consignes de référence"
              % (mode or "défaut sans modèle Mistral-5"))
        return
    hors = sorted({len(texte) for texte in systemes if texte not in attendues})
    verifier("variante compacte employée par défaut avec %s"
             % (modele or "le modèle courant"),
             bool(attendues) and bool(systemes)
             and all(texte in attendues for texte in systemes),
             "consignes hors compacte (longueurs) : %r" % (hors,))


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
    verifier("systeme et contexte exacts, non vides",
             all(isinstance(m.get("systeme"), str) and m.get("systeme")
                 and isinstance(m.get("contexte"), str) and m.get("contexte")
                 for m in mesures))
    verifier_mode(mesures)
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
    durees = [item["ms"] for item in items if isinstance(item.get("ms"), (int, float))]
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


def lancer(nom: str, fonction, ctx) -> None:
    """Une semaine en échec n'empêche pas les suivantes."""
    try:
        fonction(ctx)
    except Exception:
        verifier("%s sans exception imprévue" % nom, False,
                 traceback.format_exc(limit=3).strip().splitlines()[-1])


def main() -> int:
    _utf8()
    debut = time.perf_counter()
    print("Recette hebdomadaire mémoire-compagnon — six semaines, données inventées")
    print("Bac : %s" % RACINE)
    print("Raisonnement : %s" % getattr(raisonnement, "__file__", "?"))
    print("Modèle : %s" % (os.environ.get("KIARA_COMPAGNON_LLM_MODEL", "").strip()
                           or "défaut local"))
    print("Mode : %s" % (os.environ.get("KIARA_COMPAGNON_MODE", "").strip() or "défaut"))
    print("Appels au modèle : %d au plus (cible %d)"
          % (BUDGET_APPELS, APPELS_ATTENDUS))

    instrumenter_raisonnement()
    RACINE.mkdir(parents=True, exist_ok=True)
    ctx = {"owner": "camille", "fiches": {}, "priorite": None,
           "stockage": None, "atelier": None, "etat": {}}

    stockage = None
    try:
        stockage, erreur = mesurer("ouverture du Stockage",
                                   lambda: Stockage(RACINE), compter_echec=False)
        if erreur is not None or stockage is None:
            verifier("stockage isolé ouvert", False, str(erreur))
        else:
            instrumenter_stockage(stockage)
            verifier("stockage ouvert sous le banc de laboratoire",
                     str(stockage.root).lower().startswith(str(LAB).lower()),
                     str(stockage.root))
            ctx["stockage"] = stockage
            ctx["atelier"] = Atelier(stockage, ctx["owner"])
            ctx["etat"] = ctx["atelier"].etat()

            lancer("semaine 1", semaine_1, ctx)
            lancer("semaine 2", semaine_2, ctx)
            lancer("semaine 3", semaine_3, ctx)
            lancer("semaine 4", semaine_4, ctx)
            lancer("semaine 5", semaine_5, ctx)
            lancer("semaine 6", semaine_6, ctx)
            lancer("réouverture", rouvrir, ctx)
            lancer("isolation", isolation, ctx)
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
    verifier("appels au modèle conformes à la cible (%d à %d)"
             % (APPELS_ATTENDUS, BUDGET_APPELS),
             APPELS_ATTENDUS <= total <= BUDGET_APPELS,
             "appels : %d" % total)
    mesures = agreger_mesures()
    verifier("latence RAG mesurée", bool(latences_rag),
             "%d recherche(s)" % len(latences_rag))

    duree = time.perf_counter() - debut
    resume = {
        "ok": echouees == 0,
        "reussies": reussies,
        "echouees": echouees,
        "appels": {
            "total": total,
            "max": BUDGET_APPELS,
            "interpreter": appels["interpreter"],
            "initiative": appels["initiative"],
            "echecs": appels["echecs"],
            "refuses": appels["refuses"],
        },
        "modele": os.environ.get("KIARA_COMPAGNON_LLM_MODEL", "").strip() or "défaut",
        "mesures": mesures,
        "latences_ms": {
            "actions": _resume_latences(latences_actions),
            "appels": _resume_latences(
                [{"ms": m.get("ms")} for m in getattr(raisonnement, "MESURES", [])]
                if isinstance(getattr(raisonnement, "MESURES", None), list) else []),
            "rag": _resume_latences(latences_rag),
        },
        "recherches": {
            "total": recherches["total"],
            "sans_donnees": recherches["vides"],
            "replis_lexicaux": recherches["replis"],
            "replis_sans_donnees": recherches["replis_vides"],
            "replis_ms": round(recherches["replis_ms"], 1),
        },
        "revisions_non_demandees": {
            "total": len(intempestives),
            "details": intempestives,
        },
        "echecs": [r["nom"] for r in resultats if not r["ok"]],
        "echecs_detail": [{"nom": r["nom"], "detail": _court(r.get("detail"), 200)}
                          for r in resultats if not r["ok"]],
        "dossier": str(RACINE),
        "duree_s": round(duree, 1),
    }
    print("\nRésumé : %d réussies, %d échouées, %.1f s, %d appel(s) au modèle."
          % (reussies, echouees, duree, total))
    print("Recherches : %d, sans données : %d, replis lexicaux : %d, "
          "recherches RAG mesurées : %d."
          % (recherches["total"], recherches["vides"], recherches["replis"],
             len(latences_rag)))
    print("Révisions non demandées refusées : %d." % len(intempestives))
    for refus in intempestives:
        print("  — %s · %s → cible %s" % (
            refus.get("tour"), _court(refus.get("titre"), 60),
            refus.get("cible")))
    if echouees:
        print("Ratés : %s" % " ; ".join(
            "%s (%s)" % (r["nom"], _court(r.get("detail"), 120))
            for r in resultats if not r["ok"]))
    print(json.dumps(resume, ensure_ascii=False, separators=(",", ":")))
    return 0 if echouees == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
