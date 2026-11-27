# Recette des fichiers locaux (GAN-G10)

Un planning peut vivre hors du portail : sur le disque du poste, sur un partage réseau
autorisé ou dans un disque cloud monté. Cette recette dit ce qui est vérifié
automatiquement, ce qui se vérifie à la main dans le client bureau, et ce qui reste
impossible sur le poste de recette.

## Ce qui est livré

| Élément | Rôle | État |
| --- | --- | --- |
| `client-tauri/src/gantt_files.rs` | décisions d'ouverture, d'emplacement, d'écriture et de conflit | écrit, compilé en métadonnées, non lié |
| `agent/web/src/components/gantt/SharedFileActions.tsx` | écran : emplacement, état, écriture permise, copie, fichiers récents | livré, dix tests |
| `agent/docs/gantt/recette-fichiers.md` | cette recette | — |

## Ce que vérifient les tests automatiques

Dix tests d'écran (`SharedFileActions.test.tsx`) :

1. aucun fichier ouvert : rien ne s'enregistre ;
2. emplacement et état affichés, écriture autorisée ;
3. partage UNC, disque cloud et dossier local reconnus depuis le chemin ;
4. fichier modifié hors Kiara : l'écrasement est refusé, puis accepté après confirmation ;
5. copie séparée toujours proposée quand l'écriture est permise ;
6. partage en lecture seule nommé, écriture refusée ;
7. absence de droit d'écriture respectée ;
8. client bureau non joint : l'écran le dit au lieu de faire semblant ;
9. fichier récent ouvert avec son emplacement ;
10. absence de fichier récent dite.

Le module Rust porte huit tests unitaires écrits dans le même fichier. Ils s'exécutent
désormais : le module est déclaré dans `main.rs` et l'environnement MSVC du dépôt lie.

```bash
cd "D:/Serveur IA"
export PATH="/d/Serveur IA/toolchain/node:$PATH"
./Strata-src/.venv/Scripts/python.exe maintenance/verify_project.py --checks tauri \
  --output toolchain/preuve-i05-tauri2
```

Relevé du 25 novembre 2026 : vingt tests verts, dont les huit de `gantt_files`
(`toolchain/preuve-i05-tauri2/tauri-1.txt`). La recette manuelle ci-dessous reste à
jouer sur un poste avec un partage monté.

## Ce qui se vérifie à la main, dans le client bureau

À faire sur un poste Windows avec un partage monté, le module étant maintenant lié au
client :

1. **Dossier local, nom accentué.** Enregistrer `planning élargi.gan` dans un dossier
   nommé `Recette été & co`, rouvrir le fichier, vérifier les dates affichées.
2. **Partage réseau.** Ouvrir le même fichier depuis `\\serveur\plans\` en écriture,
   enregistrer une modification, vérifier la date de modification côté serveur.
3. **Lecture seule.** Ouvrir un fichier dont le partage refuse l'écriture : l'écran
   doit dire « refusée par le système » et proposer une copie, jamais un échec muet.
4. **Deux sessions.** Ouvrir le fichier dans deux fenêtres, modifier dans la première,
   enregistrer, puis enregistrer depuis la seconde : la seconde doit annoncer le
   changement et proposer une copie ou un remplacement confirmé.
5. **Modification hors Kiara.** Modifier le fichier avec un éditeur de texte pendant
   que Kiara l'a ouvert, puis enregistrer : le remplacement doit être refusé sans
   confirmation.
6. **Coupure en écriture.** Couper l'accès au partage juste avant l'enregistrement :
   le fichier d'origine doit rester intact et le temporaire ne doit pas subsister.
7. **Récupération de l'original.** Après un enregistrement avec copie, vérifier la
   présence de `planning.gan.avant` et son contenu.
8. **Fichier supprimé.** Supprimer le fichier hors Kiara puis enregistrer : l'écran
   doit demander un nouvel emplacement au lieu de recréer un fichier au hasard.

## Limites dites

- Le module Rust n'est pas lié au client sur ce poste : `cargo check` échoue sur
  `link.exe`. Aucune session réelle du client bureau n'a donc été jouée.
- Les huit tests Rust ne s'exécutent pas ici ; ils restent la preuve à obtenir sur un
  poste outillé.
- L'écran web ne lit ni n'écrit de fichier : il décrit l'état et prépare la décision.
  Tant que le pont du client bureau n'est pas joint, il l'annonce explicitement.
- Aucun partage réseau réel n'a été monté pour cette recette. Les chemins UNC, les
  disques cloud et les dossiers locaux sont reconnus par leur forme, pas par une
  connexion essayée.

## Mise à jour du 26 novembre 2026 — refonte de l'éditeur

La refonte de l'éditeur (branche `kiara/refonte-gantt-lots-0-2`) ne change pas le moteur
d'échange `.gan`. L'aller-retour différentiel est rejoué et vert : 33 tests backend
(`agent/tests/gantt/test_gan_roundtrip.py`, `test_gan_mapping.py`, `test_gan_writer.py`),
dont l'idempotence aller-retour Kiara et le réimport identique sans doublon (zéro
opération). Reste à jouer à la main, par Fred : exporter depuis **Fichier**, ouvrir dans
GanttProject 3.3.3330, réenregistrer sur une copie, comparer le contenu métier, puis
réimporter le fichier identique dans Kiara et vérifier le « zéro opération » à l'écran.
