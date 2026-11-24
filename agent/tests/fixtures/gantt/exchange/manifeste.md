# Manifeste des témoins d'échange

Carte **GAN-A07** · Mesuré le 24 novembre 2026 sur GanttProject Desktop 3.3.3330.

Tous les témoins de ce répertoire sortent de la **même** source, un projet jouet de deux
tâches liées, déjà présent au corpus de planification :
[m3-fs-weekend-sortie.gan](../scheduling/m3-fs-weekend-sortie.gan), empreinte
`9278b0af4d1d22f1fc2e73ebd00d129ba72d6bcc7ad8317f88149bb78274c25f`. Les fichiers ont été
produits par les commandes d'export de l'application, sans retouche : ce sont les octets que
la référence a écrits.

Empreintes : [empreintes.txt](empreintes.txt). Analyse et écarts :
[formats-et-collaboration.md](../../../../docs/gantt/formats-et-collaboration.md).

## Témoins

| Fichier | Commande de la référence | Ce que le fichier établit |
| --- | --- | --- |
| `m3-fs-weekend-export.mpx` | Projet › Exporter › Fichier Microsoft Project, langue MPX « français » | Un MPX texte `;` en ANSI, en-têtes et valeurs localisés en français |
| `m3-fs-weekend-export.csv` | Projet › Exporter › Fichier CSV | Un CSV UTF-8, seize colonnes nommées, délimiteur virgule, fin de ligne CRLF |
| `m3-fs-weekend-export.png` | Projet › Exporter › Fichier image matricielle, plage 24/11 → 29/12/2026 | Une image RGB 1494 × 135 du seul diagramme |
| `m3-fs-weekend-export.pdf` | Projet › Exporter › Rapport PDF, A4, portrait, thème Sortavala | Un PDF 1.4 de quatre pages, graphe et tableaux |
| `m3-fs-weekend-html/` | Projet › Exporter › Rapport HTML, thème Samara | Une arborescence de quatre pages liées et deux images |
| `m3-fs-weekend-impression.zip` | Projet › Imprimer › Exporter les pages en tant que fichier | Une archive ZIP contenant une page PNG, format proposé unique |

## Ce que la comparaison des témoins montre

1. **Trois chemins, une seule image.** `m3-fs-weekend-export.png`, l'image du rapport HTML
   (`m3-fs-weekend-html/m3-fs-weekend.png`) et la page extraite de l'archive d'impression
   (`m3-fs-weekend.gan_page0.png`) ont la **même empreinte** `8e63274a…`. L'export d'image,
   l'export HTML et l'impression partagent donc le même rendu de diagramme ; seule
   l'enveloppe change.
2. **Deux exports successifs du CSV sont identiques.** Le CSV a été exporté deux fois, à une
   minute d'intervalle, après deux parcours différents : même empreinte `7ce82601…`.
3. **L'archive d'impression ne contient qu'une page.** Le projet tient sur une page ; le nom
   de la page reprend le nom du document source (`m3-fs-weekend.gan_page0.png`).
4. **Les nommages diffèrent d'un export à l'autre.** CSV et MPX prennent le nom du projet
   (`.csv`, `.mpx`), HTML produit quatre fichiers suffixés (`-tasks`, `-resources`, `-chart`)
   et deux images, l'impression fabrique son propre nom de page.

## Limites

- Aucun témoin d'import : voir l'écart A07-4 de
  [formats-et-collaboration.md](../../../../docs/gantt/formats-et-collaboration.md) — le CSV
  exporté par l'application n'a pas pu être réimporté par la même version.
- Le PDF et le rapport HTML ont été produits une fois seulement : leur reproductibilité
  n'est pas établie, contrairement au CSV et au PNG.
- Les témoins sont des sorties de la référence, pas des attendus de Kiara : ils servent à
  décrire le format, pas à figer un contrat.
