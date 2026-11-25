"""Export d'images du planning (GAN-G06).

Une image reprend la projection de G05 et n'invente aucun contenu : les lignes,
les dates et la révision sont celles du rapport. Le profil décide du format, de la
largeur, de l'échelle, du fond, de la légende et de la hauteur d'une bande ; une
bande trop longue devient plusieurs pages, et une plage trop large est refusée en
nommant le nombre de pages plutôt que de produire un fichier illisible.

Trois règles :

* une image reproductible : deux rendus de la même révision donnent les mêmes
  octets, ce qui n'est pas vrai du PDF et du HTML de la référence (écart A07-7) ;
* une image porte sa traçabilité : titre, période, révision, empreinte et numéro
  de page, pour qu'une capture sortie d'un courriel reste attribuable ;
* le rendu PERT n'est pas proposé : A07 le relève comme greffon déclaré, sans
  export d'image mesuré, et le réseau reste lisible dans le client (F08).
"""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta

from PIL import Image, ImageDraw, ImageFont

from ..domain import ContratInvalide
from . import projection

FORMATS = ("png", "jpeg")
FONDS = {"clair": (255, 255, 255), "papier": (250, 249, 246), "sombre": (32, 36, 44)}
RENDUS = ("gantt", "charge")
RENDUS_REFUSES = {"pert": "PERT non proposé : A07 ne relève aucun export d'image PERT mesuré, "
                          "le réseau reste lisible dans le client (F08)"}
ECHELLES = (2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 20.0)
LARGEUR_MIN, LARGEUR_MAX = 480, 4000
ECHELLE_MIN, ECHELLE_MAX = 1.0, 40.0
HAUTEUR_MIN, HAUTEUR_MAX = 360, 4000
PAGES_MAX = 20
MARGE = 24
LIGNE = 26
ENTETE = 74
PIED = 34
BANDE = 60

ENCRE = {
    "clair": (28, 32, 38),
    "papier": (28, 32, 38),
    "sombre": (232, 234, 238),
}
GRILLE = {"clair": (226, 226, 226), "papier": (219, 216, 208), "sombre": (58, 64, 74)}
TACHE = (58, 110, 196)
GROUPE = (70, 76, 86)
JALON = (168, 96, 24)
REALISE = (32, 74, 148)
SURCHARGE = (186, 48, 48)
CHARGE = (82, 140, 190)
CAPACITE = (120, 124, 132)


@dataclass(frozen=True)
class ProfilImage:
    format: str = "png"
    largeur: int = 1494
    echelle: float = 4.0
    fond: str = "clair"
    legende: bool = True
    rendu: str = "gantt"
    hauteur_max: int = 1400
    pages_max: int = PAGES_MAX
    marge: int = MARGE

    def vers_dict(self) -> dict:
        return {"format": self.format, "largeur": self.largeur, "echelle": self.echelle,
                "fond": self.fond, "legende": self.legende, "rendu": self.rendu,
                "hauteur_max": self.hauteur_max, "pages_max": self.pages_max,
                "marge": self.marge}


@dataclass(frozen=True)
class Feuille:
    numero: int
    total: int
    taches: tuple[str, ...]
    contenu: bytes
    largeur: int
    hauteur: int

    def vers_dict(self) -> dict:
        return {"numero": self.numero, "total": self.total, "taches": list(self.taches),
                "octets": len(self.contenu), "largeur": self.largeur,
                "hauteur": self.hauteur}


@dataclass(frozen=True)
class Images:
    profil: ProfilImage
    titre: str
    periode: dict
    revision: int
    empreinte: str
    feuilles: tuple[Feuille, ...]
    sans_donnees: bool
    echelle_retenue: float
    avertissements: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"profil": self.profil.vers_dict(), "titre": self.titre,
                "periode": dict(self.periode), "revision": self.revision,
                "empreinte": self.empreinte, "sans_donnees": self.sans_donnees,
                "echelle_retenue": self.echelle_retenue,
                "feuilles": [feuille.vers_dict() for feuille in self.feuilles],
                "avertissements": list(self.avertissements)}


def _entier(valeur, nom: str, minimum: int, maximum: int) -> int:
    try:
        nombre = int(valeur)
    except (TypeError, ValueError) as erreur:
        raise ContratInvalide(f"image : {nom} doit être un entier ({valeur!r})") from erreur
    if not minimum <= nombre <= maximum:
        raise ContratInvalide(f"image : {nom} hors limites {minimum}–{maximum} ({nombre})")
    return nombre


def _reel(valeur, nom: str, minimum: float, maximum: float) -> float:
    try:
        nombre = float(valeur)
    except (TypeError, ValueError) as erreur:
        raise ContratInvalide(f"image : {nom} doit être un nombre ({valeur!r})") from erreur
    if not minimum <= nombre <= maximum:
        raise ContratInvalide(f"image : {nom} hors limites {minimum}–{maximum} ({nombre})")
    return nombre


def profil(donnees) -> ProfilImage:
    """Profil lu d'un dictionnaire, avec refus des champs inconnus."""
    if donnees is None:
        return ProfilImage()
    if isinstance(donnees, ProfilImage):
        donnees = donnees.vers_dict()
    if not isinstance(donnees, dict):
        raise ContratInvalide("image : profil attendu sous forme de dictionnaire")
    connus = {"format", "largeur", "echelle", "fond", "legende", "rendu",
              "hauteur_max", "pages_max", "marge"}
    inconnus = set(donnees) - connus
    if inconnus:
        raise ContratInvalide(f"image : champs inconnus {sorted(inconnus)}")
    rendu = donnees.get("rendu", "gantt")
    if rendu in RENDUS_REFUSES:
        raise ContratInvalide(f"image : {RENDUS_REFUSES[rendu]}")
    if rendu not in RENDUS:
        raise ContratInvalide(f"image : rendu {rendu!r} inconnu, attendu {', '.join(RENDUS)}")
    format_ = str(donnees.get("format", "png")).lower()
    if format_ == "jpg":
        format_ = "jpeg"
    if format_ not in FORMATS:
        raise ContratInvalide(f"image : format {format_!r} inconnu, attendu {', '.join(FORMATS)}")
    fond = str(donnees.get("fond", "clair"))
    if fond not in FONDS:
        raise ContratInvalide(f"image : fond {fond!r} inconnu, attendu {', '.join(FONDS)}")
    return ProfilImage(
        format=format_,
        largeur=_entier(donnees.get("largeur", 1494), "largeur", LARGEUR_MIN, LARGEUR_MAX),
        echelle=_reel(donnees.get("echelle", 4.0), "echelle", ECHELLE_MIN, ECHELLE_MAX),
        fond=fond,
        legende=bool(donnees.get("legende", True)),
        rendu=rendu,
        hauteur_max=_entier(donnees.get("hauteur_max", 1400), "hauteur_max",
                            HAUTEUR_MIN, HAUTEUR_MAX),
        pages_max=_entier(donnees.get("pages_max", PAGES_MAX), "pages_max", 1, PAGES_MAX),
        marge=_entier(donnees.get("marge", MARGE), "marge", 0, 120),
    )


POLICES = ("segoeui.ttf", "DejaVuSans.ttf", "arial.ttf", "liberationsans.ttf")


def _police(taille: int):
    """Police du système, pour que les accents français ne sortent pas en carrés.

    La police matricielle de Pillow ne couvre pas « é » ; on essaie donc les polices
    installées, puis on retombe sur celle de Pillow en dernier recours.
    """
    for nom in POLICES:
        try:
            return ImageFont.truetype(nom, taille)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=taille)
    except TypeError:  # Pillow antérieur à 10.1
        return ImageFont.load_default()


def _couper(dessin, texte: str, police, largeur: float) -> str:
    if dessin.textlength(texte, font=police) <= largeur:
        return texte
    coupe = texte
    while coupe and dessin.textlength(coupe + "…", font=police) > largeur:
        coupe = coupe[:-1]
    return (coupe + "…") if coupe else ""


def _date(valeur, ou: str) -> date | None:
    if valeur in (None, ""):
        return None
    try:
        return date.fromisoformat(str(valeur)[:10])
    except ValueError as erreur:
        raise ContratInvalide(f"image : {ou} n'est pas une date ISO ({valeur!r})") from erreur


def _bornes(lignes, periode: dict) -> tuple[date, date] | None:
    """Premier et dernier jour dessinés : la période demandée, sinon les tâches."""
    debuts, fins = [], []
    for ligne in lignes:
        depart = _date(ligne.get("debut"), "début de tâche")
        if not depart:
            continue
        debuts.append(depart)
        fins.append(depart + timedelta(days=max(float(ligne.get("duree") or 0), 1)))
    if not debuts:
        return None
    debut = _date(periode.get("debut"), "début de période") or min(debuts)
    fin = _date(periode.get("fin"), "fin de période") or max(fins)
    if fin <= debut:
        fin = debut + timedelta(days=1)
    return debut, fin


def _entete(dessin, profil_retenu: ProfilImage, images: dict, page: int, total: int,
            largeur: int) -> None:
    encre = ENCRE[profil_retenu.fond]
    police_titre = _police(20)
    police_detail = _police(13)
    marge = profil_retenu.marge
    dessin.text((marge, 16), _couper(dessin, images["titre"], police_titre,
                                     largeur - 2 * marge), font=police_titre, fill=encre)
    periode = images["periode"]
    detail = "Tout le planning"
    if periode.get("debut") or periode.get("fin"):
        detail = f"Du {periode.get('debut') or '…'} au {periode.get('fin') or '…'}"
    dessin.text((marge, 44), detail, font=police_detail, fill=encre)
    marque = (f"Révision {images['revision']} · empreinte {images['empreinte'][:12]} · "
              f"page {page}/{total}")
    dessin.text((largeur - marge - dessin.textlength(marque, font=police_detail), 46),
                marque, font=police_detail, fill=encre)


def _grille(dessin, profil_retenu: ProfilImage, origin: date, fin: date, x0: float,
            y0: int, hauteur: int, largeur: int, echelle: float) -> None:
    couleur = GRILLE[profil_retenu.fond]
    police = _police(11)
    encre = ENCRE[profil_retenu.fond]
    jour = origin
    while jour <= fin:
        x = x0 + (jour - origin).days * echelle
        if x > largeur - profil_retenu.marge:
            break
        dessin.line([(x, y0), (x, y0 + hauteur)], fill=couleur)
        if jour.weekday() == 0:
            dessin.text((x + 3, y0 - 15), jour.strftime("%d/%m"), font=police, fill=encre)
        jour += timedelta(days=7)


def _legende(dessin, profil_retenu: ProfilImage, y: int, largeur: int, entrees=None) -> None:
    police = _police(12)
    encre = ENCRE[profil_retenu.fond]
    x = profil_retenu.marge
    if entrees is None:
        entrees = (
            ("Tâche", TACHE, "barre"),
            ("Réalisé", REALISE, "barre"),
            ("Groupe", GROUPE, "groupe"),
            ("Jalon", JALON, "jalon"),
        )
    for libelle, couleur, forme in entrees:
        if forme == "barre":
            dessin.rectangle([(x, y + 3), (x + 22, y + 11)], fill=couleur)
        elif forme == "groupe":
            dessin.rectangle([(x, y + 6), (x + 22, y + 9)], fill=couleur)
            dessin.polygon([(x, y + 12), (x + 6, y + 6), (x + 6, y + 3), (x, y + 9)],
                           fill=couleur)
        elif forme == "ligne":
            dessin.line([(x, y + 7), (x + 22, y + 7)], fill=couleur, width=2)
        elif forme == "jalon":
            dessin.polygon([(x + 11, y), (x + 18, y + 7), (x + 11, y + 14), (x + 4, y + 7)],
                           fill=couleur)
        else:
            dessin.rectangle([(x, y + 1), (x + 14, y + 13)], fill=couleur)
        dessin.text((x + 28, y), libelle, font=police, fill=encre)
        x += 28 + dessin.textlength(libelle, font=police) + 20
        if x > largeur - profil_retenu.marge - 40:
            break


def _image(profil_retenu: ProfilImage, largeur: int, hauteur: int):
    return Image.new("RGB", (largeur, hauteur), FONDS[profil_retenu.fond])


def _encoder(image: Image.Image, profil_retenu: ProfilImage) -> bytes:
    tampon = io.BytesIO()
    if profil_retenu.format == "jpeg":
        image.save(tampon, format="JPEG", quality=92, optimize=False)
    else:
        image.save(tampon, format="PNG", optimize=False)
    return tampon.getvalue()


def _pages(lignes, hauteur_max: int, profil_retenu: ProfilImage) -> list[list]:
    if not lignes:
        return [[]]
    disponible = hauteur_max - ENTETE - PIED - (BANDE if profil_retenu.legende else 0)
    par_page = max(1, disponible // LIGNE)
    return [lignes[depart:depart + par_page] for depart in range(0, len(lignes), par_page)]


def _dessiner_gantt(rapport, profil_retenu: ProfilImage, lignes, origin, fin, page, total,
                    echelle: float) -> Image.Image:
    largeur = profil_retenu.largeur
    marge = profil_retenu.marge
    zone = largeur - 2 * marge
    colonne_nom = min(260, max(120, zone // 3))
    x0 = marge + colonne_nom
    hauteur = ENTETE + max(1, len(lignes)) * LIGNE + 30 + (BANDE if profil_retenu.legende else 0) + PIED
    image = _image(profil_retenu, largeur, hauteur)
    dessin = ImageDraw.Draw(image)
    _entete(dessin, profil_retenu, {"titre": rapport.titre, "periode": rapport.periode,
                                    "revision": rapport.revision,
                                    "empreinte": rapport.empreinte}, page, total, largeur)
    police = _police(12)
    encre = ENCRE[profil_retenu.fond]
    y = ENTETE
    _grille(dessin, profil_retenu, origin, fin, x0, y, len(lignes) * LIGNE + 4,
            largeur, echelle)
    for ligne in lignes:
        debut = _date(ligne.get("debut"), "début de tâche")
        type_ = ligne.get("type") or ("jalon" if float(ligne.get("duree") or 0) == 0
                                     else "tache")
        nom = _couper(dessin, str(ligne.get("nom") or ligne.get("cle") or "?"), police,
                      colonne_nom - 12)
        dessin.text((marge, y + 6), nom, font=police, fill=encre)
        if debut:
            x = x0 + (debut - origin).days * echelle
            duree = float(ligne.get("duree") or 0)
            if type_ == "jalon":
                dessin.polygon([(x, y + 6), (x + 7, y + 13), (x, y + 20), (x - 7, y + 13)],
                               fill=JALON)
            elif type_ == "groupe":
                largeur_barre = max(6.0, duree * echelle)
                dessin.rectangle([(x, y + 12), (x + largeur_barre, y + 15)], fill=GROUPE)
                dessin.polygon([(x, y + 18), (x + 6, y + 12), (x + 6, y + 5), (x, y + 11)],
                               fill=GROUPE)
                dessin.polygon([(x + largeur_barre, y + 18), (x + largeur_barre - 6, y + 12),
                                (x + largeur_barre - 6, y + 5), (x + largeur_barre, y + 11)],
                               fill=GROUPE)
            else:
                largeur_barre = max(3.0, duree * echelle)
                dessin.rectangle([(x, y + 7), (x + largeur_barre, y + 19)], fill=TACHE)
                avancement = float(ligne.get("avancement") or 0) / 100.0
                if avancement > 0:
                    dessin.rectangle([(x, y + 13),
                                      (x + largeur_barre * min(1.0, avancement), y + 19)],
                                     fill=REALISE)
        y += LIGNE
    if profil_retenu.legende:
        _legende(dessin, profil_retenu, y + 24, largeur)
    return image


def _dessiner_charge(rapport, profil_retenu: ProfilImage, charges, page, total,
                     echelle: float) -> Image.Image:
    largeur = profil_retenu.largeur
    marge = profil_retenu.marge
    ressources = list(charges.par_ressource.values())
    jours = list(charges.jours)
    hauteur = ENTETE + max(1, len(ressources)) * (BANDE * 2) + 30 + PIED
    image = _image(profil_retenu, largeur, hauteur)
    dessin = ImageDraw.Draw(image)
    _entete(dessin, profil_retenu, {"titre": rapport.titre, "periode": rapport.periode,
                                    "revision": rapport.revision,
                                    "empreinte": rapport.empreinte}, page, total, largeur)
    police = _police(12)
    encre = ENCRE[profil_retenu.fond]
    y = ENTETE
    if not jours:
        dessin.text((marge, y + 10), "Aucune charge sur la période.", font=police, fill=encre)
        return image
    largeur_jour = (largeur - 2 * marge) / len(jours)
    police_jour = _police(10)
    for ressource in ressources:
        dessin.text((marge, y + 4), f"{ressource.nom}", font=police, fill=encre)
        dessin.text((marge + 200, y + 4),
                    f"{ressource.total.charge:.1f} / {ressource.total.capacite:.1f}",
                    font=police, fill=encre)
        base = y + BANDE
        maximum = max([jour.charge for jour in ressource.jours] + [1.0])
        dessin.line([(marge, base), (largeur - marge, base)], fill=GRILLE[profil_retenu.fond])
        for rang, jour in enumerate(ressource.jours):
            x = marge + rang * largeur_jour
            hauteur_barre = (jour.charge / maximum) * (BANDE - 8)
            if hauteur_barre > 0:
                dessin.rectangle([(x + 1, base - hauteur_barre), (x + largeur_jour - 1, base)],
                                 fill=CHARGE)
            if jour.depassement > 0:
                dessin.rectangle([(x + 1, base - hauteur_barre),
                                  (x + largeur_jour - 1, base - hauteur_barre + 3)],
                                 fill=SURCHARGE)
            if rang % 5 == 0:
                dessin.text((x + 1, base + 2), jour.jour[8:10] + "/" + jour.jour[5:7],
                            font=police_jour, fill=encre)
        capacite = max(jour.capacite for jour in ressource.jours)
        if capacite > 0:
            ligne = base - (capacite / maximum) * (BANDE - 8)
            for depart in range(0, int(largeur - 2 * marge), 12):
                dessin.line([(marge + depart, ligne), (marge + depart + 6, ligne)],
                            fill=CAPACITE, width=2)
        y += BANDE * 2
    if profil_retenu.legende:
        _legende(dessin, profil_retenu, y + 6, largeur,
                 entrees=(("Charge", CHARGE, "couleur"), ("Capacité", CAPACITE, "ligne"),
                          ("Dépassement", SURCHARGE, "couleur")))
    return image


def generer(rapport: projection.Rapport, profil_retenu: ProfilImage, *,
            charges=None) -> Images:
    """Images paginées d'un rapport, prêtes à prévisualiser ou à imprimer."""
    if not isinstance(rapport, projection.Rapport):
        raise ContratInvalide("image : rapport G05 attendu")
    profil_retenu = profil(profil_retenu)
    if profil_retenu.rendu == "charge" and charges is None:
        raise ContratInvalide("image : charge demandée sans données de charge")
    avertissements: list[str] = []
    lignes = [dict(ligne.valeurs) for ligne in rapport.lignes]
    if rapport.rendu != profil_retenu.rendu:
        avertissements.append(
            f"rendu demandé {profil_retenu.rendu} appliqué au rapport {rapport.rendu}")

    if profil_retenu.rendu == "gantt":
        manque = [colonne for colonne in ("debut", "duree") if colonne not in rapport.colonnes]
        if manque and lignes:
            raise ContratInvalide(
                f"image : colonnes {manque} absentes de la projection, l'image serait fausse")
        bornes = _bornes(lignes, rapport.periode)
        pages = _pages(lignes, profil_retenu.hauteur_max, profil_retenu)
        if len(pages) > profil_retenu.pages_max:
            raise ContratInvalide(
                f"image : {len(pages)} pages nécessaires, {profil_retenu.pages_max} autorisées ; "
                "réduisez la plage ou augmentez la hauteur d'une page")
        origin, fin = bornes if bornes else (date(2000, 1, 1), date(2000, 1, 31))
        nombre_jours = max(1, (fin - origin).days + 1)
        zone = profil_retenu.largeur - 2 * profil_retenu.marge
        place = zone - min(260, max(120, zone // 3))
        echelle = profil_retenu.echelle
        if nombre_jours * echelle > place:
            reduite = max(0.5, place / nombre_jours)
            avertissements.append(
                f"échelle réduite de {echelle:g} à {reduite:.2f} px/jour pour tenir dans "
                f"{profil_retenu.largeur} px")
            echelle = reduite
        elif nombre_jours * echelle < place * 0.5 and lignes:
            avertissements.append(
                f"le diagramme n'occupe que {nombre_jours * echelle / place:.0%} de la largeur : "
                "augmentez l'échelle pour une image plus lisible")
        feuilles = []
        for rang, page in enumerate(pages, start=1):
            if lignes:
                image = _dessiner_gantt(rapport, profil_retenu, page, origin, fin, rang,
                                        len(pages), echelle)
            else:
                image = _image(profil_retenu, profil_retenu.largeur, 200)
                dessin = ImageDraw.Draw(image)
                _entete(dessin, profil_retenu, {"titre": rapport.titre,
                                                "periode": rapport.periode,
                                                "revision": rapport.revision,
                                                "empreinte": rapport.empreinte}, 1, 1,
                        profil_retenu.largeur)
                dessin.text((profil_retenu.marge, 110),
                            "Aucune tâche sur cette période : rien à exporter.",
                            font=_police(14), fill=ENCRE[profil_retenu.fond])
            feuilles.append(Feuille(
                numero=rang, total=len(pages),
                taches=tuple(str(ligne.get("cle")) for ligne in page),
                contenu=_encoder(image, profil_retenu),
                largeur=image.width, hauteur=image.height))
    else:
        echelle = profil_retenu.echelle
        image = _dessiner_charge(rapport, profil_retenu, charges, 1, 1, echelle)
        feuilles = [Feuille(numero=1, total=1,
                            taches=tuple(str(ligne.get("cle")) for ligne in lignes),
                            contenu=_encoder(image, profil_retenu),
                            largeur=image.width, hauteur=image.height)]
    if not lignes:
        avertissements.append("rapport sans ligne : l'image le dit au lieu de rester blanche")
    if profil_retenu.format == "jpeg":
        avertissements.append("JPEG écrit sur fond opaque, sans transparence")
    return Images(profil=profil_retenu, titre=rapport.titre, periode=dict(rapport.periode),
                  revision=rapport.revision, empreinte=rapport.empreinte,
                  feuilles=tuple(feuilles), sans_donnees=not lignes,
                  echelle_retenue=echelle, avertissements=tuple(avertissements))


def archive_impression(images: Images) -> bytes:
    """Archive des pages au format de l'impression de la référence (A07).

    Les dates des entrées sont figées : deux impressions du même rapport donnent
    la même archive, ce que le ZIP de la référence ne garantit pas.
    """
    if not isinstance(images, Images):
        raise ContratInvalide("image : objets Images attendus")
    extension = "jpg" if images.profil.format == "jpeg" else "png"
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as archive:
        for feuille in images.feuilles:
            entree = zipfile.ZipInfo(f"planning-page-{feuille.numero}.{extension}",
                                     date_time=(2020, 1, 1, 0, 0, 0))
            entree.compress_type = zipfile.ZIP_DEFLATED
            entree.external_attr = 0o644 << 16
            archive.writestr(entree, feuille.contenu)
        manifeste = zipfile.ZipInfo("impression.txt", date_time=(2020, 1, 1, 0, 0, 0))
        manifeste.compress_type = zipfile.ZIP_DEFLATED
        lignes = [f"titre : {images.titre}",
                  f"revision : {images.revision}",
                  f"empreinte : {images.empreinte}",
                  f"periode : {images.periode.get('debut') or 'tout'} → "
                  f"{images.periode.get('fin') or 'tout'}",
                  f"pages : {len(images.feuilles)}"]
        archive.writestr(manifeste, "\n".join(lignes) + "\n")
    return tampon.getvalue()
