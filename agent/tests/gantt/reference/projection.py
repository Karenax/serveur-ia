"""Projection comparable d'un planning, quelle que soit son origine.

Deux producteurs sont supportés :

* ``depuis_gan`` lit un fichier ``.gan`` écrit par GanttProject, quelle que soit
  sa version et sa mise en forme ;
* ``depuis_json`` lit la projection que Kiara produit déjà sous la forme
  documentée dans ``agent/docs/gantt/recette-reference.md``.

La projection ne garde que ce qui décide des dates et des charges : calendrier,
tâches, liens, ressources, affectations et absences. Tout le reste du fichier
(colonnes affichées, zoom, dernier onglet, ordre des attributs, indentation)
disparaît. Deux fichiers dont la projection est égale décrivent donc le même
planning, même si leurs octets diffèrent.

Aucune dépendance externe : ``xml.etree`` et la bibliothèque standard suffisent,
pour que ce module tourne avec n'importe lequel des interpréteurs du poste.
"""
from __future__ import annotations

from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ElementTree

FORMAT = "kiara.projection.gantt/1"

#: Nombre de décimales conservées pour les taux et les charges. La référence
#: écrit ``100.0`` ; nos calculs manipulent des flottants. Six décimales
#: couvrent les pourcentages fractionnaires sans réintroduire de bruit binaire.
PRECISION_CHARGE = 6

JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_CLE_JOUR = {"sun": "dimanche", "mon": "lundi", "tue": "mardi", "wed": "mercredi",
             "thu": "jeudi", "fri": "vendredi", "sat": "samedi"}

#: Chemins XML dont une différence ne change pas le planning. Les préfixes sont
#: comparés au début du chemin canonique produit par :func:`differences_xml`.
DIFFERENCES_XML_AUTORISEES = (
    "project/@view-date",
    "project/@view-index",
    "project/@gantt-divider-location",
    "project/@resource-divider-location",
    "project/@locale",
    "project/@version",
    "project/@company",
    "project/@webLink",
    "project/description",
    "project/view",
    "project/tasks/@empty-milestones",
    "project/tasks/@displayed-custom-fields",
    "project/tasks/taskproperties",
    "project/previous",
    "project/roles/@roleset-name",
)


class ProjectionInvalide(ValueError):
    """Entrée qui ne permet pas de construire une projection comparable."""


# --------------------------------------------------------------------------
# Lecture d'un fichier .gan
# --------------------------------------------------------------------------

def depuis_gan(chemin: str | Path) -> dict:
    """Projette un fichier ``.gan`` sur les champs comparables."""
    chemin = Path(chemin)
    octets = chemin.read_bytes()
    try:
        racine = ElementTree.fromstring(octets)
    except ElementTree.ParseError as erreur:
        raise ProjectionInvalide(f"{chemin} n'est pas un XML lisible : {erreur}") from erreur
    if racine.tag != "project":
        raise ProjectionInvalide(f"{chemin} n'a pas de racine <project>")

    avertissements: list[str] = []
    roles = _roles(racine)
    calendrier = _calendrier(racine, avertissements)
    identifiants, taches = _taches(racine, calendrier, avertissements)
    liens = _liens(racine, identifiants, avertissements)
    ressources, identifiants_ressources = _ressources(racine, roles)
    affectations = _affectations(racine, identifiants, identifiants_ressources, roles, avertissements)
    absences = _absences(racine, identifiants_ressources, avertissements)

    projet = {
        "format": FORMAT,
        "origine": "ganttproject",
        "calendrier": calendrier,
        "taches": taches,
        "liens": liens,
        "ressources": ressources,
        "affectations": affectations,
        "absences": absences,
        "avertissements": sorted(set(avertissements)),
        "source": {
            "fichier": chemin.name,
            "octets": len(octets),
            "sha256": hashlib.sha256(octets).hexdigest(),
        },
    }
    return canoniser(projet)


def _roles(racine: ElementTree.Element) -> dict[str, str]:
    roles: dict[str, str] = {}
    for conteneur in racine.findall("roles"):
        for role in conteneur.findall("role"):
            identifiant = role.get("id")
            if identifiant is not None:
                roles[identifiant] = (role.get("name") or "").strip()
    return roles


def _calendrier(racine: ElementTree.Element, avertissements: list[str]) -> dict:
    semaine = {jour: True for jour in JOURS}
    feries: list[str] = []
    jours_speciaux: list[str] = []

    calendriers = racine.findall("calendars")
    default_week = None
    for conteneur in calendriers:
        for jour_types in conteneur.findall("day-types"):
            default_week = jour_types.find("default-week")
        for jour in conteneur.findall("date"):
            # Mesuré : seuls les <date> enfants directs de <calendars> sont lus
            # par la référence, et le mois y est en base un.
            jour_iso = _date_iso(jour.get("year"), jour.get("month"), jour.get("date"),
                                 f"calendrier/<date> {jour.attrib}", avertissements)
            if jour_iso:
                feries.append(jour_iso)
        for jours in conteneur.findall("days"):
            for jour in jours:
                jours_speciaux.append(jour.get("date") or str(jour.attrib))

    if default_week is None:
        avertissements.append("semaine par défaut absente : le calendrier n'est pas qualifié")
    else:
        for attribut, jour in _CLE_JOUR.items():
            valeur = default_week.get(attribut)
            if valeur is None:
                avertissements.append(f"semaine par défaut sans attribut {attribut}")
                continue
            # Mesuré : 1 signifie jour chômé, 0 jour travaillé.
            semaine[jour] = valeur == "0"

    if jours_speciaux:
        avertissements.append(
            "jours spéciaux <days> présents : leur effet n'est pas mesuré, "
            "les fins dérivées ne sont pas calculées")

    return {
        "semaine": semaine,
        "feries": sorted(set(feries)),
        "jours_speciaux_non_qualifies": bool(jours_speciaux),
    }


def _taches(racine: ElementTree.Element, calendrier: dict,
            avertissements: list[str]) -> tuple[dict[str, str], list[dict]]:
    identifiants: dict[str, str] = {}
    taches: list[dict] = []
    conteneur = racine.find("tasks")
    if conteneur is None:
        avertissements.append("aucun conteneur <tasks>")
        return identifiants, taches

    for tache in conteneur.findall("task"):
        uid = tache.get("uid") or f"id:{tache.get('id')}"
        identifiants[tache.get("id", uid)] = uid
        debut = _date_iso_simple(tache.get("start"), f"tâche {uid} start", avertissements)
        try:
            duree = int(tache.get("duration") or 0)
        except ValueError:
            avertissements.append(f"tâche {uid} : durée illisible {tache.get('duration')!r}")
            duree = 0
        try:
            avancement = int(tache.get("complete") or 0)
        except ValueError:
            avancement = 0

        contrainte = None
        if tache.get("thirdDate") is not None:
            contrainte = {
                "date": _date_iso_simple(tache.get("thirdDate"), f"tâche {uid} thirdDate",
                                         avertissements),
                "code": _entier(tache.get("thirdDate-constraint"), -1),
            }

        taches.append({
            "cle": uid,
            "nom": (tache.get("name") or "").strip(),
            "debut": debut,
            "duree": duree,
            "avancement": avancement,
            "jalon": tache.get("meeting") == "true",
            "fin_affichee": _fin_affichee(uid, debut, duree, calendrier, avertissements),
            "contrainte": contrainte,
            "cout_manuel": _decimal(tache.get("cost-manual-value")),
        })
    return identifiants, taches


def _liens(racine: ElementTree.Element, identifiants: dict[str, str],
           avertissements: list[str]) -> list[dict]:
    liens: list[dict] = []
    conteneur = racine.find("tasks")
    if conteneur is None:
        return liens
    for tache in conteneur.findall("task"):
        successeur = identifiants.get(tache.get("id", ""), tache.get("uid"))
        for depend in tache.findall("depend"):
            cible = identifiants.get(depend.get("id", ""))
            if cible is None:
                avertissements.append(
                    f"dépendance vers l'identifiant {depend.get('id')!r} inconnu")
            liens.append({
                "predecesseur": successeur,
                "successeur": cible or f"id:{depend.get('id')}",
                "type": _entier(depend.get("type"), 2),
                "decalage": _entier(depend.get("difference"), 0),
                "fermete": _fermete(depend.get("hardness")),
            })
    return liens


def _ressources(racine: ElementTree.Element,
                roles: dict[str, str]) -> tuple[list[dict], dict[str, str]]:
    ressources: list[dict] = []
    identifiants: dict[str, str] = {}
    conteneur = racine.find("resources")
    if conteneur is None:
        return ressources, identifiants
    for ressource in conteneur.findall("resource"):
        cle = f"res:{ressource.get('id', ressource.get('name', '?'))}"
        identifiants[ressource.get("id", cle)] = cle
        taux = {}
        for taux_element in ressource.findall("rate"):
            nom = (taux_element.get("name") or "standard").strip()
            taux[nom] = _charge(taux_element.get("value"))
        ressources.append({
            "cle": cle,
            "nom": (ressource.get("name") or "").strip(),
            "role": roles.get(ressource.get("function", ""), None),
            "courriel": (ressource.get("contacts") or None),
            "telephone": (ressource.get("phone") or None),
            "taux": taux,
        })
    return ressources, identifiants


def _affectations(racine: ElementTree.Element, taches: dict[str, str],
                  ressources: dict[str, str], roles: dict[str, str],
                  avertissements: list[str]) -> list[dict]:
    affectations: list[dict] = []
    conteneur = racine.find("allocations")
    if conteneur is None:
        return affectations
    for allocation in conteneur.findall("allocation"):
        tache = taches.get(allocation.get("task-id", ""))
        ressource = ressources.get(allocation.get("resource-id", ""))
        if tache is None or ressource is None:
            avertissements.append(
                f"affectation orpheline : tâche {allocation.get('task-id')!r}, "
                f"ressource {allocation.get('resource-id')!r}")
        affectations.append({
            "tache": tache or f"id:{allocation.get('task-id')}",
            "ressource": ressource or f"res:{allocation.get('resource-id')}",
            "role": roles.get(allocation.get("function", "")),
            "charge": _charge(allocation.get("load")),
            "responsable": allocation.get("responsible") == "true",
        })
    return affectations


def _absences(racine: ElementTree.Element, ressources: dict[str, str],
              avertissements: list[str]) -> list[dict]:
    absences: list[dict] = []
    conteneur = racine.find("vacations")
    if conteneur is None:
        return absences
    for vacation in conteneur.findall("vacation"):
        ressource = ressources.get(vacation.get("resourceid", ""))
        debut = _date_iso_simple(vacation.get("start"), "absence start", avertissements)
        fin = _date_iso_simple(vacation.get("end"), "absence end", avertissements)
        if ressource is None:
            avertissements.append(
                f"absence sans ressource connue : {vacation.get('resourceid')!r}")
        absences.append({
            "ressource": ressource or f"res:{vacation.get('resourceid')}",
            "debut": debut,
            "fin": fin,
        })
    return absences


# --------------------------------------------------------------------------
# Lecture d'une projection Kiara
# --------------------------------------------------------------------------

def depuis_json(source: str | Path | dict | list) -> dict:
    """Valide et canonise une projection déjà au format ``FORMAT``.

    Accepte un chemin ou une structure Python. Les champs inconnus sont
    ignorés ; les champs requis manquants sont signalés comme avertissement
    plutôt que refusés, pour qu'une projection partielle reste comparable.
    """
    if isinstance(source, (str, Path)):
        chemin = Path(source)
        try:
            projet = json.loads(chemin.read_text(encoding="utf-8"))
        except json.JSONDecodeError as erreur:
            raise ProjectionInvalide(f"{chemin} n'est pas un JSON lisible : {erreur}") from erreur
        source_meta = {
            "fichier": chemin.name,
            "octets": chemin.stat().st_size,
            "sha256": hashlib.sha256(chemin.read_bytes()).hexdigest(),
        }
    elif isinstance(source, dict):
        projet = source
        source_meta = {"fichier": None, "octets": None, "sha256": None}
    else:
        raise ProjectionInvalide("une projection Kiara est un objet JSON")

    if projet.get("format") != FORMAT:
        raise ProjectionInvalide(
            f"format attendu {FORMAT}, lu {projet.get('format')!r}")

    avertissements = list(projet.get("avertissements") or [])
    for champ in ("calendrier", "taches", "liens", "ressources", "affectations", "absences"):
        if champ not in projet:
            avertissements.append(f"projection sans champ {champ}")

    canon = {
        "format": FORMAT,
        "origine": projet.get("origine") or "kiara",
        "calendrier": projet.get("calendrier") or {"semaine": {j: True for j in JOURS},
                                                   "feries": [],
                                                   "jours_speciaux_non_qualifies": False},
        "taches": projet.get("taches") or [],
        "liens": projet.get("liens") or [],
        "ressources": projet.get("ressources") or [],
        "affectations": projet.get("affectations") or [],
        "absences": projet.get("absences") or [],
        "avertissements": sorted(set(avertissements)),
        "source": source_meta,
    }
    return canoniser(canon)


# --------------------------------------------------------------------------
# Canonisation, empreinte et comparaison du XML brut
# --------------------------------------------------------------------------

def canoniser(projet: dict) -> dict:
    """Trie et normalise une projection pour que deux égales s'écrivent pareil."""
    calendrier = projet.get("calendrier") or {}
    semaine_source = calendrier.get("semaine") or {}
    semaine = {jour: bool(semaine_source.get(jour, True)) for jour in JOURS}
    feries = sorted({_date_simple(v) for v in calendrier.get("feries") or [] if v})

    taches = []
    for tache in projet.get("taches") or []:
        taches.append({
            "cle": str(tache.get("cle")),
            "nom": (tache.get("nom") or "").strip(),
            "debut": _date_simple(tache.get("debut")),
            "duree": _entier(tache.get("duree"), 0),
            "avancement": _entier(tache.get("avancement"), 0),
            "jalon": bool(tache.get("jalon", False)),
            "fin_affichee": _date_simple(tache.get("fin_affichee")),
            "contrainte": _contrainte(tache.get("contrainte")),
            "cout_manuel": _decimal(tache.get("cout_manuel")),
        })

    liens = []
    for lien in projet.get("liens") or []:
        liens.append({
            "predecesseur": str(lien.get("predecesseur")),
            "successeur": str(lien.get("successeur")),
            "type": _entier(lien.get("type"), 2),
            "decalage": _entier(lien.get("decalage"), 0),
            "fermete": (lien.get("fermete") or "Strong").strip(),
        })

    ressources = []
    for ressource in projet.get("ressources") or []:
        taux_source = ressource.get("taux") or {}
        ressources.append({
            "cle": str(ressource.get("cle")),
            "nom": (ressource.get("nom") or "").strip(),
            "role": ressource.get("role") or None,
            "courriel": ressource.get("courriel") or None,
            "telephone": ressource.get("telephone") or None,
            "taux": {str(nom): _charge(valeur) for nom, valeur in taux_source.items()},
        })

    affectations = []
    for affectation in projet.get("affectations") or []:
        affectations.append({
            "tache": str(affectation.get("tache")),
            "ressource": str(affectation.get("ressource")),
            "role": affectation.get("role") or None,
            "charge": _charge(affectation.get("charge")),
            "responsable": bool(affectation.get("responsable", False)),
        })

    absences = []
    for absence in projet.get("absences") or []:
        absences.append({
            "ressource": str(absence.get("ressource")),
            "debut": _date_simple(absence.get("debut")),
            "fin": _date_simple(absence.get("fin")),
        })

    ordre_cle = _ordre_cle
    return {
        "format": FORMAT,
        "origine": projet.get("origine") or "",
        "calendrier": {
            "semaine": semaine,
            "feries": feries,
            "jours_speciaux_non_qualifies": bool(
                calendrier.get("jours_speciaux_non_qualifies", False)),
        },
        "taches": sorted(taches, key=lambda t: ordre_cle(t["cle"])),
        "liens": sorted(liens, key=lambda lien: (ordre_cle(lien["predecesseur"]),
                                             ordre_cle(lien["successeur"]),
                                             lien["type"], lien["decalage"], lien["fermete"])),
        "ressources": sorted(ressources, key=lambda r: ordre_cle(r["cle"])),
        "affectations": sorted(affectations, key=lambda a: (ordre_cle(a["tache"]),
                                                            ordre_cle(a["ressource"]),
                                                            a["charge"] or 0.0,
                                                            a["responsable"])),
        "absences": sorted(absences, key=lambda a: (ordre_cle(a["ressource"]),
                                                    a["debut"] or "",
                                                    a["fin"] or "")),
        "avertissements": sorted(set(projet.get("avertissements") or [])),
        "source": projet.get("source") or {"fichier": None, "octets": None, "sha256": None},
    }


def serialiser(projet: dict) -> str:
    """Écrit la projection de façon stable : JSON lisible, UTF-8, saut final."""
    return json.dumps(projet, ensure_ascii=False, indent=2) + "\n"


def ecrire(projet: dict, chemin: str | Path) -> Path:
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(serialiser(projet), encoding="utf-8", newline="\n")
    return chemin


def empreinte(projet: dict) -> str:
    """Empreinte de la collecte : planning et provenance compris."""
    return hashlib.sha256(serialiser(projet).encode("utf-8")).hexdigest()


def empreinte_planning(projet: dict) -> str:
    """Empreinte du seul planning : identique pour deux collectes du meme etat.

    La provenance (nom de fichier, taille, empreinte du fichier source) en est
    retiree : c'est elle qui distingue deux collectes, pas le planning.
    """
    sans_provenance = {cle: valeur for cle, valeur in projet.items() if cle != "source"}
    return hashlib.sha256(serialiser(sans_provenance).encode("utf-8")).hexdigest()


def differences_xml(texte_a: str | Path, texte_b: str | Path) -> list[dict]:
    """Différences XML brutes qui ne sont pas couvertes par ``DIFFERENCES_XML_AUTORISEES``.

    Une liste vide signifie que deux fichiers ne diffèrent que par des éléments
    hors planning : mise en forme, colonnes, zoom, dernier onglet, version.
    """
    feuilles_a = _feuilles_xml(texte_a)
    feuilles_b = _feuilles_xml(texte_b)
    differences = []
    for chemin in sorted(set(feuilles_a) | set(feuilles_b)):
        if _autorise(chemin):
            continue
        gauche = feuilles_a.get(chemin)
        droite = feuilles_b.get(chemin)
        if gauche != droite:
            differences.append({"chemin": chemin, "gauche": gauche, "droite": droite})
    return differences


def _feuilles_xml(source: str | Path) -> dict[str, str]:
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source
                                    and source.strip().endswith(".gan")):
        racine = ElementTree.fromstring(Path(source).read_bytes())
    elif isinstance(source, str):
        racine = ElementTree.fromstring(source.encode("utf-8"))
    else:
        raise ProjectionInvalide("differences_xml attend un chemin ou un texte XML")

    feuilles: dict[str, str] = {}

    def parcourir(element: ElementTree.Element, prefixe: str, rang: int) -> None:
        base = f"{prefixe}/{element.tag}" if prefixe else element.tag
        if rang > 1:
            base = f"{base}[{rang}]"
        for nom, valeur in sorted(element.attrib.items()):
            feuilles[f"{base}/@{nom}"] = valeur.strip()
        texte = (element.text or "").strip()
        if texte:
            feuilles[f"{base}/#texte"] = texte
        compteur: dict[str, int] = {}
        for enfant in element:
            compteur[enfant.tag] = compteur.get(enfant.tag, 0) + 1
            parcourir(enfant, base, compteur[enfant.tag])

    parcourir(racine, "", 1)
    return feuilles


def _autorise(chemin: str) -> bool:
    return any(chemin == prefixe or chemin.startswith(prefixe + "/") or
               chemin.startswith(prefixe + "[")
               for prefixe in DIFFERENCES_XML_AUTORISEES)


# --------------------------------------------------------------------------
# Calcul de la fin affichée
# --------------------------------------------------------------------------

def _fin_affichee(cle: str, debut: str | None, duree: int, calendrier: dict,
                  avertissements: list[str]) -> str | None:
    """Dernier jour travaillé, inclusif, ou ``None`` si le calcul n'est pas sûr.

    Convention mesurée : le fichier stocke un début et une durée en jours
    ouvrés ; la colonne « Date de fin » affiche le dernier jour travaillé. La
    fin stockée est exclusive, la fin affichée ne l'est pas.
    """
    if debut is None:
        return None
    if calendrier.get("jours_speciaux_non_qualifies"):
        return None
    if duree < 0:
        avertissements.append(f"tâche {cle} : durée négative {duree}, fin non dérivée")
        return None
    if duree == 0:
        return debut

    semaine = calendrier.get("semaine") or {}
    feries = set(calendrier.get("feries") or [])
    jour = date.fromisoformat(debut)
    restants = duree
    for _ in range(duree * 7 + 366):
        if _travaille(jour, semaine, feries):
            restants -= 1
            if restants == 0:
                return jour.isoformat()
        jour += timedelta(days=1)
    avertissements.append(f"tâche {cle} : calendrier sans jour ouvré après {debut}")
    return None


def _travaille(jour: date, semaine: dict, feries: set[str]) -> bool:
    if not semaine.get(JOURS[jour.weekday()], True):
        return False
    return jour.isoformat() not in feries


# --------------------------------------------------------------------------
# Petits utilitaires de normalisation
# --------------------------------------------------------------------------

#: Vocabulaire commun aux deux applications : la reference ecrit des noms de
#: classe Java, Kiara des mots francais. La projection ne garde que le sens.
_FERMETES = {"strong": "forte", "rubber": "souple", "forte": "forte", "souple": "souple"}


def _fermete(valeur) -> str:
    return _FERMETES.get((valeur or "").strip().lower(), (valeur or "Strong").strip())


def _ordre_cle(cle: str) -> tuple:
    prefixe, _, reste = cle.partition(":")
    try:
        return (prefixe, 0, int(reste), "")
    except ValueError:
        return (prefixe, 1, 0, reste)


def _entier(valeur, defaut: int) -> int:
    try:
        return int(str(valeur).strip())
    except (TypeError, ValueError):
        return defaut


def _charge(valeur) -> float | None:
    if valeur is None or valeur == "":
        return None
    try:
        return round(float(str(valeur).replace(",", ".")), PRECISION_CHARGE)
    except ValueError:
        return None


def _decimal(valeur) -> str | None:
    if valeur is None or valeur == "":
        return None
    try:
        return f"{float(str(valeur).replace(',', '.')):.2f}"
    except ValueError:
        return None


def _contrainte(valeur) -> dict | None:
    if not valeur:
        return None
    return {"date": _date_simple(valeur.get("date")), "code": _entier(valeur.get("code"), -1)}


def _date_simple(valeur) -> str | None:
    if valeur in (None, ""):
        return None
    texte = str(valeur).strip()
    return texte[:10] if len(texte) >= 10 else texte


def _date_iso_simple(valeur, contexte: str, avertissements: list[str]) -> str | None:
    if valeur in (None, ""):
        return None
    texte = _date_simple(valeur)
    try:
        date.fromisoformat(texte)
    except ValueError:
        avertissements.append(f"{contexte} : date illisible {valeur!r}")
        return texte
    return texte


def _date_iso(annee, mois, jour, contexte: str, avertissements: list[str]) -> str | None:
    try:
        return date(int(annee), int(mois), int(jour)).isoformat()
    except (TypeError, ValueError):
        avertissements.append(f"{contexte} : date illisible")
        return None
