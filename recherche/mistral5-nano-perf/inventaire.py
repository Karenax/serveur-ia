"""Inventaire des en-tetes GGUF NemoChonk Nano (aucun poids lu).

Lit uniquement l'en-tete (metadonnees + table des tenseurs) des artefacts NemoChonk
places sous H:\\Maya-data\\models, avec E:\\Maya\\tools\\gguf_reader.py (GGUFFile,
TensorInfo.expected_bytes). Les octets des tenseurs sont deduits de la geometrie de
bloc du type ggml, jamais lus sur le disque.

Sorties (dans le dossier de ce script) :
  inventaire-tensors.csv    un tenseur par ligne : nom, dimensions, type, octets, famille
  inventaire-familles.csv   tenseurs et octets par profil, famille et type
  inventaire-comparatif.csv noms normalises (forme) presents dans chaque profil, types et formes
  inventaire-resume.json    totaux, metadonnees retenues et controle des octets par fichier

usage: python inventaire.py [--root H:\\Maya-data\\models] [--out DOSSIER]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

MAYA = Path(r"E:\Maya")
OUT = Path(__file__).resolve().parent

# Le lecteur de reference de Maya : en-tete seul, sans ggml ni gguf-py.
sys.path.insert(0, str(MAYA / "tools"))
from gguf_reader import GGUFFile  # noqa: E402

# Profils demandes : deux shards pour L, M et Unsloth UD-Q8_K_XL, un seul pour le MTP separe.
PROFILS = {
    "Maya-L": ("NemoChonk-Nano-95B-A7B-Preview-Maya-GGUF", "Maya-L", "*.gguf"),
    "Maya-M": ("NemoChonk-Nano-95B-A7B-Preview-Maya-GGUF", "Maya-M", "*.gguf"),
    "Unsloth-UD-Q8_K_XL": ("Unsloth-NemoChonk-Nano-95B-A7B-Preview-GGUF", "UD-Q8_K_XL", "*.gguf"),
    "Unsloth-MTP-Q8_0": ("Unsloth-NemoChonk-Nano-95B-A7B-Preview-GGUF", ".", "mtp-*.gguf"),
}

COLONNES = ["profil", "fichier", "shard", "nom", "dimensions", "type", "octets",
            "elements", "famille", "sous_famille"]

# Metadonnees retenues pour le resume (le reste : licence, template, vocabulaire, volumineux).
META = ["general.architecture", "general.name", "general.finetune", "general.quantized_by",
        "general.file_type", "general.size_label", "split.no", "split.count", "split.tensors.count",
        "nemochonk.block_count", "nemochonk.context_length", "nemochonk.embedding_length",
        "nemochonk.feed_forward_length", "nemochonk.expert_count", "nemochonk.expert_used_count",
        "nemochonk.expert_shared_count", "nemochonk.expert_feed_forward_length", "nemochonk.vocab_size",
        "nemochonk.attention.head_count", "nemochonk.attention.head_count_kv",
        "nemochonk.hybrid_layer_pattern", "nemochonk.format_note",
        "tokenizer.ggml.pre", "tokenizer.ggml.model", "tokenizer.ggml.bos_token_id",
        "tokenizer.ggml.eos_token_id"]

INDEX = re.compile(r"^(blk|layers|mtp_layers)\.(\d+)\.")


def famille(nom: str, couche: int | None, blocs: int | None) -> tuple[str, str, str | None]:
    """(famille, sous-famille, signature) d'un tenseur, d'apres son nom et son bloc.

    Les deux conventions de nommage coexistent : Maya ecrit `layers.N.attention...`,
    `layers.N.experts.w1` et `mtp_layers.0...` ; Unsloth ecrit `blk.N.attn_q...`,
    `blk.N.ffn_up_exps` et un bloc MTP separe `blk.40.nextn...`.
    """
    m = INDEX.match(nom)
    prefixe = m.group(1) if m else ""
    mtp = prefixe == "mtp_layers" or "nextn." in nom or \
        (prefixe == "blk" and couche is not None and blocs is not None and couche >= blocs)
    reste = INDEX.sub("", nom) if m else nom
    signature = ("mtp:" if mtp else "") + reste

    bas = reste.lower()
    if nom.startswith(("tok_embeddings.", "token_embd.")):
        return "embedding", "entree", signature
    if nom.startswith(("output.", "lm_head.")):
        return "output_head", "logits", signature
    if "indexer" in bas:
        return "indexer", "dsa", signature
    if "shared_experts" in bas or "shexp" in bas:
        return "shared_experts", "expert_partage", signature
    if any(k in bas for k in ("ffn_up_exps", "ffn_down_exps", "experts.w1", "experts.w2",
                              "routed_expert_", "ffn_latent_down", "ffn_latent_up")):
        if "shexp" in bas:
            return "shared_experts", "expert_partage", signature
        return "routed_experts", "expert_routé", signature
    if any(k in bas for k in ("ffn_gate_inp", "exp_probs_b", "gate.weight", "router_biases")):
        return "router", "routeur", signature
    if any(k in bas for k in ("ffn.ffn.w1", "ffn.ffn.w2", "ffn_up.", "ffn_down.")):
        return "dense_ffn", "ffn_dense", signature
    if any(k in bas for k in ("ssm_", "conv1d", "w_beta", "w_decay", "wo_gate", "a_log", "dt_bias")):
        return "ssm_gdn", "gated_deltanet", signature
    if "attn" in bas or "attention" in bas:
        return "attention", "attention", signature
    if any(k in bas for k in ("hc_", "connection", "wide_residual", "shortcut_moe")):
        return "hyper_connection", "residu", signature
    if "norm" in bas:
        return "norm", "normalisation", signature
    if "nextn." in bas or "mtp" in bas:
        return "mtp", "draft", signature
    return "autre", "divers", signature


def fichiers(racine: Path, profil: str) -> list[Path]:
    dossier, sous, motif = PROFILS[profil]
    base = racine / dossier / sous
    return sorted(p for p in base.glob(motif) if p.is_file())


def lire(chemin: Path, profil: str) -> tuple[list[dict], dict]:
    g = GGUFFile(chemin)
    blocs = g.metadata.get("nemochonk.block_count")
    blocs = int(blocs) if isinstance(blocs, int) else None
    lignes = []
    for t in g.tensors:
        m = INDEX.match(t.name)
        couche = int(m.group(2)) if m else None
        fam, sous, sig = famille(t.name, couche, blocs)
        octets = t.expected_bytes()
        lignes.append(dict(profil=profil, fichier=chemin.name,
                           shard=str(g.metadata.get("split.no", "")), nom=t.name,
                           dimensions="x".join(str(d) for d in t.shape if d != 1) or "1",
                           type=t.type_name, octets="" if octets is None else octets,
                           elements=t.elements, famille=fam, sous_famille=sous,
                           signature=sig, couche=couche))
    meta = {k: g.metadata[k] for k in META if k in g.metadata}
    meta["_fichier"] = chemin.name
    meta["_octets_fichier"] = chemin.stat().st_size
    meta["_tenseurs"] = len(lignes)
    meta["_blocs"] = blocs
    return lignes, meta


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=Path(r"H:\Maya-data\models"))
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    par_famille: dict[tuple[str, str, str], list[int]] = defaultdict(lambda: [0, 0])
    comparatif: dict[str, dict] = {}
    resume = {"root": str(args.root), "profils": {}}
    total_lignes: list[dict] = []

    for profil in PROFILS:
        fichiers_profil = fichiers(args.root, profil)
        if not fichiers_profil:
            print(f"{profil}: aucun GGUF trouve sous {args.root}", flush=True)
            continue
        lignes_profil: list[dict] = []
        metas = []
        for chemin in fichiers_profil:
            lignes, meta = lire(chemin, profil)
            lignes_profil.extend(lignes)
            metas.append(meta)
            total_lignes.extend(lignes)

        octets = sum(l["octets"] for l in lignes_profil if l["octets"] != "")
        types = Counter(l["type"] for l in lignes_profil)
        for l in lignes_profil:
            cle = (profil, l["famille"], l["type"])
            par_famille[cle][0] += 1
            par_famille[cle][1] += l["octets"] if l["octets"] != "" else 0
            entree = comparatif.setdefault(l["signature"], {"profils": defaultdict(list)})
            entree["profils"][profil].append((l["type"], l["dimensions"],
                                              l["octets"] if l["octets"] != "" else 0))

        resume["profils"][profil] = {
            "fichiers": [m["_fichier"] for m in metas],
            "tenseurs": len(lignes_profil),
            "octets_tenseurs": octets,
            "octets_fichiers": sum(m["_octets_fichier"] for m in metas),
            "types": dict(types.most_common()),
            "familles": dict(Counter(l["famille"] for l in lignes_profil).most_common()),
            "metadonnees": metas,
        }
        print(f"{profil}: {len(fichiers_profil)} fichier(s), {len(lignes_profil)} tenseurs, "
              f"{octets / 2**30:.2f} Gio de tenseurs, types {dict(types.most_common())}", flush=True)

    with (args.out / "inventaire-tensors.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLONNES, delimiter=";")
        writer.writeheader()
        for l in total_lignes:
            writer.writerow({k: l[k] for k in COLONNES})

    with (args.out / "inventaire-familles.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["profil", "famille", "type", "tenseurs", "octets"])
        totals: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
        for (profil, fam, typ), (n, b) in sorted(par_famille.items()):
            writer.writerow([profil, fam, typ, n, b])
            totals[(profil, fam)][0] += n
            totals[(profil, fam)][1] += b
        for (profil, fam), (n, b) in sorted(totals.items()):
            writer.writerow([profil, fam, "*", n, b])

    profils = list(PROFILS)
    with (args.out / "inventaire-comparatif.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["signature", *[f"present_{p}" for p in profils],
                         *[f"type_{p}" for p in profils],
                         *[f"octets_{p}" for p in profils], "formes"])
        for sig in sorted(comparatif):
            entree = comparatif[sig]["profils"]
            types = {p: ",".join(sorted({t for t, _, _ in entree.get(p, [])})) for p in profils}
            octets = {p: sum(b for _, _, b in entree.get(p, [])) for p in profils}
            formes = sorted({d for p in profils for _, d, _ in entree.get(p, [])})
            writer.writerow([sig, *[1 if p in entree else 0 for p in profils],
                             *[types[p] for p in profils], *[octets[p] for p in profils],
                             "|".join(formes)])

    (args.out / "inventaire-resume.json").write_text(
        json.dumps(resume, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    print("Ecrit : inventaire-tensors.csv, inventaire-familles.csv, "
          "inventaire-comparatif.csv, inventaire-resume.json dans " + str(args.out), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
