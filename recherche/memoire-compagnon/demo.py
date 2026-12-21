"""Démonstration interactive du compagnon de mémoire (prototype autonome).

Lancement (depuis la racine du projet, services locaux démarrés) :
    $env:PYTHONPATH='D:/temp/kiara-compagnon-lab/deps'
    D:/OpenViking/venv/Scripts/python.exe recherche/memoire-compagnon/demo.py

Un seul processus applicatif ; services locaux requis : embeddings (port 29361)
et modèle de langage (port 29362). Données limitées à
D:/temp/kiara-compagnon-lab/demo.
"""

from __future__ import annotations

import sys
import uuid
from datetime import datetime
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
if str(DOSSIER) not in sys.path:
    sys.path.insert(0, str(DOSSIER))

try:  # modules frères du prototype
    import analyse
    from compagnon import Compagnon
    from stockage import Stockage
except ImportError as erreur:  # pragma: no cover - garde-fou de lancement
    print("Module manquant : %s" % erreur)
    print("Le prototype exige stockage.py, compagnon.py et analyse.py dans :")
    print("  %s" % DOSSIER)
    raise SystemExit(2)

RACINE = Path("D:/temp/kiara-compagnon-lab/demo")
OWNER = "demo"
CLES = ("bilan", "ton", "reunion")

AIDE = """Commandes :
  /date ISO      simule la date et l'heure (ex. /date 2026-01-03T09:00:00)
  /attente       reprend la question laissée en attente
  /pause         suspend les questions du compagnon
  /reprendre     réactive les questions et réfléchit aussitôt
  /profil        affiche les règles connues
  /aide          affiche cette liste
  /quitter       termine proprement
  ? question     interroge la mémoire (ex. ? à quelle heure mon bilan)"""

# Ce qui vient d'être fait, dit simplement après chaque phrase observée.
ACTIONS = {
    "regle": "Règle enregistrée.",
    "indice": "Préférence notée ; je la proposerai si elle revient.",
    "exception": "Exception enregistrée pour aujourd'hui seulement.",
    "oubli": "Information oubliée.",
    "doublon": "Phrase déjà prise en compte, rien à changer.",
    "ignorer": "Je ne retiens rien de durable dans cette phrase.",
}

PAS_DE_REPONSE = "Je n'ai rien de sûr à ce sujet."


class Horloge:
    """Heure réelle, remplaçable par une date simulée (commandes /date)."""

    def __init__(self):
        self._simule = None

    def maintenant(self):
        return self._simule or datetime.now().replace(microsecond=0)

    def iso(self):
        return self.maintenant().isoformat(timespec="seconds")

    def fixer(self, texte):
        s = (texte or "").strip()
        if not s:
            return False
        try:
            if len(s) == 10:
                dt = datetime.fromisoformat(s).replace(hour=10, minute=0)
            else:
                dt = datetime.fromisoformat(s)
        except ValueError:
            return False
        self._simule = dt.replace(second=0, microsecond=0)
        return True


def oui_ou_non(reponse):
    s = (reponse or "").strip().lower()
    if s in ("o", "oui", "y", "yes", "ok", "1"):
        return True
    if s in ("n", "non", "no", "0"):
        return False
    return None


def poser_question(compagnon, question):
    print("compagnon> " + question)
    while True:
        try:
            reponse = input("vous (oui/non)> ")
        except EOFError:
            return
        oui = oui_ou_non(reponse)
        if oui is None:
            print("Répondez oui ou non.")
            continue
        compagnon.repondre(OWNER, oui)
        if oui:
            print("C'est noté, j'en fais une règle.")
        else:
            print("D'accord, je ne propose pas cette règle.")
        return


def reprendre_attente(compagnon):
    """Reprend la question en attente, s'il y en a une."""
    try:
        question = compagnon.en_attente(OWNER)
    except Exception as erreur:
        print("Erreur interne : %s" % erreur)
        return
    if question:
        poser_question(compagnon, question)
    else:
        print("Aucune question en attente.")


def observer_et_reflechir(compagnon, texte, date_iso, occupe):
    try:
        code = compagnon.observer(OWNER, str(uuid.uuid4()), texte, date_iso, role="user")
    except Exception as erreur:  # le prototype ne doit pas mourir sur une phrase
        print("Erreur interne : %s" % erreur)
        return
    message = ACTIONS.get(str(code or "").strip().lower())
    if message:
        print(message)
    if occupe:
        print("Questions en pause.")
        return
    try:
        question = compagnon.reflechir(OWNER, date_iso, occupe=False)
    except Exception as erreur:
        print("Erreur interne : %s" % erreur)
        return
    if question:
        poser_question(compagnon, question)


def fiches_actives(compagnon, stockage, question, date_iso):
    """Valeurs du profil du jour pour les clés retrouvées par la recherche.

    La recherche sert à ordonner les clés ; elle ne fournit aucune valeur. Une
    exception du jour peut exister sans index ni règle de base (ex.
    « Aujourd'hui seulement, bilan à 10 h »), donc les clés connues absentes de
    la recherche sont ajoutées en fin. La valeur vient uniquement de
    ``profil`` à la date demandée, exception du jour comprise. Une valeur
    absente ou une erreur n'est jamais remplacée par le texte indexé, qui peut
    être obsolète.
    """
    cles = []
    for cle, _texte in stockage.chercher(OWNER, question) or []:
        if cle is None:
            continue
        cle = str(cle).strip().lower()
        if cle and cle not in cles:
            cles.append(cle)
    for cle in CLES:
        if cle not in cles:
            cles.append(cle)

    fiches = []
    for cle in cles:
        try:
            valeur = compagnon.profil(OWNER, cle, date_iso)
        except Exception:
            valeur = None
        valeur = "" if valeur is None else str(valeur).strip()
        if valeur:
            fiches.append((cle, valeur))
    return fiches


def interroger(compagnon, stockage, question, date_iso):
    try:
        fiches = fiches_actives(compagnon, stockage, question, date_iso)
    except Exception as erreur:
        print("Erreur interne : %s" % erreur)
        return
    if not fiches:
        print("compagnon> " + PAS_DE_REPONSE)
        return
    try:
        synthese = analyse.synthese(question, fiches)
    except Exception as erreur:
        print("compagnon> Synthèse indisponible (%s)." % erreur)
        return
    reponse = str(synthese or "").strip()
    if not reponse or reponse.upper() == "INCONNU":
        reponse = PAS_DE_REPONSE
    print("compagnon> " + reponse)


def afficher_profil(compagnon, date_iso):
    print("Profil de %s au %s" % (OWNER, date_iso[:10]))
    for cle in CLES:
        valeur = compagnon.profil(OWNER, cle, date_iso)
        print("  %s : %s" % (cle, valeur if valeur else "non défini"))


def main():
    racine = RACINE
    racine.mkdir(parents=True, exist_ok=True)
    stockage = Stockage(racine)
    compagnon = Compagnon(stockage)
    horloge = Horloge()
    occupe = False

    print("Compagnon de mémoire — démonstration locale (utilisateur « demo »)")
    print("Données : %s" % racine)
    print("Tapez ? suivi d'une question, /profil, /date ISO ou /quitter.")
    if compagnon.en_attente(OWNER):
        print("Une question attend votre réponse : /attente pour la reprendre.")

    try:
        while True:
            try:
                ligne = input("vous> ")
            except EOFError:
                break
            texte = ligne.strip()
            if not texte:
                continue

            if texte.startswith("/"):
                commande, _, reste = texte.partition(" ")
                commande = commande.strip().lower()
                if commande in ("/quitter", "/quit"):
                    break
                if commande == "/date":
                    if horloge.fixer(reste):
                        print("Date simulée : " + horloge.maintenant().strftime("%Y-%m-%d %H:%M"))
                    elif reste.strip():
                        print("Date invalide. Exemple : /date 2026-01-03T09:00:00")
                    else:
                        print("Date courante : " + horloge.iso())
                    continue
                if commande == "/attente":
                    reprendre_attente(compagnon)
                    continue
                if commande == "/pause":
                    occupe = True
                    print("Questions en pause.")
                    continue
                if commande == "/reprendre":
                    occupe = False
                    print("Questions réactivées.")
                    try:
                        question = compagnon.reflechir(OWNER, horloge.iso(), occupe=False)
                    except Exception as erreur:
                        print("Erreur interne : %s" % erreur)
                        continue
                    if question:
                        poser_question(compagnon, question)
                    else:
                        reprendre_attente(compagnon)
                    continue
                if commande == "/profil":
                    afficher_profil(compagnon, horloge.iso())
                    continue
                if commande in ("/aide", "/help", "/?"):
                    print(AIDE)
                    continue
                print("Commande inconnue. /aide pour la liste.")
                continue

            if texte.startswith("?"):
                question = texte.lstrip("?").strip()
                if not question:
                    print("Posez la question après « ? ».")
                else:
                    interroger(compagnon, stockage, question, horloge.iso())
                continue

            observer_et_reflechir(compagnon, texte, horloge.iso(), occupe)
    except KeyboardInterrupt:
        print()
    finally:
        stockage.fermer()
        print("À bientôt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
