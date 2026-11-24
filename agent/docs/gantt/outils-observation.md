# Outils d'observation de la référence

Rédigé le 24 novembre 2026. Hors carte : outillage d'intégration qui rend les cartes
GAN-A01, A04, A05, A06 et A07 reproductibles.

La distribution de référence et ses captures restent **hors du dépôt**, sous
`toolchain/ganttproject-3.3.3330/`, exclu par `.gitignore`. Ce document conserve ce qu'il
faut pour reconstituer l'installation et rejouer une observation, sans y mettre un octet
amont.

## Installation

| Élément | Valeur |
| --- | --- |
| Application | archive officielle `ganttproject-3.3.3330.zip`, 54 858 538 octets, SHA-256 `331c71cfd14c2638dc3c44b51f6eeac665748c4674d79a06316a1fc70dc4e9d7` |
| Décompressée dans | `toolchain/ganttproject-3.3.3330/app/` |
| JRE | Liberica Full JDK **21.0.5** (JavaFX inclus), 306 917 399 octets, SHA-256 `b4d7a719b28efbc0d47d9ae2e3bd075ecf77bbbd15c7d5bf817231d7fad95e11` |
| JRE décompressé dans | `toolchain/java/jdk-21.0.5-full/` |

L'archive multiplateforme ne contient pas de JRE : le lanceur `ganttproject.exe` (82 Ko)
échoue sans Java. Un JRE ordinaire ne suffit pas non plus, l'application exige JavaFX et
ouvre des paquets `com.sun.javafx`. Le choix de Liberica **Full** vient de là.

L'installation ne demande aucun droit administrateur : tout tient dans deux archives
décompressées sur `D:`.

## Lancement

`toolchain/ganttproject-3.3.3330/launch.sh` reproduit `ganttproject.bat` en pointant sur le
JRE portable. Les points qui comptent :

```bash
cd ".../ganttproject-3.3.3330/app"
MSYS2_ARG_CONV_EXCL='*' "$JAVA" \
  -Dgpcloud=prod -Dorg.jooq.no-logo=true -Xmx2048m -ea -Dsun.java2d.d3d=false \
  --add-exports javafx.controls/com.sun.javafx.scene.control.behavior=ALL-UNNAMED \
  --add-exports javafx.base/com.sun.javafx=ALL-UNNAMED \
  --add-opens java.desktop/sun.swing=ALL-UNNAMED \
  -classpath '.;eclipsito.jar;lib/slf4j-api-2.0.4.jar;lib/slf4j-jdk14-2.0.4.jar' \
  com.bardsoftware.eclipsito.Launch \
  --verbosity 4 --version-dirs 'plugins;~/.ganttproject.d/updates' \
  --app net.sourceforge.ganttproject.GanttProject -log true
```

La liste complète des `--add-exports` figure dans `ganttproject.bat`, livré avec
l'application : la recopier depuis cette source plutôt que de la reconstituer.

Trois pièges rencontrés, à garder en tête pour rejouer :

- `MSYS2_ARG_CONV_EXCL='*'` est nécessaire pour que Git Bash ne réécrive pas les chemins
  contenus dans les options Java.
- Un `.bat` lancé depuis Git Bash doit être appelé par son **chemin Windows absolu** ;
  `cmd //c run.bat` échoue silencieusement.
- `cd /d "%~dp0"` casse quand le répertoire se termine par `\` dans des guillemets. Passer
  par un chemin sans barre finale.

## Capture d'une fenêtre

`capture.ps1` met la fenêtre au premier plan (elle refuse de venir devant sans
`AppActivate`, un simple `SetForegroundWindow` ne suffit pas), puis copie sa zone à l'écran.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File capture.ps1 -Out "D:\...\capture.png"
```

Vérifier la ligne `premier_plan=True` : sinon la capture montre la fenêtre qui recouvre,
pas la référence.

## Séquences d'actions

`seq.ps1` exécute une liste d'actions séparées par `;` sur la fenêtre de référence :

| Action | Effet |
| --- | --- |
| `click:X:Y` | clic à `X,Y` relatifs au coin haut-gauche de la fenêtre |
| `keys:TEXTE` | frappe au clavier, syntaxe `SendKeys` (`^` = Ctrl, `%` = Alt, `+` = Maj) |
| `esc`, `enter`, `tab` | touches simples |
| `sleep:MS` | attente |
| `capture:nom.png` | capture plein écran dans le répertoire de captures |

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File seq.ps1 -Seq "esc;sleep:800;keys:^t;sleep:1200;capture:20-tache.png"
```

Les captures passent en **plein écran** et non en fenêtre : les boîtes de dialogue
dépassent souvent du cadre de la fenêtre principale.

## Ce que l'automatisation ne donne pas

L'arbre d'accessibilité est vide : la fenêtre est un `SunAwtFrame` et `uia.ps1` retourne
`descendants=0`. Sans Java Access Bridge activé, aucune automatisation par UI Automation
n'est possible. Les libellés de menus et les raccourcis ont donc été relevés **par lecture
des captures**, pas par extraction machine.

Conséquence pratique : toute mesure de comportement (GAN-A05, A06, A07) demande une
séquence scriptée et une vérification visuelle. Prévoir des cibles larges et un clic de
raffermissement, un clic sur une boîte de dialogue non active étant consommé par
l'activation.

## Rejouer une observation

```bash
# 1. lancer
bash "/d/Serveur IA/toolchain/ganttproject-3.3.3330/launch.sh" &
# 2. attendre la fenêtre
powershell -NoProfile -Command 'Get-Process java | Select-Object MainWindowTitle'
# 3. relever, capturer, fermer
powershell -NoProfile -ExecutionPolicy Bypass -File seq.ps1 -Seq "keys:^q;sleep:2000"
```

Les captures de la session du 24 novembre 2026 sont dans
`toolchain/ganttproject-3.3.3330/captures/` : fenêtre initiale, six menus, boîte À propos,
création de tâche, enregistrement, propriétés de tâche. Elles ne sont pas versionnées.
