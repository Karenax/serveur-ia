"""Recette du protocole de comparaison (GAN-A08).

Chaque test verrouille une clause de la carte :

* deux collectes du meme scenario donnent la meme projection ;
* une date, une dependance ou une allocation alteree produit un ecart localise ;
* les differences de mise en forme et de vue ne sont pas des ecarts ;
* la comparaison entre applications se fait par nom ;
* la collecte refuse une zone de production.

Execution, depuis n'importe quel dossier, avec un interpreteur du poste :

    toolchain/build-python/Scripts/python.exe -m unittest discover -s agent/tests/gantt/reference -v

ou, sans decouverte :

    toolchain/build-python/Scripts/python.exe agent/tests/gantt/reference/recette.py
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))

import collecte
import comparaison
import projection

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "gantt"
PLANIFICATION = FIXTURES / "scheduling"
RESSOURCES = FIXTURES / "resources"

M3 = PLANIFICATION / "m3-fs-weekend-sortie.gan"
R4 = RESSOURCES / "r4-cout-manuel-sortie.gan"
R2 = RESSOURCES / "r2-absence-sortie.gan"
M16 = PLANIFICATION / "m16-ferie-mois1-sortie.gan"
M22 = PLANIFICATION / "m22-samedi-travaille-sortie.gan"

UID_T0 = "c10c3bab5937412c829c2fdd4bcb062a"
UID_T1 = "9b92327d15bd454a89e58b1939ba47de"


def sans_source(projete: dict) -> dict:
    """Copie sans les metadonnees de collecte (nom, taille, empreinte)."""
    copie = dict(projete)
    copie.pop("source", None)
    return copie


class FichierTemporaire:
    """Ecrit une variante textuelle d'un fichier .gan dans un dossier temporaire."""

    def __init__(self, source: Path, remplacements: list[tuple[str, str]]):
        self.source = source
        self.remplacements = remplacements

    def __enter__(self) -> Path:
        contenu = self.source.read_text(encoding="utf-8")
        for ancien, nouveau in self.remplacements:
            if ancien not in contenu:
                raise AssertionError(f"motif absent de {self.source.name} : {ancien!r}")
            contenu = contenu.replace(ancien, nouveau)
        self._dossier = tempfile.TemporaryDirectory(prefix="kiara-a08-")
        chemin = Path(self._dossier.name) / self.source.name
        chemin.write_text(contenu, encoding="utf-8", newline="")
        return chemin

    def __exit__(self, *_):
        self._dossier.cleanup()


class ProjectionTest(unittest.TestCase):
    def test_deux_projections_du_meme_fichier_sont_identiques(self):
        premier = projection.depuis_gan(M3)
        second = projection.depuis_gan(M3)
        self.assertEqual(projection.serialiser(premier), projection.serialiser(second))
        self.assertEqual(projection.empreinte(premier), projection.empreinte(second))

    def test_deux_collectes_du_meme_scenario_donnent_la_meme_projection(self):
        with tempfile.TemporaryDirectory(prefix="kiara-a08-collecte-") as racine:
            premiere = collecte.preparer(M3, "scenario-a", racine)
            seconde = collecte.preparer(M3, "scenario-b", racine)
            # Meme planning, deux dossiers : l'empreinte du planning est egale,
            # celle de la collecte ne l'est pas forcement (nom de fichier).
            self.assertEqual(premiere["empreinte_planning"], seconde["empreinte_planning"])
            self.assertTrue(Path(premiere["consigne"]).is_file())

    def test_collecte_refuse_une_zone_de_production(self):
        with tempfile.TemporaryDirectory(prefix="kiara-a08-refus-") as racine:
            interdite = Path(racine) / "backend" / "collecte"
            with self.assertRaises(collecte.CollecteRefusee):
                collecte.preparer(M3, "scenario", interdite)

    def test_collecte_complete_sans_ecart(self):
        with tempfile.TemporaryDirectory(prefix="kiara-a08-boucle-") as racine:
            preparee = collecte.preparer(M3, "boucle", racine)
            dossier = Path(preparee["dossier"])
            resultat = collecte.enregistrer("boucle", dossier / "entree.gan", racine)
            self.assertEqual(resultat["ecarts"], [])
            self.assertIn("Aucun ecart", resultat["rapport"])
            self.assertTrue((dossier / "ecarts.json").is_file())


class FinAfficheeTest(unittest.TestCase):
    def test_fin_inclusive_sur_weekend(self):
        projet = projection.depuis_gan(M3)
        taches = {tache["nom"]: tache for tache in projet["taches"]}
        # Mesure A07 : le CSV exporte ecrit 30/11 pour 27/11 + 2 jours ouvres.
        self.assertEqual(taches["t0"]["fin_affichee"], "2026-11-30")
        self.assertEqual(taches["t1"]["fin_affichee"], "2026-12-02")

    def test_jour_ferie_decale_la_fin(self):
        projet = projection.depuis_gan(M16)
        self.assertEqual(projet["calendrier"]["feries"], ["2026-11-25"])
        taches = {tache["nom"]: tache for tache in projet["taches"]}
        # 23, 24, 26, 27 : le 25 est ferie.
        self.assertEqual(taches["t0"]["fin_affichee"], "2026-11-27")

    def test_samedi_travaille(self):
        projet = projection.depuis_gan(M22)
        self.assertTrue(projet["calendrier"]["semaine"]["samedi"])
        taches = {tache["nom"]: tache for tache in projet["taches"]}
        self.assertEqual(taches["t0"]["fin_affichee"], "2026-11-28")


class EcartLocaliseTest(unittest.TestCase):
    def test_ordre_des_taches_sans_effet(self):
        racine = ElementTree.fromstring(M3.read_bytes())
        conteneur = racine.find("tasks")
        taches = conteneur.findall("task")
        for tache in taches:
            conteneur.remove(tache)
        for tache in reversed(taches):
            conteneur.append(tache)
        with tempfile.TemporaryDirectory(prefix="kiara-a08-ordre-") as dossier:
            variante = Path(dossier) / "ordre.gan"
            variante.write_bytes(ElementTree.tostring(racine, encoding="utf-8",
                                                      xml_declaration=True))
            self.assertNotEqual(M3.read_bytes(), variante.read_bytes())
            self.assertEqual(sans_source(projection.depuis_gan(M3)),
                             sans_source(projection.depuis_gan(variante)))

    def test_date_alteree_ecart_localise(self):
        with FichierTemporaire(M3, [('start="2026-12-01"', 'start="2026-12-02"')]) as variante:
            ecarts = comparaison.comparer(projection.depuis_gan(M3),
                                          projection.depuis_gan(variante))
        chemins = {ecart["chemin"] for ecart in ecarts}
        self.assertEqual(chemins, {f"taches/{UID_T1}/debut",
                                   f"taches/{UID_T1}/fin_affichee"})
        classes = {ecart["chemin"]: ecart["classe"] for ecart in ecarts}
        self.assertEqual(classes[f"taches/{UID_T1}/debut"], "date")
        self.assertEqual(classes[f"taches/{UID_T1}/fin_affichee"], "date_derivee")

    def test_dependance_alteree_ecart_localise(self):
        with FichierTemporaire(M3, [('type="2"', 'type="3"')]) as variante:
            ecarts = comparaison.comparer(projection.depuis_gan(M3),
                                          projection.depuis_gan(variante))
        self.assertEqual(len(ecarts), 1, comparaison.rapport(ecarts))
        self.assertEqual(ecarts[0]["chemin"], f"liens/{UID_T0}->{UID_T1}/type")
        self.assertEqual(projection.depuis_gan(M3)["liens"][0]["fermete"], "forte")
        self.assertEqual(ecarts[0]["classe"], "dependance")
        self.assertEqual((ecarts[0]["gauche"], ecarts[0]["droite"]), (2, 3))

    def test_allocation_alteree_ecart_localise(self):
        with FichierTemporaire(R4, [('load="50.0"', 'load="25.0"')]) as variante:
            ecarts = comparaison.comparer(projection.depuis_gan(R4),
                                          projection.depuis_gan(variante))
        self.assertEqual(len(ecarts), 1, comparaison.rapport(ecarts))
        self.assertEqual(ecarts[0]["chemin"], f"affectations/{UID_T0}->res:1/charge")
        self.assertEqual(ecarts[0]["classe"], "allocation")
        self.assertAlmostEqual(ecarts[0]["droite"], 25.0)

    def test_absence_alteree_ecart_localise(self):
        with FichierTemporaire(R2, [('end="2026-11-25"', 'end="2026-11-26"')]) as variante:
            ecarts = comparaison.comparer(projection.depuis_gan(R2),
                                          projection.depuis_gan(variante))
        self.assertEqual(len(ecarts), 1, comparaison.rapport(ecarts))
        self.assertEqual(ecarts[0]["chemin"], "absences/res:0->2026-11-23/fin")
        self.assertEqual(ecarts[0]["classe"], "allocation")

    def test_difference_de_format_est_signalee(self):
        projet = projection.depuis_gan(M3)
        autre = dict(projet, format="autre.format/9")
        ecarts = comparaison.comparer(projet, autre)
        self.assertEqual(len(ecarts), 1)
        self.assertEqual(ecarts[0]["chemin"], "format")


class DifferencesXmlTest(unittest.TestCase):
    def test_vue_et_metadonnees_ne_sont_pas_des_ecarts(self):
        remplacements = [
            ('view-date="2026-11-24"', 'view-date="2027-01-05"'),
            ('version="3.3.3330"', 'version="3.4.1"'),
            ('locale="fr_FR"', 'locale="en_US"'),
            ('gantt-divider-location="351"', 'gantt-divider-location="400"'),
            ('width="200"', 'width="320"'),
            ('<description/>', '<description>variante de mise en forme</description>'),
            ('zooming-state="default:2"', 'zooming-state="default:5"'),
            ('<previous/>', '<previous><etat/></previous>'),
        ]
        with FichierTemporaire(M3, remplacements) as variante:
            self.assertEqual(projection.differences_xml(M3, variante), [])
            self.assertEqual(sans_source(projection.depuis_gan(M3)),
                             sans_source(projection.depuis_gan(variante)))

    def test_ordre_des_attributs_sans_effet(self):
        racine = ElementTree.fromstring(M3.read_bytes())
        for element in racine.iter():
            attributs = list(element.attrib.items())
            if not attributs:
                continue
            element.attrib.clear()
            for nom, valeur in reversed(attributs):
                element.set(nom, valeur)
        with tempfile.TemporaryDirectory(prefix="kiara-a08-attributs-") as dossier:
            variante = Path(dossier) / "attributs.gan"
            variante.write_bytes(ElementTree.tostring(racine, encoding="utf-8",
                                                      xml_declaration=True))
            self.assertEqual(projection.differences_xml(M3, variante), [])
            self.assertEqual(sans_source(projection.depuis_gan(M3)),
                             sans_source(projection.depuis_gan(variante)))

    def test_une_vraie_difference_reste_signalee(self):
        with FichierTemporaire(M3, [('start="2026-12-01"', 'start="2026-12-02"')]) as variante:
            differences = projection.differences_xml(M3, variante)
        self.assertEqual(len(differences), 1)
        self.assertEqual(differences[0]["chemin"], "project/tasks/task[2]/@start")


class ComparaisonEntreApplicationsTest(unittest.TestCase):
    def _projection_kiara(self, projet: dict) -> dict:
        """Meme planning, identifiants Kiara : UUID propres et origine kiara."""
        copie = json.loads(projection.serialiser(projet))
        renommage = {UID_T0: "kiara-t0", UID_T1: "kiara-t1"}
        for tache in copie["taches"]:
            tache["cle"] = renommage.get(tache["cle"], tache["cle"])
        for lien in copie["liens"]:
            lien["predecesseur"] = renommage.get(lien["predecesseur"], lien["predecesseur"])
            lien["successeur"] = renommage.get(lien["successeur"], lien["successeur"])
        for affectation in copie["affectations"]:
            affectation["tache"] = renommage.get(affectation["tache"], affectation["tache"])
        copie["origine"] = "kiara"
        return projection.depuis_json(copie)

    def test_meme_planning_malgre_des_identifiants_differents(self):
        reference = projection.depuis_gan(M3)
        kiara = self._projection_kiara(reference)
        self.assertEqual(comparaison.comparer(reference, kiara, identite="nom"), [])
        self.assertNotEqual(comparaison.comparer(reference, kiara, identite="cle"), [])

    def test_date_alteree_cote_kiara_ecart_localise(self):
        reference = projection.depuis_gan(M3)
        documents = json.loads(projection.serialiser(self._projection_kiara(reference)))
        for tache in documents["taches"]:
            if tache["nom"] == "t1":
                tache["debut"] = "2026-12-03"
                tache["fin_affichee"] = "2026-12-04"
        kiara = projection.depuis_json(documents)
        ecarts = comparaison.comparer(reference, kiara, identite="nom")
        self.assertEqual({ecart["chemin"] for ecart in ecarts},
                         {"taches/t1/debut", "taches/t1/fin_affichee"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
