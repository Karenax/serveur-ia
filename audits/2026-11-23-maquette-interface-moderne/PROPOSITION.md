# Proposition d’interface modernisée — Kiara

Maquette du 23 novembre 2026, sans modification des sources. Elle évolue le design
existant (ui.css, audits des 16 et 18 novembre) sans framework ni police distante,
en français métier et avec les composants partagés Windows/Android.

## Ce que la maquette change

- **Jetons cohérents** : échelle d’espacement (4/8/12/16/24/32), rayons à trois
  niveaux (contrôles 8, cartes et menus 12, composeur 18), deux niveaux d’élévation
  (filets + ombre douce pour menus et composeur).
- **Hiérarchie typographique** : titres de section à 20 px, labels 11–12 px, corps de
  lecture 15 px ; Segoe UI conservé.
- **Barre de conversation unique** : titre + projet à gauche, modèle et actions à
  droite ; les boutons d’action groupés (Nouvelle conversation, Historique, Assistant)
  disparaissent du corps de page au profit de la navigation et du menu.
- **Composants unifiés** : un style par rôle (primaire, secondaire, champ, puce
  d’état, onglets, segments), focus visible avec anneau vert accentué, cibles ≥ 24 px,
  transitions 140 ms respectant la réduction du mouvement.
- **Navigation** : état actif marqué par une barre d’accent + fond teinté, compteurs
  utilitaires, zone profil en bas.
- **Mode sombre harmonisé** : surfaces éclaircies par élévation plutôt que par le seul
  filet ; contraste des libellés vérifié sur la maquette (muted ≥ 5:1, accent ≥ 4,5:1).

## Ce qui ne change pas

Langue et vocabulaire métier, organisation des écrans (Conversations, Projets, Notes,
Mails, Réunions, Activité, Réglages), colonnes de travail denses, bulle utilisateur à
droite et réponse assistant alignée à gauche, états vide/chargement/erreur, brouillons.

## Preuves

- `maquette.html` — interactive : navigation entre Conversations, Projets, Notes ;
  bascule clair/sombre ; focus clavier.
- Captures 1080p (clair, trois vues), 720p (sombre), 1440p (Projets). Données fictives.

## Application (23 novembre 2026)

Sauvegarde avant modification : `backup-avant-application/ui.css` (empreinte
`03ad5757…` vérifiée). 24 correctifs de valeurs appliqués dans `client-qwen/ui.css`
(jetons clair/sombre, anneau de focus à l’accent, état actif teinté avec barre
d’accent, rayons et élévations unifiés, transitions 140 ms, titre de barre
supérieure renforcé). Aucun fichier HTML/JS modifié, aucun sélecteur supprimé :
tous les boutons et parcours conservés.

Vérifications : `npm --prefix client-qwen test` — 39 suites partagées passées,
`ux:check` 0 avertissement. Captures avant/après : `avant/` et `après/` (1080p,
clair et sombre, harnais `harnais-visuel.cjs`). Le portail web privé (React,
`agent/web`) et la console (`lanceur/web`) ne consomment pas `ui.css` et restent
à aligner si l’extension est décidée.

## Limites

La maquette ne prouve pas WCAG AA sur les sources réelles (contrastes et gestes à
vérifier après application), ne couvre pas Mails/Réunions/Activité ni le mobile, et ne
montre pas les états chargement/erreur. Application réelle = évolution de `ui.css`
(jetons) puis des composants, avec `npm --prefix client-qwen run ux:check` et reprise
de l’audit visuel.
