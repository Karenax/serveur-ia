"""Page de l'écran du planning hors ligne (GAN-G13) : ressources, nonce, en-têtes."""
from pathlib import Path

import pytest

import planning_local_page as page_module

ASSETS = Path(__file__).parent


def read_asset(name):
    return (ASSETS / name).read_text(encoding="utf-8")


def test_la_page_inline_ses_ressources_sous_le_nonce():
    contenu = page_module.page(read_asset, "nonce-de-recette")
    assert contenu.count(b"nonce-de-recette") == 3  # style, script, amorçage
    assert b"__SCRIPT__" not in contenu and b"__STYLE__" not in contenu
    assert b"planning-local" in contenu
    for identifiant in (b"plannings", b"table-taches", b"nouvelle-tache", b"enregistrer",
                        b"apercu-dates", b"etat-session"):
        assert identifiant in contenu
    assert b"Planning hors ligne" in contenu


def test_les_identifiants_du_script_sont_tous_dans_la_page():
    contenu = page_module.page(read_asset, "n").decode("utf-8")
    script = read_asset("planning_local.js")
    for identifiant in ("plannings", "nouveau", "ouvrir", "creer", "lignes-taches",
                        "table-taches", "vide", "liste-tronquee", "tache", "duree",
                        "apercu", "appliquer", "apercu-dates", "nouvelle-tache",
                        "nouvelle-duree", "nouveau-debut", "ajouter", "copie", "ecraser",
                        "enregistrer", "message", "etat-session"):
        assert f'id="{identifiant}"' in contenu, identifiant
        assert f"'{identifiant}'" in script, identifiant


def test_une_ressource_absente_est_une_erreur_nommee():
    def sans_style(name):
        if name == "planning_local.css":
            raise FileNotFoundError(name)
        return read_asset(name)

    with pytest.raises(FileNotFoundError):
        page_module.page(sans_style, "n")


def test_un_nonce_vide_est_refuse():
    for valeur in ("", None, "x" * 200):
        with pytest.raises(ValueError):
            page_module.page(read_asset, valeur)
        with pytest.raises(ValueError):
            page_module.entetes(valeur)


def test_les_entetes_interdisent_tout_script_externe_et_toute_frame():
    entetes = page_module.entetes("nonce-de-recette")
    politique = entetes["Content-Security-Policy"]
    assert politique.startswith("default-src 'none'")
    assert "script-src 'nonce-nonce-de-recette'" in politique
    assert "style-src 'nonce-nonce-de-recette'" in politique
    assert "connect-src 'self'" in politique
    assert "frame-ancestors 'none'" in politique
    assert "unsafe-inline" not in politique and "unsafe-eval" not in politique
    assert entetes["X-Content-Type-Options"] == "nosniff"
    assert entetes["Content-Type"].startswith("text/html")
    assert entetes["Cache-Control"] == "no-store"
