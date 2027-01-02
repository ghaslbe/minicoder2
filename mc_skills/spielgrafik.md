---
check: true
beschreibung: Ein Spiel (Canvas oder three.js) sichtbar schoener machen: erst ansehen, dann gezielt verbessern, wieder ansehen
---
$ARGUMENTS

OPTIK-AUFTRAG -- es geht darum, wie das Spiel AUSSIEHT und sich ANFUEHLT. Die
Spielregeln, Level und die Steuerung bleiben, wie sie sind, solange die Aufgabe
nichts anderes sagt. "Laeuft ohne Fehler" reicht nicht: jedes Standbild soll so
aussehen, dass man es gern herzeigt.

1. ERST ANSEHEN, DANN AENDERN. Du beurteilst Bilder, nicht Code. Starte das
   Spiel und spiele es mit browser_check wirklich an: Startknopf klicken, dann
   {"do":"hold","text":"ArrowRight","seconds":3} (Tasten halten) und das
   Bildschirmfoto ansehen. Mach das fuer jede Welt oder Szene, und gib dabei
   "critique":"<ein Satz, was das Bild zeigt>" mit: dann urteilt ein zweiter
   Blick, der nur das Bild kennt und strenger ist als du selbst. Schreibe danach
   in MC-NOTIZEN.md die FUENF schwaechsten Stellen des Bildes auf, ehrlich und
   konkret ("Plattformen sind nackte braune Quader", "Figur hat lila Rand",
   "Himmel und Boden passen farblich nicht"). Diese Liste arbeitest du ab.

2. EIN STIL, EINE PALETTE. Lege in einem Satz den Stil fest und pro Welt fuenf
   Farben (Himmel, Boden hell, Boden dunkel, Akzent, Gefahr) als Konstanten an
   EINER Stelle. Kein reines Grau, Weiss oder Schwarz; Schatten haben einen
   Farbstich, Lichter sind warm oder kuehl, nie neutral.

3. LICHT. Ein weiches Himmelslicht plus EINE gerichtete Sonne mit weichen
   Schatten, dazu ein schwaches Gegenlicht, das Figuren vom Hintergrund loest.
   Nebel in der Himmelsfarbe, damit Fernes verblasst. In three.js: sRGB-Ausgabe,
   filmisches Tone-Mapping, Schatten nur von den Dingen, die es brauchen.
   Jede Figur hat einen Schatten am Boden.

4. FORMEN UND FLAECHEN. Keine nackten Quader, Kugeln und Scheiben. Kanten
   abgerundet oder angefast; Plattformen haben eine Oberseite, die uebersteht
   (Gras, Schnee, Moos), Seiten mit Struktur, und sind nicht alle gleich gross.
   Flaechen tragen eine gekachelte Textur oder einen Farbverlauf statt einer
   einzigen Farbe. Sammelbares glaenzt, dreht sich und schwebt leicht.
   Fuer Baeume, Buesche, Felsen, Wolken, Muenzen, Sprungfedern, Stacheln,
   Fahnen und Plattformen gibt es fertige Bausteine (siehe VORLAGEN am Ende).
   Lies zuerst mc_skills/spielgrafik/LIESMICH.md: dort stehen die acht
   Handgriffe, mit denen aus einem Grundkoerper ein Gegenstand wird. Nach
   ihnen baust du auch alles, wofuer es keinen Baustein gibt.

5. TIEFE. Mindestens drei Ebenen, die sich beim Laufen verschieden schnell
   bewegen: ferner Hintergrund, mittlere Kulisse, Vordergrund, der gelegentlich
   vor der Figur vorbeizieht (Grashalme, Aeste). Dekoration vor UND hinter der
   Spielebene, dicht genug, dass kein Bild leer wirkt.

6. FIGUREN. Sauber freigestellt, ohne farbigen Rand. Mehrere Posen (stehen,
   laufen, springen, fallen, getroffen) statt eines starren Bildes; beim
   Absprung strecken, beim Landen stauchen, zur Laufrichtung drehen. Gegner
   bewegen sich auch im Stand (wippen, blinzeln, flattern). Figur und Gegner
   passen im Stil zusammen und sind im Bild gross genug, um erkennbar zu sein.

7. RUECKMELDUNG. Jede Aktion antwortet sichtbar: Staub beim Landen und
   Abbremsen, Funken beim Einsammeln, eine kleine Wolke beim besiegten Gegner,
   kurzes Aufblitzen und leichtes Kamerawackeln beim Treffer. Die Kamera folgt
   weich und schaut ein Stueck in Laufrichtung voraus. Nichts springt hart um:
   Bewegungen beschleunigen und bremsen.

8. LEBEN IN DER WELT. Auch ohne Eingabe bewegt sich etwas: ziehende Wolken,
   schwankendes Gras, Wetter, Wasser oder Lava in Bewegung, etwas Kleines, das
   vorbeifliegt.

9. ANZEIGE UND BILDSCHIRME. Punkte, Leben und Zeit in einer gestalteten Leiste
   mit eigenen gezeichneten Symbolen, keine Emojis. Start-, Pausen- und
   Endbildschirm im Stil des Spiels, mit weichem Ein- und Ausblenden. Das
   Spielfeld fuellt das Fenster.

10. TEMPO. Es bleibt fluessig: viele gleiche Dinge als Instanzen, Texturen
    hoechstens 1024 px, beim Weltwechsel alte Dinge freigeben. Das Spiel laeuft
    auf jedem Bildschirm gleich schnell: rechne die Spielwelt in festen
    Zeitschritten (z.B. 60 je Sekunde, aus der vergangenen Zeit bestimmt), nie
    "ein Schritt je gezeichnetem Bild". Sonst ist auf einem Bildschirm mit
    120 Bildern je Sekunde alles doppelt so schnell.

Sind in dieser Sitzung oder in der Aufgabe Dienste beschrieben, die Bilder
oder Toene erzeugen, nutze sie fuer Texturen, Posen und Hintergruende, statt
Platzhalter zu zeichnen.

11. ERST DIE GROESSE, DANN DIE ZIERDE. Wirkt eine Stelle trotz Textur billig,
   ist sie meist zu klein, zu flach oder falsch aufgebaut. Ein Wasserbecken, das
   eine halbe Figur breit ist, wird mit keiner Textur ein Teich: mach es
   mehrere Figurenlaengen breit, mit Ufer, sichtbarem Grund und etwas darin.
   Lege fuer jede Verbesserung ein Mass fest, bevor du zeichnest ("Teich: 6
   Figuren breit, Ufer 1/4 Figur"). Aendert das Mass die Welt (breitere
   Luecke), pruefe danach, dass man noch hindurchkommt.

12. ALLES AUS EINER HAND. Was nebeneinander steht, hat denselben Detailgrad: ein
   kantiger Klotzbaum neben einem Baum mit Laub sieht nach Fehler aus. Keine
   Flaeche im Bild ist reines Schwarz, auch keine Unterseite und kein Erdreich
   unter dem Boden: dort gehoeren Erde, Steine, Wurzeln und etwas Licht hin.

NACHWEISEN, DASS MAN ES SIEHT. Lege VOR jeder groesseren Aenderung ein Bild ab
("save":".mc-runtime/bilder/teich-vorher.png") und mach danach mit DENSELBEN
Schritten ein neues, mit "compare":".mc-runtime/bilder/teich-vorher.png" und
"critique". Der Pruefer weiss nicht, welches Bild das neue ist. Sagt er "KEIN
deutlicher Unterschied", ist die Stelle nicht verbessert: aendere Groesse, Form
oder Aufbau. Sagt er, das fruehere sei besser, nimm die Aenderung zurueck. Im
Bericht nennst du nur die Stellen verbessert, bei denen das neue Bild gewann.

ABLAUF: ansehen -> Liste -> eine Gruppe von Punkten umsetzen -> WIEDER ansehen
und gegen die Liste pruefen -> naechste Gruppe. Mindestens drei solche
Durchgaenge, jeder mit "critique". Hoere nicht auf, weil der Code fertig ist,
sondern erst, wenn die Bildkritik jeder Welt keine groben Stellen mehr nennt. Nenne im
finish, was vorher schwach war und was jetzt anders ist.
