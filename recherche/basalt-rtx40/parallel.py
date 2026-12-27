"""Banc concurrence reel Basalt RTX40, a lancer SOUS le garde JobObject.

Ce banc ne remplace pas compare.py : il reutilise ses documents et son
echantillonneur, mais mesure la concurrence native du candidat Kiara
(maintenance/basalt/kiara_server.py) sur un port isole (8098 par defaut).
La production 8080 doit rester arretee et n'est jamais touchee.

Appel type (un seul processus garde, port 8098 libre) :

    python "D:\\Serveur IA\\maintenance\\maya\\guarded_compare.py" \
        --out D:\\temp\\basalt-parallel-20261220 \
        --compare "D:\\Serveur IA\\recherche\\basalt-rtx40\\parallel.py" -- \
        --parallel 1,2,4

Pour chaque N de --parallel (1, 2 ou 4, ou la liste 1,2,4) :

- copie maintenance/basalt/basalt.json dans --out, fixe le port isole et le
  journal, preserve GPU0, KV fp8, MTP spec4, reserve et contexte, et ajoute le
  drapeau natif --max-running N ;
- lance le candidat avec le Python du venv Basalt exact ;
- attend /health et /v1/status « loaded », puis verifie que
  concurrency.serving vaut bien N ; si le moteur en accorde moins, consigne
  /metrics et le journal, puis sort en code special 7 sans mesurer ;
- echauffement, puis le meme travail pour tous les N : 4 courts distincts de
  256 jetons (deux essais froid/chaud, groupes sequentiels de taille N),
  melange 8K/32K + 2 courts, deux tours par conversation, annulation bornee ;
- echantillonne /v1/status toutes les 0,25 s pour verifier le recouvrement
  reel et le pic actif, et nvidia-smi/RSS toutes les 5 s ;
- consigne chaque requete et chaque groupe en JSONL, puis un resume JSON avec
  TTFT p50/max, debits par requete et total, completude/qualite, memoire pic
  et slots reellement accordes ;
- arrete enfin tout l'arbre (psutil) ; le JobObject du garde couvre le reste.

Aucune metrique n'est inventee : les jetons et debits de service viennent de
l'usage et des timings du serveur, les latences de perf_counter, le
recouvrement de /v1/status. Les prompts sont deterministes et identiques pour
tous les N ; leurs empreintes SHA-256 sont consignees.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import socket
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:
    import compare  # noqa: E402 - banc voisin, importe sans lancer de moteur
except Exception as error:  # noqa: BLE001 - message clair si le voisin manque
    raise SystemExit(f"parallel.py : compare.py voisin indisponible ({error})")

try:
    import psutil  # noqa: F401 - compare.py en depend deja, garde explicite
except ImportError:  # pragma: no cover - poste de mesure
    raise SystemExit("psutil est requis pour parallel.py")

ENTRY = REPO / "maintenance" / "basalt" / "kiara_server.py"
PROFILE = REPO / "maintenance" / "basalt" / "basalt.json"
DEFAULT_ENTRY = ENTRY
DEFAULT_PROFILE = PROFILE
BASALT_ROOT = compare.BASALT_ROOT
BASALT_PYTHON = compare.BASALT_PYTHON
BASALT_MODEL = compare.BASALT_MODEL

PORT_DEFAUT = 8098
PORT_PRODUCTION = 8080
READY_TIMEOUT_S = 3600.0
REQUEST_TIMEOUT_S = 3600.0
STATUS_PERIOD_S = 0.25
RESOURCE_PERIOD_S = 5.0
MAX_TOKENS = 256
EXIT_CONCURRENCE = 7

RUN_T0 = time.perf_counter()
MODEL: str | None = None

# Quatre courts distincts, identiques pour tous les N et tous les essais. Le
# marqueur est demande en tete pour rester verifiable malgre la limite de 256
# jetons ; la consigne de 300 mots force la longueur (finish_reason length).
SHORT_CASES = [
    ("J7Q-S1-4821", "le fonctionnement d'un systeme de fichiers journalise, "
                    "ses etapes, ses avantages et ses limites"),
    ("K3M-S2-7390", "le cycle de l'eau, de l'evaporation au retour aux oceans, "
                    "avec les mecanismes physiques et des exemples"),
    ("P9R-S3-1684", "l'organisation d'une journee de travail productive : "
                    "priorisation, blocs de concentration, pauses et suivi"),
    ("V5T-S4-9052", "le demarrage d'un ordinateur : firmware, chargeur "
                    "d'amorcage, noyau, services et session utilisateur"),
]

TWO_TURN = [("A", "TC-A-7714"), ("B", "TC-B-3092")]
CANCEL_SURVIVOR = "ABORT-SURV-9173"
CANCEL_VICTIM = "ABORT-VICT-5501"


# --------------------------------------------------------------------- outils
def base_url(port: int) -> str:
    return f"http://127.0.0.1:{int(port)}"


def http_json(port: int, method: str, path: str, body: dict | None = None,
              timeout: float = 60.0) -> tuple[int | None, dict | None, float, str | None]:
    data, headers = None, {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base_url(port) + path, data=data, headers=headers,
                                 method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw, code = response.read(), response.status
    except urllib.error.HTTPError as error:
        raw, code = error.read(), error.code
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return None, None, round(time.perf_counter() - t0, 2), f"{type(error).__name__}: {error}"
    elapsed = round(time.perf_counter() - t0, 2)
    try:
        return code, json.loads(raw.decode("utf-8", "replace")), elapsed, None
    except ValueError:
        return code, None, elapsed, raw.decode("utf-8", "replace")[:1000]


def http_text(port: int, path: str, timeout: float = 60.0,
              accept: str = "text/plain") -> tuple[int | None, str, float, str | None]:
    req = urllib.request.Request(base_url(port) + path, headers={"Accept": accept})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw, code = response.read(), response.status
    except urllib.error.HTTPError as error:
        raw, code = error.read(), error.code
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return None, "", round(time.perf_counter() - t0, 2), f"{type(error).__name__}: {error}"
    return code, raw.decode("utf-8", "replace"), round(time.perf_counter() - t0, 2), None


def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        try:
            return sock.connect_ex(("127.0.0.1", int(port))) != 0
        except OSError:
            return False


def wait_port_free(port: int, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if port_is_free(port):
            return True
        time.sleep(0.25)
    return port_is_free(port)


def groups_of(items: list, size: int) -> list[list]:
    return [items[index:index + size] for index in range(0, len(items), size)]


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", (text or "")).lower()


def marker_in(text: str, marker: str) -> bool:
    return bool(marker) and normalize(marker) in normalize(text)


def prompt_sha(messages: list) -> str:
    raw = json.dumps(messages, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def scan_log(path: Path, needles: tuple[str, ...], limit: int = 20) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    hits = [line.strip() for line in text.splitlines()
            if any(needle in line for needle in needles)]
    return hits[-limit:]


class Journal:
    def __init__(self, path: Path):
        self.path = path
        self._file = open(path, "a", encoding="utf-8")

    def add(self, record: dict) -> None:
        record.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%S"))
        self._file.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._file.flush()

    def close(self) -> None:
        try:
            self._file.close()
        except OSError:
            pass


# ------------------------------------------------------------------- lancement
def prepare_config(parallel: int, out: Path, args: argparse.Namespace) -> tuple[Path, dict]:
    """Copie le profil Kiara, fixe port/journal/options, ajoute --max-running N.

    La copie vit dans --out ; maintenance/basalt/basalt.json n'est jamais ecrit.
    GPU0, KV, MTP spec4, reserve, contexte et vision sont preserves.
    """
    raw = PROFILE.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"profil Basalt non objet JSON : {PROFILE}")
    profile_args = data.get("args") or []
    if not isinstance(profile_args, list):
        raise ValueError("les args du profil Basalt doivent etre une liste")
    profile_args = compare.set_flag(profile_args, "--gpu", "0")
    profile_args = compare.set_flag(profile_args, "--kv", str(args.kv))
    profile_args = compare.set_flag(profile_args, "--spec", "4")
    profile_args = compare.set_flag(profile_args, "--max-context", str(int(args.context)))
    profile_args = compare.set_flag(profile_args, "--vram-reserve-mib", str(int(args.reserve)))
    profile_args = compare.set_flag(profile_args, "--max-running", str(int(parallel)))
    data["args"] = profile_args
    data["host"] = "127.0.0.1"
    data["port"] = int(args.port)
    data["log"] = str(out / f"basalt-engine-n{parallel}.log")
    path = out / f"basalt-parallel-n{parallel}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    meta = {
        "profile_source": str(PROFILE),
        "profile_source_sha256": hashlib.sha256(raw).hexdigest(),
        "profile_source_untouched": PROFILE.read_bytes() == raw,
        "config": str(path),
        "config_sha256": sha256_file(path),
        "port": int(args.port),
        "log": data["log"],
        "context": int(args.context),
        "reserve_mib": int(args.reserve),
        "kv": str(args.kv),
        "max_running": int(parallel),
        "gpu": "0",
        "spec": "4",
        "model_name": data.get("model_name"),
        "model_label": data.get("model_label"),
    }
    return path, meta


def launch_server(config: Path, out: Path, parallel: int) -> tuple[subprocess.Popen, list]:
    """Lance exactement le candidat avec le Python du venv Basalt."""
    cmd = [str(BASALT_PYTHON), "-B", "-u", str(ENTRY), "serve.server",
           "--config", str(config)]
    env = dict(os.environ)
    for key in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(key, None)
    files = [open(out / f"parallel-n{parallel}.stdout.log", "w", encoding="utf-8"),
             open(out / f"parallel-n{parallel}.stderr.log", "w", encoding="utf-8")]
    try:
        proc = subprocess.Popen(cmd, cwd=str(BASALT_ROOT), env=env,
                                stdin=subprocess.DEVNULL,
                                stdout=files[0], stderr=files[1])
    except BaseException:
        for handle in files:
            handle.close()
        raise
    return proc, files


def wait_loaded(port: int, proc: subprocess.Popen, timeout: float
                ) -> tuple[str | None, bool, dict]:
    """Attend /health + /v1/status « loaded », puis rend l'etat de /v1/status."""
    t0 = time.monotonic()
    detail: dict = {}
    while time.monotonic() - t0 < timeout:
        if proc.poll() is not None:
            detail["motif"] = f"processus sorti (code {proc.returncode})"
            return None, False, detail
        hcode, hbody, _, herr = http_json(port, "GET", "/health", timeout=10.0)
        scode, sbody, _, serr = http_json(port, "GET", "/v1/status", timeout=10.0)
        health_loaded = isinstance(hbody, dict) and hbody.get("loaded") is True
        status_loaded = isinstance(sbody, dict) and sbody.get("loaded") is True
        detail = {"health_code": hcode, "status_code": scode,
                  "health_loaded": health_loaded, "status_loaded": status_loaded,
                  "health_error": herr, "status_error": serr,
                  "wait_s": round(time.monotonic() - t0, 1)}
        if hcode == 200 and scode == 200 and health_loaded and status_loaded:
            model = None
            mcode, mbody, _, _ = http_json(port, "GET", "/v1/models", timeout=10.0)
            data = (mbody or {}).get("data") if isinstance(mbody, dict) else None
            if mcode == 200 and isinstance(data, list) and data and isinstance(data[0], dict):
                model = data[0].get("id")
            detail["models_code"] = mcode
            return model, True, {"status": sbody, **detail}
        time.sleep(2.0)
    detail["motif"] = f"delai de {timeout:.0f} s depasse"
    return None, False, detail


def verify_slots(port: int, parallel: int) -> tuple[bool, dict]:
    code, body, _, error = http_json(port, "GET", "/v1/status", timeout=10.0)
    if code != 200 or not isinstance(body, dict):
        return False, {"code": code, "error": error}
    concurrency = body.get("concurrency") or {}
    try:
        serving = int(concurrency.get("serving"))
    except (TypeError, ValueError):
        serving = None
    try:
        requested = int(concurrency.get("requested"))
    except (TypeError, ValueError):
        requested = None
    return serving == parallel, {
        "serving": serving, "requested": requested,
        "requested_matches_parallel": requested == parallel,
        "serving_equals_requested": serving == requested,
        "concurrency": concurrency,
    }


def metrics_snapshot(port: int) -> dict:
    jcode, jbody, jerr_s, jerr = http_json(port, "GET", "/metrics", timeout=10.0)
    pcode, ptext, perr_s, perr = http_text(port, "/metrics?format=prometheus",
                                           timeout=10.0)
    wanted = ("basalt_requests_running", "basalt_requests_waiting",
              "basalt_request_slots", "basalt_kv_cache", "basalt_preempt",
              "basalt_gpu_memory_used_bytes", "basalt_generation_tokens_total")
    lines = [line for line in ptext.splitlines()
             if line and not line.startswith("#")
             and any(line.startswith(name) for name in wanted)]
    return {"json_code": jcode, "json": jbody, "json_error": jerr,
            "prometheus_code": pcode, "prometheus": lines[:80],
            "prometheus_error": perr}


def concurrency_reason(port: int, parallel: int, out: Path) -> dict:
    metrics = metrics_snapshot(port)
    lines = []
    for name in (f"parallel-n{parallel}.stdout.log", f"basalt-engine-n{parallel}.log"):
        lines += scan_log(out / name, ("--max-running", "slots ", "kv", "error",
                                       "running requests asked", "engine runs",
                                       "warning"))
    return {"requested_parallel": parallel, "metrics": metrics,
            "log": lines[-20:]}


# ------------------------------------------------------------------- flux SSE
def build_payload(messages: list, max_tokens: int) -> dict:
    payload = {
        "messages": messages,
        "max_tokens": int(max_tokens),
        "temperature": 0,
        "top_p": 1,
        "min_p": 0,
        "reasoning_effort": "low",
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if MODEL:
        payload["model"] = MODEL
    return payload


def stream_chat(port: int, payload: dict, *, session_id: str, request_id: str,
                timeout: float, abort_event: threading.Event | None = None,
                first_token_event: threading.Event | None = None) -> dict:
    """Une requete SSE ; TTFT au premier jeton de raisonnement ou de contenu."""
    url = base_url(port) + "/v1/chat/completions"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "x-session-id": session_id,
        "x-client-request-id": request_id,
        "x-request-id": request_id,
    }
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    t0 = time.perf_counter()
    out: dict = {
        "session_id": session_id, "request_id": request_id,
        "http_code": None, "http_ok": False, "error": None,
        "done": False, "completed": False, "finish_reason": None,
        "content": "", "reasoning": "",
        "ttft_s": None, "first_content_s": None, "first_reasoning_s": None,
        "usage": None, "timings": None, "chunks": 0,
        "aborted_by_client": False,
        "t0": t0, "t1": None, "start_s": round(t0 - RUN_T0, 3),
        "end_s": None, "total_s": None,
    }
    response = None
    try:
        response = urllib.request.urlopen(req, timeout=timeout)
        out["http_code"] = getattr(response, "status", None) or response.getcode()
        while True:
            if abort_event is not None and abort_event.is_set():
                out["aborted_by_client"] = True
                break
            raw = response.readline()
            if not raw:
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line or line.startswith(":") or not line.startswith("data:"):
                continue
            text = line[5:].strip()
            if text == "[DONE]":
                out["done"] = True
                break
            try:
                obj = json.loads(text)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            if obj.get("error"):
                out["error"] = obj["error"]
            out["chunks"] += 1
            if isinstance(obj.get("usage"), dict):
                out["usage"] = obj["usage"]
            if isinstance(obj.get("timings"), dict):
                out["timings"] = obj["timings"]
            for choice in obj.get("choices") or []:
                if not isinstance(choice, dict):
                    continue
                delta = choice.get("delta") or {}
                now = time.perf_counter()
                reasoning = delta.get("reasoning_content")
                if isinstance(reasoning, str) and reasoning:
                    out["reasoning"] += reasoning
                    if out["first_reasoning_s"] is None:
                        out["first_reasoning_s"] = now - t0
                    if out["ttft_s"] is None:
                        out["ttft_s"] = now - t0
                        if first_token_event is not None:
                            first_token_event.set()
                content = delta.get("content")
                if isinstance(content, str) and content:
                    out["content"] += content
                    if out["first_content_s"] is None:
                        out["first_content_s"] = now - t0
                    if out["ttft_s"] is None:
                        out["ttft_s"] = now - t0
                        if first_token_event is not None:
                            first_token_event.set()
                if choice.get("finish_reason"):
                    out["finish_reason"] = choice["finish_reason"]
    except urllib.error.HTTPError as error:
        out["http_code"] = error.code
        try:
            out["error"] = error.read().decode("utf-8", "replace")[:1000]
        except OSError:
            out["error"] = f"HTTPError {error.code}"
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        out["error"] = f"{type(error).__name__}: {error}"
    finally:
        t1 = time.perf_counter()
        out["t1"] = t1
        out["end_s"] = round(t1 - RUN_T0, 3)
        out["total_s"] = round(t1 - t0, 3)
        if response is not None:
            try:
                response.close()
            except OSError:
                pass
        if abort_event is not None and abort_event.is_set():
            out["aborted_by_client"] = True

    tokens = compare.tokens_from_usage(out.get("usage"))
    out["prompt_tokens"] = tokens.get("prompt_tokens")
    out["completion_tokens"] = tokens.get("completion_tokens")
    out["total_tokens"] = tokens.get("total_tokens")
    out["reasoning_tokens"] = tokens.get("reasoning_tokens")
    out["http_ok"] = out["http_code"] == 200
    out["completed"] = bool(
        (out["done"] or out["finish_reason"] is not None)
        and not out["aborted_by_client"])
    completion = out.get("completion_tokens")
    if (isinstance(completion, int) and completion > 0
            and out["ttft_s"] is not None and out["total_s"] is not None
            and out["total_s"] - out["ttft_s"] > 0):
        out["generation_rate_tok_s"] = round(
            completion / (out["total_s"] - out["ttft_s"]), 2)
    else:
        out["generation_rate_tok_s"] = None
    timings = out.get("timings") or {}
    out["service_prompt_per_second"] = timings.get("prompt_per_second")
    out["service_predicted_per_second"] = timings.get("predicted_per_second")
    out["service_predicted_n"] = timings.get("predicted_n")
    out["service_cache_n"] = timings.get("cache_n")
    return out


def run_stream_test(port: int, test: dict, *, session_id: str, request_id: str,
                    timeout: float, abort_event: threading.Event | None = None,
                    first_token_event: threading.Event | None = None,
                    extra: dict | None = None) -> dict:
    payload = build_payload(test["messages"], test["max_tokens"])
    result = stream_chat(port, payload, session_id=session_id,
                         request_id=request_id, timeout=timeout,
                         abort_event=abort_event,
                         first_token_event=first_token_event)
    result.update({
        "id": test["id"], "kind": test["kind"],
        "expected": test.get("expected"),
        "max_tokens": test["max_tokens"],
        "prompt_sha256": prompt_sha(test["messages"]),
        "prompt_chars": compare.prompt_chars(test["messages"]),
    })
    expected = test.get("expected")
    if expected:
        result["marker_in_content"] = marker_in(result.get("content"), expected)
        result["marker_in_reasoning"] = marker_in(result.get("reasoning"), expected)
        result["quality_ok"] = bool(result["marker_in_content"])
    else:
        result["marker_in_content"] = None
        result["marker_in_reasoning"] = None
        result["quality_ok"] = None
    if extra:
        result.update(extra)
    result["content"] = (result.get("content") or "")[:4000]
    result["reasoning"] = (result.get("reasoning") or "")[:2000]
    return result


def barrier_worker(port: int, test: dict, session_id: str, request_id: str,
                   barrier: threading.Barrier, timeout: float,
                   extra: dict | None = None) -> dict:
    try:
        barrier.wait(timeout=120)
    except threading.BrokenBarrierError:
        pass
    return run_stream_test(port, test, session_id=session_id,
                           request_id=request_id, timeout=timeout, extra=extra)


def cancel_worker(port: int, test: dict, session_id: str, request_id: str,
                  barrier: threading.Barrier, timeout: float,
                  abort_event: threading.Event,
                  first_token_event: threading.Event,
                  extra: dict | None = None) -> dict:
    try:
        barrier.wait(timeout=120)
    except threading.BrokenBarrierError:
        pass
    return run_stream_test(port, test, session_id=session_id,
                           request_id=request_id, timeout=timeout,
                           abort_event=abort_event,
                           first_token_event=first_token_event, extra=extra)


# --------------------------------------------------------------------- sondes
class StatusPoller(threading.Thread):
    """Lit /v1/status toutes les 0,25 s pour prouver le recouvrement reel."""

    def __init__(self, port: int, period: float = STATUS_PERIOD_S):
        super().__init__(name="parallel-statut", daemon=True)
        self.port = port
        self.period = period
        self._halt = threading.Event()
        self._lock = threading.Lock()
        self.samples: list[dict] = []
        self.errors = 0

    def run(self) -> None:
        while not self._halt.is_set():
            started = time.perf_counter()
            code, body, _, _ = http_json(self.port, "GET", "/v1/status", timeout=5.0)
            if code == 200 and isinstance(body, dict):
                concurrency = body.get("concurrency") or {}
                activity = body.get("activity") or {}
                with self._lock:
                    self.samples.append({
                        "t": started,
                        "running": concurrency.get("running"),
                        "queued": concurrency.get("queued"),
                        "preempted": concurrency.get("preempted"),
                        "serving": concurrency.get("serving"),
                        "in_flight": activity.get("in_flight"),
                    })
            else:
                with self._lock:
                    self.errors += 1
            remaining = self.period - (time.perf_counter() - started)
            if remaining > 0:
                self._halt.wait(remaining)

    def window(self, t0: float, t1: float) -> dict:
        with self._lock:
            subset = [sample for sample in self.samples
                      if t0 - 0.05 <= sample["t"] <= t1 + 0.05]
        running = [int(sample["running"] or 0) for sample in subset]
        in_flight = [int(sample["in_flight"] or 0) for sample in subset]
        return {
            "samples": len(subset),
            "peak_running": max(running, default=0),
            "peak_in_flight": max(in_flight, default=0),
            "samples_running_ge_2": sum(1 for value in running if value >= 2),
        }

    def peak(self) -> int:
        with self._lock:
            return max((int(sample["running"] or 0) for sample in self.samples),
                       default=0)

    def stop(self) -> None:
        self._halt.set()
        self.join(timeout=5.0)


# --------------------------------------------------------------------- travail
def make_short_test(index: int) -> dict:
    marker, theme = SHORT_CASES[index]
    prompt = (f"Commence ta reponse par la ligne exacte « CODE {marker} ». "
              f"Puis redige un texte detaille d'environ 300 mots : {theme}. "
              "Developpe en paragraphes complets.")
    return {"id": f"short{index + 1}", "kind": "short", "expected": marker,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": MAX_TOKENS}


def make_mixed_tests() -> list[dict]:
    tune = compare.build_tests("tune")
    docs = {test["id"]: test for test in tune if test.get("kind") == "document"}
    long8k = dict(docs["doc8192"])
    long32k = dict(docs["doc32768"])
    long8k["expected"] = long8k["marker"]
    long32k["expected"] = long32k["marker"]
    # Ordre interleave : chaque court partage un groupe avec un long des N>=2.
    return [long8k, make_short_test(0), make_short_test(1), long32k]


def warmup(port: int, journal: Journal, parallel: int) -> dict:
    test = {"id": "warmup", "kind": "warmup",
            "messages": [{"role": "user",
                          "content": "Reponds uniquement par le mot « pret »."}],
            "max_tokens": 16}
    result = run_stream_test(port, test, session_id=str(uuid.uuid4()),
                             request_id=str(uuid.uuid4()),
                             timeout=min(REQUEST_TIMEOUT_S, 600.0))
    journal.add({"kind": "warmup", "parallel": parallel, **result})
    return result


def wait_idle(port: int, timeout: float = 120.0) -> tuple[bool, float]:
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < timeout:
        code, body, _, _ = http_json(port, "GET", "/v1/status", timeout=5.0)
        if code == 200 and isinstance(body, dict):
            concurrency = body.get("concurrency") or {}
            activity = body.get("activity") or {}
            running = int(concurrency.get("running") or 0)
            in_flight = int(activity.get("in_flight") or 0)
            if running == 0 and in_flight == 0:
                return True, round(time.perf_counter() - t0, 2)
        time.sleep(STATUS_PERIOD_S)
    return False, round(time.perf_counter() - t0, 2)


def run_short_suite(parallel: int, args: argparse.Namespace, journal: Journal,
                    pool: ThreadPoolExecutor, poller: StatusPoller
                    ) -> tuple[list[dict], list[dict]]:
    runs: list[dict] = []
    groups: list[dict] = []
    for trial in ("cold", "warm"):
        for group_index, indices in enumerate(groups_of(list(range(4)), parallel)):
            barrier = threading.Barrier(len(indices))
            futures = []
            for index in indices:
                test = make_short_test(index)
                futures.append(pool.submit(
                    barrier_worker, args.port, test, str(uuid.uuid4()),
                    str(uuid.uuid4()), barrier,
                    min(args.request_timeout, 600.0),
                    {"trial": trial, "group": group_index}))
            results = [future.result() for future in futures]
            t0 = min(result["t0"] for result in results)
            t1 = max(result["t1"] for result in results)
            overlap = poller.window(t0, t1)
            tokens = sum(int(result.get("completion_tokens") or 0)
                         for result in results)
            wall = t1 - t0
            group = {
                "kind": "short_group", "parallel": parallel, "trial": trial,
                "group": group_index, "size": len(results),
                "wall_s": round(wall, 3), "tokens_sum": tokens,
                "tokens_per_s": round(tokens / wall, 2) if wall > 0 else None,
                "overlap": overlap,
                "verified_overlap": (overlap["peak_running"] >= len(results)
                                     if len(results) > 1 else None),
                "requests": [result["id"] for result in results],
            }
            journal.add(group)
            groups.append(group)
            runs.extend(results)
            for result in results:
                journal.add({"kind": "request", "suite": "short",
                             "parallel": parallel, **result})
    return runs, groups


def run_mixed_suite(parallel: int, args: argparse.Namespace, journal: Journal,
                    pool: ThreadPoolExecutor, poller: StatusPoller
                    ) -> tuple[list[dict], list[dict]]:
    tests = make_mixed_tests()
    runs: list[dict] = []
    groups: list[dict] = []
    for group_index, group_tests in enumerate(groups_of(tests, parallel)):
        barrier = threading.Barrier(len(group_tests))
        futures = []
        for test in group_tests:
            futures.append(pool.submit(
                barrier_worker, args.port, test, str(uuid.uuid4()),
                str(uuid.uuid4()), barrier,
                max(args.request_timeout, 1800.0),
                {"group": group_index}))
        results = [future.result() for future in futures]
        strict_longs = [test["id"] for test in group_tests
                        if test.get("kind") == "document"]
        for result in results:
            result["group_longs"] = strict_longs
            result["under_long"] = bool(result["kind"] == "short"
                                         and strict_longs
                                         and len(group_tests) > 1)
        t0 = min(result["t0"] for result in results)
        t1 = max(result["t1"] for result in results)
        overlap = poller.window(t0, t1)
        tokens = sum(int(result.get("completion_tokens") or 0)
                     for result in results)
        wall = t1 - t0
        group = {
            "kind": "mixed_group", "parallel": parallel,
            "group": group_index, "size": len(results),
            "records": [test["id"] for test in group_tests],
            "time_to_last_s": round(wall, 3), "tokens_sum": tokens,
            "tokens_per_s": round(tokens / wall, 2) if wall > 0 else None,
            "overlap": overlap,
            "verified_overlap": (overlap["peak_running"] >= len(results)
                                 if len(results) > 1 else None),
            "short_under_long": [
                {"id": result["id"], "latency_s": result.get("total_s"),
                 "co_longs": strict_longs}
                for result in results
                if result["kind"] == "short" and strict_longs
                and len(group_tests) > 1
            ],
        }
        journal.add(group)
        groups.append(group)
        runs.extend(results)
        for result in results:
            journal.add({"kind": "request", "suite": "mixed",
                         "parallel": parallel, **result})
    return runs, groups


def run_two_turn(parallel: int, args: argparse.Namespace, journal: Journal,
                 pool: ThreadPoolExecutor) -> list[dict]:
    conversations = [{"id": conv_id, "marker": marker,
                      "session_id": str(uuid.uuid4())}
                     for conv_id, marker in TWO_TURN]
    group_size = min(parallel, len(conversations))
    records: list[dict] = []

    def run_turn(turn: int, messages_for):
        for chunk in groups_of(conversations, group_size):
            barrier = threading.Barrier(len(chunk))
            futures = []
            for conversation in chunk:
                test = messages_for(conversation)
                futures.append(pool.submit(
                    barrier_worker, args.port, test,
                    conversation["session_id"], str(uuid.uuid4()), barrier,
                    min(args.request_timeout, 600.0),
                    {"conversation": conversation["id"], "turn": turn,
                     "interleaved": parallel > 1}))
            for future in futures:
                result = future.result()
                journal.add({"kind": "request", "suite": "two-turn",
                             "parallel": parallel, **result})
                records.append(result)

    def turn1_test(conversation):
        return {
            "id": f"turn1-{conversation['id']}",
            "kind": "two-turn-turn1", "expected": None,
            "messages": [{"role": "user", "content":
                          f"Retiens ce code secret : {conversation['marker']}. "
                          "Reponds uniquement par OK."}],
            "max_tokens": 16,
        }

    run_turn(1, turn1_test)

    first_user = {}
    for record in records:
        if record.get("turn") == 1:
            conversation = record["conversation"]
            first_user[conversation] = (
                f"Retiens ce code secret : {dict(TWO_TURN)[conversation]}. "
                "Reponds uniquement par OK.")
    assistant_text = {record["conversation"]: (record.get("content") or "")
                      for record in records if record.get("turn") == 1}

    def turn2_test(conversation):
        messages = [
            {"role": "user", "content": first_user.get(conversation["id"], "")},
            {"role": "assistant", "content": assistant_text.get(conversation["id"], "")},
            {"role": "user", "content":
             "Quel code secret t'ai-je demande de retenir ? "
             "Reponds uniquement par ce code."},
        ]
        return {
            "id": f"turn2-{conversation['id']}",
            "kind": "two-turn-turn2", "expected": conversation["marker"],
            "messages": messages, "max_tokens": 32,
        }

    run_turn(2, turn2_test)
    return records


def run_cancellation(parallel: int, args: argparse.Namespace, journal: Journal,
                     pool: ThreadPoolExecutor) -> dict:
    if parallel < 2:
        record = {"kind": "cancellation", "parallel": parallel, "skipped": True,
                  "reason": "slot unique (--parallel 1) : annulation non isolee"}
        journal.add(record)
        return record

    def cancel_test(test_id: str, marker: str) -> dict:
        prompt = (f"Commence ta reponse par la ligne exacte « CODE {marker} ». "
                  "Puis redige un texte detaille d'environ 300 mots sur le "
                  "fonctionnement d'un cache memoire et ses politiques.")
        return {"id": test_id, "kind": "cancel", "expected": marker,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": MAX_TOKENS}

    survivor_test = cancel_test("cancel-survivor", CANCEL_SURVIVOR)
    victim_test = cancel_test("cancel-victim", CANCEL_VICTIM)
    barrier = threading.Barrier(2)
    abort_event = threading.Event()
    victim_first = threading.Event()
    survivor_future = pool.submit(
        barrier_worker, args.port, survivor_test, str(uuid.uuid4()),
        str(uuid.uuid4()), barrier, min(args.request_timeout, 900.0),
        {"cancellation": "survivor"})
    victim_future = pool.submit(
        cancel_worker, args.port, victim_test, str(uuid.uuid4()),
        str(uuid.uuid4()), barrier, min(args.request_timeout, 900.0),
        abort_event, victim_first, {"cancellation": "victim"})
    first_token_seen = victim_first.wait(timeout=45.0)
    abort_event.set()
    survivor = survivor_future.result()
    victim = victim_future.result()
    settled, settle_s = wait_idle(args.port, timeout=180.0)
    survivor["quality_ok"] = bool(
        marker_in(survivor.get("content"), CANCEL_SURVIVOR))
    record = {
        "kind": "cancellation", "parallel": parallel, "skipped": False,
        "abort_after_first_token": first_token_seen,
        "survivor": {key: survivor.get(key) for key in (
            "id", "http_ok", "completed", "quality_ok", "ttft_s", "total_s",
            "completion_tokens", "error")},
        "victim": {key: victim.get(key) for key in (
            "id", "http_ok", "completed", "aborted_by_client", "ttft_s",
            "total_s", "completion_tokens", "error")},
        "survivor_quality_ok": bool(survivor.get("quality_ok")),
        "victim_aborted": bool(victim.get("aborted_by_client")),
        "settled": settled, "settle_s": settle_s,
    }
    journal.add(record)
    for result in (survivor, victim):
        journal.add({"kind": "request", "suite": "cancel",
                     "parallel": parallel, **result})
    return record


# ---------------------------------------------------------------------- resume
def completion_ok(result: dict) -> bool:
    return bool(result.get("http_ok") and result.get("completed")
                and not result.get("aborted_by_client"))


def percentile(values: list, share: float) -> float | None:
    clean = sorted(value for value in values
                   if isinstance(value, (int, float)))
    if not clean:
        return None
    if share == 0.50:
        return round(float(statistics.median(clean)), 3)
    index = max(0, min(len(clean) - 1, int(round(share * (len(clean) - 1)))))
    return round(clean[index], 3)


def summarize_run(parallel: int, args: argparse.Namespace, model: str | None,
                  status: dict, config_meta: dict, warm: dict,
                  short_runs: list[dict], short_groups: list[dict],
                  mixed_runs: list[dict], mixed_groups: list[dict],
                  two_turn: list[dict], cancellation: dict,
                  snapshot: dict, poller: StatusPoller) -> dict:
    concurrency = status.get("concurrency") or {}
    ttft = [result["ttft_s"] for result in short_runs
            if result.get("ttft_s") is not None]
    rates = [result["generation_rate_tok_s"] for result in short_runs
             if result.get("generation_rate_tok_s") is not None]
    service_rates = [result["service_predicted_per_second"]
                     for result in short_runs
                     if result.get("service_predicted_per_second") is not None]
    total_tokens = sum(int(result.get("completion_tokens") or 0)
                       for result in short_runs)
    total_wall = sum(float(group["wall_s"]) for group in short_groups)
    overlap_groups = [group for group in short_groups + mixed_groups
                      if group["size"] > 1]
    verified_overlap = (all(group["verified_overlap"] for group in overlap_groups)
                        if overlap_groups else None)
    peak_active = max((group["overlap"]["peak_running"]
                       for group in short_groups + mixed_groups), default=0)
    mixed_short_under_long = [
        {"id": result["id"], "latency_s": result.get("total_s"),
         "co_longs": result.get("group_longs")}
        for result in mixed_runs
        if result.get("under_long")
    ]
    mixed_all = mixed_runs
    mixed_wall = (max(result["t1"] for result in mixed_all)
                  - min(result["t0"] for result in mixed_all)) if mixed_all else None
    turn2 = [record for record in two_turn if record.get("turn") == 2]
    completion_all = short_runs + mixed_runs
    return {
        "parallel": parallel,
        "result": "ok",
        "model": model,
        "granted_serving": concurrency.get("serving"),
        "requested_slots": concurrency.get("requested"),
        "slots_match": concurrency.get("serving") == parallel,
        "requested_matches_parallel": concurrency.get("requested") == parallel,
        "serving_equals_requested": (concurrency.get("serving")
                                     == concurrency.get("requested")),
        "verified_overlap": verified_overlap,
        "overlap_note": (None if overlap_groups else
                         "aucun groupe concurrent (slot unique)"),
        "overlap_verified_groups": (
            sum(1 for group in overlap_groups if group["verified_overlap"]),
            len(overlap_groups)),
        "peak_active": peak_active,
        "warmup": {"http_ok": warm.get("http_ok"),
                   "completed": warm.get("completed"),
                   "ttft_s": warm.get("ttft_s"),
                   "completion_tokens": warm.get("completion_tokens")},
        "short": {
            "requests": len(short_runs),
            "ttft_p50_s": percentile(ttft, 0.50),
            "ttft_max_s": round(max(ttft), 3) if ttft else None,
            "generation_rate_p50_tok_s": percentile(rates, 0.50),
            "generation_rate_min_tok_s": round(min(rates), 2) if rates else None,
            "service_rate_p50_tok_s": percentile(service_rates, 0.50),
            "total_tokens": total_tokens,
            "total_wall_s": round(total_wall, 3),
            "total_tokens_per_s": (round(total_tokens / total_wall, 2)
                                   if total_wall > 0 else None),
            "completion_ok": sum(1 for result in short_runs
                                if completion_ok(result)),
            "accuracy_ok": sum(1 for result in short_runs
                              if result.get("quality_ok") is True),
            "min_256_ok": sum(1 for result in short_runs
                             if int(result.get("completion_tokens") or 0) >= MAX_TOKENS),
            "total": len(short_runs),
            "groups": short_groups,
            "per_request": [{
                "id": result["id"], "trial": result.get("trial"),
                "ttft_s": result.get("ttft_s"),
                "total_s": result.get("total_s"),
                "completion_tokens": result.get("completion_tokens"),
                "generation_rate_tok_s": result.get("generation_rate_tok_s"),
                "service_predicted_per_second":
                    result.get("service_predicted_per_second"),
                "http_ok": result.get("http_ok"),
                "completed": result.get("completed"),
                "quality_ok": result.get("quality_ok"),
                "finish_reason": result.get("finish_reason"),
            } for result in short_runs],
        },
        "mixed": {
            "requests": len(mixed_runs),
            "wall_span_s": round(mixed_wall, 3) if mixed_wall is not None else None,
            "completion_ok": sum(1 for result in mixed_runs
                                if completion_ok(result)),
            "accuracy_ok": sum(1 for result in mixed_runs
                              if result.get("quality_ok") is True),
            "total": len(mixed_runs),
            "short_under_long": mixed_short_under_long,
            "short_under_long_p50_s": percentile(
                [item["latency_s"] for item in mixed_short_under_long
                 if item["latency_s"] is not None], 0.50),
            "short_under_long_note": (
                "aucun court ne partage un groupe avec un long (--parallel 1)"
                if parallel == 1 else None),
            "groups": mixed_groups,
            "per_request": [{
                "id": result["id"], "kind": result["kind"],
                "total_s": result.get("total_s"),
                "prompt_tokens": result.get("prompt_tokens"),
                "completion_tokens": result.get("completion_tokens"),
                "service_prompt_per_second":
                    result.get("service_prompt_per_second"),
                "http_ok": result.get("http_ok"),
                "completed": result.get("completed"),
                "quality_ok": result.get("quality_ok"),
                "marker_in_content": result.get("marker_in_content"),
            } for result in mixed_runs],
        },
        "two_turn": {
            "interleaved": parallel > 1,
            "turn2_completion_ok": sum(1 for record in turn2
                                       if completion_ok(record)),
            "turn2_accuracy_ok": sum(1 for record in turn2
                                     if record.get("quality_ok") is True),
            "turn2_total": len(turn2),
            "records": [{
                "id": record["id"], "conversation": record.get("conversation"),
                "turn": record.get("turn"), "http_ok": record.get("http_ok"),
                "completed": record.get("completed"),
                "quality_ok": record.get("quality_ok"),
                "expected": record.get("expected"),
                "marker_in_content": record.get("marker_in_content"),
                "session_id": record.get("session_id"),
            } for record in two_turn],
        },
        "cancellation": cancellation,
        "peak_memory": {
            "rss_max_mib": snapshot.get("rss_max_mib"),
            "gpu_max_mib": snapshot.get("gpu_max_mib"),
            "gpu_now_mib": snapshot.get("gpu_mib"),
        },
        "status": {
            "loaded": status.get("loaded"),
            "context_native": (status.get("context") or {}).get("native"),
            "concurrency_at_ready": concurrency,
            "vram": status.get("vram"),
        },
        "config": config_meta,
        "poll_errors": poller.errors,
        "peak_active_poller": poller.peak(),
        "completion_ok": sum(1 for result in completion_all
                            if completion_ok(result)),
        "completion_total": len(completion_all),
    }


# ------------------------------------------------------------------- execution
def preflight(args: argparse.Namespace) -> str | None:
    if not 1 <= args.port <= 65535:
        return f"port invalide : {args.port}"
    if args.port == PORT_PRODUCTION:
        return f"port {PORT_PRODUCTION} reserve a la production : choisir un port isole"
    for path in (BASALT_ROOT, BASALT_PYTHON, BASALT_MODEL, ENTRY, PROFILE):
        if not Path(path).exists():
            return f"chemin requis absent : {path}"
    if not Path(BASALT_MODEL).is_file():
        return f"modele Basalt absent : {BASALT_MODEL}"
    if not Path(BASALT_PYTHON).is_file():
        return f"python du venv Basalt absent : {BASALT_PYTHON}"
    if not port_is_free(PORT_PRODUCTION):
        return (f"production {PORT_PRODUCTION} ouverte : arreter le service "
                "avant le banc")
    if not port_is_free(args.port):
        return f"port {args.port} deja ouvert : arreter le service avant le banc"
    return None


def run_one(parallel: int, args: argparse.Namespace, out: Path, journal: Journal,
            pool: ThreadPoolExecutor, summary: dict) -> int:
    global MODEL
    config, config_meta = prepare_config(parallel, out, args)
    cmd = [str(BASALT_PYTHON), "-B", "-u", str(ENTRY), "serve.server",
           "--config", str(config)]
    journal.add({"kind": "launch", "parallel": parallel, "cmd": cmd,
                 "cwd": str(BASALT_ROOT), "config": config_meta})
    proc, files = launch_server(config, out, parallel)
    poller: StatusPoller | None = None
    sampling = None
    sampling_started = False
    try:
        model, ready, detail = wait_loaded(args.port, proc, READY_TIMEOUT_S)
        journal.add({"kind": "ready", "parallel": parallel, "ok": ready,
                     "model": model, "detail": detail})
        if not ready:
            summary["runs"].append({"parallel": parallel, "result": "not_ready",
                                    "detail": detail})
            return 2
        MODEL = model or config_meta.get("model_name")
        status = detail["status"]
        match, slots = verify_slots(args.port, parallel)
        if not match:
            reason = concurrency_reason(args.port, parallel, out)
            record = {"kind": "concurrency_refused", "parallel": parallel,
                      "slots": slots, "reason": reason}
            journal.add(record)
            summary["runs"].append({
                "parallel": parallel, "result": "concurrency_refused",
                "granted_serving": slots.get("serving"),
                "requested_slots": slots.get("requested"),
                "slots_match": False, "detail": slots, "reason": reason,
            })
            return EXIT_CONCURRENCE

        sampling = compare.Sampling(proc, period=RESOURCE_PERIOD_S)
        sampling.start()
        sampling_started = True
        poller = StatusPoller(args.port)
        poller.start()

        warm = warmup(args.port, journal, parallel)
        idle, idle_s = wait_idle(args.port, timeout=180.0)
        journal.add({"kind": "warmup_idle", "parallel": parallel,
                     "idle": idle, "idle_s": idle_s})
        if not idle:
            summary["runs"].append({
                "parallel": parallel, "result": "warmup_not_idle",
                "idle_s": idle_s, "warmup": warm,
            })
            return 2
        match, slots = verify_slots(args.port, parallel)
        if not match:
            reason = concurrency_reason(args.port, parallel, out)
            record = {"kind": "concurrency_refused", "parallel": parallel,
                      "phase": "after_warmup", "slots": slots, "reason": reason}
            journal.add(record)
            summary["runs"].append({
                "parallel": parallel, "result": "concurrency_refused",
                "phase": "after_warmup",
                "granted_serving": slots.get("serving"),
                "requested_slots": slots.get("requested"),
                "slots_match": False, "detail": slots, "reason": reason,
            })
            return EXIT_CONCURRENCE

        short_runs, short_groups = run_short_suite(parallel, args, journal, pool,
                                                   poller)
        mixed_runs, mixed_groups = run_mixed_suite(parallel, args, journal, pool,
                                                   poller)
        two_turn = run_two_turn(parallel, args, journal, pool)
        cancellation = run_cancellation(parallel, args, journal, pool)
        settled, settle_s = wait_idle(args.port, timeout=180.0)
        journal.add({"kind": "final_idle", "parallel": parallel,
                     "settled": settled, "settle_s": settle_s})
        snapshot = sampling.snapshot()
        run_summary = summarize_run(
            parallel, args, model, status, config_meta, warm, short_runs,
            short_groups, mixed_runs, mixed_groups, two_turn, cancellation,
            snapshot, poller)
        summary["runs"].append(run_summary)
        journal.add({"kind": "run_summary", "parallel": parallel,
                     "summary": run_summary})
        return 0
    finally:
        if poller is not None:
            try:
                poller.stop()
            except Exception:  # noqa: BLE001 - le nettoyage continue
                pass
        if sampling is not None and sampling_started:
            try:
                sampling.stop()
            except Exception:  # noqa: BLE001
                pass
        try:
            info = compare.stop_tree(proc)
        except Exception as error:  # noqa: BLE001 - l'arret ne doit rien masquer
            info = {"error": f"{type(error).__name__}: {error}"}
        for handle in files:
            try:
                handle.close()
            except OSError:
                pass
        freed = wait_port_free(args.port, timeout=60.0)
        journal.add({"kind": "arret", "parallel": parallel, "detail": info,
                     "port_free": freed})


def _parallels(text: str) -> list[int]:
    values: list[int] = []
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        try:
            value = int(part)
        except ValueError:
            raise argparse.ArgumentTypeError(
                f"attendu 1, 2 ou 4 (ou une liste), pas {part!r}") from None
        if value not in (1, 2, 4):
            raise argparse.ArgumentTypeError(
                f"attendu 1, 2 ou 4, pas {value}")
        if value not in values:
            values.append(value)
    if not values:
        raise argparse.ArgumentTypeError("au moins une valeur 1, 2 ou 4")
    return values


def analyser_cli(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="parallel.py",
        description="Banc concurrence Basalt isole (sous guarded_compare.py)")
    parser.add_argument("--out", type=Path, required=True,
                        help="dossier des mesures (obligatoire, transmis par le garde)")
    parser.add_argument("--parallel", type=_parallels, default=_parallels("1,2,4"),
                        help="1|2|4, ou liste 1,2,4 (defaut) : un passage par N")
    parser.add_argument("--context", type=int, default=524288,
                        help="contexte maximal (defaut 524288)")
    parser.add_argument("--reserve", type=int, default=2048,
                        help="reserve VRAM en Mio (--vram-reserve-mib, defaut 2048)")
    parser.add_argument("--kv", choices=["fp8", "int8"], default="fp8",
                        help="type de cache KV (defaut fp8)")
    parser.add_argument("--port", type=int, default=PORT_DEFAUT,
                        help=f"port isole du candidat (defaut {PORT_DEFAUT})")
    parser.add_argument("--basalt-root", type=Path, default=None,
                        help="racine runtime Basalt ; bin/ et .venv/ en derivent "
                             "(defaut : runtime fixe du poste)")
    parser.add_argument("--basalt-entry", type=Path, default=None,
                        help="adaptateur exact a lancer (defaut : "
                             "maintenance/basalt/kiara_server.py)")
    parser.add_argument("--basalt-config", type=Path, default=None,
                        help="profil JSON exact du candidat (defaut : "
                             "maintenance/basalt/basalt.json)")
    parser.add_argument("--request-timeout", type=float, default=REQUEST_TIMEOUT_S,
                        help="delai maximal d'une requete en secondes")
    return parser.parse_args(argv)


def _chemin_absolu(option: str, value: Path | None) -> Path | None:
    if value is None:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise SystemExit(f"{option} exige un chemin absolu")
    return path


def main(argv: list[str] | None = None) -> int:
    global RUN_T0, ENTRY, PROFILE, BASALT_ROOT, BASALT_PYTHON
    args = analyser_cli(sys.argv[1:] if argv is None else argv)
    RUN_T0 = time.perf_counter()
    args.port = int(args.port)
    ENTRY = _chemin_absolu("--basalt-entry", args.basalt_entry) or DEFAULT_ENTRY
    PROFILE = _chemin_absolu("--basalt-config", args.basalt_config) or DEFAULT_PROFILE
    BASALT_ROOT, _exe, BASALT_PYTHON = compare.basalt_paths(
        _chemin_absolu("--basalt-root", args.basalt_root))
    out: Path = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    journal = Journal(out / f"parallel-{stamp}.jsonl")
    summary: dict = {
        "tool": "parallel.py", "stamp": stamp, "out": str(out),
        "entry": str(ENTRY), "profile": str(PROFILE),
        "profile_sha256": sha256_file(PROFILE),
        "basalt_root": str(BASALT_ROOT), "model_file": str(BASALT_MODEL),
        "context": args.context, "reserve_mib": args.reserve, "kv": args.kv,
        "port": args.port, "parallels": list(args.parallel),
        "production_port": PORT_PRODUCTION,
        "production_untouched": True,
        "result": "erreur", "journal": str(journal.path), "runs": [],
    }
    code = 1
    try:
        motif = preflight(args)
        if motif:
            journal.add({"kind": "preflight", "ok": False, "motif": motif})
            summary["result"] = "refus"
            summary["motif"] = motif
            print(f"[parallel] preflight refuse : {motif}", flush=True)
            code = 2
            return code

        with ThreadPoolExecutor(max_workers=max(args.parallel + [1])) as pool:
            for parallel in args.parallel:
                code = run_one(parallel, args, out, journal, pool, summary)
                if code != 0:
                    break
        summary["result"] = ("ok" if code == 0 else
                             "concurrency_refused" if code == EXIT_CONCURRENCE
                             else "erreur")
        return code
    except KeyboardInterrupt:
        journal.add({"kind": "interruption", "ok": False})
        summary["result"] = "interruption"
        code = 1
        return code
    except Exception as error:  # noqa: BLE001 - consigner, jamais masquer
        journal.add({"kind": "erreur", "ok": False,
                     "motif": f"{type(error).__name__}: {error}"})
        summary["result"] = "erreur"
        summary["motif"] = f"{type(error).__name__}: {error}"
        print(f"[parallel] erreur : {type(error).__name__}: {error}", flush=True)
        code = 2
        return code
    finally:
        journal.close()
        summary["exit_code"] = code
        path = out / f"parallel-summary-{stamp}.json"
        try:
            path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
            print(f"[parallel] {summary['result']} ; resume {path}", flush=True)
        except OSError as error:
            print(f"[parallel] resume non ecrit : {error}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
