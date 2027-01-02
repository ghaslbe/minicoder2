---
check: true
beschreibung: Ein Spiel wirklich anspielen und messen, ob es fair und ueberall gleich schnell ist: Leben, Treffer, Tempo, Bildrate
---
$ARGUMENTS

SPIELTEST-AUFTRAG -- es geht darum, wie sich das Spiel SPIELT. Du beurteilst
keine Standbilder und keinen Code, sondern Messwerte und Momentfotos aus
echten Spielzuegen. "Laeuft ohne Fehler" sagt nichts darueber, ob ein Treffer
gerecht ist. Was du hier findest, behebst du und misst es danach erneut.

Du testest das Spiel, das DA IST. Hat es nur eine Welt, keinen Endgegner
oder keinen Neustart, entfaellt der Punkt dazu. Baue nichts Neues ein
(Welten, Gegner, Bildschirme), das die Aufgabe nicht verlangt: ein Test, der
das Spiel umbaut, hat nichts gemessen.

1. ZUSTAND LESBAR MACHEN. browser_check liest mit "watch" einen Ausdruck in der
   Seite mit. Aus einem Modul ist nichts global erreichbar, deshalb stellst du
   den Spielstand einmal bereit, z.B.
   window.spielstand = () => ({leben, punkte, zustand, x: Math.round(figur.x), y: Math.round(figur.y)});
   Wenige Felder, ganze Zahlen oder kurze Woerter. Hat das Spiel mehrere
   Welten: gibt es eine Adresse, die direkt in eine Welt oder zum Endgegner
   fuehrt, nutze sie; sonst baue eine (z.B. ?welt=2), damit ein Test nicht
   jedes Mal von vorn spielen muss.

2. SPIELZUEGE STATT EINES BILDES. Ein Test ist eine Folge von Schritten:
   Startknopf klicken, dann mehrere {"do":"hold","text":"ArrowRight","seconds":3}
   und {"do":"hold","text":"ArrowRight+Space","seconds":1} im Wechsel, immer mit
   "watch":"window.spielstand". Du bekommst den Stand je Schritt, die Ereignisse
   (wann ein Leben weg war, wann Punkte kamen) und von den Ereignissen ein
   Momentfoto. Spiele jede Welt so mindestens einmal an, den Endgegner auch.

3. JEDER VERLORENE TREFFER WIRD ANGESEHEN. Sieh dir das Momentfoto an, wenn
   ein Leben faellt: Beruehren sich Figur und Gegner im Bild wirklich? Ist
   zwischen ihnen sichtbar Luft, ist der Trefferbereich zu gross. Richtwert:
   Trefferbereiche sind deutlich kleiner als das gezeichnete Bild (etwa 60 bis
   70 Prozent der Breite und Hoehe), durchsichtige Raender zaehlen nicht mit.
   Im Zweifel gewinnt der Spieler. Miss nach der Aenderung denselben Zug noch
   einmal.

4. GLEICH SCHNELL AUF JEDEM BILDSCHIRM. Fuehre denselben kurzen Zug (3 s nach
   rechts halten) dreimal aus: mit "fps":30, ohne Angabe und mit "fps":120. Der
   zurueckgelegte Weg muss gleich sein (hoechstens 10 Prozent Unterschied).
   Ist er es nicht, rechnet das Spiel "einen Schritt je gezeichnetem Bild":
   stelle auf feste Zeitschritte um (z.B. 60 je Sekunde, aus der vergangenen
   Zeit bestimmt) und miss erneut. Meldet browser_check, dass die Bildrate
   nicht erreicht wird, ist das Spiel zu schwer zu zeichnen: vereinfache.

5. TEMPO, DAS MAN SPIELEN KANN. Rechne aus dem Weg je Sekunde, wie lange die
   Figur fuer eine Bildschirmbreite braucht: unter 2 Sekunden ist hektisch,
   ueber 6 zaeh. Ein Sprung muss die groesste Luecke und den hoechsten Absatz
   der Welt schaffen, mit etwas Reserve. Pruefe es an der engsten Stelle.

6. DER ANFANG IST SICHER. Wer nach dem Start 5 Sekunden nichts drueckt, verliert
   kein Leben: teste es mit {"do":"wait"}-Schritten und "watch". Das gilt fuer
   jede Welt und fuer den Endgegner. Nach einem Treffer ist die Figur kurz
   unverwundbar und steht nicht wieder im Gegner.

7. MAN KANN GEWINNEN. Ein einfacher Spielzug ohne Ausweichen darf scheitern,
   aber nicht in den ersten Sekunden. Der Endgegner kuendigt jeden Angriff
   sichtbar an und laesst danach eine Luecke. Spiele ihn mit einer sinnvollen
   Folge von Schritten (ausweichen, angreifen) und zeige mit "watch", dass
   seine Lebenspunkte fallen und die eigenen nicht in 10 Sekunden weg sind.

8. ALLES ZURUECKSETZEN. Nach "Game Over" und nach "Neu starten" stimmen Leben,
   Punkte und Zustand wieder; nichts laeuft doppelt schnell, weil eine alte
   Schleife weiterlaeuft. Miss den Weg je Sekunde nach einem Neustart erneut.

9. NICHTS IST VERBAUT. Nach jeder Aenderung an Welten, Bausteinen oder der
   Kollision laeufst du durch JEDE Welt, auch durch die alten: mehrere Zuege
   nach rechts, abwechselnd mit und ohne Sprung, mit "watch" auf x. Bleibt x
   ueber einen ganzen Zug stehen, obwohl die Taste gehalten wird, steht dort
   eine Wand, die man nicht sieht, oder eine Stufe, die man nicht schafft.
   Nimm von der Stelle ein Bild und behebe sie. Ein neues Bauteil (Wasser,
   Wolke, Feder) probierst du an JEDER Stelle aus, an der du es eingesetzt hast.

10. EIN TESTSPIELER KOMMT BIS INS ZIEL. Feste Tastenfolgen kommen nie bis ans
   Ende einer Welt. Baue deshalb EINMAL einen Autopiloten ins Spiel, der nur
   mit einer Adresse wie ?welt=2&auto=1&bot=1 laeuft (das ist ein Messgeraet
   und die einzige Ausnahme von "nichts Neues einbauen").
   - Er ist ein ehrlicher Spieler: er setzt nur dieselben Tasten wie ein Mensch
     (links, rechts, rennen, springen). Er aendert weder Position noch Leben,
     Trefferbereiche, Gegner oder Tempo. Sonst beweist er nichts.
   - In jedem Spielschritt schaut er ein Stueck voraus: Luecke oder Gefahr vor
     den Fuessen -> Anlauf und Sprung; Stufe -> Sprung; Gegner naht ->
     draufspringen, ueberspringen oder warten; bewegte Plattform -> warten, bis
     sie da ist. Kommt er 2 Sekunden nicht voran, geht er zurueck und nimmt
     Anlauf. Hat die Welt einen Endgegner, weicht er aus und greift an.
   - Nimm in den Spielstand auf, woran ein Ende erkannt wird (zustand) und was
     zuletzt ein Leben gekostet hat (ursache, z.B. "frosch", "luecke"); das
     Wichtigste zuerst: leben, zustand, ursache, punkte, x, y.
   - Ein Durchlauf ist EIN Schritt: {"do":"wait","until":"<Ausdruck: Ziel
     erreicht oder Game Over>","seconds":120} mit "watch". Du bekommst alle
     paar Sekunden den Stand und ein Foto vom Ende.
   - Kommt er nicht ins Ziel, sieh dir die Stelle im Bild an und entscheide
     ehrlich: ist die WELT dort zu schwer oder kaputt, oder ist der BOT dort zu
     dumm? Rechne nach, ob der Sprung mit Tempo und Sprunghoehe ueberhaupt
     geht. Aendere die Welt nur, wenn sie schuld ist, und schreibe auf, warum.
   - Ergebnis ist eine Tabelle: Welt, Ziel erreicht, Sekunden, verlorene Leben
     und wo (x, ursache). Verliert er an derselben Stelle immer wieder ein
     Leben, ist sie fuer Menschen zu schwer: entschaerfe sie. Danach pruefst du
     an EINER Welt, was nach dem Ziel kommt: Abrechnung, naechste Welt, Karte.

ABLAUF: Zustand lesbar machen -> je Welt anspielen und Ereignisse ansehen ->
Bildrate vergleichen -> Befunde in MC-NOTIZEN.md als Tabelle (Welt, Zug, was
gemessen, in Ordnung ja/nein) -> beheben -> DIESELBEN Zuege erneut messen.
Nenne im finish die Zahlen vorher und nachher, und sage offen, was du nicht
messen konntest. Behaupte nichts als behoben, das du nicht nachgemessen hast.
