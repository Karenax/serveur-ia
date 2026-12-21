"""Atelier de mémoire compagnon — moteur métier du prototype isolé.

L'atelier transforme un dialogue en fiches structurées (engagements, méthodes,
objectifs) que l'utilisateur valide, refuse, termine ou oublie. Le raisonnement
est fourni par le module ``raisonnement`` (interface synchrone) ; ce moteur ne
contient aucun classifieur ni liste de sujets.

Le stockage canonique des fiches et des messages vit dans des tables annexes de
``stockage.workspace.db()``. Une fiche validée est publiée sous sa clé ``id``
via ``stockage.ecrire`` (texte lisible de 2000 caractères au plus) et oubliée
via ``stockage.oublier``. Chaque écriture native est précédée d'une intention
durable, rejouée au démarrage si la panne a interrompu l'opération.

Aucun accès réseau autre que les services locaux du banc. Une seule instance
par utilisateur, sérialisée par l'appelant.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import unicodedata
from datetime import datetime

from relation import Relation

_TYPES = ("engagement", "methode", "objectif", "autre")
_ETATS = ("proposition", "actif", "termine")
_ACTIONS = (
    "parler", "valider", "refuser", "terminer", "oublier",
    "pause", "plus_tard", "classer", "repondre",
)
_IDENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
_ECHEANCE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}\Z")
_MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
         "août", "septembre", "octobre", "novembre", "décembre")
# Ligne de statut datée produite par le raisonnement (« Priorité depuis le … »).
_PRIORITE = re.compile(
    r"(?:Priorit[eé]|Reprise prioritaire) depuis le (\d{1,2}) ([A-Za-zÀ-ÿ]+)"
    r" (\d{4})", re.IGNORECASE)
_CONTEXTE_REPORT_MAX = 300

_REPONSE_DELAI = 30 * 60   # temporisation après une réponse de l'utilisateur
_SILENCE_DELAI = 10 * 60   # temporisation après un silence du modèle
_REPORT_DELAI = 60 * 60    # « plus tard » / « classer »
_RYTHMES = ("calme", "ouvert", "neutre")
_TEXTE_MAX = 4000
_NATIF_MAX = 2000
_CONTEXTE_MAX = 12
_FICHE_MAX = 1500
_ETAPES_MAX = 16
_ETAPE_MAX = 220

# Indication locale ajoutée au seul appel en cours : l'Atelier est déjà en
# silence, le modèle ne doit ni questionner ni relancer sur les fiches.
_CONSEIL_SILENCE = (
    "Silence en cours (calme ou pause) au moment de ce message : réponds "
    "seulement à la demande, sans poser de question, sans relancer sur les "
    "fiches, et ne te prétends pas libéré par ce simple échange ; seul un "
    "rythme explicite change la situation.")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS atelier_fiches (
    owner TEXT NOT NULL,
    id TEXT NOT NULL,
    type TEXT NOT NULL,
    titre TEXT NOT NULL,
    contenu TEXT NOT NULL,
    etapes TEXT NOT NULL,
    echeance TEXT NOT NULL,
    cible TEXT NOT NULL,
    etat TEXT NOT NULL,
    revision INTEGER NOT NULL,
    empreinte TEXT NOT NULL,
    cree REAL NOT NULL,
    PRIMARY KEY (owner, id)
);
CREATE TABLE IF NOT EXISTS atelier_messages (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    owner TEXT NOT NULL,
    role TEXT NOT NULL,
    texte TEXT NOT NULL,
    cree REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS atelier_messages_owner
    ON atelier_messages(owner, seq);
CREATE TABLE IF NOT EXISTS atelier_etat (
    owner TEXT PRIMARY KEY,
    pause INTEGER NOT NULL DEFAULT 0,
    question TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    reporter REAL NOT NULL DEFAULT 0,
    repondu REAL NOT NULL DEFAULT 0,
    silence REAL NOT NULL DEFAULT 0,
    presente REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS atelier_file (
    owner TEXT NOT NULL,
    op TEXT NOT NULL,
    cible TEXT NOT NULL,
    revision INTEGER NOT NULL,
    texte TEXT NOT NULL,
    cree REAL NOT NULL,
    PRIMARY KEY (owner, op, cible)
);
CREATE TABLE IF NOT EXISTS atelier_tombes (
    owner TEXT NOT NULL,
    id TEXT NOT NULL,
    empreinte TEXT NOT NULL,
    cree REAL NOT NULL,
    PRIMARY KEY (owner, id)
);
CREATE INDEX IF NOT EXISTS atelier_tombes_empreinte
    ON atelier_tombes(owner, empreinte);
CREATE TABLE IF NOT EXISTS atelier_exclus (
    owner TEXT NOT NULL,
    empreinte TEXT NOT NULL,
    cree REAL NOT NULL,
    PRIMARY KEY (owner, empreinte)
);
CREATE TABLE IF NOT EXISTS atelier_report (
    owner TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    source TEXT NOT NULL,
    empreinte TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS atelier_coupures (
    owner TEXT PRIMARY KEY,
    seq INTEGER NOT NULL DEFAULT 0
);
"""


def _empreinte(type_fiche, titre, contenu, etapes, echeance):
    charge = json.dumps(
        [type_fiche, titre, contenu, echeance, list(etapes)],
        ensure_ascii=False)
    return hashlib.sha256(charge.encode("utf-8")).hexdigest()


def _borne(texte, taille):
    texte = str(texte or "").strip()
    return texte[:taille]


def _echeance(valeur):
    if not isinstance(valeur, str):
        return ""
    valeur = valeur.strip()
    return valeur if _ECHEANCE.fullmatch(valeur) else ""


def _echeance_instant(valeur):
    """Échéance ISO locale relue, ou ``None`` (aucune date inventée)."""
    try:
        return datetime.strptime(str(valeur or ""), "%Y-%m-%dT%H:%M")
    except (TypeError, ValueError):
        return None


def _sans_fuseau(maintenant):
    """Heure locale comparable à une échéance ISO, sans conversion implicite."""
    if maintenant.tzinfo is not None:
        return maintenant.replace(tzinfo=None)
    return maintenant


def _mois_normalise(valeur):
    decompose = unicodedata.normalize("NFKD", str(valeur or ""))
    sans = "".join(c for c in decompose if not unicodedata.combining(c))
    sans = sans.casefold()
    for index, mois in enumerate(_MOIS, 1):
        decompose = unicodedata.normalize("NFKD", mois)
        if "".join(
                c for c in decompose
                if not unicodedata.combining(c)).casefold() == sans:
            return index
    return 0


def _priorite_depuis(contenu):
    """Date réelle d'une priorité validée inscrite dans le contenu, sinon None."""
    if not isinstance(contenu, str):
        return None
    trouve = _PRIORITE.search(contenu)
    if trouve is None:
        return None
    mois = _mois_normalise(trouve.group(2))
    try:
        return datetime(int(trouve.group(3)), mois, int(trouve.group(1)))
    except (TypeError, ValueError):
        return None


def _normaliser_question(texte):
    """Forme comparable d'une question : accents, casse, ponctuation ignorés."""
    if not isinstance(texte, str):
        return ""
    decompose = unicodedata.normalize("NFKD", texte)
    sans = "".join(c for c in decompose if not unicodedata.combining(c))
    sans = re.sub(r"[^a-z0-9]+", " ", sans.casefold())
    return " ".join(sans.split())


def _copie_signal(proposition, rythme, minutes):
    """Vrai si la fiche ne fait que recopier le signal validé de l'échange.

    Seuls le titre exactement égal au nom du champ technique « rythme » et un
    contenu entièrement composé de la valeur du signal et de la durée (ou de
    leur forme sérialisée) sont écartés. Une fiche métier, même intitulée
    « rythme », qui apporte un contenu propre reste proposée.
    """
    if not isinstance(proposition, dict):
        return False
    if _normaliser_question(proposition.get("titre")) != "rythme":
        return False
    valeur = _normaliser_question(rythme)
    if not valeur:
        return False
    jetons = _normaliser_question(proposition.get("contenu")).split()
    if valeur not in jetons:
        return False
    metadonnees = {
        "rythme", valeur, "minutes", "minute", "min", "mins", "mn",
        "duree", "durees", str(minutes)}
    if minutes and minutes % 60 == 0:
        metadonnees.update({str(minutes // 60), "heure", "heures", "h"})
    return all(jeton in metadonnees for jeton in jetons)


def _migrer(db):
    """Ajoute les colonnes récentes aux bases créées par une version antérieure."""
    colonnes = {
        row[1] for row in db.execute("PRAGMA table_info(atelier_etat)")}
    if "presente" not in colonnes:
        db.execute(
            "ALTER TABLE atelier_etat ADD COLUMN presente REAL NOT NULL DEFAULT 0")


def _confirmation_calme(minutes, pause):
    """Phrase locale qui borne le silence et dit comment le reprendre."""
    if minutes:
        silence = ("Je te laisse tranquille pendant %d minutes. Dis-moi"
                   " « reprends » si tu veux écourter ce temps de silence."
                   % minutes)
    else:
        silence = "Je garde le silence jusqu'à ce que tu me dises « reprends »."
    if pause:
        return ("La pause manuelle reste prioritaire. Lève-la quand tu voudras"
                " que je reprenne. " + silence)
    return silence


def _invitation_fiches(propositions):
    """Invitation à vérifier les fiches proposées, sans reprendre le modèle."""
    titres = []
    for proposition in propositions:
        if not isinstance(proposition, dict):
            continue
        titre = _borne(proposition.get("titre"), 200)
        if titre:
            titres.append(titre)
    if len(titres) == 1:
        return "Vérifie la fiche « %s » avant de la valider." % titres[0]
    if titres:
        return ("Vérifie les fiches distinctes une à une avant de les valider :"
                " %s." % ", ".join("« %s »" % titre for titre in titres))
    return "Vérifie les fiches distinctes une à une avant de les valider."


def _confirmation_ouvert(pause):
    """Phrase locale d'ouverture : la reprise reste conditionnelle."""
    ouverture = ("D'accord, je te poserai une question si elle peut t'aider.")
    if pause:
        return ("La pause manuelle reste prioritaire. Lève-la quand tu voudras"
                " que je reprenne. " + ouverture)
    return ouverture


class Atelier:
    def __init__(self, stockage, owner):
        self.stockage = stockage
        self.owner = self._owner(owner)
        with self._db() as db:
            db.executescript(_SCHEMA)
            _migrer(db)
            db.execute(
                "INSERT OR IGNORE INTO atelier_etat(owner) VALUES(?)", (self.owner,))
        self._relations = Relation(stockage, self.owner)
        self._reparer()
        self._rejouer_file()

    # ------------------------------------------------------------------ outils

    def _db(self):
        return self.stockage.workspace.db()

    @staticmethod
    def _owner(value):
        value = "" if value is None else str(value).strip().lower()
        if not _IDENT.fullmatch(value):
            raise ValueError("Propriétaire invalide.")
        return value

    @staticmethod
    def _horodatage(maintenant):
        if not isinstance(maintenant, datetime):
            raise ValueError("Date invalide.")
        return maintenant.timestamp()

    @staticmethod
    def _fiche(row):
        try:
            etapes = json.loads(row["etapes"])
        except (TypeError, ValueError):
            etapes = []
        return {
            "id": row["id"],
            "type": row["type"],
            "titre": row["titre"],
            "contenu": row["contenu"],
            "etapes": [str(e) for e in etapes] if isinstance(etapes, list) else [],
            "echeance": row["echeance"],
            "cible": row["cible"],
            "etat": row["etat"],
            "revision": int(row["revision"]),
        }

    @staticmethod
    def _empreinte_fiche(fiche):
        return _empreinte(
            fiche["type"], fiche["titre"], fiche["contenu"],
            fiche["etapes"], fiche["echeance"])

    @staticmethod
    def _texte_natif(fiche):
        lignes = [
            "# %s" % fiche["titre"],
            "Type : %s. État : %s." % (fiche["type"], fiche["etat"]),
            fiche["contenu"],
        ]
        if fiche["etapes"]:
            lignes.append("Étapes :")
            lignes.extend(
                "%d. %s" % (i, etape)
                for i, etape in enumerate(fiche["etapes"], 1))
        if fiche["echeance"]:
            lignes.append("Échéance : %s" % fiche["echeance"].replace("T", " à "))
        return "\n".join(lignes)[:_NATIF_MAX]

    def _fiches(self):
        with self._db() as db:
            rows = db.execute(
                "SELECT * FROM atelier_fiches WHERE owner=? ORDER BY cree, id",
                (self.owner,)).fetchall()
        return [self._fiche(row) for row in rows]

    def _messages(self, limite=None):
        """Fil visible complet, indépendant des coupures de raisonnement."""
        with self._db() as db:
            if limite:
                rows = db.execute(
                    "SELECT role, texte FROM atelier_messages WHERE owner=?"
                    " ORDER BY seq DESC LIMIT ?", (self.owner, limite)).fetchall()
                rows = list(reversed(rows))
            else:
                rows = db.execute(
                    "SELECT role, texte FROM atelier_messages WHERE owner=?"
                    " ORDER BY seq", (self.owner,)).fetchall()
        return [{"role": row["role"], "texte": row["texte"]} for row in rows]

    def _marqueur(self):
        """Empreinte légère de l'état, pour invalider une initiative périmée.

        Lue avant puis après un appel au modèle : toute action de l'utilisateur
        ou toute écriture du fil modifie au moins un de ces champs.
        """
        with self._db() as db:
            ligne = db.execute(
                "SELECT * FROM atelier_etat WHERE owner=?",
                (self.owner,)).fetchone()
            seq = db.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM atelier_messages"
                " WHERE owner=?", (self.owner,)).fetchone()[0]
            fiches = db.execute(
                "SELECT COUNT(*) FROM atelier_fiches WHERE owner=?",
                (self.owner,)).fetchone()[0]
        return (
            int(seq), int(fiches), int(ligne["pause"]), ligne["question"],
            ligne["source"], float(ligne["reporter"]),
            float(ligne["repondu"]))

    def _coupure(self, db):
        row = db.execute(
            "SELECT seq FROM atelier_coupures WHERE owner=?",
            (self.owner,)).fetchone()
        return int(row["seq"]) if row is not None else 0

    def _historique(self, limite=24):
        """Historique transmis au modèle : uniquement après la coupure durable."""
        with self._db() as db:
            coupe = self._coupure(db)
            rows = db.execute(
                "SELECT role, texte FROM atelier_messages"
                " WHERE owner=? AND seq>? ORDER BY seq DESC LIMIT ?",
                (self.owner, coupe, limite)).fetchall()
            rows = list(reversed(rows))
        return [{"role": row["role"], "texte": row["texte"]} for row in rows]

    def _couper(self, db):
        """Exclut durablement le fil antérieur des appels au modèle."""
        seq = db.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM atelier_messages WHERE owner=?",
            (self.owner,)).fetchone()[0]
        db.execute(
            "INSERT OR REPLACE INTO atelier_coupures(owner, seq) VALUES(?,?)",
            (self.owner, int(seq)))

    def _ligne(self, db):
        ligne = db.execute(
            "SELECT * FROM atelier_etat WHERE owner=?", (self.owner,)).fetchone()
        if ligne is None:  # base antérieure à l'initialisation : répare une fois
            db.execute("INSERT OR IGNORE INTO atelier_etat(owner) VALUES(?)",
                       (self.owner,))
            ligne = db.execute(
                "SELECT * FROM atelier_etat WHERE owner=?",
                (self.owner,)).fetchone()
        return ligne

    def _ajouter_message(self, db, role, texte, ts):
        db.execute(
            "INSERT INTO atelier_messages(owner, role, texte, cree)"
            " VALUES(?,?,?,?)", (self.owner, role, texte, ts))

    def _vider_question(self, db, source=None):
        if source is None:
            db.execute(
                "UPDATE atelier_etat SET question='', source='', reporter=0"
                " WHERE owner=?", (self.owner,))
            db.execute(
                "DELETE FROM atelier_report WHERE owner=?", (self.owner,))
        else:
            db.execute(
                "UPDATE atelier_etat SET question='', source='', reporter=0"
                " WHERE owner=? AND source=?", (self.owner, source))
            db.execute(
                "DELETE FROM atelier_report WHERE owner=? AND source=?",
                (self.owner, source))

    def _masquer_question(self, db):
        """Retire la question visible sans toucher au report en attente."""
        db.execute(
            "UPDATE atelier_etat SET question='', source='' WHERE owner=?",
            (self.owner,))

    def _mettre_en_attente(self, db, ts):
        """Conserve la question visible pour la reprendre après le silence."""
        ligne = self._ligne(db)
        question = ligne["question"]
        source = ligne["source"]
        if not question or not source:
            return
        if db.execute(
                "SELECT 1 FROM atelier_report WHERE owner=?",
                (self.owner,)).fetchone() is not None:
            return  # un report déjà en attente n'est ni écrasé ni répété
        row = db.execute(
            "SELECT * FROM atelier_fiches WHERE owner=? AND id=?"
            " AND etat='actif'", (self.owner, source)).fetchone()
        if row is None:
            return
        db.execute(
            "INSERT OR REPLACE INTO atelier_report"
            "(owner,question,source,empreinte) VALUES(?,?,?,?)",
            (self.owner, question, source,
             self._empreinte_fiche(self._fiche(row))))
        db.execute(
            "UPDATE atelier_etat SET reporter=? WHERE owner=?",
            (ts, self.owner))

    def _exiger(self, db, donnees):
        if not isinstance(donnees, dict):
            raise ValueError("Données invalides.")
        identifiant = donnees.get("id")
        if not isinstance(identifiant, str) or not _IDENT.fullmatch(identifiant):
            raise ValueError("Fiche invalide.")
        revision = donnees.get("revision")
        if isinstance(revision, bool) or not isinstance(revision, (int, str)):
            raise ValueError("Révision invalide.")
        try:
            revision = int(revision)
        except (TypeError, ValueError):
            raise ValueError("Révision invalide.")
        row = db.execute(
            "SELECT * FROM atelier_fiches WHERE owner=? AND id=?",
            (self.owner, identifiant)).fetchone()
        if row is None:
            raise ValueError("Fiche inconnue.")
        if int(row["revision"]) != revision:
            raise ValueError("Révision obsolète : rechargez l'état.")
        return row, revision

    @staticmethod
    def _texte(donnees):
        texte = donnees.get("texte") if isinstance(donnees, dict) else None
        if not isinstance(texte, str) or not texte.strip() or "\x00" in texte:
            raise ValueError("Texte invalide.")
        return texte.strip()[:_TEXTE_MAX]

    # ------------------------------------------------------- gestes du modèle

    def _interpreter(self, texte, fiches, historique, maintenant):
        import raisonnement

        resultat = raisonnement.interpreter(
            texte, fiches, historique, maintenant)
        if not isinstance(resultat, dict):
            return "", [], None, 0
        reponse = resultat.get("reponse")
        propositions = resultat.get("propositions")
        rythme = resultat.get("rythme")
        if rythme not in _RYTHMES:
            rythme = None
        minutes = resultat.get("minutes")
        if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 0:
            minutes = 0
        return (
            _borne(reponse if isinstance(reponse, str) else "", _TEXTE_MAX),
            propositions if isinstance(propositions, list) else [],
            rythme,
            minutes,
        )

    def _initiative(self, fiches, historique, maintenant):
        import raisonnement

        resultat = raisonnement.initiative(fiches, historique, maintenant)
        if not isinstance(resultat, dict):
            return "", ""
        identifiant = resultat.get("id")
        question = resultat.get("question")
        return (
            identifiant.strip() if isinstance(identifiant, str) else "",
            _borne(question if isinstance(question, str) else "", 600),
        )

    def _contexte(self, fiches, texte):
        """Fiches trouvées par la recherche native, puis dernières fiches actives."""
        actives = [f for f in fiches if f["etat"] == "actif"]
        par_id = {f["id"]: f for f in actives}
        retenues, vus = [], set()
        try:
            for cle, _ in self.stockage.chercher(self.owner, texte) or []:
                fiche = par_id.get(cle)
                if fiche and fiche["id"] not in vus:
                    vus.add(fiche["id"])
                    retenues.append(fiche)
        except Exception:
            pass
        datees = sorted(
            (f for f in actives if f["echeance"]), key=lambda f: f["echeance"])
        autres = [f for f in reversed(actives) if not f["echeance"]]
        for fiche in datees + autres:
            if fiche["id"] in vus:
                continue
            vus.add(fiche["id"])
            retenues.append(fiche)
        return retenues[:_CONTEXTE_MAX]

    def _nouvel_id(self, connus, tombes=()):
        for _ in range(20):
            identifiant = "f" + secrets.token_hex(4)
            if identifiant not in connus and identifiant not in tombes:
                return identifiant
        raise RuntimeError("Identifiant de fiche indisponible.")

    def _creer_propositions(self, db, fiches, propositions, ts):
        par_id = {f["id"]: f for f in fiches}
        vus = {row[0] for row in db.execute(
            "SELECT empreinte FROM atelier_fiches WHERE owner=?", (self.owner,))}
        vus.update(row[0] for row in db.execute(
            "SELECT empreinte FROM atelier_tombes WHERE owner=?", (self.owner,)))
        tombes = {row[0] for row in db.execute(
            "SELECT id FROM atelier_tombes WHERE owner=?", (self.owner,))}
        en_attente = {
            f["cible"]: f["id"] for f in fiches
            if f["etat"] == "proposition" and f["cible"]}
        crees = set()
        for proposition in propositions[:6]:
            if not isinstance(proposition, dict):
                continue
            type_fiche = str(proposition.get("type") or "").strip().lower()
            if type_fiche not in _TYPES:
                type_fiche = "autre"
            titre = _borne(proposition.get("titre"), 200)
            contenu = _borne(proposition.get("contenu"), _FICHE_MAX)
            if not titre or not contenu:
                continue
            etapes = proposition.get("etapes")
            if isinstance(etapes, list):
                etapes = [
                    e for e in (_borne(e, _ETAPE_MAX) for e in etapes) if e
                ][:_ETAPES_MAX]
            else:
                etapes = []
            echeance = _echeance(proposition.get("echeance"))
            cible = proposition.get("cible")
            cible = cible.strip().lower() if isinstance(cible, str) else ""
            revision = 0
            if cible:
                cible_fiche = par_id.get(cible)
                if cible_fiche is None or cible_fiche["etat"] != "actif":
                    continue  # cible inconnue ou non révisable
                if cible in crees:
                    continue  # une seule révision par cible et par réponse
                revision = cible_fiche["revision"]
            empreinte = _empreinte(type_fiche, titre, contenu, etapes, echeance)
            if empreinte in vus:
                continue
            if cible and cible in en_attente:
                # Une révision valide remplace celle en attente sur la même
                # cible ; la fiche active n'est jamais modifiée avant validation.
                db.execute(
                    "DELETE FROM atelier_fiches WHERE owner=?"
                    " AND etat='proposition' AND cible=?", (self.owner, cible))
                en_attente.pop(cible)
            vus.add(empreinte)
            identifiant = self._nouvel_id(par_id, tombes)
            db.execute(
                "INSERT INTO atelier_fiches"
                "(owner,id,type,titre,contenu,etapes,echeance,cible,etat,"
                " revision,empreinte,cree) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (self.owner, identifiant, type_fiche, titre, contenu,
                 json.dumps(etapes, ensure_ascii=False), echeance, cible,
                 "proposition", revision, empreinte, ts))
            par_id[identifiant] = {
                "id": identifiant, "type": type_fiche, "titre": titre,
                "contenu": contenu, "etapes": etapes, "echeance": echeance,
                "cible": cible, "etat": "proposition",
                "revision": revision, "empreinte": empreinte,
            }
            if cible:
                crees.add(cible)

    def _echanger(self, texte, fiches, historique, maintenant, apres=None):
        """Appelle le modèle, puis écrit messages et propositions d'un bloc."""
        ts = self._horodatage(maintenant)
        contexte = self._contexte(fiches, texte)
        # État lu au moment de l'échange, avant tout appel : le silence est
        # transmis comme contexte du seul appel, jamais écrit dans le fil.
        with self._db() as db:
            ligne = self._ligne(db)
            en_pause = bool(ligne["pause"])
            silence = en_pause or self._relations.etat(
                maintenant, pause=en_pause, db=db)["calme"]
        if silence:
            historique = list(historique) + [
                {"role": "contexte", "texte": _CONSEIL_SILENCE}]
        reponse, propositions, rythme, minutes = self._interpreter(
            texte, contexte, historique, maintenant)
        calme = rythme == "calme"
        signal = rythme in ("calme", "ouvert")
        if signal:
            # Une fiche qui ne fait que recopier le signal validé n'est ni
            # enregistrée ni invitée ; les autres propositions restent.
            propositions = [
                p for p in propositions
                if not _copie_signal(p, rythme, minutes)]
        with self._db() as db:
            self._ajouter_message(db, "user", texte, ts)
            if calme:
                self._mettre_en_attente(db, ts)
            if apres is not None:
                apres(db, ts, calme)
            if signal:
                self._relations.demander(rythme, minutes, maintenant, db=db)
            if calme:
                self._masquer_question(db)
            if signal:
                pause = bool(self._ligne(db)["pause"])
                # Un signal validé ne reprend jamais les promesses du modèle :
                # il n'émet qu'une confirmation locale fiable, en tutoyant.
                # Avec des propositions, celles-ci restent à vérifier une à une.
                confirmation = (
                    _confirmation_calme(minutes, pause) if calme
                    else _confirmation_ouvert(pause))
                if propositions:
                    reponse = confirmation + "\n\n" + _invitation_fiches(
                        propositions)
                else:
                    reponse = confirmation
            if reponse:
                self._ajouter_message(db, "assistant", reponse, ts)
            self._creer_propositions(db, fiches, propositions, ts)
        return self.etat()

    # ------------------------------------------------------------ file native

    def _pousser(self, op, cible, revision, texte):
        """Applique une intention native ; l'intention reste si la panne dure."""
        try:
            if op == "ecrire":
                self.stockage.ecrire(self.owner, cible, texte)
            else:
                self.stockage.oublier(self.owner, cible)
        except Exception as error:
            raise RuntimeError(
                "Stockage indisponible : l'opération sera rejouée.") from error
        with self._db() as db:
            db.execute(
                "DELETE FROM atelier_file WHERE owner=? AND op=? AND cible=?",
                (self.owner, op, cible))

    def _rejouer_file(self):
        with self._db() as db:
            rows = db.execute(
                "SELECT op, cible, revision, texte FROM atelier_file"
                " WHERE owner=? ORDER BY cree", (self.owner,)).fetchall()
        for row in rows:
            if row["op"] == "ecrire":
                with self._db() as db:
                    fiche = db.execute(
                        "SELECT revision FROM atelier_fiches WHERE owner=? AND id=?",
                        (self.owner, row["cible"])).fetchone()
                if fiche is None or int(fiche["revision"]) != int(row["revision"]):
                    with self._db() as db:
                        db.execute(
                            "DELETE FROM atelier_file WHERE owner=? AND op=? AND cible=?",
                            (self.owner, row["op"], row["cible"]))
                    continue
            try:
                if row["op"] == "ecrire":
                    self.stockage.ecrire(self.owner, row["cible"], row["texte"])
                else:
                    self.stockage.oublier(self.owner, row["cible"])
            except Exception:
                continue  # l'intention reste en file pour la prochaine reprise
            with self._db() as db:
                db.execute(
                    "DELETE FROM atelier_file WHERE owner=? AND op=? AND cible=?",
                    (self.owner, row["op"], row["cible"]))

    def _reparer(self):
        with self._db() as db:
            ligne = self._ligne(db)
            if ligne["question"]:
                row = db.execute(
                    "SELECT etat FROM atelier_fiches WHERE owner=? AND id=?",
                    (self.owner, ligne["source"])).fetchone()
                if row is None or row["etat"] != "actif":
                    self._vider_question(db)
            # Une proposition de révision sans cible valide devient orpheline.
            db.execute(
                "DELETE FROM atelier_fiches WHERE owner=? AND etat='proposition'"
                " AND cible<>'' AND cible NOT IN (SELECT id FROM atelier_fiches"
                " WHERE owner=? AND etat='actif')", (self.owner, self.owner))

    # ------------------------------------------------------------------ état

    def etat(self):
        fiches = self._fiches()
        with self._db() as db:
            ligne = self._ligne(db)
            relation = self._relations.apercu(
                pause=bool(ligne["pause"]), db=db)
        actives = {f["id"] for f in fiches if f["etat"] == "actif"}
        question = ligne["question"]
        source = ligne["source"]
        if question and source not in actives:
            question, source = "", ""
        return {
            "fiches": fiches,
            "messages": self._messages(),
            "pause": bool(ligne["pause"]),
            "question": question,
            "source": source,
            "relation": relation,
        }

    def relation(self, maintenant):
        """Statut relationnel actualisé à l'instant fourni (horloge simulable)."""
        if not isinstance(maintenant, datetime):
            raise ValueError("Date invalide.")
        with self._db() as db:
            ligne = self._ligne(db)
            return self._relations.etat(
                maintenant, pause=bool(ligne["pause"]), db=db)

    # ---------------------------------------------------------------- actions

    def agir(self, action, donnees, maintenant):
        try:
            if not isinstance(action, str):
                raise ValueError("Action invalide.")
            action = action.strip().lower()
            if action not in _ACTIONS:
                raise ValueError("Action inconnue.")
            donnees = {} if donnees is None else donnees
            if not isinstance(donnees, dict):
                raise ValueError("Données invalides.")
            ts = self._horodatage(maintenant)
            return getattr(self, "_" + action)(donnees, maintenant, ts)
        except (ValueError, RuntimeError) as error:
            # Le contrat rend l'erreur dans l'état ; aucune écriture partielle.
            return {"erreur": str(error)}

    def _parler(self, donnees, maintenant, ts):
        texte = self._texte(donnees)
        fiches = self._fiches()
        historique = self._historique()
        return self._echanger(texte, fiches, historique, maintenant)

    def _repondre(self, donnees, maintenant, ts):
        texte = self._texte(donnees)
        fiches = self._fiches()
        with self._db() as db:
            ligne = self._ligne(db)
            question = ligne["question"]
            if not question:
                raise ValueError("Aucune question en attente.")
        historique = self._historique()
        if not any(item["role"] == "assistant" and item["texte"] == question
                   for item in historique):
            historique.append({"role": "assistant", "texte": question})

        def apres(db, moment, calme=False):
            if calme:
                # Le silence ne vaut pas réponse : la question reste reportée.
                db.execute(
                    "UPDATE atelier_etat SET question='', source='',"
                    " repondu=? WHERE owner=? AND question=?",
                    (moment, self.owner, question))
                return
            db.execute(
                "UPDATE atelier_etat SET question='', source='', reporter=0,"
                " repondu=? WHERE owner=? AND question=?",
                (moment, self.owner, question))
            db.execute(
                "DELETE FROM atelier_report WHERE owner=?", (self.owner,))

        return self._echanger(
            texte, fiches, historique, maintenant, apres)

    def _valider(self, donnees, maintenant, ts):
        with self._db() as db:
            row, revision = self._exiger(db, donnees)
            if row["etat"] != "proposition":
                raise ValueError("Cette fiche n'est pas une proposition.")
            if row["cible"]:
                cible = db.execute(
                    "SELECT * FROM atelier_fiches WHERE owner=? AND id=?",
                    (self.owner, row["cible"])).fetchone()
                if cible is None or cible["etat"] != "actif":
                    raise ValueError("Cible inconnue : la fiche a été retirée.")
                if int(cible["revision"]) != revision:
                    raise ValueError("Révision obsolète : rechargez l'état.")
                fusion = self._fiche(cible)
                fusion.update(
                    type=row["type"], titre=row["titre"],
                    contenu=row["contenu"], echeance=row["echeance"],
                    etapes=self._fiche(row)["etapes"], cible="",
                    etat="actif", revision=revision + 1)
                empreinte = self._empreinte_fiche(fusion)
                texte = self._texte_natif(fusion)
                modifie = db.execute(
                    "UPDATE atelier_fiches SET type=?,titre=?,contenu=?,etapes=?,"
                    " echeance=?,cible='',etat='actif',revision=?,empreinte=?"
                    " WHERE owner=? AND id=? AND revision=?",
                    (fusion["type"], fusion["titre"], fusion["contenu"],
                     json.dumps(fusion["etapes"], ensure_ascii=False),
                     fusion["echeance"], fusion["revision"], empreinte,
                     self.owner, cible["id"], revision)).rowcount
                if modifie != 1:
                    raise ValueError("Révision obsolète : rechargez l'état.")
                db.execute(
                    "DELETE FROM atelier_fiches WHERE owner=? AND id=?",
                    (self.owner, row["id"]))
                identifiant, nouvelle = cible["id"], fusion["revision"]
                self._vider_question(db, cible["id"])
                self._couper(db)
            else:
                fusion = self._fiche(row)
                fusion.update(etat="actif", revision=1)
                texte = self._texte_natif(fusion)
                modifie = db.execute(
                    "UPDATE atelier_fiches SET etat='actif',revision=1,cible=''"
                    " WHERE owner=? AND id=? AND revision=?",
                    (self.owner, row["id"], revision)).rowcount
                if modifie != 1:
                    raise ValueError("Révision obsolète : rechargez l'état.")
                identifiant, nouvelle = row["id"], 1
            db.execute(
                "INSERT OR REPLACE INTO atelier_file"
                "(owner,op,cible,revision,texte,cree) VALUES(?,?,?,?,?,?)",
                (self.owner, "ecrire", identifiant, nouvelle, texte, ts))
            db.execute(
                "UPDATE atelier_etat SET silence=0 WHERE owner=?", (self.owner,))
        self._pousser("ecrire", identifiant, nouvelle, texte)
        return self.etat()

    def _refuser(self, donnees, maintenant, ts):
        with self._db() as db:
            row, _ = self._exiger(db, donnees)
            if row["etat"] != "proposition":
                raise ValueError("Cette fiche n'est pas une proposition.")
            db.execute(
                "DELETE FROM atelier_fiches WHERE owner=? AND id=?",
                (self.owner, row["id"]))
            db.execute(
                "INSERT OR IGNORE INTO atelier_tombes(owner,id,empreinte,cree)"
                " VALUES(?,?,?,?)",
                (self.owner, row["id"],
                 self._empreinte_fiche(self._fiche(row)), ts))
            self._vider_question(db, row["id"])
            self._couper(db)
        return self.etat()

    def _terminer(self, donnees, maintenant, ts):
        with self._db() as db:
            row, revision = self._exiger(db, donnees)
            if row["etat"] != "actif":
                raise ValueError("Seule une fiche active peut être terminée.")
            fusion = self._fiche(row)
            fusion.update(etat="termine", revision=revision + 1)
            texte = self._texte_natif(fusion)
            modifie = db.execute(
                "UPDATE atelier_fiches SET etat='termine',revision=?"
                " WHERE owner=? AND id=? AND revision=?",
                (fusion["revision"], self.owner, row["id"], revision)).rowcount
            if modifie != 1:
                raise ValueError("Révision obsolète : rechargez l'état.")
            # Les révisions en attente visant la fiche clôturée sont périmées.
            db.execute(
                "DELETE FROM atelier_fiches WHERE owner=?"
                " AND etat='proposition' AND cible=?", (self.owner, row["id"]))
            db.execute(
                "INSERT OR REPLACE INTO atelier_file"
                "(owner,op,cible,revision,texte,cree) VALUES(?,?,?,?,?,?)",
                (self.owner, "ecrire", row["id"], fusion["revision"], texte, ts))
            self._vider_question(db, row["id"])
            self._couper(db)
        self._pousser("ecrire", row["id"], fusion["revision"], texte)
        return self.etat()

    def _oublier(self, donnees, maintenant, ts):
        with self._db() as db:
            row, _ = self._exiger(db, donnees)
            db.execute(
                "DELETE FROM atelier_fiches WHERE owner=? AND id=?",
                (self.owner, row["id"]))
            db.execute(
                "INSERT OR REPLACE INTO atelier_tombes(owner,id,empreinte,cree)"
                " VALUES(?,?,?,?)",
                (self.owner, row["id"],
                 self._empreinte_fiche(self._fiche(row)), ts))
            orphelines = db.execute(
                "SELECT * FROM atelier_fiches"
                " WHERE owner=? AND cible=?", (self.owner, row["id"])).fetchall()
            for orpheline in orphelines:
                db.execute(
                    "INSERT OR REPLACE INTO atelier_tombes(owner,id,empreinte,cree)"
                    " VALUES(?,?,?,?)",
                    (self.owner, orpheline["id"],
                     self._empreinte_fiche(self._fiche(orpheline)), ts))
            db.execute(
                "DELETE FROM atelier_fiches WHERE owner=? AND cible=?",
                (self.owner, row["id"]))
            db.execute(
                "INSERT OR REPLACE INTO atelier_file"
                "(owner,op,cible,revision,texte,cree) VALUES(?,?,?,?,?,?)",
                (self.owner, "oublier", row["id"], 0, "", ts))
            self._vider_question(db, row["id"])
            self._couper(db)
        self._pousser("oublier", row["id"], 0, "")
        return self.etat()

    def _pause(self, donnees, maintenant, ts):
        if "pause" not in donnees:
            raise ValueError("État de pause manquant.")
        actif = 1 if donnees.get("pause") else 0
        with self._db() as db:
            db.execute("UPDATE atelier_etat SET pause=? WHERE owner=?",
                       (actif, self.owner))
            if not actif:
                self._relations.revoquer(db=db)
        return self.etat()

    def _plus_tard(self, donnees, maintenant, ts):
        with self._db() as db:
            ligne = self._ligne(db)
            question = ligne["question"]
            if not question:
                raise ValueError("Aucune question en attente.")
            source = ligne["source"]
            row = db.execute(
                "SELECT * FROM atelier_fiches WHERE owner=? AND id=?"
                " AND etat='actif'", (self.owner, source)).fetchone()
            presente = float(ligne["presente"])
            moment = (datetime.fromtimestamp(presente)
                      if presente else maintenant)
            self._relations.plus_tard(moment, db=db)
            self._vider_question(db)
            if row is not None:
                db.execute(
                    "INSERT OR REPLACE INTO atelier_report"
                    "(owner,question,source,empreinte) VALUES(?,?,?,?)",
                    (self.owner, question, source,
                     self._empreinte_fiche(self._fiche(row))))
            db.execute("UPDATE atelier_etat SET reporter=? WHERE owner=?",
                       (ts + _REPORT_DELAI, self.owner))
        return self.etat()

    def _classer(self, donnees, maintenant, ts):
        with self._db() as db:
            ligne = self._ligne(db)
            question = ligne["question"]
            source = ligne["source"]
            if question and source:
                row = db.execute(
                    "SELECT * FROM atelier_fiches WHERE owner=? AND id=?"
                    " AND etat='actif'", (self.owner, source)).fetchone()
                if row is not None:
                    db.execute(
                        "INSERT OR IGNORE INTO atelier_exclus"
                        "(owner,empreinte,cree) VALUES(?,?,?)",
                        (self.owner,
                         self._empreinte_fiche(self._fiche(row)), ts))
            if question:
                self._vider_question(db)
            db.execute(
                "UPDATE atelier_etat SET reporter=?, repondu=? WHERE owner=?",
                (ts + _REPORT_DELAI, ts, self.owner))
        return self.etat()

    # ------------------------------------------------------------------- tick

    @staticmethod
    def _questions_recentes(historique):
        """Questions déjà posées dans le fil transmis, sous forme comparable."""
        recentes = set()
        for item in historique:
            if isinstance(item, dict) and item.get("role") == "assistant":
                cle = _normaliser_question(item.get("texte"))
                if cle:
                    recentes.add(cle)
        return recentes

    def _rapport_a_reevaluer(self, source, actives, presente, maintenant,
                             exclues=()):
        """Motif de réexamen d'un report, sinon chaîne vide (report encore valide).

        Un report n'est réaffiché tel quel que si son échéance réelle n'est pas
        dépassée et si aucune autre fiche n'a reçu de priorité validée depuis sa
        présentation. L'absence de date ne déclenche jamais de réexamen. Une
        fiche exclue ne peut pas motiver un réexamen.
        """
        instant = _sans_fuseau(maintenant)
        echeance = _echeance_instant(source.get("echeance"))
        if echeance is not None and echeance < instant:
            return "echeance"
        try:
            depuis = datetime.fromtimestamp(float(presente)) if presente else None
        except (TypeError, ValueError, OSError):
            depuis = None
        for fiche in actives:
            if fiche["id"] == source["id"]:
                continue
            if self._empreinte_fiche(fiche) in exclues:
                continue
            priorite = _priorite_depuis(fiche.get("contenu"))
            if priorite is None:
                continue
            if depuis is None or priorite.date() >= depuis.date():
                return "priorite"
        return ""

    @staticmethod
    def _ligne_contexte_report(report, source, motif):
        """Ligne locale du seul appel de réexamen : ancienne question en donnée."""
        question = _borne(report["question"], 90).strip()
        titre = _borne(source.get("titre"), 20).strip()
        echeance = _echeance_instant(source.get("echeance"))
        if echeance is None:
            date = "sans date"
        else:
            date = "%d %s %d à %02d:%02d" % (
                echeance.day, _MOIS[echeance.month - 1], echeance.year,
                echeance.hour, echeance.minute)
        if motif == "priorite":
            etat = ("Priorité concurrente validée depuis la présentation ;"
                    " échéance réelle %s." % date)
        else:
            etat = "échéance réelle %s, dépassée." % date
        fin = (" Ne la recopie pas ni une confirmation périmée ; propose une"
               " question utile ou reste en silence.")
        fin_courte = " Ne la recopie pas ; propose mieux ou reste en silence."
        ligne = "Question différée, pas actuelle : « %s » (fiche %s). %s%s" % (
            question, titre, etat, fin)
        if len(ligne) <= _CONTEXTE_REPORT_MAX:
            return ligne
        # Compacter le reste plutôt que la question : ni la date ni la
        # consigne de fin ne doivent disparaître.
        ligne = "Question différée, pas actuelle : « %s ». %s%s" % (
            question, etat, fin)
        if len(ligne) <= _CONTEXTE_REPORT_MAX:
            return ligne
        ligne = "Question différée, pas actuelle : « %s ». %s%s" % (
            question, etat, fin_courte)
        return ligne[:_CONTEXTE_REPORT_MAX]

    def tick(self, maintenant, fenetre=None, rapport=None):
        """Initiative de fond, identique à ``tick(maintenant)`` par défaut.

        ``fenetre`` (facultatif) reçoit une fonction sans argument qui exécute
        le seul appel au modèle ; il renvoie ``(resultat, perime)``. Il permet à
        l'appelant de libérer son verrou pendant l'appel pur, sans stockage.
        Une initiative périmée — action de l'utilisateur ou arrêt demandé
        pendant l'appel — n'écrit rien. ``rapport`` (facultatif) reçoit
        ``silence=True`` quand le modèle a été interrogé sans question utile.
        """
        ts = self._horodatage(maintenant)
        if not 8 <= maintenant.hour < 20:
            return
        fiches = self._fiches()
        actives = [f for f in fiches if f["etat"] == "actif"]
        if not actives:
            return
        with self._db() as db:
            ligne = self._ligne(db)
            report = db.execute(
                "SELECT * FROM atelier_report WHERE owner=?",
                (self.owner,)).fetchone()
            exclues = {row[0] for row in db.execute(
                "SELECT empreinte FROM atelier_exclus WHERE owner=?",
                (self.owner,)).fetchall()}
        if ligne["pause"] or ligne["question"]:
            return
        relation = self._relations.etat(
            maintenant, pause=bool(ligne["pause"]))
        if relation["calme"]:
            return  # silence demandé : y compris pour un report en attente
        if relation["frein"] and not relation["ouvert"]:
            return  # habitude apprise : rien avant que la tranche soit libre

        reevaluer = ""
        source = None
        if report is not None:
            if ts < ligne["reporter"]:
                return
            source = next(
                (f for f in actives if f["id"] == report["source"]), None)
            if source is not None and (
                    self._empreinte_fiche(source) == report["empreinte"]):
                reevaluer = self._rapport_a_reevaluer(
                    source, actives, ligne["presente"], maintenant, exclues)
                if not reevaluer:
                    # Report encore valide : même question, même fil, aucun
                    # message dupliqué et aucun appel au modèle.
                    with self._db() as db:
                        db.execute(
                            "UPDATE atelier_etat SET question=?, source=?,"
                            " reporter=0, presente=? WHERE owner=?",
                            (report["question"], source["id"], ts, self.owner))
                        db.execute(
                            "DELETE FROM atelier_report WHERE owner=?",
                            (self.owner,))
                    return
            else:
                # Source retirée ou révisée : le report n'est plus présentable.
                with self._db() as db:
                    db.execute(
                        "DELETE FROM atelier_report WHERE owner=?",
                        (self.owner,))
                report = None

        if ts < max(
                ligne["reporter"],
                ligne["repondu"] + _REPONSE_DELAI,
                ligne["silence"] + _SILENCE_DELAI):
            return
        candidates = [
            f for f in actives if self._empreinte_fiche(f) not in exclues]
        if not candidates:
            with self._db() as db:
                db.execute("UPDATE atelier_etat SET silence=? WHERE owner=?",
                           (ts, self.owner))
                if reevaluer:
                    # Aucune candidate : le réexamen aboutit à un silence frais.
                    db.execute(
                        "DELETE FROM atelier_report WHERE owner=?",
                        (self.owner,))
            if rapport is not None:
                rapport["silence"] = True
            return
        historique = self._historique()
        if reevaluer:
            # L'ancienne question reste une donnée du fil : elle n'est jamais
            # reproduite comme question courante. Toutes les candidates restent
            # arbitrables, y compris une autre fiche prioritaire.
            historique = list(historique) + [{
                "role": "contexte",
                "texte": self._ligne_contexte_report(
                    report, source, reevaluer),
            }]
        avant = self._marqueur()
        if fenetre is None:
            identifiant, question = self._initiative(
                candidates, historique, maintenant)
            perime = False
        else:
            (identifiant, question), perime = fenetre(
                lambda: self._initiative(candidates, historique, maintenant))
        # Résultat jeté dès qu'une action ou un arrêt est intervenu : aucune
        # écriture périmée, y compris après une erreur du modèle. Le report
        # réexaminé n'est donc consommé qu'une fois le résultat frais.
        if perime or self._marqueur() != avant:
            return None
        recentes = self._questions_recentes(historique)
        perimee = bool(
            reevaluer and report is not None
            and _normaliser_question(question)
            == _normaliser_question(report["question"]))
        if (not question or identifiant not in {f["id"] for f in candidates}
                or _normaliser_question(question) in recentes
                or perimee):
            with self._db() as db:
                db.execute("UPDATE atelier_etat SET silence=? WHERE owner=?",
                           (ts, self.owner))
                if reevaluer:
                    db.execute(
                        "DELETE FROM atelier_report WHERE owner=?",
                        (self.owner,))
            if rapport is not None:
                rapport["silence"] = True
            return
        with self._db() as db:
            if reevaluer:
                # Consommation atomique : le report ne sert qu'une seule fois.
                db.execute(
                    "DELETE FROM atelier_report WHERE owner=?", (self.owner,))
            db.execute(
                "UPDATE atelier_etat SET question=?, source=?, reporter=0,"
                " presente=? WHERE owner=?",
                (question, identifiant, ts, self.owner))
            self._ajouter_message(db, "assistant", question, ts)
        return None
