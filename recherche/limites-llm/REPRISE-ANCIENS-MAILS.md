# Revue des anciens mails avant réenrichissement

Le préparateur lit les bases Brain et ERP en lecture seule et crée un registre SQLite séparé. Il conserve les identifiants nécessaires à la revue, l’empreinte de la source, la révision du travail et la version des règles. Les corps de mails, les noms de fichiers et les citations restent dans les bases d’origine. Conserver le registre dans un dossier privé accessible à l’opérateur habilité.

Pour reproduire la préparation sur deux instantanés cohérents de la même installation, lancer depuis la racine du projet :

```powershell
python recherche/limites-llm/preparer_reprise.py --brain "<copie Brain>" --erp "<copie ERP>" --registre "<nouveau registre privé>"
```

Le préparateur refuse d’écraser un registre existant. Il ne contient aucun appel réseau, aucune commande de mise en file et aucun mode d’exécution de campagne.

## Relevé du 26 décembre

Sur 1 574 mails rattachés, 433 peuvent faire l’objet d’une **comparaison sur copie**. Ils se répartissent en 273 sans indice particulier, 159 avec pièces et un corps dépassant 48 000 caractères. Les 1 141 autres nécessitent une revue humaine. Parmi eux, 43 ont une attribution de compte absente ou ambiguë et 9 ont une révision ou un état de travail à vérifier. Les motifs peuvent se cumuler. Une acceptation automatique d’origine ou un premier rattachement confirmé n’est pas assimilé à une correction humaine. Les rejets, reports, changements de projet et connaissances retouchées restent protégés.

## Première comparaison, après accord

1. Utiliser une paire de copies cohérentes, installer le candidat sur un profil isolé et réserver un index EG2 temporaire. Sélectionner, dans chaque compte autorisé, un court mail, un long et un avec pièce selon leur disponibilité. Ajouter les cas corrigés ou rejetés uniquement à la revue manuelle. Sur le registre, filtrer la colonne `statut` puis trier par `compte, projet, source_id`. Conserver cette liste avant l'essai.
2. Comparer les résultats avant/après par source et citation exacte. Noter les nouvelles preuves, les contradictions, les dates annulées, les pièces illisibles et les décisions déjà validées. Un changement de formulation sans preuve nouvelle compte comme doublon. Une décision humaine prévaut. Une extraction sans fait pertinent est un résultat valide.
3. Mesurer le temps moteur et le temps de projection par classe. Estimer le temps du lot par `273 × durée moyenne sans indice + 159 × durée moyenne avec pièces + durée du corps long`. Publier aussi la plage observée et le nombre de cas mesurés. Le temps d’attente du GPU s’ajoute à cette estimation. Les mails en revue humaine nécessitent leur propre chiffrage.
4. Avant toute future écriture, relire compte, projet, révision, empreinte, pièces et historique de décision. En cas de divergence, suspendre la ligne et régénérer une proposition de revue. Un futur exécuteur devra journaliser la décision et l’identifiant du travail dans la même transaction, respecter les contrôles d’accès et le passage prioritaire du dialogue, puis avancer après confirmation. Le registre de préparation seul n’autorise aucune écriture.
