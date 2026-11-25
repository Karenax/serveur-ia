"""Colonnes et propriétés personnalisées d'un planning (GAN-F05).

La configuration décrit des propriétés typées, leur libellé affiché, leur ordre,
leur visibilité et leur archivage. La **clé** est l'identité d'échange : elle ne
change jamais, même quand le libellé est renommé, pour que les conversions
d'import et d'export ne dépendent pas du nom affiché.

Rien n'est deviné : une valeur est convertie selon le type déclaré, une valeur
absente prend le défaut de la propriété, et une configuration incohérente est
refusée au lieu d'être réparée en silence. Une propriété archivée reste lisible
dans les données déjà saisies ; elle n'est plus proposée à la saisie.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from .domain import ContratInvalide

TYPES = ("texte", "nombre", "date", "booleen")

LONGUEUR_CLE = 64
LONGUEUR_TEXTE = 500


@dataclass(frozen=True)
class Propriete:
    cle: str
    nom: str
    type: str = "texte"
    defaut: str | None = None
    ordre: int = 0
    visible: bool = True
    archive: bool = False

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "nom": self.nom, "type": self.type,
                "defaut": self.defaut, "ordre": self.ordre,
                "visible": self.visible, "archive": self.archive}


@dataclass(frozen=True)
class Configuration:
    proprietes: tuple[Propriete, ...] = ()

    def vers_dict(self) -> dict:
        return {"proprietes": [valeur.vers_dict()
                               for valeur in sorted(self.proprietes, key=lambda item: item.ordre)]}

    def par_cle(self, cle: str) -> Propriete | None:
        return next((valeur for valeur in self.proprietes if valeur.cle == cle), None)

    def actives(self) -> tuple[Propriete, ...]:
        return tuple(sorted((valeur for valeur in self.proprietes if not valeur.archive),
                            key=lambda item: item.ordre))

    def visibles(self) -> tuple[Propriete, ...]:
        return tuple(valeur for valeur in self.actives() if valeur.visible)


def _cle(valeur) -> str:
    if not isinstance(valeur, str) or not valeur.strip():
        raise ContratInvalide("propriété : clé obligatoire")
    cle = valeur.strip()
    if len(cle) > LONGUEUR_CLE:
        raise ContratInvalide(f"propriété {cle} : clé trop longue")
    if not all(caractere.isalnum() or caractere in "-_" for caractere in cle):
        raise ContratInvalide(f"propriété {cle} : clé limitée aux lettres, chiffres, - et _")
    return cle


def _type(valeur) -> str:
    if valeur not in TYPES:
        raise ContratInvalide(f"propriété : type {valeur!r} inconnu, attendu {', '.join(TYPES)}")
    return valeur


def _nom(valeur) -> str:
    if not isinstance(valeur, str) or not valeur.strip():
        raise ContratInvalide("propriété : nom affiché obligatoire")
    return valeur.strip()


def normaliser(valeur) -> str:
    """Valeur canonique d'un texte : espaces de bord retirés, longueur bornée."""
    texte = " ".join(str(valeur).split())
    if len(texte) > LONGUEUR_TEXTE:
        raise ContratInvalide(f"valeur : plus de {LONGUEUR_TEXTE} caractères")
    return texte


def valider(propriete: Propriete, valeur) -> str:
    """Convertit une valeur selon le type déclaré, ou refuse en nommant la propriété."""
    if valeur is None:
        if propriete.defaut is not None:
            return valider(propriete, propriete.defaut)
        raise ContratInvalide(f"propriété {propriete.cle} : valeur obligatoire")
    if isinstance(valeur, bool):
        brut = "true" if valeur else "false"
    else:
        brut = normaliser(valeur)
    if propriete.type == "texte":
        return brut
    if propriete.type == "nombre":
        essai = (brut.replace("\u202f", "").replace("\u00a0", "")
                 .replace(" ", "").replace(",", "."))
        try:
            nombre = float(essai)
        except ValueError as erreur:
            raise ContratInvalide(
                f"propriété {propriete.cle} : {brut!r} n'est pas un nombre") from erreur
        return repr(round(nombre, 6))
    if propriete.type == "date":
        try:
            return date.fromisoformat(brut).isoformat()
        except ValueError as erreur:
            raise ContratInvalide(
                f"propriété {propriete.cle} : {brut!r} n'est pas une date ISO") from erreur
    if brut.lower() in ("true", "vrai", "1", "oui"):
        return "true"
    if brut.lower() in ("false", "faux", "0", "non"):
        return "false"
    raise ContratInvalide(f"propriété {propriete.cle} : {brut!r} n'est pas un booléen")


def lire(donnees, existante: Configuration | None = None) -> Configuration:
    """Configuration depuis un dictionnaire, en gardant les clés déjà connues."""
    if donnees is None:
        return Configuration()
    if isinstance(donnees, Configuration):
        return donnees
    if not isinstance(donnees, dict):
        raise ContratInvalide("configuration : dictionnaire attendu")
    brut = donnees.get("proprietes", ())
    if not isinstance(brut, (list, tuple)):
        raise ContratInvalide("configuration : liste de propriétés attendue")
    vues: dict[str, Propriete] = {}
    for item in brut:
        if not isinstance(item, dict):
            raise ContratInvalide("configuration : propriété attendue sous forme de dictionnaire")
        cle = _cle(item.get("cle"))
        if cle in vues:
            raise ContratInvalide(f"propriété {cle} : clé en double")
        ancienne = existante.par_cle(cle) if existante else None
        defaut = item.get("defaut")
        vues[cle] = Propriete(
            cle=cle,
            nom=_nom(item.get("nom", cle)),
            type=_type(item.get("type", ancienne.type if ancienne else "texte")),
            defaut=None if defaut is None else normaliser(defaut),
            ordre=int(item.get("ordre", len(vues))),
            visible=bool(item.get("visible", True)),
            archive=bool(item.get("archive", False)),
        )
    configuration = Configuration(tuple(vues.values()))
    for valeur in configuration.proprietes:
        if valeur.defaut is not None:
            valider(replace(valeur, defaut=None), valeur.defaut)
    return configuration


def renommer(configuration: Configuration, cle: str, nom: str) -> Configuration:
    """Renomme le libellé ; la clé d'échange ne bouge pas."""
    propriete = configuration.par_cle(cle)
    if propriete is None:
        raise ContratInvalide(f"propriété {cle} : inconnue")
    return Configuration(tuple(replace(valeur, nom=_nom(nom)) if valeur.cle == cle else valeur
                               for valeur in configuration.proprietes))


def archiver(configuration: Configuration, cle: str, archive: bool = True) -> Configuration:
    if configuration.par_cle(cle) is None:
        raise ContratInvalide(f"propriété {cle} : inconnue")
    return Configuration(tuple(replace(valeur, archive=archive) if valeur.cle == cle else valeur
                               for valeur in configuration.proprietes))


def ordonner(configuration: Configuration, ordres: dict[str, int]) -> Configuration:
    """Ordonne les propriétés nommées ; les autres gardent leur rang."""
    inconnues = sorted(set(ordres) - {valeur.cle for valeur in configuration.proprietes})
    if inconnues:
        raise ContratInvalide(f"ordre : propriétés inconnues {inconnues}")
    return Configuration(tuple(replace(valeur, ordre=int(ordres.get(valeur.cle, valeur.ordre)))
                               for valeur in configuration.proprietes))


def valeurs(configuration: Configuration, donnees) -> dict[str, str]:
    """Valeurs validées d'une tâche ou d'une ressource, défauts compris."""
    if donnees is None:
        donnees = {}
    if not isinstance(donnees, dict):
        raise ContratInvalide("valeurs : dictionnaire attendu")
    inconnues = sorted(set(donnees) - {valeur.cle for valeur in configuration.proprietes})
    if inconnues:
        raise ContratInvalide(f"valeurs : propriétés inconnues {inconnues}")
    sortie: dict[str, str] = {}
    for propriete in configuration.proprietes:
        if propriete.cle in donnees:
            sortie[propriete.cle] = valider(propriete, donnees[propriete.cle])
        elif propriete.defaut is not None:
            sortie[propriete.cle] = valider(propriete, None)
    return sortie


def conversion_export(configuration: Configuration) -> dict[str, str]:
    """Correspondance clé → libellé d'échange, indépendante du renommage."""
    return {valeur.cle: valeur.nom for valeur in configuration.proprietes}
