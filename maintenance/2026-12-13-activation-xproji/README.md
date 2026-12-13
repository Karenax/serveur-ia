# Activation de l’import XProji en production — 13 décembre 2026

## Constat

La 4.0.43 avait fusionné les imports en un seul écran XProji. La 4.0.44 a
réintroduit l’onglet **Import Sage** limité à Achats et Pointages pour la
production, car XProji n’avait pas été activé. La 4.0.56 publiée conservait
les deux onglets, avec XProji désactivé sur le service Projets.

## Actions appliquées

- `KIARA_PROJECT_XPROJI_EXPORT_ROOT=H:\XPL\XPL` ajouté au démarrage de
  production (`maintenance/production/Demarrer-Production.ps1` et copie
  installée 4.0.56). La variable est aussi inscrite dans l’environnement
  utilisateur pour les lancements manuels.
- `xproji` ajouté aux `worker_groups` de
  `D:\Kiara\donnees-lanceur\agent-service.json` pour démarrer
  l’ordonnanceur nocturne de 05 h 15.
- Interface web 4.0.56 mise à jour avec la version compilée issue des sources
  corrigées : un seul onglet **Import XProji** ; l’import Sage devient un
  secours affiché dans ce même écran lorsque XProji est indisponible.
  Sauvegarde de l’ancienne interface :
  `installation-kiara/versions/4.0.56/agent/web/dist-avant-20261213-1605`.

## Vérifications

- Service Projets redémarré, `/api/project-service` répond `running: true`.
- Les tables `xproji_*` ont été créées au démarrage ; elles étaient absentes
  de la sauvegarde prise avant le redémarrage.
- L’ordonnanceur a lu les huit exports de `H:\XPL\XPL` : `achats`,
  `pointages`, `affaire`, `affaire_detail`, `affaire_a_terminaison`,
  `budget`, `offre` et `ventes`, tous datés du 6 décembre 2026. Le passage
  nocturne les a refusés comme antérieurs à l’échéance du jour, sans écrire
  de données.
- Tests ciblés : 75 tests web réussis (`SagePanel`, `XprojiPanel`,
  `WorkspaceShell`), `tsc -b` sans erreur, `ux:check` sans nouveau
  avertissement sur les fichiers modifiés.

## Retour arrière

- Restaurer
  `installation-kiara/versions/4.0.56/agent/web/dist-avant-20261213-1605`
  vers `agent/web/dist`.
- Retirer `xproji` des `worker_groups` et la variable
  `KIARA_PROJECT_XPROJI_EXPORT_ROOT`, puis redémarrer le lanceur.

## Suite

Le prochain lot doit intégrer ces changements dans les sources de la version
publiée et remplacer la copie 4.0.56 par un artefact promu. L’import manuel
des exports du 6 décembre reste possible depuis l’écran XProji ; le passage
automatique attendra les exports du jour.
