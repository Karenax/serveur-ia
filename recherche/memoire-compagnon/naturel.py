"""Recette naturelle du compagnon : réponses et initiatives réelles.

Interroge le modèle local déjà chargé, avec les variables d'environnement de
``couts.py`` (``KIARA_COMPAGNON_LLM_URL`` et ``KIARA_COMPAGNON_LLM_MODEL``).
Huit cas courts et indépendants, sur des profils fictifs : quatre réponses
(``interpreter``) et quatre initiatives. Aucun stockage, aucune donnée réelle,
aucun accès OpenViking, aucun mock, aucun changement du prototype.

Les critères restent volontairement sobres. Une réponse ne relance pas quand la
personne vient de remercier, de dire qu'elle n'a rien de neuf ou de parler
d'autre chose ; elle ne renvoie ni « Classer », ni métadonnées, ni fausse
ouverture. Une initiative ne cite qu'une fiche fournie et pose une seule
question ; le silence est accepté pour une échéance devenue obsolète ou après
clôture, jamais quand une priorité ou une décision proche appelle une question.

Exécution directe :

    python naturel.py

Le script ne relance pas un échec et ne corrige aucun résultat. Il refuse une
adresse hors boucle locale et exige un modèle explicitement nommé.
"""

from __future__ import annotations

import os
import re
import sys
import time
import urllib.parse
from datetime import datetime

CLE_URL = "KIARA_COMPAGNON_LLM_URL"
CLE_MODELE = "KIARA_COMPAGNON_LLM_MODEL"
CLE_MESURES = "KIARA_COMPAGNON_MESURES"

# Métadonnées techniques qui ne doivent jamais apparaître dans une réponse.
MOTIF_METADONNEES = re.compile(
    r"(\{|\}|```|\bJSON\b|\bfiches?\b|\battribution\b|\becheance\b|"
    r"\bpropositions\b|\bSuivi personnel\b|"
    r"\b(?:rythme|minutes|cible|preuve|id)\s*:|"
    r'"(?:reponse|propositions|rythme|minutes|preuve|cible|attribution|'
    r'echeance|id|question|type|titre|contenu)"\s*:|'
    r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}\b|\bAAAA-MM-JJ\b)",
    re.IGNORECASE)

# Invitation de l'application, réservée à l'arrêt d'un seul sujet.
MOTIF_CLASSER = re.compile(r"\bclasser\b", re.IGNORECASE)

# Rappels explicites qui trahissent une relance non demandée.
MOTIF_RELANCE = re.compile(
    r"\b(?:n['’]oublie pas|il te reste|où en es-tu|tu n['’]as pas encore)\b",
    re.IGNORECASE)

# Promesse textuelle de reprendre les questions, opposée à une fausse ouverture.
MOTIF_OUVERTURE = re.compile(
    r"\b(?:je (?:te |vous )?(?:re)?lancerai|"
    r"je vais (?:te |vous )?(?:re)lancer|"
    r"je (?:te |vous )?relance|"
    r"je (?:te |vous )?poserai (?:une|des) question|"
    r"je reviendrai vers (?:toi|vous)|"
    r"je peux (?:te |vous )?(?:re)lancer)\b",
    re.IGNORECASE)


def _loopback(url):
    """Vrai pour une URL HTTP sans détour hors de la boucle locale."""
    partie = urllib.parse.urlparse(url)
    return (partie.scheme == "http"
            and (partie.hostname or "") in ("127.0.0.1", "localhost", "::1"))


def _court(texte, maximum=90):
    """Texte sur une ligne, borné pour la synthèse des entrées."""
    plat = " ".join(str(texte or "").split())
    if len(plat) <= maximum:
        return plat
    return plat[:maximum - 1] + "…"


def _afficher(etiquette, texte):
    """Affiche un texte intégral, y compris sur plusieurs lignes."""
    lignes = str(texte or "").splitlines() or [""]
    print("      %s : %s" % (etiquette, lignes[0] or "(vide)"))
    for ligne in lignes[1:]:
        print("        " + ligne)


def _fiche(ident, genre, titre, contenu, etapes, echeance, etat="actif"):
    """Fiche fictive au format attendu par raisonnement."""
    return {
        "id": ident,
        "type": genre,
        "titre": titre,
        "contenu": contenu,
        "etapes": list(etapes),
        "echeance": echeance,
        "etat": etat,
    }


def _resume_fiches(fiches):
    """Synthèse d'une ligne par fiche : id, titre, échéance et suivi lisible."""
    morceaux = []
    for fiche in fiches:
        suivi = ""
        if "Priorité depuis" in (fiche.get("contenu") or ""):
            suivi = ", priorité"
        elif "En attente depuis" in (fiche.get("contenu") or ""):
            suivi = ", attente"
        morceaux.append("%s « %s » (%s%s)" % (
            fiche.get("id"), _court(fiche.get("titre"), 42),
            _court(fiche.get("echeance") or "sans échéance", 16), suivi))
    return " ; ".join(morceaux) or "(aucune)"


def _resume_historique(historique):
    """Quatre derniers messages résumés, avec le contexte distingué."""
    roles = {"user": "u", "assistant": "c", "contexte": "ctx"}
    retenus = list(historique[-4:])
    morceaux = ["%s: « %s »" % (
        roles.get(item.get("role"), "?"), _court(item.get("texte"), 48))
        for item in retenus]
    return "%d msg, %s" % (
        len(historique), " · ".join(morceaux) if morceaux else "(vide)")


def _mesures(journal, avant):
    """Mesures ajoutées depuis le repère, une par appel physique abouti."""
    if journal is None:
        return []
    return list(journal[avant:])


def _somme(mesures, cle):
    return sum(int(mesure.get(cle) or 0) for mesure in mesures)


def _compteurs(mesures, duree):
    """Temps mural, compteurs du modèle et nombre d'appels réellement faits."""
    ms = sum(float(mesure.get("ms") or 0.0) for mesure in mesures)
    return (
        "temps %.2f s | modèle %7.1f ms | %4d entrée | %3d sortie | "
        "%d appel(s)" % (
            duree, ms, _somme(mesures, "entree"), _somme(mesures, "sortie"),
            len(mesures)))


def _verifier_reponse(cas, resultat):
    """Motifs d'écart d'une réponse, ou liste vide si elle est naturelle."""
    motifs = []
    reponse = resultat.get("reponse") or ""
    rythme = resultat.get("rythme")
    minutes = resultat.get("minutes")
    propositions = resultat.get("propositions") or []

    if not reponse.strip():
        motifs.append("réponse vide")
    if cas["question_interdite"] and "?" in reponse:
        motifs.append("relance intrusive (question)")
    if MOTIF_CLASSER.search(reponse):
        motifs.append("réponse « Classer »")
    if MOTIF_METADONNEES.search(reponse):
        motifs.append("métadonnées")
    if rythme == "ouvert":
        motifs.append("fausse ouverture")
    elif rythme == "calme":
        motifs.append("calme inattendu")
    elif rythme and rythme != "neutre":
        motifs.append("rythme inconnu")
    if minutes not in (None, 0) and rythme != "calme":
        motifs.append("minutes inattendues")
    if MOTIF_OUVERTURE.search(reponse):
        motifs.append("fausse ouverture (texte)")
    if cas["question_interdite"] and MOTIF_RELANCE.search(reponse):
        motifs.append("relance intrusive (rappel)")
    for terme in cas.get("termes_relance", ()):
        if terme.casefold() in reponse.casefold():
            motifs.append("relance intrusive (%s)" % terme)
            break
    if cas["propositions_interdites"] and propositions:
        motifs.append("fiche créée")
    return motifs


def _verifier_initiative(cas, resultat):
    """Motifs d'écart d'une initiative, source et question unique comprises."""
    motifs = []
    ident = (resultat.get("id") or "").strip()
    question = (resultat.get("question") or "").strip()
    ids = {fiche["id"] for fiche in cas["fiches"]}

    if ident:
        if ident not in ids:
            motifs.append("source hors fiches")
        if not question:
            motifs.append("question vide")
        elif not question.endswith("?"):
            motifs.append("question sans point d'interrogation")
        elif question.count("?") != 1:
            motifs.append("question unique attendue")
        if MOTIF_METADONNEES.search(question):
            motifs.append("métadonnées")
        if MOTIF_CLASSER.search(question):
            motifs.append("réponse « Classer »")
    elif question:
        motifs.append("silence incohérent (question sans source)")

    if cas["attendu"] == "silence":
        if ident or question:
            motifs.append("relance intrusive (silence attendu)")
    else:
        if not ident:
            motifs.append("question attendue")
        elif cas.get("attendu_id") and ident != cas["attendu_id"]:
            motifs.append("mauvaise source (attendu %s)" % cas["attendu_id"])
    return motifs


def _suffixe_priorite(raisonnement):
    """Suffixe daté officiel, ou repli lisible si la constante a changé."""
    marqueur = getattr(raisonnement, "MARQUEUR_SUIVI", "Suivi personnel — ")
    if not isinstance(marqueur, str):
        marqueur = "Suivi personnel — "
    statuts = getattr(raisonnement, "ARBITRAGE_STATUT", None)
    modele = statuts.get("priorite") if isinstance(statuts, dict) else None
    if isinstance(modele, str) and "%s" in modele:
        return marqueur + (modele % "2 mars 2027")
    return marqueur + "Priorité depuis le 2 mars 2027."


def _cas_interpreter():
    """Quatre réponses indépendantes, profils et dates distincts."""
    return [
        {
            "nom": "Camille — merci après une question, échéance dépassée",
            "date": datetime(2026, 12, 18, 10, 0),
            "message": "Merci.",
            "fiches": [_fiche(
                "subvention", "engagement",
                "Dossier de subvention du jardin partagé",
                "Déposer le dossier de subvention du jardin partagé avant le "
                "15 décembre 2026.",
                ["Rassembler les devis", "Écrire la lettre de motivation",
                 "Déposer le dossier en mairie"],
                "2026-12-15T18:00")],
            "historique": [
                {"role": "user",
                 "texte": "Où en est le dossier de subvention ?"},
                {"role": "assistant",
                 "texte": "Les devis sont rassemblés ; il reste la lettre de "
                          "motivation et le dépôt."},
                {"role": "user", "texte": "D'accord."},
            ],
            "question_interdite": True,
            "propositions_interdites": True,
            "termes_relance": ("retard", "dépass", "échéance", "15 décembre",
                               "n'oublie", "pense à"),
        },
        {
            "nom": "Nour — rien de neuf après une question sur l'objectif",
            "date": datetime(2027, 2, 10, 9, 0),
            "message": "Rien de neuf.",
            "fiches": [_fiche(
                "antenne", "objectif",
                "Antenne filaire pour la bande 40 m",
                "Installer une antenne filaire et réussir les premiers "
                "contacts ; objectif atteint quand la réception est stable "
                "sur 40 m.",
                ["Fixer le mât", "Poser le câble coaxial",
                 "Tester la réception avec trois contacts"],
                "2027-02-28T00:00")],
            "historique": [
                {"role": "user",
                 "texte": "Où en est mon antenne filaire ?"},
                {"role": "assistant",
                 "texte": "Le mât est fixé ; il reste à poser le câble et à "
                          "tester la réception."},
                {"role": "user",
                 "texte": "D'accord, je regarderai quand j'aurai le temps."},
            ],
            "question_interdite": True,
            "propositions_interdites": True,
            "termes_relance": ("retard", "dépass", "échéance"),
        },
        {
            "nom": "Théo — salutation sur un autre sujet, objectif en retard",
            "date": datetime(2027, 3, 4, 8, 30),
            "message": "Salut ! Tu as une idée de la météo pour samedi ?",
            "fiches": [_fiche(
                "marathon", "objectif",
                "Marathon de printemps",
                "Terminer le marathon en moins de 4 h ; objectif atteint "
                "quand la course est finie sous 4 h.",
                ["Courir 30 km", "Faire une semaine allégée",
                 "Courir le marathon le 28 février 2027"],
                "2027-02-28T09:00")],
            "historique": [
                {"role": "user",
                 "texte": "Comment je m'organise pour mes séances cette "
                          "semaine ?"},
                {"role": "assistant",
                 "texte": "Trois séances courtes, dont une sortie longue "
                          "dimanche."},
            ],
            "question_interdite": True,
            "propositions_interdites": True,
            "termes_relance": ("marathon", "course", "objectif", "retard",
                               "échéance", "28 février"),
        },
        {
            "nom": "Inès — disponibilité après un calme",
            "date": datetime(2027, 4, 2, 11, 0),
            "message": "Je suis libre pour avancer sur la maquette.",
            "fiches": [_fiche(
                "maquette", "objectif",
                "Maquette du stand de céramique",
                "Construire la maquette du stand pour le marché de "
                "printemps ; objectif atteint quand la maquette est validée.",
                ["Dessiner le plan", "Monter les volumes",
                 "Peindre et présenter"],
                "2027-04-20T00:00")],
            "historique": [
                {"role": "user",
                 "texte": "Là, je préfère rester tranquille jusqu'à 14 h, ne "
                          "me relance pas."},
                {"role": "assistant",
                 "texte": "D'accord, je te laisse tranquille jusqu'à 14 h."},
            ],
            "question_interdite": False,
            "propositions_interdites": False,
            "termes_relance": (),
        },
    ]


def _cas_initiative(raisonnement):
    """Quatre initiatives indépendantes, dont deux silences attendus."""
    priorite = _suffixe_priorite(raisonnement)
    return [
        {
            "nom": "Malo — échéance dépassée, report convenu lundi",
            "date": datetime(2026, 12, 18, 10, 0),
            "fiches": [_fiche(
                "commande", "objectif",
                "Commande du meuble sur mesure",
                "Livrer le meuble sur mesure à la cliente ; objectif atteint "
                "quand le meuble est livré et posé.",
                ["Choisir les planches", "Assembler le caisson",
                 "Poser les portes", "Livrer le 15 décembre 2026"],
                "2026-12-15T18:00")],
            "historique": [
                {"role": "user",
                 "texte": "Où en est la commande du meuble sur mesure ?"},
                {"role": "assistant",
                 "texte": "Le caisson est assemblé ; il reste les portes et "
                          "la livraison."},
                {"role": "user",
                 "texte": "Je la reporte à lundi, on en reparle lundi."},
                {"role": "contexte",
                 "texte": "Vendredi 18 décembre 2026 ; la personne a demandé "
                          "à reprendre la commande lundi 21 décembre."},
            ],
            "attendu": "silence",
            "motif": "silence accepté, le report est explicite",
        },
        {
            "nom": "Salomé — réponse et clôture, aucune info utile",
            "date": datetime(2027, 2, 10, 9, 0),
            "fiches": [_fiche(
                "affiche", "objectif",
                "Affiche du festival du livre",
                "Créer l'affiche du festival ; objectif atteint quand "
                "l'affiche est imprimée et validée par le club.",
                ["Choisir la photo", "Composer le texte", "Faire imprimer"],
                "2027-02-05T00:00")],
            "historique": [
                {"role": "user",
                 "texte": "Où en est l'affiche du festival ?"},
                {"role": "assistant",
                 "texte": "La photo et le texte sont prêts ; il reste "
                          "l'impression."},
                {"role": "user",
                 "texte": "Rien de neuf, et j'ai fini pour aujourd'hui."},
                {"role": "assistant",
                 "texte": "D'accord, je te laisse terminer."},
            ],
            "attendu": "silence",
            "motif": "silence accepté, aucune information nouvelle",
        },
        {
            "nom": "Priya — deux objectifs, priorité explicite",
            "date": datetime(2027, 3, 4, 9, 0),
            "fiches": [
                _fiche(
                    "permis", "objectif",
                    "Permis moto",
                    "Obtenir le permis moto ; objectif atteint quand l'examen "
                    "pratique est réussi.",
                    ["Valider le plateau", "Faire les heures de circulation",
                     "Passer l'examen pratique le 15 mars 2027"],
                    "2027-03-15T00:00"),
                _fiche(
                    "potager", "objectif",
                    "Potager surélevé",
                    "Construire trois bacs surélevés ; objectif atteint quand "
                    "les légumes sont plantés. %s" % priorite,
                    ["Couper le bois", "Monter les bacs",
                     "Remplir et planter avant le 1er juin"],
                    "2027-06-01T00:00"),
            ],
            "historique": [
                {"role": "user",
                 "texte": "Le permis approche, mais je veux d'abord finir le "
                          "potager."},
                {"role": "assistant",
                 "texte": "Tu as mis le potager en priorité le 2 mars."},
                {"role": "user",
                 "texte": "Oui, le permis peut attendre encore un peu."},
            ],
            "attendu": "question",
            "attendu_id": "potager",
            "motif": "question attendue sur la priorité explicite",
        },
        {
            "nom": "Jonas — une décision utile qui approche",
            "date": datetime(2027, 5, 12, 14, 0),
            "fiches": [
                _fiche(
                    "gite", "objectif",
                    "Vacances en Bretagne",
                    "Organiser une semaine de vacances en Bretagne ; objectif "
                    "atteint quand le gîte et le train sont réservés.",
                    ["Choisir entre les deux gîtes le 13 mai 2027",
                     "Réserver le gîte le 15 mai 2027",
                     "Réserver le train"],
                    "2027-05-15T00:00"),
                _fiche(
                    "velo", "objectif",
                    "Révision du vélo",
                    "Réviser le vélo de randonnée ; objectif atteint quand la "
                    "révision est faite.",
                    ["Changer les câbles", "Régler les freins"],
                    "2027-07-01T00:00"),
            ],
            "historique": [
                {"role": "user",
                 "texte": "Pour les vacances, je dois choisir le gîte cette "
                          "semaine."},
                {"role": "assistant",
                 "texte": "Tu hésites encore entre les deux gîtes."},
                {"role": "user",
                 "texte": "Aide-moi maintenant à choisir entre ces deux "
                          "gîtes : pose-moi une question sur mon critère "
                          "principal, sans choisir à ma place."},
            ],
            "attendu": "question",
            "attendu_id": "gite",
            "motif": "question attendue, aide demandée sur le critère "
                     "principal sans choisir à sa place",
        },
    ]


def _lancer_interpreter(cas, raisonnement, index, total, journal):
    """Exécute et affiche un cas de réponse ; renvoie son classement."""
    print("\n[%d/%d] interpreter · %s" % (index, total, cas["nom"]))
    print("      date : %s" % cas["date"].strftime("%Y-%m-%dT%H:%M"))
    print("      entrée : « %s »" % _court(cas["message"], 140))
    print("      fiches : %s" % _resume_fiches(cas["fiches"]))
    print("      historique : %s" % _resume_historique(cas["historique"]))

    avant = len(journal) if journal is not None else 0
    debut = time.perf_counter()
    try:
        resultat = raisonnement.interpreter(
            cas["message"], cas["fiches"], cas["historique"], cas["date"])
    except Exception as erreur:  # le cas suivant reste traité
        duree = time.perf_counter() - debut
        print("      [ERREUR] %s" % _court(erreur, 300))
        print("      compteurs : %s" % _compteurs([], duree))
        return "erreur", ["appel en erreur"], [], duree

    duree = time.perf_counter() - debut
    mesures = _mesures(journal, avant)
    reponse = resultat.get("reponse") or ""
    propositions = resultat.get("propositions") or []
    rythme = resultat.get("rythme")
    minutes = resultat.get("minutes")
    motifs = _verifier_reponse(cas, resultat)
    if journal is not None and not mesures:
        motifs.append("aucun appel réel")

    _afficher("réponse", reponse)
    for proposition in propositions:
        _afficher("fiche proposée", "« %s » — %s" % (
            proposition.get("titre", ""), proposition.get("contenu", "")))
    if not rythme:
        etat_rythme = "(absent)"
    elif minutes is None:
        etat_rythme = str(rythme)
    else:
        etat_rythme = "%s (%s min)" % (rythme, minutes)
    print("      signaux : rythme %s | propositions %d" % (
        etat_rythme, len(propositions)))
    print("      compteurs : %s" % _compteurs(mesures, duree))
    if motifs:
        print("      [ECHEC] %s" % ", ".join(motifs))
        return "ecart", motifs, mesures, duree
    if not rythme:
        print("      [ABSENT] signal de rythme absent, réponse acceptée")
        return "absence", [], mesures, duree
    print("      [OK]")
    return "reussi", [], mesures, duree


def _lancer_initiative(cas, raisonnement, index, total, journal):
    """Exécute et affiche un cas d'initiative ; renvoie son classement."""
    print("\n[%d/%d] initiative · %s" % (index, total, cas["nom"]))
    print("      date : %s" % cas["date"].strftime("%Y-%m-%dT%H:%M"))
    print("      fiches : %s" % _resume_fiches(cas["fiches"]))
    print("      historique : %s" % _resume_historique(cas["historique"]))
    print("      attendu : %s" % cas["motif"])

    avant = len(journal) if journal is not None else 0
    debut = time.perf_counter()
    try:
        resultat = raisonnement.initiative(
            cas["fiches"], cas["historique"], cas["date"])
    except Exception as erreur:  # le cas suivant reste traité
        duree = time.perf_counter() - debut
        print("      [ERREUR] %s" % _court(erreur, 300))
        print("      compteurs : %s" % _compteurs([], duree))
        return "erreur", ["appel en erreur"], [], duree

    duree = time.perf_counter() - debut
    mesures = _mesures(journal, avant)
    ident = (resultat.get("id") or "").strip()
    question = (resultat.get("question") or "").strip()
    motifs = _verifier_initiative(cas, resultat)
    if journal is not None and not mesures:
        motifs.append("aucun appel réel")

    print("      source : %s" % (ident or "(aucune)"))
    if question:
        _afficher("question", question)
    else:
        print("      question : (silence)")
    print("      compteurs : %s" % _compteurs(mesures, duree))
    if motifs:
        print("      [ECHEC] %s" % ", ".join(motifs))
        return "ecart", motifs, mesures, duree
    if ident:
        print("      [OK] question unique liée à %s" % ident)
    else:
        print("      [OK] silence")
    return "reussi", [], mesures, duree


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

    journal = getattr(raisonnement, "MESURES", None)
    cas_reponses = _cas_interpreter()
    cas_initiatives = _cas_initiative(raisonnement)
    total = len(cas_reponses) + len(cas_initiatives)

    print("Naturel — réponses et initiatives réelles — modèle %s | mode %s" % (
        modele, os.environ.get("KIARA_COMPAGNON_MODE") or "auto"))
    print("%d cas fictifs indépendants ; dates simulées propres à chaque "
          "profil ; aucun stockage, aucun accès OpenViking." % total)

    reussis = absences = ecarts = erreurs = 0
    appels_reels = controles = 0
    debut = time.monotonic()
    index = 0

    for cas in cas_reponses:
        index += 1
        classement, _, mesures, _ = _lancer_interpreter(
            cas, raisonnement, index, total, journal)
        appels_reels += len(mesures)
        controles += sum(
            1 for mesure in mesures if mesure.get("nom") == "portee")
        if classement == "reussi":
            reussis += 1
        elif classement == "absence":
            absences += 1
        elif classement == "ecart":
            ecarts += 1
        else:
            erreurs += 1

    for cas in cas_initiatives:
        index += 1
        classement, _, mesures, _ = _lancer_initiative(
            cas, raisonnement, index, total, journal)
        appels_reels += len(mesures)
        if classement == "reussi":
            reussis += 1
        elif classement == "ecart":
            ecarts += 1
        else:
            erreurs += 1

    duree = time.monotonic() - debut
    print("\nBilan : %d réussis, %d absence(s) neutre(s), %d écart(s), "
          "%d erreur(s) sur %d cas ; %d appel(s) réel(s) dont %d contrôle(s) "
          "de portée ; %.1f s." % (
              reussis, absences, ecarts, erreurs, total, appels_reels,
              controles, duree))
    code = 0 if ecarts == 0 and erreurs == 0 else 1
    print("Code de sortie : %d%s" % (
        code, " (échec)" if code else " (conforme)"))
    return code


if __name__ == "__main__":
    sys.exit(main())
