"""L'inventaire `.gan` lit sans écrire et compte ce qu'il annonce (GAN-I04)."""
from pathlib import Path
import hashlib
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inventaire_gantt import main, releve, resume

FIXTURES = ROOT / 'agent/tests/fixtures/gantt'
EN_CHAINE = FIXTURES / 'scheduling/m13-chaine-3-entree.gan'
AVEC_RESSOURCES = FIXTURES / 'resources/r1-ressources-entree.gan'


def empreinte(chemin):
    return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()


class InventaireTests(unittest.TestCase):
    def test_lecture_sans_modification(self):
        avant = (empreinte(EN_CHAINE), EN_CHAINE.stat().st_mtime_ns)
        ligne = releve(EN_CHAINE)
        apres = (empreinte(EN_CHAINE), EN_CHAINE.stat().st_mtime_ns)
        self.assertEqual(avant, apres)
        self.assertEqual(ligne['sha256'], avant[0])
        self.assertEqual(ligne['cardinalites']['taches'], 3)
        self.assertEqual(ligne['cardinalites']['liens'], 2)

    def test_profil_et_constats_informationnels(self):
        ligne = releve(AVEC_RESSOURCES)
        self.assertEqual(ligne['famille'], 'ganttproject-3')
        self.assertEqual(ligne['profil'], '3.3.3330')
        self.assertEqual(ligne['cardinalites']['ressources'], 2)
        self.assertEqual(ligne['constats_a_traiter'], [])

    def test_resume_additionne_les_cardinalites(self):
        releves = [releve(EN_CHAINE), releve(AVEC_RESSOURCES)]
        rapport = resume(releves)
        self.assertEqual(rapport['fichiers'], 2)
        self.assertEqual(rapport['totaux']['taches'], 5)
        self.assertEqual(rapport['totaux']['liens'], 2)
        self.assertEqual(rapport['profils'], ['3.3.3330'])
        self.assertEqual(rapport['fichiers_avec_constat_a_traiter'], 0)
        self.assertEqual(rapport['octets'], sum(ligne['octets'] for ligne in releves))

    def test_motif_et_rapport_json(self):
        import tempfile
        with tempfile.TemporaryDirectory() as dossier:
            sortie = Path(dossier) / 'inventaire.json'
            code = main(['--json', str(sortie), str(FIXTURES / 'resources/*.gan')])
            self.assertEqual(code, 0)
            self.assertTrue(sortie.is_file())
            import json
            rapport = json.loads(sortie.read_text(encoding='utf-8'))
            self.assertGreater(rapport['resume']['fichiers'], 1)
            self.assertEqual(rapport['resume']['profils'], ['3.3.3330'])

    def test_chemin_absent_signale(self):
        import io
        import contextlib
        sortie = io.StringIO()
        with contextlib.redirect_stderr(sortie), contextlib.redirect_stdout(io.StringIO()):
            code = main([str(FIXTURES / 'aucun-fichier.gan')])
        self.assertEqual(code, 2)
        self.assertIn('Aucun fichier', sortie.getvalue())


if __name__ == '__main__':
    unittest.main()
