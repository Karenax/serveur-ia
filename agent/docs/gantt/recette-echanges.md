# Recette des échanges (GAN-G12)

Chaque direction annoncée est rappelée ici avec son lecteur, son écrivain, ce que le
format ne porte pas et le parcours d'accès dans Kiara. Un import d'échange ne passe
jamais à côté de la transaction commune : la route d'aperçu rend des opérations, la
simulation les valide, l'application les écrit.

## Ce qui est vérifié automatiquement

| Format | Lecture | Écriture | Preuve |
| --- | --- | --- | --- |
| CSV | `exchange/csv.py` | `exchange/csv.py` | `tests/gantt/test_gantt_csv.py` |
| Classeur `.xlsx` | `exchange/spreadsheet.py` | `exchange/spreadsheet.py` | `tests/gantt/test_gantt_spreadsheet.py` |
| MSPDI `.xml` | `exchange/msproject/mspdi.py` | `exchange/msproject/mspdi.py` | `tests/gantt/test_gantt_msproject.py` |
| iCalendar `.ics` | `exchange/ical.py` | aucun (format non déclaré en écriture par la référence) | `tests/gantt/test_gantt_ical.py` |
| `.gan` | `gan/import_service.py` | `gan/export_service.py` | `tests/test_gantt_export_api.py` |
| WebDAV | `exchange/remote_files.py` | `exchange/remote_files.py` | `tests/test_gantt_remote_exchange.py` |
| Images | — | `reports/images.py` | `tests/gantt/test_gantt_images.py` |
| HTML | — | `reports/html.py` | `tests/gantt/test_gantt_html.py` |
| PDF | — | `reports/pdf.py` | `tests/gantt/test_gantt_pdf.py` |

Les imports d'échange sont traduits en opérations du contrat par
`exchange/format_imports.py`, exposé par `GET /gantt/imports/format/formats` et
`POST /gantt/imports/format/preview`, puis appliqués par la simulation et
l'application existantes (`/gantt/simulate`, `/gantt/apply`). Les clés proposées
sont préfixées (`csv-1`, `xlsx-2`, `mspdi-3`) : une collision avec une clé du
projet est refusée par la simulation, qui la nomme.

## Ce que chaque format ne porte pas

| Format | Non représenté, annoncé à l'utilisateur |
| --- | --- |
| CSV | types de lien, contraintes, calendriers, ressources au-delà des colonnes du profil |
| Classeur | formules évaluées, styles, feuilles multiples à l'écriture |
| MSPDI | propriétés personnalisées, baselines, absences, taux ; `.mpp` et `.mpx` refusés nommément |
| iCalendar | écriture de calendrier : le contrat n'a pas encore d'opération de calendrier |
| WebDAV | verrou long : `423` est signalé, Kiara ne prend pas de verrou |
| Images, HTML, PDF | rien n'est réimportable : ce sont des rapports, pas des canaux |

## Parcours d'accès

| Besoin | Où | Droit |
| --- | --- | --- |
| Importer un CSV, un classeur ou un MSPDI | écran du format concerné, puis aperçu | `can_simulate` |
| Importer un `.ics` | écran iCalendar, jours lus en lecture seule | `can_edit` pour la suite |
| Importer un `.gan` | assistant d'import | `can_simulate` puis `can_edit` |
| Exporter une révision | dialogue d'export `.gan` | `can_export` |
| Produire un rapport | écran Images, Rapport HTML, Rapport PDF | `can_export` |
| Automatiser | `maintenance/export_gantt.py` | hors portail, sur un instantané du contrat |
| Publier sur WebDAV | écran des fichiers distants | `can_share` |

## Limites dites

- Aucun serveur WebDAV réel n'a été joint : la preuve réseau est un faux serveur local
  dans les tests. Aucun compte GanttProject Cloud n'a été utilisé, donc ce parcours
  reste un échange de fichier documenté, jamais une interopérabilité directe.
- `.mpp` et `.mpx` restent refusés : les décoder demanderait une bibliothèque
  propriétaire, et prétendre le contraire serait une fausse preuve.
- L'import iCalendar ne propose pas d'écriture de calendrier, faute d'opération dans le
  contrat ; les jours sont affichés pour être saisis dans l'écran du calendrier.
- Les imports d'échange ne conservent pas le fichier source : la case de conservation
  n'est pas branchée, et la recette le dit plutôt que de laisser croire à une archive.
