---
check: true
beschreibung: Aufgabe mit Gestaltungsauftrag bauen (Design-Variablen, alle Zustaende, Feinschliff)
---
$ARGUMENTS

GESTALTUNGSAUFTRAG -- gilt fuer jede Oberflaeche dieser Aufgabe und ist Teil
der Aufgabe, kein Zusatz. "Funktioniert" reicht nicht: die Oberflaeche soll wie
ein fertiges Produkt aussehen, nicht wie ein Formular-Beispiel. Die verlangte
Funktion und alle genannten Schnittstellen bleiben dabei unveraendert.

1. ERST FESTLEGEN, DANN BAUEN. Lege vor der ersten Oberflaechen-Datei fest und
   schreibe es in MC-NOTIZEN.md: Charakter in einem Satz, EINE Akzentfarbe,
   Neutraltoene mit leichtem Farbstich Richtung Akzent (kein reines Grau, kein
   reines Weiss, kein reines Schwarz).

2. DESIGN-VARIABLEN. Alle Werte stehen als CSS-Variablen in :root, nirgends
   sonst stehen Farben oder Abstaende direkt:
   - Abstaende nur aus dem Raster 4, 8, 12, 16, 24, 32, 48, 64 px
   - Schriftgroessen als Skala, z.B. 13, 14, 16, 20, 28, 36 px
   - zwei Radien, zwei Schatten-Stufen
   - Farben: --bg, --surface, --surface-2, --text, --text-muted, --border,
     --accent, --accent-text, --danger, --success
   - Dunkelmodus ueber @media (prefers-color-scheme: dark) mit denselben
     Variablennamen

3. TYPOGRAFIE. Klare Rangfolge: Seitentitel deutlich groesser und fetter
   (letter-spacing -0.02em), Fliesstext 15-16 px mit line-height 1.5,
   Nebeninfos kleiner und in --text-muted, Feld-Labels klein und halbfett.
   Zahlen und Datumsangaben mit font-variant-numeric: tabular-nums.

4. AUFBAU. Kopfbereich mit Titel, einer Unterzeile (z.B. Anzahl der Eintraege)
   und der Hauptaktion rechts. Inhalt zentriert, hoechstens 1100 px breit,
   Abschnitte mit mindestens 32 px Abstand. Unter 720 px einspaltig; Tabellen
   werden dort zu Karten.

5. BAUSTEINE, jeweils mit ALLEN Zustaenden:
   - Buttons in drei Rollen (Hauptaktion, Nebenaktion, Loeschen dezent) mit
     hover, active, :focus-visible-Ring und disabled
   - Eingabefelder: Label ueber dem Feld, Fokus-Ring in der Akzentfarbe,
     Fehlermeldung direkt am Feld
   - Listen und Tabellen: Zeilen-Hover, Aktionen rechts, dezente Trennlinien
     statt Gitter
   - Anlegen, Bearbeiten und Loesch-Bestaetigung als <dialog> -- niemals
     alert(), confirm() oder prompt()
   - Rueckmeldung nach Speichern und Loeschen als kurze Einblendung (Toast)
   - Leerzustand (Symbol, ein Satz, Aktion), Ladezustand und Fehlerzustand bei
     fehlgeschlagener Anfrage

6. FEINSCHLIFF.
   - Uebergaenge von 150 ms auf Farbe, Hintergrund, Schatten, transform
   - Symbole als Inline-SVG mit Strichstaerke 1.5 -- keine Emojis als Symbole
   - Wo eine Liste von Personen oder Eintraegen gezeigt wird: Initialen-Avatar
     mit Farbe aus dem Namen und ein Suchfeld zum Filtern
   - Datumsangaben lesbar formatiert, leere Werte als gedaempftes "—"

7. TECHNIK. Keine externen Abhaengigkeiten: kein CDN, keine Webfonts aus dem
   Netz, kein Framework, das die Aufgabe nicht verlangt. System-Schrift-Stack,
   CSS in eigener Datei, semantisches HTML, label mit for, aria-label an
   Symbol-Buttons, ausreichender Kontrast.

Fuer native Oberflaechen (Android mit Compose, SwiftUI) gilt dasselbe
sinngemaess: ein zentrales Theme statt Einzelwerten, die Bausteine der
Plattform (Material 3 bzw. Systemkomponenten) und alle Zustaende.

Pruefe vor dem finish jeden Punkt dieser Liste gegen das Gebaute.
