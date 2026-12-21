"""Banc A/B des modes de raisonnement du compagnon de mémoire — prototype.

Compare, sur un corpus fictif identique, le mode « reference » et le mode
« compact » de raisonnement.py : trois cas (rappel, révision de priorité
ciblée, question spontanée), ordre alterné et deux répétitions par défaut.

Aucune donnée réelle, aucun stockage. Le script active KIARA_COMPAGNON_MESURES,
lit les mesures exposées par raisonnement.MESURES et affiche une ligne JSON
concise par appel, sans recopier les prompts. Le coût du préprompt, du contexte
sans fiches et du supplément des fiches est décomposé avec le tokenizer local
(POST 127.0.0.1:8080/tokenize), par reproduction de _contenu quand c'est
possible, sinon par bornes de bloc (méthode indiquée).

Lancement, modèle déjà chargé :
    D:/OpenViking/venv/Scripts/python.exe recherche/memoire-compagnon/couts.py
    D:/OpenViking/venv/Scripts/python.exe recherche/memoire-compagnon/couts.py --tours 1

Méthode des jetons : les champs entree/sortie/cache/reflexion viennent de
raisonnement.MESURES (comptage du serveur de génération). La décomposition
(prerompt, contexte sans fiches, supplément des fiches) utilise le tokenizer
local à 8080 sur les textes exacts envoyés, hors gabarit de chat du serveur ;
ce tokenizer peut différer de celui du modèle, ce qui est signalé par la
méthode « contenu » (reproduction exacte de _contenu) ou « bornes » (repli).

Le script ne modifie ni la production, ni le Pilote, ni les données réelles.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent
if str(DOSSIER) not in sys.path:
    sys.path.insert(0, str(DOSSIER))

MODES = ("reference", "compact")
TOKENIZE_DEFAUT = "http://127.0.0.1:8080/tokenize"
DELAI_TOKENIZE = 30.0
MESSAGE_INITIATIVE = "(aucun nouveau message)"
COURT_MAX = 200

# Contrôles qualitatifs du corpus : variantes acceptées, accents ignorés.
RAPPEL_OPERATIONS = (
    ("dégraisser", ("degraiss", "degraise")),
    ("enduire l'émulsion", ("endui", "enduit", "emulsion")),
    ("insolement du motif", ("insole", "insol")),
    ("rincer et sécher", ("rincer", "rinc", "secher", "sech")),
)
REVISION_ATTENTE = ("attente", "suspend", "report", "pause", "differe")

# Corpus fictif, structure identique aux fiches de l'Atelier.
MAINTENANT = datetime(2026, 3, 12, 9, 30)

FICHES = [
    {
        "id": "at-01",
        "type": "engagement",
        "titre": "Réserver la presse à platine",
        "contenu": "Réserver la presse à platine pour la série de mars.",
        "etapes": [],
        "echeance": "2026-03-13T18:00",
        "cible": "",
        "etat": "actif",
        "revision": 2,
    },
    {
        "id": "at-02",
        "type": "methode",
        "titre": "Préparer les écrans",
        "contenu": "Préparer les écrans avant chaque tirage.",
        "etapes": [
            "Dégraisser le cadre",
            "Enduire l'émulsion",
            "Insolement du motif",
            "Rincer et sécher",
        ],
        "echeance": "",
        "cible": "",
        "etat": "actif",
        "revision": 4,
    },
    {
        "id": "at-03",
        "type": "objectif",
        "titre": "Livrer la série d'affiches",
        "contenu": "Livrer la série d'affiches à l'atelier partenaire.",
        "etapes": [
            "Tirer les épreuves",
            "Valider les couleurs",
            "Imprimer la série",
            "Livrer",
        ],
        "echeance": "2026-03-20T12:00",
        "cible": "",
        "etat": "actif",
        "revision": 3,
    },
]

HISTORIQUE = [
    {"role": "user", "texte": "J'ai repris l'atelier cette semaine."},
    {
        "role": "assistant",
        "texte": "Tu as trois fiches actives : réserver la presse, préparer "
        "les écrans et livrer les affiches.",
    },
]

CAS = [
    {
        "nom": "rappel",
        "genre": "interpreter",
        "controle": "rappel",
        "message": "Rappelle-moi les étapes des écrans et dis-moi où j'en suis.",
    },
    {
        "nom": "revision",
        "genre": "interpreter",
        "controle": "revision",
        "source": "at-03",
        "message": "Finalement, la livraison des affiches peut attendre : "
        "mets-la en attente et garde toutes les étapes, je la reprendrai "
        "plus tard.",
    },
    {
        "nom": "spontanee",
        "genre": "initiative",
        "controle": "initiative",
        "message": MESSAGE_INITIATIVE,
    },
]


# ---------------------------------------------------------------------------
# Chargement des modes
# ---------------------------------------------------------------------------


def _charger(mode):
    """Force le mode par l'environnement puis recharge raisonnement."""
    if mode not in MODES:
        raise ValueError("mode inconnu : %s" % mode)
    os.environ["KIARA_COMPAGNON_MODE"] = mode
    os.environ["KIARA_COMPAGNON_MESURES"] = "1"
    try:
        import raisonnement
    except ImportError as erreur:
        print("Module manquant : %s" % erreur, file=sys.stderr)
        print("Placer couts.py à côté de raisonnement.py.", file=sys.stderr)
        raise SystemExit(2)
    module = importlib.reload(raisonnement)
    if not isinstance(getattr(module, "MESURES", None), list):
        print("raisonnement.MESURES absent : le contrat de mesure n'est pas "
              "encore en place.", file=sys.stderr)
        raise SystemExit(2)
    return module


# ---------------------------------------------------------------------------
# Appel et contrôle
# ---------------------------------------------------------------------------


def _court(texte):
    texte = " ".join(str(texte or "").split())
    return texte[:COURT_MAX]


def _norm(texte):
    return " ".join(str(texte or "").casefold().split())


def _plat(texte):
    """Forme sans accents ni casse, pour reconnaître les variantes rédigées."""
    decompose = unicodedata.normalize("NFD", str(texte or ""))
    sans = "".join(
        caractere for caractere in decompose
        if unicodedata.category(caractere) != "Mn")
    return " ".join(sans.casefold().split())


def _appeler(module, cas):
    liste = getattr(module, "MESURES", [])
    avant = len(liste) if isinstance(liste, list) else 0
    debut = time.perf_counter()
    resultat, erreur = None, ""
    try:
        if cas["genre"] == "interpreter":
            resultat = module.interpreter(
                cas["message"], FICHES, HISTORIQUE, MAINTENANT)
        elif cas["genre"] == "initiative":
            resultat = module.initiative(FICHES, HISTORIQUE, MAINTENANT)
        else:
            raise ValueError("genre de cas inconnu")
    except Exception as exc:  # un cas ne doit pas arrêter le banc
        erreur = "%s: %s" % (type(exc).__name__, _court(str(exc)))
    ms_mur = (time.perf_counter() - debut) * 1000.0
    liste = getattr(module, "MESURES", [])
    if isinstance(liste, list) and len(liste) >= avant:
        mesures = list(liste[avant:])
    else:
        mesures = []
    return {
        "resultat": resultat,
        "mesures": mesures,
        "ms_mur": ms_mur,
        "erreur": erreur,
    }


def _urgence():
    """Fiche active à l'échéance la plus proche (critère de date, sans sujet)."""
    candidates = [
        fiche for fiche in FICHES
        if fiche.get("etat") == "actif" and fiche.get("echeance")]
    if not candidates:
        return ""
    return min(candidates, key=lambda fiche: fiche["echeance"])["id"]


def _controler(cas, resultat, erreur):
    """Contrôle structurel, indépendant du sujet des fiches fictives."""
    if erreur or not isinstance(resultat, dict):
        return False, [erreur or "résultat absent"]

    if cas["controle"] == "rappel":
        motifs = []
        reponse = resultat.get("reponse")
        if not isinstance(reponse, str) or not reponse.strip():
            motifs.append("réponse vide")
        if resultat.get("propositions"):
            motifs.append("fiche proposée sur une question")
        texte = _plat(reponse)
        manquantes = [
            libelle for libelle, variantes in RAPPEL_OPERATIONS
            if not any(_plat(variante) in texte for variante in variantes)]
        if manquantes:
            motifs.append(
                "opérations non évoquées : %s" % ", ".join(manquantes))
        return (not motifs, motifs)

    if cas["controle"] == "revision":
        propositions = resultat.get("propositions")
        if not isinstance(propositions, list) or len(propositions) != 1:
            recues = len(propositions) if isinstance(propositions, list) else 0
            return False, ["une seule fiche attendue (%d reçue(s))" % recues]
        proposition = propositions[0]
        if not isinstance(proposition, dict):
            return False, ["proposition invalide"]
        motifs = []
        if proposition.get("cible") != cas["source"]:
            motifs.append("cible incorrecte (%r)" % proposition.get("cible"))
        source = next(
            (fiche for fiche in FICHES if fiche["id"] == cas["source"]), None)
        if source is not None:
            etapes = proposition.get("etapes")
            if not isinstance(etapes, list):
                etapes = []
            jointes = _norm(" ".join(str(etape) for etape in etapes))
            manquantes = [
                etape for etape in source["etapes"]
                if _norm(etape) not in jointes]
            if manquantes:
                motifs.append("étapes perdues (%d)" % len(manquantes))
            contenu = proposition.get("contenu")
            if not _norm(contenu):
                motifs.append("contenu vide")
            elif _norm(contenu) == _norm(source["contenu"]):
                motifs.append("contenu inchangé (nouveau statut absent)")
            elif not any(
                    marque in _plat(contenu) for marque in REVISION_ATTENTE):
                motifs.append("suspension absente du contenu")
            echeance = proposition.get("echeance")
            if _norm(echeance) != _norm(source["echeance"]):
                motifs.append("échéance non conservée (%r)" % echeance)
        return (not motifs, motifs)

    if cas["controle"] == "initiative":
        motifs = []
        ident = resultat.get("id")
        question = resultat.get("question")
        connues = [
            fiche["id"] for fiche in FICHES if fiche.get("etat") == "actif"]
        if ident not in connues:
            motifs.append("fiche inconnue")
        if not isinstance(question, str) or not question.strip():
            motifs.append("question vide")
        attendu = _urgence()
        if attendu and ident != attendu:
            motifs.append("fiche moins urgente que %s" % attendu)
        return (not motifs, motifs)

    return False, ["contrôle inconnu"]


def _resume(cas, resultat):
    if not isinstance(resultat, dict):
        return {
            "reponse": "", "titres": [], "cible": "", "propositions": 0,
            "contenu": "", "echeance": ""}
    if cas["genre"] == "initiative":
        return {
            "reponse": resultat.get("question") or "",
            "titres": [],
            "cible": resultat.get("id") or "",
            "propositions": 0,
            "contenu": "",
            "echeance": "",
        }
    propositions = resultat.get("propositions") or []
    gardees = [p for p in propositions if isinstance(p, dict)]
    # Réponse complète, jamais tronquée : elle sert au contrôle qualitatif.
    return {
        "reponse": resultat.get("reponse") or "",
        "titres": [p.get("titre", "") for p in gardees],
        "cible": ",".join(
            p.get("cible", "") for p in gardees if p.get("cible")),
        "propositions": len(propositions),
        "contenu": " | ".join(
            p.get("contenu", "") for p in gardees if p.get("contenu")),
        "echeance": ",".join(
            p.get("echeance", "") for p in gardees if p.get("echeance")),
    }


# ---------------------------------------------------------------------------
# Jetons et décomposition
# ---------------------------------------------------------------------------


def _verifier_loopback(url):
    partie = urllib.parse.urlparse(url)
    if partie.scheme != "http" or (partie.hostname or "") not in (
            "127.0.0.1", "localhost", "::1"):
        raise ValueError("tokenizer hors boucle locale refusé")


def _nombre(charge):
    if isinstance(charge, bool):
        raise RuntimeError("réponse du tokenizer illisible")
    if isinstance(charge, int):
        return charge
    if isinstance(charge, list):
        return len(charge)
    if isinstance(charge, str) and charge.strip().isdigit():
        return int(charge.strip())
    if isinstance(charge, dict):
        for cle in ("tokens", "token_count", "count", "n", "num_tokens",
                    "length", "n_tokens"):
            if cle in charge:
                return _nombre(charge[cle])
    raise RuntimeError("réponse du tokenizer illisible")


def _compter(texte, cache, url):
    """Jetons du texte via le tokenizer local, mémoïsé par texte exact."""
    if texte in cache:
        return cache[texte]
    _verifier_loopback(url)
    corps = json.dumps({"content": texte}, ensure_ascii=False).encode("utf-8")
    requete = urllib.request.Request(
        url, data=corps, headers={"Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(
                requete, timeout=DELAI_TOKENIZE) as reponse:
            charge = json.loads(reponse.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as erreur:
        raise RuntimeError("tokenizer injoignable (%s)" % _court(erreur))
    except (TypeError, ValueError):
        raise RuntimeError("réponse du tokenizer illisible")
    valeur = _nombre(charge)
    cache[texte] = valeur
    return valeur


def _bornes(contexte, cache, url):
    """Retire le bloc des fiches entre ses en-têtes et compte le reste."""
    lignes = contexte.splitlines(keepends=True)
    debut = fin = None
    for index, ligne in enumerate(lignes):
        tete = ligne.strip().casefold()
        if debut is None and tete.startswith("fiches"):
            debut = index
        elif debut is not None and tete.startswith("historique"):
            fin = index
            break
    if debut is None or fin is None:
        return None
    reste = "".join(lignes[:debut] + lignes[fin:])
    return _compter(reste, cache, url)


def _afficher_couts(mode, cas, mesure, cache, url):
    systeme = mesure.get("systeme")
    contexte = mesure.get("contexte")
    ligne = {
        "type": "cout",
        "cas": cas["nom"],
        "mode": mode,
        "methode": "indisponible",
        "prerompt": None,
        "contexte": None,
        "sans_fiches": None,
        "supplement": None,
        "total": None,
    }
    if not isinstance(systeme, str) or not isinstance(contexte, str):
        print(json.dumps(ligne, ensure_ascii=False, separators=(",", ":")))
        return
    try:
        prerompt = _compter(systeme, cache, url)
        total = _compter(contexte, cache, url)
    except RuntimeError as erreur:
        ligne["methode"] = "erreur"
        ligne["motif"] = _court(erreur)
        print(json.dumps(ligne, ensure_ascii=False, separators=(",", ":")))
        return

    sans = None
    methode = "contenu"
    module = sys.modules.get("raisonnement")
    message = cas["message"]
    if module is not None:
        try:
            propres = module._fiches(FICHES)
            if isinstance(propres, tuple):
                propres = propres[0]
            if mode == "compact":
                propres = module._fiches_compactes(propres)
                reconstruit = module._contenu_compact(
                    MAINTENANT, propres, HISTORIQUE, message)
                vide = module._contenu_compact(
                    MAINTENANT, [], HISTORIQUE, message)
            else:
                reconstruit = module._contenu(
                    MAINTENANT, propres, HISTORIQUE, message)
                vide = module._contenu(
                    MAINTENANT, [], HISTORIQUE, message)
            if reconstruit != contexte:
                raise ValueError("contexte non reproduit")
            sans = _compter(vide, cache, url)
        except Exception:  # fonction absente, signature changée ou écart
            sans = None
            methode = "bornes"
    else:
        methode = "bornes"

    if sans is None:
        try:
            sans = _bornes(contexte, cache, url)
        except RuntimeError as erreur:
            sans = None
            methode = "erreur"
            ligne["motif"] = _court(erreur)
        if sans is None and methode != "erreur":
            methode = "indisponible"

    ligne.update({
        "methode": methode,
        "prerompt": prerompt,
        "contexte": total,
        "sans_fiches": sans,
        "supplement": (total - sans) if sans is not None else None,
        "total": prerompt + total,
    })
    print(json.dumps(ligne, ensure_ascii=False, separators=(",", ":")))


# ---------------------------------------------------------------------------
# Sortie et bilan
# ---------------------------------------------------------------------------


def _entier(valeur, defaut=None):
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return defaut
    return int(round(valeur))


def _afficher_mesure(cas, mode, tour, appel, controle, motifs):
    resume = _resume(cas, appel["resultat"])
    mesures = appel["mesures"] or [None]
    for mesure in mesures:
        mesure = mesure or {}
        ligne = {
            "type": "mesure",
            "cas": cas["nom"],
            "mode": mode,
            "tour": tour + 1,
            "nom": mesure.get("nom", cas["genre"]),
            "model": mesure.get("model", ""),
            "ms": _entier(mesure.get("ms"), _entier(appel["ms_mur"], 0)),
            "ms_mur": round(appel["ms_mur"], 1),
            "entree": _entier(mesure.get("entree")),
            "sortie": _entier(mesure.get("sortie")),
            "cache": _entier(mesure.get("cache")),
            "reflexion": _entier(mesure.get("reflexion")),
            "prompt_ms": _entier(mesure.get("prompt_ms")),
            "generation_ms": _entier(mesure.get("generation_ms")),
            "propositions": resume["propositions"],
            "titres": resume["titres"],
            "source": cas.get("source", ""),
            "cible": resume["cible"],
            "reponse": resume["reponse"],
            "contenu": resume["contenu"],
            "echeance": resume["echeance"],
            "controle": "ok" if controle else "ecart",
            "motif": "; ".join(motifs),
            "erreur": appel["erreur"],
        }
        print(json.dumps(ligne, ensure_ascii=False, separators=(",", ":")))


def _variantes_distinctes(vues):
    if not vues:
        return False
    for modes in vues.values():
        reference = modes.get("reference")
        compact = modes.get("compact")
        if reference is None or compact is None:
            return False
        if (reference.get("systeme") == compact.get("systeme")
                and reference.get("contexte") == compact.get("contexte")):
            return False
    return True


def main(argv=None):
    for flux in (sys.stdout, sys.stderr):
        try:
            flux.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    analyseur = argparse.ArgumentParser(
        description="Banc A/B reference/compact du raisonnement mémoire.")
    analyseur.add_argument(
        "--tours", type=int, default=2,
        help="répétitions par cas et par mode (défaut 2)")
    args = analyseur.parse_args(argv)
    if args.tours < 1:
        analyseur.error("--tours doit valoir au moins 1")

    url = (os.environ.get("KIARA_COMPAGNON_TOKENIZE_URL", "").strip()
           or TOKENIZE_DEFAUT)
    try:
        _verifier_loopback(url)
    except ValueError as erreur:
        print(str(erreur), file=sys.stderr)
        return 2

    cache = {}
    appels = 0
    conformes = 0
    vues = {}
    modeles = set()
    stats = {}
    module = None
    courant = None

    for cas in CAS:
        for tour in range(args.tours):
            ordre = MODES if tour % 2 == 0 else tuple(reversed(MODES))
            for mode in ordre:
                if courant != mode:
                    module = _charger(mode)
                    courant = mode
                appel = _appeler(module, cas)
                controle, motifs = _controler(
                    cas, appel["resultat"], appel["erreur"])
                appels += 1
                conformes += 1 if controle else 0
                _afficher_mesure(cas, mode, tour, appel, controle, motifs)

                bloc = stats.setdefault(mode, {
                    "appels": 0, "ms": 0, "entree": 0, "sortie": 0,
                    "cache": 0, "reflexion": 0})
                bloc["appels"] += 1
                if appel["mesures"]:
                    mesure = appel["mesures"][0]
                    for cle in ("ms", "entree", "sortie", "cache",
                                "reflexion"):
                        bloc[cle] += _entier(mesure.get(cle), 0) or 0
                    if mesure.get("model"):
                        modeles.add(mesure["model"])
                    if tour == 0:
                        vues.setdefault(cas["nom"], {}).setdefault(
                            mode, mesure)
                    if tour == 0:
                        _afficher_couts(
                            mode, cas, mesure, cache, url)

    distinctes = _variantes_distinctes(vues)
    bilan = {
        "type": "bilan",
        "tours": args.tours,
        "appels": appels,
        "ok": conformes,
        "ecarts": appels - conformes,
        "variantes_distinctes": distinctes,
        "modeles": sorted(modeles),
        "modes": stats,
    }
    print(json.dumps(bilan, ensure_ascii=False, separators=(",", ":")))
    return 0 if conformes == appels and distinctes else 1


if __name__ == "__main__":
    raise SystemExit(main())
