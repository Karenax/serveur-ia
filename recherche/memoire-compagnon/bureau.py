"""Bureau local du compagnon de mémoire — prototype isolé.

Sert ``compagnon.html``, l'état courant et les actions sur l'interface HTTP
loopback ``127.0.0.1:29367``. Le compagnon vit aussi en tâche de fond : un
worker appelle ``Atelier.tick`` toutes les douze secondes, même sans page
ouverte. Toutes les données restent sous ``D:/temp/kiara-compagnon-lab``.

Tous les accès à ``Atelier`` (donc à ``Stockage`` et à sa boucle OpenViking)
passent par un même verrou : la boucle asyncio n'est jamais sollicitée par deux
fils à la fois. Une erreur de modèle, de disque ou de protocole produit une
réponse lisible, jamais un arrêt du service.

Réactivité : ``/etat`` renvoie une copie cohérente publiée avant chaque action
et chaque cycle de fond, jamais une lecture du stockage pendant un appel au
modèle. Pendant l'initiative de fond, le verrou n'est libéré que pour l'appel
au modèle pur ; son résultat est jeté si une action ou un arrêt est intervenu.
Un compteur monotone d'interventions, avancé sous le verrou avec la publication
de l'état et le repos, invalide aussi une fenêtre après une pause suivie d'une
reprise, dont l'état final serait identique.
Le fond s'épargne aussi : soixante secondes de repos après une intervention,
une heure après un silence du modèle, cinq minutes après une erreur.
"""

from __future__ import annotations

import argparse
import copy
import hmac
import json
import os
import re
import sys
import threading
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LAB = Path("D:/temp/kiara-compagnon-lab")
DOSSIER_DEFAUT = "ouverte-v2"
HOTE = "127.0.0.1"
PORT = 29367
ORIGINES = {"http://%s:%d" % (HOTE, PORT), "http://localhost:%d" % PORT}
HOTES = {"%s:%d" % (HOTE, PORT), "localhost:%d" % PORT}
OWNER = "demo"
INTERVALLE = 12.0
REPOS_ACTION = 60.0
REPOS_SILENCE = 3600.0
REPOS_ERREUR = 300.0
TAILLE_MAX = 64 * 1024
TEXTE_MAX = 4000
ID_MAX = 128
ARRET_ENV = "KIARA_LAB_STOP"
NOM_DOSSIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")

# Action -> clés attendues dans les données.
ACTIONS = {
    "parler": {"texte"},
    "valider": {"id", "revision"},
    "refuser": {"id", "revision"},
    "terminer": {"id", "revision"},
    "oublier": {"id", "revision"},
    "pause": {"pause"},
    "plus_tard": set(),
    "classer": set(),
    "repondre": {"texte"},
}

PAGE = Path(__file__).resolve().with_name("compagnon.html")


def _etat_vide():
    return {
        "fiches": [], "messages": [], "pause": False,
        "question": "", "source": "",
    }


class Bureau:
    """État partagé entre le serveur HTTP et le worker de fond."""

    def __init__(self, stockage, atelier, horloge=None, maintenant=None):
        self.stockage = stockage
        self.atelier = atelier
        self.verrou = threading.Lock()
        self.arret = threading.Event()
        self.thread = threading.Thread(
            target=self._boucle, name="compagnon-tick", daemon=True)
        self._derniere_erreur = ""
        # Horloge et instant injectables pour les tests ; réels par défaut.
        self._horloge = horloge if horloge is not None else time.monotonic
        self._maintenant = maintenant if maintenant is not None else datetime.now
        # Prochaine initiative autorisée (repos après action, silence, erreur).
        self._verrou_repos = threading.Lock()
        self._repos_jusqua = float("-inf")
        # Instantané publié : lu sans verrou, copié avant chaque action.
        self._verrou_etat = threading.Lock()
        self._instantane = None
        # Compteur monotone des interventions, incrémenté sous ``verrou`` :
        # une pause suivie d'une reprise pendant un appel laisse l'état final
        # identique, mais invalide la fenêtre en cours.
        self._compteur = 0
        try:
            self._publier(atelier.etat())
        except Exception:
            self._instantane = None

    # ------------------------------------------------------------- contrôles

    def _publier(self, etat):
        """Copie complète de l'état, publiée atomiquement pour ``/etat``."""
        if not isinstance(etat, dict) or "fiches" not in etat:
            return
        copie = copy.deepcopy(etat)
        with self._verrou_etat:
            self._instantane = copie

    def _copie(self):
        with self._verrou_etat:
            return (copy.deepcopy(self._instantane)
                    if self._instantane is not None else _etat_vide())

    def _reporter(self, delai):
        with self._verrou_repos:
            self._repos_jusqua = max(
                self._repos_jusqua, self._horloge() + delai)

    def _en_repos(self):
        with self._verrou_repos:
            return self._horloge() < self._repos_jusqua

    def etat(self):
        """État lisible instantanément : jamais de lecture du stockage."""
        return self._copie()

    def agir(self, action, donnees, maintenant=None):
        moment = self._maintenant() if maintenant is None else maintenant
        with self.verrou:
            try:
                self._publier(self.atelier.etat())
            except Exception:
                pass
            try:
                etat = self.atelier.agir(action, donnees, moment)
            finally:
                # Toute intervention invalide une fenêtre de fond en cours et
                # met le fond au repos soixante secondes : aucune initiative
                # ne la talonne. Fait sous verrou, avant de le rendre, pour
                # qu'aucun cycle ne puisse lire l'ancien repos ni l'ancien
                # compteur entre l'action et ces mises à jour.
                self._compteur += 1
                self._reporter(REPOS_ACTION)
            if (isinstance(etat, dict)
                    and "erreur" not in etat and "fiches" in etat):
                self._publier(etat)
                return etat
            # Erreur ou réponse inhabituelle : relire l'état réel plutôt que
            # laisser l'instantané décrire un état qui n'existe plus.
            try:
                self._publier(self.atelier.etat())
            except Exception:
                pass
            if isinstance(etat, dict):
                return etat
            return self._copie()

    # ---------------------------------------------------------------- worker

    def demarrer(self):
        self.thread.start()

    def arreter(self):
        self.arret.set()
        if self.thread.is_alive():
            self.thread.join(timeout=5.0)

    def _fenetre(self, appel):
        """Libère le verrou le temps du seul appel au modèle (sans stockage)."""
        generation = self._compteur
        self.verrou.release()
        try:
            resultat = appel()
        finally:
            self.verrou.acquire()
        # Arrêt demandé ou intervention (même une pause suivie d'une reprise,
        # qui laisse l'état final identique) pendant l'appel : le résultat ne
        # doit pas être écrit.
        perime = self.arret.is_set() or self._compteur != generation
        return resultat, perime

    def _boucle(self):
        while not self.arret.wait(INTERVALLE):
            self._cycle()

    def _cycle(self, maintenant=None):
        """Un cycle de fond : repos respecté, résultat périmé jamais écrit."""
        if self._en_repos() or self.arret.is_set():
            return
        moment = self._maintenant() if maintenant is None else maintenant
        rapport = {}
        try:
            with self.verrou:
                # Recontrôle sous le verrou : une action a pu intervenir
                # pendant l'attente et repousser le repos, ou demander l'arrêt.
                if self._en_repos() or self.arret.is_set():
                    return
                self._publier(self.atelier.etat())
                self.atelier.tick(
                    moment, fenetre=self._fenetre, rapport=rapport)
                self._publier(self.atelier.etat())
        except Exception as exc:  # le service continue de répondre
            self._reporter(REPOS_ERREUR)
            message = "%s : %s" % (type(exc).__name__, exc)
            if message != self._derniere_erreur:
                self._derniere_erreur = message
                print("Réflexion de fond indisponible — %s" % message,
                      file=sys.stderr)
        else:
            if self._derniere_erreur:
                self._derniere_erreur = ""
                print("Réflexion de fond rétablie.", file=sys.stderr)
            if rapport.get("silence"):
                # Le modèle a été interrogé sans question utile : une heure
                # avant de le solliciter de nouveau.
                self._reporter(REPOS_SILENCE)


# ------------------------------------------------------------------ validation


def _erreur(message):
    raise ValueError(message)


def _texte(valeur, nom="texte"):
    if not isinstance(valeur, str):
        _erreur("Le champ « %s » doit être un texte." % nom)
    valeur = valeur.strip()
    if not valeur:
        _erreur("Le champ « %s » est vide." % nom)
    if len(valeur) > TEXTE_MAX:
        _erreur("Le champ « %s » dépasse %d caractères." % (nom, TEXTE_MAX))
    if "\x00" in valeur or any(ord(c) < 32 and c not in "\n\t" for c in valeur):
        _erreur("Le champ « %s » contient un caractère interdit." % nom)
    return valeur


def _identifiant(valeur):
    if not isinstance(valeur, str):
        _erreur("Le champ « id » doit être un texte.")
    valeur = valeur.strip()
    if not valeur or len(valeur) > ID_MAX:
        _erreur("Identifiant de fiche invalide.")
    if any(ord(c) < 32 for c in valeur):
        _erreur("Identifiant de fiche invalide.")
    return valeur


def _revision(valeur):
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur < 0:
        _erreur("Le champ « revision » doit être un entier positif.")
    return valeur


def valider(action, donnees):
    """Contrôle l'action et ses données, puis renvoie les données normalisées."""
    if not isinstance(action, str) or action not in ACTIONS:
        _erreur("Action inconnue.")
    if not isinstance(donnees, dict):
        _erreur("Les données doivent former un objet JSON.")
    attendues = ACTIONS[action]
    inattendues = sorted(set(donnees) - attendues)
    if inattendues:
        _erreur("Donnée inattendue : %s." % ", ".join(inattendues))
    manquantes = sorted(attendues - set(donnees))
    if manquantes:
        _erreur("Donnée manquante : %s." % ", ".join(manquantes))

    propres = {}
    if "texte" in attendues:
        propres["texte"] = _texte(donnees["texte"])
    if "id" in attendues:
        propres["id"] = _identifiant(donnees["id"])
        propres["revision"] = _revision(donnees["revision"])
    if "pause" in attendues:
        if not isinstance(donnees["pause"], bool):
            _erreur("Le champ « pause » doit être vrai ou faux.")
        propres["pause"] = donnees["pause"]
    return propres


# --------------------------------------------------------------------- serveur


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, adresse, bureau):
        self.bureau = bureau
        super().__init__(adresse, Gestionnaire)


class Gestionnaire(BaseHTTPRequestHandler):
    server_version = "CompagnonLocal/1.0"
    sys_version = ""

    # ------------------------------------------------------------- réponses

    def _envoyer(self, code, corps, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def _json(self, code, valeur):
        corps = json.dumps(valeur, ensure_ascii=False).encode("utf-8")
        self._envoyer(code, corps, "application/json; charset=utf-8")

    def _echec(self, code, message):
        self._json(code, {"erreur": message})

    # -------------------------------------------------------------- contrôles

    def _entete_autorisee(self):
        hote = (self.headers.get("Host") or "").strip().lower()
        if hote not in HOTES:
            self._echec(403, "Adresse d'accès non autorisée.")
            return False
        origine = self.headers.get("Origin")
        if origine is not None and origine.strip().lower() not in ORIGINES:
            self._echec(403, "Origine de la demande non autorisée.")
            return False
        return True

    def _corps_json(self):
        if self.headers.get("Transfer-Encoding"):
            self._echec(400, "Encodage de transfert non accepté.")
            return None
        type_media = (self.headers.get("Content-Type") or "").split(";")[0]
        if type_media.strip().lower() != "application/json":
            self._echec(415, "Le corps doit être du JSON.")
            return None
        longueur = self.headers.get("Content-Length")
        if longueur is None:
            self._echec(411, "Longueur du corps absente.")
            return None
        try:
            taille = int(longueur)
        except ValueError:
            self._echec(400, "Longueur du corps invalide.")
            return None
        if taille < 0 or taille > TAILLE_MAX:
            self._echec(413, "Demande trop volumineuse.")
            return None
        brut = self.rfile.read(taille)
        try:
            valeur = json.loads(brut.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._echec(400, "JSON illisible.")
            return None
        if not isinstance(valeur, dict):
            self._echec(400, "Le JSON doit former un objet.")
            return None
        return valeur

    # ------------------------------------------------------------- arrêt local

    def _corps_facultatif(self):
        """Lit un corps JSON facultatif, borné par TAILLE_MAX.

        Renvoie un objet, ou ``None`` si le corps est absent (pas de
        Content-Length), illisible, trop volumineux ou non objet.
        """
        if self.headers.get("Transfer-Encoding"):
            return None
        longueur = self.headers.get("Content-Length")
        if longueur is None:
            return {}
        try:
            taille = int(longueur)
        except ValueError:
            return None
        if taille < 0 or taille > TAILLE_MAX:
            return None
        brut = self.rfile.read(taille)
        if not brut.strip():
            return {}
        try:
            valeur = json.loads(brut.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return valeur if isinstance(valeur, dict) else None

    def _secret_fourni(self):
        """Secret présenté par le lanceur, ou ``None`` s'il est absent."""
        direct = self.headers.get("X-Kiara-Stop")
        if direct:
            return direct
        autorisation = (self.headers.get("Authorization") or "").strip()
        if autorisation[:7].lower() == "bearer ":
            jeton = autorisation[7:].strip()
            if jeton:
                return jeton
        corps = self._corps_facultatif()
        if isinstance(corps, dict):
            valeur = corps.get("secret")
            if isinstance(valeur, str) and valeur:
                return valeur
        return None

    def _arret(self):
        attendu = os.environ.get(ARRET_ENV) or ""
        fourni = self._secret_fourni()
        autorise = bool(attendu) and bool(fourni) and hmac.compare_digest(
            attendu.encode("utf-8"), fourni.encode("utf-8"))
        if not autorise:
            self._echec(403, "Arrêt non autorisé.")
            return
        self._json(200, {"arret": True})
        try:
            self.wfile.flush()
        except OSError:
            pass
        threading.Thread(
            target=self.server.shutdown, name="compagnon-arret",
            daemon=True).start()

    # ---------------------------------------------------------------- routes

    def do_GET(self):
        if not self._entete_autorisee():
            return
        if self.path == "/":
            self._page()
        elif self.path == "/etat":
            self._etat()
        else:
            self._echec(404, "Adresse inconnue.")

    def do_POST(self):
        if not self._entete_autorisee():
            return
        if self.path == "/arret":
            self._arret()
            return
        if self.path != "/agir":
            self._echec(404, "Adresse inconnue.")
            return
        corps = self._corps_json()
        if corps is None:
            return
        action = corps.pop("action", None)
        try:
            donnees = valider(action, corps)
        except ValueError as exc:
            self._echec(400, str(exc))
            return
        try:
            etat = self.server.bureau.agir(action, donnees, datetime.now())
        except ValueError as exc:
            self._echec(400, str(exc))
            return
        except Exception:
            traceback.print_exc()
            self._echec(500, "Le compagnon n'a pas pu appliquer cette action.")
            return
        self._json(200, etat)

    def do_HEAD(self):
        self._echec(405, "Méthode non autorisée.")

    def do_PUT(self):
        self._echec(405, "Méthode non autorisée.")

    def do_DELETE(self):
        self._echec(405, "Méthode non autorisée.")

    def do_OPTIONS(self):
        self._echec(405, "Méthode non autorisée.")

    # -------------------------------------------------------------- réponses

    def _page(self):
        try:
            contenu = PAGE.read_bytes()
        except OSError:
            self._echec(500, "Interface introuvable : compagnon.html.")
            return
        self._envoyer(200, contenu, "text/html; charset=utf-8")

    def _etat(self):
        try:
            etat = self.server.bureau.etat()
        except Exception:
            traceback.print_exc()
            self._echec(500, "L'état du compagnon est momentanément indisponible.")
            return
        self._json(200, etat)

    def log_message(self, format, *args):
        print("%s — %s" % (self.address_string(), format % args), file=sys.stderr)


# ------------------------------------------------------------------------ main


def _dossier(nom):
    if not NOM_DOSSIER.fullmatch(nom):
        raise argparse.ArgumentTypeError(
            "Nom de dossier attendu : lettres, chiffres, tirets ou soulignés.")
    return nom


def _construire():
    try:
        from stockage import Stockage
        from atelier import Atelier
    except Exception as exc:
        print("Modules du prototype incomplets : %s" % exc, file=sys.stderr)
        raise SystemExit(1)
    return Stockage, Atelier


def _precharger(stockage):
    """Précharger, dans une tâche daemon, les modules OpenViking importés par
    Stockage._ouvrir : seul l'import à froid est payé ici, sans ouvrir de
    service ni toucher aux données du banc."""
    os.environ["OPENVIKING_CONFIG_FILE"] = str(stockage.config)

    def _charge():
        try:
            from openviking.service.core import OpenVikingService  # noqa: F401
            from openviking.server.identity import RequestContext  # noqa: F401
            from openviking.server.identity import Role  # noqa: F401
            from openviking_cli.session.user_id import UserIdentifier  # noqa: F401
        except Exception as exc:
            print("Préchargement OpenViking indisponible — %s : %s"
                  % (type(exc).__name__, exc), file=sys.stderr)

    tache = threading.Thread(
        target=_charge, name="prechargement-openviking", daemon=True)
    tache.start()
    return tache


def main(argv=None):
    analyseur = argparse.ArgumentParser(
        description="Bureau local du compagnon de mémoire (prototype isolé).")
    analyseur.add_argument(
        "--dossier", type=_dossier, default=DOSSIER_DEFAUT,
        help="sous-dossier du banc pour un essai neuf (défaut : %s)" % DOSSIER_DEFAUT)
    options = analyseur.parse_args(argv)

    Stockage, Atelier = _construire()
    racine = LAB / options.dossier
    try:
        stockage = Stockage(racine)
        atelier = Atelier(stockage, OWNER)
    except Exception as exc:
        print("Démarrage impossible — %s : %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 1

    bureau = Bureau(stockage, atelier)
    prechargement = _precharger(stockage)
    try:
        serveur = Serveur((HOTE, PORT), bureau)
    except OSError as exc:
        print("Port %d indisponible — %s" % (PORT, exc), file=sys.stderr)
        try:
            stockage.fermer()
        except Exception:
            pass
        return 1

    bureau.demarrer()
    print("Compagnon prêt sur http://%s:%d (dossier %s)."
          % (HOTE, PORT, options.dossier), file=sys.stderr)
    try:
        serveur.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nArrêt demandé.", file=sys.stderr)
    finally:
        serveur.shutdown()
        serveur.server_close()
        bureau.arreter()
        if not bureau.thread.is_alive():
            try:
                stockage.fermer()
            except Exception:
                pass
        prechargement.join(timeout=1.0)
        print("Compagnon arrêté.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
