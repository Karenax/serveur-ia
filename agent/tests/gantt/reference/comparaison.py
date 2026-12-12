"""Comparaison localisee de deux projections de planning.

L'ecart n'est jamais « les fichiers different » : il porte un chemin qui nomme
l'objet et le champ, par exemple taches/9b92327d.../debut ou
liens/c10c3bab...->9b92327d.../type. Une date deplacee produit donc un ecart
qu'on peut lire sans ouvrir les fichiers.

Classes d'ecart :

* date, duree, dependance, allocation, calendrier : le planning change ;
* identite : deux objets ne se correspondent plus, la branche est signalee ;
* champ : un champ descriptif change sans effet sur les dates.
"""
from __future__ import annotations

import json
from pathlib import Path

import projection as projection_module

CLASSES = ("identite", "date", "date_derivee", "duree", "dependance", "allocation",
           "calendrier", "champ")

#: Collections comparees objet par objet, avec les champs qui identifient l'objet.
COLLECTIONS = {
    "taches": ("cle",),
    "liens": ("predecesseur", "successeur"),
    "ressources": ("cle",),
    "affectations": ("tache", "ressource"),
    "absences": ("ressource", "debut"),
}

_CLASSE_PAR_PREFIXE = (
    ("liens", "dependance"),
    ("affectations", "allocation"),
    ("absences", "allocation"),
    ("calendrier", "calendrier"),
    ("taches", "date"),
    ("ressources", "champ"),
)

_FINS_DERIVEES = ("fin_affichee",)
_DATES = ("debut", "date")
_DUREES = ("duree", "decalage", "avancement", "type")


def comparer(gauche: dict, droite: dict, identite: str = "cle",
             tolerance: float = 1e-6) -> list[dict]:
    """Ecarts localises entre deux projections.

    identite vaut "cle" quand les deux cotes viennent de la meme famille de
    fichiers (memes uid), "nom" quand on compare deux applications : les taches
    et les ressources sont alors appariees par nom, et un doublon de nom devient
    un ecart d'identite.
    """
    if identite not in ("cle", "nom"):
        raise ValueError("identite attend 'cle' ou 'nom'")

    if gauche.get("format") != projection_module.FORMAT or \
            droite.get("format") != projection_module.FORMAT:
        return [{
            "chemin": "format",
            "classe": "identite",
            "gauche": gauche.get("format"),
            "droite": droite.get("format"),
            "message": "les deux projections n'ont pas le meme format",
        }]

    gauche = _indexer(gauche, identite)
    droite = _indexer(droite, identite)
    ecarts: list[dict] = []
    # source et origine decrivent la collecte, pas le planning.
    _parcourir(gauche, droite, "", ecarts, tolerance)
    return sorted(ecarts, key=lambda e: (e["chemin"], e["classe"]))


def _indexer(projet: dict, identite: str) -> dict:
    indexe = {
        "format": projet.get("format"),
        "calendrier": projet.get("calendrier") or {},
        "avertissements": projet.get("avertissements") or [],
    }
    contenus = {collection: list(projet.get(collection) or []) for collection in COLLECTIONS}
    if identite == "nom":
        contenus = _relier_par_nom(contenus)

    for collection, champs in COLLECTIONS.items():
        objets: dict[str, dict] = {}
        for objet in contenus[collection]:
            cle = _cle_objet(objet, champs, identite)
            if cle in objets:
                objets[f"{cle}#doublon"] = objet
            else:
                objets[cle] = objet
        indexe[collection] = objets
    return indexe


def _relier_par_nom(contenus: dict) -> dict:
    """Reetiquette les references par nom, pour comparer deux applications.

    Un fichier .gan identifie ses taches par uid, Kiara par ses propres UUID :
    comparer les deux suppose de passer par le nom. Les liens, affectations et
    absences suivent le meme renommage, sinon ils paraiteraient tous absents.
    """
    noms_taches = {t.get("cle"): (t.get("nom") or t.get("cle"))
                   for t in contenus["taches"]}
    noms_ressources = {r.get("cle"): (r.get("nom") or r.get("cle"))
                       for r in contenus["ressources"]}

    def renommer(objet: dict, champ: str, table: dict) -> dict:
        copie = dict(objet)
        copie[champ] = table.get(objet.get(champ), objet.get(champ))
        return copie

    return {
        "taches": [renommer(t, "cle", noms_taches) for t in contenus["taches"]],
        "liens": [renommer(renommer(lien, "predecesseur", noms_taches),
                           "successeur", noms_taches) for lien in contenus["liens"]],
        "ressources": [renommer(r, "cle", noms_ressources) for r in contenus["ressources"]],
        "affectations": [renommer(renommer(a, "tache", noms_taches),
                                  "ressource", noms_ressources)
                         for a in contenus["affectations"]],
        "absences": [renommer(a, "ressource", noms_ressources)
                     for a in contenus["absences"]],
    }


def _cle_objet(objet: dict, champs: tuple, identite: str) -> str:
    if identite == "nom" and "nom" in objet:
        nom = (objet.get("nom") or "").strip()
        if nom:
            return nom
    return "->".join(str(objet.get(champ)) for champ in champs)


def _parcourir(gauche, droite, chemin: str, ecarts: list, tolerance: float) -> None:
    if isinstance(gauche, dict) and isinstance(droite, dict):
        for cle in sorted(set(gauche) | set(droite)):
            sous_chemin = f"{chemin}/{cle}" if chemin else cle
            classe = "identite" if chemin in COLLECTIONS else "champ"
            if cle not in gauche:
                ecarts.append(_ecart(sous_chemin, classe, None, droite[cle],
                                     "absent de la projection de gauche"))
            elif cle not in droite:
                ecarts.append(_ecart(sous_chemin, classe, gauche[cle], None,
                                     "absent de la projection de droite"))
            else:
                _parcourir(gauche[cle], droite[cle], sous_chemin, ecarts, tolerance)
        return

    if isinstance(gauche, list) and isinstance(droite, list):
        for rang in range(max(len(gauche), len(droite))):
            sous_chemin = f"{chemin}[{rang}]"
            valeur_gauche = gauche[rang] if rang < len(gauche) else None
            valeur_droite = droite[rang] if rang < len(droite) else None
            _parcourir(valeur_gauche, valeur_droite, sous_chemin, ecarts, tolerance)
        return

    if _egal(gauche, droite, tolerance):
        return
    ecarts.append(_ecart(chemin, _classe(chemin), gauche, droite, None))


def _egal(gauche, droite, tolerance: float) -> bool:
    if isinstance(gauche, bool) or isinstance(droite, bool):
        return type(gauche) is type(droite) and gauche == droite
    if isinstance(gauche, (int, float)) and isinstance(droite, (int, float)):
        return abs(float(gauche) - float(droite)) <= tolerance
    return gauche == droite


def _classe(chemin: str) -> str:
    morceaux = chemin.split("/")
    tete = morceaux[0]
    champ = morceaux[-1]
    if tete == "calendrier":
        return "calendrier"
    if tete == "liens":
        return "dependance"
    if tete in ("affectations", "absences"):
        return "allocation"
    if tete == "taches":
        if champ in _FINS_DERIVEES:
            return "date_derivee"
        if champ in _DUREES:
            return "duree"
        if champ in _DATES or champ == "contrainte":
            return "date"
        return "champ"
    return "champ"


def _ecart(chemin: str, classe: str, gauche, droite, message) -> dict:
    ecart = {"chemin": chemin, "classe": classe, "gauche": gauche, "droite": droite}
    if message:
        ecart["message"] = message
    return ecart


def rapport(ecarts: list, limite: int = 50) -> str:
    """Rapport lisible : une ligne par ecart, la valeur de chaque cote."""
    if not ecarts:
        return "Aucun ecart : les deux projections decrivent le meme planning.\n"
    lignes = [f"{len(ecarts)} ecart(s)", ""]
    for ecart in ecarts[:limite]:
        lignes.append(
            f"[{ecart['classe']}] {ecart['chemin']} : "
            f"{_valeur(ecart['gauche'])} -> {_valeur(ecart['droite'])}")
        if ecart.get("message"):
            lignes.append(f"    {ecart['message']}")
    if len(ecarts) > limite:
        lignes.append(f"... et {len(ecarts) - limite} autre(s)")
    return "\n".join(lignes) + "\n"


def _valeur(valeur) -> str:
    if valeur is None:
        return "absent"
    if isinstance(valeur, str):
        return valeur
    return json.dumps(valeur, ensure_ascii=False)


def ecrire(ecarts: list, chemin) -> Path:
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(ecarts, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8", newline="\n")
    return chemin
