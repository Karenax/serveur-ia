# Compagnon de mémoire — prototype local

Prototype autonome, ouvert et indépendant : un bureau graphique servi sur
`http://127.0.0.1:29367` et deux services llama.cpp locaux (ou, avec `-ModeleCharge`, le moteur de
langage déjà en service sur la boucle locale, auquel le prototype envoie alors ses requêtes
d'inférence). Aucune intégration runtime, aucun accès à la production, au Bureau Pilote ni aux
données réelles. C'est un atelier libre : il garde des
fiches de mémoire que vous validez ou refusez, pose une question de contrôle à la fois et permet de
la reporter (« plus tard ») ou de la classer, tout en oubliant sur demande. Les règles des trois
thèmes de l'ancienne démonstration (`bilan`, `ton`, `reunion`) ne sont pas importées : l'atelier
part de vos échanges et de vos validations. Toute mémoire proposée doit être validée explicitement
avant d'être retenue.

L'ancienne démonstration console textuelle ci-dessous est conservée pour l'historique ; elle ne
décrit pas le comportement de ce prototype graphique.

## Lancer le prototype

Une seule commande, depuis la racine du projet (Windows PowerShell ou pwsh) :

```powershell
powershell -ExecutionPolicy Bypass -File recherche/memoire-compagnon/Demarrer-compagnon.ps1
pwsh -File recherche/memoire-compagnon/Demarrer-compagnon.ps1 -Recette
pwsh -File recherche/memoire-compagnon/Demarrer-compagnon.ps1 -SansNavigateur -Dossier essai-01
pwsh -File recherche/memoire-compagnon/Demarrer-compagnon.ps1 -ModeleCharge
pwsh -File recherche/memoire-compagnon/Demarrer-compagnon.ps1 -ModeleCharge -Semaines
```

| Paramètre | Effet |
| --- | --- |
| *(aucun)* | dossier `ouverte-v2`, navigateur ouvert sur le bureau |
| `-Dossier <nom>` | sous-dossier du banc pour un essai neuf (lettres, chiffres, tirets) ; ignoré avec `-Recette` et `-Semaines` |
| `-SansNavigateur` | n'ouvre pas le navigateur par défaut ; sans effet avec `-Recette` et `-Semaines` |
| `-Recette` | exécute `recette_ouverte.py` en console, sans bureau ni navigateur |
| `-ModeleCharge` | envoie les requêtes d'inférence au moteur déjà en service sur `127.0.0.1:8080` au lieu de démarrer Qwen |
| `-Semaines` | exige `-ModeleCharge` : exécute `semaines.py` en console, sans bureau ni navigateur |

Le script crée `D:/temp/kiara-compagnon-lab` au besoin, réutilise `deps` (sinon installe
`psutil==7.2.2` par `uv pip install --target`), vérifie que les ports nécessaires sont libres
(29361 toujours ; 29362 seulement sans `-ModeleCharge` ; 29367 seulement pour le bureau), démarre
les services llama.cpp attendus puis attend leur santé réelle et le PID attendu avant de continuer.
`PYTHONPATH`, `PYTHONUTF8`, `PYTHONDONTWRITEBYTECODE`, `TEMP` et `TMP` (dirigés vers le banc) ne
valent que pour ce processus et ses enfants, puis sont restaurés. Chaque exécution écrit ses
journaux dans un sous-dossier unique du banc, supprimé après un succès (fichiers connus de cette
exécution puis dossier vide) et conservé en cas d'échec, pour diagnostic.

Sous Windows, le `python.exe` du venv délègue au python enfant qui écoute réellement le port. Pour le
bureau uniquement, le script accepte donc le PID qu'il a lancé ou son enfant direct, identifié par
`Get-CimInstance Win32_Process` (`ParentProcessId`). Si le port appartient à un autre processus,
le démarrage échoue avec l'erreur d'attribution, sans la masquer.

La touche Entrée arrête le prototype : le bureau reçoit une commande HTTP `POST /arret` accompagnée
d'un secret aléatoire (variable `KIARA_LAB_STOP`, en-tête `X-Kiara-Stop` qu'attend `bureau.py`), puis,
à défaut, le PID lancé par le script et son enfant direct sont arrêtés. Les autres processus du poste
ne sont pas touchés.

Avec `-Recette`, `recette_ouverte.py` est appelé directement dans la console
(`& $Python (Join-Path $Source 'recette_ouverte.py')`), sans `--dossier` : son code de sortie est
renvoyé tel quel, rien n'est lancé sur le port 29367, aucun navigateur ne s'ouvre et aucune touche
n'est attendue. Les services locaux sont arrêtés dans tous les cas.

## Réutiliser le modèle déjà chargé (`-ModeleCharge`)

`-ModeleCharge` ne démarre aucun service de langage : le prototype envoie ses requêtes d'inférence au
moteur déjà en service sur `127.0.0.1:8080`, qui sert aussi le Bureau Kiara. Il ne modifie ni la
configuration de ce moteur, ni les données des comptes, ni les installations, et ne l'arrête ni ne le
relance. Le script vérifie d'abord, en lecture seule :

1. `GET http://127.0.0.1:8080/v1/models` ; la réponse doit exposer **un seul** modèle, dont le nom
   (nom de fichier sans `.gguf`) vaut `Mistral-5-Nano-Uncensored-Basalt`. Tout autre cas — moteur
   injoignable, aucun modèle, plusieurs modèles, nom différent — arrête le script avant tout
   démarrage, avec le nom réellement exposé.
2. Le prototype reçoit `KIARA_COMPAGNON_LLM_MODEL` (l'identifiant exact exposé) et
   `KIARA_COMPAGNON_LLM_URL=http://127.0.0.1:8080/v1/chat/completions`, puis ces variables sont
   restaurées à la sortie.
3. Le fichier Qwen et le port 29362 ne sont ni testés ni utilisés. Le banc garde son propre index
   vectoriel et son modèle d'embeddings CPU (port 29361), qui consomment RAM, disque et processeur.

Le moteur en service n'est pas réservé au banc : ses autres usages et les requêtes du banc se
partagent la même capacité, si bien qu'une génération ailleurs allonge les réponses et que le banc
occupe le moteur pendant ses propres appels. Aucune isolation de charge n'est garantie.

Avec ce modèle, `raisonnement.py` emploie par défaut sa variante compacte de consignes (moins de
jetons de consigne par appel) ; `KIARA_COMPAGNON_MODE=reference` rétablit les consignes de
référence et `KIARA_COMPAGNON_MODE=compact` force la variante compacte quel que soit le modèle.
Le script ne change ni ce mode ni le contrat des fiches.

`-Semaines` exige `-ModeleCharge` et lance `semaines.py` dans la console, sans bureau ni navigateur,
avec les mêmes embeddings et le même moteur en service ; son code de sortie est renvoyé tel quel. Le
fichier doit être présent dans ce dossier (sinon le script s'arrête en le nommant).

### Coûts en jetons

- Pas de chargement de modèle supplémentaire : le moteur reste celui déjà en service et aucune copie
  du modèle n'est ajoutée. Le banc consomme en revanche son index vectoriel et son modèle d'embeddings
  CPU (port 29361) en RAM et en processeur, et ses appels occupent le moteur partagé.
- Chaque appel au modèle envoie la consigne système, le contexte (date, calendrier, fiches,
  historique, message) et reçoit une réponse JSON courte. Les jetons facturés sont la somme des
  jetons d'entrée et de sortie de ces appels ; le nombre dépend donc de la taille réelle des fiches
  et de l'historique, pas d'une constante. Aucune estimation chiffrée n'est donnée ici : elle
  varierait selon les données du banc.
- Le contexte est borné par le code (`raisonnement.py` : fiches détaillées puis résumées, historique
  tronqué, réponse limitée), ce qui plafonne les appels les plus longs ; la variante compacte réduit
  la part fixe de la consigne.
- Pour connaître le coût réel d'une session, lancer avec `KIARA_COMPAGNON_MESURES=1` : chaque appel
  ajoute alors un dictionnaire à `raisonnement.MESURES` (`nom`, `model`, `ms`, `entree`, `sortie`,
  `cache`, `reflexion`, `prompt_ms`, `generation_ms`, `systeme`, `contexte`), gardé en mémoire
  seulement, sans raisonnement privé, et jamais écrit sur disque par ce prototype.

### Banc de coûts (`couts.py`)

Reproductible depuis ce poste, dans `recherche/memoire-compagnon`, avec le venv existant. Ce banc
travaille sur un corpus fictif, ne lit ni n'écrit de stockage et n'a pas besoin d'OpenViking :

```powershell
cd 'D:/Serveur IA/recherche/memoire-compagnon'
$env:KIARA_COMPAGNON_LLM_URL = 'http://127.0.0.1:8080/v1/chat/completions'
$env:KIARA_COMPAGNON_LLM_MODEL = 'Mistral-5-Nano-Uncensored-Basalt'
D:/OpenViking/venv/Scripts/python.exe couts.py --tours 1
```

Le script active lui-même `KIARA_COMPAGNON_MESURES=1` et alterne les modes `reference` et `compact`
sur le même corpus ; il interroge le tokenizer sur `127.0.0.1:8080/tokenize` par défaut
(`KIARA_COMPAGNON_TOKENIZE_URL` pour une autre adresse). Il affiche une ligne JSON par appel puis un
bilan, et renvoie un code de sortie non nul si un cas s'écarte du contrôle attendu ou si les deux
variantes produisent les mêmes consignes. Ce code non nul ne désigne pas forcément la variante
compacte : une référence en échec le provoque aussi. Vérifier chaque variante séparément et ne
conclure à un écart de comparaison que si la référence passe elle-même.

## Données et limites

- Mono-compte fictif `demo`, profil local ; aucun compte réel, aucune donnée réelle.
- Données persistantes dans `D:/temp/kiara-compagnon-lab/<dossier>` : mémoire et index vectoriel. Les
  journaux d'une exécution réussie sont retirés par le script ; supprimer le dossier du prototype
  suffit à repartir de zéro.
- Le compagnon n'intervient que dans le créneau 8 h – 20 h ; en dehors, il reste silencieux.
- Toute proposition de mémoire attend une validation explicite de l'utilisateur.
- Aucun appel hors boucle locale ; ni production, ni Bureau Pilote, ni données réelles.
- La page `compagnon.html` doit accompagner `bureau.py` dans ce dossier.
- **Oubli** : une fiche oubliée est retirée et une tombe empêche qu'elle revienne par une nouvelle
  proposition ; l'historique du dialogue est coupé, mais les anciens messages restent affichés et
  rien n'efface rétroactivement ce que vous avez déjà lu.
- **Latence** : chaque échange appelle les embeddings locaux puis le modèle ; la réponse prend
  plusieurs secondes et la page reste occupée pendant ce temps. Avec `-ModeleCharge`, le moteur en
  service est partagé avec ses autres usages : une génération longue ailleurs peut allonger la
  réponse.
- **Pas de garantie d'alarme** : les questions de contrôle sont des initiatives du compagnon, dans
  le créneau 8 h – 20 h ; aucune heure précise n'est garantie et rien ne remplace un rappel ou une
  alarme système.

## Bureau expérimental

- Temporisations : 60 s après une intervention de l'utilisateur, 1 h après un silence du modèle, 5 min
  après une erreur.
- L'historique envoyé se limite aux 4 derniers messages (variante compacte).
- Une décision de priorité (promotion, mise en attente, reprise, retour à la normale) est distincte
  d'un suivi d'avancement : un avancement se dit dans la réponse et ne crée pas de fiche, sauf demande
  explicite de mémoriser.

## Tests rapides

Quatre suites s'exécutent sans modèle ni service : raisonnement et stockage natif simulés, base
SQLite temporaire sous `D:/temp/kiara-compagnon-lab`. Depuis `recherche/memoire-compagnon` :

```powershell
cd 'D:/Serveur IA/recherche/memoire-compagnon'
foreach ($suite in 'test_atelier','test_arbitrages','test_reactivite','test_revision_attente') {
  D:/OpenViking/venv/Scripts/python.exe -m unittest $suite
}
```

`test_atelier` couvre l'Atelier, `test_arbitrages` les arbitrages de priorité, `test_reactivite` les
temporisations du Bureau, `test_revision_attente` les révisions d'une cible déjà en attente.

## Prototype console historique (trois thèmes)

L'ancienne démonstration textuelle reste utilisable pour l'historique ; elle se limite aux trois
thèmes `bilan`, `ton` et `reunion`. Le prototype de référence est désormais le bureau graphique
ci-dessus.

### Rôles des fichiers

| Fichier | Rôle |
| --- | --- |
| `stockage.py` | Mémoire canonique dans un Workspace isolé (SQLite) et index vectoriel OpenViking sous le banc. |
| `analyse.py` | Garde-fous français déterministes, puis classement et synthèse par le modèle local ; échoue fermé. |
| `compagnon.py` | Règles, indices, exceptions du jour, oublis, question en attente ; aucun texte brut conservé. |
| `demo.py` | Démonstration interactive (utilisateur fictif `demo`). |
| `evaluation.py` | Mesure en lecture seule : 16 phrases de classement, 6 situations de réflexion. |
| `recette.py` | Recette autonome : 60 vérifications synthétiques sur trois mois simulés, dans un dossier aléatoire du banc. |

## Services locaux

Les deux services llama.cpp ci-dessous sont utilisés par le prototype.

- `127.0.0.1:29361` : embeddings (`embeddinggemma-300m-qat-Q4_0.gguf`, alias `eg`), utilisés par
  `stockage.py` pour l'index vectoriel.
- `127.0.0.1:29362` : modèle de langage (`Qwen3-VL-8B-Instruct`, alias `qwen`), utilisé par
  `analyse.py` pour classer les phrases et rédiger les réponses. Avec `-ModeleCharge`, ce service
  n'est pas démarré : le prototype utilise le moteur déjà chargé sur `127.0.0.1:8080`
  (`Mistral-5-Nano-Uncensored-Basalt`), voir la section correspondante.

### 1. Dossier de banc, dépendances et chemin Python

```powershell
$dir = 'D:/temp/kiara-compagnon-lab'
if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
uv pip install --target "$dir/deps" --python D:/OpenViking/venv/Scripts/python.exe psutil==7.2.2
$env:PYTHONPATH = "$dir/deps"
```

### 2. Démarrage des deux services (objets de processus conservés)

Ouvrir une session PowerShell et garder `$embed` et `$qwen` : ils servent au nettoyage final.

```powershell
$dir = 'D:/temp/kiara-compagnon-lab'
$embed = Start-Process D:/OpenViking/llama-cpu-b12977/llama-server.exe -WorkingDirectory $dir -WindowStyle Hidden -PassThru -ArgumentList '--host 127.0.0.1 --port 29361 -m D:/OpenViking/models/embeddinggemma-300m-qat-Q4_0.gguf --alias eg --embedding --embd-normalize 2 --device none -ngl 0 -t 4 -c 2048 -b 2048 -ub 2048' -RedirectStandardError "$dir/eg.log"
$qwen = Start-Process D:/OpenViking/llama-cpu-b12977/llama-server.exe -WorkingDirectory $dir -WindowStyle Hidden -PassThru -ArgumentList '--host 127.0.0.1 --port 29362 -m E:/Test3D/spellcast3d/models/qwen-image/Qwen3-VL-8B-Instruct-UD-Q4_K_XL.gguf --alias qwen --device none -ngl 0 -t 6 -c 8192 -np 1' -RedirectStandardError "$dir/qwen.log"
```

### 3. Attente de la santé des deux services

```powershell
foreach ($port in 29361, 29362) {
  for ($i = 0; $i -lt 60; $i++) {
    try { Invoke-WebRequest "http://127.0.0.1:$port/health" -TimeoutSec 2 -UseBasicParsing | Out-Null; break }
    catch { Start-Sleep -Seconds 2 }
  }
  if ($i -ge 60) { throw "Service $port indisponible" }
}
```

### 4. Lancement des scripts, depuis la racine du projet

```powershell
$env:PYTHONPATH = 'D:/temp/kiara-compagnon-lab/deps'
D:/OpenViking/venv/Scripts/python.exe recherche/memoire-compagnon/evaluation.py
D:/OpenViking/venv/Scripts/python.exe recherche/memoire-compagnon/demo.py
D:/OpenViking/venv/Scripts/python.exe recherche/memoire-compagnon/recette.py
```

La recette se lance ainsi, sans argument : elle crée son propre sous-dossier aléatoire du banc,
n'écrit aucune donnée réelle et ne supprime rien. Chaque script ajoute son propre dossier à
`sys.path` ; `PYTHONPATH` ne sert qu'aux dépendances du banc.

Pour dérouler la démonstration sur un espace vierge sans supprimer les anciennes données, mettre
de côté le dossier existant puis relancer ; `demo.py` recrée un dossier vide :

```powershell
$demo = 'D:/temp/kiara-compagnon-lab/demo'
if (Test-Path $demo) { Move-Item $demo "$demo-archive-$(Get-Date -Format yyyyMMdd-HHmmss)" }
D:/OpenViking/venv/Scripts/python.exe recherche/memoire-compagnon/demo.py
```

## Commandes de la démonstration

| Saisie | Effet |
| --- | --- |
| une phrase | observée, action affichée en français, puis question oui/non possible |
| `? une question` | recherche locale, exceptions du jour appliquées, puis synthèse |
| `/attente` | reprend la question laissée sans réponse |
| `/date 2026-01-03T09:00:00` | simule le temps (date seule ⇒ 10:00) |
| `/pause` / `/reprendre` | suspend les questions / les réactive et réfléchit aussitôt |
| `/profil` | valeurs connues : `bilan`, `ton`, `reunion` |
| `/aide`, `/quitter` | aide, sortie |

Quand la mémoire ne permet pas de répondre, la démonstration affiche « Je n'ai rien de sûr à ce
sujet. » et non un code interne.

## Rejouer la recette

```text
/date 2026-01-05T08:10:00
Ce matin, j'ai consulté mon bilan à 8 h.
/date 2026-01-06T09:00:00
D'habitude, mon bilan du matin tombe à 8 h.
    (deux indices sur deux jours → question ; répondre oui)
Je préfère le tutoiement
pour les réunions, traite le budget en premier
/profil
? à quelle heure est mon bilan      (règle issue de la réponse : 8 h)
Désormais, je veux mon bilan quotidien à 9 h.
? à quelle heure est mon bilan      (9 h)
Aujourd'hui seulement, je veux mon bilan à 10 h.
? à quelle heure est mon bilan      (l'exception du jour prime : 10 h)
/date 2026-01-07T09:30:00
? à quelle heure est mon bilan      (retour à la règle : 9 h)
oublie le ton
/profil
```

Vérifier : une seule question à la fois, aucun doublon sur une phrase rejouée, `/pause` bloque les
questions, `/attente` retrouve une question non répondue, la tombe d'oubli empêche la règle de
revenir, et un refus ne supprime que les indices de la proposition refusée — de nouvelles
observations peuvent la reproposer.

## Limites connues

- Trois clés seulement (`bilan`, `ton`, `reunion`) ; reformuler autrement peut être mal classé.
- Une exception ne vaut que pour le jour indiqué et expire ensuite.
- `chercher` renvoie au mieux trois fiches ; la synthèse reste fondée uniquement sur elles.
- Mono-utilisateur ; identifiants lowercase ASCII ; temps simulé uniquement via `/date`.
- Aucun appel hors boucle locale ; aucune donnée réelle, ni production, ni Bureau Pilote.

## Versions

- Python 3.11.14 de `D:/OpenViking/venv`, OpenViking `0.5.1` (index vectoriel).
- llama.cpp build `b12977` (`D:/OpenViking/llama-cpu-b12977`).
- `psutil==7.2.2` installé dans `D:/temp/kiara-compagnon-lab/deps` pour les scénarios qui en ont
  besoin ; les scripts ci-dessus ne l'importent pas.

## Nettoyage

Arrêter uniquement les deux processus créés par cette session, via leurs objets, s'ils tournent
encore :

```powershell
foreach ($p in @($embed, $qwen)) {
  if ($p) { $p.Refresh(); if (-not $p.HasExited) { Stop-Process -Id $p.Id } }
}
```

Les données du banc restent sous `D:/temp/kiara-compagnon-lab` (fichiers régénérables) ; ne rien
supprimer ici et ne toucher ni à la production, ni au Bureau Pilote, ni aux données réelles.

## Quand le compagnon peut intervenir

Le prototype apprend un rythme par personne. Les tables locales `relation_etat` et
`relation_preuves` restent hors de l’index OpenViking et des mémoires de projet.
La fenêtre habituelle va de 8 h à 20 h, à l’heure du serveur.

- « Plus tard » reporte la question d’une heure au minimum. Un seul report par
  jour et par créneau de quatre heures compte, à l’heure de présentation.
- Chaque report vaut +1. Une invitation explicite à reprendre vaut −1 et prend
  la place du report de la même journée dans le même créneau. Le poids diminue
  de moitié en 14 jours. À partir de 1,5, le compagnon évite ce créneau.
  La base conserve au plus 64 observations par personne, sans texte du dialogue.
- Une demande de calme peut préciser une durée de 1 à 10 080 minutes.
  Sans durée, elle reste active jusqu’à la reprise. Une invitation à reprendre
  prime sur le rythme appris pendant une heure par défaut. La pause manuelle
  reste prioritaire. La lever annule le calme demandé, sans effacer les observations.
- Le modèle peut mal interpréter une phrase. Vérifier la confirmation. Pour
  écarter une question précise, utiliser « Classer ». Une réponse ordinaire et
  une question sans réponse ne modifient pas le score.

Depuis la racine du dépôt, après avoir arrêté le compagnon de laboratoire,
rejouer les quatre semaines fictives avec le modèle déjà chargé en ajoutant
`-ModeleCharge -Relation` à la commande de lancement. Cette option crée un
dossier isolé et un service d’embeddings temporaire. Elle ne change pas de modèle.
`nuances.py` vérifie séparément huit messages, avec les variables de modèle et
d’URL du banc, sans index. Les contrôles hors réseau sont dans `test_relation.py`
et `test_signaux.py`. Le guide Word détaille les essais et leurs limites à partir
de la page 43.


Une demande de calme reconnue déclenche une seconde lecture du message avec
l’heure locale et la date du lendemain. Le modèle donne la portée de la demande
et une date de fin ou une durée en minutes. Une fin invalide ou un contrôle
indisponible laisse le rythme inchangé et déclenche un avertissement. Les
simulations comptent séparément les appels de contrôle dans le budget total.

## Pertinence des interventions (version 1.5)

Le compagnon réexamine un report si son échéance est dépassée ou si une
priorité concurrente a été validée depuis sa présentation. La priorité est
datée au jour près. Une priorité du même jour peut donc aussi déclencher un
réexamen. Kiara peut garder le silence. Un report encore valable peut revenir
sans nouvel appel. Le filtre des nouvelles questions contrôle la longueur
(160 caractères), les répétitions récentes, les identifiants internes et la
présence d’une seule question. Une paraphrase peut encore lui échapper.

Comme pour le calme, une demande de reprise reconnue passe par une seconde
lecture du message sans historique ni fiches. Seule une invitation explicite
autorise la reprise. En cas d’incertitude ou d’erreur du contrôle, le rythme
précédent reste en vigueur. La pause manuelle garde la priorité.

Lancer naturel.py avec le même interpréteur et les mêmes variables que
nuances.py pour rejouer huit échanges fictifs. Chaque écart est affiché et
entraîne un code de sortie non nul. Les tests hors réseau complémentaires
sont dans test_style.py et test_pertinence.py. Les scénarios -Relation et
-Semaines utilisent le stockage du laboratoire. Le guide Word détaille la
comparaison pages 51 à 53.
