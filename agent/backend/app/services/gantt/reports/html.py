"""Rapport HTML autonome (GAN-G07).

Le rapport est un fichier unique : styles dans une balise `style`, diagramme en
SVG en ligne, aucune police, image ni script distant. Il s'ouvre donc hors réseau
et reste lisible des années après l'envoi.

Trois règles :

* tout texte venu du planning est échappé, y compris dans les attributs, et aucun
  lien fourni par l'utilisateur n'est rendu : un nom de tâche ne peut pas devenir
  du balisage ;
* deux générations du même rapport donnent les mêmes octets ; la référence ne
  garantit pas cette reproductibilité pour le HTML (écart A07-7) ;
* le document dit ce qu'il ne contient pas : une section absente n'est pas une
  section vide, et un calendrier non fourni est nommé.
"""
from __future__ import annotations

import hashlib
import html
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..domain import ContratInvalide
from . import projection

SECTIONS = ("synthese", "taches", "ressources", "calendrier", "diagramme")
THEMES = ("clair", "sombre")
LIBELLES = {"cle": "N°", "nom": "Tâche", "type": "Type", "debut": "Début", "fin": "Fin",
            "duree": "Durée", "avancement": "Avancement", "responsable": "Responsable",
            "cout": "Coût", "cout_saisi": "Coût saisi", "taux": "Taux", "montant": "Montant"}
JOURS = (("lundi", "Lundi"), ("mardi", "Mardi"), ("mercredi", "Mercredi"),
         ("jeudi", "Jeudi"), ("vendredi", "Vendredi"), ("samedi", "Samedi"),
         ("dimanche", "Dimanche"))
# Le contrat B06 nomme les jours en français ; certaines sources emploient
# l'anglais. Le rapport lit les deux au lieu d'afficher une semaine vide.
EN_ANGLAIS = {"lundi": "monday", "mardi": "tuesday", "mercredi": "wednesday",
              "jeudi": "thursday", "vendredi": "friday", "samedi": "saturday",
              "dimanche": "sunday"}

PALETTE = {
    "clair": {"fond": "#ffffff", "carte": "#f6f7f9", "texte": "#1c2026", "discret": "#5c626b",
              "bord": "#d8dbe0", "lien": "#1f4f8f", "tache": "#3a6ec4", "realise": "#204a94",
              "groupe": "#464c56", "jalon": "#a86018", "grille": "#e2e2e2"},
    "sombre": {"fond": "#15181d", "carte": "#1e232a", "texte": "#e8eaee", "discret": "#a8b0ba",
               "bord": "#333a44", "lien": "#8fb4ef", "tache": "#6c9ce0", "realise": "#3c6cb4",
               "groupe": "#9aa2ad", "jalon": "#d08a3c", "grille": "#2e343d"},
}


@dataclass(frozen=True)
class OptionsRapport:
    sections: tuple[str, ...] = SECTIONS
    theme: str = "clair"

    def vers_dict(self) -> dict:
        return {"sections": list(self.sections), "theme": self.theme}


@dataclass(frozen=True)
class Document:
    titre: str
    revision: int
    empreinte: str
    sha256: str
    theme: str
    sections: tuple[str, ...]
    octets: int
    contenu: str
    avertissements: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"titre": self.titre, "revision": self.revision, "empreinte": self.empreinte,
                "sha256": self.sha256, "theme": self.theme,
                "sections": list(self.sections), "octets": self.octets,
                "avertissements": list(self.avertissements)}


def options(donnees) -> OptionsRapport:
    """Options lues d'un dictionnaire, avec refus des champs inconnus."""
    if donnees is None:
        return OptionsRapport()
    if isinstance(donnees, OptionsRapport):
        donnees = donnees.vers_dict()
    if not isinstance(donnees, dict):
        raise ContratInvalide("rapport HTML : options attendues sous forme de dictionnaire")
    inconnus = set(donnees) - {"sections", "theme"}
    if inconnus:
        raise ContratInvalide(f"rapport HTML : champs inconnus {sorted(inconnus)}")
    theme = str(donnees.get("theme", "clair"))
    if theme not in THEMES:
        raise ContratInvalide(
            f"rapport HTML : thème {theme!r} inconnu, attendu {', '.join(THEMES)}")
    sections = tuple(donnees["sections"] if "sections" in donnees else SECTIONS)
    if not sections:
        raise ContratInvalide("rapport HTML : au moins une section")
    inconnues = [section for section in sections if section not in SECTIONS]
    if inconnues:
        raise ContratInvalide(f"rapport HTML : sections inconnues {inconnues}, "
                              f"attendu {', '.join(SECTIONS)}")
    return OptionsRapport(sections=sections, theme=theme)


def _texte(valeur) -> str:
    """Échappement de tout texte venu du planning, sauts de ligne conservés."""
    if valeur is None:
        return ""
    propre = "".join(car for car in str(valeur) if car in "\n\t" or ord(car) >= 32)
    return html.escape(propre, quote=True)


def _date(valeur, ou: str) -> date | None:
    if valeur in (None, ""):
        return None
    try:
        return date.fromisoformat(str(valeur)[:10])
    except ValueError as erreur:
        raise ContratInvalide(f"rapport HTML : {ou} n'est pas une date ISO ({valeur!r})") from erreur


def _jour(valeur: date | None) -> str:
    return valeur.strftime("%d/%m/%Y") if valeur else "—"


def _style(theme: str) -> str:
    couleurs = PALETTE[theme]
    regles = "\n".join(f"  --{nom}: {valeur};" for nom, valeur in couleurs.items())
    return f""":root {{
{regles}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 24px; background: var(--fond); color: var(--texte);
  font-family: "Segoe UI", Roboto, Helvetica, Arial, sans-serif; font-size: 15px;
  line-height: 1.45; }}
h1 {{ font-size: 1.5rem; margin: 0 0 0.2rem; }}
h2 {{ font-size: 1.15rem; margin: 2rem 0 0.6rem; }}
p, li, td, th {{ color: var(--texte); }}
.entete {{ border-bottom: 2px solid var(--bord); padding-bottom: 0.8rem; }}
.discret {{ color: var(--discret); font-size: 0.85rem; margin: 0; }}
table {{ border-collapse: collapse; width: 100%; background: var(--carte); }}
caption {{ text-align: left; color: var(--discret); font-size: 0.85rem; padding-bottom: 0.35rem; }}
th, td {{ border: 1px solid var(--bord); padding: 0.35rem 0.5rem; text-align: left;
  vertical-align: top; }}
th {{ font-weight: 600; }}
tfoot td {{ font-weight: 600; }}
dl {{ display: grid; grid-template-columns: minmax(140px, 220px) 1fr; gap: 0.35rem 1rem;
  margin: 0; }}
dt {{ color: var(--discret); }}
dd {{ margin: 0; }}
figure {{ margin: 0; }}
figcaption {{ color: var(--discret); font-size: 0.85rem; padding-top: 0.35rem; }}
.avis {{ color: var(--discret); font-style: italic; }}
.barre {{ display: flex; gap: 1rem; flex-wrap: wrap; padding: 0.5rem 0 0; font-size: 0.85rem; }}
@media print {{
  body {{ padding: 0; background: #fff; color: #000; }}
  .barre {{ display: none; }}
  h2 {{ break-after: avoid; }}
  tr {{ break-inside: avoid; }}
  figure {{ break-inside: avoid; }}
}}"""


def _entete(rapport: projection.Rapport, sections, theme: str) -> str:
    periode = "Tout le planning"
    if rapport.periode.get("debut") or rapport.periode.get("fin"):
        periode = (f"Du {_texte(rapport.periode.get('debut') or '…')} "
                   f"au {_texte(rapport.periode.get('fin') or '…')}")
    liens = " ".join(
        f'<a href="#{section}">{_texte(nom)}</a>'
        for section, nom in (("synthese", "Synthèse"), ("taches", "Tâches"),
                             ("ressources", "Ressources"), ("calendrier", "Calendrier"),
                             ("diagramme", "Diagramme")) if section in sections)
    return f"""<header class="entete">
  <h1>{_texte(rapport.titre)}</h1>
  <p class="discret">{periode} · révision {rapport.revision} · empreinte {_texte(rapport.empreinte[:12])}
    · {len(rapport.lignes)} ligne(s)</p>
  <nav class="barre" aria-label="Sections">{liens}</nav>
</header>"""


def _synthese(rapport: projection.Rapport) -> str:
    lignes = [ligne.valeurs for ligne in rapport.lignes]
    types = {}
    for ligne in lignes:
        cle = str(ligne.get("type") or "tache")
        types[cle] = types.get(cle, 0) + 1
    duree = sum(float(ligne.get("duree") or 0) for ligne in lignes)
    avancements = [float(ligne.get("avancement") or 0) for ligne in lignes]
    moyenne = round(sum(avancements) / len(avancements), 2) if avancements else 0.0
    debuts = sorted(str(ligne.get("debut")) for ligne in lignes if ligne.get("debut"))
    paires = [
        ("Lignes", len(lignes)),
        ("Tâches", types.get("tache", 0)),
        ("Groupes", types.get("groupe", 0)),
        ("Jalons", types.get("jalon", 0)),
        ("Durée cumulée", f"{duree:g} j"),
        ("Avancement moyen", f"{moyenne:g} %"),
        ("Premier début", debuts[0] if debuts else "—"),
    ]
    if rapport.colonnes_masquees:
        paires.append(("Colonnes masquées", ", ".join(rapport.colonnes_masquees)))
    corps = "\n".join(f"    <dt>{_texte(nom)}</dt><dd>{_texte(valeur)}</dd>"
                      for nom, valeur in paires)
    return f"""<section id="synthese">
  <h2>Synthèse</h2>
  <dl>
{corps}
  </dl>
</section>"""


def _taches(rapport: projection.Rapport) -> str:
    colonnes = rapport.colonnes
    entetes = "".join(f'<th scope="col">{_texte(LIBELLES.get(colonne, colonne))}</th>'
                      for colonne in colonnes)
    lignes = []
    for ligne in rapport.lignes:
        cellules = "".join(f"<td>{_texte(ligne.valeurs.get(colonne))}</td>"
                           for colonne in colonnes)
        lignes.append(f"      <tr>{cellules}</tr>")
    if not lignes:
        return ('<section id="taches">\n  <h2>Tâches</h2>\n'
                '  <p class="avis">Aucune tâche sur cette période.</p>\n</section>')
    pied = ""
    if rapport.totaux:
        cellules = []
        for colonne in colonnes:
            if colonne == "duree" and "duree" in rapport.totaux:
                cellules.append(f"<td>{_texte(rapport.totaux['duree'])} j</td>")
            elif colonne == "avancement" and "avancement_moyen" in rapport.totaux:
                cellules.append(f"<td>{_texte(rapport.totaux['avancement_moyen'])} %</td>")
            elif colonne == "cle":
                cellules.append(f"<td>{_texte(rapport.totaux.get('lignes', 0))}</td>")
            else:
                cellules.append("<td></td>")
        pied = f"\n    <tfoot>\n      <tr>{''.join(cellules)}</tr>\n    </tfoot>"
    return f"""<section id="taches">
  <h2>Tâches</h2>
  <table>
    <caption>Lignes de la projection, dans l'ordre du rapport.</caption>
    <thead>
      <tr>{entetes}</tr>
    </thead>
    <tbody>
{chr(10).join(lignes)}
    </tbody>{pied}
  </table>
</section>"""


def _ressources(ressources) -> str:
    if not ressources:
        return ('<section id="ressources">\n  <h2>Ressources</h2>\n'
                '  <p class="avis">Aucune ressource fournie à ce rapport.</p>\n</section>')
    lignes = []
    for ressource in ressources:
        donnees = ressource if isinstance(ressource, dict) else ressource.vers_dict()
        lignes.append(
            "      <tr>"
            f"<td>{_texte(donnees.get('nom') or donnees.get('cle'))}</td>"
            f"<td>{_texte(donnees.get('role'))}</td>"
            f"<td>{_texte(donnees.get('courriel'))}</td>"
            "</tr>")
    return f"""<section id="ressources">
  <h2>Ressources</h2>
  <table>
    <caption>Ressources du projet, sans charge calculée.</caption>
    <thead>
      <tr><th scope="col">Nom</th><th scope="col">Rôle</th><th scope="col">Courriel</th></tr>
    </thead>
    <tbody>
{chr(10).join(lignes)}
    </tbody>
  </table>
</section>"""


def _calendrier(calendrier) -> str:
    if not calendrier:
        return ('<section id="calendrier">\n  <h2>Calendrier</h2>\n'
                '  <p class="avis">Aucun calendrier fourni : les jours ouvrés ne sont pas '
                'affirmés.</p>\n</section>')
    if hasattr(calendrier, "vers_dict"):
        calendrier = calendrier.vers_dict()
    semaine = calendrier.get("semaine") or calendrier.get("week") or {}
    ouverts = [nom for cle, nom in JOURS
               if semaine.get(cle) or semaine.get(EN_ANGLAIS[cle])]
    feries = calendrier.get("feries") or calendrier.get("holidays") or []
    liste = ", ".join(_texte(valeur) for valeur in feries) if feries else "aucun"
    return f"""<section id="calendrier">
  <h2>Calendrier</h2>
  <dl>
    <dt>Jours travaillés</dt><dd>{_texte(', '.join(ouverts) or 'aucun')}</dd>
    <dt>Jours fériés</dt><dd>{liste}</dd>
  </dl>
</section>"""


def _diagramme(rapport: projection.Rapport, theme: str) -> str:
    couleurs = PALETTE[theme]
    lignes = [ligne.valeurs for ligne in rapport.lignes if ligne.valeurs.get("debut")]
    if not lignes:
        return ('<section id="diagramme">\n  <h2>Diagramme</h2>\n'
                '  <p class="avis">Aucune tâche datée : pas de diagramme.</p>\n</section>')
    debuts = [_date(ligne.get("debut"), "début de tâche") for ligne in lignes]
    depart = min(valeur for valeur in debuts if valeur)
    fins = []
    for ligne, debut in zip(lignes, debuts):
        if not debut:
            continue
        fins.append(debut + timedelta(days=max(float(ligne.get("duree") or 0), 1)))
    arrivee = max(fins)
    jours = max(1, (arrivee - depart).days)
    colonne = 170
    echelle = min(8.0, max(0.5, (760 - colonne) / jours))
    hauteur = 26 + len(lignes) * 22
    largeur = colonne + jours * echelle + 24
    elements = []
    for rang, (ligne, debut) in enumerate(zip(lignes, debuts)):
        y = 20 + rang * 22
        elements.append(
            f'    <text x="0" y="{y + 12}" font-size="11" fill="{couleurs["texte"]}">'
            f'{_texte(ligne.get("nom") or ligne.get("cle"))}</text>')
        if not debut:
            continue
        x = colonne + (debut - depart).days * echelle
        type_ = str(ligne.get("type") or "tache")
        duree = max(float(ligne.get("duree") or 0), 1)
        if type_ == "jalon":
            elements.append(
                f'    <polygon points="{x},{y + 5} {x + 6},{y + 11} {x},{y + 17} {x - 6},{y + 11}" '
                f'fill="{couleurs["jalon"]}"/>')
            continue
        largeur_barre = max(2.0, duree * echelle)
        couleur = couleurs["groupe"] if type_ == "groupe" else couleurs["tache"]
        hauteur_barre = 6 if type_ == "groupe" else 11
        elements.append(f'    <rect x="{x:.1f}" y="{y + 5}" width="{largeur_barre:.1f}" '
                        f'height="{hauteur_barre}" fill="{couleur}"/>')
        if type_ != "groupe" and float(ligne.get("avancement") or 0) > 0:
            part = min(100.0, float(ligne.get("avancement") or 0)) / 100
            elements.append(f'    <rect x="{x:.1f}" y="{y + 11}" '
                            f'width="{largeur_barre * part:.1f}" height="5" '
                            f'fill="{couleurs["realise"]}"/>')
    return f"""<section id="diagramme">
  <h2>Diagramme</h2>
  <figure>
    <svg viewBox="0 0 {largeur:.0f} {hauteur}" width="100%" height="{hauteur}"
         role="img" aria-label="Diagramme du planning, {len(lignes)} tâche(s)"
         style="background:{couleurs['carte']}">
{chr(10).join(elements)}
    </svg>
    <figcaption>Échelle {echelle:.2f} px par jour, du {_jour(depart)} au {_jour(arrivee)}.</figcaption>
  </figure>
</section>"""


def generer(rapport: projection.Rapport, options_lues: OptionsRapport, *,
            ressources=(), calendrier=None) -> Document:
    """Document HTML autonome, prêt à être enregistré ou envoyé."""
    if not isinstance(rapport, projection.Rapport):
        raise ContratInvalide("rapport HTML : rapport G05 attendu")
    options_lues = options(options_lues)
    avertissements = list(rapport.avertissements)
    blocs = [_entete(rapport, options_lues.sections, options_lues.theme)]
    for section in options_lues.sections:
        if section == "synthese":
            blocs.append(_synthese(rapport))
        elif section == "taches":
            blocs.append(_taches(rapport))
        elif section == "ressources":
            blocs.append(_ressources(ressources))
        elif section == "calendrier":
            blocs.append(_calendrier(calendrier))
        elif section == "diagramme":
            blocs.append(_diagramme(rapport, options_lues.theme))
    if rapport.sans_donnees:
        avertissements.append("rapport sans ligne : le document le dit section par section")
    contenu = f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_texte(rapport.titre)} · révision {rapport.revision}</title>
<style>
{_style(options_lues.theme)}
</style>
</head>
<body>
{chr(10).join(blocs)}
<p class="discret">Rapport Kiara · révision {rapport.revision} · empreinte du contenu
  {_texte(rapport.empreinte)}</p>
</body>
</html>
"""
    octets = contenu.encode("utf-8")
    empreinte = hashlib.sha256(octets).hexdigest()
    return Document(titre=rapport.titre, revision=rapport.revision,
                    empreinte=rapport.empreinte, sha256=empreinte,
                    theme=options_lues.theme, sections=options_lues.sections,
                    octets=len(octets), contenu=contenu,
                    avertissements=tuple(avertissements))


def verifier_autonomie(contenu: str) -> list[str]:
    """Dépendances distantes ou scripts trouvés dans le document, pour la recette."""
    soupcons = []
    for motif in ("http://", "https://", "<script", "<link", "src="):
        if motif in contenu:
            soupcons.append(motif)
    return soupcons
