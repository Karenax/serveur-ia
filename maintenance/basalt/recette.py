"""Recette isolee du candidat Basalt (maintenance/basalt/kiara_server.py).

A lancer SOUS le garde JobObject, qui fournit TEMP/TMP sur D: et tue l'arbre :

    python maintenance/maya/guarded_compare.py --out D:\\temp\\recette-basalt ^
        --compare maintenance/basalt/recette.py

Enchainement : profil Kiara copie dans --out (cache KV fp8), moteur lance sur
127.0.0.1:8080, 20 essais de reference (compare.py --suite full), essais directs
(multi-tour, raisonnement none/low/high, comptage de jetons, outil structure,
flux), moniteur Basalt (assets + metriques), puis recettes Projets/Voix/Vision
et validation Hermes native (script lanceur du depot, imports de la release 4.0.70
via PYTHONPATH). Chaque enfant
journalise stdout et stderr separement ; un echec n'arrete pas les controles
independants. Rien n'est ecrit hors de --out ; l'arbre du moteur est arrete en
finally et le garde couvre le reste.

`--only-voice` rejoue seulement, sur le candidat deja qualifie : profil exact,
attente du chargement, un echauffement, moniteur en lecture seule et
recette_voix.py sous le runtime portable 4.0.70 verifie (check_runtime). Aucun
banc de reference ni autre recette dans ce mode ; echec si le moniteur ou la
voix echoue.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(r"D:\Serveur IA")
RELEASE = ROOT / "installation-kiara" / "versions" / "4.0.70"
PY = RELEASE / "toolchain" / "lanceur-python-e47-20261203" / "python.exe"
PYTHONPATH = ";".join(str(RELEASE / part) for part in (
    "lanceur", "dependances/kiara-shared", "shared", "agent"))
HERMES_RUNTIME = ROOT / "toolchain" / "hermes-security-runtime"
EXPECTED_RUNTIME_SOURCE = HERMES_RUNTIME / "source"
EXPECTED_RUNTIME_PY = (HERMES_RUNTIME / "venv-pyav-18.1.1" / "Scripts" / "python.exe")
EXPECTED_COMMIT = "79651b71bd56efd76d06f3de1df64dde09b58ff3"
ENTRY = ROOT / "maintenance" / "basalt" / "kiara_server.py"
PROFILE = ROOT / "maintenance" / "basalt" / "basalt.json"
CHILD_TIMEOUT_S = 900.0
CODE_MULTI = "MT-5241"
CODE_DOC = "ZX-7412"
DIRECT_KINDS = ("warmup", "short", "document", "quality", "image", "tool", "direct")


def _bench():
    """compare.py, reutilise tel quel (lancement, essais, journal, arret)."""
    path = ROOT / "recherche" / "basalt-rtx40" / "compare.py"
    spec = importlib.util.spec_from_file_location("basalt_compare", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


bench = _bench()
BASE = bench.BASE


# ------------------------------------------------------------------ enfants
def child_env(out: Path) -> dict:
    env = os.environ.copy()
    env["PYTHONPATH"] = PYTHONPATH
    env["TEMP"] = env["TMP"] = str(out)
    return env


def run_child(name: str, cmd: list[str], out: Path, env: dict,
              timeout: float = CHILD_TIMEOUT_S) -> dict:
    """Un enfant, stdout et stderr separes ; delai borne et arbre arrete."""
    stdout = out / f"{name}.stdout.log"
    stderr = out / f"{name}.stderr.log"
    started = time.monotonic()
    outcome = {"script": name, "ok": False, "returncode": None, "timeout": False,
               "elapsed_s": 0.0, "stdout": str(stdout), "stderr": str(stderr),
               "cmd": [str(part) for part in cmd]}
    try:
        with open(stdout, "wb") as f_out, open(stderr, "wb") as f_err:
            proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env,
                                    stdin=subprocess.DEVNULL,
                                    stdout=f_out, stderr=f_err)
            try:
                outcome["returncode"] = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                outcome["timeout"] = True
                bench.stop_tree(proc)
                try:
                    outcome["returncode"] = proc.wait(timeout=30.0)
                except subprocess.SubprocessError:
                    outcome["returncode"] = None
        outcome["ok"] = not outcome["timeout"] and outcome["returncode"] == 0
    except OSError as error:
        outcome["error"] = f"{type(error).__name__}: {error}"
    outcome["elapsed_s"] = round(time.monotonic() - started, 1)
    return outcome


def check_runtime(out: Path, summary: dict) -> dict:
    """Resout le runtime exact par import (release 4.0.70) et consigne le commit."""
    probe = ("import json, core, hermes_runtime, kiara_shared\n"
             "runtime = hermes_runtime.private_installation()\n"
             "print(json.dumps({'core': str(core.__file__),\n"
             " 'shared': str(kiara_shared.__file__),\n"
             " 'commit': runtime['commit'], 'source': str(runtime['source']),\n"
             " 'python': str(runtime['python'])}))\n")
    child = run_child("runtime", [str(PY), "-P", "-B", "-c", probe], out,
                      child_env(out), timeout=120.0)
    data: dict = {}
    try:
        data = json.loads((out / "runtime.stdout.log").read_text(
            encoding="utf-8", errors="replace").strip().splitlines()[-1])
    except (OSError, IndexError, ValueError):
        pass
    def resolved(value):
        try:
            return Path(value).resolve() if value else None
        except (OSError, ValueError):
            return None

    core = data.get("core") or ""
    expected_python = EXPECTED_RUNTIME_PY.resolve()
    expected_source = EXPECTED_RUNTIME_SOURCE.resolve()
    result = {"ok": bool(child["ok"]) and Path(core).is_file()
              and Path(core).resolve().is_relative_to(RELEASE.resolve())
              and resolved(data.get("python")) == expected_python
              and resolved(data.get("source")) == expected_source
              and data.get("commit") == EXPECTED_COMMIT,
              "child": child, "core": core, "shared": data.get("shared"),
              "commit": data.get("commit"), "expected_commit": EXPECTED_COMMIT,
              "python": data.get("python"), "expected_python": str(expected_python),
              "source": data.get("source"), "expected_source": str(expected_source)}
    summary["runtime"] = result
    return result


# ------------------------------------------------------------- essais directs
def _record(test: str, code, elapsed: float, ok: bool, detail: dict) -> dict:
    return {"test": test, "kind": "direct", "http": code,
            "elapsed_s": round(elapsed, 2), "ok": bool(ok), **detail}


def _content(body) -> str:
    try:
        message = body["choices"][0].get("message") or {}
    except (KeyError, IndexError, TypeError):
        return ""
    return message.get("content") if isinstance(message.get("content"), str) else ""


def _chat(payload: dict) -> tuple:
    t0 = time.perf_counter()
    code, body, _, err = bench.http_json("POST", "/v1/chat/completions", payload,
                                         timeout=bench.REQUEST_TIMEOUT_S)
    return code, body, time.perf_counter() - t0, err


def _finish_reason(body):
    try:
        return body["choices"][0].get("finish_reason")
    except (KeyError, IndexError, TypeError):
        return None


def _usage(body):
    return bench.tokens_from_usage(body.get("usage") if isinstance(body, dict) else None)


def _reasoning_chars(body) -> int:
    try:
        message = body["choices"][0].get("message") or {}
    except (KeyError, IndexError, TypeError):
        return 0
    value = message.get("reasoning_content") or message.get("reasoning") or ""
    return len(value) if isinstance(value, str) else 0


def _stream(messages: list, model: str) -> dict:
    """Flux SSE reel (aucun mock) : evenements, texte, fin explicite."""
    payload = {"model": model, "messages": messages, "max_tokens": 64,
               "temperature": 0, "reasoning_effort": "none", "stream": True}
    request = urllib.request.Request(
        BASE + "/v1/chat/completions", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
        method="POST")
    t0 = time.perf_counter()
    events, text, done = 0, "", False
    try:
        with urllib.request.urlopen(request, timeout=bench.REQUEST_TIMEOUT_S) as response:
            code = response.status
            for raw in response:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    done = True
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                events += 1
                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    if isinstance(delta.get("content"), str):
                        text += delta["content"]
    except (OSError, TimeoutError) as error:
        return {"ok": False, "http": None, "elapsed": time.perf_counter() - t0,
                "events": events, "content": text, "done": done,
                "error": f"{type(error).__name__}: {error}"}
    return {"ok": code == 200 and done and events > 0 and bool(text.strip()),
            "http": code, "elapsed": time.perf_counter() - t0,
            "events": events, "content": text, "done": done, "error": None}


def direct_tests(journal, model: str) -> list[dict]:
    """Essais directs complementaires au banc (image et outil deja couverts)."""
    results: list[dict] = []
    messages = [{"role": "user", "content": f"Mon code de suivi est {CODE_MULTI}. Retiens-le."},
                {"role": "assistant", "content": f"Compris : {CODE_MULTI}."},
                {"role": "user", "content": "Rappelle uniquement le code de suivi."}]
    code, body, elapsed, err = _chat({"model": model, "messages": messages,
                                      "max_tokens": 64, "temperature": 0,
                                      "reasoning_effort": "none"})
    text = _content(body)
    results.append(_record("direct-multiturn", code, elapsed,
                           code == 200 and CODE_MULTI in text,
                           {"content_chars": len(text), "error": err,
                            "tokens": _usage(body)}))
    for level in ("none", "low", "high"):
        payload = {"model": model, "max_tokens": 512, "temperature": 0,
                   "reasoning_effort": level,
                   "messages": [{"role": "user",
                                 "content": "Combien font 21 x 2 ? Reponds uniquement par le nombre."}]}
        code, body, elapsed, err = _chat(payload)
        text = _content(body)
        results.append(_record(f"direct-reasoning-{level}", code, elapsed,
                               code == 200 and bool(text.strip()),
                               {"content": text[:200], "reasoning_chars": _reasoning_chars(body),
                                "finish_reason": _finish_reason(body),
                                "error": err,
                                "tokens": _usage(body)}))
    code, body, elapsed, err = bench.http_json(
        "POST", "/v1/messages/count_tokens",
        {"model": model, "messages": [{"role": "user", "content": f"Compte : {CODE_DOC}"}]},
        timeout=120.0)
    count = body.get("input_tokens") if isinstance(body, dict) else None
    results.append(_record("direct-token-count", code, elapsed,
                           code == 200 and isinstance(count, int) and count > 0,
                           {"input_tokens": count, "error": err}))
    tool = {"type": "function", "function": {
        "name": "fiche_ville", "description": "Renseigne la fiche d'une ville.",
        "strict": True,
        "parameters": {"type": "object",
                       "properties": {"ville": {"type": "string"},
                                      "temperature_c": {"type": "number"}},
                       "required": ["ville", "temperature_c"],
                       "additionalProperties": False}}}
    code, body, elapsed, err = _chat(
        {"model": model, "max_tokens": 256, "temperature": 0,
         "reasoning_effort": "none", "tools": [tool],
         "tool_choice": {"type": "function", "function": {"name": "fiche_ville"}},
         "messages": [{"role": "user",
                       "content": "Renseigne la fiche de Lyon avec 18 degres. Utilise l'outil."}]})
    calls = []
    if isinstance(body, dict):
        try:
            calls = (body["choices"][0].get("message") or {}).get("tool_calls") or []
        except (KeyError, IndexError, TypeError):
            calls = []
    arguments, valid = {}, False
    if calls and isinstance(calls[0], dict):
        function = calls[0].get("function") or {}
        try:
            arguments = json.loads(function.get("arguments") or "")
        except (TypeError, ValueError):
            arguments = {}
        valid = (function.get("name") == "fiche_ville"
                 and isinstance(arguments, dict)
                 and {"ville", "temperature_c"} <= set(arguments))
    results.append(_record("direct-structured-tool", code, elapsed,
                           code == 200 and bool(calls) and valid,
                           {"calls": len(calls), "arguments": arguments, "error": err,
                            "tokens": _usage(body)}))
    stream = _stream([{"role": "user",
                       "content": "Ecris trois mots separes par des espaces."}], model)
    results.append(_record("direct-stream", stream["http"], stream["elapsed"],
                           stream["ok"], {"events": stream["events"],
                                          "content_chars": len(stream["content"]),
                                          "done": stream["done"], "error": stream["error"]}))
    for rec in results:
        journal.add({"engine": "basalt", **rec})
    for rec in results:
        print(f"[basalt] {rec['test']} {'ok' if rec['ok'] else 'ECHEC'} "
              f"{rec['http']} {rec['elapsed_s']}s", flush=True)
    return results


# ---------------------------------------------------------------------- recette
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="recette.py",
        description="Recette isolee du candidat Basalt (a lancer sous guarded_compare.py)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--context", type=int, default=524288)
    parser.add_argument("--reserve", type=int, default=2048)
    parser.add_argument("--basalt-kv", choices=["int8", "fp8"], default="fp8")
    parser.add_argument("--basalt-pool-workers", type=int, default=None)
    parser.add_argument("--only-voice", action="store_true",
                        help="rejoue uniquement l'echauffement, le moniteur et "
                             "recette_voix.py du candidat deja qualifie")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)

    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = os.environ["TMP"] = str(out)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    journal = bench.Journal(out / f"recette-basalt-{stamp}.jsonl")
    summary: dict = {"engine": "basalt", "stamp": stamp, "out": str(out),
                     "ok": False, "journal": str(journal.path), "tests": [],
                     "runtime": None, "monitor": None, "hermes": None,
                     "children": [], "bench": str(Path(bench.__file__).resolve())}
    proc = None
    files: list = []
    sampling = None
    code = 2
    try:
        motif = bench.preflight("basalt", entry=ENTRY, config=PROFILE)
        if motif:
            journal.add({"engine": "basalt", "kind": "preflight", "ok": False, "motif": motif})
            print(f"[basalt] preflight refuse : {motif}", flush=True)
            summary["motif"] = motif
            return 2

        cmd, cwd, env, meta = bench.launch_basalt_entry(
            ENTRY, PROFILE, out, args.context, args.reserve, args.basalt_kv,
            args.basalt_pool_workers)
        env["TEMP"] = env["TMP"] = str(out)
        summary["launch"] = meta
        journal.add({"engine": "basalt", "kind": "launch", "ok": True, "cmd": cmd,
                     "cwd": cwd, "meta": meta})
        print("[basalt] lancement du candidat...", flush=True)
        proc, files = bench.start_engine(cmd, cwd, env, out, "basalt")
        ready, detail, model = bench.wait_ready(proc)
        summary["ready"] = {"ok": ready, "detail": detail}
        journal.add({"engine": "basalt", "kind": "ready", "ok": ready,
                     "detail": detail, "model": (model or {}).get("id")})
        print(f"[basalt] pret={ready} modele={(model or {}).get('id')} "
              f"{detail.get('ready_s', detail.get('motif'))}", flush=True)
        if not ready:
            summary["motif"] = detail.get("motif")
            return 2
        summary["model"] = model.get("id")
        sampling = bench.Sampling(proc)
        sampling.start()

        if args.only_voice:
            summary["mode"] = "only-voice"
            warmup = bench.build_tests("full")[0]
            warmup_ok = bool(bench.run_test(warmup, model["id"], "basalt",
                                            journal, sampling, args.context))
            summary["warmup"] = {"test": warmup["id"], "ok": warmup_ok}
            print(f"[basalt] echauffement {'ok' if warmup_ok else 'ECHEC'}", flush=True)
            children: list[dict] = []
            monitor = run_child("monitor", [str(PY), "-P", "-B",
                                            str(ROOT / "maintenance" / "verify_engine_monitor.py"),
                                            "--engine", "basalt"], out, child_env(out))
            env_child = child_env(out)
            env_child["KIARA_RECETTE_ENGINE_PORT"] = str(bench.PORT)
            voice = run_child("recette-voix", [str(PY), "-P", "-B",
                                               str(ROOT / "maintenance" / "maya" / "recette_voix.py")],
                              out, env_child)
            children.extend((monitor, voice))
            summary["monitor"] = monitor
            summary["voice"] = voice
            summary["children"] = children
            runtime = check_runtime(out, summary)
            all_ok = (warmup_ok and bool(monitor["ok"]) and bool(voice["ok"])
                      and bool(runtime["ok"]))
            code = 0 if all_ok else 1
            print(f"[basalt] voix {'ok' if all_ok else 'ECHEC'} "
                  f"moniteur={'ok' if monitor['ok'] else 'ECHEC'} "
                  f"voix={'ok' if voice['ok'] else 'ECHEC'} "
                  f"runtime={'ok' if runtime['ok'] else 'ECHEC'}", flush=True)
            return code
        summary["mode"] = "full"

        tests = bench.build_tests("full")
        summary["reference"] = {"total": len(tests)}
        results = [bench.run_test(test, model["id"], "basalt", journal, sampling,
                                  args.context) for test in tests]
        summary["reference"]["ok"] = sum(1 for value in results if value)
        print(f"[basalt] reference {summary['reference']['ok']}/{len(tests)}", flush=True)

        summary["direct"] = [{"test": rec["test"], "ok": rec["ok"],
                              "http": rec["http"], "elapsed_s": rec["elapsed_s"]}
                             for rec in direct_tests(journal, model["id"])]

        children: list[dict] = []
        env_child = child_env(out)
        monitor = run_child("monitor", [str(PY), "-P", "-B",
                                        str(ROOT / "maintenance" / "verify_engine_monitor.py"),
                                        "--engine", "basalt"], out, env_child)
        summary["monitor"] = monitor
        children.append(monitor)
        for name, script in (("recette-projets", ROOT / "maintenance" / "maya" / "recette_projets.py"),
                             ("recette-voix", ROOT / "maintenance" / "maya" / "recette_voix.py"),
                             ("recette-vision", ROOT / "maintenance" / "maya" / "recette_vision.py")):
            env_child = child_env(out)
            env_child["KIARA_RECETTE_ENGINE_PORT"] = str(bench.PORT)
            children.append(run_child(name, [str(PY), "-P", "-B", str(script)],
                                      out, env_child))
        hermes = run_child("hermes", [str(PY), "-P", "-B",
                                      str(ROOT / "lanceur" / "validate_hermes_native.py"),
                                      "--model-port", str(bench.PORT),
                                      "--output", str(out / "hermes.json")],
                           out, child_env(out))
        children.append(hermes)
        summary["children"] = children
        hermes_report = out / "hermes.json"
        if hermes_report.is_file():
            try:
                report = json.loads(hermes_report.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                report = {}
            summary["hermes"] = {
                "ok": hermes["ok"], "source_commit": report.get("source_commit"),
                "model": report.get("model"), "checks": report.get("checks"),
                "turns": len(report.get("turns") or []),
                "completed": bool(report.get("completed_epoch")),
                "report": str(hermes_report)}
        else:
            summary["hermes"] = {"ok": False, "report": str(hermes_report),
                                 "motif": "rapport Hermes absent"}
        summary["hermes"]["script"] = str(ROOT / "lanceur" / "validate_hermes_native.py")

        runtime = check_runtime(out, summary)
        all_ok = (summary["reference"]["ok"] == len(tests)
                  and all(rec["ok"] for rec in summary["direct"])
                  and all(child["ok"] for child in children)
                  and bool(runtime["ok"]))
        code = 0 if all_ok else 1
        print(f"[basalt] recette {'ok' if all_ok else 'ECHEC'}", flush=True)
    except KeyboardInterrupt:
        journal.add({"engine": "basalt", "kind": "interruption", "ok": False})
        code = 1
    except Exception as error:  # noqa: BLE001 - consigner tel quel, jamais masquer
        journal.add({"engine": "basalt", "kind": "erreur", "ok": False,
                     "motif": f"{type(error).__name__}: {error}"})
        print(f"[basalt] erreur: {type(error).__name__}: {error}", flush=True)
        code = 2
    finally:
        if sampling is not None:
            try:
                sampling.stop()
            except Exception:  # noqa: BLE001
                pass
        if proc is not None:
            try:
                summary["stop"] = bench.stop_tree(proc)
            except Exception as error:  # noqa: BLE001
                summary["stop"] = {"error": f"{type(error).__name__}: {error}"}
            journal.add({"engine": "basalt", "kind": "arret", "detail": summary["stop"]})
        for handle in files:
            try:
                handle.close()
            except OSError:
                pass
        journal.close()
        try:
            with open(journal.path, encoding="utf-8") as stream:
                for line in stream:
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    if rec.get("test") and rec.get("kind") in DIRECT_KINDS:
                        tokens = rec.get("tokens") or {}
                        summary["tests"].append({
                            "test": rec["test"], "kind": rec["kind"],
                            "http": rec.get("http"), "elapsed_s": rec.get("elapsed_s"),
                            "ok": rec.get("ok"),
                            "prompt_tokens": tokens.get("prompt_tokens"),
                            "completion_tokens": tokens.get("completion_tokens")})
        except OSError:
            pass
        summary["ok"] = code == 0
        path = out / "summary.json"
        try:
            path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
            print(f"[basalt] resume {path}", flush=True)
        except OSError as error:
            print(f"[basalt] resume non ecrit: {type(error).__name__}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
