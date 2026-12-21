"""Relation de confiance du compagnon : rythme demandé et frein appris.

Ce module ne contient aucune règle de dialogue : il retient seulement le rythme
explicite demandé par l'utilisateur (calme ou ouvert) et les signaux répétés de
« plus tard » qui forment un frein. Tout vit dans la base du workspace, par
propriétaire, sans texte de message ni nom de projet.

Les preuves sont bornées et pondérées par une demi-vie de quatorze jours. Une
seule contribution compte par jour et par tranche locale de quatre heures
(8–12, 12–16, 16–20) ; les autres heures sont libres. Le frein n'agit que dans
la tranche où il a été appris. Une ouverture explicite apporte une contribution
négative qui contrebalance l'habitude.

Aucun accès réseau, aucune écriture hors de la base SQLite du workspace.
"""

from __future__ import annotations

import contextlib
import math
from datetime import datetime

RYTHMES = ("calme", "ouvert", "neutre")

_DEMI_VIE = 14 * 24 * 60 * 60.0
_SEUIL = 1.5
_TRANCHES = ((8, 12), (12, 16), (16, 20))
_OUVERT_DEFAUT = 60
_PREUVES_MAX = 64

_SCHEMA = """
CREATE TABLE IF NOT EXISTS relation_etat (
    owner TEXT PRIMARY KEY,
    calme INTEGER NOT NULL DEFAULT 0,
    calme_jusqua REAL NOT NULL DEFAULT 0,
    ouvert_jusqua REAL NOT NULL DEFAULT 0,
    vu REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS relation_preuves (
    owner TEXT NOT NULL,
    jour TEXT NOT NULL,
    tranche INTEGER NOT NULL,
    poids REAL NOT NULL,
    cree REAL NOT NULL,
    PRIMARY KEY (owner, jour, tranche)
);
"""


def tranche(maintenant):
    """Tranche locale de quatre heures (8, 12, 16), ou 0 hors tranche."""
    if not isinstance(maintenant, datetime):
        raise ValueError("Date invalide.")
    for debut, fin in _TRANCHES:
        if debut <= maintenant.hour < fin:
            return debut
    return 0


def _owner(value):
    value = "" if value is None else str(value).strip().lower()
    if not value or len(value) > 64 or "\x00" in value:
        raise ValueError("Propriétaire invalide.")
    return value


class Relation:
    """État relationnel d'un propriétaire, persisté dans le workspace."""

    def __init__(self, stockage, owner):
        self._db = stockage.workspace.db
        self.owner = _owner(owner)
        with self._db() as db:
            db.executescript(_SCHEMA)
            db.execute(
                "INSERT OR IGNORE INTO relation_etat(owner) VALUES(?)",
                (self.owner,))

    # ------------------------------------------------------------- connexion

    @contextlib.contextmanager
    def _connexion(self, db=None):
        if db is not None:
            yield db
            return
        with self._db() as connexion:
            yield connexion

    def _ligne(self, db):
        """Lit l'état du propriétaire, créé une seule fois à l'initialisation."""
        ligne = db.execute(
            "SELECT * FROM relation_etat WHERE owner=?", (self.owner,)).fetchone()
        if ligne is None:  # base antérieure à l'initialisation : répare une fois
            db.execute(
                "INSERT OR IGNORE INTO relation_etat(owner) VALUES(?)",
                (self.owner,))
            ligne = db.execute(
                "SELECT * FROM relation_etat WHERE owner=?",
                (self.owner,)).fetchone()
        return ligne

    # --------------------------------------------------------------- preuves

    def _preuve(self, db, genre, moment):
        """Ajoute au plus une contribution par jour et tranche."""
        debut = tranche(moment)
        if genre != "ouverture" and debut == 0:
            return  # hors tranche : aucune contribution, heures libres
        jour = moment.date().isoformat()
        poids = 1.0 if genre == "plus_tard" else -1.0
        cree = moment.timestamp()
        if genre == "ouverture":
            # Une ouverture explicite l'emporte sur un report du même créneau.
            db.execute(
                "INSERT OR REPLACE INTO relation_preuves"
                "(owner,jour,tranche,poids,cree) VALUES(?,?,?,?,?)",
                (self.owner, jour, debut, poids, cree))
        else:
            db.execute(
                "INSERT OR IGNORE INTO relation_preuves"
                "(owner,jour,tranche,poids,cree) VALUES(?,?,?,?,?)",
                (self.owner, jour, debut, poids, cree))
        db.execute(
            "DELETE FROM relation_preuves WHERE owner=? AND rowid NOT IN ("
            " SELECT rowid FROM relation_preuves WHERE owner=?"
            " ORDER BY cree DESC, rowid DESC LIMIT ?)",
            (self.owner, self.owner, _PREUVES_MAX))

    def _poids(self, db, maintenant, debut):
        """Somme décroissante des preuves de la tranche courante."""
        instant = maintenant.timestamp()
        total = 0.0
        for row in db.execute(
                "SELECT poids, cree FROM relation_preuves"
                " WHERE owner=? AND tranche=?", (self.owner, debut)).fetchall():
            age = instant - float(row["cree"])
            if age < 0:
                age = 0.0
            total += float(row["poids"]) * math.pow(0.5, age / _DEMI_VIE)
        return total

    def _frein(self, db, maintenant):
        debut = tranche(maintenant)
        if debut == 0:
            return False
        return self._poids(db, maintenant, debut) >= _SEUIL

    # ---------------------------------------------------------------- signaux

    def plus_tard(self, presente, db=None):
        """Un report compte à l'heure de présentation de la question."""
        with self._connexion(db) as connexion:
            self._preuve(connexion, "plus_tard", presente)
            connexion.execute(
                "UPDATE relation_etat SET vu=MAX(vu,?) WHERE owner=?",
                (presente.timestamp(), self.owner))

    def demander(self, rythme, minutes, maintenant, db=None):
        """Applique un rythme explicite : calme sans durée jusqu'à reprise."""
        if rythme not in RYTHMES:
            raise ValueError("Rythme inconnu.")
        if minutes is None:
            minutes = 0
        if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 0:
            raise ValueError("Durée invalide.")
        instant = maintenant.timestamp()
        with self._connexion(db) as connexion:
            ligne = self._ligne(connexion)
            calme = int(ligne["calme"])
            calme_jusqua = float(ligne["calme_jusqua"])
            ouvert_jusqua = float(ligne["ouvert_jusqua"])
            if rythme == "calme":
                calme = 1
                calme_jusqua = instant + minutes * 60 if minutes else 0
                ouvert_jusqua = 0
            elif rythme == "ouvert":
                duree = minutes or _OUVERT_DEFAUT
                calme = 0
                calme_jusqua = 0
                ouvert_jusqua = instant + duree * 60
                self._preuve(connexion, "ouverture", maintenant)
            connexion.execute(
                "UPDATE relation_etat SET calme=?, calme_jusqua=?,"
                " ouvert_jusqua=?, vu=? WHERE owner=?",
                (calme, calme_jusqua, ouvert_jusqua, instant, self.owner))

    def revoquer(self, db=None):
        """Révoque le calme (par exemple à la levée d'une pause manuelle)."""
        with self._connexion(db) as connexion:
            connexion.execute(
                "UPDATE relation_etat SET calme=0, calme_jusqua=0 WHERE owner=?",
                (self.owner,))

    # ------------------------------------------------------------------ état

    def etat(self, maintenant, pause=False, db=None):
        """Statut actualisé sans écriture de routine.

        Seules les transitions durables sont mémorisées (fin du calme, fin de
        l'ouverture) ; une lecture à l'identique, notamment à chaque tick,
        n'écrit rien. ``vu`` n'est avancé que par un échange réel, afin que
        ``apercu`` reste l'instantané du dernier échange.
        """
        if not isinstance(maintenant, datetime):
            raise ValueError("Date invalide.")
        instant = maintenant.timestamp()
        with self._connexion(db) as connexion:
            ligne = self._ligne(connexion)
            calme = bool(ligne["calme"])
            jusqua = float(ligne["calme_jusqua"])
            if calme and jusqua > 0 and not pause and instant >= jusqua:
                calme = False
                connexion.execute(
                    "UPDATE relation_etat SET calme=0, calme_jusqua=0"
                    " WHERE owner=?", (self.owner,))
            ouvert_jusqua = float(ligne["ouvert_jusqua"])
            ouvert = ouvert_jusqua > instant
            if not ouvert and ouvert_jusqua:
                connexion.execute(
                    "UPDATE relation_etat SET ouvert_jusqua=0 WHERE owner=?",
                    (self.owner,))
            frein = self._frein(connexion, maintenant)
        return {"calme": calme, "frein": frein, "ouvert": ouvert}

    def apercu(self, pause=False, db=None):
        """Instantané au dernier échange, sans horloge ni écriture."""
        with self._connexion(db) as connexion:
            ligne = self._ligne(connexion)
            vu = float(ligne["vu"])
            frein = False
            if vu > 0:
                frein = self._frein(connexion, datetime.fromtimestamp(vu))
            return {
                "calme": bool(ligne["calme"]),
                "frein": frein,
                "ouvert": float(ligne["ouvert_jusqua"]) > vu,
            }
