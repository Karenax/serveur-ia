---
name: ux-consistency-review
description: Vérifier les repères et les comportements communs aux écrans concernés du Bureau Kiara sur Windows et le portail privé.
---

# Cohérence des écrans

Choisir un écran existant comparable comme référence. Lire les composants partagés,
les variables de style et les parcours voisins avant de proposer une variante.
Comparer seulement les surfaces touchées ; ne pas uniformiser des publics différents.

Rechercher les repères et comportements communs : mêmes noms de zones et d'actions,
même réponse aux mêmes gestes, même retour après une action. Vérifier que
l'organisation de l'écran suit la tâche de la personne (ce qu'elle consulte, décide,
puis déclenche) plutôt que la structure interne du code, sans imposer une même
disposition aux écrans qui répondent à des besoins différents.

Vérifier terminologie métier, noms et comportement des boutons, navigation, modales,
notifications, icônes, dimensions, espacements, tableaux, formulaires (normal,
invalide, désactivé, chargement), raccourcis clavier et organisation des fonctions
avancées. Une action identique doit porter le même nom et produire un retour cohérent.

Le client Windows et le portail privé partagent le même Bureau. Consulter
`client-android/mobile-ui` si une dépendance partagée éclaire le changement.
La conception et la recette Android reprennent sur demande explicite. Dans ce cas,
utiliser `client-android/scripts/Prepare-Assets.py` pour produire les assets générés.

Rendre les écarts avec emplacement, référence utilisée, impact et proposition.
Réutiliser l'existant quand il convient ; ne pas imposer une refonte pour une petite
différence. Tester les parcours partagés si la modification les affecte. Appliquer
`ux-writing-cleaner` aux termes modifiés et `ux-visual-audit` aux changements visuels
importants, sans lancer un audit global pour une retouche isolée.
