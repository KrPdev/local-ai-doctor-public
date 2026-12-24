"""Published documents and the wording rule: a listed model is not proof of generation."""

from pathlib import Path
import re
import unittest

from local_ai_doctor import __version__, cli_text, gui, report_html


ROOT = Path(__file__).resolve().parents[1]
READMES = {"en": "README.md", "fr": "README.fr.md"}


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class PublishedDocumentsTest(unittest.TestCase):
    def test_every_published_version_is_the_package_version(self):
        self.assertIn('version = { attr = "local_ai_doctor.__version__" }', read("pyproject.toml"))
        self.assertIn(f"## {__version__}\n", read("CHANGELOG.md"))
        for name in (*READMES.values(), "TESTER_CHECKLIST.md"):
            with self.subTest(name=name):
                self.assertIn(f"`{__version__}`", read(name))
                self.assertEqual(set(re.findall(r"\d+\.\d+\.\d+a\d+", read(name))), {__version__})

    def test_readmes_name_the_real_buttons(self):
        for language, name in READMES.items():
            for key in ("load_models", "diagnose"):
                self.assertIn(f"**{gui.STRINGS[language][key]}**", read(name))


class NoGenerationClaimTest(unittest.TestCase):
    def test_success_always_says_that_generation_was_not_tested(self):
        denial = {"en": "No generation was tested.", "fr": "Aucune génération n'a été testée."}
        for language, sentence in denial.items():
            for text in (cli_text.TEXT[language]["statuses"]["ok"], gui.STRINGS[language]["ok"]):
                self.assertIn(sentence, text.replace("’", "'"))
        french, english = report_html._COMMON["report_note"]
        self.assertIn("ne teste ni le chargement du modèle, ni une génération", french)
        self.assertIn("does not test model loading, generation", english)


if __name__ == "__main__":
    unittest.main()
