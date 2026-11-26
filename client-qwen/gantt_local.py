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
* ordonnancer le planning avec le moteur embarqué du relais (`gantt_moteur.py`) :
  liens, contraintes, enveloppes de groupes et diagnostics, les mêmes que sur le
  serveur puisque c'est le même code ;
* simuler des opérations sans écrire, pour montrer les dates proposées.

Ce que le module ne fait pas, et le dit : sans le moteur embarqué, il retombe sur la
fin de chaque tâche calculée à partir de sa durée et de son début saisi, et le
document porte alors `ordonnance: false` — un écran ne doit pas présenter ces dates
comme un ordonnancement. La chaîne critique et les coûts restent au serveur.
"""
from __future__ import annotations

import hashlib
import json
import os
from shutil import copyfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

import gantt_moteur as moteur

FORMAT_DOCUMENT = "kiara.contrat-calcul/1"
VERSION_MOTEUR = "local-0"
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MARQUE_ORDONNANCE = False
#: Une session locale reste un document de terrain : l'écran n'affiche pas plus de
#: cinq cents lignes, et le dit quand le document en porte davantage.
MAX_LISTE = 500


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
        if any(valeur.get("parent") == tache["cle"] for valeur in document["taches"]):
            raise RefusLocal("groupe_non_vide", "Déplacez les tâches du groupe avant de le supprimer.")
        document["taches"] = [valeur for valeur in document["taches"]
                              if str(valeur.get("cle")) != str(tache["cle"])]
        document["liens"] = [lien for lien in document.get("liens", [])
                             if str(lien.get("predecesseur")) != str(tache["cle"])
                             and str(lien.get("successeur")) != str(tache["cle"])]
        document["affectations"] = [affectation for affectation in document.get("affectations", [])
                                    if affectation.get("tache") != tache["cle"]]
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
    dernier_calcul: dict | None = None
    empreinte_native: str | None = None

    @classmethod
    def creer(cls, dossier, nom: str = "planning.gan.json") -> "SessionLocale":
        racine = Path(dossier)
        racine.mkdir(parents=True, exist_ok=True)
        chemin = racine / nom
        if chemin.exists():
            raise RefusLocal("fichier_existant", f"{chemin} existe déjà")
        document = document_vide(chemin.stem) if _natif(chemin) else document_vide()
        empreinte_native = _ecrire(chemin, document, garder=False)
        return cls(chemin, document, empreinte(document), empreinte_native=empreinte_native)

    @classmethod
    def ouvrir(cls, chemin) -> "SessionLocale":
        fichier = Path(chemin)
        if not fichier.exists():
            raise RefusLocal("absent", f"{fichier} n'existe pas")
        document, empreinte_native = _lire(fichier)
        if not isinstance(document, dict) or document.get("format") != FORMAT_DOCUMENT:
            raise RefusLocal("format_inconnu",
                             f"{fichier} ne contient pas un planning Kiara lisible.")
        return cls(fichier, document, empreinte(document), empreinte_native=empreinte_native)

    # --- état -----------------------------------------------------------
    def version(self) -> int:
        return int(self.document.get("revision") or 0)

    def empreinte(self) -> str:
        return empreinte(self.document)

    def modifie_dehors(self) -> bool:
        """Le fichier a-t-il changé depuis l'ouverture ?"""
        try:
            if self.empreinte_native is not None:
                return _empreinte_fichier(self.chemin) != self.empreinte_native
            contenu, _ = _lire(self.chemin)
        except (OSError, RefusLocal):
            return True
        return empreinte(contenu) != self.empreinte_ouverture

    def recapitulatif(self) -> dict:
        diagnostics = self.document.get("diagnostics") or ()
        taches = self.document.get("taches") or ()
        return {"fichier": str(self.chemin), "version": self.version(),
                "empreinte": self.empreinte(), "taches": len(taches),
                "liens": len(self.document.get("liens", ())),
                "ordonnance": bool(self.document.get("ordonnance")),
                "version_moteur": self.document.get("version_moteur"),
                "diagnostics": len(diagnostics),
                "rapport_gan": list(self.document.get("rapport_gan") or []),
                "modifie_dehors": self.modifie_dehors(),
                "liste": [{"cle": tache.get("cle"), "nom": tache.get("nom"),
                           "type": tache.get("type") or "tache",
                           "debut": tache.get("debut"), "duree": tache.get("duree"),
                           "fin": tache.get("fin_affichee")} for tache in taches[:MAX_LISTE]],
                "liste_tronquee": len(taches) > MAX_LISTE}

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
        self.dernier_calcul = ordonnancer_document(copie)
        copie["revision"] = int(copie.get("revision") or 0) + 1
        self.document = copie
        return self.recapitulatif()

    def simuler(self, operations) -> dict:
        """Dates proposées pour des opérations ; rien n'est écrit, rien n'est retenu."""
        operations = list(operations or ())
        if not operations:
            raise RefusLocal("rien_a_faire", "aucune opération reçue")
        copie = json.loads(json.dumps(self.document))
        for operation in operations:
            if not isinstance(operation, dict):
                raise RefusLocal("operation_invalide", "opération attendue sous forme d'objet")
            _appliquer_operation(copie, operation)
        calcul = ordonnancer_document(copie)
        return {
            "fichier": str(self.chemin),
            "version": self.version(),
            "ordonnance": calcul["ordonnance"],
            "version_moteur": calcul["version_moteur"],
            "motif": calcul["motif"],
            "diagnostics": calcul["diagnostics"],
            "taches": [
                {"cle": tache.get("cle"), "debut": tache.get("debut"),
                 "duree": tache.get("duree"), "fin_affichee": tache.get("fin_affichee")}
                for tache in copie.get("taches", ())
            ],
        }

    def enregistrer(self, *, garder_copie: bool = True, ecraser: bool = False) -> dict:
        """Écrit le document ; refuse d'écraser une modification externe non confirmée."""
        if self.modifie_dehors() and not ecraser:
            raise RefusLocal(
                "fichier_modifie",
                "Le fichier a changé dehors depuis son ouverture : enregistrez une copie ou "
                "confirmez le remplacement.",
            )
        if self.empreinte_native is not None and self.document.get("rapport_gan"):
            raise RefusLocal("copie_gan_requise",
                             "Ce planning contient des éléments à conserver. Enregistrez sous un autre nom.")
        self.empreinte_native = _ecrire(
            self.chemin, self.document, garder=copie_sauvee(self.chemin, garder_copie),
        )
        self.empreinte_ouverture = self.empreinte()
        return self.recapitulatif()

    def enregistrer_sous(self, chemin) -> dict:
        cible = Path(chemin)
        if cible.resolve() == self.chemin.resolve():
            return self.enregistrer()
        if cible.exists():
            raise RefusLocal("fichier_existant", "Ce fichier existe déjà. Choisissez un autre nom.")
        self.empreinte_native = _ecrire(cible, self.document, garder=False)
        self.chemin = cible
        self.document.pop("rapport_gan", None)
        self.empreinte_ouverture = self.empreinte()
        return self.recapitulatif()


def _dates_de_duree(document: dict) -> None:
    """Repli sans moteur : la fin de chaque tâche, à partir de sa durée."""
    for tache in document.get("taches", ()):
        tache.pop("fin_affichee", None)
        if tache.get("debut") and tache.get("duree"):
            tache["fin_affichee"] = fin_inclusive(document, tache["debut"], int(tache["duree"]))


def ordonnancer_document(document: dict) -> dict:
    """Écrit les dates calculées dans le document et dit avec quoi.

    Le moteur embarqué ordonnance liens, contraintes et enveloppes de groupes. Sans
    lui, le repli garde la fin de chaque tâche et le document porte
    `ordonnance: false`, avec le motif du repli dans ses diagnostics.
    """
    try:
        calcul = moteur.ordonnancer(document)
    except (moteur.MoteurIndisponible, moteur.RefusMoteur) as refus:
        _dates_de_duree(document)
        document["ordonnance"] = MARQUE_ORDONNANCE
        document["version_moteur"] = VERSION_MOTEUR
        document["diagnostics"] = [{"code": "MOTEUR_ABSENT", "tache": "", "message": str(refus)}]
        return {"ordonnance": False, "version_moteur": VERSION_MOTEUR,
                "diagnostics": document["diagnostics"], "motif": str(refus), "ordre": []}
    for tache in document.get("taches", ()):
        resultat = calcul["taches"].get(str(tache.get("cle")))
        if resultat is None:
            tache.pop("fin_affichee", None)
            continue
        tache["debut"] = resultat["debut"]
        tache["duree"] = resultat["duree"]
        tache["fin_affichee"] = resultat["fin_affichee"]
    document["ordonnance"] = True
    document["version_moteur"] = calcul["version_moteur"]
    document["diagnostics"] = calcul["diagnostics"]
    return {"ordonnance": True, "version_moteur": calcul["version_moteur"],
            "diagnostics": calcul["diagnostics"], "motif": "", "ordre": calcul["ordre"]}


def copie_sauvee(chemin: Path, garder: bool) -> bool:
    return bool(garder and Path(chemin).exists())


def _natif(chemin: Path) -> bool:
    return chemin.name.casefold().endswith((".gan", ".gan.avant"))


def _empreinte_fichier(chemin: Path) -> str:
    limite = 8 * 1024 * 1024
    with chemin.open("rb") as fichier:
        contenu = fichier.read(limite + 1)
    if len(contenu) > limite:
        raise RefusLocal("taille_gan", "Le fichier .gan dépasse 8 Mio.")
    return hashlib.sha256(contenu).hexdigest()


def _lire(chemin: Path) -> tuple[dict, str | None]:
    try:
        if _natif(chemin):
            avant = _empreinte_fichier(chemin)
            document = moteur.lire_gan(chemin)
            if _empreinte_fichier(chemin) != avant:
                raise RefusLocal("fichier_modifie", "Le fichier a changé pendant son ouverture. Réessayez.")
            return document, avant
        return json.loads(chemin.read_text(encoding="utf-8")), None
    except (json.JSONDecodeError, UnicodeError, moteur.MoteurIndisponible, moteur.RefusMoteur) as erreur:
        raise RefusLocal("document_illisible", str(erreur)) from erreur


def _ecrire(chemin: Path, document: dict, *, garder: bool) -> str | None:
    chemin = Path(chemin)
    native = _natif(chemin)
    try:
        if native:
            charge, avertissements = moteur.ecrire_gan(document)
            if avertissements:
                raise RefusLocal("gan_non_enregistrable", " ".join(avertissements))
        else:
            charge = json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")
        dossier = chemin.parent
        dossier.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=dossier, prefix=f".{chemin.name}.", suffix=".tmp", delete=False) as fichier:
            temporaire = Path(fichier.name)
            fichier.write(charge)
        try:
            if garder and chemin.exists():
                secours = chemin.with_name(chemin.name + ".avant")
                copyfile(chemin, secours)
            os.replace(temporaire, chemin)
        finally:
            temporaire.unlink(missing_ok=True)
    except (OSError, moteur.MoteurIndisponible, moteur.RefusMoteur) as erreur:
        raise RefusLocal("ecriture_refusee", str(erreur)) from erreur
    return hashlib.sha256(charge).hexdigest() if native else None


def reprendre(chemin) -> dict:
    """Après une fermeture brutale : document lisible, copie de secours, ou rien."""
    fichier = Path(chemin)
    secours = fichier.with_name(fichier.name + ".avant")
    etat = {"fichier": str(fichier), "document": None, "secours": None, "message": ""}
    if fichier.exists():
        try:
            etat["document"], _ = _lire(fichier)
            etat["message"] = "document principal lisible"
        except (RefusLocal, OSError):
            etat["message"] = "document principal illisible"
    if secours.exists() and etat["document"] is None:
        try:
            etat["secours"], _ = _lire(secours)
            etat["message"] = "reprise depuis la copie de secours"
        except (RefusLocal, OSError):
            etat["message"] = "aucune version lisible"
    if etat["document"] is None and etat["secours"] is None:
        etat["message"] = "aucune version lisible"
    return etat
