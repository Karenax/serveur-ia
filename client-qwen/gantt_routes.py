"""Routes locales du planning hors ligne (GAN-G13).

Le relais expose la session locale sur son origine locale, à côté des autres
routes `/client/*` : même porte d'authentification, aucun port ni jeton
supplémentaire. Toute la logique est ici, hors du serveur HTTP, pour être
éprouvée sans ouvrir de socket.

Chemins, tous sous `/client/gantt/local/` :

* `GET  etat?nom=<fichier>` — récapitulatif d'une session ouverte ;
* `POST creer`, `ouvrir`, `fermer` avec `{"nom": "..."}` ;
* `POST appliquer` et `simuler` avec `{"nom": "...", "operations": [...]}` ;
* `POST enregistrer` avec `{"nom": "...", "garder_copie": bool, "ecraser": bool}`.

Le nom est un simple nom de fichier : il est refusé s'il contient un séparateur,
un `..` ou un caractère de contrôle. Le dossier des plannings suit le profil
connecté (`settings_path(profile)`), donc un dossier par compte, jamais partagé.
"""
from __future__ import annotations

import re
from pathlib import Path

import gantt_local

PREFIXE = "/client/gantt/local/"
NOM_VALIDE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,79}\.json$")
MAX_OPERATIONS = 200
MAX_LISTE = 200


class RefusRoute(Exception):
    """Refus nommé d'une route locale, rendu tel quel à l'écran."""

    def __init__(self, code: str, message: str, statut: int = 400):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.statut = statut


def nom_valide(nom) -> str:
    """Nom de fichier accepté, ou refus nommé."""
    if not isinstance(nom, str) or not NOM_VALIDE.match(nom):
        raise RefusRoute(
            "nom_invalide",
            "Nom de planning attendu : lettres, chiffres, espaces, point, tiret, "
            "souligné, terminé par .json, sans chemin.",
        )
    return nom


def _operations(valeur) -> list[dict]:
    if not isinstance(valeur, list) or not valeur:
        raise RefusRoute("operations_invalides", "Une liste d'opérations non vide est attendue.")
    if len(valeur) > MAX_OPERATIONS:
        raise RefusRoute(
            "trop_d_operations",
            f"{MAX_OPERATIONS} opérations au plus hors ligne, {len(valeur)} reçues.",
        )
    if not all(isinstance(operation, dict) for operation in valeur):
        raise RefusRoute("operations_invalides", "Chaque opération doit être un objet.")
    return valeur


class PlanningsLocaux:
    """Sessions locales ouvertes, rangées sous le dossier du profil."""

    def __init__(self, racine) -> None:
        self.racine = Path(racine)
        self.ouvertes: dict[str, gantt_local.SessionLocale] = {}

    # -- chemins ---------------------------------------------------------
    def chemin(self, nom: str) -> Path:
        return self.racine / nom_valide(nom)

    def _session(self, nom: str) -> gantt_local.SessionLocale:
        cle = nom_valide(nom)
        session = self.ouvertes.get(cle)
        if session is None:
            raise RefusRoute("session_fermee", "Ouvrez le planning avant de le modifier.", 409)
        return session

    # -- routes ----------------------------------------------------------
    def etat(self, nom: str) -> dict:
        cle = nom_valide(nom)
        session = self.ouvertes.get(cle)
        if session is not None:
            return {"ouvert": True, **session.recapitulatif()}
        chemin = self.chemin(cle)
        if not chemin.exists():
            raise RefusRoute("absent", f"{cle} n'existe pas encore.", 404)
        reprise = gantt_local.reprendre(chemin)
        document = reprise["document"] or reprise["secours"]
        return {
            "ouvert": False,
            "fichier": str(chemin),
            "existe": True,
            "lisible": document is not None,
            "secours": reprise["secours"] is not None,
            "message": reprise["message"],
        }

    def lister(self) -> dict:
        """Noms des plannings du dossier du compte, du plus récent au plus ancien."""
        if not self.racine.is_dir():
            return {"plannings": []}
        trouves = []
        for chemin in self.racine.glob("*.json"):
            if not NOM_VALIDE.match(chemin.name):
                continue
            try:
                modifie = chemin.stat().st_mtime
            except OSError:
                continue
            trouves.append({"nom": chemin.name, "modifie": int(modifie)})
        trouves.sort(key=lambda item: (-item["modifie"], item["nom"]))
        return {"plannings": trouves[:MAX_LISTE]}

    def creer(self, nom: str) -> dict:
        chemin = self.chemin(nom)
        session = gantt_local.SessionLocale.creer(self.racine, chemin.name)
        self.ouvertes[chemin.name] = session
        return {"ouvert": True, **session.recapitulatif()}

    def ouvrir(self, nom: str) -> dict:
        chemin = self.chemin(nom)
        session = gantt_local.SessionLocale.ouvrir(chemin)
        self.ouvertes[chemin.name] = session
        return {"ouvert": True, **session.recapitulatif()}

    def fermer(self, nom: str) -> dict:
        cle = nom_valide(nom)
        self.ouvertes.pop(cle, None)
        return {"ouvert": False, "nom": cle}

    def appliquer(self, nom: str, operations) -> dict:
        session = self._session(nom)
        session.appliquer(_operations(operations))
        return {"ouvert": True, **session.recapitulatif()}

    def simuler(self, nom: str, operations) -> dict:
        session = self._session(nom)
        return session.simuler(_operations(operations))

    def enregistrer(self, nom: str, *, garder_copie=True, ecraser=False) -> dict:
        session = self._session(nom)
        if not isinstance(garder_copie, bool) or not isinstance(ecraser, bool):
            raise RefusRoute("options_invalides", "garder_copie et ecraser attendent vrai ou faux.")
        session.enregistrer(garder_copie=garder_copie, ecraser=ecraser)
        return {"ouvert": True, **session.recapitulatif()}


def dispatcher(plannings: PlanningsLocaux, methode: str, chemin: str, valeurs) -> dict:
    """Traduit une requête en appel du service, ou refuse en nommant la cause."""
    from urllib.parse import parse_qs, urlsplit

    cible = urlsplit(chemin)
    if not cible.path.startswith(PREFIXE):
        raise RefusRoute("route_inconnue", "Route locale inconnue.", 404)
    action = cible.path[len(PREFIXE):].strip("/")
    if "/" in action or not action:
        raise RefusRoute("route_inconnue", "Route locale inconnue.", 404)
    methode = methode.upper()
    if methode == "GET":
        if action == "liste":
            return plannings.lister()
        if action != "etat":
            raise RefusRoute("route_inconnue", "Route locale inconnue.", 404)
        try:
            requete = parse_qs(cible.query, strict_parsing=True, max_num_fields=2)
        except ValueError as erreur:
            raise RefusRoute("requete_invalide", "Paramètre nom attendu.") from erreur
        noms = requete.get("nom", [])
        if len(noms) != 1:
            raise RefusRoute("requete_invalide", "Paramètre nom attendu une seule fois.")
        return plannings.etat(noms[0])
    if methode != "POST":
        raise RefusRoute("methode_refusee", "Méthode non acceptée sur cette route.", 405)
    if not isinstance(valeurs, dict):
        raise RefusRoute("demande_invalide", "Objet JSON attendu.")
    nom = valeurs.get("nom")
    if action == "creer":
        return plannings.creer(nom)
    if action == "ouvrir":
        return plannings.ouvrir(nom)
    if action == "fermer":
        return plannings.fermer(nom)
    if action in ("appliquer", "simuler"):
        operations = _operations(valeurs.get("operations"))
        return (plannings.appliquer if action == "appliquer" else plannings.simuler)(nom, operations)
    if action == "enregistrer":
        return plannings.enregistrer(
            nom,
            garder_copie=valeurs.get("garder_copie", True),
            ecraser=valeurs.get("ecraser", False),
        )
    raise RefusRoute("route_inconnue", "Route locale inconnue.", 404)


def reponse_http(plannings: PlanningsLocaux, methode: str, chemin: str, valeurs):
    """Code et charge d'une requête, refus compris — la couche HTTP reste mince."""
    try:
        return 200, dispatcher(plannings, methode, chemin, valeurs)
    except RefusRoute as refus:
        return refus.statut, {"error": {"code": refus.code, "message": refus.message}}
    except gantt_local.RefusLocal as refus:
        ecrasement = refus.code == "fichier_modifie"
        return (409 if ecrasement else 400), {"error": {"code": refus.code, "message": refus.message}}


def service_pour(profil_path) -> PlanningsLocaux:
    """Service rangé à côté des réglages du profil, un dossier par compte."""
    reglages = Path(profil_path)
    return PlanningsLocaux(reglages.with_name(reglages.stem + ".plannings"))
