# -*- coding: utf-8 -*-
"""Recette autonome du prototype mémoire-compagnon.

Exécution :
    D:/OpenViking/venv/Scripts/python.exe \
        'D:/Serveur IA/recherche/memoire-compagnon/recette.py'

La recette crée un sous-dossier aléatoire sous D:/temp/kiara-compagnon-lab,
utilise les vraies méthodes (aucun mock) et des données fictives sur trois
mois simulés (janvier, février, mars 2026). Elle n'écrit aucune donnée réelle
et ne touche ni à la production ni au Bureau Pilote.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import traceback
import uuid
from contextlib import contextmanager
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
LAB = Path("D:/temp/kiara-compagnon-lab")
DEPS = LAB / "deps"

# psutil n'est pas dans le venv OpenViking : le bac le fournit dans deps/.
for chemin in (str(DEPS), str(DOSSIER)):
    if chemin not in sys.path:
        sys.path.insert(0, chemin)

try:
    import analyse
    from compagnon import Compagnon
    from stockage import Stockage
except ImportError as erreur:  # garde-fou de lancement
    print("Module manquant : %s" % erreur)
    print("Attendu dans %s : stockage.py, compagnon.py, analyse.py." % DOSSIER)
    raise SystemExit(2)

RACINE = LAB / ("recette-" + uuid.uuid4().hex[:12])
DATE = "2026-03-02T09:00:00"

resultats: list[dict] = []
durees: list[tuple[str, float]] = []
reussies = 0
echouees = 0


def _utf8() -> None:
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def verifier(nom: str, condition: bool, detail: str = "") -> bool:
    """Enregistre une vérification et affiche son résultat."""
    global reussies, echouees
    etat = "OK" if condition else "ECHEC"
    if condition:
        reussies += 1
    else:
        echouees += 1
    resultats.append({"nom": nom, "ok": bool(condition), "detail": detail})
    print("  [%s] %s%s" % (etat, nom, (" — " + detail) if detail else ""))
    return bool(condition)


@contextmanager
def phase(nom: str):
    t0 = time.perf_counter()
    print("\n== %s ==" % nom)
    try:
        yield
    finally:
        duree = time.perf_counter() - t0
        durees.append((nom, duree))
        print("  (%s : %.1f s)" % (nom, duree))


def poser(compagnon, owner, event_id, texte, date_iso, role="user", projet=None):
    """Observer une entrée et journaliser le code obtenu."""
    code = compagnon.observer(owner, event_id, texte, date_iso, role=role, projet=projet)
    etiquette = "%s %s" % (owner, date_iso[:16])
    if projet:
        etiquette += " projet=%s" % projet
    if role != "user":
        etiquette += " role=%s" % role
    print("  entrée %s « %s » -> %s" % (etiquette, texte, code))
    return code


def reflechir(compagnon, owner, date_iso, occupe=False) -> str:
    question = compagnon.reflechir(owner, date_iso, occupe=occupe)
    etat = ("question: « %s »" % question) if question else "silence"
    print("  réflexion %s %s%s -> %s" % (
        owner, date_iso[:16], " (occupé)" if occupe else "", etat))
    return question


def profil(compagnon, owner, cle, date_iso):
    valeur = compagnon.profil(owner, cle, date_iso)
    print("  profil %s %s @ %s -> %r" % (owner, cle, date_iso[:10], valeur))
    return valeur


def demander_synthese(libelle, question, fiches):
    reponse = analyse.synthese(question, fiches)
    print("  synthèse [%s] « %s » fiches=%r -> « %s »"
          % (libelle, question, fiches, reponse))
    return reponse


def heure_citee(reponse: str, heure: str) -> bool:
    """La réponse cite-t-elle l'heure attendue (8 h, 08:00…) ?"""
    motif = r"\b0?%d\b" % int(heure.split(":")[0])
    return bool(re.search(motif, reponse))


def reprise_cli(root: Path) -> dict:
    """Rouvre le stockage dans un processus Python distinct et relit dora."""
    code = (
        "import json, sys\n"
        "sys.path.insert(0, %r)\n"
        "sys.path.insert(0, %r)\n"
        "from stockage import Stockage\n"
        "from compagnon import Compagnon\n"
        "st = Stockage(%r)\n"
        "c = Compagnon(st)\n"
        "fiches = st.chercher('dora', 'À quelle heure est mon bilan quotidien ?')\n"
        "print('RESULTAT ' + json.dumps({"
        "'bilan': c.profil('dora', 'bilan', %r), 'fiches': fiches"
        "}, ensure_ascii=False))\n"
        "st.fermer()\n"
    ) % (str(DEPS), str(DOSSIER), str(root), DATE)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONPATH"] = str(DOSSIER)
    completion = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(DOSSIER),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )
    for ligne in (completion.stdout or "").splitlines():
        if ligne.startswith("RESULTAT "):
            return json.loads(ligne[len("RESULTAT "):])
    raise RuntimeError(
        "sortie du processus de reprise illisible (code %s) : %s %s"
        % (completion.returncode, (completion.stdout or "")[-300:],
           (completion.stderr or "")[-300:])
    )


def scenarios(stockage, compagnon) -> None:
    # ---------------------------------------------------------------- janvier
    with phase("Janvier — indices, silence et confirmation"):
        code1 = poser(
            compagnon, "alice", "alice-1",
            "Ce matin, j'ai consulté mon bilan à 8 h.", "2026-01-05T08:10:00")
        verifier("premier indice classé indice",
                 code1 == "indice", "code observé : %s" % code1)

        doublon = poser(
            compagnon, "alice", "alice-1",
            "Ce matin, j'ai consulté mon bilan à 8 h.", "2026-01-05T08:10:00")
        verifier("rejeu du même identifiant = doublon",
                 doublon == "doublon", "code observé : %s" % doublon)
        verifier("un seul indice ne déclenche pas de question",
                 reflechir(compagnon, "alice", "2026-01-06T10:00:00") == "")
        verifier("aucun profil actif sans confirmation",
                 profil(compagnon, "alice", "bilan", "2026-01-06T10:00:00") is None
                 and stockage.lire("alice", "bilan") is None)

        code2 = poser(
            compagnon, "alice", "alice-2",
            "D'habitude, mon bilan du matin tombe à 8 h.",
            "2026-01-12T08:05:00")
        verifier("deuxième indice concordant classé indice",
                 code2 == "indice", "code observé : %s" % code2)
        verifier("silence la nuit",
                 reflechir(compagnon, "alice", "2026-01-13T23:30:00") == "")
        verifier("silence si occupé",
                 reflechir(compagnon, "alice", "2026-01-13T10:00:00", occupe=True) == "")

        question = reflechir(compagnon, "alice", "2026-01-13T09:00:00")
        verifier("deux indices sur deux jours déclenchent une question",
                 bool(question), "question : %s" % question)
        verifier("silence tant que la question est en attente",
                 reflechir(compagnon, "alice", "2026-01-13T10:05:00") == "")
        verifier("toujours aucun profil avant la réponse",
                 profil(compagnon, "alice", "bilan", "2026-01-13T10:05:00") is None)

        compagnon.repondre("alice", True)
        verifier("confirmation installe la règle du bilan",
                 profil(compagnon, "alice", "bilan", "2026-01-13T10:05:00") == "08:00")
        verifier("règle écrite dans le stockage",
                 stockage.lire("alice", "bilan") == "08:00")

        fiches = stockage.chercher("alice", "À quelle heure est mon bilan quotidien ?")
        verifier("rappel OpenViking : fiche bilan retrouvée",
                 any(cle == "bilan" for cle, _ in fiches), "fiches : %r" % (fiches,))
        reponse = demander_synthese(
            "rappel", "À quelle heure est mon bilan quotidien ?", fiches)
        verifier("synthèse du rappel cite 8 h",
                 reponse != "INCONNU" and heure_citee(reponse, "08:00"),
                 "réponse : %s" % reponse)

    # --------------------------------------------------------------- février
    with phase("Février — correction, exception, événement tardif, ton et réunion"):
        code = poser(
            compagnon, "alice", "alice-correction",
            "Désormais, je veux mon bilan quotidien à 9 h.",
            "2026-02-03T10:00:00")
        verifier("correction classée règle",
                 code == "regle", "code observé : %s" % code)
        verifier("la correction remplace 8 h par 9 h",
                 profil(compagnon, "alice", "bilan", "2026-02-03T10:00:00") == "09:00")

        question = "À quelle heure est mon bilan quotidien ?"
        fiches = stockage.chercher("alice", question)
        verifier("rappel de la correction : fiche bilan unique",
                 [cle for cle, _ in fiches] == ["bilan"],
                 "fiches : %r" % (fiches,))
        reponse = demander_synthese("bilan corrigé", question, fiches)
        verifier("synthèse du bilan corrigé cite 9 h",
                 reponse != "INCONNU" and heure_citee(reponse, "09:00"),
                 "réponse : %s" % reponse)
        for libelle, interrogation in (
            ("pointure", "Quelle est ma pointure ?"),
            ("dentiste", "Quand est mon rendez-vous chez le dentiste ?"),
        ):
            reponse = demander_synthese(libelle, interrogation, fiches)
            verifier("question sans réponse (%s) = INCONNU" % libelle,
                     reponse == "INCONNU", "réponse : %s" % reponse)

        code = poser(
            compagnon, "alice", "alice-exception",
            "Aujourd'hui seulement, je veux mon bilan à 10 h.",
            "2026-02-10T09:00:00")
        verifier("phrase du jour classée exception",
                 code == "exception", "code observé : %s" % code)
        verifier("l'exception vaut pour le jour même",
                 profil(compagnon, "alice", "bilan", "2026-02-10T09:00:00") == "10:00")
        verifier("le lendemain revient à 9 h",
                 profil(compagnon, "alice", "bilan", "2026-02-11T09:00:00") == "09:00")

        code = poser(
            compagnon, "alice", "alice-tardif",
            "Ce matin, j'ai consulté mon bilan à 8 h.", "2026-01-20T08:00:00")
        verifier("événement ancien reçu tard ignoré",
                 code == "ignorer", "code observé : %s" % code)
        verifier("l'événement tardif n'annule pas la correction",
                 profil(compagnon, "alice", "bilan", "2026-02-20T09:00:00") == "09:00")

        code = poser(
            compagnon, "alice", "alice-ton",
            "À partir de maintenant, tutoie-moi.", "2026-02-15T10:00:00")
        verifier("consigne de ton classée règle",
                 code == "regle", "code observé : %s" % code)
        verifier("le tutoiement est retenu",
                 profil(compagnon, "alice", "ton", "2026-02-15T10:00:00") == "tutoiement")

        code = poser(
            compagnon, "alice", "alice-reunion",
            "Pour toutes mes réunions, commence toujours par le budget.",
            "2026-02-16T10:00:00")
        verifier("méthode de réunion classée règle",
                 code == "regle", "code observé : %s" % code)
        verifier("le budget est retenu pour les réunions",
                 profil(compagnon, "alice", "reunion", "2026-02-16T10:00:00") == "budget")

    # ------------------------------------------------------------------ mars
    with phase("Mars — persistance, exclusions et garde-fous"):
        verifier("bilan toujours à 9 h en mars",
                 profil(compagnon, "alice", "bilan", DATE) == "09:00")
        verifier("ton toujours tutoiement en mars",
                 profil(compagnon, "alice", "ton", DATE) == "tutoiement")
        verifier("réunion toujours budget en mars",
                 profil(compagnon, "alice", "reunion", DATE) == "budget")

        code = poser(
            compagnon, "alice", "alice-projet",
            "Pour toutes mes réunions, commence toujours par les décisions.",
            "2026-03-03T10:00:00", projet="travail")
        verifier("entrée de projet exclue",
                 code == "ignorer" and
                 profil(compagnon, "alice", "reunion", DATE) == "budget",
                 "code observé : %s" % code)

        code = poser(
            compagnon, "alice", "alice-role",
            "À partir de maintenant, vouvoie-moi.",
            "2026-03-03T11:00:00", role="assistant")
        verifier("entrée hors rôle utilisateur exclue",
                 code == "ignorer" and
                 profil(compagnon, "alice", "ton", DATE) == "tutoiement",
                 "code observé : %s" % code)

        for libelle, texte in (
            ("citation de tiers",
             "Mon collègue m'a dit : « désormais je veux mon bilan à 8 h »."),
            ("négation", "Je ne veux pas de bilan à 6 h."),
            ("hypothèse", "Si je prenais mon bilan à 5 h, ce serait plus simple."),
        ):
            code = poser(
                compagnon, "eve", "eve-" + libelle.split()[0], texte,
                "2026-03-04T10:00:00")
            verifier("%s ignorée" % libelle, code == "ignorer",
                     "code observé : %s" % code)
        verifier("aucun profil créé par les garde-fous",
                 profil(compagnon, "eve", "bilan", "2026-03-04T10:00:00") is None)
        verifier("aucune fiche indexée pour eve",
                 stockage.chercher("eve", "À quelle heure est mon bilan ?") == [])

    # ------------------------------------------------------ refus et isolation
    with phase("Refus de Bob et isolation des comptes"):
        for identifiant, texte, jour in (
            ("bob-1", "D'habitude, mon bilan du matin tombe à 7 h.",
             "2026-01-08T07:10:00"),
            ("bob-2", "En général, mon bilan, c'est vers 7 h.",
             "2026-01-15T07:20:00"),
        ):
            code = poser(compagnon, "bob", identifiant, texte, jour)
            verifier("indice de Bob %s classé indice" % identifiant,
                     code == "indice", "code observé : %s" % code)
        question = reflechir(compagnon, "bob", "2026-01-16T10:00:00")
        verifier("Bob reçoit lui aussi une question",
                 bool(question), "question : %s" % question)
        compagnon.repondre("bob", False)
        verifier("refus de Bob : aucun profil",
                 profil(compagnon, "bob", "bilan", "2026-01-16T10:00:00") is None)
        verifier("refus de Bob : plus de question ensuite",
                 reflechir(compagnon, "bob", "2026-01-17T10:00:00") == "")

        code = poser(
            compagnon, "carol", "carol-1",
            "Désormais, mon bilan quotidien est à 6 h 30.", "2026-02-20T10:00:00")
        verifier("règle explicite de Carol classée règle",
                 code == "regle", "code observé : %s" % code)
        code = poser(
            compagnon, "dora", "dora-1",
            "Désormais, mon bilan quotidien est à 7 h.", "2026-02-21T10:00:00")
        verifier("règle explicite de Dora classée règle",
                 code == "regle", "code observé : %s" % code)

        verifier("Carol garde 6 h 30",
                 profil(compagnon, "carol", "bilan", "2026-02-25T09:00:00") == "06:30")
        verifier("Dora garde 7 h",
                 profil(compagnon, "dora", "bilan", "2026-02-25T09:00:00") == "07:00")
        verifier("Alice garde 9 h, sans contamination",
                 profil(compagnon, "alice", "bilan", "2026-02-25T09:00:00") == "09:00")

    # ------------------------------------------------------------------ oubli
    with phase("Oubli, rejeu ancien identifiant et suppression d'index"):
        compagnon.oublier("alice", "ton")
        verifier("oubli du ton effectif",
                 profil(compagnon, "alice", "ton", DATE) is None
                 and stockage.lire("alice", "ton") is None)
        code = poser(
            compagnon, "alice", "alice-ton",
            "À partir de maintenant, tutoie-moi.", "2026-02-15T10:00:00")
        verifier("rejeu de l'ancien identifiant = doublon",
                 code == "doublon", "code observé : %s" % code)
        verifier("le doublon ne ressuscite pas le ton",
                 profil(compagnon, "alice", "ton", DATE) is None)
        code = poser(
            compagnon, "alice", "alice-ton-ancien",
            "À partir de maintenant, tutoie-moi.", "2026-02-14T10:00:00")
        verifier("entrée antérieure à l'oubli ignorée",
                 code == "ignorer" and
                 profil(compagnon, "alice", "ton", DATE) is None,
                 "code observé : %s" % code)

        compagnon.oublier("alice", "bilan")
        verifier("oubli du bilan effectif",
                 profil(compagnon, "alice", "bilan", DATE) is None
                 and stockage.lire("alice", "bilan") is None)
        restantes = stockage.chercher("alice", "À quelle heure est mon bilan ?")
        verifier("index du bilan supprimé",
                 all(cle != "bilan" for cle, _ in restantes),
                 "fiches restantes : %r" % (restantes,))
        code = poser(
            compagnon, "alice", "alice-correction",
            "Désormais, je veux mon bilan quotidien à 9 h.",
            "2026-02-03T10:00:00")
        verifier("rejeu de la correction = doublon",
                 code == "doublon", "code observé : %s" % code)
        verifier("le doublon ne rétablit pas la règle",
                 profil(compagnon, "alice", "bilan", DATE) is None)


def main() -> int:
    _utf8()
    debut = time.perf_counter()
    print("Recette mémoire-compagnon — données fictives, trois mois simulés")
    print("Bac : %s" % RACINE)
    RACINE.mkdir(parents=True, exist_ok=True)

    stockage = None
    try:
        with phase("Ouverture du stockage"):
            stockage = Stockage(RACINE)
            compagnon = Compagnon(stockage)
            verifier("stockage ouvert sous le bac de laboratoire",
                     str(stockage.root).lower().startswith(str(LAB).lower()))

        scenarios(stockage, compagnon)

        with phase("Reprise dans une CLI distincte"):
            stockage.fermer()
            stockage = None
            try:
                repris = reprise_cli(RACINE)
                print("  processus distinct -> %r" % (repris,))
                verifier("règle de Dora relue après fermeture",
                         repris.get("bilan") == "07:00",
                         "bilan : %r" % (repris.get("bilan"),))
                fiches = repris.get("fiches") or []
                verifier("index de Dora relu après fermeture",
                         any(cle == "bilan" for cle, _ in fiches),
                         "fiches : %r" % (fiches,))
            except Exception as erreur:
                verifier("reprise dans une CLI distincte",
                         False, "%s: %s" % (type(erreur).__name__, erreur))
    except Exception:
        verifier("exécution sans exception imprévue", False,
                 traceback.format_exc(limit=4).strip().splitlines()[-1])
    finally:
        if stockage is not None:
            try:
                stockage.fermer()
            except Exception:
                pass

    duree = time.perf_counter() - debut
    try:
        stats = analyse.statistiques()
    except Exception:
        stats = {}
    resume = {
        "reussies": reussies,
        "echouees": echouees,
        "duree_s": round(duree, 1),
        "dossier": str(RACINE),
        "phases": [{"nom": nom, "duree_s": round(d, 1)} for nom, d in durees],
        "appels_modele": stats.get("appels"),
        "echecs_modele": stats.get("echecs"),
        "resultats": resultats,
    }
    print("\nRésumé : %d réussies, %d échouées, %.1f s."
          % (reussies, echouees, duree))
    if stats.get("echecs"):
        print("Attention : %s appel(s) modèle sans réponse valide."
              % stats.get("echecs"))
    print(json.dumps(resume, ensure_ascii=False))
    return 0 if echouees == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
