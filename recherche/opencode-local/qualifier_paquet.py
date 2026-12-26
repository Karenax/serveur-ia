"""Vérifie le relais Windows emballé via le protocole de démarrage Tauri."""
import argparse
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "client-qwen"), str(ROOT / "shared")]
import client
from portal_origin_state import FIRST_PORT, LAST_PORT, reserve_fresh_origin
from windows_profile_guard import lock_desktop_profile


def verify(relay, exe, window=None, history_case=None, installed=False):
    if installed and (window or exe.resolve() != relay.resolve().with_name("opencode.exe")):
        raise ValueError("Le mode installé exige le composant adjacent au relais et le mode assistant.")
    profile = client.read_relay_profile()
    if profile.get("client_name", "").casefold() != "fred":
        raise ValueError("Profil Fred requis")
    with tempfile.TemporaryDirectory(dir="D:/temp", prefix="bureau-emballe-") as directory:
        root = Path(directory)
        variables = {name: str(root / name) for name in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "TEMP", "TMP")}
        for value in variables.values():
            Path(value).mkdir()
        with patch.dict(os.environ, variables):
            profile_path = client.relay_profile_path()
            profile_path.parent.mkdir(parents=True)
            profile_path.write_bytes(client.protect(json.dumps(profile).encode()))
            with lock_desktop_profile(client.settings_path(profile)):
                ports = range(FIRST_PORT, LAST_PORT + 1)
                reserve_fresh_origin(client.settings_path(profile), linux=False, ports=ports[::-1] if window else ports)
                client.save_endpoint(profile, client.HTTPS_ENDPOINT)
            env = dict(os.environ)
            if installed:
                for key in ("KIARA_DESKTOP_RECIPE", "KIARA_OPENCODE_EXE", "KIARA_OPENCODE_PROFILE", "KIARA_OPENCODE_MODE"):
                    env.pop(key, None)
            else:
                env.update(KIARA_OPENCODE_EXE=str(exe), KIARA_OPENCODE_PROFILE=client.settings_path(profile).stem)
            if window:
                pid, hwnd, visual_code = window
                env.update(KIARA_OPENCODE_MODE="computer-use", KIARA_TEST_WINDOW_PID=pid, KIARA_TEST_WINDOW_HANDLE=hwnd)
            with subprocess.Popen([relay, "--relay-stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, env=env, creationflags=subprocess.CREATE_NO_WINDOW) as child:
                try:
                    for line in child.stdout:
                        if line.startswith(b"KIARA_RELAY_READY "):
                            launch = line.decode().split()[1]
                            break
                        if line.startswith(b"KIARA_RELAY_") and b"PROFILE_LOCKED" not in line:
                            raise ValueError("Démarrage du relais interrompu : " + line.decode().split()[0])
                    else:
                        raise ValueError("Le relais a quitté avant l'ouverture du Bureau")
                    origin = launch.split("/chat?", 1)[0]
                    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
                                                         urllib.request.ProxyHandler({}))
                    with opener.open(launch, timeout=15) as page:
                        if b'data-kiara-managed-desktop="true"' not in page.read():
                            raise ValueError("Le Bureau embarqué est absent")
                    turn = secrets.token_hex(16)
                    question = {"messages": [{"role": "user", "content": "Réponds uniquement par KIARA_OK."}],
                                "turn_id": turn, "conversation_id": secrets.token_hex(16), "model": "fred-qwen",
                                "stream": True, "reasoning_effort": "none"}
                    expected = "KIARA_OK"
                    if history_case:
                        with opener.open(origin + "/chat?window=desktop", timeout=15) as chat:
                            question["messages"], expected = history_case(chat.read().decode("utf-8"))
                    approved = 0
                    if window:
                        question["messages"][0]["content"] = ("Utilise l’outil capturer_fenetre sur la fenêtre de recette. "
                            "Après mon accord, indique uniquement les cinq chiffres de la ligne Code visuel.")
                    req = urllib.request.Request(origin + "/v1/chat/completions", json.dumps(question).encode(),
                          {"Origin": origin, "Content-Type": "application/json", "X-Qwen-Request": turn})
                    began = time.monotonic()
                    first = None
                    with opener.open(req, timeout=180) as response:
                        if response.headers.get("X-Kiara-Conversation-Engine") != "opencode-local":
                            raise ValueError("Le moteur du candidat n'est pas OpenCode local")
                        frames = []
                        for line in response:
                            if not line.startswith(b"data: "):
                                continue
                            frame = line[6:].strip()
                            frames.append(frame)
                            if window and frame != b"[DONE]":
                                ticket = json.loads(frame).get("hermes_approval", {})
                                if ticket:
                                    assert not approved and "capture de la fenêtre de recette" in ticket["description"]
                                    decision = {"action": "approval", "request_id": ticket["request_id"],
                                                "conversation_id": question["conversation_id"], "decision": "once"}
                                    consent = urllib.request.Request(origin + "/v1/agent/action", json.dumps(decision).encode(),
                                        {"Origin": origin, "Content-Type": "application/json", "X-Qwen-Request": turn})
                                    with opener.open(consent, timeout=15) as result:
                                        assert json.load(result)["accepted"]
                                    approved += 1
                            if first is None and frame != b"[DONE]" and json.loads(frame).get("hermes_answer", {}).get("text"):
                                first = time.monotonic() - began
                    events = [json.loads(frame) for frame in frames if frame != b"[DONE]"]
                    expected = visual_code if window else expected
                    if not frames or frames[-1] != b"[DONE]" or (window and approved != 1) or not any(
                            expected in e.get("hermes_answer", {}).get("text", "") and e["hermes_answer"].get("final") for e in events):
                        raise ValueError("Le tour écrit du candidat n'a pas abouti")
                    print(f"Relais emballé, Bureau, réponse HTTPS vérifiés. Premier texte {first:.2f} s, total {time.monotonic()-began:.2f} s.")
                finally:
                    child.stdin.close()
                    try:
                        child.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("relais", type=Path)
    parser.add_argument("opencode", type=Path)
    parser.add_argument("--fenetre", nargs=3, metavar=("PID", "HWND", "CODE"))
    parser.add_argument("--installe", action="store_true", help="Tester la sélection automatique du moteur distribué.")
    args = parser.parse_args()
    verify(args.relais.resolve(), args.opencode.resolve(), args.fenetre, installed=args.installe)
