"""Build the French report from measured requests. This can run during a campaign."""
import json
import statistics
from pathlib import Path
from analyse import OUT,aggregate,rows


def render():
    results=aggregate()
    raw=list(rows())
    final=OUT/"qualification.json"
    lines=["# DeepSeek V4.1 Flash 1214 sur RTX 4080",
           "",
           "**État des mesures** — "+("Qualification terminée." if (OUT/"profils/selection.json").exists() else "Campagne en cours. Les tableaux évoluent à chaque série."),
           f"{len(raw)} requêtes Atomic enregistrées dans cette campagne, échauffements compris. Le fichier historique conserve séparément 26 mesures du fil précédent.",
           "",
           "## Génération avec DSpark compact",
           "",
           "Chaque cellule du criblage représente un seul appel, à température zéro, graine 17 et plafond de 192 tokens. Les mêmes trois prompts sont employés pour chaque réglage. Le nombre de threads indiqué est celui demandé au moteur. Les contrôles de confirmation figurent plus bas lorsqu’ils sont disponibles.",
           "",
           "| Threads demandés | Chat (t/s) | Code (t/s) | Raisonnement (t/s) |",
           "|---:|---:|---:|---:|"]
    for n in (2,4,6,8,10,12,14,16,20,24,28,32):
        sub={r["test"]:r["generation_med"] for r in results if r["profil"]==f"cpu{n}" and r["suite"]=="screen"}
        if sub:lines.append("| "+" | ".join([str(n)]+[str(sub.get(k,"—")) for k in ("chat","code","raisonnement")])+" |")
    lines+=["","![Débit individuel par prompt](threads.png)","","## Comparaisons répétées","","| Profil | Série | Prompt | Répétitions | Médiane (t/s) | Min–max | Écart-type | TTFT médian (s) |","|---|---|---|---:|---:|---:|---:|---:|"]
    for r in results:
        if r["n"]>=3:
            lines.append(f'| {r["profil"]} | {r["suite"]} | {r["test"]} | {r["n"]} | {r["generation_med"]} | {r["generation_min"]}–{r["generation_max"]} | {r["ecart_type"]} | {r["TTFT_s"]} |')
    lines+=["","## Interprétation et limites",
           "",
           "Au premier passage à huit threads, la RTX 4080 recevait environ 22,7 Go/s en chat et 26,95 Go/s en code pendant le décodage. La voie CPU, la vérification DSpark et les transferts s’exécutent en partie simultanément. Une utilisation GPU proche de 100 % ne permet pas de déduire le taux d’occupation arithmétique des SM. Les compteurs de temps de la mémoire GPU indiquent des périodes d’activité. Ils ne mesurent pas les octets de VRAM lus par les kernels.",
           "",
           "La ligne de fin du serveur nommée « expert cache hit » agrège dans ce worker les routes hors voie CPU, ce qui inclut des experts transférés. Le compteur interne STAT vram_hit calcule séparément les routes résidentes en retirant aussi les routes de la voie PCIe. Les compteurs cpu et pcie de STAT sont normalisés par token interne traité, ce qui diffère d’un token émis après acceptation DSpark.",
           "",
           "L’essai code à deux threads a coïncidé avec une inspection des métadonnées par llama.cpp. Il figure dans les mesures brutes et est exclu des tableaux comparatifs. Les autres moteurs doivent être mesurés dans une fenêtre séparée. Les variations de VRAM libre au chargement affectent le placement. Le criblage conserve la calibration de transfert du moteur entre les lancements. Les confirmations la désactivent pour repartir de conditions connues.",
           "",
           "Les réponses du criblage peuvent atteindre le plafond de génération. Le contrôle qualité doit porter sur les sorties complètes du lot réservé et sur les divergences avec le modèle cible. Les prompts dits de raisonnement du criblage posent un problème d’ordonnancement avec le mode de réflexion désactivé. Le lot réservé active également le mode de réflexion pour son problème de calcul.",
           "",
           "## Reproduction et données",
           "",
           "Depuis le dossier de l’étude avec le Python de E:/Maya/.venv, exécuter `python -B campagne.py cpu8 confirmation` pour trois passages par prompt ou `python -B campagne.py cpu8 prefill=512,2048` pour les préfixes froids puis prolongés. Les services locaux et les poids indiqués dans le profil initial sont nécessaires. Le script suspend temporairement Qwen via le lanceur et le recharge en sortie. `analyse.py` produit le CSV. `graphique.ps1` produit la courbe.",
           "",
           "[Source et réglages du moteur](MOTEUR.md) · [Autres moteurs et matériel](MATERIEL-ET-MOTEURS.md) · [Mesures par requête](mesures.jsonl) · [Comparatif CSV](comparatif.csv) · [Compteurs internes horodatés](telemetrie.jsonl) · [Placement des experts](placement.jsonl) · [Topologie CPU](topologie.json) · [Mesures antérieures](historique.jsonl)"]
    from synthese import sections
    lines.extend(sections(raw,results))
    if final.exists():
        finalist=json.loads(final.read_text())["finalist"]
        pick=lambda p,s:{r["test"]:r for r in results if r["profil"]==p and r["suite"]==s}
        base=pick("cpu8","confirmation")
        best=pick(finalist,"confirmation")
        stable=pick(finalist,"stabilite")
        pre=pick(finalist,"prefill")
        summary=["","## Réglage conseillé sur ce poste","",f"Le meilleur débit équilibré confirmé est celui du profil `{finalist}`. Sur cette machine, le réglage combine 12 threads de calcul, 32 lecteurs Engram, DSpark compact et une fraction de 0,5 du budget VRAM disponible pour les experts. Le tableau compare les mêmes trois prompts et trois répétitions par profil.","",
                 "| Prompt | Référence 8 threads | Profil retenu | Gain de la médiane | Après rechargement du profil retenu |","|---|---:|---:|---:|---:|"]
        for label in ("chat","code","raisonnement"):
            b=base[label]["generation_med"]
            f=best[label]["generation_med"]
            summary.append(f'| {label} | {b:.1f} t/s | {f:.1f} t/s | {(f/b-1)*100:+.1f} % | {stable.get(label,{}).get("generation_med","—")} t/s |')
        summary+=["","La première répétition de code du profil retenu est descendue à 10,2 tokens/s lors de la confirmation. La médiane décrit les passages typiques de ce lot. Le nouveau chargement donne une mesure indépendante de cette variabilité.",""]
        if "prefill-30000-first" in pre:
            a,b=pre["prefill-30000-first"],pre["prefill-30000-prefix"]
            summary+=[f'À 30 000 tokens, le premier token arrive en {a["TTFT_s"]:.1f} s en médiane avec le cache de contexte vide, puis en {b["TTFT_s"]:.1f} s après prolongation du document ({b["cache_tokens"]:.0f} tokens réutilisés). Les caches des fichiers et des experts peuvent être chauds.',""]
        summary+=["**Évolution matérielle.** Je conserverais la RTX 4080 et ce profil logiciel pour DeepSeek. Le trafic PCIe déjà mesuré, le faible nombre d’experts résidents et les résultats du mode CPU rendent une hausse du nombre de threads insuffisante. Pour un achat destiné au débit de DeepSeek, je privilégierais un GPU pris en charge avec davantage de VRAM et une liaison large. Les chiffres disponibles ne justifient pas un achat de V100 ou de 5060 Ti pour accélérer ce modèle sur cette carte mère. Pour deux modèles simultanés, une carte dédiée à chacun répond à un autre besoin. [Scénarios et limites par matériel](MATERIEL-ET-MOTEURS.md)",""]
        lines[4:4]=summary
    (OUT/"RAPPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    render()
