# Suivi automatique d'une affaire

Le point d'avancement est un **bilan dérivé de projet**, pas une mise à jour des notes humaines ni une modification du planning. Il associe les indicateurs calculés par le cockpit à des extraits de pièces primaires encore attribuées à l'affaire. Un lien Brain partagé n'est pas à lui seul une autorisation de lecture.

## Modes

- **Désactivé** par défaut pour chaque projet, ancien ou nouvellement importé.
- **Observation** : observe les écarts, actualise un bilan et signale les informations manquantes.
- **Propositions** : même bilan, et envoi des dates explicites et démontrées dans la revue des jalons. Les candidats n'appliquent ni date, ni clôture, ni décision commerciale. Valider séparément dans le circuit Jalons.
- **Pause** : empêche de réserver de nouveaux passages et de publier le résultat du passage en cours. Un calcul local déjà admis peut finir ; le moteur n'est pas préempté. La reprise conserve les lots déjà consignés et relit les preuves.

Un responsable ayant l'écriture sur l'affaire change ces réglages. Le serveur compare une révision ; une ancienne fenêtre reçoit un conflit plutôt que d'écraser la décision courante. Une lecture, un retour dans l'onglet ou le rechargement du navigateur ne démarre pas d'analyse.

Le déploiement réutilise le groupe de traitements `knowledge`, le service Projets et la passerelle existants. `start_workers: false`, un groupe `knowledge` absent de la sélection, ou `autonomy_enabled: false` dans le fichier de configuration du service arrêtent le traitement correspondant. `KIARA_PROJECT_AUTONOMY_ENABLED=0` est la surcharge du lanceur ; aucune de ces options ne remplace le choix de chaque projet.

## Observation et analyse

Le bilan prend les heures, échéances et tâches à leurs services canoniques. Les heures de travail, la charge commerciale, les budgets et l'écriture des jalons ne relèvent pas du modèle. La version d'une note n'avance que si le contenu change. L'import qui modifie réellement un instantané réveille la vérification ; le serveur contrôle également l'état par projet toutes les 45 secondes environ lorsque l'affaire a un bilan et dispose d'un tour. La cadence n'est pas un SLA. Une nouvelle preuve, un retrait, un changement de chantier ou des informations opérationnelles peuvent modifier le contenu. Aucun changement de preuve ne demande une nouvelle génération sur une preuve déjà examinée avec les mêmes cibles et le même mode.

Le modèle ne reçoit que de courts passages locaux, sans outils, contexte privé, détail de pointages individuels ni agrégats financiers. Il sélectionne des citations exactes et propose des dates identifiées ; la validité de l'extrait, de sa nature, du jalon, du projet et de la version est vérifiée côté serveur. Un résultat refusé n'est jamais publié comme une preuve. Les catégories du bilan restent des sélections de Kiara ; le texte de la source ne constitue pas un ordre. Les corps de texte et embeddings de cette note ne sont pas ajoutés dans Brain.

La lecture des sources est limitée à 24 artefacts éligibles parmi les 96 candidats récents, et aux 24 premiers jalons priorisés. Pour une pièce longue, seules deux fenêtres sont examinées ; la couverture ne prétend pas être exhaustive. Le nombre de tâches terminées ne mesure pas un avancement physique, et les absences de données demeurent inconnues. L'absence de passerelle locale laisse les indicateurs déterministes disponibles ; ni Internet ni un autre fournisseur n'est sollicité.

## Ressources et conservation

- Une seule réservation de projet à la fois avec bail de 90 secondes ; un ancien détenteur ne peut pas publier après une pause, une révision ou un nouveau bail. Les décisions candidates et l'avancement du lot sont enregistrés ensemble.
- 30 secondes sans activité IA Agent avant admission d'un appel local. La passerelle ne prend cet appel que si sa file est vide ; le créneau est perdu si une demande interactive arrive avant le départ. Plafond de génération 15 s côté passerelle. Les autres applications du poste ne sont pas observées.
- 30 secondes réservées par appel possible, au plus 900 secondes sur une heure glissante, persistées dans l'ERP. Un refus attesté avant génération libère cette imputation ; un résultat incertain reste comptabilisé. Trois indisponibilités successives ouvrent le circuit pour 15 minutes. Un contenu inutilisable est réessayé une fois par lot, puis marqué partiel.
- Les notes, réglages, observations, curseurs et reçus sont dans les tables `project_autonomy_*`. Leur installation est additive avec sauvegarde préalable de l'ERP existant. Les versions et leur contenu ne sont pas réinjectés dans Brain et sont exclus des archives portables de projet. Le contrôle n'est pas transporté lors d'un import.
- Même dans l'historique, les blocs dont la source a été retirée, réaffectée ou révisée sont masqués. Une note historique n'atteste pas l'état courant. Une synthèse précédente qui reste autorisée est gardée pendant l'analyse ou en cas d'erreur.

Les tests isolés `agent/tests/test_project_autonomy.py`, `agent/tests/test_worker_groups_xproji.py`, `lanceur/test_agent_inference.py` et les contrôles ciblés du service Projets vérifient les contrats. Les résultats d'un moteur fictif ne certifient ni la qualité du modèle réellement chargé ni la latence du serveur de production.
