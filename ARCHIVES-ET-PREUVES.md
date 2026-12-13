# Applications, expériences et preuves

Le fonctionnement actuel est décrit dans [ARCHITECTURE-ACTUELLE.md](ARCHITECTURE-ACTUELLE.md)
et le [contexte de reprise](CONTEXTE-PROJET.md).
Les sources utilisées par les builds sont `lanceur`, `client-qwen`, `client-android`
et `client-voice`. Le moteur de production est Strata officiel **0.1.56 CUDA 12.9**.
Le champ `exe` de `lanceur/reglages.json` indique son emplacement sur le poste.
Le serveur Python corrigé et l’encodeur sont conservés dans
`dependances/strata-0.1.43.1`.
Les dossiers d’expérimentation conservent des travaux
datés ; ils ne définissent pas la configuration de production.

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
Le modèle Qwen utilisé par le lanceur est sur E:. Sa copie de secours et ses
empreintes SHA-256 sont dans `Tri-D-20261204\Modeles-secours-Qwen` et
`Tri-D-20261204\modeles-secours-qwen-verifies.json`.
Pour rejouer une recette, vérifier les empreintes des archives et consacrer un
dossier local sur D: aux extractions et aux résultats.

Les dossiers archivés de `D:\KRecette` se trouvent sous `KRecette-20261204`
dans ce partage. Le fichier `RESTAURATION.md` et le plan des lots expliquent
comment rétablir localement les chemins des procédures historiques.

| Emplacement | Rôle |
| --- | --- |
| `dependances/` | Serveur Python 0.1.43.1 corrigé, références des moteurs et patchs historiques. Le [manifeste de restauration Strata](dependances/strata-recovery.json) épingle les archives binaires. |
| [Guide de l’assistant](GUIDE-ASSISTANT-KIARA.md) | Utilisation de la mémoire, des actions vocales, rappels, bilans, images et activation expérimentale |
| [Intégration du 25 octobre](maintenance/2026-10-25-assistant-integration/README.md) | Serveur/Windows 3.5.52, Android 1.0.23/code 24 ; tests, publication, sauvegarde et limites matérielles |
| `recherche/` | Sources adaptées, protocoles et résultats d’exploration des moteurs |
| `comparatifs/` | Mesures de configurations, à lire avec leurs versions et matériels |
| `preuves/` | Validations des livraisons antérieures, fixtures et captures |
| `audits/2026-10-12/` | Audit initial, corrections, regressions, volumes et publication |
| `audits/2026-10-13-wireguard/` | Correction des profils LAN, tests de connexion et conservation des clés |
| `maintenance/2026-10-13-ip-fixe/` | Configuration Windows persistante sur 192.168.1.41 et validation WireGuard/HTTPS |
| `maintenance/2026-10-13-strata-0.1.43.1/` | Mise en service du moteur officiel, réglages, sauvegarde précédente et retour arrière |
| `maintenance/2026-10-13-contexte/` | État des services et configurations recoupé lors de la mise à jour du contexte |
| `maintenance/legacy-20261012/` | Anciens générateurs déplacés et neutralisés par le suffixe `.txt` |
| [Comparatifs historiques Huihui P100](maintenance/legacy-huihui-p100/README.md) | Quatre scripts d’essai conservés avec le suffixe `.txt` |
| [Historique avant l’audit d’octobre](analyses/historique/HISTORIQUE-PROJET-AVANT-AUDIT-20261012.md) | Ancien contexte complet, décisions et chronologie |

Les preuves Hermes, voix, EG2 et des lots 0–4/6–8 restent des références de validation.
Leurs numéros de versions décrivent la livraison testée à l’époque. Ils ne remplacent
pas la version actuelle du contexte et des manifestes. Les expérimentations GPU
restent traçables ; aucune suppression générale n’a été appliquée à leurs résultats.
