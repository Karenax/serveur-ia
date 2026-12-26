"""Vérifie une session Conversations en HTTPS sur le portail privé de Fred."""
import argparse
from http.client import HTTPSConnection
from http.cookies import SimpleCookie
import json
import ssl
from urllib.parse import urlencode, urlsplit


def verify(origin, prefix, token, *, context=None, require_editing=True):
    endpoint = urlsplit(origin)
    if endpoint.scheme != "https" or endpoint.path or endpoint.query or endpoint.fragment:
        raise ValueError("Origine HTTPS du portail attendue")
    connection = HTTPSConnection(endpoint.hostname, endpoint.port or 443,
                                 context=context or ssl.create_default_context(), timeout=30)
    headers = {"Origin": origin}

    def request(method, path, expected, body=None):
        extra = {"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {}
        connection.request(method, prefix + path, body=body, headers={**headers, **extra})
        response = connection.getresponse()
        content = response.read()
        if response.status != expected:
            raise RuntimeError(f"{method} {path} : HTTP {response.status}, attendu {expected}")
        return response, content

    try:
        request("GET", "/api/v1/session", 401)
        login, _ = request("POST", "/connexion", 303, urlencode({"access": token}))
        if login.getheader("Location") != prefix + "/app":
            raise RuntimeError("Destination de connexion inattendue")
        session = SimpleCookie()
        session.load(login.getheader("Set-Cookie", ""))
        if not session:
            raise RuntimeError("Cookie de session absent")
        headers["Cookie"] = "; ".join(k + "=" + v.value for k, v in session.items())
        try:
            _, session_data = request("GET", "/api/v1/session", 200)
            if not isinstance(json.loads(session_data), dict):
                raise ValueError("Session du portail illisible")
            _, shell = request("GET", "/app/conversations", 200)
            _, content = request("GET", "/app/conversations/content", 200)
            if b'data-kiara-web-conversations="true"' not in shell or b"data-kiara-conversation-window" not in content:
                raise ValueError("Surface Conversations absente")
            editing = b'id="image-source-file"' in content and b'id="image-source-preview"' in content
            if require_editing and not editing:
                raise ValueError("Édition d’images absente du portail servi")
        finally:
            request("POST", "/deconnexion", 303, "")
        request("GET", "/api/v1/session", 401)
        return editing
    finally:
        connection.close()


if __name__ == "__main__":
    from qualifier_bureau import client

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avant-bascule", action="store_true")
    args = parser.parse_args()
    profile = client.read_relay_profile()
    if profile["client_name"].casefold() != "fred":
        raise ValueError("Le profil actif doit être celui de Fred")
    # L'accès réel est exclusivement envoyé au domaine Kiara de production.
    present = verify("https://ia.karenax.net", "/kiara", profile["token"],
                     require_editing=not args.avant_bascule)
    print("Portail HTTPS de Fred : session, Conversations et déconnexion vérifiées.",
          "Édition d’images présente." if present else "Édition d’images absente.")
