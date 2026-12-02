"""Fichiers distants WebDAV : faux serveur, ETag, conflits (GAN-G11)."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.exchange import remote_files as distant


class FauxServeurWebdav:
    """Serveur WebDAV minimal : PUT avec If-Match, GET, PROPFIND, verrou, session."""

    def __init__(self):
        self.fichiers: dict[str, bytes] = {}
        self.etags: dict[str, str] = {}
        self.verrouilles: set[str] = set()
        self.session_valide = True
        self.appels: list[tuple[str, str]] = []
        self._compteur = 0
        self._serveur = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.port = self._serveur.server_address[1]
        self._fil = threading.Thread(target=self._serveur.serve_forever, daemon=True)

    def __enter__(self):
        self._fil.start()
        return self

    def __exit__(self, *_):
        self._serveur.shutdown()
        self._serveur.server_close()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/plans/"

    def _handler(soi):
        serveur = soi

        class Gestionnaire(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):  # silence du journal de test
                return

            def _entete(self, nom):
                return self.headers.get(nom)

            def _repondre(self, statut, corps=b"", entetes=None):
                self.send_response(statut)
                for nom, valeur in (entetes or {}).items():
                    self.send_header(nom, valeur)
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            def do_PROPFIND(self):
                serveur.appels.append(("PROPFIND", self.path))
                if not serveur.session_valide:
                    return self._repondre(401)
                length = int(self._entete("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                liens = "".join(f"<d:href>{nom}</d:href>" for nom in sorted(serveur.fichiers))
                corps = (f'<?xml version="1.0" encoding="utf-8"?>'
                         f'<d:multistatus xmlns:d="DAV:"><d:response>{liens}</d:response>'
                         f"</d:multistatus>").encode("utf-8")
                return self._repondre(207, corps, {"Content-Type": "application/xml"})

            def do_GET(self):
                serveur.appels.append(("GET", self.path))
                if not serveur.session_valide:
                    return self._repondre(401)
                nom = self.path.rsplit("/", 1)[-1]
                if nom not in serveur.fichiers:
                    return self._repondre(404)
                return self._repondre(200, serveur.fichiers[nom],
                                      {"ETag": serveur.etags[nom]})

            def do_PUT(self):
                serveur.appels.append(("PUT", self.path))
                if not serveur.session_valide:
                    return self._repondre(401)
                nom = self.path.rsplit("/", 1)[-1]
                if nom in serveur.verrouilles:
                    return self._repondre(423)
                attendu = self._entete("If-Match")
                if attendu and serveur.etags.get(nom) not in (attendu, f'"{attendu}"',
                                                              attendu.strip('"')):
                    return self._repondre(412)
                if attendu and nom not in serveur.fichiers:
                    return self._repondre(412)
                length = int(self._entete("Content-Length") or 0)
                corps = self.rfile.read(length) if length else b""
                serveur._compteur += 1
                serveur.fichiers[nom] = corps
                serveur.etags[nom] = f'"v{serveur._compteur}"'
                return self._repondre(201, b"", {"ETag": serveur.etags[nom]})

        return Gestionnaire


def transport(session: FauxServeurWebdav) -> distant.TransportHttp:
    return distant.TransportHttp()


def test_le_faux_serveur_liste_les_fichiers():
    with FauxServeurWebdav() as serveur:
        serveur.fichiers["planning.gan"] = b"contenu"
        serveur.etags["planning.gan"] = '"v0"'
        fichiers = distant.lister(transport(serveur), serveur.url)
    assert [fichier.nom for fichier in fichiers] == ["planning.gan"]
    assert fichiers[0].url.endswith("/plans/planning.gan")


def test_une_publication_porte_l_etag_observe():
    with FauxServeurWebdav() as serveur:
        premiere = distant.publier(transport(serveur), serveur.url + "planning.gan", b"v1")
        assert premiere.etag == '"v1"'
        assert premiere.ecrase is False
        seconde = distant.publier(transport(serveur), serveur.url + "planning.gan", b"v2",
                                  etag_attendu=premiere.etag)
        assert seconde.ecrase is True
        assert serveur.fichiers["planning.gan"] == b"v2"


def test_un_fichier_modifie_hors_kiara_provoque_un_conflit_nomme():
    with FauxServeurWebdav() as serveur:
        premiere = distant.publier(transport(serveur), serveur.url + "planning.gan", b"v1")
        serveur.fichiers["planning.gan"] = b"modifie a la main"
        serveur.etags["planning.gan"] = '"v9"'
        with pytest.raises(distant.ConflitDistant) as refus:
            distant.publier(transport(serveur), serveur.url + "planning.gan", b"v2",
                            etag_attendu=premiere.etag)
    assert refus.value.code == "conflit"
    assert "rien n'a été remplacé" in str(refus.value)


def test_un_fichier_verrouille_est_nomme():
    with FauxServeurWebdav() as serveur:
        serveur.verrouilles.add("planning.gan")
        with pytest.raises(distant.RefusDistant) as refus:
            distant.publier(transport(serveur), serveur.url + "planning.gan", b"v1")
    assert refus.value.code == "verrouille"


def test_une_session_expiree_est_nommee():
    with FauxServeurWebdav() as serveur:
        serveur.session_valide = False
        with pytest.raises(distant.RefusDistant) as refus:
            distant.lister(transport(serveur), serveur.url)
    assert refus.value.code == "session_expiree"


def test_un_fichier_absent_est_nomme_et_ne_se_cree_pas_avec_if_match():
    with FauxServeurWebdav() as serveur:
        with pytest.raises(distant.RefusDistant) as refus:
            distant.lire(transport(serveur), serveur.url + "disparu.gan")
        assert refus.value.code == "absent"
        with pytest.raises(distant.RefusDistant):
            distant.publier(transport(serveur), serveur.url + "disparu.gan", b"v1",
                            etag_attendu='"v1"')
        assert "disparu.gan" not in serveur.fichiers


def test_une_lecture_donne_le_contenu_et_son_empreinte():
    with FauxServeurWebdav() as serveur:
        serveur.fichiers["planning.gan"] = b"contenu gan"
        serveur.etags["planning.gan"] = '"v0"'
        lecture = distant.lire(transport(serveur), serveur.url + "planning.gan")
    assert lecture.contenu == b"contenu gan"
    assert lecture.etag == '"v0"'
    assert len(lecture.empreinte) == 64
    assert lecture.octets == 11


def test_un_contenu_vide_n_est_pas_publie():
    with FauxServeurWebdav() as serveur:
        with pytest.raises(ContratInvalide):
            distant.publier(transport(serveur), serveur.url + "planning.gan", b"")


def test_une_adresse_invalide_est_refusee():
    with FauxServeurWebdav() as serveur:
        with pytest.raises(ContratInvalide) as refus:
            distant.lister(transport(serveur), "file:///tmp/plans")
    assert "http" in str(refus.value)


def test_la_matrice_distingue_equivalent_et_direct():
    matrice = distant.matrice()
    services = {ligne["service"]: ligne for ligne in matrice}
    assert services["WebDAV"]["equivalent"] is True
    assert services["WebDAV"]["direct"] is False
    assert services["GanttProject Cloud"]["direct"] is False
    assert services["FTP"]["equivalent"] is False
    assert any(ligne["direct"] for ligne in matrice) is True


def test_une_liste_illisible_est_signalee():
    class TransportCasse:
        def demander(self, methode, url, *, contenu=None, entetes=None):
            return 207, {}, b"<multistatus"

    with pytest.raises(distant.RefusDistant) as refus:
        distant.lister(TransportCasse(), "http://127.0.0.1:1/plans/")
    assert refus.value.code == "reponse_illisible"

def test_inventaire_webdav_protege_les_declarations_et_le_budget(monkeypatch):
    with pytest.raises(distant.RefusDistant) as refus:
        distant._noms_propfind(b"<!DOCTYPE multistatus><multistatus/>")
    assert refus.value.code == "reponse_illisible"

    monkeypatch.setattr(distant, "LIMITE_LISTE_WEBDAV", 1)
    with pytest.raises(distant.RefusDistant) as refus:
        distant._noms_propfind(b"<list><href>one.gan</href><href>two.gan</href></list>")
    assert refus.value.code == "taille"
