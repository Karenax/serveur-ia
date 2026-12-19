"""Cibles Markdown entre chevrons : chemins de poste comptés à part, liens internes inspectés."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_documentation
from check_documentation import classify, main, valid


class ClassificationTests(unittest.TestCase):
    def test_chemins_de_poste_entre_chevrons(self):
        self.assertEqual(classify("<D:/Archives/rapport.md>")[0], "poste")
        self.assertEqual(classify("</D:/KRecette/preuve.json>")[0], "poste")
        self.assertEqual(classify("<\\\\DS218\\home\\preuve.md>")[0], "poste")

    def test_liens_internes_entre_chevrons_restent_internes(self):
        self.assertEqual(classify("<docs/mon fichier.md>")[0], "interne")
        self.assertEqual(classify("<docs/guide.md#titre>")[0], "interne")
        self.assertEqual(classify("docs/guide.md")[0], "interne")

    def test_urls_restent_externes(self):
        self.assertEqual(classify("https://exemple.test/x")[0], "externe")
        self.assertEqual(classify("<https://exemple.test/x>")[0], "externe")


class ValidTests(unittest.TestCase):
    def test_liens_avec_espaces_et_ancres(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "docs").mkdir()
            (root / "docs/mon fichier.md").write_text("# Présent\n", encoding="utf-8")
            (root / "docs/guide.md").write_text("# Titre\n\n## Sous-titre\n", encoding="utf-8")
            paths = {"docs", "docs/mon fichier.md", "docs/guide.md"}
            self.assertTrue(valid("docs/guide.md", "mon fichier.md", paths, root))
            self.assertTrue(valid("docs/guide.md", "mon fichier.md#pr%C3%A9sent", paths, root))
            self.assertTrue(valid("docs/guide.md", "guide.md#sous-titre", paths, root))

    def test_cible_absente_ou_ancre_inconnue_reste_une_erreur(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "guide.md").write_text("# Titre\n", encoding="utf-8")
            paths = {"guide.md"}
            self.assertFalse(valid("guide.md", "absent.md", paths, root))
            self.assertFalse(valid("guide.md", "guide.md#inconnue", paths, root))


class MainTests(unittest.TestCase):
    def test_rapport_separe_les_chemins_de_poste(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "docs").mkdir()
            (root / "docs/mon fichier.md").write_text("# Présent\n", encoding="utf-8")
            (root / "doc.md").write_text(
                "- [archive](<D:/Archives/rapport final.md>)\n"
                "- [recette](</D:/KRecette/preuve.md>)\n"
                "- [espace](<docs/mon fichier.md>)\n"
                "- [absent](<docs/absent.md>)\n",
                encoding="utf-8",
            )
            tracked = b"doc.md\0docs/mon fichier.md\0"
            sortie = io.StringIO()
            with patch.object(check_documentation.subprocess, "check_output", return_value=tracked):
                with redirect_stdout(sortie):
                    code = main(root)
            rapport = sortie.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("2 liens internes inspectés", rapport)
        self.assertIn("1 erreurs", rapport)
        self.assertIn("2 chemins de poste entre chevrons non vérifiés", rapport)
        self.assertIn("doc.md:4 -> docs/absent.md", rapport)
        self.assertNotIn("rapport final.md", rapport)
        self.assertNotIn("preuve.md", rapport)


if __name__ == "__main__":
    unittest.main()
