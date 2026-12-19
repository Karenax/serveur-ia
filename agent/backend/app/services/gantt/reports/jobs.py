"""File de travaux d'export (GAN-G09).

Les exporteurs de G01 à G08 étaient appelables, pas suivis. Cette file leur donne
un état durable, une révision fixée et un fichier nommé, lisibles par le routeur
et par la ligne de commande.

Une file honnête pour des exports bornés :

* un travail est écrit sur disque avant d'être exécuté (`en_attente`), puis
  exécuté dans le même appel (`en_cours` → `termine` ou `echec`), sauf demande
  explicite de différer, pour un lot ;
* un travail `en_attente` peut être annulé, un travail `echec` ou `annule` peut
  être repris depuis son instantané conservé ;
* un fichier expire après une heure, et un travail interrompu au-delà de ce délai
  repasse en `echec` au lieu de rester `en_cours` pour toujours ;
* les limites sont dites : taille de l'instantané, taille du fichier, nombre de
  fichiers conservés.

Aucun fil n'est lancé ici : les exporteurs connus rendent en moins d'une seconde
sur le corpus, et un fil ajouterait un mode d'échec sans bénéfice mesuré. Le jour
où un export dépassera la limite, le même état de travail suffira à le reprendre.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..costs import couts
from ..domain import ContratInvalide, Instantane
from ..exchange import csv as csv_exchange
from ..exchange import spreadsheet
from ..exchange.msproject import mspdi
from ..scheduler import calculer
from . import html, images, pdf, projection

ETATS = ("en_attente", "en_cours", "termine", "echec", "annule", "expire")
FORMATS = {"csv": "text/csv; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
           "mspdi": "application/xml; charset=utf-8", "png": "image/png",
           "jpeg": "image/jpeg", "html": "text/html; charset=utf-8",
           "pdf": "application/pdf"}
EXTENSIONS = {"csv": "csv", "xlsx": "xlsx", "mspdi": "xml", "png": "png", "jpeg": "jpg",
              "html": "html", "pdf": "pdf"}
DUREE_VIE = 3600
INSTANTANE_MAX = 4 * 1024 * 1024
FICHIER_MAX = 12 * 1024 * 1024
TRAVAUX_MAX = 200
COLONNES = ("cle", "nom", "type", "debut", "duree", "avancement", "responsable")
MOTIF_ID = re.compile(r"^[0-9a-f]{12}$")


@dataclass(frozen=True)
class Travail:
    id: str
    projet: str
    revision: int
    format: str
    etat: str
    demandeur: str
    nom_fichier: str | None
    octets: int | None
    empreinte: str | None
    message: str
    erreur: str | None
    code: str | None
    cree_le: str
    modifie_le: str
    cout_visible: bool = False

    def vers_dict(self) -> dict:
        return {"id": self.id, "projet": self.projet, "revision": self.revision,
                "format": self.format, "etat": self.etat, "demandeur": self.demandeur,
                "nom_fichier": self.nom_fichier, "octets": self.octets,
                "empreinte": self.empreinte, "message": self.message,
                "erreur": self.erreur, "code": self.code,
                "cree_le": self.cree_le, "modifie_le": self.modifie_le,
                "telechargeable": self.etat == "termine" and bool(self.nom_fichier)}


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def racine(racine_demandee: str | Path | None = None) -> Path:
    """Répertoire des travaux : stockage Kiara, ou `data/gantt-exports`."""
    if racine_demandee:
        return Path(racine_demandee)
    stockage = os.environ.get("PB_STORAGE_DIR")
    if stockage:
        return Path(stockage) / "gantt-exports"
    # Même racine que la base locale : les travaux survivent au redémarrage et ne
    # tombent pas dans le répertoire courant du dépôt.
    maison = os.environ.get("MINIPILOT_HOME") or str(Path.home() / ".minipilot")
    return Path(maison) / "gantt-exports"


def _dossier(travail_id: str, racine_demandee) -> Path:
    if not MOTIF_ID.match(travail_id or ""):
        raise ContratInvalide(f"travail : identifiant {travail_id!r} invalide")
    return racine(racine_demandee) / travail_id


def _lire(dossier: Path) -> dict:
    manifeste = dossier / "manifeste.json"
    if not manifeste.exists():
        raise ContratInvalide(f"travail : {dossier.name} introuvable")
    return json.loads(manifeste.read_text(encoding="utf-8"))


def _ecrire(dossier: Path, donnees: dict) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    temporaire = dossier / "manifeste.json.tmp"
    temporaire.write_text(json.dumps(donnees, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    temporaire.replace(dossier / "manifeste.json")


def _travail(donnees: dict) -> Travail:
    return Travail(
        id=donnees["id"], projet=donnees.get("projet", ""), revision=int(donnees["revision"]),
        format=donnees["format"], etat=donnees["etat"],
        demandeur=donnees.get("demandeur", ""), nom_fichier=donnees.get("nom_fichier"),
        octets=donnees.get("octets"), empreinte=donnees.get("empreinte"),
        message=donnees.get("message", ""), erreur=donnees.get("erreur"),
        code=donnees.get("code"), cree_le=donnees["cree_le"],
        modifie_le=donnees["modifie_le"], cout_visible=bool(donnees.get("cout_visible")))


def _echec(dossier: Path, donnees: dict, code: str, message: str) -> None:
    donnees.update({"etat": "echec", "code": code, "erreur": message,
                    "modifie_le": _iso(_maintenant())})
    _ecrire(dossier, donnees)


def _lignes(instantane: Instantane, *, avec_couts: bool = False) -> list[dict]:
    plan = calculer(instantane)
    dates = plan.intervalles
    montants = couts(plan).par_tache if avec_couts else {}
    lignes = []
    for tache in instantane.taches:
        intervalle = dates.get(tache.cle)
        ligne = {
            "cle": tache.cle, "nom": tache.nom, "type": tache.type,
            "debut": intervalle.debut.isoformat() if intervalle else (tache.debut or None),
            "duree": intervalle.duree if intervalle else tache.duree,
            "avancement": tache.avancement, "responsable": tache.responsable,
            "fin": intervalle.fin_affichee.isoformat() if intervalle else None,
            "parent": tache.parent,
        }
        montant = montants.get(tache.cle)
        if montant is not None:
            ligne["cout"] = str(montant.retenu)
            ligne["cout_saisi"] = str(montant.manuel) if montant.manuel is not None else None
        lignes.append(ligne)
    return lignes


def _produire(donnees: dict) -> tuple[bytes, str, tuple[str, ...]]:
    """Contenu, nom de fichier et messages d'un travail, ou ContratInvalide."""
    instantane = Instantane.depuis_dict(donnees["instantane"])
    if instantane.revision != donnees["revision"]:
        raise ContratInvalide("travail : la révision de l'instantané a changé depuis la mise en file")
    selection = projection.selection(donnees.get("selection"))
    cout_visible = bool(donnees.get("cout_visible"))
    lignes = _lignes(instantane, avec_couts=cout_visible and
                     not {"cout", "cout_saisi"}.isdisjoint(selection.colonnes))
    rapport = projection.projeter(instantane.revision, lignes, selection, can_view_costs=cout_visible)
    format_ = donnees["format"]
    titre = rapport.titre
    base = re.sub(r"[^0-9A-Za-z_-]+", "-", titre or "planning").strip("-") or "planning"
    messages: list[str] = []
    if format_ == "csv":
        profil = csv_exchange.ProfilCsv(**donnees.get("options_csv", {}))
        texte, rapport_csv = csv_exchange.ecrire([ligne.valeurs for ligne in rapport.lignes],
                                                profil)
        messages.extend(rapport_csv)
        contenu = texte.encode("utf-8")
    elif format_ == "xlsx":
        colonnes = tuple(donnees.get("colonnes") or COLONNES)
        blob, rapport_xlsx = spreadsheet.ecrire([ligne.valeurs for ligne in rapport.lignes],
                                                colonnes)
        messages.extend(rapport_xlsx)
        contenu = blob
    elif format_ == "mspdi":
        ecriture = mspdi.ecrire(instantane.taches, instantane.projet.nom)
        messages.extend(ecriture.rapport)
        contenu = ecriture.contenu.encode("utf-8")
    elif format_ in ("png", "jpeg"):
        profil_image = images.profil({"format": format_,
                                      **dict(donnees.get("options_image") or {})})
        resultat = images.generer(rapport, profil_image)
        messages.extend(resultat.avertissements)
        contenu = resultat.feuilles[0].contenu
        if len(resultat.feuilles) > 1:
            messages.append(f"{len(resultat.feuilles)} pages : seule la première est servie par "
                            "le travail, demandez une archive d'impression pour les autres")
    elif format_ == "html":
        document = html.generer(rapport, html.options(donnees.get("options_html")),
                                ressources=instantane.ressources,
                                calendrier=instantane.calendrier)
        messages.extend(document.avertissements)
        contenu = document.contenu.encode("utf-8")
    elif format_ == "pdf":
        document = pdf.generer(rapport, pdf.options(donnees.get("options_pdf")),
                               ressources=instantane.ressources,
                               calendrier=instantane.calendrier)
        messages.extend(document.avertissements)
        contenu = document.contenu
    else:
        raise ContratInvalide(f"travail : format {format_!r} inconnu, "
                              f"attendu {', '.join(FORMATS)}")
    if len(contenu) > FICHIER_MAX:
        raise ContratInvalide(
            f"travail : fichier de {len(contenu)} octets au-delà de la limite "
            f"{FICHIER_MAX} ; réduisez la période ou le nombre de colonnes")
    nom = f"{base}-r{rapport.revision}.{EXTENSIONS[format_]}"
    return contenu, nom, tuple(messages)


def _realiser(dossier: Path, donnees: dict) -> dict:
    donnees.update({"etat": "en_cours", "modifie_le": _iso(_maintenant()), "erreur": None,
                    "code": None})
    _ecrire(dossier, donnees)
    try:
        contenu, nom, messages = _produire(donnees)
    except ContratInvalide as erreur:
        _echec(dossier, donnees, "contrat", str(erreur))
        return donnees
    except Exception as erreur:  # noqa: BLE001 - l'erreur est consignée, pas avalée
        _echec(dossier, donnees, "generation",
               f"travail : génération {donnees['format']} impossible ({type(erreur).__name__})")
        return donnees
    (dossier / nom).write_bytes(contenu)
    donnees.update({"etat": "termine", "nom_fichier": nom, "octets": len(contenu),
                    "empreinte": hashlib.sha256(contenu).hexdigest(),
                    "message": donnees.get("message") or " · ".join(messages) or "export prêt",
                    "messages": list(messages), "modifie_le": _iso(_maintenant())})
    _ecrire(dossier, donnees)
    return donnees


def enfiler(instantane: Instantane, format_: str, *, projet: str = "", demandeur: str = "",
            selection=None, cout_visible: bool = False, options: dict | None = None,
            differer: bool = False, racine_demandee=None) -> Travail:
    """Met un export en file, puis l'exécute sauf demande de différer."""
    if not isinstance(instantane, Instantane):
        raise ContratInvalide("travail : instantané du contrat attendu")
    if format_ not in FORMATS:
        raise ContratInvalide(f"travail : format {format_!r} inconnu, "
                              f"attendu {', '.join(FORMATS)}")
    charge = json.dumps(instantane.vers_dict(), ensure_ascii=False)
    if len(charge.encode("utf-8")) > INSTANTANE_MAX:
        raise ContratInvalide(f"travail : instantané au-delà de {INSTANTANE_MAX} octets")
    identifiant = uuid.uuid4().hex[:12]
    dossier = _dossier(identifiant, racine_demandee)
    options = dict(options or {})
    donnees = {
        "id": identifiant, "projet": projet, "demandeur": demandeur,
        "revision": instantane.revision, "format": format_,
        "selection": projection.selection(selection).vers_dict()
        if selection is not None else projection.selection(None).vers_dict(),
        "cout_visible": bool(cout_visible), "etat": "en_attente",
        "instantane": instantane.vers_dict(), "message": "en file",
        "cree_le": _iso(_maintenant()), "modifie_le": _iso(_maintenant()),
        "options_csv": options.get("csv") or {}, "colonnes": options.get("colonnes"),
        "options_image": options.get("image") or {}, "options_html": options.get("html"),
        "options_pdf": options.get("pdf"),
    }
    _ecrire(dossier, donnees)
    if differer:
        return _travail(donnees)
    return _travail(_realiser(dossier, donnees))


def suivre(travail_id: str, racine_demandee=None) -> Travail:
    return _travail(_lire(_dossier(travail_id, racine_demandee)))


def lister(racine_demandee=None, limite: int = 50) -> tuple[Travail, ...]:
    base = racine(racine_demandee)
    if not base.exists():
        return ()
    travaux = []
    for dossier in sorted(base.iterdir(), key=lambda valeur: valeur.name):
        if not dossier.is_dir():
            continue
        try:
            travaux.append(_travail(_lire(dossier)))
        except (ContratInvalide, KeyError, ValueError):
            continue
    travaux.sort(key=lambda valeur: valeur.cree_le, reverse=True)
    return tuple(travaux[:max(1, limite)])


def executer(travail_id: str, racine_demandee=None) -> Travail:
    """Exécute un travail en attente ; un travail déjà fait n'est pas refait."""
    dossier = _dossier(travail_id, racine_demandee)
    donnees = _lire(dossier)
    if donnees["etat"] != "en_attente":
        raise ContratInvalide(
            f"travail : {travail_id} est {donnees['etat']}, seul un travail en attente s'exécute")
    return _travail(_realiser(dossier, donnees))


def annuler(travail_id: str, racine_demandee=None) -> Travail:
    dossier = _dossier(travail_id, racine_demandee)
    donnees = _lire(dossier)
    if donnees["etat"] != "en_attente":
        raise ContratInvalide(
            f"travail : {travail_id} est {donnees['etat']}, il n'y a plus rien à annuler")
    donnees.update({"etat": "annule", "message": "annulé avant exécution",
                    "modifie_le": _iso(_maintenant())})
    _ecrire(dossier, donnees)
    return _travail(donnees)


def reprendre(travail_id: str, racine_demandee=None) -> Travail:
    """Rejoue un travail échoué, annulé ou resté en cours, depuis son instantané."""
    dossier = _dossier(travail_id, racine_demandee)
    donnees = _lire(dossier)
    if donnees["etat"] not in ("echec", "annule", "en_cours"):
        raise ContratInvalide(
            f"travail : {travail_id} est {donnees['etat']}, seule une reprise en échec, "
            "annulée ou interrompue est possible")
    donnees.update({"etat": "en_attente", "message": "reprise", "erreur": None, "code": None,
                    "modifie_le": _iso(_maintenant())})
    _ecrire(dossier, donnees)
    return _travail(_realiser(dossier, donnees))


def telecharger(travail_id: str, racine_demandee=None) -> tuple[bytes, str, str]:
    """Contenu, nom et type d'un travail terminé, tant qu'il n'a pas expiré."""
    dossier = _dossier(travail_id, racine_demandee)
    donnees = _lire(dossier)
    if donnees["etat"] == "expire":
        raise ContratInvalide(f"travail : {travail_id} a expiré, relancez l'export")
    if donnees["etat"] != "termine":
        raise ContratInvalide(f"travail : {travail_id} est {donnees['etat']}, "
                              "aucun fichier à télécharger")
    if _expire(donnees):
        purger(racine_demandee)
        raise ContratInvalide(f"travail : {travail_id} a expiré, relancez l'export")
    chemin = dossier / donnees["nom_fichier"]
    if not chemin.exists():
        raise ContratInvalide(f"travail : fichier de {travail_id} absent du stockage")
    return chemin.read_bytes(), donnees["nom_fichier"], FORMATS[donnees["format"]]


def _expire(donnees: dict, maintenant: datetime | None = None) -> bool:
    reference = maintenant or _maintenant()
    try:
        fin = datetime.strptime(donnees["modifie_le"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except (KeyError, ValueError):
        return False
    return reference - fin > timedelta(seconds=DUREE_VIE)


def purger(racine_demandee=None, maintenant: datetime | None = None,
           duree_vie: int = DUREE_VIE) -> tuple[str, ...]:
    """Expire les fichiers trop vieux, solde les travaux interrompus, borne le nombre."""
    base = racine(racine_demandee)
    if not base.exists():
        return ()
    reference = maintenant or _maintenant()
    expires: list[str] = []
    restants = []
    for dossier in sorted(base.iterdir()):
        if not dossier.is_dir():
            continue
        try:
            donnees = _lire(dossier)
        except (ContratInvalide, KeyError, ValueError):
            shutil.rmtree(dossier, ignore_errors=True)
            continue
        try:
            fin = datetime.strptime(donnees["modifie_le"], "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc)
        except (KeyError, ValueError):
            fin = reference
        if donnees["etat"] == "en_cours" and reference - fin > timedelta(seconds=duree_vie):
            donnees.update({"etat": "echec", "code": "interrompu",
                            "erreur": "travail interrompu : reprise possible",
                            "modifie_le": _iso(reference)})
            _ecrire(dossier, donnees)
            restants.append(donnees)
            continue
        if donnees["etat"] == "termine" and reference - fin > timedelta(seconds=duree_vie):
            fichier = dossier / (donnees.get("nom_fichier") or "")
            if donnees.get("nom_fichier") and fichier.exists():
                fichier.unlink()
            donnees.update({"etat": "expire", "message": "fichier expiré",
                            "modifie_le": _iso(reference), "nom_fichier": None})
            _ecrire(dossier, donnees)
            expires.append(donnees["id"])
            continue
        restants.append(donnees)
    if len(restants) > TRAVAUX_MAX:
        for donnees in sorted(restants, key=lambda valeur: (valeur["cree_le"],
                                                             valeur["id"]))[
                :len(restants) - TRAVAUX_MAX]:
            shutil.rmtree(base / donnees["id"], ignore_errors=True)
            expires.append(donnees["id"])
    return tuple(expires)


def journal(travail_id: str, racine_demandee=None) -> dict:
    """Détail complet d'un travail, messages compris, pour l'automatisation."""
    donnees = _lire(_dossier(travail_id, racine_demandee))
    return {"id": donnees["id"], "etat": donnees["etat"], "revision": donnees["revision"],
            "format": donnees["format"], "nom_fichier": donnees.get("nom_fichier"),
            "empreinte": donnees.get("empreinte"), "octets": donnees.get("octets"),
            "erreur": donnees.get("erreur"), "code": donnees.get("code"),
            "messages": list(donnees.get("messages") or []),
            "selection": donnees.get("selection"), "cree_le": donnees["cree_le"],
            "modifie_le": donnees["modifie_le"]}
