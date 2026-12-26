"""Initialise le profil Windows distinct du candidat Conversations."""
import os
from pathlib import Path
import stat

from portal_origin_state import read_origin, reserve_fresh_origin
from windows_profile_guard import lock_desktop_profile


def prepare(client):
    profile = client.read_relay_profile()
    if str(profile.get("client_name", "")).casefold() != "fred":
        raise ValueError("Le profil Windows Kiara de Fred est requis.")
    base = Path(os.environ["LOCALAPPDATA"])
    root = base / "Kiara-Recette-OpenCode"
    local = root / "Local"
    for folder in (root, local, local / "QwenClient"):
        folder.mkdir(exist_ok=True)
        if folder.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Le dossier de recette doit être un dossier Windows ordinaire.")
    os.environ["LOCALAPPDATA"] = str(local)
    settings = client.settings_path(profile)
    with lock_desktop_profile(settings):
        if read_origin(settings.with_suffix(".tauri-origin.json")) is None:
            reserve_fresh_origin(settings, linux=False)
        if client.client_settings(profile).get("endpoint") != client.HTTPS_ENDPOINT:
            client.save_endpoint(profile, client.HTTPS_ENDPOINT)
        # Sérialise le même profil que celui dont les droits viennent d'être vérifiés.
        import json
        client.history_store.atomic(client.relay_profile_path(), client.protect(json.dumps(profile)))
    print(settings.stem, flush=True)
