"""Fichiers distants : WebDAV et parcours de partage (GAN-G11).

Le parcours de la référence est un dossier WebDAV : on lit la liste, on
télécharge, on publie avec l'`ETag` observé, et un conflit se voit. Ce module
garde ces décisions hors du réseau : il parle à un `Transport`, que la vraie
implémentation HTTP remplit et qu'un faux serveur remplit en recette.

Quatre règles :

* une publication porte l'`ETag` lu ; si le fichier a changé entre-temps, le
  serveur répond `412` et Kiara ne remplace rien (`ConflitDistant`) ;
* un fichier verrouillé (`423`) ou une session expirée (`401`) portent un code
  nommé, pour que l'écran propose de se reconnecter au lieu d'afficher une erreur
  système ;
* un échange direct avec GanttProject Cloud n'est pas revendiqué : la matrice
  distingue le parcours fichier, équivalent, de l'interopérabilité directe
  vérifiée, qui reste vide ;
* AUCUNE donnée d'authentification n'est conservée ici : le transport reçoit des
  en-têtes déjà construits par les dispositifs Kiara existants.
"""
from __future__ import annotations

import hashlib
import urllib.error
from urllib.parse import urljoin
import urllib.request
from xml.etree.ElementTree import ParseError
from dataclasses import dataclass, field
from typing import Protocol

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException

from ..domain import ContratInvalide

LIMITE_REPONSE_WEBDAV = 8 * 1024 * 1024
LIMITE_LISTE_WEBDAV = 4096

ENTETES_WEBDAV = ("ETag", "Content-Length", "Content-Type", "Last-Modified", "Lock-Token")


class RefusDistant(ContratInvalide):
    """Refus distant nommé : l'écran s'appuie sur `code`, jamais sur le texte."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ConflitDistant(RefusDistant):
    """Le fichier distant a changé depuis la lecture : rien n'est remplacé."""


@dataclass(frozen=True)
class FichierDistant:
    nom: str
    url: str
    etag: str | None
    taille: int | None
    modifie_le: str | None

    def vers_dict(self) -> dict:
        return {"nom": self.nom, "url": self.url, "etag": self.etag,
                "taille": self.taille, "modifie_le": self.modifie_le}


@dataclass(frozen=True)
class LectureDistante:
    contenu: bytes
    etag: str | None
    url: str

    @property
    def empreinte(self) -> str:
        return hashlib.sha256(self.contenu).hexdigest()

    @property
    def octets(self) -> int:
        return len(self.contenu)


@dataclass(frozen=True)
class Publication:
    url: str
    etag: str | None
    octets: int
    ecrase: bool
    avertissements: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"url": self.url, "etag": self.etag, "octets": self.octets,
                "ecrase": self.ecrase, "avertissements": list(self.avertissements)}


class Transport(Protocol):
    """Ce que le module demande au réseau : trois appels, pas un de plus."""

    def demander(self, methode: str, url: str, *, contenu: bytes | None = None,
                 entetes: dict | None = None) -> tuple[int, dict, bytes]: ...


def _entete(entetes: dict, nom: str) -> str | None:
    for cle, valeur in entetes.items():
        if cle.lower() == nom.lower():
            return valeur
    return None


def _refus(statut: int, url: str) -> RefusDistant:
    if statut in (401, 403):
        return RefusDistant("session_expiree",
                            f"{url} : la session a expiré, reconnectez-vous.")
    if statut == 404:
        return RefusDistant("absent", f"{url} : le fichier n'existe plus.")
    if statut == 409:
        return RefusDistant("dossier_absent", f"{url} : le dossier de destination n'existe pas.")
    if statut == 412:
        return ConflitDistant("conflit",
                              f"{url} : le fichier a changé depuis sa lecture, rien n'a été remplacé.")
    if statut == 423:
        return RefusDistant("verrouille", f"{url} : le fichier est verrouillé par quelqu'un d'autre.")
    if statut == 507:
        return RefusDistant("quota", f"{url} : le serveur refuse l'écriture, espace insuffisant.")
    return RefusDistant("distant", f"{url} : réponse {statut} du serveur.")


def _noms_propfind(xml: bytes) -> tuple[str, ...]:
    """Chemins d'un `PROPFIND` : lecture volontairement minimale et tolérante."""
    if len(xml) > LIMITE_REPONSE_WEBDAV:
        raise RefusDistant("taille", "La réponse WebDAV dépasse 8 Mio.")
    try:
        racine = fromstring(xml or b"<liste/>", forbid_dtd=True)
    except (DefusedXmlException, ParseError) as erreur:
        raise RefusDistant("reponse_illisible", "Le serveur n’a pas renvoyé une liste WebDAV lisible.") from erreur
    noms = []
    for noeud in racine.iter():
        if noeud.tag.rsplit("}", 1)[-1] != "href" or not (noeud.text or "").strip():
            continue
        chemin = noeud.text.strip()
        if chemin.endswith("/"):
            continue
        if len(noms) >= LIMITE_LISTE_WEBDAV:
            raise RefusDistant("taille", "La liste WebDAV contient trop de fichiers.")
        noms.append(chemin)
    return tuple(noms)


def lister(transport: Transport, dossier: str) -> tuple[FichierDistant, ...]:
    """Contenu d'un dossier WebDAV, dossiers exclus."""
    if not dossier.lower().startswith("https://") and not dossier.lower().startswith("http://"):
        raise ContratInvalide(f"distant : adresse {dossier!r} invalide, http ou https attendu")
    statut, entetes, corps = transport.demander(
        "PROPFIND", dossier, contenu=b'<?xml version="1.0"?><propfind><allprop/></propfind>',
        entetes={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"})
    if statut not in (200, 207):
        raise _refus(statut, dossier)
    fichiers = []
    for chemin in _noms_propfind(corps):
        url = urljoin(dossier.rstrip("/") + "/", chemin)
        fichiers.append(FichierDistant(nom=url.rsplit("/", 1)[-1], url=url, etag=None,
                                       taille=None, modifie_le=None))
    return tuple(sorted(fichiers, key=lambda valeur: valeur.nom))


def lire(transport: Transport, url: str) -> LectureDistante:
    """Contenu d'un fichier distant et son `ETag`, s'il en donne un."""
    statut, entetes, corps = transport.demander("GET", url)
    if statut != 200:
        raise _refus(statut, url)
    return LectureDistante(contenu=corps, etag=_entete(entetes, "ETag"), url=url)


def publier(transport: Transport, url: str, contenu: bytes, *,
            etag_attendu: str | None = None, nouveau: bool = False) -> Publication:
    """Publie un fichier ; un `ETag` attendu protège d'un écrasement aveugle."""
    if not contenu:
        raise ContratInvalide("distant : rien à publier, contenu vide")
    entetes = {"Content-Type": "application/octet-stream"}
    if nouveau:
        entetes["If-None-Match"] = "*"
    elif etag_attendu:
        entetes["If-Match"] = etag_attendu
    statut, entetes_lus, _ = transport.demander("PUT", url, contenu=contenu, entetes=entetes)
    if statut not in (200, 201, 204):
        raise _refus(statut, url)
    avertissements = []
    etag = _entete(entetes_lus, "ETag")
    if not etag:
        avertissements.append("le serveur n'a pas renvoyé d'ETag : la version suivante sera comparée "
                             "à l'empreinte du contenu")
    return Publication(url=url, etag=etag, octets=len(contenu),
                       ecrase=bool(etag_attendu), avertissements=tuple(avertissements))


#: Matrice de parité des parcours de partage. `direct` n'est vrai que lorsqu'un
#: échange a été vérifié sans passer par un fichier ; aucune ligne ne l'est.
PARCOURS = (
    {"service": "WebDAV", "acces": "Dossier monté, lecture et publication",
     "direct": False, "equivalent": True,
     "preuve": "faux serveur WebDAV en recette : liste, lecture, ETag, conflit, verrou"},
    {"service": "GanttProject Cloud", "acces": "Échange de fichier .gan documenté",
     "direct": False, "equivalent": True,
     "preuve": "aucun compte ni serveur joignable : parcours fichier seulement"},
    {"service": "Partage Kiara", "acces": "Révisions, droits et historique du portail",
     "direct": True, "equivalent": True,
     "preuve": "routes d'import, d'export et de simulation déjà livrées (D11, D14, C12)"},
    {"service": "FTP", "acces": "Non couvert",
     "direct": False, "equivalent": False,
     "preuve": "réglages seulement observés en A07, aucun serveur essayé"},
)


def matrice() -> tuple[dict, ...]:
    """Parcours annoncés, avec ce qui est direct et ce qui reste équivalent."""
    return PARCOURS


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class TransportHttp:
    """Transport `urllib` : les en-têtes d'authentification arrivent déjà prêts."""

    def __init__(self, entetes: dict | None = None, delai: float = 15.0):
        self.entetes = dict(entetes or {})
        self.delai = delai
        self.ouvreur = urllib.request.build_opener(_SansRedirection())

    def demander(self, methode: str, url: str, *, contenu: bytes | None = None,
                 entetes: dict | None = None) -> tuple[int, dict, bytes]:
        requete = urllib.request.Request(url, data=contenu, method=methode,
                                         headers={**self.entetes, **(entetes or {})})
        try:
            with self.ouvreur.open(requete, timeout=self.delai) as reponse:
                limite = LIMITE_REPONSE_WEBDAV
                donnees = reponse.read(limite + 1)
                if len(donnees) > limite:
                    raise RefusDistant("taille", "La réponse WebDAV dépasse 8 Mio.")
                return reponse.status, dict(reponse.headers), donnees
        except urllib.error.HTTPError as erreur:
            with erreur:
                return erreur.code, dict(erreur.headers or {}), b""
        except urllib.error.URLError as erreur:
            raise RefusDistant("reseau", f"{url} : serveur injoignable ({erreur.reason})") from erreur
