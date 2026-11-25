"""Colonnes calculées d'un planning (GAN-F06).

La grammaire est volontairement étroite : des nombres, des champs documentés, les
quatre opérations, des parenthèses et six fonctions. Rien d'autre n'est évalué,
aucune chaîne n'est interprétée comme du code, et aucune requête n'est construite.
Une expression importée qui sort de cette grammaire produit un diagnostic
explicite au lieu d'être ignorée.

Les champs disponibles sont ceux de la projection en lecture seule : `jours`,
`duree`, `avancement`, `charge`, `cout`, `cout_saisi`, plus les propriétés
personnalisées sous la forme `prop.<clé>`. Un champ inconnu est refusé à la
compilation, avant tout calcul.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .domain import ContratInvalide

LONGUEUR_MAX = 500
NOEUDS_MAX = 200
APPROFONDISSEMENT_MAX = 32

CHAMPS = ("jours", "duree", "avancement", "charge", "cout", "cout_saisi")
FONCTIONS = {
    "min": 2,
    "max": 2,
    "abs": 1,
    "round": 2,
    "plafond": 1,
    "si": 3,
}

MOTIF_NOMBRE = re.compile(r"\d+(?:[.,]\d+)?")
MOTIF_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)?")


@dataclass(frozen=True)
class Jeton:
    genre: str
    valeur: str


def jetons(expression: str) -> tuple[Jeton, ...]:
    if not isinstance(expression, str) or not expression.strip():
        raise ContratInvalide("formule : expression vide")
    if len(expression) > LONGUEUR_MAX:
        raise ContratInvalide(f"formule : plus de {LONGUEUR_MAX} caractères")
    sortie = []
    position = 0
    while position < len(expression):
        caractere = expression[position]
        if caractere.isspace():
            position += 1
            continue
        if caractere in "+-*/(),":
            sortie.append(Jeton(caractere, caractere))
            position += 1
            continue
        nombre = MOTIF_NOMBRE.match(expression, position)
        if nombre:
            sortie.append(Jeton("nombre", nombre.group(0).replace(",", ".")))
            position = nombre.end()
            continue
        identifiant = MOTIF_IDENT.match(expression, position)
        if identifiant:
            sortie.append(Jeton("ident", identifiant.group(0)))
            position = identifiant.end()
            continue
        raise ContratInvalide(
            f"formule : caractère {caractere!r} refusé à la position {position + 1}")
    return tuple(sortie)


class _Analyseur:
    def __init__(self, liste: tuple[Jeton, ...]):
        self.jetons = liste
        self.rang = 0
        self.noeuds = 0

    def pic(self) -> Jeton | None:
        return self.jetons[self.rang] if self.rang < len(self.jetons) else None

    def attendu(self, genre: str) -> Jeton:
        jeton = self.pic()
        if jeton is None or jeton.genre != genre:
            trouve = "fin de formule" if jeton is None else repr(jeton.valeur)
            raise ContratInvalide(f"formule : {genre!r} attendu, {trouve} trouvé")
        self.rang += 1
        return jeton

    def compte(self) -> None:
        self.noeuds += 1
        if self.noeuds > NOEUDS_MAX:
            raise ContratInvalide(f"formule : plus de {NOEUDS_MAX} éléments")

    def expression(self) -> tuple:
        self.compte()
        gauche = self.terme()
        while self.pic() and self.pic().genre in "+-":
            operateur = self.pic().genre
            self.rang += 1
            gauche = ("op", operateur, gauche, self.terme())
        return gauche

    def terme(self) -> tuple:
        self.compte()
        gauche = self.facteur()
        while self.pic() and self.pic().genre in "*/":
            operateur = self.pic().genre
            self.rang += 1
            gauche = ("op", operateur, gauche, self.facteur())
        return gauche

    def facteur(self) -> tuple:
        self.compte()
        jeton = self.pic()
        if jeton is None:
            raise ContratInvalide("formule : expression incomplète")
        if jeton.genre == "-":
            self.rang += 1
            return ("neg", self.facteur())
        if jeton.genre == "nombre":
            self.rang += 1
            return ("nombre", float(jeton.valeur))
        if jeton.genre == "(":
            self.rang += 1
            interieur = self.expression()
            self.attendu(")")
            return interieur
        if jeton.genre == "ident":
            self.rang += 1
            nom = jeton.valeur
            if self.pic() and self.pic().genre == "(":
                return self.appel(nom)
            return self.champ(nom)
        raise ContratInvalide(f"formule : {jeton.valeur!r} inattendu")

    def champ(self, nom: str) -> tuple:
        if nom in CHAMPS:
            return ("champ", nom)
        if nom.startswith("prop.") and len(nom) > 5:
            return ("champ", nom)
        if nom.startswith("col.") and len(nom) > 4:
            return ("champ", nom)
        raise ContratInvalide(f"formule : champ {nom!r} inconnu")

    def appel(self, nom: str) -> tuple:
        if nom not in FONCTIONS:
            raise ContratInvalide(f"formule : fonction {nom!r} inconnue")
        self.attendu("(")
        arguments = [self.expression()]
        while self.pic() and self.pic().genre == ",":
            self.rang += 1
            arguments.append(self.expression())
        self.attendu(")")
        attendus = FONCTIONS[nom]
        if len(arguments) != attendus:
            raise ContratInvalide(
                f"formule : {nom} attend {attendus} argument(s), {len(arguments)} reçu(s)")
        return ("appel", nom, tuple(arguments))


def compiler(expression: str) -> tuple:
    """Arbre d'une expression, ou refus explicite avant tout calcul."""
    analyseur = _Analyseur(jetons(expression))
    arbre = analyseur.expression()
    if analyseur.pic() is not None:
        raise ContratInvalide(
            f"formule : {analyseur.pic().valeur!r} en trop à la position {analyseur.rang + 1}")
    return arbre


def champs(arbre) -> set[str]:
    """Champs lus par une expression compilée."""
    genre = arbre[0]
    if genre == "champ":
        return {arbre[1]}
    if genre == "nombre":
        return set()
    if genre == "neg":
        return champs(arbre[1])
    if genre == "op":
        return champs(arbre[2]) | champs(arbre[3])
    if genre == "appel":
        sortie: set[str] = set()
        for argument in arbre[2]:
            sortie |= champs(argument)
        return sortie
    raise ContratInvalide(f"formule : nœud {genre!r} inconnu")


def _nombre(valeur) -> float | None:
    if isinstance(valeur, bool):
        return None
    if isinstance(valeur, (int, float)):
        return float(valeur)
    if isinstance(valeur, str) and valeur.strip():
        try:
            return float(valeur.replace(",", "."))
        except ValueError:
            return None
    return None


def evaluer(arbre, contexte: dict):
    """Valeur de l'expression, ou `None` si une donnée manque ou n'est pas un nombre."""
    genre = arbre[0]
    if genre == "nombre":
        return arbre[1]
    if genre == "champ":
        return _nombre(contexte.get(arbre[1]))
    if genre == "neg":
        valeur = evaluer(arbre[1], contexte)
        return None if valeur is None else -valeur
    if genre == "op":
        gauche = evaluer(arbre[2], contexte)
        droite = evaluer(arbre[3], contexte)
        if gauche is None or droite is None:
            return None
        if arbre[1] == "+":
            return gauche + droite
        if arbre[1] == "-":
            return gauche - droite
        if arbre[1] == "*":
            return gauche * droite
        if droite == 0:
            raise ContratInvalide("formule : division par zéro")
        return gauche / droite
    if genre == "appel":
        nom = arbre[1]
        valeurs = [evaluer(argument, contexte) for argument in arbre[2]]
        if nom == "si":
            condition, vrai, faux = valeurs
            if condition is None:
                return None
            return vrai if condition else faux
        if any(valeur is None for valeur in valeurs):
            return None
        if nom == "min":
            return min(valeurs)
        if nom == "max":
            return max(valeurs)
        if nom == "abs":
            return abs(valeurs[0])
        if nom == "plafond":
            return float(math.ceil(valeurs[0]))
        if nom == "round":
            decimales = int(valeurs[1])
            if decimales < 0 or decimales > 6:
                raise ContratInvalide("formule : round attend 0 à 6 décimales")
            return round(valeurs[0], decimales)
        raise ContratInvalide(f"formule : fonction {nom!r} inconnue")
    raise ContratInvalide(f"formule : nœud {genre!r} inconnu")


@dataclass(frozen=True)
class ColonneCalculee:
    cle: str
    expression: str

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "expression": self.expression}


def ordonner(references: dict[str, set[str]]) -> tuple[str, ...]:
    """Ordre de calcul, ou cycle nommé quand des colonnes se dépendent en rond."""
    restantes = dict(references)
    ordre: list[str] = []
    while restantes:
        pretes = [cle for cle, deps in restantes.items()
                  if not (deps & set(restantes)) - {cle}]
        if not pretes:
            cycle = sorted(restantes)
            raise ContratInvalide(f"formule : cycle entre colonnes {cycle}")
        for cle in sorted(pretes):
            ordre.append(cle)
            restantes.pop(cle)
    return tuple(ordre)


def evaluer_colonnes(colonnes, lignes, references=None):
    """Évalue des colonnes calculées sur des lignes, dans l'ordre des dépendances."""
    references = references or {}
    arbres = {}
    for colonne in colonnes:
        arbre = compiler(colonne.expression)
        arbres[colonne.cle] = arbre
        if f"col.{colonne.cle}" in champs(arbre):
            raise ContratInvalide(f"formule {colonne.cle} : la colonne se lit elle-même")
    for cle, arbre in arbres.items():
        inconnues = sorted(valeur for valeur in champs(arbre)
                           if valeur.startswith("col.") and valeur[4:] not in arbres)
        if inconnues:
            raise ContratInvalide(f"formule {cle} : colonnes inconnues {inconnues}")
    ordre = ordonner({cle: {valeur[4:] for valeur in champs(arbre)
                            if valeur.startswith("col.")}
                      for cle, arbre in arbres.items()})
    sortie = []
    for ligne in lignes:
        contexte = dict(ligne)
        for cle in ordre:
            contexte[f"col.{cle}"] = evaluer(arbres[cle], contexte)
        sortie.append(contexte)
    return sortie, ordre
