# Kiara : plan d’action pour un pilotage projet autonome

Décision du 12 décembre 2026. Référence : [audit initial](Audit-autonomie-projet.md). Cet audit est conservé à l’identique ; le présent plan remplace ses recommandations qui conduiraient à une relecture systématique des informations.

## Décision de produit

**Une seule liste « Informations », sans tri « vérifié / non vérifié » ni validation en série.** Les informations admissibles d’un projet y remontent automatiquement avec leur source et leur date. Les conflits, sources manquantes ou cas non rattachés sont conservés sans devenir des faits : pas de tâche de relecture par ligne. Le détail reste accessible sans perturber le travail courant. L’utilisateur peut corriger une erreur ou écarter une information ; l’historique est conservé.

Trois sorties, gérées par des règles et non par un score de confiance du modèle :

| Cas | Comportement de Kiara | Intervention |
|---|---|---|
| Source autorisée, à jour, reliée sans ambiguïté au bon projet, champ interprétable sans conflit | Renseigne le tableau et actualise sa propre note. Permet d’ouvrir la source ; garde les versions et les dates. | Aucune |
| Source absente, périmée ou contradictoire sans conséquence urgente | Recherche une meilleure preuve en arrière-plan. Garde le dernier résultat valide s’il est toujours autorisé et signale son âge ; sinon affiche « Non renseigné ». Pas de relance répétée. | Aucune par défaut |
| Conflit qui change une décision, donnée importante impossible à rapprocher, modification d’un engagement | Une seule entrée « À décider » par sujet, avec deux valeurs ou l’information manquante, preuve et impact. | Arbitrage ciblé |

Exemple : Sage remonte 80 h sur un budget de 100 h. Kiara affiche automatiquement 80 h consommées et 20 h de solde, **pas** « 80 % réalisé », ni « 20 h de reste à faire ». Si le compte rendu décale la FAT du 18 au 22, Kiara présente le 22 comme prévision proposée, sans remplacer le 18 contractuel ni inscrire une réalisation. La saisie automatique d’un champ **prévisionnel interne encore vide**, à partir d’une source structurée désignée et sans conflit, est un lot ultérieur avec historique et désactivation par projet. Elle ne s’étend pas aux engagements, au réalisé, aux budgets, aux visas ni à la clôture.

## Backlog de livraison

| Ticket | Priorité et dépendances | Travail et fichiers de départ | Critère de recette minimal |
|---|---|---|---|
| KP‑00 · Retirer la file de revue ordinaire | P0 UX, indépendant | Simplifier l’écran Informations et le résumé du cockpit ; retirer le tri principal par statut et le parcours de validation en série de l’usage courant. **Le point de départ de ce changement se fait en sources locales, sans mise à jour du logiciel installé.** `agent/web/src/components/WorkspaceViews.tsx`, `ProjectKnowledgePanel.tsx`, vues apparentées à contrôler. | Depuis la liste principale, consulter une information et ouvrir sa source sans clic de validation. Les données à rattacher et les corrections restent récupérables en secondaire. Les états de connexion et les vrais visas restent inchangés. |
| KP‑01 · Qualifier les preuves et les droits | P0, parallèle à KP‑02 | Service commun de sélection : affaire ERP explicite, lien Brain actuel, révision de source primaire, propriétaire et droits de lecture/financiers. Revalider publication/affichage. Pas de mémoire privée, ni de synthèse dérivée comme preuve. `project_knowledge_analysis.py`, `project_access.py`, `current_evidence.py`, passerelle de notes. | Sur deux affaires partageant un Brain, zéro mélange même en étant propriétaire ; retirer un droit et vérifier le retrait du contenu, des compteurs et des liens dérivés. |
| KP‑02 · Fiabiliser Sage/XProji | P0, parallèle à KP‑01 | Séparer dépôt et mise en service d’un lot Sage partagé. Dédupliquer, attester la fraîcheur et couverture **par affaire et par flux**. Distinguer zéro réel, absent et partiel. Corriger le mapping de la durée et les agrégats par statut ; bloquer marge et résultat dès qu’un coût nécessaire manque. `routers/sage.py`, `xproji.py`, `xproji_csv.py`, `work_hours.py`, `xproji_project_views.py`. | Rejouer les quatre sondes de l’audit ; un export partiel ou sans l’affaire ne remplace pas un résultat connu ni ne marque l’affaire à jour. Pas de coût incomplet présenté comme complet. |
| KP‑03 · Unifier les chiffres et les dates dans le cockpit | P1, après KP‑01 et KP‑02 | Vue calculée commune au portefeuille et à la fiche. Distinguer jalon courant/prochaine échéance, contractuel/prévisionnel/réel, heures/solde/RAF. Historiser provenance, période, révision, qualité et motif d’absence. `project_cockpit.py`, `routers/projects.py`, `ProjectCockpit.tsx`. | Même valeur et même date de coupe dans les deux écrans à périmètre égal. Une donnée absente ne ressort ni à zéro ni en vert. Pas de % physique déduit des heures. |
| KP‑04 · Publier une note d’avancement automatique | P1, après KP‑03 | Réutiliser le worker `knowledge` et les événements de modification. Une note dérivée par projet : ce qui a changé, jalons, charges, risques, blocages, actions et preuves. Calculer les chiffres sans LLM, lui réserver les rapprochements textuels. Curseur, bail, quotas durables, moteur local, priorité au premier plan et pause par projet. Historique distinct des notes humaines. | Aucun appel IA et aucune nouvelle version à entrées inchangées. Reprise sans doublon. Aucune note IA ne se cite. Aucun écrasement du bloc humain. |
| KP‑05 · Gérer les exceptions, pas une file entière de faits | P1, après KP‑04 | Une file « À décider » déjà intégrable dans Activité. Impact et preuve d’abord, regroupement par sujet, mémorisation des refus jusqu’à changement utile. Réutiliser les propositions de jalons et la révision obligatoire. Pas de bouton « Tout valider ». | Deux sources en conflit donnent une décision unique. Une correction opérateur survenue entre proposition et clic bloque l’ancienne modification. La note continue de se mettre à jour même si l’exception reste ouverte. |
| KP‑06 · Piloter avant d’élargir | P2, après KP‑05 | Bureau Pilote et portail privé : deux affaires fictives partageant une mémoire et une troisième avec données partielles. D’abord observation, puis note auto, enfin éventuellement champ prévisionnel vide sur liste autorisée. Activation, désactivation et retour arrière démontrés. | Zéro contrôle manuel sur le flux normal, zéro donnée étrangère, aucune écriture sensible non décidée, zéro doublon ; mesurer le temps gagné et la latence du premier plan par rapport au témoin. |

Chemin critique : **KP‑01 + KP‑02 → KP‑03 → KP‑04 → KP‑05 → KP‑06**. KP‑00 peut avancer sans engager l’autonomie métier. KP‑01 et KP‑02 sont parallélisables avec propriétaires de fichiers séparés ; faire une passe d’intégration avant les seuls tests nécessaires. Ne pas installer ni publier sans demande explicite.

## Démonstration du pilote à viser

1. Un import validé et un compte rendu publié mettent à jour le cockpit et la note. Le gestionnaire n’a rien à cocher.
2. Un rapport contradictoire crée **une** décision qui ouvre la preuve et compare les dates. Une autre tâche de fond peut avancer sans attendre la réponse.
3. Une pièce est remplacée ou l’accès retiré : pas de preuve ancienne dans la synthèse courante ; historique humain conservé selon les droits.
4. Redémarrage au milieu d’un lot et retour de l’utilisateur au premier plan : pas de doublon et aucun nouveau lot de fond devant sa demande.
5. Les valeurs calculées et les actions sensibles sont traçables. Pas de notification pour les dossiers inchangés, ni de tri à refaire chaque matin.

## État de réalisation au 12 décembre 2026

- **KP‑00 réalisé dans les sources locales.** Une seule liste d’informations au quotidien, sans statut à trier ni bouton de confirmation par ligne. Sources et corrections conservées. Les propositions non intégrées et les informations écartées restent consultables sous « Exceptions et historique ». Dans Activité, les relances génériques d’informations ne sont plus prioritaires ; les décisions de jalon et les validations du cahier des charges restent dans leurs parcours métier.
- **Vérification KP‑00 :** 76 tests frontend sur 5 fichiers passés, 0 avertissement UX sur les quatre fichiers d’interface modifiés ; `git diff --check` propre. Les anciens liens de propositions, la conservation de la séparation propositions/faits, le retour clavier/focus et le maintien des vraies validations ont été couverts. Pas de compilation de livraison ni de test du logiciel installé.
- **KP‑01 à KP‑06 restent à réaliser.** Les statuts internes, API et données n’ont pas changé. Aucune installation, promotion, publication ou modification de production.