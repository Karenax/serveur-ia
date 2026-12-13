# Relais Windows avec la barre d’applications corrigée — 13 décembre 2026

## Objet

Le Bureau Windows utilise l’interface embarquée dans `kiara-relay.exe` (dossier
`desktop-pilot`). Les changements de `agent/web` ne sont donc pas visibles dans
l’application Windows sans reconstruire ce relais.

## Modifications d’interface

- Tous les noms d’applications sont affichés dans la barre, sans le traitement
  spécial qui limitait les libellés à Projet, Notes et Réunions.
- Un clic droit (ou Maj+F10) sur une icône ouvre **Masquer [application]**. Le
  choix est mémorisé dans `kiara-desktop-hidden-apps`. Les applications masquées
  se rétablissent par les options de la barre ou le menu contextuel.
- Un bouton **Retour** est placé après le bouton **Bureau**. Il est désactivé
  sans historique et respecte les brouillons non enregistrés.
- L’aide du Bureau décrit le masquage et le rétablissement.

## Construction

- `client-qwen/Build-Client.ps1` : la vérification TLS utilise maintenant des
  guillemets compatibles avec Windows PowerShell 5.1.
- Le manifeste WireGuard absent a été régénéré à partir du binaire reconstruit
  par `Build-WireGuard.ps1` avec Go 1.27.5.
- Le relais a été construit avec `-Relay -DesktopPilot -SkipManifest` dans
  `D:\temp\kiara-4.0.57-candidat`. Le test natif du relais est réussi.
- Le relais produit mesure 116 921 620 octets et contient les nouveaux assets
  `desktop-pilot` (`index-CnRsugAY.js`).

## Installation

- Sauvegarde de l’ancien relais :
  `D:\Kiara\Kiara\kiara-relay-avant-20261213-1635.exe`.
- Nouveau relais installé :
  `D:\Kiara\Kiara\kiara-relay.exe`.
- Le relais a ensuite été intégré à l’installateur
  `Kiara_4.0.57_x64-setup.exe`, publié sur le canal Windows avec le manifeste
  signé `kiara-4.0.57.json`. Le poste de production est en 4.0.57 ; le service
  Projets reste sur la base 4.0.56 corrigée.

## Vérifications

- Tests ciblés de la barre : 66 réussis.
- `tsc -b` sans erreur ; builds web et `desktop-pilot` réussis.
- `ux:check` : aucun nouvel avertissement sur les fichiers modifiés.
- L’auto-test du relais reconstruit est réussi.

## Retour arrière

Arrêter Kiara, restaurer
`D:\Kiara\Kiara\kiara-relay-avant-20261213-1635.exe` vers
`D:\Kiara\Kiara\kiara-relay.exe`, puis relancer Kiara.

## Publication 4.0.57

L’installateur Tauri a été construit avec le relais reconstruit et la capture
4.0.56, puis publié dans `D:\Kiara\donnees-lanceur\installateurs`. Le canal
annonce `desktop_version: 4.0.57` ; le lot et ses empreintes sont dans
`installation-kiara/lots/4.0.57`. Le service Projets reste sur la base 4.0.56
corrigée.
