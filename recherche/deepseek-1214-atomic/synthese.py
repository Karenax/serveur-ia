import csv
import json
import statistics
from analyse import OUT


def sections(records,results):
    data=["","## Répartition et bus PCIe","","| Profil, prompt de code | Débit (t/s) | Entrant (Go/s) | Sortant (Go/s) | Go entrants par token | W GPU |",
          "|---|---:|---:|---:|---:|---:|"]
    for r in results:
        if r["test"]=="code" and r["suite"] in ("screen","confirmation","repartition") and r["RX_Go_s"] is not None:
            data.append(f'| {r["profil"]} ({r["suite"]}) | {r["generation_med"]} | {r["RX_Go_s"]} | {r["TX_Go_s"]} | {r["RX_Go_s"]/r["generation_med"]:.2f} | {r["puissance_GPU_W"]} |')
    data+=["","Les échantillons NVML commencent après le premier fragment de sortie, avec 250 ms de marge. Le calcul du trafic entrant par token divise le débit échantillonné de l’ensemble du périphérique par le débit de génération. Le relevé à huit threads, DSpark compact, estime environ 1,63 Go par token sur le code. L’arrêt de la voie de transfert porte le temps par token de 60,6 à 125 ms et laisse environ 0,10 Go/s de trafic entrant. Le coût inclut le changement de placement induit par la désactivation de cette voie.",
           "","Le passage à 12 threads sur le code consomme environ 1,39 Go reçus par token, soit 27,13 Go/s à 19,5 tokens/s. Si le volume par token restait identique, la capacité théorique unidirectionnelle du PCIe 4.0 ×16 limiterait le débit à environ 22,6 tokens/s même avec un CPU plus rapide. Une plus grande VRAM ou une voie CPU plus performante peut modifier ce volume, d’où l’intérêt de comparer les routes plutôt que de multiplier le débit par le nombre de cœurs.",
           "","Le compteur CPU de Windows est global pour le système dans les échantillons par processeur logique. Le compteur processus est exprimé sur une base de 100 % par processeur logique. La puissance mesurée correspond au GPU seul. Aucun compteur matériel de puissance CPU, de trafic DDR par canal ou d’occupation des unités arithmétiques par kernel n’a été validé sur ce poste."]
    bw=OUT/"bande-passante.csv"
    if bw.exists():
        with bw.open() as f:samples=list(csv.DictReader(f))
        data+=["","## Bande passante RAM utile","","| Threads | Triade médiane (Go/s), après échauffement |","|---:|---:|"]
        for n in (1,4,8,16,32):
            vals=[float(r["useful_GB_s"]) for r in samples if int(r["threads"])==n and int(r["rep"])>0]
            if vals:data.append(f"| {n} | {statistics.median(vals):.2f} |")
        data+=["","Ces mesures de la triade, réalisées hors inférence Atomic avec 768 Mio de tableaux, caractérisent le système entier. Elles constituent un point de comparaison pour les experts en RAM. La répartition instantanée des octets entre les huit canaux reste inconnue."]
    pre=[r for r in results if r["suite"]=="prefill"]
    if pre:
        data+=["","## Préfill mesuré et réemploi du préfixe","",
               "| Profil | Prompt | n | Tokens en cache | Préfill médian (t/s) | TTFT médian (s) | Génération (t/s) |","|---|---|---:|---:|---:|---:|---:|"]
        for r in pre:
            data.append(f'| {r["profil"]} | {r["test"]} | {r["n"]} | {r["cache_tokens"]} | {r["prefill_med"] or "—"} | {r["TTFT_s"]} | {r["generation_med"]} |')
        data+=["","![Préfill mesuré en fonction de la longueur](prefill.png)","","Le débit du préfill porte sur les tokens effectivement évalués. Pour un préfixe repris, le TTFT et le nombre de tokens réutilisés donnent une comparaison plus informative qu’un nombre de tokens par seconde sur quelques tokens résiduels."]
    co=OUT/"cohabitation.json"
    if co.exists():
        dual=json.loads(co.read_text())
        data+=["","## Cohabitation","",dual.get("limite","Chargement des deux modèles essayé avec les profils isolés. Les débits individuels sont enregistrés séparément dans le fichier brut."),"","[Mesures de cohabitation](cohabitation.json)"]
        if "essai_contexte_initial" in dual:
            data+=["","Avec le contexte habituel Qwen à 524 288 et une réserve demandée de 8 192 Mio, il restait 5 477 Mio sur la RTX 4080 avant chargement de DeepSeek. Un second essai a utilisé des configurations isolées avec 32 768 tokens de contexte Qwen, 1 024 cellules KV résidentes et MTP Qwen actif. Le profil de production est restauré après chaque essai."]
        for key,val in dual.items():
            if not isinstance(val,dict) or not val.get("replies"):continue
            samples=val["samples"]
            series={}
            for entry in val["replies"]:
                for m,reply in (entry.items() if key=="simultaneous" else [(key,entry)]):
                    series.setdefault(m,[]).append(reply["timings"]["predicted_per_second"])
            rates=", ".join(f"{m} {statistics.median(v):.1f} t/s" for m,v in series.items())
            data+=["",f'{key} — {rates}. Charge CPU médiane {statistics.median(s["cpu_pct"] for s in samples):.0f} %, RAM disponible minimale {min(s["available_ram"] for s in samples)/2**30:.1f} Gio, trafic PCIe entrant médian {statistics.median(s["rx_KiB_s"] for s in samples)*1024/1e9:.1f} Go/s.']
    qa=OUT/"qualite.json"
    if qa.exists():
        checks=json.loads(qa.read_text(encoding="utf-8"))
        data+=["","## Contrôle des réponses réservées","","| Profil | Vérification du code | Heures et écart retrouvés | Sorties arrêtées par la limite |","|---|---|---:|---:|"]
        for profile in sorted({c["profil"] for c in checks}):
            group=[c for c in checks if c["profil"]==profile]
            codes=", ".join(sorted({c.get("fonction","sortie vide") for c in group if c["test"]=="code"}))
            correct=sum(c.get("heures_et_ecart",False) for c in group)
            data.append(f'| {profile} | {codes} | {correct}/3 | {sum(c["fin"]=="length" for c in group)}/{len(group)} |')
        data+=["","Le contrôle fonctionnel de code emploie sept entrées indépendantes pour la fonction de préfixe commun. Le contrôle numérique recherche 21 h 27, 20 h 42 et un écart de 45 minutes. Les résultats détaillés permettent également de vérifier les réponses tronquées ou différentes du décodage sans drafter. [Vérifications](qualite.json)"]
    selection=OUT/"profils/selection.json"
    if selection.exists():
        s=json.loads(selection.read_text(encoding="utf-8"))
        data+=["","## Profils retenus","",f'**Performance maximale.** {s["performance"]}, sélection par moyenne harmonique des trois débits médians confirmés. [Profil](profils/performance-maximale.json)',
               "",f'**Usage quotidien.** {s["quotidien"]}, consommation GPU par token la plus basse parmi les candidats confirmés à au moins 95 % du meilleur débit équilibré. [Profil](profils/usage-quotidien.json)',
               "",f'**Multi-agents.** {s["multi_agents"]} [Profil](profils/multi-agents.json)']
    if (OUT/"qualification.json").exists():
        finalist=json.loads((OUT/"qualification.json").read_text())["finalist"]
        data+=["","## Compteurs du profil confirmé","","Médianes des trois appels par prompt. Les routes CPU et PCIe sont exprimées par token interne traité. L’acceptation DSpark rapporte les propositions acceptées aux propositions émises. La dernière colonne rapporte les propositions acceptées aux étapes spéculatives.","",
               "| Prompt | Routes résidentes VRAM | Routes CPU | Routes PCIe | Engram (ms/token interne) | DSpark accepté | Acceptés/étape |",
               "|---|---:|---:|---:|---:|---:|---:|"]
        for label in ("chat","code","raisonnement"):
            group=[r for r in records if r["profile"]==finalist and r.get("suite")=="confirmation" and r["test"]==label]
            def value(key,denominator=None,factor=1):
                vals=[]
                for r in group:
                    c=r.get("counters",{})
                    den=c.get(denominator) if denominator else 1
                    if c.get(key) is not None and den:vals.append(factor*c[key]/den)
                return f"{statistics.median(vals):.2f}" if vals else "—"
            cells=[value("vram_hit",factor=100)+" %",value("cpu"),value("pcie"),value("engram_ms"),value("draft_acc","draft_off",100)+" %",value("draft_acc","draft_rounds")]
            data.append("| "+" | ".join([label,*cells])+" |")
        data+=["","## Mémoire du worker pendant la confirmation","","| Prompt | Mémoire privée médiane (Gio) | Ensemble résident médian (Gio) | Minimum RAM disponible (Gio) |","|---|---:|---:|---:|"]
        for label in ("chat","code","raisonnement"):
            samples=[sample for r in records if r["profile"]==finalist and r.get("suite")=="confirmation" and r["test"]==label for sample in r["samples"]]
            if samples:
                data.append(f'| {label} | {statistics.median(s["private"] for s in samples)/2**30:.1f} | {statistics.median(s["working_set"] for s in samples)/2**30:.1f} | {min(s["available"] for s in samples)/2**30:.1f} |')
        data+=["","La mémoire privée engagée peut dépasser l’ensemble résident. Les fichiers mappés et les pages épinglées peuvent apparaître dans plusieurs vues. Ces valeurs ne s’additionnent pas."]
    ll=OUT/"llama.json"
    if ll.exists():
        trial=json.loads(ll.read_text(encoding="utf-8"))
        detail=(f'Préfill à {trial["prefill_tok_s"]:.1f} tokens/s et génération à {trial["decode_tok_s"]:.1f} tokens/s.' if "decode_tok_s" in trial else
                f'Le test a atteint sa limite de {trial["timeout_s"]} secondes.' if "timeout_s" in trial else f'Le processus a terminé avec le code {trial.get("returncode")}.')
        data+=["","## Comparaison llama.cpp","","Les sept shards et les identifiants de tokens du prompt de code ont été passés au binaire b13382. "+detail+" [Résultat et diagnostic](llama.json)"]
    if selection.exists():
        data+=["","## Décisions après les derniers essais","",
               "- La répartition automatique reste préférable. Sur le code à huit threads, les deux répartitions forcées ont donné 8,0 et 7,8 t/s en médiane. Le profil de référence à huit threads atteint 18,3 t/s lors de la confirmation. Le mode de calcul CPU et le mapping des experts avec cache de 64 Go ont donné respectivement 8,0 et 10,1 t/s.",
               "- À 2 048 tokens, une fin de préfixe de 64 tokens au lieu de 512 a permis de réutiliser 1 984 tokens au lieu de 1 536. Le TTFT médian sur prolongation est passé de 3,91 à 3,16 s. Le premier passage a pris 6,16 s contre 5,99 s. La valeur par défaut est conservée dans les profils livrés, car le réglage court a seulement été essayé à cette longueur.",
               "- L’échantillonnage local par requête donne 15,9 t/s activé et 15,6 t/s désactivé sur le chat, trois répétitions par mode. Les collecteurs externes restent actifs dans les deux cas. Cette mesure ne quantifie donc pas leur propre coût.",
               "- Le contrôle indépendant des fonctions de préfixe commun a réussi sur sept entrées pour les neuf fonctions générées. Les neuf réponses de calcul comportaient les deux heures et leur écart. Le texte exact variait entre générations avec et sans brouillon. Ces contrôles portent sur trois tâches réservées.",
               "- Le serveur Qwen standard a été rechargé avec le contexte habituel et a produit une réponse par API. La requête réelle à EmbeddingGemma 2 a renvoyé un vecteur de 768 dimensions sur la P2200. DeepSeek a été arrêté après la recette simultanée pour rendre la RTX 4080 au profil Qwen de production. [Contrôle Qwen](services-restaures.json) · [Contrôle EG2](eg2.json)"]
    return data
