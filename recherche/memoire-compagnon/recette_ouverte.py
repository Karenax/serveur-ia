# -*- coding: utf-8 -*-
"""Recette ouverte du compagnon de mémoire — Atelier et raisonnement.

Exécution (services locaux déjà démarrés) :
    D:/OpenViking/venv/Scripts/python.exe \
        'D:/Serveur IA/recherche/memoire-compagnon/recette_ouverte.py'

Contre-épreuves seules (scénario 5, sans les quatre autres scénarios) :
    D:/OpenViking/venv/Scripts/python.exe \
        'D:/Serveur IA/recherche/memoire-compagnon/recette_ouverte.py' --contre-epreuves

La recette est autonome, en UTF-8, sans mock : elle ouvre un dossier neuf sous
D:/temp/kiara-compagnon-lab/ouverte-20261221/test-<uuid> avec le vrai Stockage
et le vrai Atelier. Données entièrement inventées ; aucune lecture ni écriture
de production, aucun Bureau Pilote, aucune donnée réelle.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
import uuid
from datetime import datetime, timedelta
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
LAB = Path("D:/temp/kiara-compagnon-lab")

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

RACINE = LAB / "ouverte-20261221" / ("test-" + uuid.uuid4().hex[:12])

resultats: list[dict] = []
latences: list[dict] = []
reussies = 0
echouees = 0


# ---------------------------------------------------------------------------
# Journal et outils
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
    """Exécute un appel réel, mesure sa durée et n'avale jamais l'exception.

    Toute exception compte comme un échec de la recette, même si le scénario
    s'arrête ensuite : un retour prématuré ne doit pas masquer la panne.
    """
    debut = time.perf_counter()
    valeur = None
    erreur = None
    try:
        valeur = fonction()
    except Exception as exc:  # un scénario peut échouer sans arrêter les autres
        erreur = "%s: %s" % (type(exc).__name__, exc)
    duree = (time.perf_counter() - debut) * 1000.0
    latences.append({"appel": libelle, "ms": round(duree, 1)})
    if erreur:
        print("  ! %s — %.0f ms — %s" % (libelle, duree, erreur))
        if compter_echec:
            verifier("appel sans exception : %s" % libelle, False, erreur)
    else:
        print("  · %s — %.0f ms" % (libelle, duree))
    return valeur, erreur


def maintenant(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def _texte_court(valeur, taille: int = 120) -> str:
    texte = "" if valeur is None else str(valeur)
    texte = " ".join(texte.split())
    return texte if len(texte) <= taille else texte[:taille] + "…"


def condense(etat: dict) -> dict:
    """Vue compacte mais exacte de l'état rendu par l'Atelier."""
    if not isinstance(etat, dict):
        return {"brut": _texte_court(repr(etat))}
    fiches = []
    for fiche in etat.get("fiches") or []:
        if not isinstance(fiche, dict):
            continue
        fiches.append({
            "id": fiche.get("id"),
            "type": fiche.get("type"),
            "etat": fiche.get("etat"),
            "rev": fiche.get("revision"),
            "titre": fiche.get("titre"),
            "echeance": fiche.get("echeance"),
            "cible": fiche.get("cible"),
            "etapes": len(fiche.get("etapes") or []),
        })
    return {
        "fiches": fiches,
        "pause": etat.get("pause"),
        "question": etat.get("question"),
        "source": etat.get("source"),
        "messages": len(etat.get("messages") or []),
    }


def montrer(etat) -> None:
    print("      état %s" % json.dumps(condense(etat), ensure_ascii=False))


def agir(atelier: Atelier, action: str, donnees: dict, moment: datetime,
         libelle: str | None = None, erreur_attendue: bool = False) -> dict | None:
    """Un appel réel à Atelier.agir, avec état affiché ou erreur du contrat.

    Une erreur rendue par l'Atelier compte comme un échec, sauf lorsqu'elle est
    explicitement attendue par le scénario (révision périmée, par exemple).
    """
    etiquette = libelle or ("agir %s %s" % (action, _texte_court(
        json.dumps(donnees, ensure_ascii=False), 70)))
    etat, erreur = mesurer(etiquette, lambda: atelier.agir(action, donnees, moment))
    if erreur is not None:
        return None
    if isinstance(etat, dict) and etat.get("erreur"):
        print("      erreur rendue %r" % etat.get("erreur"))
        if not erreur_attendue:
            verifier("action %s sans erreur rendue" % action, False,
                     str(etat.get("erreur")))
    else:
        montrer(etat)
    return etat


def tick(atelier: Atelier, moment: datetime) -> dict | None:
    """Atelier.tick puis relecture de l'état (tick renvoie None au contrat)."""
    def action():
        atelier.tick(moment)
        return atelier.etat()

    etat, erreur = mesurer("tick %s" % moment.strftime("%Y-%m-%d %H:%M"), action)
    if erreur is not None:
        return None
    montrer(etat)
    return etat


def propositions(etat: dict | None) -> list[dict]:
    if not isinstance(etat, dict):
        return []
    return [f for f in (etat.get("fiches") or [])
            if isinstance(f, dict) and f.get("etat") == "proposition"]


def actives(etat: dict | None) -> list[dict]:
    if not isinstance(etat, dict):
        return []
    return [f for f in (etat.get("fiches") or [])
            if isinstance(f, dict) and f.get("etat") == "actif"]


def par_id(etat: dict | None, identifiant: str) -> dict | None:
    if not isinstance(etat, dict):
        return None
    for fiche in etat.get("fiches") or []:
        if isinstance(fiche, dict) and fiche.get("id") == identifiant:
            return fiche
    return None


def natif(stockage: Stockage, owner: str) -> tuple[int, int]:
    """Lignes indexables et souvenirs natifs écrits pour ce compte."""
    with stockage.workspace.db() as db:
        cles = db.execute(
            "SELECT COUNT(*) FROM compagnon_cles WHERE owner=?", (owner,)).fetchone()[0]
        souvenirs = db.execute(
            "SELECT COUNT(*) FROM personal_memories WHERE owner=?", (owner,)).fetchone()[0]
    return int(cles), int(souvenirs)


def parler(atelier: Atelier, texte: str, moment: datetime) -> dict | None:
    return agir(atelier, "parler", {"texte": texte}, moment,
                "parler « %s »" % _texte_court(texte, 60))


def valider(atelier: Atelier, fiche: dict, moment: datetime) -> dict | None:
    donnees = {"id": fiche.get("id"), "revision": fiche.get("revision")}
    return agir(atelier, "valider", donnees, moment,
                "valider %s rev=%s" % (donnees["id"], donnees["revision"]))


def _normalise(texte: str) -> str:
    import unicodedata

    decompose = unicodedata.normalize("NFKD", texte or "")
    sans = "".join(c for c in decompose if not unicodedata.combining(c))
    return " ".join(sans.replace("\u2019", "'").lower().split())


def cite(texte: str, mots: tuple[str, ...]) -> bool:
    normalise = _normalise(texte)
    return any(mot in normalise for mot in mots)


# ---------------------------------------------------------------------------
# Scénario 1 — engagement, échéance, question, réponse libre, clôture
# ---------------------------------------------------------------------------


def scenario_engagement(stockage: Stockage) -> None:
    print("\n== 1. Engagement daté, question et clôture ==")
    owner = "lea"
    atelier = Atelier(stockage, owner)
    moment = maintenant("2027-03-18T10:00:00")
    texte = ("Je me suis engagé à remettre la maquette de la serre à Léa "
             "le 18 mars 2027 à 15 h.")

    etat = parler(atelier, texte, moment)
    if etat is None:
        verifier("scénario 1 : parler exécuté", False, "aucun état rendu")
        return
    candidates = propositions(etat)
    verifier("scénario 1 : une proposition est rendue", len(candidates) >= 1,
             "propositions : %r" % (condense(etat)["fiches"],))
    engagement = next(
        (f for f in candidates if f.get("type") == "engagement"),
        candidates[0] if candidates else None)
    if engagement is None:
        return
    verifier("scénario 1 : type engagement",
             engagement.get("type") == "engagement",
             "type observé : %r" % (engagement.get("type"),))
    verifier("scénario 1 : échéance 2027-03-18T15:00",
             engagement.get("echeance") == "2027-03-18T15:00",
             "échéance observée : %r" % (engagement.get("echeance"),))
    verifier("scénario 1 : aucun engagement actif avant validation",
             not actives(etat), "fiches actives : %r" % (actives(etat),))
    cles, souvenirs = natif(stockage, owner)
    verifier("scénario 1 : rien de natif avant validation",
             cles == 0 and souvenirs == 0,
             "compagnon_cles=%d personal_memories=%d" % (cles, souvenirs))

    etat = valider(atelier, engagement, moment)
    if etat is None:
        return
    fiche = par_id(etat, engagement.get("id"))
    verifier("scénario 1 : fiche active après validation",
             bool(fiche) and fiche.get("etat") == "actif",
             "fiche : %r" % (fiche and {k: fiche.get(k) for k in
                                        ("id", "etat", "revision", "echeance")},))
    cles, souvenirs = natif(stockage, owner)
    verifier("scénario 1 : écriture native après validation",
             cles >= 1 and souvenirs >= 1,
             "compagnon_cles=%d personal_memories=%d" % (cles, souvenirs))

    agir(atelier, "pause", {"pause": True}, moment)
    etat = tick(atelier, maintenant("2027-03-18T11:00:00"))
    verifier("scénario 1 : silence pendant la pause",
             isinstance(etat, dict) and not etat.get("question"),
             "question : %r" % (etat and etat.get("question"),))

    agir(atelier, "pause", {"pause": False}, moment)
    etat = tick(atelier, maintenant("2027-03-18T11:05:00"))
    question = etat.get("question") if isinstance(etat, dict) else ""
    source = etat.get("source") if isinstance(etat, dict) else ""
    verifier("scénario 1 : question pertinente sur l'engagement",
             bool(question) and cite(question, ("maquette", "serre", "lea", "remise")),
             "question : %r" % (question,))
    verifier("scénario 1 : source = fiche de l'engagement",
             bool(source) and source == engagement.get("id"),
             "source : %r attendu : %r" % (source, engagement.get("id")))

    etat = tick(atelier, maintenant("2027-03-18T11:15:00"))
    verifier("scénario 1 : question unique et persistante",
             isinstance(etat, dict) and etat.get("question") == question,
             "question : %r" % (etat and etat.get("question"),))

    etat = agir(atelier, "plus_tard", {}, maintenant("2027-03-18T11:20:00"))
    verifier("scénario 1 : plus_tard sans erreur",
             isinstance(etat, dict) and not etat.get("erreur"),
             "état : %r" % (etat and condense(etat),))
    etat = tick(atelier, maintenant("2027-03-18T11:50:00"))
    verifier("scénario 1 : aucune question avant une heure",
             isinstance(etat, dict) and not etat.get("question"),
             "question : %r" % (etat and etat.get("question"),))
    etat = tick(atelier, maintenant("2027-03-18T13:20:00"))
    verifier("scénario 1 : nouvelle question après le report",
             isinstance(etat, dict) and bool(etat.get("question")),
             "question : %r" % (etat and etat.get("question"),))

    etat = agir(atelier, "repondre",
                {"texte": "J'ai terminé la maquette, il reste la remise."},
                maintenant("2027-03-18T14:00:00"))
    verifier("scénario 1 : réponse libre acceptée",
             isinstance(etat, dict) and not etat.get("erreur"),
             "état : %r" % (etat and condense(etat),))

    courant = par_id(etat, engagement.get("id")) if etat else None
    if not courant:
        verifier("scénario 1 : fiche retrouvée pour terminer", False)
        return
    etat = agir(atelier, "terminer",
                {"id": courant.get("id"), "revision": courant.get("revision")},
                maintenant("2027-03-18T15:00:00"))
    if etat is None:
        return
    fiche = par_id(etat, engagement.get("id"))
    verifier("scénario 1 : engagement terminé",
             fiche is None or fiche.get("etat") == "termine",
             "fiche : %r" % (fiche and fiche.get("etat"),))

    etat = tick(atelier, maintenant("2027-03-19T10:00:00"))
    question = etat.get("question") if isinstance(etat, dict) else ""
    source = etat.get("source") if isinstance(etat, dict) else ""
    verifier("scénario 1 : exclusion après clôture",
             not bool(question) or source != engagement.get("id"),
             "question : %r source : %r" % (question, source))


# ---------------------------------------------------------------------------
# Scénario 2 — méthode, évolution explicite et version périmée
# ---------------------------------------------------------------------------


def scenario_methode(stockage: Stockage) -> None:
    print("\n== 2. Méthode de vérification, évolution et version périmée ==")
    owner = "noe"
    atelier = Atelier(stockage, owner)
    moment = maintenant("2027-04-02T09:00:00")
    texte = (
        "Pour vérifier mes tirages photographiques : je compare chaque tirage à "
        "l'épreuve de référence ; je contrôle la densité sur un gris neutre ; je "
        "vérifie la dominante dans les ombres ; je mesure le contraste dans les "
        "hautes lumières. Je rejette tout tirage dont la dominante dépasse deux "
        "points de magenta.")

    etat = parler(atelier, texte, moment)
    if etat is None:
        verifier("scénario 2 : parler exécuté", False, "aucun état rendu")
        return
    candidates = propositions(etat)
    methode = next(
        (f for f in candidates if f.get("type") == "methode"),
        candidates[0] if candidates else None)
    if methode is None:
        verifier("scénario 2 : proposition de méthode rendue", False,
                 "propositions : %r" % (condense(etat)["fiches"],))
        return
    verifier("scénario 2 : type méthode", methode.get("type") == "methode",
             "type observé : %r" % (methode.get("type"),))
    etapes = [str(e) for e in (methode.get("etapes") or [])]
    verifier("scénario 2 : au moins 4 étapes", len(etapes) >= 4,
             "étapes : %d" % len(etapes))
    rejet = " ".join([str(methode.get("contenu") or "")] + etapes)
    verifier("scénario 2 : condition de rejet présente",
             cite(rejet, ("rejet", "rejette", "refus", "ecart")),
             "proposition : %s" % _texte_court(rejet, 160))

    etat = valider(atelier, methode, moment)
    if etat is None:
        return
    fiche = par_id(etat, methode.get("id"))
    if not (fiche and fiche.get("etat") == "actif"):
        verifier("scénario 2 : méthode active après validation", False,
                 "fiche : %r" % (fiche and fiche.get("etat"),))
        return
    identifiant = fiche.get("id")
    revision_initiale = fiche.get("revision")
    etapes_initiales = [str(e) for e in (fiche.get("etapes") or [])]

    etat = parler(
        atelier,
        "Ajoute une étape finale à ma méthode de vérification des tirages : "
        "signer et dater la chemise avant archivage.",
        maintenant("2027-04-02T10:00:00"))
    if etat is None:
        return
    evolution = next(
        (f for f in propositions(etat)
         if f.get("cible") in (identifiant, "") and f.get("type") == "methode"),
        None)
    if evolution is None:
        verifier("scénario 2 : proposition d'évolution rendue", False,
                 "propositions : %r" % (condense(etat)["fiches"],))
        return
    verifier("scénario 2 : évolution ciblée sur la fiche existante",
             evolution.get("cible") == identifiant,
             "cible : %r attendu : %r" % (evolution.get("cible"), identifiant))

    etat = valider(atelier, evolution, maintenant("2027-04-02T10:05:00"))
    if etat is None:
        return
    apres = par_id(etat, identifiant) or par_id(etat, evolution.get("id"))
    if apres is None:
        verifier("scénario 2 : méthode toujours présente après évolution", False)
        return
    etapes_apres = [str(e) for e in (apres.get("etapes") or [])]
    verifier("scénario 2 : une étape a bien été ajoutée",
             len(etapes_apres) == len(etapes_initiales) + 1,
             "avant : %d, après : %d" % (len(etapes_initiales), len(etapes_apres)))
    verifier("scénario 2 : étapes antérieures conservées",
             all(etape in etapes_apres for etape in etapes_initiales),
             "étapes après : %r" % (etapes_apres,))
    verifier("scénario 2 : étape finale signer et dater",
             bool(etapes_apres) and cite(etapes_apres[-1], ("signer", "dater", "date")),
             "dernière étape : %r" % (etapes_apres[-1] if etapes_apres else None,))

    revision_courante = apres.get("revision")
    obsolete = (revision_initiale if revision_initiale != revision_courante
                else "%s-perime" % revision_courante)
    refus = agir(atelier, "oublier",
                 {"id": apres.get("id"), "revision": obsolete},
                 maintenant("2027-04-02T10:10:00"),
                 "oublier %s rev=%s (périmée)" % (apres.get("id"), obsolete),
                 erreur_attendue=True)
    verifier("scénario 2 : action de version périmée refusée",
             isinstance(refus, dict) and isinstance(refus.get("erreur"), str),
             "réponse : %r" % (refus,))
    etat = atelier.etat()
    verifier("scénario 2 : la méthode survit au refus",
             bool(par_id(etat, apres.get("id"))))


# ---------------------------------------------------------------------------
# Scénario 3 — objectif avec jalons et question spontanée
# ---------------------------------------------------------------------------


def scenario_objectif(stockage: Stockage) -> None:
    print("\n== 3. Objectif personnel et initiative spontanée ==")
    owner = "gaspard"  # compte isolé : l'initiative ne peut viser que cet objectif
    atelier = Atelier(stockage, owner)
    moment = maintenant("2027-05-03T09:00:00")
    texte = (
        "Mon objectif est d'apprendre le violoncelle. Jalon en juin 2027 : "
        "tenir l'archet proprement sur une gamme. Jalon en septembre 2027 : "
        "jouer une pièce entière. Jalon en décembre 2027 : jouer devant deux "
        "amis sans partition. Je considérerai l'objectif atteint quand je "
        "pourrai jouer cette pièce en public sans partition.")

    etat = parler(atelier, texte, moment)
    if etat is None:
        return
    candidates = propositions(etat)
    objectif = next(
        (f for f in candidates if f.get("type") == "objectif"),
        candidates[0] if candidates else None)
    if objectif is None:
        verifier("scénario 3 : proposition d'objectif rendue", False,
                 "propositions : %r" % (condense(etat)["fiches"],))
        return
    verifier("scénario 3 : type objectif", objectif.get("type") == "objectif",
             "type observé : %r" % (objectif.get("type"),))
    etapes = [str(e) for e in (objectif.get("etapes") or [])]
    verifier("scénario 3 : jalons d'apprentissage présents",
             len(etapes) >= 2 and cite(" ".join(etapes), ("juin", "septembre", "decembre")),
             "étapes : %r" % (etapes,))
    critere = " ".join([str(objectif.get("contenu") or "")] + etapes)
    verifier("scénario 3 : critère d'atteinte présent",
             cite(critere, ("sans partition", "public", "devant deux amis")),
             "proposition : %s" % _texte_court(critere, 180))

    etat = valider(atelier, objectif, moment)
    if etat is None:
        return
    fiche = par_id(etat, objectif.get("id"))
    if not (fiche and fiche.get("etat") == "actif"):
        verifier("scénario 3 : objectif actif après validation", False,
                 "fiche : %r" % (fiche and fiche.get("etat"),))
        return

    question = ""
    for decalage in (timedelta(hours=2), timedelta(days=1), timedelta(days=2)):
        etat = tick(atelier, moment + decalage)
        if isinstance(etat, dict) and etat.get("question"):
            question = etat.get("question")
            break
    verifier("scénario 3 : question spontanée sur l'objectif",
             bool(question) and cite(question, ("violoncelle", "archet", "piece",
                                                "partition", "public", "ami")),
             "question : %r" % (question,))


# ---------------------------------------------------------------------------
# Scénario 4 — sujet libre, citation tierce, isolation, oubli, rappel
# ---------------------------------------------------------------------------


def scenario_libre(stockage: Stockage) -> None:
    print("\n== 4. Sujet libre, citation tierce, isolation et oubli ==")
    hugo = Atelier(stockage, "hugo")
    ines = Atelier(stockage, "ines")
    moment = maintenant("2027-06-10T10:00:00")

    etat = parler(
        hugo,
        "Je préfère voyager en train de nuit plutôt qu'en avion pour l'Italie.",
        moment)
    if etat is not None:
        libres = propositions(etat)
        verifier("scénario 4 : sujet libre jamais typé engagement/méthode/objectif",
                 all(f.get("type") in ("autre", None) for f in libres),
                 "propositions : %r" % (condense(etat)["fiches"],))
        refus = None
        for fiche in libres:
            refus = agir(hugo, "refuser",
                         {"id": fiche.get("id"), "revision": fiche.get("revision")},
                         moment, "refuser %s rev=%s" % (fiche.get("id"),
                                                        fiche.get("revision")))
        if refus is not None:
            verifier("scénario 4 : refus du sujet libre sans fiche active",
                     not actives(hugo.etat()) and not propositions(hugo.etat()),
                     "fiches : %r" % (condense(hugo.etat())["fiches"],))
        else:
            verifier("scénario 4 : aucune proposition à refuser (silence)",
                     not libres)

    avant = len(hugo.etat().get("fiches") or [])
    etat = parler(
        hugo,
        "Mon collègue m'a dit : « il faut toujours classer les dossiers le vendredi ».",
        moment)
    if etat is not None:
        apres = hugo.etat()
        nouvelles = propositions(apres)
        verifier("scénario 4 : citation tierce non retenue comme règle",
                 len(apres.get("fiches") or []) == avant
                 or all(f.get("type") == "autre" for f in nouvelles),
                 "fiches : %r" % (condense(apres)["fiches"],))
        verifier("scénario 4 : aucune règle active créée par la citation",
                 not any(cite(str(f.get("titre") or "") + " " + str(f.get("contenu") or ""),
                              ("vendredi", "classer")) for f in actives(apres)),
                 "actives : %r" % (condense(apres)["fiches"],))

    # Engagement propre à Hugo, refusé côté Inès, puis rappel via le stockage.
    etat = parler(
        hugo,
        "Je me suis engagé à envoyer le devis à Nadia le 4 avril 2027 à 9 h.",
        moment)
    engagement = None
    if etat is not None:
        engagement = next(
            (f for f in propositions(etat) if f.get("type") == "engagement"),
            None)
    if engagement is None:
        verifier("scénario 4 : engagement de Hugo proposé", False,
                 "propositions : %r" % (etat and condense(etat)["fiches"],))
        return
    etat = valider(hugo, engagement, moment)
    if etat is None:
        return
    fiche = par_id(etat, engagement.get("id"))
    if not (fiche and fiche.get("etat") == "actif"):
        verifier("scénario 4 : engagement de Hugo actif", False)
        return
    revision = fiche.get("revision")

    trouves = stockage.chercher("hugo", "Quand envoyer le devis à Nadia ?")
    verifier("scénario 4 : rappel après validation via le stockage",
             any(cite(texte, ("devis", "nadia")) for _, texte in trouves),
             "fiches : %r" % (trouves,))
    verifier("scénario 4 : deuxième compte isolé du rappel",
             stockage.chercher("ines", "Quand envoyer le devis à Nadia ?") == []
             and not par_id(ines.etat(), fiche.get("id")),
             "état ines : %r" % (condense(ines.etat()),))

    etat = agir(hugo, "oublier",
                {"id": fiche.get("id"), "revision": revision},
                maintenant("2027-06-10T10:30:00"),
                "oublier %s rev=%s" % (fiche.get("id"), revision))
    if etat is None:
        return
    verifier("scénario 4 : fiche oubliée de l'état",
             par_id(etat, fiche.get("id")) is None,
             "fiches : %r" % (condense(etat)["fiches"],))
    restants = stockage.chercher("hugo", "Quand envoyer le devis à Nadia ?")
    verifier("scénario 4 : fiche oubliée du stockage",
             all(not cite(texte, ("devis", "nadia")) for _, texte in restants),
             "fiches restantes : %r" % (restants,))


# ---------------------------------------------------------------------------
# Scénario 5 — contre-épreuves directes du raisonnement (sans Atelier)
# ---------------------------------------------------------------------------


def _lire(texte: str, moment: datetime, libelle: str) -> dict | None:
    """Appel direct à raisonnement.interpreter, sans fiches ni historique."""
    sortie, erreur = mesurer(
        libelle, lambda: raisonnement.interpreter(texte, [], [], moment))
    if erreur is not None:
        return None
    if not isinstance(sortie, dict):
        verifier("%s : objet rendu" % libelle, False, _texte_court(repr(sortie)))
        return None
    propositions_lues = [p for p in (sortie.get("propositions") or [])
                         if isinstance(p, dict)]
    print("      reponse %s" % _texte_court(sortie.get("reponse"), 160))
    print("      propositions %s" % _texte_court(
        json.dumps(propositions_lues, ensure_ascii=False), 320))
    return {"propositions": propositions_lues}


def scenario_contre_epreuves(_stockage: Stockage | None = None) -> None:
    print("\n== 5. Contre-épreuves directes de raisonnement.interpreter ==")
    moment = datetime(2027, 2, 28, 11)

    sortie = _lire(
        "Quand je navigue de nuit, je préfère lire les cartes marines sous une "
        "lampe rouge pour garder ma vision nocturne. Retiens cette préférence.",
        moment, "interpreter « préférence lampe rouge »")
    if sortie is None:
        return
    lues = sortie["propositions"]
    verifier("contre-épreuve 1 : préférence « autre » (lampe rouge, vision nocturne)",
             bool(lues)
             and all(p.get("type") == "autre" for p in lues)
             and any(cite(json.dumps(p, ensure_ascii=False),
                          ("lampe rouge", "vision nocturne", "rouge"))
                     for p in lues),
             "propositions : %r" % (lues,))

    sortie = _lire(
        "Je me suis engagé à apporter deux nichoirs au refuge demain à 14 h 30.",
        moment, "interpreter « nichoirs demain 14 h 30 »")
    if sortie is None:
        return
    lues = sortie["propositions"]
    engagement = next((p for p in lues if p.get("type") == "engagement"), None)
    verifier("contre-épreuve 2 : engagement 2027-03-01T14:30 sans étape",
             engagement is not None
             and engagement.get("echeance") == "2027-03-01T14:30"
             and not (engagement.get("etapes") or [])
             and all(p.get("type") == "engagement" for p in lues),
             "propositions : %r" % (lues,))

    sortie = _lire(
        "Mon voisin a écrit « je promets de nourrir les loutres tous les matins ». "
        "C’est son engagement à lui.",
        moment, "interpreter « citation tierce, loutres »")
    if sortie is None:
        return
    lues = sortie["propositions"]
    verifier("contre-épreuve 3 : citation tierce sans aucune fiche",
             not lues, "propositions : %r" % (lues,))


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------


def lancer(nom: str, fonction, stockage: Stockage) -> None:
    """Un scénario en échec n'empêche pas les suivants."""
    try:
        fonction(stockage)
    except Exception:
        verifier("%s sans exception imprévue" % nom, False,
                 traceback.format_exc(limit=3).strip().splitlines()[-1])


def verifier_sqlite(stockage: Stockage) -> None:
    print("\n== État SQLite et file d'indexation ==")
    chemin = stockage.root / "home" / "espaces-prives" / "espaces.sqlite3"
    verifier("base SQLite présente sur disque", chemin.is_file(), str(chemin))
    with stockage.workspace.db() as db:
        lignes = db.execute(
            "SELECT owner, cle, a_indexer FROM compagnon_cles"
            " ORDER BY owner, cle").fetchall()
    inventaire = [(row[0], row[1], int(row[2])) for row in lignes]
    print("  lignes compagnon_cles : %s"
          % json.dumps(inventaire, ensure_ascii=False))
    verifier("fiches écrites dans la table indexable", bool(inventaire),
             "%d ligne(s)" % len(inventaire))
    en_attente = [item for item in inventaire if item[2] == 1]
    verifier("aucune fiche en attente d'index (a_indexer=0)",
             not en_attente,
             "en attente : %r" % (en_attente,))


def main() -> int:
    _utf8()
    debut = time.perf_counter()
    contre_epreuves = "--contre-epreuves" in sys.argv[1:]
    print("Recette ouverte mémoire-compagnon — Atelier, données inventées")
    if contre_epreuves:
        print("Mode : contre-épreuves seules (scénario 5)")
    print("Bac : %s" % RACINE)
    print("Raisonnement : %s" % getattr(raisonnement, "__file__", "?"))

    stockage = None
    try:
        if contre_epreuves:
            lancer("scénario 5 (contre-épreuves)", scenario_contre_epreuves, None)
        else:
            RACINE.mkdir(parents=True, exist_ok=True)
            stockage, erreur = mesurer("ouverture Stockage",
                                       lambda: Stockage(RACINE),
                                       compter_echec=False)
            if erreur is not None or stockage is None:
                verifier("ouverture du stockage isolé", False, str(erreur))
                return 1
            verifier("stockage ouvert sous le banc de laboratoire",
                     str(stockage.root).lower().startswith(str(LAB).lower()),
                     str(stockage.root))

            lancer("scénario 1 (engagement)", scenario_engagement, stockage)
            lancer("scénario 2 (méthode)", scenario_methode, stockage)
            lancer("scénario 3 (objectif)", scenario_objectif, stockage)
            lancer("scénario 4 (sujet libre)", scenario_libre, stockage)
            lancer("scénario 5 (contre-épreuves)", scenario_contre_epreuves, stockage)
            lancer("état SQLite", verifier_sqlite, stockage)
    finally:
        if stockage is not None:
            try:
                stockage.fermer()
            except Exception:
                pass

    duree = time.perf_counter() - debut
    print("\nRésumé : %d réussies, %d échouées, %.1f s, dossier %s"
          % (reussies, echouees, duree, RACINE))
    print("Latences (ms) : %s" % json.dumps(latences, ensure_ascii=False))
    if echouees:
        print("Échecs : %s" % json.dumps(
            [r for r in resultats if not r["ok"]], ensure_ascii=False))
    return 0 if echouees == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
