Zuerst lesen: wie aus einem Grundkoerper ein Gegenstand wird (gilt fuer 3D und 2D), und wie man natur.js und dinge.js einbaut

# Vom Grundkoerper zum Gegenstand

Ein Kegel ist kein Baum und eine gelbe Scheibe keine Muenze. Der Unterschied
sind immer dieselben acht Handgriffe. Pruefe jedes Ding im Spiel daran:

1. **Mehrere Teile statt einem.** Baum = Stamm + vier bis sechs Stufen. Muenze =
   Scheibe + Rand + Zeichen. Plattform = Rumpf + Decke + Lappen + Steine + Wurzeln. Ein einzelner
   Grundkoerper ist fast immer zu wenig.
2. **Der Umriss ist nicht glatt.** Gezackter Rand, Ueberstand, Ausbuchtung. Der
   Umriss wird zuerst gesehen; ist er ein Dreieck oder Rechteck, sieht das Ding
   roh aus, egal was darauf gemalt ist.
3. **Es steht auf dem Boden.** Ein Stamm oder Fuss und darunter ein weicher
   dunkler Fleck (`kontaktschatten`). Ohne Fleck schwebt alles.
4. **Farbe aendert sich innerhalb des Dings.** Oben und an Spitzen heller,
   unten und innen dunkler, die Unterseite fast schwarz. `faerbe()` macht das je
   Ecke, ganz ohne Textur.
5. **Nichts ist exakt regelmaessig.** Jedes Teil etwas anders gedreht, geneigt,
   gross und gefaerbt, mit FESTEM Zufall (`zufall(seed)`), damit derselbe Baum
   bei jedem Laden gleich aussieht. Anderer seed = anderer Baum.
6. **Kanten haben eine Fase oder einen Rand.** Der helle Ring um die Muenze, der
   Wulst an der Sprungfeder, die ueberstehende Decke der Plattform.
7. **Glaenzendes glaenzt, Mattes ist matt.** Metall: `metalness` um 0.45,
   `roughness` um 0.3 und etwas `emissive` in der eigenen Farbe (ohne
   Umgebungsbild wird reines Metall schwarz). Laub, Erde, Fels: `roughness` 0.9.
8. **Es bewegt sich ein wenig.** Baeume wiegen, Muenzen drehen und wippen,
   Fahnen wehen, Federn stauchen. Dafuer gibt es `userData.wiegen(zeit)`,
   `drehen`, `wehen`, `druecken`.

Dazu fuer die ganze Szene: ein `HemisphereLight` (Himmel hell, Boden dunkel)
plus EIN gerichtetes warmes Licht; sonst sind Schattenseiten schwarz. Und
`scene.fog` in der Himmelsfarbe, damit Fernes blasser wird.

# Die Bausteine

| Datei | Inhalt |
|---|---|
| `grund.js` | `zufall`, `stoff`, `knittern`, `faerbe`, `kontaktschatten`, `misch` |
| `natur.js` | `tanne`, `laubbaum`, `busch`, `fels`, `grasbueschel`, `wolke` |
| `dinge.js` | `muenze`, `sprungfeder`, `stacheln`, `fahne`, `plattform` |
| `vorschau.html` | zeigt alles nebeneinander, jeweils neben der rohen Grundform |

Einbauen: die drei `.js`-Dateien in den Ordner kopieren, den der Server
ausliefert (z.B. `cp mc_skills/spielgrafik/*.js static/js/bausteine/`), dann

```js
import * as THREE from './vendor/three.module.js';      // so wie das Projekt three.js schon einbindet
import { tanne, fels } from './bausteine/natur.js';
import { muenze, plattform } from './bausteine/dinge.js';

const baum = tanne(THREE, { hoehe: 3, seed: 7 });        // Fusspunkt bei y = 0
baum.position.set(4, bodenHoehe, -2);
scene.add(baum);
// im Spieltakt:  baum.userData.wiegen(zeitInSekunden);
```

Jede Funktion bekommt `THREE` als ersten Wert und gibt eine `THREE.Group`
zurueck. Farben, Groesse und `seed` stehen im zweiten Wert; was es gibt, steht
ueber jeder Funktion. Fuer eine andere Welt reichen andere Farben:
`tanne(THREE, {schnee: true})`, `laubbaum(THREE, {farbe: 0xd9822b})` fuer Herbst,
`fels(THREE, {decke: 0xff7a2a, farbe: 0x2a2430})` fuer Lava,
`plattform(THREE, {decke: 0xf3f7ff, rumpf: 0x7d8794})` fuer Eis.

`plattform` nimmt auch kachelbare Bilder: `deckeBild` und `rumpfBild` sind
geladene Texturen. Die begehbare Flaeche bleibt exakt `breite` x `tiefe`, ihre
Oberkante liegt bei y = 0: die Spielregeln aendern sich durch die schoenere
Form nicht.

Ansehen: `vorschau.html` mit in den ausgelieferten Ordner kopieren und mit
`browser_check` oeffnen, z.B.
`http://127.0.0.1:PORT/js/bausteine/vorschau.html?three=../vendor/three.module.js`
(`&schnee=1` zeigt die Wintervariante).

# Was hier fehlt, selbst bauen, nach demselben Muster

Gegner, Kisten, Pilze, Kristalle, Laternen, Zaeune, Bruecken: erst die Teile
aufzaehlen (Handgriff 1), dann Umriss, Stand, Farbverlauf, Unregelmaessigkeit,
Rand, Glanz, Bewegung. Eine eigene Funktion je Ding, mit `seed` und Farben als
Werten, im Stil von `natur.js`.

In einem 2D-Spiel (Canvas) gelten dieselben Handgriffe: mehrere Formen je Ding,
gebrochener Umriss, dunkle Ellipse am Boden, Verlauf statt Vollfarbe
(`createLinearGradient`), heller Rand oben links, dunkler unten rechts.

Viele gleiche Dinge (hundert Baeume): nicht hundertmal neu bauen. Vier bis sechs
Varianten mit verschiedenem seed bauen und mit `variante.clone()` verteilen;
die Geometrie wird dabei geteilt.
