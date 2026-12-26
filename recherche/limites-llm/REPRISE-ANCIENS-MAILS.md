# Archive de la préparation des anciens mails

**Volet clos à la demande de Fred.** L’inventaire ci-dessous documente le travail déjà effectué. Aucun échantillonnage, aucune revue et aucun retraitement de l’historique ne sont prévus.

Le préparateur lit les bases Brain et ERP en lecture seule et crée un registre SQLite séparé. Il conserve les identifiants nécessaires à la revue, l’empreinte de la source, la révision du travail et la version des règles. Les corps de mails, les noms de fichiers et les citations restent dans les bases d’origine. Conserver le registre dans un dossier privé accessible à l’opérateur habilité.

Pour reproduire la préparation sur deux instantanés cohérents de la même installation, lancer depuis la racine du projet :

```powershell
python recherche/limites-llm/preparer_reprise.py --brain "<copie Brain>" --erp "<copie ERP>" --registre "<nouveau registre privé>"
```

Le préparateur refuse d’écraser un registre existant. Il ne contient aucun appel réseau, aucune commande de mise en file et aucun mode d’exécution de campagne.

## Relevé du 26 décembre

Sur 1 574 mails rattachés, 433 peuvent faire l’objet d’une **comparaison sur copie**. Ils se répartissent en 273 sans indice particulier, 159 avec pièces et un corps dépassant 48 000 caractères. Les 1 141 autres nécessitent une revue humaine. Parmi eux, 43 ont une attribution de compte absente ou ambiguë et 9 ont une révision ou un état de travail à vérifier. Les motifs peuvent se cumuler. Une acceptation automatique d’origine ou un premier rattachement confirmé n’est pas assimilé à une correction humaine. Les rejets, reports, changements de projet et connaissances retouchées restent protégés.
