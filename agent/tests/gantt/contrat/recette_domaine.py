"""Recette du contrat de calcul (GAN-B02).

Deux clauses de la carte sont vérifiées ici, sans dépendance :

* l'instantané témoin se sérialise sans perte de précision (aller-retour complet,
  charges décimales et taux conservés) ;
* deux implémentations peuvent partir des mêmes exemples, parce que l'ordre est
  stable, que les alertes sont nommées et que la projection produite est
  exactement celle de GAN-A08 — donc comparable à la référence.

Execution :

    toolchain/build-python/Scripts/python.exe agent/tests/gantt/contrat/recette_domaine.py
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

AGENT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(AGENT))
sys.path.insert(0, str(AGENT / "tests" / "gantt" / "reference"))

import comparaison  # noqa: E402 - local reference implementation
import projection as reference  # noqa: E402
from backend.app.services.gantt import domain  # noqa: E402

TEMOIN = Path(__file__).resolve().parent / "instantane-temoin.json"
M3 = AGENT / "tests" / "fixtures" / "gantt" / "scheduling" / "m3-fs-weekend-sortie.gan"


def temoin() -> domain.Instantane:
    return domain.Instantane.depuis_json(TEMOIN.read_text(encoding="utf-8"))


class SerialisationTest(unittest.TestCase):
    def test_aller_retour_sans_perte(self):
        instantane = temoin()
        sortie = instantane.vers_json()
        self.assertEqual(sortie, instantane.vers_json(), "sérialisation instable")
        relu = domain.Instantane.depuis_json(sortie)
        self.assertEqual(relu.empreinte(), instantane.empreinte())
        self.assertEqual(relu.vers_dict(), instantane.vers_dict())

    def test_precision_des_charges(self):
        instantane = temoin()
        self.assertEqual(instantane.affectations[0].charge, 33.333333)
        self.assertEqual(instantane.ressources[0].taux, (("standard", 40.5),))
        self.assertEqual(instantane.taches[0].cout_manuel, "1234.00")

    def test_ordre_stable(self):
        instantane = temoin()
        rangs = [tache["cle"] for tache in instantane.vers_dict()["taches"]]
        self.assertEqual(rangs, ["t-groupe", "t-jalon", "t-lot"])
        liens = [lien["predecesseur"] for lien in instantane.vers_dict()["liens"]]
        self.assertEqual(liens, ["t-lot"])
        self.assertEqual(instantane.calendrier.feries, ("2026-11-25",))

    def test_contrat_valide(self):
        self.assertEqual(temoin().valider(), ())

    def test_format_inconnu_refuse(self):
        document = json.loads(TEMOIN.read_text(encoding="utf-8"))
        document["format"] = "autre/9"
        with self.assertRaises(domain.ContratInvalide):
            domain.Instantane.depuis_dict(document)


class DatesTest(unittest.TestCase):
    def test_fin_affichee_et_fin_exclusive(self):
        calendrier = temoin().calendrier
        self.assertEqual(calendrier.fin_affichee("2026-11-27", 2), "2026-11-30")
        self.assertEqual(calendrier.fin_exclusive("2026-11-27", 2), "2026-12-01")

    def test_jour_ferie(self):
        calendrier = temoin().calendrier
        # 23, 24, 26, 27 : le 25 novembre est férié.
        self.assertEqual(calendrier.fin_affichee("2026-11-23", 4), "2026-11-27")

    def test_jalon(self):
        calendrier = temoin().calendrier
        self.assertEqual(calendrier.fin_affichee("2026-12-04", 0), "2026-12-04")

    def test_calendrier_sans_jour(self):
        calendrier = domain.Calendrier(semaine=(False,) * 7)
        self.assertIsNone(calendrier.fin_affichee("2026-11-23", 3))


class AlertesTest(unittest.TestCase):
    def _base(self, **champs) -> domain.Instantane:
        instantane = temoin()
        return domain.replace(instantane, **champs) if champs else instantane

    def codes(self, instantane: domain.Instantane) -> list[str]:
        return [alerte.code for alerte in instantane.valider()]

    def test_parent_absent(self):
        instantane = self._base(taches=tuple(
            domain.replace(tache, parent="t-inconnu") if tache.cle == "t-lot" else tache
            for tache in temoin().taches))
        self.assertIn("PARENT_INCONNU", self.codes(instantane))

    def test_cycle_de_hierarchie(self):
        taches = tuple(
            domain.replace(tache, parent="t-lot") if tache.cle == "t-groupe" else tache
            for tache in temoin().taches)
        self.assertIn("CYCLE_HIERARCHIE", self.codes(self._base(taches=taches)))

    def test_doublon_de_cle(self):
        instantane = temoin()
        taches = instantane.taches + (instantane.taches[0],)
        self.assertIn("DOUBLON_CLE", self.codes(self._base(taches=taches)))

    def test_lien_vers_tache_inconnue(self):
        liens = temoin().liens + (domain.Lien("t-fantome", "t-lot"),)
        self.assertIn("LIEN_VERS_TACHE_INCONNUE", self.codes(self._base(liens=liens)))

    def test_jalon_avec_duree_est_un_avertissement(self):
        instantane = temoin().remplacer_tache("t-jalon", duree=2)
        alertes = [alerte for alerte in instantane.valider()
                   if alerte.code == "JALON_AVEC_DUREE"]
        self.assertEqual(len(alertes), 1)
        self.assertEqual(alertes[0].gravite, "avertissement")

    def test_contrainte_inconnue(self):
        instantane = temoin().remplacer_tache(
            "t-lot", contrainte=domain.Contrainte(date="2026-11-23", code=9))
        alertes = [alerte for alerte in instantane.valider()
                   if alerte.code == "CONTRAINTE_INCONNUE"]
        self.assertEqual(alertes[0].gravite, "avertissement")

    def test_charge_negative(self):
        affectations = (domain.Affectation("t-lot", "res:1", charge=-5.0),)
        self.assertIn("CHARGE_INVALIDE", self.codes(self._base(affectations=affectations)))

    def test_absence_inversee(self):
        absences = (domain.Absence("res:1", "2026-11-30", "2026-11-27"),)
        self.assertIn("ABSENCE_INVERSEE", self.codes(self._base(absences=absences)))

    def test_affectation_orpheline(self):
        affectations = (domain.Affectation("t-fantome", "res:1"),)
        self.assertIn("AFFECTATION_ORPHELINE", self.codes(self._base(affectations=affectations)))

    def test_calendrier_sans_jour_est_bloquant(self):
        instantane = self._base(calendrier=domain.Calendrier(semaine=(False,) * 7))
        alertes = [alerte for alerte in instantane.valider()
                   if alerte.code == "CALENDRIER_SANS_JOUR"]
        self.assertEqual(alertes[0].gravite, "bloquant")

    def test_limite_de_taille(self):
        taches = tuple(domain.Tache(cle=f"t{rang}", nom=f"T{rang}")
                       for rang in range(domain.LIMITES["taches"] + 1))
        self.assertIn("LIMITE_DEPASSEE", self.codes(self._base(taches=taches)))

    def test_alertes_triees(self):
        instantane = self._base(liens=temoin().liens + (domain.Lien("t-fantome", "t-lot"),))
        chemins = [alerte.chemin for alerte in instantane.valider()]
        self.assertEqual(chemins, sorted(chemins))


class ProjectionTest(unittest.TestCase):
    def test_projection_du_temoin(self):
        instantane = temoin()
        document = instantane.vers_projection()
        self.assertEqual(document["format"], reference.FORMAT)
        self.assertEqual(document["format"], domain.PROJECTION)
        taches = {tache["cle"]: tache for tache in document["taches"]}
        self.assertEqual(taches["t-lot"]["fin_affichee"], "2026-11-27")
        self.assertTrue(taches["t-jalon"]["jalon"])

    def test_projection_comparable_a_la_reference(self):
        attendue = reference.depuis_gan(M3)
        instantane = domain.Instantane.depuis_projection(attendue)
        obtenue = instantane.vers_projection()
        self.assertEqual(comparaison.comparer(attendue, obtenue), [])
        self.assertEqual(instantane.valider(), ())

    def test_projection_json_se_relit(self):
        instantane = domain.Instantane.depuis_projection(
            reference.depuis_gan(M3))
        document = json.loads(json.dumps(instantane.vers_projection()))
        self.assertEqual(domain.Instantane.depuis_projection(document).empreinte(),
                         instantane.empreinte())


class ResultatTest(unittest.TestCase):
    def test_resultat_serialise(self):
        instantane = temoin()
        resultat = domain.Resultat(
            instantane_empreinte=instantane.empreinte(), revision=instantane.revision,
            version_moteur="0.1.0",
            taches=(domain.DateTache(cle="t-lot", debut="2026-11-23",
                                     fin_exclusive="2026-11-28",
                                     fin_affichee="2026-11-27", duree=4, jalon=False,
                                     raison="contrainte"),))
        document = json.loads(resultat.vers_json())
        self.assertEqual(document["format"], domain.RESULTAT)
        self.assertEqual(document["taches"][0]["fin_affichee"], "2026-11-27")
        self.assertEqual(document["instantane_empreinte"], instantane.empreinte())

    def test_variante_inconnue(self):
        with self.assertRaises(domain.ContratInvalide):
            domain.Resultat(instantane_empreinte="x", revision=0, version_moteur="0.1.0",
                            variante="pronostic")


if __name__ == "__main__":
    unittest.main(verbosity=2)
