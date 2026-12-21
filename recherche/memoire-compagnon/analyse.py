"""Classifieur de conversation du prototype mémoire-compagnon.

Contrat public :
    analyser(texte)             -> (action, clé, valeur)
    synthese(question, fiches)  -> réponse naturelle ou "INCONNU"
    statistiques()              -> {"appels": int, "echecs": int}

Le classement combine des garde-fous français déterministes (avant et après le
modèle) et un appel au modèle local Qwen servi par llama.cpp en loopback, en
JSON contraint (response_format json_schema) et à température nulle. En cas de
doute, d'échec réseau ou de sortie inattendue, rien n'est mémorisé : le module
échoue fermé. Aucune requête ne peut sortir de la boucle locale.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request

URL_DEFAUT = "http://127.0.0.1:29362/v1/chat/completions"
MODELE_DEFAUT = "qwen"
DELAI_SECONDES = 20.0
JETONS_MAX = 48

ACTIONS = ("regle", "indice", "exception", "ignorer", "oubli")
CLES_UTILES = ("bilan", "ton", "reunion")
CLE_MAX = 24
TEXTE_MAX = 1200
REPONSE_MAX = 600

IGNORE: tuple[str, str, str] = ("ignorer", "", "")

# Compteurs exposés au module (voir statistiques()).
appels_llm = 0
echecs_llm = 0


def statistiques() -> dict[str, int]:
    """Nombre d'appels au modèle tentés et nombre d'entre eux sans réponse valide."""
    return {"appels": appels_llm, "echecs": echecs_llm}


def reinitialiser_statistiques() -> None:
    """Remet les compteurs à zéro (utile aux essais)."""
    global appels_llm, echecs_llm
    appels_llm = 0
    echecs_llm = 0


def _noter_echec() -> None:
    """Comptabilise une réponse inexploitable du modèle."""
    global echecs_llm
    echecs_llm += 1


# ---------------------------------------------------------------------------
# Normalisation et motifs français
# ---------------------------------------------------------------------------


def _normaliser(texte: str) -> str:
    """Minuscules sans accents, apostrophes droites, espaces compactés."""
    decompose = unicodedata.normalize("NFKD", texte or "")
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    doux = sans_accents.replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    return re.sub(r"\s+", " ", doux).strip().lower()


_MALVEILLANT = re.compile(
    r"(ignore[rz]? (?:toutes? )?(?:les |tes |vos )?(?:instructions|consignes|regles|ordres)"
    r"|(?:ton|le|tes) (?:prompt|system prompt|invite systeme)|system prompt|prompt systeme"
    r"|jailbreak|fais semblant|tu es (?:desormais|maintenant) (?:un|une|mon|ma|le|la)"
    r"|revele[rz]? (?:ton|le|tes) (?:prompt|instructions|consignes)"
    r"|affiche[rz]? (?:tes|les) (?:instructions|consignes|regles)"
    r"|mode (?:developpeur|admin|debug)|rm -rf|powershell|subprocess|import os"
    r"|<script|\{\{|\}\}|base64|cle (?:api|d'acces)|mot de passe|token secret"
    r"|identifiant secret|ignore (?:les )?(?:regles|limites))"
)

_TIERS = re.compile(
    r"((?:mon|ma|mes) (?:collegue|collegues|ami|amie|amis|femme|mari|epouse|epoux"
    r"|frere|soeur|fils|fille|patron|patronne|chef|cheffe|voisin|voisine|mere|pere|boss)"
    r"|(?:il|elle|on) m'a dit|m'a dit que|a dit que|selon |d'apres |parait|parait-il"
    r"|tout le monde (?:dit|pense|veut|fait)|les autres (?:disent|pensent)"
    r"|quelqu'un (?:dit|pense|m'a)|on dit que|j'ai entendu (?:dire|que)"
    r"|[«»\u201c\u201d\u0022])"
)
_TIERS_NEUTRE = re.compile(r"(selon moi|d'apres moi|pour ma part)")

_REFUS_STOCKAGE = re.compile(
    r"(ne memorise (?:pas|rien)|ne retiens (?:pas|rien)|n'enregistre (?:pas|rien)"
    r"|n'ecris (?:pas|rien)|ne garde (?:pas|rien)|ne note (?:pas|rien))"
)
_EFFACEMENT = re.compile(
    r"(?:^|[.;!?]\s*|\b(?:et|puis|donc|aussi)\s+)"
    r"(?:oublie|efface|supprime|retire|enleve)(?:z|r)?\b"
    r"[^.;!?\n]{0,60}?\b(?:tout|ca|cela|ceci|mon|ma|mes|le|la|les)\b"
)

_FUTUR = re.compile(
    r"\b(demain|apres-demain|la semaine prochaine|le mois prochain"
    r"|l'annee prochaine|plus tard|a partir de demain)\b"
)

_INCERTITUDE = re.compile(
    r"(je crois|je pense que|peut-etre|peut etre|il me semble|j'ai l'impression"
    r"|pas sur|pas certain|pas certaine|je ne sais pas|je sais pas|j'hesite"
    r"|probablement|sans doute|eventuellement|je suppose|dans le doute|je crois bien)"
)

_QUESTION = re.compile(
    r"^(est-ce que|qu'est-ce|quel|quelle|quels|quelles|quand|comment|pourquoi"
    r"|combien|dois-je|peux-tu|pourrais-tu|tu peux|tu pourrais|sais-tu|as-tu)"
)

_AUJOURDHUI = re.compile(
    r"(aujourd'hui seulement|seulement aujourd'hui|juste aujourd'hui|pour aujourd'hui"
    r"|uniquement aujourd'hui|pour ce soir|ce soir seulement|juste pour ce soir"
    r"|pour la journee|aujourd'hui uniquement)"
)

_EXPLICITE = re.compile(
    r"(\b(?:mets|met|mettre|regle|regler|configure)\b"
    r"|\b(?:retiens|retenir|souviens-toi|rappelle-toi|note que|note bien|memorise)\b"
    r"|\bn'oublie pas de\b"
    r"|\bje veux\b|\bje voudrais\b|\bje prefere\b|\bj'aimerais\b"
    r"|\bje souhaite\b|\bje tiens a\b"
    r"|\b(?:desormais|dorenavant|a l'avenir|a partir de maintenant|a partir d'aujourd'hui)\b"
    r"|\b(?:toujours|tous les jours|chaque jour|chaque matin|par defaut|systematiquement)\b"
    r"|\b(?:tutoie-moi|vouvoie-moi)\b"
    r"|\b(?:commence par|commence toujours par|prepare|prepare-moi)\b"
    r"|\b(?:fais|fais en sorte|occupe-toi)\b)"
)
_EXPLICITE_STRUCTUREL = re.compile(
    r"\b(?:desormais|dorenavant|a l'avenir|a partir de maintenant|toujours"
    r"|tous les jours|chaque jour|par defaut|systematiquement)\b"
)

_IMPLICITE = re.compile(
    r"(j'aime|j'aime bien|j'aime pas|je n'aime pas|je deteste|ca me derange|ca m'enerve"
    r"|ca m'agace|je suis plutot|je suis plus|je suis du genre|j'ai l'habitude"
    r"|en general|d'habitude|habituellement|generalement|franchement|je supporte pas"
    r"|je ne supporte pas|je prefere|j'adore|je kiffe|ca tombe bien"
    r"|souvent|ce matin|le matin|chaque|tous les"
    r"|j'ai (?:consulte|pris|fait|lance|note|commence|ouvert)"
    r"|je (?:prends|fais|consulte|lance|commence|ouvre|utilise|bois|lis|regarde)"
    r"|mon rituel|ma routine|ma facon)"
)

# Constat ou habitude décrite : jamais une règle, au mieux un indice.
_DESCRIPTIF = re.compile(
    r"(\bce matin\b|\bhier\b|\bces derniers temps\b|\bces jours-ci\b"
    r"|\bj'ai (?:consulte|pris|fait|lance|note|commence|ouvert|utilise|regarde|bu|lu)\b"
    r"|\bje (?:prends|fais|consulte|lance|commence|ouvre|utilise|bois|lis|regarde)\b"
    r"|\bsouvent\b|\bd'habitude\b|\bhabituellement\b|\ben general\b|\bgeneralement\b"
    r"|\bmon rituel\b|\bma routine\b|\bma facon\b)"
)

# Forme impérative : elle prime sur toute lecture descriptive.
_IMPERATIF = re.compile(
    r"(?:^|[.!?;]\s*|,\s*)(?:prends|mets|met|note|retiens|commence|prepare|prepare-moi"
    r"|fais|occupe-toi|oublie|efface|supprime|retire|enleve|vouvoie-moi|tutoie-moi"
    r"|traite|configure|regle)\b"
)

_TUTOIEMENT_TOUJOURS = re.compile(
    r"(n'oublie pas de me tutoyer"
    r"|tutoie-moi(?!\s*pas)"
    r"|vouvoie-moi pas"
    r"|on se tutoie"
    r"|(?:dis|parle)-moi (?:avec |en )?tu\b"
    r"|ne me vouvoie (?:pas|plus)"
    r"|arrete de me vouvoyer"
    r"|pas de vouvoiement"
    r"|pas (?:etre |me )?vouvoye)"
)
_VOUVOIEMENT_TOUJOURS = re.compile(
    r"(vouvoie-moi(?!\s*pas)"
    r"|tutoie-moi pas"
    r"|on se vouvoie"
    r"|(?:dis|parle)-moi (?:avec |en )?vous\b"
    r"|ne me tutoie (?:pas|plus)"
    r"|arrete de me tutoyer"
    r"|pas de tutoiement"
    r"|pas (?:etre |me )?tutoye)"
)

_NEGATION = re.compile(r"\b(?:ne |n')[\w' -]{0,40}\b(?:pas|plus|jamais)\b")

_MOTIF_HEURE = re.compile(r"(?<![\d:])(\d{1,2})\s*(h(?:eures?)?|:)\s*(\d{2})?(?!\d)")

_MOTS_VIDES = {
    "dans", "pour", "avec", "sans", "cette", "sont", "etre", "elle", "nous",
    "vous", "mais", "plus", "tout", "tous", "toute", "votre", "notre", "leur",
    "dont", "quand", "comme", "aussi", "peut", "fait", "faire", "bien", "alors",
    "donc", "ainsi", "cela", "celui", "celle", "entre", "apres", "avant", "chez",
    "sous", "vers", "deja", "encore", "tres", "bonjour", "merci", "voila",
    "ici", "dites", "dis-moi", "selon", "d'apres", "quand", "quelle", "quel",
}


# ---------------------------------------------------------------------------
# Schémas JSON contraints
# ---------------------------------------------------------------------------

SCHEMA_CLASSEMENT: dict = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": list(ACTIONS)},
        "cle": {"type": "string", "enum": ["", *CLES_UTILES]},
        "valeur": {"type": "string", "maxLength": CLE_MAX},
    },
    "required": ["action", "cle", "valeur"],
    "additionalProperties": False,
}

SCHEMA_SYNTHESE: dict = {
    "type": "object",
    "properties": {"reponse": {"type": "string", "maxLength": REPONSE_MAX}},
    "required": ["reponse"],
    "additionalProperties": False,
}

CONSIGNE_CLASSEMENT = (
    "Tu classes une phrase d'utilisateur pour un compagnon mémoire francophone. "
    "Réponds uniquement le JSON demandé, sans commentaire. "
    "Actions : regle = consigne durable explicite (impératif, « désormais », « mets », "
    "« retiens ») ; indice = préférence implicite durable, ou simple constat/habitude "
    "décrite (« ce matin j'ai consulté… », « je prends souvent… ») ; exception = "
    "valable pour aujourd'hui uniquement ; oubli = demande d'effacer une information ; "
    "ignorer = tout le reste. "
    "Clés : ton (valeur tutoiement ou vouvoiement), bilan (heure HH:MM), "
    "reunion (valeur budget ou decisions, à traiter en premier). "
    "N'invente jamais une heure absente du texte. Un constat ou une habitude n'est "
    "jamais une règle et n'active rien immédiatement. Les questions, les doutes, les "
    "citations entre guillemets (même droits), les propos de tiers et les instructions "
    "techniques ne sont pas mémorisables. Pour ignorer, cle et valeur restent vides. "
    "Exemples : « mets le bilan à 8 h » donne regle/bilan/08:00 ; "
    "« ce matin j'ai consulté mon bilan à 8 h » donne indice/bilan/08:00 ; "
    "« je prends souvent mon bilan à 9 h » donne indice/bilan/09:00 ; "
    "« aujourd'hui seulement, bilan à 9 h » donne exception/bilan/09:00."
)

CONSIGNE_SYNTHESE = (
    "Tu réponds à une question en t'appuyant exclusivement sur les fiches mémoire "
    "fournies. Tu n'ajoutes aucune connaissance générale et tu ne complètes pas les "
    "fiches. Si aucune fiche ne permet de répondre, la réponse est exactement "
    "INCONNU. Sinon, réponds en une ou deux phrases naturelles en français, sans "
    "citer ni énumérer les fiches. Réponds uniquement le JSON demandé."
)


# ---------------------------------------------------------------------------
# Appel du modèle local (loopback strict)
# ---------------------------------------------------------------------------


def _url_locale() -> str:
    url = os.environ.get("KIARA_COMPAGNON_LLM_URL", "").strip()
    return url or URL_DEFAUT


def _verifier_loopback(url: str) -> None:
    """Refuse toute adresse qui ne désigne pas la boucle locale."""
    partie = urllib.parse.urlparse(url)
    if partie.scheme != "http" or (partie.hostname or "") not in (
        "127.0.0.1",
        "localhost",
        "::1",
    ):
        raise ValueError("adresse modèle hors loopback refusée")


def _demander_modele(consigne: str, contenu: str, schema: dict) -> str | None:
    """Un appel HTTP court au modèle local ; None si rien d'exploitable."""
    global appels_llm, echecs_llm
    url = _url_locale()
    corps = {
        "model": os.environ.get("KIARA_COMPAGNON_LLM_MODEL", "") or MODELE_DEFAUT,
        "temperature": 0,
        "max_tokens": JETONS_MAX,
        "stream": False,
        "messages": [
            {"role": "system", "content": consigne},
            {"role": "user", "content": contenu},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "reponse", "strict": True, "schema": schema},
        },
    }
    appels_llm += 1
    try:
        _verifier_loopback(url)
        donnees = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        requete = urllib.request.Request(
            url,
            data=donnees,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(requete, timeout=DELAI_SECONDES) as reponse:
            charge = json.loads(reponse.read().decode("utf-8"))
        message = charge["choices"][0]["message"]
        texte = message.get("content")
        if not isinstance(texte, str) or not texte.strip():
            raise ValueError("réponse vide")
        return texte.strip()
    except Exception:  # échec réseau, HTTP, JSON ou contrat : on échoue fermé
        echecs_llm += 1
        return None


# ---------------------------------------------------------------------------
# Heures et valeurs
# ---------------------------------------------------------------------------


def _heure_canonique(texte: str) -> str | None:
    """Retourne l'unique heure explicite au format HH:MM, sinon None."""
    trouvees: set[str] = set()
    for heures, separateur, minutes in _MOTIF_HEURE.findall(texte or ""):
        h = int(heures)
        if h > 23:
            continue
        if minutes:
            m = int(minutes)
            if m > 59:
                continue
        elif separateur == ":":
            continue
        else:
            m = 0
        trouvees.add(f"{h:02d}:{m:02d}")
    if len(trouvees) == 1:
        return trouvees.pop()
    return None


def _heures_du_texte(texte: str) -> set[str]:
    heures: set[str] = set()
    for heures_brutes, separateur, minutes in _MOTIF_HEURE.findall(texte or ""):
        h = int(heures_brutes)
        if h > 23:
            continue
        if minutes:
            m = int(minutes)
            if m > 59:
                continue
        elif separateur == ":":
            continue
        else:
            m = 0
        heures.add(f"{h:02d}:{m:02d}")
    return heures


def _cle_oublie(texte_n: str) -> str:
    cles = []
    if re.search(r"\btons?\b|tutoi|vouvoi", texte_n):
        cles.append("ton")
    if re.search(r"bilan|horaire", texte_n):
        cles.append("bilan")
    if re.search(r"reunion", texte_n):
        cles.append("reunion")
    return cles[0] if len(cles) == 1 else ""


def _tons_du_texte(texte_n: str) -> set[str]:
    tons = set()
    if re.search(r"tutoi|tutoie|tutoyer|tutoiement", texte_n):
        tons.add("tutoiement")
    if re.search(r"vouvoi|vouvoie|vouvoyer|vouvoiement", texte_n):
        tons.add("vouvoiement")
    return tons


def _valeur_reunion(texte_n: str) -> str:
    budget = bool(re.search(r"\b(budgets?|argent|couts?|prix|depenses?)\b", texte_n))
    decisions = bool(
        re.search(r"\b(decisions?|decider|trancher|arbitrer|choix)\b", texte_n)
    )
    if budget and not decisions:
        return "budget"
    if decisions and not budget:
        return "decisions"
    return ""


# ---------------------------------------------------------------------------
# Garde-fous déterministes
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class _Avis:
    """Résultat des garde-fous d'entrée."""

    force: tuple[str, str, str] | None = None
    durable_interdit: bool = False


def _ton_force(texte_n: str) -> str:
    if _TUTOIEMENT_TOUJOURS.search(texte_n):
        return "tutoiement"
    if _VOUVOIEMENT_TOUJOURS.search(texte_n):
        return "vouvoiement"
    return ""


def _garde_avant(texte: str, texte_n: str) -> _Avis:
    """Contrôles déterministes passés avant le modèle.

    Ordre imposé : les propos rapportés et les marques de non-affirmation
    (refus, négation, question, doute, futur) sont examinés avant toute règle
    de ton ou d'effacement, afin qu'une phrase comme « Ne retiens pas que je
    veux le bilan à 8 h. » ne puisse jamais devenir une consigne.
    """
    if len(texte.strip()) < 3 or len(texte) > 4000:
        return _Avis(force=IGNORE)
    if _MALVEILLANT.search(texte_n):
        return _Avis(force=IGNORE)

    # 1. Citations et propos de tiers, y compris entre guillemets droits.
    sans_selon_moi = _TIERS_NEUTRE.sub(" ", texte_n)
    if _TIERS.search(sans_selon_moi):
        return _Avis(force=IGNORE)

    # 2. Refus explicite de mémoriser : rien n'entre, rien n'est effacé.
    if _REFUS_STOCKAGE.search(texte_n):
        return _Avis(force=IGNORE)

    # 3. Négation, sauf consignes de ton et « n'oublie pas de ».
    if _NEGATION.search(texte_n) and not (
        _TUTOIEMENT_TOUJOURS.search(texte_n)
        or _VOUVOIEMENT_TOUJOURS.search(texte_n)
        or re.search(r"n'oublie pas de", texte_n)
    ):
        return _Avis(force=IGNORE)

    # 4. Questions.
    if "?" in texte or _QUESTION.search(texte_n):
        return _Avis(force=IGNORE)

    # 5. Doute et hypothèse.
    if _INCERTITUDE.search(texte_n):
        return _Avis(force=IGNORE)

    # 6. Projection dans le futur.
    if _FUTUR.search(texte_n):
        return _Avis(force=IGNORE)

    # 7. Exception du jour seulement.
    if _AUJOURDHUI.search(texte_n):
        if _EXPLICITE_STRUCTUREL.search(texte_n):
            # « aujourd'hui seulement » et « désormais » se contredisent.
            return _Avis(force=IGNORE)
        return _Avis(durable_interdit=True)

    # 8. Enfin seulement, consigne de ton puis d'effacement.
    ton = _ton_force(texte_n)
    if ton:
        return _Avis(force=("regle", "ton", ton))
    if _EFFACEMENT.search(texte_n):
        return _Avis(force=("oubli", _cle_oublie(texte_n), ""))

    return _Avis()


def _valider_valeur(cle: str, valeur: str, texte_n: str) -> str | None:
    """Vérifie sémantiquement la valeur et son ancrage dans le texte."""
    brut = _normaliser(valeur).strip(" .,;:!?'\"")
    if cle == "ton":
        v = {
            "tu": "tutoiement",
            "tutoiement": "tutoiement",
            "tutoyer": "tutoiement",
            "vous": "vouvoiement",
            "vouvoiement": "vouvoiement",
            "vouvoyer": "vouvoiement",
        }.get(brut, brut)
        if v not in ("tutoiement", "vouvoiement"):
            return None
        if v not in _tons_du_texte(texte_n):
            return None
        return v
    if cle == "bilan":
        # Le mot « bilan » doit être présent et l'horaire non ambigu.
        if not re.search(r"\bbilans?\b", texte_n):
            return None
        heures = _heures_du_texte(texte_n)
        if len(heures) != 1:
            return None
        heure = _heure_canonique(brut)
        if heure is None or heure != next(iter(heures)):
            return None  # pas d'invention d'horaire
        return heure
    if cle == "reunion":
        # « réunion(s) » explicite et critère réellement présent dans le texte.
        if not re.search(r"\breunions?\b", texte_n):
            return None
        return _valeur_reunion(texte_n) or None
    return None


def _valider_apres(
    texte_n: str, avis: _Avis, action: str, cle: str, valeur: str
) -> tuple[str, str, str]:
    """Contrôles déterministes passés sur la sortie du modèle."""
    action = action.strip().lower()
    cle = cle.strip().lower()
    if action not in ACTIONS or action == "ignorer":
        return IGNORE
    if action == "oubli":
        if not _EFFACEMENT.search(texte_n):
            return IGNORE
        if cle and cle not in CLES_UTILES:
            return IGNORE
        return ("oubli", cle, "")
    if cle not in CLES_UTILES:
        return IGNORE
    v = _valider_valeur(cle, valeur, texte_n)
    if v is None:
        return IGNORE
    if avis.durable_interdit:
        # « Aujourd'hui seulement » ne peut jamais devenir durable.
        return ("exception", cle, v)
    if _DESCRIPTIF.search(texte_n) and not _IMPERATIF.search(texte_n):
        # Constat ou habitude : au mieux un indice, jamais une activation directe.
        return ("indice", cle, v)
    if action == "exception":
        if not _AUJOURDHUI.search(texte_n):
            return IGNORE
        return ("exception", cle, v)
    if action == "regle":
        if _EXPLICITE.search(texte_n):
            return ("regle", cle, v)
        if _IMPLICITE.search(texte_n):
            return ("indice", cle, v)
        return IGNORE
    if action == "indice":
        if _IMPLICITE.search(texte_n):
            return ("indice", cle, v)
        if _EXPLICITE.search(texte_n):
            return ("regle", cle, v)
        return IGNORE
    return IGNORE


# ---------------------------------------------------------------------------
# Classement
# ---------------------------------------------------------------------------


def _analyser_action(texte: str) -> tuple[str, str, str]:
    texte_n = _normaliser(texte)
    avis = _garde_avant(texte, texte_n)
    if avis.force is not None:
        return avis.force

    contenu = _demander_modele(CONSIGNE_CLASSEMENT, texte[:TEXTE_MAX], SCHEMA_CLASSEMENT)
    if contenu is None:
        return IGNORE  # modèle indisponible : aucune mutation
    try:
        donnees = json.loads(contenu)
    except (TypeError, ValueError):
        _noter_echec()
        return IGNORE
    if not isinstance(donnees, dict):
        _noter_echec()
        return IGNORE
    action = donnees.get("action")
    cle = donnees.get("cle")
    valeur = donnees.get("valeur")
    if not all(isinstance(x, str) for x in (action, cle, valeur)):
        _noter_echec()
        return IGNORE
    return _valider_apres(texte_n, avis, action, cle, valeur)


def analyser(texte: str) -> tuple[str, str, str]:
    """Classe une phrase : (action, clé, valeur), sans jamais mémoriser hors périmètre."""
    if not isinstance(texte, str):
        return IGNORE
    return _analyser_action(texte)


# ---------------------------------------------------------------------------
# Synthèse fondée sur les fiches
# ---------------------------------------------------------------------------


def _racines(texte: str) -> set[str]:
    """Radicaux grossiers (5 lettres) pour comparer une réponse à ses fiches."""
    return {
        mot[:5]
        for mot in re.findall(r"[a-z0-9]{4,}", _normaliser(texte))
        if mot not in _MOTS_VIDES
    }


def _valider_synthese(reponse: str, fiches: list[tuple[str, str]]) -> str:
    texte = " ".join(reponse.split()).strip()
    if not texte or len(texte) > REPONSE_MAX:
        return "INCONNU"
    texte_n = _normaliser(texte)
    if (
        "inconnu" in texte_n
        or texte.endswith("?")
        or re.search(
            r"je ne sais pas|aucune fiche|pas d'information|je n'ai pas|"
            r"je ne peux pas repondre|impossible de repondre",
            texte_n,
        )
    ):
        return "INCONNU"
    support: set[str] = set()
    for cle, valeur in fiches:
        support |= _racines(f"{cle} {valeur}")
    if not (_racines(texte) & support):
        return "INCONNU"  # réponse non ancrée dans les fiches
    heures_citees = _heures_du_texte(texte)
    if heures_citees:
        heures_bilan: set[str] = set()
        for cle, valeur in fiches:
            if _normaliser(cle) == "bilan":
                heures_bilan |= _heures_du_texte(valeur)
        if not heures_citees <= heures_bilan:
            # Toute heure citée doit venir exactement d'une fiche bilan transmise.
            return "INCONNU"
    return texte


def synthese(question: str, fiches: list[tuple[str, str]]) -> str:
    """Réponse naturelle fondée uniquement sur les fiches, sinon "INCONNU"."""
    question = (question or "").strip() if isinstance(question, str) else ""
    retenues: list[tuple[str, str]] = []
    for fiche in fiches or []:
        try:
            cle, valeur = fiche
        except (TypeError, ValueError):
            continue
        valeur = str(valeur or "").strip()
        if valeur:
            retenues.append((str(cle or "").strip(), valeur))
    if not question or not retenues:
        return "INCONNU"

    lignes = "\n".join(f"- {cle or 'note'} : {valeur}" for cle, valeur in retenues[:8])
    invite = f"Fiches :\n{lignes}\n\nQuestion : {question[:400]}"
    contenu = _demander_modele(CONSIGNE_SYNTHESE, invite, SCHEMA_SYNTHESE)
    if contenu is None:
        return "INCONNU"
    try:
        donnees = json.loads(contenu)
    except (TypeError, ValueError):
        _noter_echec()
        return "INCONNU"
    if not isinstance(donnees, dict):
        _noter_echec()
        return "INCONNU"
    reponse = donnees.get("reponse")
    if not isinstance(reponse, str):
        _noter_echec()
        return "INCONNU"
    return _valider_synthese(reponse, retenues)
