# Applications, expériences et preuves

Le fonctionnement actuel est décrit dans [ARCHITECTURE-ACTUELLE.md](ARCHITECTURE-ACTUELLE.md)
et le [contexte de reprise](CONTEXTE-PROJET.md).
Les versions des moteurs et leurs chemins sont décrits dans
[l’inventaire des dépendances](dependances/README.md). Les documents datés
retracent les essais et les livraisons de leur époque.

## Retrouver les originaux d’octobre 2026

Les six documents ci-dessous décrivent des versions remplacées. Le dépôt les
conserve dans la révision `a260904bbe63ccf41b44d7012b68391cbeb20eae`.
Les chemins des anciens journaux mentionnés dans ces documents correspondent
à leur environnement d’origine. Leur présence sur le NAS reste à vérifier.

- Agent avant l’audit de sécurité du 22 octobre — [contexte](https://github.com/Karenax/serveur-ia/blob/a260904bbe63ccf41b44d7012b68391cbeb20eae/agent/docs/history/PROJECT_CONTEXT_BEFORE_SECURITY_20261022.md) · [guide du serveur](https://github.com/Karenax/serveur-ia/blob/a260904bbe63ccf41b44d7012b68391cbeb20eae/agent/docs/history/README_BACKEND_BEFORE_SECURITY_20261022.md) · [guide général](https://github.com/Karenax/serveur-ia/blob/a260904bbe63ccf41b44d7012b68391cbeb20eae/agent/docs/history/README_BEFORE_SECURITY_20261022.md)
- [Notes de version Strata 0.2.2](https://github.com/Karenax/serveur-ia/blob/a260904bbe63ccf41b44d7012b68391cbeb20eae/recherche/strata-0.2.3.1-20261023/v0.2.2.md)
- [Documentation GPU utilisée pour l’étude DeepSeek](https://github.com/Karenax/serveur-ia/blob/a260904bbe63ccf41b44d7012b68391cbeb20eae/analyses/2026-10-24-deepseek/sources/strata-docs_OLDER_GPUS.md) — [empreinte de collecte](analyses/2026-10-24-deepseek/sources.json)
- [Plan avant intégration de l’assistant](https://github.com/Karenax/serveur-ia/blob/a260904bbe63ccf41b44d7012b68391cbeb20eae/maintenance/2026-10-25-assistant-integration/avant/PLAN-INTEGRATION-ASSISTANT-KIARA.md) — [empreinte avant intervention](maintenance/2026-10-25-assistant-integration/avant/manifest.json)

Pour extraire une copie sans modifier le projet, ouvrir PowerShell à la racine
du dépôt. Remplacer le chemin de l’exemple par celui qui suit la révision
dans le lien du document. Comparer le SHA-256 au manifeste correspondant
lorsqu’il existe.

```powershell
$chemin = 'maintenance/2026-10-25-assistant-integration/avant/PLAN-INTEGRATION-ASSISTANT-KIARA.md'
$sortie = Join-Path 'D:\temp' ([guid]::NewGuid().ToString() + '.md')
python -B -c "import pathlib, subprocess, sys; pathlib.Path(sys.argv[1]).write_bytes(subprocess.check_output(['git', 'show', sys.argv[2]]))" "$sortie" "a260904bbe63ccf41b44d7012b68391cbeb20eae:$chemin"
if ($LASTEXITCODE -eq 0) { Get-FileHash -LiteralPath $sortie -Algorithm SHA256 }
```

## Archives de publication

Les archives de publication et de reprise se trouvent dans le partage
`\\DS218\home\Sauvegarde\Serveur IA\Archives-et-preuves`.

Les deux éditions actives du Bureau Kiara sont **Bureau Pilote** et
**Production**. Conserver un seul point de retour opérationnel, celui de
la dernière livraison applicable. Le point de retour contient les artefacts
et les scripts nécessaires pour remettre cette version en service.
Les versions antérieures relèvent de l’historique des livraisons.

Après une recette ou une publication, inventorier les copies de travail
et leurs usages. Retirer les compilations, caches, profils fictifs et
copies reconstructibles devenus inutiles. Conserver les sources dans le
projet et archiver les éléments nécessaires à l’installation ou au retour
arrière. Vérifier la copie NAS avant de retirer son original local.
Les captures, journaux et rapports des tests réussis restent temporaires.
Un journal d’échec reste utile le temps du diagnostic. Le compte rendu du
travail suffit pour communiquer le résultat des tests.

Le dossier `2026-12-08-Kiara-4.0.47` contient l’installateur, le manifeste
signé, les sources et le bundle du portail, ainsi que les preuves de
recette de Réunions et de production après bascule.
Le dossier `2026-12-06-Kiara-4.0.42` contient l’installateur, le manifeste
signé, les sources, les contrôles des 16 rubriques et du cadran, ainsi que
`preuves-production-4.0.42.zip` avec les résultats de la bascule.
Le dossier `2026-12-06-Kiara-4.0.41` contient l’installateur, le manifeste
signé, les sources de la livraison, les captures WebView2 et les preuves de
bascule et d’affichage dans le portail privé.
Le dossier `2026-12-06-Kiara-4.0.40` contient l’installateur signé par le
manifeste du canal, les preuves de bascule et les contrôles d’EG2 avant et après.
Le dossier `2026-12-05-kiara-production-4.0.39` contient l’installateur, son
manifeste signé et les preuves ComfyUI, Mermaid et EG2. Le dossier
`2026-12-05-kiara-mermaid-bureau-pilote` contient les preuves de recette,
dont les contrôles du sélecteur de réflexion et le rappel documentaire.
Le dossier `2026-12-06-Kiara-Bureau-Pilote-explorateur` contient les captures
WebView2 de **Mes fichiers**, le résultat des transferts de recette et les copies
de retour du relais et du pont WireGuard du pilote.
Les lots déplacés depuis E: se trouvent sous `E-Kiara`. Les preuves et anciennes
publications retirées de D: le 4 décembre se trouvent sous `Tri-D-20261204`,
avec leurs manifestes SHA-256. Les fichiers individuels sont sous `Fichiers` et
les lots de construction sont conservés dans des archives ZIP.
La copie de secours du modèle Qwen de décembre et ses
empreintes SHA-256 sont dans `Tri-D-20261204\Modeles-secours-Qwen` et
`Tri-D-20261204\modeles-secours-qwen-verifies.json`.
Pour rejouer une recette, vérifier les empreintes des archives et consacrer un
dossier sous `D:\temp` aux extractions et aux résultats temporaires.

Les dossiers archivés de `D:\KRecette` se trouvent sous `KRecette-20261204`
dans ce partage. Le fichier `RESTAURATION.md` et le plan des lots expliquent
comment rétablir localement les chemins des procédures historiques.

| Emplacement | Rôle |
| --- | --- |
| `dependances/` | Serveur Python 0.1.43.1 corrigé, références des moteurs et patchs historiques. Le [manifeste de restauration Strata](dependances/strata-recovery.json) épingle les archives binaires. |
| [Guide de l’assistant](GUIDE-ASSISTANT-KIARA.md) | Utilisation de la mémoire, des actions vocales, rappels, bilans, images et activation expérimentale |
| [Intégration du 25 octobre](maintenance/2026-10-25-assistant-integration/README.md) | Serveur/Windows 3.5.52, Android 1.0.23/code 24 ; tests, publication, sauvegarde et limites matérielles |
| `recherche/` | Sources adaptées, protocoles et résultats d’exploration des moteurs |
| `preuves/` | Validations des livraisons antérieures, fixtures et captures |
| `audits/2026-10-12/` | Audit initial, corrections, régressions, volumes et publication |
| `audits/2026-10-13-wireguard/` | Correction des profils LAN, tests de connexion et conservation des clés |
| `maintenance/2026-10-13-ip-fixe/` | Configuration Windows persistante sur 192.168.1.41 et validation WireGuard/HTTPS |
| `maintenance/2026-10-13-contexte/` | État des services et configurations recoupé lors de la mise à jour du contexte |
| `maintenance/legacy-20261012/` | Anciens générateurs déplacés et neutralisés par le suffixe `.txt` |
| [Historique avant l’audit d’octobre](analyses/historique/HISTORIQUE-PROJET-AVANT-AUDIT-20261012.md) | Ancien contexte complet, décisions et chronologie |

Les preuves Hermes, voix, EG2 et des lots 0–4/6–8 restent des références de validation.
Leurs numéros de versions décrivent la livraison testée à l’époque. Ils ne remplacent
pas la version actuelle du contexte et des manifestes. Les expérimentations GPU
restent traçables ; aucune suppression générale n’a été appliquée à leurs résultats.
