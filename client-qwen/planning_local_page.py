"""Écran du planning hors ligne (GAN-G13), assemblé pour le relais.

L'écran vit sur l'origine locale du relais, à côté des routes `/client/gantt/local/*` :
même origine, même porte d'authentification, aucune surface supplémentaire. Le HTML,
le script et la feuille de style sont lus dans les ressources empaquetées et inlinés
sous un nonce, comme la page de conversation : la politique de sécurité reste
`default-src 'none'`, sans script externe ni image distante.

Ce module ne sert que la page ; les gestes passent par `gantt_routes.py`.
"""
from __future__ import annotations
import json

MARQUEUR_NONCE = "__NONCE__"
FEUILLES = ("ui.css", "planning_local.css")
SCRIPTS = ("planning_local.js",)
#: Amorçage : l'écran se monte une fois le document prêt, sans dépendance externe.
BOOT = ("document.addEventListener('DOMContentLoaded', function () {"
        " window.kiaraPlanningLocal.monter({ document: document }); });")


def entetes(nonce: str) -> dict:
    """En-têtes de la page : rien d'externe, aucune frame, aucun reniflage."""
    if not isinstance(nonce, str) or not nonce or len(nonce) > 128:
        raise ValueError("nonce invalide")
    politique = ("default-src 'none'; script-src 'nonce-" + nonce + "'; "
                 "style-src 'nonce-" + nonce + "'; connect-src 'self'; img-src data:; "
                 "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    return {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": politique}


def page(read_asset, nonce: str) -> bytes:
    """Page complète, ou refus si une ressource manque ou est démesurée."""
    if not isinstance(nonce, str) or not nonce or len(nonce) > 128:
        raise ValueError("nonce invalide")
    style = "\n".join(read_asset(nom) for nom in FEUILLES)
    script = "\n".join(read_asset(nom).replace("</script", "<\\/script") for nom in SCRIPTS)
    html = read_asset("planning_local.html")
    for marqueur in (MARQUEUR_NONCE, "__STYLE__", "__SCRIPT__", "__BOOT__"):
        if marqueur not in html:
            raise ValueError(f"marqueur {marqueur} absent de l'écran")
    contenu = (html.replace("__STYLE__", style)
                   .replace("__SCRIPT__", script)
                   .replace("__BOOT__", BOOT)
                   .replace(MARQUEUR_NONCE, nonce))
    if MARQUEUR_NONCE in contenu:
        raise ValueError("nonce non remplacé")
    return contenu.encode("utf-8")


def page_atelier(read_asset, nonce: str, preferences: dict) -> bytes:
    """Même éditeur Gantt que le portail, chargé depuis les ressources du relais."""
    if not isinstance(nonce, str) or not nonce or len(nonce) > 128:
        raise ValueError("nonce invalide")
    choix = {cle: preferences[cle] for cle in ("theme", "font", "font_size", "density", "appearance_colors")
            if cle in preferences}
    profil = json.dumps(choix).replace("<", "\\u003c")
    css = read_asset("gantt-local/gantt-local.css").replace("</style", "<\\/style")
    script = read_asset("gantt-local/gantt-local.js").replace("</script", "<\\/script")
    return (f'<!doctype html><html lang="fr"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Planning hors ligne · Kiara</title><style nonce="{nonce}">{css}</style></head>'
            f'<body><div id="gantt-local-root"></div>'
            f'<script nonce="{nonce}" id="gantt-local-preferences" type="application/json">{profil}</script>'
            f'<script nonce="{nonce}">{script}</script></body></html>').encode("utf-8")
