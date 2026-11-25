"""Édition d'un planning local hors ligne (GAN-G13).

Sans réseau, un utilisateur doit pouvoir créer un planning, l'éditer, l'enregistrer
et le retrouver après une fermeture brutale. Ce module tient la session locale
côté relais Kiara : un fichier JSON au format du contrat B02, des opérations du
type B06, une écriture atomique et une empreinte par version.

Ce que le module fait vraiment :

* créer un document vide, l'ouvrir, appliquer des opérations, enregistrer ;
* écrire dans un temporaire puis remplacer, et garder la version précédente ;
* comparer l'empreinte observée à l'ouverture pour détecter une modification
  externe, et refuser d'écraser sans accord ;
* recalculer les dates d'une tâche seulement à partir de sa durée et de son début
  saisi, en jours ouvrés du calendrier du document.

Ce qu'il ne fait pas, et le dit : il n'ordonnance pas les liens, ne calcule pas la
chaîne critique ni les coûts. Ces calculs restent ceux du moteur du serveur ; le
document porte donc `ordonnance: false` tant qu'il n'a pas été repris en ligne, et
un écran ne doit pas présenter ces dates comme un ordonnancement complet.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

FORMAT_DOCUMENT = "kiara.contrat-calcul/1"
VERSION_MOTEUR = "local-0"
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MARQUE_ORDONNANCE = False


class RefusLocal(Exception):
    """Refus local nommé : l'écran s'appuie sur `code`."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def document_vide(nom: str = "Planning local", cle: str = "local") -> dict:
    """Document neuf, au format du contrat, sans tâche."""
    return {
        "format": FORMAT_DOCUMENT,
        "version_moteur": VERSION_MOTEUR,
        "revision": 0,
        "projet": {"cle": cle, "nom": nom, "devise": "EUR", "debut_reference": None},
        "calendrier": {
            "semaine": {"lundi": True, "mardi": True, "mercredi": True, "jeudi": True,
                        "vendredi": True, "samedi": False, "dimanche": False},
            "feries": [],
        },
        "taches": [], "liens": [], "ressources": [], "affectations": [], "absences": [],
        "ordonnance": MARQUE_ORDONNANCE,
    }


def empreinte(document: dict) -> str:
    """Empreinte du document, indépendante de l'ordre des clés."""
    charge = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(charge.encode("utf-8")).hexdigest()


def _jour(valeur: str, ou: str) -> date:
    try:
        return date.fromisoformat(str(valeur)[:10])
    except ValueError as erreur:
        raise RefusLocal("date_illisible", f"{ou} : date {valeur!r} illisible") from erreur


def _ouvre(calendrier: dict, jour: date) -> bool:
    semaine = calendrier.get("semaine") or calendrier.get("week") or {}
    anglais = {"lundi": "monday", "mardi": "tuesday", "mercredi": "wednesday",
               "jeudi": "thursday", "vendredi": "friday", "samedi": "saturday",
               "dimanche": "sunday"}
    nom = JOURS[jour.weekday()]
    if not (semaine.get(nom) or semaine.get(anglais[nom])):
        return False
    feries = calendrier.get("feries") or calendrier.get("holidays") or ()
    return jour.isoformat() not in set(feries)


def jours_ouvres(document: dict, debut: str, duree: int) -> tuple[str, ...]:
    """Jours travaillés d'une tâche, sans ordonnancement des liens."""
    if not isinstance(duree, int) or duree < 0:
        raise RefusLocal("duree_invalide", f"durée {duree!r} invalide")
    if duree == 0:
        return ()
    jours, jour = [], _jour(debut, "tâche")
    while len(jours) < duree:
        if _ouvre(document.get("calendrier") or {}, jour):
            jours.append(jour.isoformat())
        jour += timedelta(days=1)
        if len(jours) < duree and (jour - _jour(debut, "tâche")).days > 3650:
            raise RefusLocal("calendrier_impossible",
                             "aucun jour ouvré trouvé : vérifiez le calendrier du document")
    return tuple(jours)


def fin_inclusive(document: dict, debut: str, duree: int) -> str | None:
    jours = jours_ouvres(document, debut, duree)
    return jours[-1] if jours else debut


def _tache(document: dict, cle: str) -> dict:
    for tache in document.get("taches", []):
        if str(tache.get("cle")) == str(cle):
            return tache
    raise RefusLocal("tache_inconnue", f"tâche {cle} inconnue")


def _appliquer_operation(document: dict, operation: dict) -> dict:
    type_ = operation.get("type")
    valeurs = dict(operation.get("valeurs") or {})
    if type_ == "tache_creer":
        cle = str(valeurs.get("cle") or "").strip()
        if not cle:
            raise RefusLocal("cle_absente", "une tâche créée doit porter une clé")
        if any(str(tache.get("cle")) == cle for tache in document["taches"]):
            raise RefusLocal("cle_doublon", f"tâche {cle} : clé déjà utilisée")
        tache = {"cle": cle, "nom": valeurs.get("nom") or cle,
                 "type": valeurs.get("type") or "tache",
                 "duree": int(valeurs.get("duree") or 0),
                 "parent": valeurs.get("parent"), "debut": valeurs.get("debut"),
                 "avancement": int(valeurs.get("avancement") or 0),
                 "priorite": valeurs.get("priorite") or "normale",
                 "responsable": valeurs.get("responsable")}
        document["taches"].append(tache)
        return tache
    if type_ == "tache_modifier":
        tache = _tache(document, valeurs.get("cle"))
        for champ in ("nom", "type", "duree", "debut", "avancement", "priorite", "responsable",
                      "parent"):
            if champ in valeurs:
                tache[champ] = valeurs[champ]
        if "duree" in valeurs:
            tache["duree"] = int(valeurs["duree"] or 0)
        return tache
    if type_ == "tache_supprimer":
        tache = _tache(document, valeurs.get("cle"))
        document["taches"] = [valeur for valeur in document["taches"]
                              if str(valeur.get("cle")) != str(tache["cle"])]
        document["liens"] = [lien for lien in document.get("liens", [])
                             if str(lien.get("predecesseur")) != str(tache["cle"])
                             and str(lien.get("successeur")) != str(tache["cle"])]
        return tache
    if type_ == "lien_creer":
        for cle in ("predecesseur", "successeur"):
            _tache(document, valeurs.get(cle))
        if valeurs.get("predecesseur") == valeurs.get("successeur"):
            raise RefusLocal("lien_boucle", "une tâche ne peut pas se précéder elle-même")
        lien = {"predecesseur": str(valeurs["predecesseur"]),
                "successeur": str(valeurs["successeur"]),
                "type": int(valeurs.get("type") or 1),
                "decalage": int(valeurs.get("decalage") or 0),
                "fermete": valeurs.get("fermete") or "forte"}
        document.setdefault("liens", []).append(lien)
        return lien
    raise RefusLocal("operation_inconnue",
                     f"opération {type_!r} non prise en charge hors ligne")


@dataclass
class SessionLocale:
    """Un document local ouvert, avec son empreinte de référence."""

    chemin: Path
    document: dict
    empreinte_ouverture: str

    @classmethod
    def creer(cls, dossier, nom: str = "planning.gan.json") -> "SessionLocale":
        racine = Path(dossier)
        racine.mkdir(parents=True, exist_ok=True)
        chemin = racine / nom
        if chemin.exists():
            raise RefusLocal("fichier_existant", f"{chemin} existe déjà")
        document = document_vide()
        _ecrire(chemin, document, garder=False)
        return cls(chemin, document, empreinte(document))

    @classmethod
    def ouvrir(cls, chemin) -> "SessionLocale":
        fichier = Path(chemin)
        if not fichier.exists():
            raise RefusLocal("absent", f"{fichier} n'existe pas")
        try:
            document = json.loads(fichier.read_text(encoding="utf-8"))
        except json.JSONDecodeError as erreur:
            raise RefusLocal("document_illisible", f"{fichier} : {erreur}") from erreur
        if document.get("format") != FORMAT_DOCUMENT:
            raise RefusLocal("format_inconnu",
                             f"{fichier} : format {document.get('format')!r} inconnu")
        return cls(fichier, document, empreinte(document))

    # --- état -----------------------------------------------------------
    def version(self) -> int:
        return int(self.document.get("revision") or 0)

    def empreinte(self) -> str:
        return empreinte(self.document)

    def modifie_dehors(self) -> bool:
        """Le fichier a-t-il changé depuis l'ouverture ?"""
        try:
            contenu = json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return True
        return empreinte(contenu) != self.empreinte_ouverture

    def recapitulatif(self) -> dict:
        return {"fichier": str(self.chemin), "version": self.version(),
                "empreinte": self.empreinte(), "taches": len(self.document.get("taches", ())),
                "liens": len(self.document.get("liens", ())),
                "ordonnance": bool(self.document.get("ordonnance")),
                "modifie_dehors": self.modifie_dehors()}

    # --- édition --------------------------------------------------------
    def appliquer(self, operations) -> dict:
        """Applique des opérations en mémoire ; rien n'est écrit avant `enregistrer`."""
        operations = list(operations or ())
        if not operations:
            raise RefusLocal("rien_a_faire", "aucune opération reçue")
        copie = json.loads(json.dumps(self.document))
        for operation in operations:
            if not isinstance(operation, dict):
                raise RefusLocal("operation_invalide", "opération attendue sous forme d'objet")
            _appliquer_operation(copie, operation)
        for tache in copie.get("taches", []):
            tache.pop("fin_affichee", None)
            if tache.get("debut") and tache.get("duree"):
                tache["fin_affichee"] = fin_inclusive(copie, tache["debut"], int(tache["duree"]))
        copie["revision"] = int(copie.get("revision") or 0) + 1
        copie["ordonnance"] = MARQUE_ORDONNANCE
        self.document = copie
        return self.recapitulatif()

    def enregistrer(self, *, garder_copie: bool = True, ecraser: bool = False) -> dict:
        """Écrit le document ; refuse d'écraser une modification externe non confirmée."""
        if self.modifie_dehors() and not ecraser:
            raise RefusLocal(
                "fichier_modifie",
                "Le fichier a changé dehors depuis son ouverture : enregistrez une copie ou "
                "confirmez le remplacement.",
            )
        _ecrire(self.chemin, self.document, garder=copie_sauvee(self.chemin, garder_copie))
        self.empreinte_ouverture = self.empreinte()
        return self.recapitulatif()

    def enregistrer_sous(self, chemin) -> dict:
        cible = Path(chemin)
        if cible.resolve() == self.chemin.resolve():
            return self.enregistrer(ecraser=True)
        _ecrire(cible, self.document, garder=False)
        self.chemin = cible
        self.empreinte_ouverture = self.empreinte()
        return self.recapitulatif()


def copie_sauvee(chemin: Path, garder: bool) -> bool:
    return bool(garder and Path(chemin).exists())


def _ecrire(chemin: Path, document: dict, *, garder: bool) -> None:
    chemin = Path(chemin)
    dossier = chemin.parent
    dossier.mkdir(parents=True, exist_ok=True)
    temporaire = dossier / f".{chemin.name}.tmp"
    charge = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1)
    temporaire.write_text(charge, encoding="utf-8")
    if garder and chemin.exists():
        secours = chemin.with_name(chemin.name + ".avant")
        secours.write_bytes(chemin.read_bytes())
    os.replace(temporaire, chemin)


def reprendre(chemin) -> dict:
    """Après une fermeture brutale : document lisible, copie de secours, ou rien."""
    fichier = Path(chemin)
    secours = fichier.with_name(fichier.name + ".avant")
    etat = {"fichier": str(fichier), "document": None, "secours": None, "message": ""}
    if fichier.exists():
        try:
            etat["document"] = json.loads(fichier.read_text(encoding="utf-8"))
            etat["message"] = "document principal lisible"
        except json.JSONDecodeError:
            etat["message"] = "document principal illisible"
    if secours.exists() and etat["document"] is None:
        try:
            etat["secours"] = json.loads(secours.read_text(encoding="utf-8"))
            etat["message"] = "reprise depuis la copie de secours"
        except json.JSONDecodeError:
            etat["message"] = "aucune version lisible"
    if etat["document"] is None and etat["secours"] is None:
        etat["message"] = "aucune version lisible"
    return etat
