"""Compagnon de mémoire — prototype autonome, mono-processus.

Le stockage durable des règles et l'analyse de texte sont fournis par
`stockage.Stockage` et `analyse.analyser`. L'état de reprise (déduplication,
indices, exceptions, oublis, question en attente) vit dans des tables SQLite
obtenues via `stockage.workspace.db()`.

Aucun texte de message n'est conservé : `observer` ne garde que l'identifiant
d'événement, l'action classée et sa valeur. Les anciennes tables expérimentales
ne sont plus supprimées au lancement : un dossier neuf est utilisé.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

_IDENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
_ACTIONS = {"regle", "indice", "exception", "ignorer", "oubli"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS mc_seen (
    owner TEXT NOT NULL,
    event_id TEXT NOT NULL,
    PRIMARY KEY (owner, event_id)
);
CREATE TABLE IF NOT EXISTS mc_regles_meta (
    owner TEXT NOT NULL,
    cle TEXT NOT NULL,
    valeur TEXT NOT NULL,
    ts TEXT NOT NULL,
    PRIMARY KEY (owner, cle)
);
CREATE TABLE IF NOT EXISTS mc_indices (
    owner TEXT NOT NULL,
    cle TEXT NOT NULL,
    valeur TEXT NOT NULL,
    ts TEXT NOT NULL,
    PRIMARY KEY (owner, cle, valeur, ts)
);
CREATE TABLE IF NOT EXISTS mc_pending (
    owner TEXT PRIMARY KEY,
    cle TEXT NOT NULL,
    valeur TEXT NOT NULL,
    question TEXT NOT NULL,
    ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mc_exc (
    owner TEXT NOT NULL,
    cle TEXT NOT NULL,
    jour TEXT NOT NULL,
    ts TEXT NOT NULL,
    valeur TEXT NOT NULL,
    PRIMARY KEY (owner, cle, jour)
);
CREATE TABLE IF NOT EXISTS mc_tombs (
    owner TEXT NOT NULL,
    cle TEXT NOT NULL,
    ts TEXT NOT NULL,
    PRIMARY KEY (owner, cle)
);
CREATE TABLE IF NOT EXISTS mc_intents (
    owner TEXT NOT NULL,
    cle TEXT NOT NULL,
    op TEXT NOT NULL,
    valeur TEXT NOT NULL,
    ts TEXT NOT NULL,
    PRIMARY KEY (owner, cle)
);
"""


def _heure_texte(valeur):
    """« 08:00 » -> « 8 h », « 08:30 » -> « 8 h 30 »."""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", valeur or "")
    if not m:
        return str(valeur or "")
    h, minute = int(m.group(1)), int(m.group(2))
    return "%d h" % h if minute == 0 else "%d h %02d" % (h, minute)


def _sujet(cle, ton):
    if cle == "bilan":
        return "votre bilan quotidien" if ton == "vouvoiement" else "ton bilan quotidien"
    if cle == "reunion":
        return "vos réunions" if ton == "vouvoiement" else "tes réunions"
    return ""


def _objet(cle, valeur, ton):
    if cle == "bilan":
        return "%s pour %s" % (_heure_texte(valeur), _sujet(cle, ton))
    if cle == "reunion":
        quoi = "le budget" if valeur == "budget" else "les décisions"
        return "traiter %s en premier dans %s" % (quoi, _sujet(cle, ton))
    if cle == "ton":
        return "que je vous vouvoie" if valeur == "vouvoiement" else "que je te tutoie"
    return str(valeur or "")


def _court(cle, valeur):
    if cle == "bilan":
        return _heure_texte(valeur)
    if cle == "reunion":
        return "traiter le budget en premier" if valeur == "budget" \
            else "traiter les décisions en premier"
    if cle == "ton":
        return "le vouvoiement" if valeur == "vouvoiement" else "le tutoiement"
    return str(valeur or "")


def _question(cle, valeur, ancienne, ton):
    objet = _objet(cle, valeur, ton)
    if ton == "vouvoiement":
        debut = "Vous m'avez dit plusieurs fois que vous préférez %s" % objet
        if ancienne:
            return "%s, alors que votre règle actuelle est %s. Est-ce que je la remplace ?" % (
                debut, _court(cle, ancienne))
        return "%s. Est-ce que j'en fais une règle ?" % debut
    debut = "Tu m'as dit plusieurs fois que tu préfères %s" % objet
    if ancienne:
        return "%s, alors que ta règle actuelle est %s. Est-ce que je la remplace ?" % (
            debut, _court(cle, ancienne))
    return "%s. Est-ce que j'en fais une règle ?" % debut


class Compagnon:
    def __init__(self, stockage, analyseur=None):
        self.stockage = stockage
        if analyseur is None:
            from analyse import analyser as analyseur
        self._analyser = analyseur
        self._init_schema()
        self._rejouer_intents()
        self._synchroniser()

    # ------------------------------------------------------------------ outils

    def _db(self):
        return self.stockage.workspace.db()

    def _synchroniser(self):
        try:
            self.stockage.synchroniser()
        except Exception:
            pass

    def _init_schema(self):
        with self._db() as con:
            con.executescript(_SCHEMA)

    @staticmethod
    def _owner(owner):
        return "" if owner is None else str(owner).strip().lower()

    @staticmethod
    def _cle(cle):
        return "" if cle is None else str(cle).strip().lower()

    @staticmethod
    def _temps(date_iso):
        """Horodatage ISO validé et normalisé (UTC naïf, à la seconde)."""
        if not isinstance(date_iso, str) or not date_iso.strip():
            return ""
        try:
            dt = datetime.fromisoformat(date_iso.strip())
        except ValueError:
            return ""
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.replace(microsecond=0).isoformat()

    def _analyse(self, texte):
        try:
            resultat = self._analyser("" if texte is None else str(texte))
        except Exception:
            return "ignorer", "", ""
        if not isinstance(resultat, (tuple, list)) or len(resultat) < 3:
            return "ignorer", "", ""
        action = str(resultat[0] or "").strip().lower()
        if action not in _ACTIONS:
            return "ignorer", "", ""
        cle = self._cle(resultat[1])
        valeur = "" if resultat[2] is None else str(resultat[2]).strip()
        if action == "ignorer":
            return "ignorer", "", ""
        if not _IDENT.fullmatch(cle):
            return "ignorer", "", ""
        if action != "oubli" and not valeur:
            return "ignorer", "", ""
        return action, cle, valeur

    # ------------------------------------------------------------- état local

    @staticmethod
    def _meta(con, owner, cle):
        row = con.execute(
            "SELECT valeur, ts FROM mc_regles_meta WHERE owner=? AND cle=?",
            (owner, cle)).fetchone()
        return (row[0], row[1]) if row else (None, "")

    @staticmethod
    def _tombe(con, owner, cle):
        row = con.execute(
            "SELECT ts FROM mc_tombs WHERE owner=? AND cle=?", (owner, cle)).fetchone()
        return row[0] if row else ""

    @staticmethod
    def _intention(con, owner, cle, op, valeur, ts):
        con.execute(
            "INSERT INTO mc_intents(owner, cle, op, valeur, ts) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(owner, cle) DO UPDATE SET op=excluded.op,"
            " valeur=excluded.valeur, ts=excluded.ts"
            " WHERE excluded.ts >= mc_intents.ts",
            (owner, cle, op, valeur, ts))

    def _poser_regle(self, con, owner, cle, valeur, ts):
        con.execute(
            "INSERT INTO mc_regles_meta(owner, cle, valeur, ts) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(owner, cle) DO UPDATE SET"
            " valeur=excluded.valeur, ts=excluded.ts",
            (owner, cle, valeur, ts))
        con.execute(
            "DELETE FROM mc_indices WHERE owner=? AND cle=? AND ts<=?",
            (owner, cle, ts))
        con.execute(
            "DELETE FROM mc_pending WHERE owner=? AND cle=? AND ts<=?",
            (owner, cle, ts))
        self._intention(con, owner, cle, "regle", valeur, ts)

    def _enregistrer_oubli(self, con, owner, cle, ts):
        _, regle_ts = self._meta(con, owner, cle)
        ancien = self._tombe(con, owner, cle)
        seuil = ts if ts >= ancien else ancien
        con.execute(
            "INSERT INTO mc_tombs(owner, cle, ts) VALUES (?, ?, ?)"
            " ON CONFLICT(owner, cle) DO UPDATE SET ts=excluded.ts",
            (owner, cle, seuil))
        con.execute("DELETE FROM mc_regles_meta WHERE owner=? AND cle=? AND ts<=?",
                    (owner, cle, seuil))
        con.execute("DELETE FROM mc_indices WHERE owner=? AND cle=? AND ts<=?",
                    (owner, cle, seuil))
        con.execute("DELETE FROM mc_exc WHERE owner=? AND cle=? AND ts<=?",
                    (owner, cle, seuil))
        con.execute("DELETE FROM mc_pending WHERE owner=? AND cle=? AND ts<=?",
                    (owner, cle, seuil))
        # Une règle plus récente que l'oubli reste valable.
        if not regle_ts or regle_ts <= seuil:
            self._intention(con, owner, cle, "oubli", "", seuil)

    def _rejouer(self, owner, cle):
        with self._db() as con:
            row = con.execute(
                "SELECT op, valeur, ts FROM mc_intents WHERE owner=? AND cle=?",
                (owner, cle)).fetchone()
        if row is None:
            return
        op, valeur, ts = row
        try:
            if op == "regle":
                self.stockage.ecrire(owner, cle, valeur)
            else:
                self.stockage.oublier(owner, cle)
        except Exception:
            # L'intention reste en attente et sera rejouée : signaler l'échec.
            raise
        with self._db() as con:
            con.execute(
                "DELETE FROM mc_intents WHERE owner=? AND cle=? AND ts=?",
                (owner, cle, ts))
        self._synchroniser()

    def _rejouer_intents(self):
        with self._db() as con:
            rows = con.execute("SELECT owner, cle FROM mc_intents").fetchall()
        for owner, cle in rows:
            self._rejouer(owner, cle)

    # ------------------------------------------------------------------ write

    def observer(self, owner, event_id, texte, date_iso, role="user", projet=None):
        o = self._owner(owner)
        if not _IDENT.fullmatch(o):
            return "ignorer"
        if projet is not None:
            return "ignorer"
        if role is None or str(role) != "user":
            return "ignorer"
        ts = self._temps(date_iso)
        if not ts or event_id is None:
            return "ignorer"

        eid = str(event_id)
        with self._db() as con:
            if con.execute(
                    "SELECT 1 FROM mc_seen WHERE owner=? AND event_id=?",
                    (o, eid)).fetchone():
                return "doublon"  # aucun appel d'analyse sur un doublon

        action, cle, valeur = self._analyse(texte)

        with self._db() as con:
            cur = con.execute(
                "INSERT OR IGNORE INTO mc_seen(owner, event_id) VALUES (?, ?)",
                (o, eid))
            if cur.rowcount == 0:
                return "doublon"
            if action == "ignorer":
                return "ignorer"
            if action == "oubli":
                self._enregistrer_oubli(con, o, cle, ts)
            else:
                tombe = self._tombe(con, o, cle)
                if tombe and tombe >= ts:
                    return "ignorer"
                _, regle_ts = self._meta(con, o, cle)
                if action == "regle":
                    if regle_ts and regle_ts > ts:
                        return "ignorer"
                    self._poser_regle(con, o, cle, valeur, ts)
                elif action == "indice":
                    if regle_ts and regle_ts > ts:
                        return "ignorer"
                    con.execute(
                        "INSERT OR IGNORE INTO mc_indices(owner, cle, valeur, ts)"
                        " VALUES (?, ?, ?, ?)", (o, cle, valeur, ts))
                    # Une proposition devenue contradictoire est abandonnée.
                    con.execute(
                        "DELETE FROM mc_pending WHERE owner=? AND cle=?"
                        " AND valeur<>? AND ts<=?", (o, cle, valeur, ts))
                else:  # exception, valable pour son seul jour
                    if regle_ts and regle_ts > ts:
                        return "ignorer"
                    con.execute(
                        "INSERT INTO mc_exc(owner, cle, jour, ts, valeur)"
                        " VALUES (?, ?, ?, ?, ?)"
                        " ON CONFLICT(owner, cle, jour) DO UPDATE SET"
                        " ts=excluded.ts, valeur=excluded.valeur"
                        " WHERE excluded.ts >= mc_exc.ts",
                        (o, cle, ts[:10], ts, valeur))

        if action in ("regle", "oubli"):
            self._rejouer(o, cle)
        return action

    def repondre(self, owner, oui):
        o = self._owner(owner)
        if not _IDENT.fullmatch(o):
            return None
        applique = False
        with self._db() as con:
            row = con.execute(
                "SELECT cle, valeur, ts FROM mc_pending WHERE owner=?", (o,)).fetchone()
            if row is None:
                return None
            cle, valeur, ts = row
            if oui:
                _, regle_ts = self._meta(con, o, cle)
                if not regle_ts or regle_ts <= ts:
                    self._poser_regle(con, o, cle, valeur, ts)
                    applique = True
            else:
                con.execute("DELETE FROM mc_indices WHERE owner=? AND cle=?", (o, cle))
            con.execute("DELETE FROM mc_pending WHERE owner=?", (o,))
        if applique:
            self._rejouer(o, cle)
        return None

    def oublier(self, owner, cle):
        o = self._owner(owner)
        c = self._cle(cle)
        if not _IDENT.fullmatch(o) or not _IDENT.fullmatch(c):
            return None
        ts = datetime.now().replace(microsecond=0).isoformat()
        with self._db() as con:
            self._enregistrer_oubli(con, o, c, ts)
        self._rejouer(o, c)
        return None

    # ---------------------------------------------------------------- lecture

    def reflechir(self, owner, date_iso, occupe=False):
        o = self._owner(owner)
        ts = self._temps(date_iso)
        if not _IDENT.fullmatch(o) or not ts or occupe:
            return ""
        if not 8 <= int(ts[11:13]) < 20:
            return ""
        with self._db() as con:
            if con.execute("SELECT 1 FROM mc_pending WHERE owner=?", (o,)).fetchone():
                return ""
            rows = con.execute(
                "SELECT cle, valeur FROM mc_indices WHERE owner=? AND ts<=?"
                " ORDER BY ts, rowid", (o, ts)).fetchall()
            dernier = {}
            for cle, valeur in rows:
                dernier[cle] = valeur  # seule la valeur la plus récente compte
            for cle, valeur in dernier.items():
                ancienne, regle_ts = self._meta(con, o, cle)
                if ancienne == valeur:
                    continue
                seuil = max(regle_ts, self._tombe(con, o, cle))
                occ = con.execute(
                    "SELECT 1 FROM mc_indices WHERE owner=? AND cle=? AND valeur=?"
                    " AND ts>? AND ts<=?", (o, cle, valeur, seuil, ts)).fetchall()
                if len(occ) < 2:
                    continue
                ton = self._ton_question(con, o, cle, valeur)
                question = _question(cle, valeur, ancienne, ton)
                con.execute(
                    "INSERT INTO mc_pending(owner, cle, valeur, question, ts)"
                    " VALUES (?, ?, ?, ?, ?)"
                    " ON CONFLICT(owner) DO UPDATE SET cle=excluded.cle,"
                    " valeur=excluded.valeur, question=excluded.question,"
                    " ts=excluded.ts",
                    (o, cle, valeur, question, ts))
                return question
        return ""

    def _ton_question(self, con, owner, cle, valeur):
        ton, _ = self._meta(con, owner, "ton")
        if ton in ("tutoiement", "vouvoiement"):
            return ton
        if cle == "ton" and valeur in ("tutoiement", "vouvoiement"):
            return valeur
        return "tutoiement"

    def en_attente(self, owner):
        o = self._owner(owner)
        if not _IDENT.fullmatch(o):
            return ""
        with self._db() as con:
            row = con.execute(
                "SELECT question FROM mc_pending WHERE owner=?", (o,)).fetchone()
        return row[0] if row else ""

    def profil(self, owner, cle, date_iso):
        o = self._owner(owner)
        c = self._cle(cle)
        ts = self._temps(date_iso)
        if not _IDENT.fullmatch(o) or not _IDENT.fullmatch(c) or not ts:
            return None
        jour = ts[:10]
        with self._db() as con:
            # Expire le passé sans effacer les exceptions à venir.
            con.execute("DELETE FROM mc_exc WHERE owner=? AND jour<?", (o, jour))
            row = con.execute(
                "SELECT valeur FROM mc_exc WHERE owner=? AND cle=? AND jour=?",
                (o, c, jour)).fetchone()
            if row:
                return row[0]
        # Une intention en attente ne doit pas laisser servir l'ancienne valeur.
        with self._db() as con:
            en_attente = con.execute(
                "SELECT 1 FROM mc_intents WHERE owner=? AND cle=?",
                (o, c)).fetchone()
        if en_attente:
            self._rejouer(o, c)
        valeur = self.stockage.lire(o, c)
        return None if valeur in (None, "") else str(valeur)
