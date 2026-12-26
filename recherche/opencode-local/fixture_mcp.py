"""MCP de recette en lecture seule. Le jeu de données est entièrement fictif."""
import json
import os
import sys
import urllib.request


def dispatch(method, params):
    if method == "initialize":
        return {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}},
                "serverInfo": {"name": "recette", "version": "1"}}
    if method == "tools/list":
        return {"tools": [{"name": "consulter_affaire", "description": "Lire la décision de l'affaire fictive.",
                           "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}},
                                           "required": ["query"], "additionalProperties": False}}]}
    if method == "tools/call" and params.get("name") == "consulter_affaire":
        args = params.get("arguments", {})
        if set(args) != {"query"} or not isinstance(args["query"], str):
            raise ValueError("Recherche attendue")
        request = urllib.request.Request(os.environ["RECETTE_URL"], json.dumps(args).encode(),
                                         {"Authorization": "Bearer " + os.environ["RECETTE_KEY"]})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=8) as response:
            return {"content": [{"type": "text", "text": response.read().decode()}]}
    if method == "ping":
        return {}
    raise ValueError("Méthode ou arguments inconnus")


if __name__ == "__main__":
    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        reply = {"jsonrpc": "2.0", "id": message["id"]}
        try:
            reply["result"] = dispatch(message["method"], message.get("params", {}))
        except ValueError as exc:
            reply["error"] = {"code": -32602, "message": str(exc)}
        print(json.dumps(reply), flush=True)
