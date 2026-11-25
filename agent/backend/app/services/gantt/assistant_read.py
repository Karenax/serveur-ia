"""Lecture du planning par l'assistant (GAN-H02).

L'assistant reçoit une vue bornée du planning : sections demandées, pages de
cinquante lignes, dates sourcées par la révision du service. Une donnée de
l'utilisateur (nom, note, description) reste dans `donnees` ; elle n'entre jamais
dans les instructions d'un outil.

Trois règles :

* une portée explicite : un objet d'un autre projet n'est pas cité, il est refusé ;
* un coût absent de la faculté disparaît, il n'est pas mis à zéro ;
* une réponse tronquée le dit (`tronque`) et donne la page suivante.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .domain import ContratInvalide, Instantane
from .resource_load import charges
from .scheduler import calculer

SECTIONS = ("calendrier", "taches", "jalons", "liens", "charge", "references")
LIGNES_PAGE = 50
OCTETS_MAX = 8000
TERME_MAX = 120


@dataclass(frozen=True)
class Refus:
    code: str
    message: str

    def vers_dict(self) -> dict:
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class Reponse:
    outil: str
    projet: str
    revision: int
    portee: str
    donnees: dict
    page: int = 1
    suivant: int | None = None
    tronque: bool = False
    avertissements: tuple[str, ...] = ()
    refus: Refus | None = None

    def vers_dict(self) -> dict:
        return {"outil": self.outil, "projet": self.projet, "revision": self.revision,
                "portee": self.portee, "donnees": self.donnees, "page": self.page,
                "suivant": self.suivant, "tronque": self.tronque,
                "avertissements": list(self.avertissements),
                "refus": self.refus.vers_dict() if self.refus else None}


def _tache_vue(tache, intervalle, *, couts: bool) -> dict:
    vue = {"cle": tache.cle, "nom": tache.nom, "type": tache.type, "jalon": tache.type == "jalon",
           "duree": intervalle.duree if intervalle else tache.duree,
           "debut": intervalle.debut.isoformat() if intervalle else tache.debut,
           "fin": intervalle.fin_affichee.isoformat() if intervalle else None,
           "responsable": tache.responsable}
    if couts:
        vue["cout_manuel"] = tache.cout_manuel
    return vue


def lire(instantane: Instantane, *, projet: str, sections=("taches",), page: int = 1,
         avec_couts: bool = False, couts_autorises: bool = False,
         filtre: dict | None = None) -> Reponse:
    """Vue bornée d'un planning, refusée si le projet ou les droits ne collent pas."""
    if not isinstance(instantane, Instantane):
        raise ContratInvalide("assistant : instantané du contrat attendu")
    if projet != instantane.projet.cle:
        return Reponse("planning_lire", projet, instantane.revision, "projet", {},
                       refus=Refus("hors_projet",
                                   "ce planning appartient à un autre projet"))
    if avec_couts and not couts_autorises:
        return Reponse("planning_lire", projet, instantane.revision, "projet", {},
                       refus=Refus("permission",
                                   "les coûts ne sont pas accessibles à cet opérateur"))
    sections = tuple(sections or ("taches",))
    inconnues = [section for section in sections if section not in SECTIONS]
    if inconnues:
        raise ContratInvalide(f"assistant : sections inconnues {inconnues}")
    if page < 1:
        raise ContratInvalide("assistant : page 1 au minimum")
    plan = calculer(instantane)
    dates = plan.intervalles
    filtres = dict(filtre or {})
    donnees: dict = {}
    avertissements: list[str] = []

    if "calendrier" in sections:
        donnees["calendrier"] = instantane.calendrier.vers_dict()
    if "references" in sections:
        donnees["references"] = [
            {"cle": ressource.cle, "nom": ressource.nom, "role": ressource.role}
            for ressource in instantane.ressources]
    if "liens" in sections:
        donnees["liens"] = [
            {"predecesseur": lien.predecesseur, "successeur": lien.successeur,
             "type": lien.type, "decalage": lien.decalage, "fermete": lien.fermete}
            for lien in instantane.liens]
    if "charge" in sections:
        resultat = charges(plan)
        donnees["charge"] = [
            {"ressource": cle, "charge": valeur.total.charge,
             "capacite": valeur.total.capacite, "depassement": valeur.total.depassement}
            for cle, valeur in resultat.par_ressource.items()]
        avertissements.extend(resultat.avertissements)
    if "taches" in sections or "jalons" in sections:
        lignes = []
        for tache in instantane.taches:
            if "jalons" in sections and "taches" not in sections and tache.type != "jalon":
                continue
            texte = str(filtres.get("texte") or "").strip().lower()
            if texte and texte not in tache.nom.lower() and texte not in tache.cle.lower():
                continue
            if filtres.get("responsable") and tache.responsable != filtres["responsable"]:
                continue
            intervalle = dates.get(tache.cle)
            debut = intervalle.debut.isoformat() if intervalle else tache.debut
            if filtres.get("debut") and (debut or "") < str(filtres["debut"]):
                continue
            fin = intervalle.fin_affichee.isoformat() if intervalle else None
            if filtres.get("fin") and (fin or "") > str(filtres["fin"]):
                continue
            lignes.append(_tache_vue(tache, intervalle, couts=avec_couts))
        debut_page = (page - 1) * LIGNES_PAGE
        tranche = lignes[debut_page:debut_page + LIGNES_PAGE]
        cle = "jalons" if ("jalons" in sections and "taches" not in sections) else "taches"
        donnees[cle] = tranche
        suivant = page + 1 if debut_page + LIGNES_PAGE < len(lignes) else None
    else:
        suivant = None
    reponse = Reponse("planning_lire", projet, instantane.revision, "projet", donnees,
                      page=page, suivant=suivant,
                      avertissements=tuple(avertissements))
    return _borner(reponse)


def _borner(reponse: Reponse) -> Reponse:
    """Coupe la réponse à son budget et le déclare."""
    import json

    texte = json.dumps(reponse.donnees, ensure_ascii=False)
    if len(texte.encode("utf-8")) <= OCTETS_MAX:
        return reponse
    donnees = {}
    for cle, valeur in reponse.donnees.items():
        if isinstance(valeur, list):
            garde = list(valeur)
            while garde and len(json.dumps({cle: garde}, ensure_ascii=False).encode("utf-8")) > OCTETS_MAX:
                garde.pop()
            donnees[cle] = garde
        else:
            donnees[cle] = valeur
    return Reponse(reponse.outil, reponse.projet, reponse.revision, reponse.portee, donnees,
                   page=reponse.page,
                   suivant=reponse.page + 1 if reponse.suivant or reponse.donnees else None,
                   tronque=True, avertissements=reponse.avertissements, refus=reponse.refus)


def chercher(instantane: Instantane, *, projet: str, terme: str = "",
             cle: str | None = None) -> Reponse:
    """Retrouve une tâche par clé exacte ou par terme, et signale l'ambiguïté."""
    if projet != instantane.projet.cle:
        return Reponse("planning_chercher", projet, instantane.revision, "projet", {},
                       refus=Refus("hors_projet", "ce planning appartient à un autre projet"))
    terme = str(terme or "").strip()
    if not terme and not cle:
        raise ContratInvalide("assistant : terme ou clé attendu")
    if len(terme) > TERME_MAX:
        raise ContratInvalide(f"assistant : terme de {TERME_MAX} caractères au maximum")
    plan = calculer(instantane)
    if cle:
        candidates = [tache for tache in instantane.taches if tache.cle == cle]
    else:
        candidates = [tache for tache in instantane.taches
                      if terme.lower() in tache.nom.lower()]
    donnees = {"candidats": [
        {"cle": tache.cle, "nom": tache.nom, "chemin": tache.parent or tache.cle,
         "type": tache.type,
         "debut": (plan.intervalles[tache.cle].debut.isoformat()
                   if tache.cle in plan.intervalles else tache.debut)}
        for tache in candidates]}
    if not candidates:
        return Reponse("planning_chercher", projet, instantane.revision, "projet", donnees,
                       refus=Refus("introuvable", "aucune tâche ne porte ce nom"))
    if len(candidates) > 1:
        return Reponse("planning_chercher", projet, instantane.revision, "projet", donnees,
                       refus=Refus("objet_ambigu",
                                   "plusieurs tâches portent ce nom : précisez laquelle"))
    return Reponse("planning_chercher", projet, instantane.revision, "projet", donnees)


def source(reponse: Reponse, taches=()) -> dict:
    """Ce qu'une réponse cite, pour que les dates restent attribuables."""
    return {"outil": reponse.outil, "projet": reponse.projet, "revision": reponse.revision,
            "taches": list(taches)}
