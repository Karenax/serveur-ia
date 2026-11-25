# Qualification des plateformes (GAN-I05)

Trois cibles sont annoncées : client Windows (Tauri), portail web privé, client Linux.
Cette page consigne ce qui a été exécuté, avec le journal et le résultat, et ce qui
reste sans preuve.

Commandes passées par l'entrée unique du dépôt :

```bash
cd "D:/Serveur IA"
export PATH="/d/Serveur IA/toolchain/node:$PATH"
./Strata-src/.venv/Scripts/python.exe maintenance/verify_project.py --checks sources maintenance desktop-portal --output "toolchain/preuve-i05"
./Strata-src/.venv/Scripts/python.exe maintenance/verify_project.py --checks tauri --output "toolchain/preuve-i05-tauri2"
```

Relevés du 25 novembre 2026. Les journaux et les `validation.json` sont conservés sous
`toolchain/preuve-i05/` et `toolchain/preuve-i05-tauri2/`, hors dépôt.

## Résultats par contrôle

| Contrôle | Commande | Résultat | Durée | Journal |
| --- | --- | --- | --- | --- |
| sources | `maintenance/check_sources.py` | réussi : 1 275 fichiers Python, 143 JavaScript, `pwsh` et `powershell.exe` | 198 s | `preuve-i05/sources-1.txt` |
| tests de maintenance | `unittest discover -s maintenance/tests` | réussi | 1,6 s | `preuve-i05/maintenance-1.txt` |
| modules de maintenance | `unittest discover -s maintenance` | un échec préexistant : `sqlalchemy` absent de l'environnement `Strata-src/.venv`, donc `restore_agent_exports` ne s'importe pas | 1,5 s | `preuve-i05/maintenance-2.txt` |
| outils de maintenance | `unittest discover -s maintenance/codex` | réussi | 2,7 s | `preuve-i05/maintenance-3.txt` |
| portail — qualité UX | `scripts/ux-quality-check.mjs` et ses tests | réussi | 5,0 s | `preuve-i05/desktop-portal-1.txt` |
| portail — budget initial | `scripts/web-initial-budget.test.mjs` | réussi | 2,8 s | `preuve-i05/desktop-portal-2.txt` |
| portail — tests du budget | `node --test web-initial-budget.test.mjs` | réussi | 2,7 s | `preuve-i05/desktop-portal-3.txt` |
| portail — types | `tsc --noEmit` | réussi | 22,5 s | `preuve-i05/desktop-portal-4.txt` |
| portail — écrans | 4 fichiers Vitest (`WorkspaceShell`, `ProjectNavigation`, `WorkspaceViews`, `MeetingAudioPanel`) | réussi | 51,3 s | `preuve-i05/desktop-portal-5.txt` |
| portail — build | `vite build --manifest` | réussi | 6,6 s | `preuve-i05/desktop-portal-6.txt` |
| portail — budget après build | `web-initial-budget.mjs` | réussi | 1,5 s | `preuve-i05/desktop-portal-7.txt` |
| client Tauri | `cargo test -j 2 --locked` après `maintenance/tauri-dev-env.ps1` | réussi : **24 tests**, dont les 8 de `gantt_files.rs` et les 4 de `gantt_commands.rs` | 23 s puis 5,9 s | `preuve-i05-tauri2/tauri-2.txt` |

Le rapport agrégé de la première série porte `passed: false`, uniquement à cause de
l'échec préexistant `sqlalchemy` ci-dessus. Les contrôles du portail y sont tous
enregistrés réussis (`coverage.dimensions.portail.recorded_commands_passed: true`) et la
couverture dit explicitement qu'aucune qualification native n'en découle.

## Client Windows : ce qui change dans ce lot

Le module `client-tauri/src/gantt_files.rs` (GAN-G10) était compilé seulement en
métadonnées, faute de `link.exe`. Ce n'est plus vrai :
`maintenance/tauri-dev-env.ps1` fournit l'environnement MSVC du dépôt, `cargo test` lie
et exécute. Le module est désormais déclaré dans `main.rs` et ses huit tests tournent :

| Test Rust | Ce qu'il prouve |
| --- | --- |
| `un_dossier_accentue_reste_un_dossier` | accents, espaces et esperluette dans le chemin |
| `un_fichier_modifie_ne_s_ecrase_pas_sans_accord` | empreinte observée, refus d'écraser |
| `une_ecriture_laisse_une_copie_demandee` | fichier temporaire puis remplacement |
| `le_temporaire_reste_dans_le_meme_dossier` | pas de temporaire hors du dossier cible |
| `un_contenu_vide_est_refuse` | refus dit, pas d'écriture vide |
| `un_fichier_absent_est_nomme` | état `Absent` lisible |
| `les_emplacements_sont_reconnus` | local, partage réseau, disque cloud |
| `un_dossier_inscriptible_est_reconnu` | lecture seule reconnue avant écriture |

Limites qui subsistent : `cargo test` n'est pas `tauri build`. L'empaqueteur a depuis été
joué — `Build-Installer.ps1` produit un NSIS de 118 201 847 octets (`preuve-i07`) — mais en
profil debug, non signé, et sans le composant de capture ; aucune fenêtre réelle n'a été
ouverte. Les commandes Tauri
`gantt_choisir_fichier` et `gantt_enregistrer_fichier` sont enregistrées, le greffon de
dialogue est initialisé, `withGlobalTauri` est actif et la capacité `gantt-files` autorise
les deux commandes pour l'origine locale `http://127.0.0.1:*` : la compilation résout donc
la liste de contrôle d'accès. Le parcours réel — double-clic, dialogue ouvert, fichier
écrit — n'a pas été exécuté, faute de fenêtre. Aucune capture aux trois résolutions ni
test de lecteur d'écran n'a été fait (limite E13).

## Portail web privé

Le portail se construit et passe ses contrôles : types, quatre écrans de référence,
build avec manifeste et budget initial. La capture réelle des trois résolutions reste à
faire (limite E13). Aucun accès authentifié au portail n'a été rejoué dans ce lot.

## Client Linux

Aucune machine Linux n'est disponible dans cet environnement. Statut : **non qualifié**,
preuves à obtenir avant toute annonce.

Preuves manquantes, à produire sur un poste Linux du pilote :

| Preuve | Commande ou geste attendu |
| --- | --- |
| construction du client | `maintenance/package_linux_client.py --output …`, journal conservé |
| démarrage | lancement du paquet, code d'accès saisi, connexion au serveur |
| sélecteur de fichier | ouverture d'un `.gan` local, enregistrement |
| clavier | navigation complète sans souris sur la grille et les dialogues |
| contraste | relevé des couleurs des états vides, erreurs et focus |
| résolutions | captures en 1280×720, 1920×1080, 2560×1440 |
| réseau coupé | édition locale puis transfert explicite |

## Ce que ce lot ne qualifie pas

- Aucun test natif Windows du client Tauri (fenêtre, dialogues, installeur).
- Aucun test navigateur réel : les contrôles `desktop-windows-browser` et
  `desktop-linux-browser` n'ont pas été lancés.
- Aucun parcours authentifié sur le portail, aucun compte réel.
- Aucune preuve Linux.
- La ligne « qualification » d'un écran ne vaut donc que pour les commandes listées
  ci-dessus, pas pour une plateforme entière.
