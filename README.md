# Serveur IA

Kiara est un serveur IA privé et un bureau de travail pour les conversations,
les projets, les notes, les réunions, le planning et la recherche documentaire.

Le Bureau Kiara existe en deux éditions. **Production** fournit le client
Windows et le portail privé à partir des mêmes sources. **Bureau Pilote** sert
au développement et à la recette. Son installation se met à jour sur demande
explicite.

Pour identifier la version distribuée et le point de retour, consulter le
[tableau des versions](ARCHITECTURE-ACTUELLE.md#versions-et-responsabilités).
Windows et le portail privé peuvent être mis à jour séparément.

- [Utiliser Kiara](GUIDE-ASSISTANT-KIARA.md) et [gérer un planning](agent/docs/gantt/guide-planning.md)
- [Reprendre le travail](CONTEXTE-PROJET.md) et [reconstruire Kiara](RECONSTRUIRE-FRED.md)
- [Exploiter le serveur](maintenance/production/README.md) et [consulter les bascules](audits/2026-11-15-fusion-kiara/BASCULE.md)

Le candidat Linux suit une qualification sur poste cible. Les travaux Android
sont reportés jusqu’à leur reprise explicite.

## Fonctionnement

L’espace [Projets de Kiara](ARCHITECTURE-ACTUELLE.md#projets-et-conversations)
réunit le portefeuille, les mails Thunderbird, les réunions, les documents et
la recherche avec citations. Les données métier sont conservées et traitées côté serveur.

## Organisation

- `lanceur/` : pilotage du serveur, interface web, comptes, espaces de travail et accès distant.
- `agent/` regroupe le service Projets et son interface web.
- `client-qwen/` : client Windows, interface de conversation, historique et mises à jour.
- `client-linux/` : première version Ubuntu/Debian 64 bits, installation et limites dans [son guide](client-linux/README.md).
- `client-android/` : client Android téléphone/tablette, APK signé, guide et validation.
- [Analyses](analyses/) contient les [plans](analyses/plans/) et l’[historique du projet](analyses/historique/).
  - [Plan de correction des limites LLM](analyses/plans/PLAN-LIMITES-LLM-KIARA.md) — contexte, génération, durée et reprise des appels.
- [Recherche](recherche/) contient les travaux sur les moteurs et les [outils d’inspection GGUF](recherche/outils/).
- [Preuves](preuves/) contient les [validations du client classique](preuves/captures-client-classique/) et le [dossier OVH et Cloudflare](preuves/ovh-cloudflare-20261006/).
- `dependances/` conserve les références des moteurs tiers et leurs adaptations locales sous forme de patchs.

## Utilisation locale

Sur le poste Fred, le développement, les compilations et la préparation des
versions se font dans `D:\Serveur IA`. `D:\Kiara` contient le logiciel de
production et ses données. Les rapports historiques peuvent citer d’anciens
chemins Windows.

`Serveur Qwen.cmd` lance `Start-Interface-Qwen.ps1`. Consulter `lanceur/LISEZ-MOI.txt` et `client-qwen/LISEZ-MOI.txt` pour les commandes et prérequis du lanceur et du client.

Sans variable de configuration, le script ouvre la [console de développement](http://127.0.0.1:18765/).
La [console de production](http://127.0.0.1:8765/) utilise les données installées.
Consulter le [guide du lanceur](lanceur/LISEZ-MOI.txt) pour les ports et les réglages.

Le moteur et ses chemins sont sélectionnés par la configuration locale du
lanceur. Les fichiers régénérables vont dans `D:\temp`. Les éléments nécessaires
à la publication ou à la reprise sont conservés sur le NAS.
[Archives et preuves](ARCHIVES-ET-PREUVES.md) ·
[Inventaire des moteurs](dependances/README.md)

Les moteurs Strata et llama.cpp restent des dépôts distincts. Leurs sources, outils CUDA et environnements Python doivent être installés séparément. Les références et patchs enregistrés dans `dependances/` permettent de retrouver les versions et modifications locales.

## Périmètre de sauvegarde Git

Ce dépôt conserve les sources du projet, les scripts, configurations de modèle, protocoles et résultats textuels. Les poids des modèles, logiciels téléchargés, binaires compilés et journaux de fonctionnement sont exclus.

Les comptes, clés et paramètres d'accès WireGuard, fichiers chiffrés DPAPI, bases de données et historiques de conversations restent sur le poste. Leur sauvegarde doit être organisée séparément ; ils ne sont pas inclus dans ce dépôt privé.

Les performances consignées correspondent aux versions et au matériel indiqués dans chaque rapport. Elles ne constituent pas une garantie pour d'autres configurations.

Pour retrouver les versions antérieures et leurs validations, consulter
[l’historique du projet](analyses/historique/), les [preuves](preuves/) et le
[guide vocal](client-voice/README.md).
