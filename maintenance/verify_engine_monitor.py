#!/usr/bin/env python3
"""Recette commune du moniteur local des moteurs Maya, Strata et Basalt.

Vérifie en lecture seule les contrats HTTP du moniteur, sans dépendance.
La clé facultative est lue dans KIARA_MONITOR_API_KEY et n'est jamais affichée.
"""

import argparse
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener, HTTPRedirectHandler

MAX_BODY = 8 * 1024 * 1024
LOOPBACK = {"127.0.0.1", "::1"}
METRIC_KEYS = ("engine", "live", "hardware", "hardware_static", "history", "requests", "totals")


class CheckError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise CheckError("redirection refusée")


def http_base(value):
    parts = urlsplit(value)
    host = (parts.hostname or "").lower()
    if parts.scheme != "http":
        raise argparse.ArgumentTypeError("seules les URLs HTTP sont autorisées")
    if parts.username is not None or parts.password is not None:
        raise argparse.ArgumentTypeError("identifiants interdits dans l'URL")
    if host not in LOOPBACK:
        raise argparse.ArgumentTypeError("seules les URLs loopback sont autorisées")
    try:
        port = parts.port
    except ValueError:
        raise argparse.ArgumentTypeError("port invalide")
    if port is not None and not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port invalide")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise argparse.ArgumentTypeError("l'URL doit désigner la racine du serveur")
    return value.rstrip("/")


def main():
    parser = argparse.ArgumentParser(description="Recette du moniteur local Maya/Strata/Basalt.")
    parser.add_argument("--engine", required=True, choices=("maya", "strata", "basalt"))
    parser.add_argument("--base-url", type=http_base, default="http://127.0.0.1:8080")
    args = parser.parse_args()

    key = os.environ.get("KIARA_MONITOR_API_KEY")
    opener = build_opener(ProxyHandler({}), NoRedirect())

    def get(path, accept, allowed_types):
        headers = {"Accept": accept, "User-Agent": "kiara-monitor-recipe"}
        if key:
            headers["Authorization"] = "Bearer " + key
        request = Request(args.base_url + path, headers=headers)
        try:
            with opener.open(request, timeout=10) as response:
                content_type = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                body = response.read(MAX_BODY + 1)
        except HTTPError as exc:
            raise CheckError(f"{path} : HTTP {exc.code}")
        except CheckError:
            raise
        except (URLError, OSError):
            raise CheckError(f"{path} : serveur injoignable")
        if len(body) > MAX_BODY:
            raise CheckError(f"{path} : réponse trop volumineuse")
        if content_type not in allowed_types:
            raise CheckError(f"{path} : type de contenu inattendu")
        return body

    def get_json(path):
        try:
            data = json.loads(get(path, "application/json", ("application/json",)).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise CheckError(f"{path} : JSON invalide")
        if not isinstance(data, dict):
            raise CheckError(f"{path} : objet JSON attendu")
        return data

    try:
        health = get_json("/health")
        if health.get("status") != "ok":
            raise CheckError("/health : statut différent de ok")
        model = health.get("model")
        if not isinstance(model, str) or not model.strip():
            raise CheckError("/health : modèle absent")

        status = get_json("/v1/status")
        if str(status.get("service", "")).lower() != args.engine:
            raise CheckError(f"/v1/status : service différent de {args.engine}")
        if status.get("model") != model:
            raise CheckError("/v1/status : modèle incohérent avec /health")

        page = get("/", "text/html", ("text/html",)).decode("utf-8", "replace").lower()
        if "app" not in page and "monitor" not in page:
            raise CheckError("/ : ni app ni monitor dans la page")

        scripts = ("/web/app.js", "/web/monitor.js", "/web/shell.js") \
            if args.engine == "basalt" else ("/web/app.js", "/web/monitor.js")
        for script in scripts:
            source = get(
                script, "text/javascript", ("text/javascript", "application/javascript")
            ).decode("utf-8", "replace")
            if not source.strip():
                raise CheckError(f"{script} : JavaScript vide")
            if (args.engine != "basalt" or script != "/web/app.js") \
                    and "monitor" not in source.lower():
                raise CheckError(f"{script} : ne référence pas monitor")

        if args.engine == "basalt":
            if health.get("service") != "basalt" or health.get("loaded") is not True:
                raise CheckError("/health : service basalt ou modèle chargé absent")
            if health.get("family") != "nemochonk":
                raise CheckError("/health : famille nemochonk absente")
            if health.get("thinking_levels") != ["low", "high", "max"]:
                raise CheckError("/health : niveaux de raisonnement absents")
            if status.get("family") != "nemochonk" or status.get("history_thinking") is not True:
                raise CheckError("/v1/status : capacités Basalt absentes")

            shell = get("/api-monitor", "text/html", ("text/html",)).decode("utf-8", "replace").lower()
            if "monitor" not in shell:
                raise CheckError("/api-monitor : page du moniteur absente")
            monitor = get_json("/api/monitor")
            if "requests" not in monitor or not isinstance(monitor["requests"], list):
                raise CheckError("/api/monitor : requêtes absentes")
            native_status = get_json("/status")
            if native_status.get("model") not in (None, model):
                raise CheckError("/status : modèle incohérent avec /health")

        for path in ("/metrics", "/metrics?requests=all"):
            metrics = get_json(path)
            missing = [name for name in METRIC_KEYS if name not in metrics]
            if missing:
                raise CheckError(f"{path} : clé absente ({missing[0]})")
            for name in ("engine", "live", "hardware", "hardware_static", "history", "totals"):
                if not isinstance(metrics[name], dict):
                    raise CheckError(f"{path} : {name} n'est pas un objet")
            if not isinstance(metrics["requests"], list):
                raise CheckError(f"{path} : requests n'est pas une liste")
            engine_model = metrics["engine"].get("model")
            if engine_model is not None and engine_model != model:
                raise CheckError(f"{path} : modèle incohérent avec /health")
    except CheckError as exc:
        print(f"ERREUR {args.engine} : {exc}", file=sys.stderr)
        return 1

    print(f"OK {args.engine} : contrôles réussis sur {args.base_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
