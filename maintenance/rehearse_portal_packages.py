"""Restart the business service from two Kiara packages against the same test databases."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import subprocess
import sys
import tempfile
from zipfile import ZipFile


THREADS = "/api/v1/workspace/assistant-threads"
PILOT_MESSAGES = [{"role": "user", "text": "Échange écrit pendant le pilote."}]
ROLLBACK_MESSAGES = PILOT_MESSAGES + [{"role": "assistant", "text": "Suite écrite après le retour arrière."}]


def service_digest(root):
    digest = hashlib.sha256()
    for package in ("app", "backend/app"):
        for path in sorted((root / package).rglob("*.py")):
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def worker(phase, fixtures, expect_legacy):
    agent_root = Path.cwd().resolve()
    sys.path[:0] = [str(agent_root), str(agent_root.parent / "shared")]
    from fastapi.testclient import TestClient
    from app import main

    if Path(main.__file__).resolve() != agent_root / "app" / "main.py":
        raise RuntimeError(f"{phase}: le service chargé ne provient pas du paquet testé")

    def payload(response, status):
        if response.status_code != status:
            raise RuntimeError(f"{phase}: attendu {status}, reçu {response.status_code}: {response.text[:250]}")
        return response.json()

    origin = "http://127.0.0.1:18001"
    with TestClient(main.app, base_url=origin) as client:
        if any(route.path == "/api/v1/session" and "POST" in route.methods for route in main.app.routes
               if getattr(route, "methods", None)):
            payload(client.get("/api/v1/session"), 403)
            opened = client.post("/api/v1/session", headers={"X-Agent-Token": os.environ["AGENT_LOCAL_TOKEN"]})
            payload(opened, 200)
            assert opened.cookies and "HttpOnly" in opened.headers["set-cookie"]
            payload(client.get("/api/v1/session"), 200)
            headers = {"Origin": origin}
        else:
            token = payload(client.get("/api/v1/session"), 200)["token"]
            headers = {"X-Agent-Token": token}
        page = client.get("/app/projets")
        page.raise_for_status()
        asset = re.search(r'src="(/assets/[^"]+\.js)"', page.text).group(1)
        script = client.get(asset)
        script.raise_for_status()
        legacy = "Redimensionner l’assistant" in script.text
        assert legacy == expect_legacy, f"{phase}: présence du panneau historique inattendue"
        result = {"bundle_sha256": hashlib.sha256(script.content).hexdigest(),
                  "service_sha256": service_digest(agent_root)}
        chat_template = agent_root.parent / "client-qwen" / "chat.html"
        result["chat_template_sha256"] = (
            hashlib.sha256(chat_template.read_bytes()).hexdigest() if chat_template.is_file() else None
        )
        if phase == "previous":
            for index in range(2):
                project = payload(client.post("/api/v1/projects", headers=headers,
                                              json={"code": f"RECETTE-{index}", "title": f"Projet de recette {index}"}), 201)
                link = payload(client.post(f"/api/v1/projects/{project['id']}/brain/ensure", headers=headers), 200)
                fixtures[f"project{index}"] = project["id"]
                if index == 0:
                    fixtures["brain"] = link["brain_project_id"]
            old = payload(client.post(THREADS, headers=headers, json={"project_id": fixtures["brain"],
                          "title": "Fil antérieur", "messages": []}), 201)
            fixtures["old"] = old["id"]
        elif phase == "candidate":
            created = payload(client.post(THREADS, headers=headers, json={"project_id": fixtures["brain"],
                              "title": "Fil du pilote", "messages": PILOT_MESSAGES}), 201)
            fixtures["pilot"] = created["id"]
            fixtures["revision"] = created["revision"]
        else:
            path = THREADS + "/" + fixtures["pilot"]
            saved = payload(client.get(path), 200)
            if phase == "rollback":
                assert saved["messages"] == PILOT_MESSAGES
                assert saved["revision"] == fixtures["revision"]
                os.environ["AGENT_OPERATOR_ROLE"] = "reader"
                os.environ["AGENT_OPERATOR_PROJECT_IDS"] = json.dumps([fixtures["project1"]])
                payload(client.get(path), 404)
                os.environ["AGENT_OPERATOR_ROLE"] = "owner"
                os.environ["AGENT_OPERATOR_PROJECT_IDS"] = json.dumps([fixtures["project0"]])
                changed = payload(client.put(path, headers=headers, json={"messages": ROLLBACK_MESSAGES,
                                  "expected_revision": saved["revision"]}), 200)
                assert changed["revision"] == saved["revision"] + 1
            else:
                assert saved["messages"] == ROLLBACK_MESSAGES
                assert saved["revision"] == fixtures["revision"] + 1
        payload(client.get(THREADS + "/" + fixtures["old"]), 200)
    return {"fixtures": fixtures, **result}


def unpack(archive, destination):
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        source.seek(0)
        with ZipFile(source) as package:
            for name in package.namelist():
                path = PurePosixPath(name)
                if path.is_absolute() or ".." in path.parts or ":" in name or "\\" in name:
                    raise ValueError(f"Chemin inattendu dans le paquet: {name}")
            package.extractall(destination)
        return digest


def rehearse(previous, candidate, report, previous_has_conversations=False, same_web_bundle=False):
    with tempfile.TemporaryDirectory(prefix="kiara-retour-paquets-") as directory:
        root = Path(directory)
        data = root / "data"
        data.mkdir()
        roots = {label: root / label for label in ("previous", "candidate")}
        archives = {name: unpack(archive, roots[name])
                    for name, archive in (("previous", previous), ("candidate", candidate))}
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("AGENT_", "MINIPILOT_", "PB_"))}
        env.update(AGENT_LOCAL_TOKEN=secrets.token_urlsafe(32), AGENT_START_WORKERS="0", AGENT_OPERATOR_ROLE="owner",
                   MINIPILOT_HOME=str(data), PB_DATABASE_URL="sqlite:///" + (data / "brain.db").as_posix(),
                   PB_STORAGE_DIR=str(data / "storage"), PB_INFOMANIAK_DIR="", PB_MEMORY_ENGINE="fake",
                   PYTHONIOENCODING="utf-8")
        fixtures = {}
        evidence = {}
        services = {}
        chat_templates = {}
        for phase, label in (("previous", "previous"), ("candidate", "candidate"),
                             ("rollback", "previous"), ("reopen-candidate", "candidate")):
            package = roots[label]
            env["PYTHONPATH"] = os.pathsep.join(str(package / name) for name in ("shared", "agent"))
            if fixtures:
                env["AGENT_OPERATOR_PROJECT_IDS"] = json.dumps([fixtures["project0"]])
            expect_legacy = label == "previous" and not previous_has_conversations
            run = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker",
                                  phase, json.dumps(fixtures), str(int(expect_legacy))], cwd=package / "agent", env=env,
                                 text=True, encoding="utf-8", capture_output=True, timeout=90)
            if run.returncode:
                raise RuntimeError(f"{phase} a échoué:\n{run.stderr[-3500:]}")
            response = json.loads(run.stdout.splitlines()[-1])
            fixtures = response["fixtures"]
            evidence[phase] = response["bundle_sha256"]
            services[phase] = response["service_sha256"]
            chat_templates[phase] = response["chat_template_sha256"]
        assert evidence["previous"] == evidence["rollback"]
        assert evidence["candidate"] == evidence["reopen-candidate"]
        assert (evidence["candidate"] == evidence["previous"]) == same_web_bundle
        assert services["previous"] == services["rollback"]
        assert services["candidate"] == services["reopen-candidate"]
        assert chat_templates["previous"] == chat_templates["rollback"]
        assert chat_templates["candidate"] == chat_templates["reopen-candidate"]
        if same_web_bundle:
            assert (services["candidate"] != services["previous"]
                    or chat_templates["candidate"] != chat_templates["previous"]), (
                "Les deux paquets servent les mêmes versions de Projets et de Conversations."
            )
    result = {"verified_at": datetime.now(timezone.utc).isoformat(), "bundles": evidence, "services": services,
              "archives": archives, "chat_templates": chat_templates,
              "previous_has_conversations": previous_has_conversations,
              "same_web_bundle": same_web_bundle,
              "pilot_write_preserved": True, "rollback_write_preserved": True, "foreign_project_denied": True}
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", nargs=3, help=argparse.SUPPRESS)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--previous-has-conversations", action="store_true",
                        help="Attendre un portail précédent déjà équipé de Conversations.")
    parser.add_argument("--same-web-bundle", action="store_true",
                        help="Attendre le même bundle web et deux versions du service Projets.")
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker[0], json.loads(args.worker[1]), args.worker[2] == "1")))
    elif args.previous and args.candidate and args.report:
        rehearse(args.previous.resolve(strict=True), args.candidate.resolve(strict=True), args.report,
                 previous_has_conversations=args.previous_has_conversations,
                 same_web_bundle=args.same_web_bundle)
    else:
        parser.error("--previous, --candidate et --report sont requis")
