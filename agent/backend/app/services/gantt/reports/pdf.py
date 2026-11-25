"""Rapports PDF (GAN-G08).

Un PDF de Kiara reprend la projection de G05 et les sections du rapport HTML :
synthèse, tâches, ressources, calendrier, diagramme. Le gabarit décide du format
papier, de l'orientation, de l'échelle du diagramme, des marges et de la
pagination ; les sections se choisissent comme pour le HTML.

Trois règles :

* le texte reste du texte : aucun paragraphe n'est dessiné en image, une recherche
  dans le lecteur retrouve les noms de tâche ;
* le document est reproductible : `rl_config.invariant` fige producteur et date,
  ce que la référence n'obtient pas pour le PDF (écart A07-7) ;
* une section demandée sans donnée est nommée sur la page au lieu d'être omise en
  silence, et le diagramme est dessiné à l'échelle retenue, jamais à une échelle
  inventée.
"""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from datetime import date, timedelta

from reportlab import rl_config
from reportlab.lib.pagesizes import A4, A3, LETTER, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as pdf

from ..domain import ContratInvalide
from . import projection

SECTIONS = ("synthese", "taches", "ressources", "calendrier", "diagramme")
FORMATS = {"a4": A4, "a3": A3, "letter": LETTER}
ORIENTATIONS = ("portrait", "paysage")
ECHELLES = (50, 75, 100, 125, 150)
MARGE_MIN, MARGE_MAX = 10, 40
LIBELLES = {"cle": "N°", "nom": "Tâche", "type": "Type", "debut": "Début", "fin": "Fin",
            "duree": "Durée", "avancement": "Avanc.", "responsable": "Responsable",
            "cout": "Coût", "cout_saisi": "Coût saisi", "taux": "Taux", "montant": "Montant"}
COULEURS = {"texte": 0.11, "discret": 0.36, "bord": 0.78, "tache": (0.23, 0.43, 0.77),
            "realise": (0.13, 0.29, 0.58), "groupe": (0.27, 0.30, 0.34),
            "jalon": (0.66, 0.38, 0.09)}


@dataclass(frozen=True)
class OptionsPdf:
    sections: tuple[str, ...] = SECTIONS
    format: str = "a4"
    orientation: str = "portrait"
    echelle: int = 100
    marge: int = 18
    pagination: bool = True

    def vers_dict(self) -> dict:
        return {"sections": list(self.sections), "format": self.format,
                "orientation": self.orientation, "echelle": self.echelle,
                "marge": self.marge, "pagination": self.pagination}


@dataclass(frozen=True)
class DocumentPdf:
    titre: str
    revision: int
    empreinte: str
    sha256: str
    sections: tuple[str, ...]
    format: str
    orientation: str
    pages: int
    octets: int
    contenu: bytes
    avertissements: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"titre": self.titre, "revision": self.revision,
                "empreinte": self.empreinte, "sha256": self.sha256,
                "sections": list(self.sections), "format": self.format,
                "orientation": self.orientation, "pages": self.pages,
                "octets": self.octets, "avertissements": list(self.avertissements)}


def _entier(valeur, nom: str, minimum: int, maximum: int) -> int:
    try:
        nombre = int(valeur)
    except (TypeError, ValueError) as erreur:
        raise ContratInvalide(f"rapport PDF : {nom} doit être un entier ({valeur!r})") from erreur
    if not minimum <= nombre <= maximum:
        raise ContratInvalide(f"rapport PDF : {nom} hors limites {minimum}–{maximum} ({nombre})")
    return nombre


def options(donnees) -> OptionsPdf:
    """Options lues d'un dictionnaire, avec refus des champs inconnus."""
    if donnees is None:
        return OptionsPdf()
    if isinstance(donnees, OptionsPdf):
        donnees = donnees.vers_dict()
    if not isinstance(donnees, dict):
        raise ContratInvalide("rapport PDF : options attendues sous forme de dictionnaire")
    inconnus = set(donnees) - {"sections", "format", "orientation", "echelle", "marge",
                               "pagination"}
    if inconnus:
        raise ContratInvalide(f"rapport PDF : champs inconnus {sorted(inconnus)}")
    sections = tuple(donnees["sections"] if "sections" in donnees else SECTIONS)
    if not sections:
        raise ContratInvalide("rapport PDF : au moins une section")
    inconnues = [section for section in sections if section not in SECTIONS]
    if inconnues:
        raise ContratInvalide(f"rapport PDF : sections inconnues {inconnues}, "
                              f"attendu {', '.join(SECTIONS)}")
    format_ = str(donnees.get("format", "a4")).lower()
    if format_ not in FORMATS:
        raise ContratInvalide(
            f"rapport PDF : format {format_!r} inconnu, attendu {', '.join(FORMATS)}")
    orientation = str(donnees.get("orientation", "portrait")).lower()
    if orientation not in ORIENTATIONS:
        raise ContratInvalide(
            f"rapport PDF : orientation {orientation!r} inconnue, "
            f"attendu {', '.join(ORIENTATIONS)}")
    echelle = _entier(donnees.get("echelle", 100), "echelle", 50, 200)
    if echelle not in ECHELLES:
        raise ContratInvalide(f"rapport PDF : échelle {echelle} hors du choix "
                              f"{', '.join(str(valeur) for valeur in ECHELLES)}")
    return OptionsPdf(
        sections=sections, format=format_, orientation=orientation, echelle=echelle,
        marge=_entier(donnees.get("marge", 18), "marge", MARGE_MIN, MARGE_MAX),
        pagination=bool(donnees.get("pagination", True)),
    )


def _date(valeur, ou: str) -> date | None:
    if valeur in (None, ""):
        return None
    try:
        return date.fromisoformat(str(valeur)[:10])
    except ValueError as erreur:
        raise ContratInvalide(f"rapport PDF : {ou} n'est pas une date ISO ({valeur!r})") from erreur


def _page(options_lues: OptionsPdf) -> tuple[float, float]:
    base = FORMATS[options_lues.format]
    return landscape(base) if options_lues.orientation == "paysage" else base


def _couper(texte: str, largeur: float, taille: float, police: str = "Helvetica") -> list[str]:
    """Découpe un texte en lignes qui tiennent dans la largeur donnée."""
    mots = str(texte or "").split()
    if not mots:
        return [""]
    lignes, courante = [], mots[0]
    for mot in mots[1:]:
        essai = f"{courante} {mot}"
        if stringWidth(essai, police, taille) <= largeur:
            courante = essai
        else:
            lignes.append(courante)
            courante = mot
    lignes.append(courante)
    return lignes


class _Redacteur:
    """Met en page un rapport ; le nombre de pages se connaît en second passage."""

    def __init__(self, rapport: projection.Rapport, options_lues: OptionsPdf,
                 ressources, calendrier, total_pages: int | None):
        self.rapport = rapport
        self.options = options_lues
        self.ressources_donnees = ressources
        self.calendrier_donnees = calendrier
        self.total_pages = total_pages
        self.largeur, self.hauteur = _page(options_lues)
        self.marge = options_lues.marge * mm
        self.tampon = io.BytesIO()
        self.canvas = pdf.Canvas(self.tampon, pagesize=(self.largeur, self.hauteur))
        # Les métadonnées nomment le document : un PDF sorti d'un courriel reste
        # attribuable sans ouvrir le fichier.
        self.canvas.setTitle(f"{rapport.titre} · révision {rapport.revision}")
        self.canvas.setAuthor("Kiara")
        self.canvas.setSubject(f"Planning Gantt · révision {rapport.revision} · "
                               f"empreinte {rapport.empreinte[:12]}")
        self.canvas.setCreator("Kiara · gantt/reports/pdf.py")
        self.y = self.hauteur - self.marge

    # --- outils de page -------------------------------------------------
    def pied(self) -> None:
        self.canvas.setFont("Helvetica", 8)
        self.canvas.setFillGray(COULEURS["discret"])
        marque = (f"Kiara · révision {self.rapport.revision} · "
                  f"empreinte {self.rapport.empreinte[:12]}")
        if self.options.pagination:
            total = f"/{self.total_pages}" if self.total_pages else ""
            marque += f" · page {self.canvas.getPageNumber()}{total}"
        self.canvas.drawString(self.marge, self.marge * 0.45, marque)

    def nouvelle_page(self) -> None:
        self.pied()
        self.canvas.showPage()
        self.y = self.hauteur - self.marge

    def place(self, hauteur: float) -> None:
        if self.y - hauteur < self.marge:
            self.nouvelle_page()

    def titre(self, texte: str, taille: float = 15) -> None:
        self.place(taille * 2)
        self.canvas.setFillGray(COULEURS["texte"])
        self.canvas.setFont("Helvetica-Bold", taille)
        self.canvas.drawString(self.marge, self.y, texte)
        self.y -= taille * 1.5

    def paragraphe(self, texte: str, taille: float = 9.5, discret: bool = True) -> None:
        police = "Helvetica" if not discret else "Helvetica-Oblique"
        for ligne in _couper(texte, self.largeur - 2 * self.marge, taille, police):
            self.place(taille * 1.4)
            self.canvas.setFillGray(COULEURS["discret"] if discret else COULEURS["texte"])
            self.canvas.setFont(police, taille)
            self.canvas.drawString(self.marge, self.y, ligne)
            self.y -= taille * 1.35

    def entete(self) -> None:
        self.canvas.setFillGray(COULEURS["texte"])
        self.canvas.setFont("Helvetica-Bold", 18)
        self.canvas.drawString(self.marge, self.y, self.rapport.titre[:90])
        self.y -= 20
        periode = "Tout le planning"
        if self.rapport.periode.get("debut") or self.rapport.periode.get("fin"):
            periode = (f"Du {self.rapport.periode.get('debut') or '…'} "
                       f"au {self.rapport.periode.get('fin') or '…'}")
        self.paragraphe(f"{periode} · révision {self.rapport.revision} · "
                        f"{len(self.rapport.lignes)} ligne(s)")
        self.canvas.setStrokeGray(COULEURS["bord"])
        self.canvas.line(self.marge, self.y, self.largeur - self.marge, self.y)
        self.y -= 14

    # --- sections -------------------------------------------------------
    def synthese(self) -> None:
        lignes = [ligne.valeurs for ligne in self.rapport.lignes]
        types = {}
        for ligne in lignes:
            types[str(ligne.get("type") or "tache")] = types.get(
                str(ligne.get("type") or "tache"), 0) + 1
        duree = sum(float(ligne.get("duree") or 0) for ligne in lignes)
        avancements = [float(ligne.get("avancement") or 0) for ligne in lignes]
        moyenne = round(sum(avancements) / len(avancements), 2) if avancements else 0.0
        self.titre("Synthèse", 13)
        paires = [("Lignes", str(len(lignes))),
                  ("Tâches", str(types.get("tache", 0))),
                  ("Groupes", str(types.get("groupe", 0))),
                  ("Jalons", str(types.get("jalon", 0))),
                  ("Durée cumulée", f"{duree:g} j"),
                  ("Avancement moyen", f"{moyenne:g} %")]
        if self.rapport.colonnes_masquees:
            paires.append(("Colonnes masquées", ", ".join(self.rapport.colonnes_masquees)))
        for nom, valeur in paires:
            self.place(13)
            self.canvas.setFillGray(COULEURS["discret"])
            self.canvas.setFont("Helvetica", 9.5)
            self.canvas.drawString(self.marge, self.y, f"{nom} :")
            self.canvas.setFillGray(COULEURS["texte"])
            self.canvas.drawString(self.marge + 120, self.y, valeur[:120])
            self.y -= 13
        self.y -= 6

    def _tableau(self, entetes, lignes, largeurs, titre: str) -> None:
        self.titre(titre, 13)
        taille = 8 if len(largeurs) > 6 else 9
        pas = taille + 5
        entete_hauteur = taille + 6

        def dessiner_entete() -> None:
            if self.y - entete_hauteur < self.marge:
                self.nouvelle_page()
            self.canvas.setFillGray(0.94)
            self.canvas.rect(self.marge, self.y - 4, sum(largeurs), entete_hauteur, fill=1,
                             stroke=0)
            self.canvas.setFillGray(COULEURS["texte"])
            self.canvas.setFont("Helvetica-Bold", taille)
            x = self.marge
            for entete, largeur in zip(entetes, largeurs):
                self.canvas.drawString(x + 2, self.y, str(entete)[:20])
                x += largeur
            self.y -= entete_hauteur

        par_page = max(1, int((self.hauteur - 2 * self.marge - entete_hauteur) // pas))
        for rang, valeurs in enumerate(lignes):
            if rang % par_page == 0:
                if rang:
                    self.nouvelle_page()
                dessiner_entete()
            x = self.marge
            self.canvas.setFont("Helvetica", taille)
            self.canvas.setFillGray(COULEURS["texte"])
            for valeur, largeur in zip(valeurs, largeurs):
                texte = "" if valeur is None else str(valeur)
                self.canvas.drawString(x + 2, self.y, texte[:max(3, int(largeur / (taille * 0.52)))])
                x += largeur
            self.y -= pas
        self.y -= 8

    def taches(self) -> None:
        colonnes = list(self.rapport.colonnes)
        if not colonnes:
            return
        largeur = self.largeur - 2 * self.marge
        poids = {"cle": 0.7, "nom": 3.2, "type": 1.0, "debut": 1.2, "fin": 1.2,
                 "duree": 0.8, "avancement": 1.0, "responsable": 1.6, "cout": 1.1,
                 "cout_saisi": 1.1, "taux": 1.1, "montant": 1.1}
        total = sum(poids.get(colonne, 1.0) for colonne in colonnes)
        largeurs = [largeur * poids.get(colonne, 1.0) / total for colonne in colonnes]
        lignes = [[ligne.valeurs.get(colonne) for colonne in colonnes]
                  for ligne in self.rapport.lignes]
        if not lignes:
            self.titre("Tâches", 13)
            self.paragraphe("Aucune tâche sur cette période.")
            return
        self._tableau([LIBELLES.get(colonne, colonne) for colonne in colonnes], lignes,
                      largeurs, "Tâches")
        if self.rapport.totaux:
            resume = [f"{self.rapport.totaux.get('lignes', 0)} ligne(s)"]
            if "duree" in self.rapport.totaux:
                resume.append(f"durée {self.rapport.totaux['duree']:g} j")
            if "avancement_moyen" in self.rapport.totaux:
                resume.append(f"avancement moyen {self.rapport.totaux['avancement_moyen']:g} %")
            self.paragraphe(" · ".join(resume))

    def ressources(self) -> None:
        if not self.ressources_donnees:
            self.titre("Ressources", 13)
            self.paragraphe("Aucune ressource fournie à ce rapport.")
            return
        lignes = []
        for ressource in self.ressources_donnees:
            donnees = ressource if isinstance(ressource, dict) else ressource.vers_dict()
            lignes.append([donnees.get("nom") or donnees.get("cle"), donnees.get("role"),
                           donnees.get("courriel")])
        largeur = self.largeur - 2 * self.marge
        self._tableau(["Nom", "Rôle", "Courriel"], lignes,
                      [largeur * 0.4, largeur * 0.3, largeur * 0.3], "Ressources")

    def calendrier(self) -> None:
        self.titre("Calendrier", 13)
        if not self.calendrier_donnees:
            self.paragraphe("Aucun calendrier fourni : les jours ouvrés ne sont pas affirmés.")
            return
        donnees = self.calendrier_donnees
        if hasattr(donnees, "vers_dict"):
            donnees = donnees.vers_dict()
        semaine = donnees.get("semaine") or donnees.get("week") or {}
        anglais = {"lundi": "monday", "mardi": "tuesday", "mercredi": "wednesday",
                   "jeudi": "thursday", "vendredi": "friday", "samedi": "saturday",
                   "dimanche": "sunday"}
        ouverts = [nom.capitalize() for nom in anglais
                   if semaine.get(nom) or semaine.get(anglais[nom])]
        self.paragraphe(f"Jours travaillés : {', '.join(ouverts) or 'aucun'}", discret=False)
        feries = donnees.get("feries") or donnees.get("holidays") or []
        self.paragraphe(f"Jours fériés : {', '.join(str(valeur) for valeur in feries) or 'aucun'}",
                        discret=False)
        self.y -= 6

    def diagramme(self) -> None:
        self.titre("Diagramme", 13)
        lignes = [ligne.valeurs for ligne in self.rapport.lignes if ligne.valeurs.get("debut")]
        if not lignes:
            self.paragraphe("Aucune tâche datée : pas de diagramme.")
            return
        debuts = [_date(ligne.get("debut"), "début de tâche") for ligne in lignes]
        depart = min(valeur for valeur in debuts if valeur)
        fins = []
        for ligne, debut in zip(lignes, debuts):
            if debut:
                fins.append(debut + timedelta(days=max(float(ligne.get("duree") or 0), 1)))
        arrivee = max(fins)
        jours = max(1, (arrivee - depart).days)
        colonne = 130
        place = self.largeur - 2 * self.marge - colonne - 10
        # L'échelle choisie est une densité : le diagramme occupe la page quand la
        # plage est courte, et se resserre quand elle est longue.
        densite = 12.0 * (self.options.echelle / 100)
        echelle_px = min(densite, place / jours)
        if jours * densite > place:
            self.paragraphe(
                f"Échelle réduite à {echelle_px:.2f} px/jour pour tenir dans la page.")
        ligne_hauteur = max(9.0, 10.0 * (self.options.echelle / 100))
        hauteur_bloc = len(lignes) * ligne_hauteur + 22
        if self.y - hauteur_bloc < self.marge:
            self.nouvelle_page()
        base = self.y
        # Repères de temps : une ligne tous les sept jours, une date quand la place
        # le permet.
        self.canvas.setFont("Helvetica", 6.5)
        self.canvas.setStrokeGray(COULEURS["bord"])
        rang = 0
        while rang * 7 <= jours:
            x = self.marge + colonne + rang * 7 * echelle_px
            self.canvas.line(x, base + 6, x, base + 6 - hauteur_bloc)
            if echelle_px * 7 >= 34:
                self.canvas.setFillGray(COULEURS["discret"])
                self.canvas.drawString(x + 2, base + 8,
                                       (depart + timedelta(days=rang * 7)).strftime("%d/%m"))
            rang += 1
        self.canvas.setFont("Helvetica", 7.5)
        for rang, (ligne, debut) in enumerate(zip(lignes, debuts)):
            y = base - rang * ligne_hauteur
            self.canvas.setFillGray(COULEURS["texte"])
            self.canvas.drawString(self.marge, y, str(ligne.get("nom") or ligne.get("cle"))[:26])
            if not debut:
                continue
            x = self.marge + colonne + (debut - depart).days * echelle_px
            type_ = str(ligne.get("type") or "tache")
            duree = max(float(ligne.get("duree") or 0), 1)
            if type_ == "jalon":
                self.canvas.setFillColorRGB(*COULEURS["jalon"])
                self.canvas.circle(x, y + 2, 3, fill=1, stroke=0)
                continue
            largeur_barre = max(2.0, duree * echelle_px)
            self.canvas.setFillColorRGB(*(COULEURS["groupe"] if type_ == "groupe"
                                          else COULEURS["tache"]))
            hauteur_barre = 4 if type_ == "groupe" else 7
            self.canvas.rect(x, y - 1, largeur_barre, hauteur_barre, fill=1, stroke=0)
            if type_ != "groupe" and float(ligne.get("avancement") or 0) > 0:
                part = min(100.0, float(ligne.get("avancement") or 0)) / 100
                self.canvas.setFillColorRGB(*COULEURS["realise"])
                self.canvas.rect(x, y - 1, largeur_barre * part, 3, fill=1, stroke=0)
        self.y = base - hauteur_bloc - 8
        self.paragraphe(f"Échelle {echelle_px:.2f} px par jour, du {depart} au {arrivee}.")

    # --- assemblage ------------------------------------------------------
    def composer(self) -> tuple[bytes, int]:
        self.entete()
        for section in self.options.sections:
            getattr(self, section)()
        self.pied()
        pages = self.canvas.getPageNumber()
        self.canvas.showPage()
        self.canvas.save()
        return self.tampon.getvalue(), pages


def _construire(rapport, options_lues, ressources, calendrier, total=None) -> tuple[bytes, int]:
    return _Redacteur(rapport, options_lues, ressources, calendrier, total).composer()


def generer(rapport: projection.Rapport, options_lues: OptionsPdf, *,
            ressources=(), calendrier=None) -> DocumentPdf:
    """Document PDF reproductible, avec pagination et diagramme à l'échelle."""
    if not isinstance(rapport, projection.Rapport):
        raise ContratInvalide("rapport PDF : rapport G05 attendu")
    options_lues = options(options_lues)
    invariant = rl_config.invariant
    rl_config.invariant = 1
    try:
        _, pages = _construire(rapport, options_lues, ressources, calendrier)
        contenu, pages = _construire(rapport, options_lues, ressources, calendrier, pages)
    finally:
        rl_config.invariant = invariant
    avertissements = list(rapport.avertissements)
    if rapport.sans_donnees:
        avertissements.append("rapport sans ligne : le PDF le dit section par section")
    if not options_lues.pagination:
        avertissements.append("pagination désactivée : les pages ne sont pas numérotées")
    return DocumentPdf(titre=rapport.titre, revision=rapport.revision,
                       empreinte=rapport.empreinte,
                       sha256=hashlib.sha256(contenu).hexdigest(),
                       sections=options_lues.sections, format=options_lues.format,
                       orientation=options_lues.orientation, pages=pages,
                       octets=len(contenu), contenu=contenu,
                       avertissements=tuple(avertissements))
