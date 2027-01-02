# mc — Mini Coding Tool

Ein kleiner agentischer Coding-Assistent für die Kommandozeile, der gegen
OpenAI-kompatible Schnittstellen läuft (standardmäßig ein lokales LM Studio).

Das Modell bekommt eine Aufgabe, plant in kleinen Schritten und kann dabei
Dateien lesen/schreiben, Verzeichnisse auflisten und Shell-Kommandos ausführen.
Keine externen Dependencies — nur die Python-Standardbibliothek.

> ## ⚠️ Warnung — Benutzung auf eigene Gefahr
>
> `mc` lässt ein KI-Modell **Dateien anlegen, überschreiben und löschen** sowie
> **beliebige Shell-Kommandos ausführen**. Dadurch kann es Daten verändern oder
> unwiderruflich vernichten und im schlimmsten Fall **dein Computersystem
> beschädigen**. Das Modell kann sich irren oder unerwartete Befehle erzeugen.
>
> - **Benutzung erfolgt vollständig auf eigene Gefahr** — der Autor übernimmt
>   **keinerlei Haftung** für Schäden, Datenverlust oder Folgekosten (siehe
>   [`LICENSE`](LICENSE)).
> - Nutze `mc` nur in **Verzeichnissen/Umgebungen, deren Inhalt du zur Not
>   verlieren kannst** — idealerweise in einem Repo mit sauberem Git-Stand,
>   einem Container oder einer VM.
> - Prüfe jede Schreib-/Run-Aktion vor dem Bestätigen. Das Flag **`--yes`**
>   schaltet alle Rückfragen ab und ist entsprechend **gefährlich** — bewusst
>   und nur in isolierten Umgebungen einsetzen.

## Projektgrenzen und Diagnose

Die Dateiwerkzeuge bleiben innerhalb des beim Start gewaehlten Projekts.
Externe Pfade und Symlink-Ziele werden abgelehnt, mehrfach verlinkte Dateien
nicht geoeffnet. Sichtbare Shell-Ausbrueche wie `../`, globale Installationen
und typische Host-Eingriffe wie `defaults` oder `killall` werden blockiert.
`kill` ist nur fuer Prozesse erlaubt, die `mc` selbst gestartet hat oder
verfolgt (siehe `run` unten); Umleitungen wie `kill <pid> 2>/dev/null` sind
dabei zulaessig.
`--yes` bleibt autonom, ohne weitere Freigaben oder externe Abhaengigkeiten.

Shell-Prozesse bekommen projektlokale Home-/Cache-/Temp-Verzeichnisse unter
`.mc-runtime/` und keine erkennbaren API-Key-/Token-Umgebungsvariablen.
Python-Pakete bitte lokal installieren: `python3 -m venv .venv`, dann
`.venv/bin/python -m pip install ...`. Das private HOME kann vorhandene
benutzerspezifische Tool-Konfigurationen unsichtbar machen.
**Unter macOS setzt das Betriebssystem die Grenze durch** (`sandbox-exec`, auch
fuer Skripte und Unterprozesse): Kommandos des Modells schreiben nur im
Projektordner und lesen keine Dateien aus anderen Benutzer-, Volume- oder
Temp-Ordnern. Ausgenommen sind die Ordner des Suchpfads und installierte
Laufzeiten (Python, Node, ...). Systemordner wie `/etc` bleiben lesbar, lokale
Dienste auf `localhost` erreichbar. Beim Start zeigt `mc`, ob die Sperre aktiv
ist; `MC_SANDBOX=0` schaltet sie ab.
**Unter Linux und Windows ist das keine Sandbox:** Dort prueft `mc` nur das
Kommando; Skripte, Unterprozesse und verschleierte Befehle koennen das umgehen.

**Internet** ist fuer Kommandos des Modells an (z.B. `pip install`, `npm
install`); das Modell ist angewiesen, es nur zu nutzen, wenn der Auftrag es
braucht. `--no-net` (oder `MC_NET=0`) sperrt es: Erreichbar sind dann nur lokale
Adressen, bereits installierte Pakete funktionieren weiter. Unter macOS ist auch
das eine echte Sperre, sonst nur eine Huerde fuer gaengige Werkzeuge.

Jeder mc-Chat-Request schreibt eine `[Request-Diagnose]`-JSON-Zeile ins Log
(`mc_run.log`; aufs Terminal kommt sie nur mit `--verbose`):
Request-ID, Gesamtdauer, erstes Datenereignis, erstes Reasoning, erste Antwort
(inklusive Tool-Aufruf), laengste Datenpause und vom Anbieter gemeldete Tokens.
`answer_tokens` sind Completion minus Reasoning, `cache_fraction` ist der
Cache-Anteil am Prompt. Fehlende Angaben sind `null`, nicht null Tokens.
Vor den ersten Daten sind Queue und Prompt-Verarbeitung nicht unterscheidbar;
Keep-Alives sind kein Datenfortschritt. Auch fehlgeschlagene Versuche werden
protokolliert; die Timeouts werden dadurch nicht pauschal erhoeht.

Vibelove sichert vor jeder QA-Reparatur einen Git-Zwischenstand. Dieselben
Python-/JSON-Syntaxpruefungen und vorhandenen `npm run build`-Pruefungen werden
erneut ausgefuehrt. Neue Fehler, verlorene PASS-Kriterien, unklare Bewertungen
oder fehlender belegbarer Fortschritt fuehren zur Wiederherstellung und zum
Ende der Reparaturschleife. Jeder Evaluator sieht nur die Ausgabe des aktuellen
Versuchs. Ohne verlaesslichen Git-Zwischenstand startet keine Reparatur.
Die Sicherung umfasst Git-erfasste und nicht ignorierte Dateien, keine
ignorierten Datenbanken, Abhaengigkeiten oder externen Seiteneffekte.
Diese Checks ersetzen keine funktionalen Tests oder Browserpruefung; ein
Evaluator-PASS bleibt eine Modellbewertung, kein Beweis der Fehlerfreiheit.

Native Tool-Historie bleibt beim Kuerzen strukturiert: Aufrufe, IDs, Ergebnisse
und Reasoning-Signaturen bleiben erhalten. Nur grosse Datei-Inhalte und
Ausgabetexte werden gekuerzt. Die cachefreundliche Batch-Schwelle bleibt
unveraendert; unterhalb der Schwelle wird der bisherige Verlauf nicht angefasst.
Eine notwendige Kuerzung kann den Prefix-Cache ab der ersten Aenderung trotzdem
entwerten. Arbeitslaeufe brauchen einen echten `finish`-Aufruf: wiederholte
Prosa ohne Aktion endet ausdruecklich unvollstaendig, im Einmal-Modus mit Exit 1.

## Hintergrund: warum ein eigenes Protokoll?

Nicht jeder Ollama-Endpoint unterstützt **natives OpenAI Tool-/Function-Calling** —
manche Proxies antworten auf das `tools`-Feld mit `HTTP 400`. Deshalb nutzt `mc`
ein **text-basiertes Action-Protokoll** und ist unabhängig von Function-Calling:

1. Das Modell gibt pro Antwort genau **einen** ` ```action `-Block mit JSON aus.
2. `mc` parst den Block, führt die Aktion aus.
3. Das Ergebnis wird als nächste Nachricht zurück an das Modell gespeist.
4. Das wiederholt sich, bis das Modell eine `finish`-Aktion ausgibt.

## LM Studio / Ollama / OpenAI-kompatibel

`mc` spricht ausschließlich die **OpenAI-kompatible Chat-API**
(`/v1/chat/completions` + `/v1/models`). Damit läuft es gegen **LM Studio,
jeden Ollama-Server** und jede andere OpenAI-kompatible Schnittstelle —
einfach `MC_BASE_URL`/`MC_MODEL` umstellen.

Lokales LM Studio (Standard-Port 1234, der Default — im ausgiebigen
Modell-Vergleich weiter unten hat sich `gemma-4-26b-a4b-it@mxfp4` als
zuverlässigstes lokales Modell erwiesen, siehe Abschnitt
[„Modell-Challenge"](docs/modellvergleich.md#modell-challenge-dieselbe-crud-app-von-mehreren-modellen)):

```bash
# LM Studio starten, gemma-4-26b-a4b-it@mxfp4 laden (Server-Tab)
python3 mc.py "schreib hello.py"                # nutzt http://localhost:1234/v1
```

Lokales Ollama (Standard-Port 11434):

```bash
ollama serve                                   # Ollama läuft lokal
ollama pull qwen3-coder:30b                     # Modell holen
MC_BASE_URL=http://localhost:11434/v1 MC_MODEL=qwen3-coder:30b \
  python3 mc.py "schreib hello.py"
```

Entfernter Endpoint:

```bash
MC_BASE_URL=https://dein-endpoint.example/v1 \
MC_MODEL=gemma-4-26b-a4b-it@mxfp4 \
  python3 mc.py "schreib hello.py"
```

> Hinweis: Natives Tool-Calling ist **nicht** erforderlich. `mc` nutzt sein
> eigenes Text-Action-Protokoll und funktioniert deshalb auch mit Ollama-
> Servern und Modellen, die kein Function-Calling unterstützen.

### Speicherbedarf

`mc` selbst fällt kaum ins Gewicht, fast alles braucht der Modell-Server.
Gemessen alle 2 Sekunden, während `mc.py` über `mc_web.py` ein Tetris mit Vite
und Flask-Highscores baute (Mac mit M5 Max, 128 GB, Splash 1.9.2 mit
`Muse-Glimmer-1.5-30B-MLX-4bit`; nebenher lief ein zweiter langer Lauf):

| Teil | ohne Grenze, Höchstwert | mit `--max-memory 48G`, Höchstwert |
|---|---:|---:|
| Splash mit Modell | 90,9 GB | 23,5 GB |
| davon das Modell samt Arbeitsspeicher | 19,7 GB | 19,3 GB |
| Splash-Verwaltung (Python) | 0,7 GB | 0,3 GB |
| `mc.py` | 85 MB | 87 MB |
| `mc_web.py` | 21 MB | 21 MB |
| `mc.py` samt allem, was es beim Bauen startet (npm, Vite, Flask, Prüf-Browser) | 0,56 GB | 0,37 GB |
| das fertige Spiel allein (Vite 81 MB, Flask 30 MB) | 111 MB | 111 MB |

- **Splash nimmt sich, was frei ist.** Ohne Grenze füllt es den Speicher mit
  alten Gesprächen, damit es sie nicht neu lesen muss: hier rund 71 GB, davon
  höchstens 6,4 GB gerade in Benutzung. macOS meldete dabei knappen Speicher.
- **Mit Grenze gleich schnell:** im Median 130 statt 131 Tok/s, aus dem
  Zwischenspeicher kamen 97,5 statt 97,7 % der Eingabe. Der zweite Bau dauerte
  länger (473 statt 343 s), das Modell schrieb dabei aber auch 78.000 statt
  47.000 Token.
- **Auch an der Grenze:** Später waren die 48 GB fast ausgeschöpft (47,2 GB). Über
  fünf Stunden und 1.743 Anfragen blieb es bei 158 Tok/s im Median, 98,1 % der
  Eingabe kamen aus dem Zwischenspeicher. Einmal meldete Splash eine wartende
  Anfrage.
- **Einschränkung:** In der Tabelle steht je ein Lauf, der zweite direkt nach dem
  Neustart.

```bash
splash serve --model <modell> --max-memory 48G --port 8001
```

### Cloud-Endpoints (OpenRouter & Co.)

Da `mc` nur die OpenAI-kompatible API spricht, läuft es auch gegen Cloud-Anbieter
wie **OpenRouter**. Dafür braucht es nur die Basis-URL und einen **API-Key**:

```bash
# Key setzen (NICHT ins Repo committen!)
export MC_API_KEY="sk-or-v1-…"           # OpenRouter-Key

python3 mc.py \
  --base-url https://openrouter.ai/api/v1 \
  --model "z-ai/glm-5.2" \
  "schreib hello.py"
```

Der Key wird als `Authorization: Bearer …` gesendet. Alternativ zum Env-Var
`MC_API_KEY` geht das nicht per Flag (bewusst, damit der Key nicht in der
Shell-History / Prozessliste landet).

**Token- & Kostenanzeige:** `mc` fordert pro Request `usage` an und summiert am
Ende einer Aufgabe Tokens und — falls der Endpoint sie liefert (OpenRouter via
`usage.cost`) — die **Kosten in USD**:

```text
Σ 7 Requests · 24130 Tokens (prompt 18044 + completion 6086) · Kosten: $0.0123
```

Bei lokalem Ollama gibt es keine Kosten (nur Tokens, falls der Server sie meldet).

## Voraussetzungen

- Python 3.7+
- Ein erreichbarer Ollama- bzw. OpenAI-kompatibler Endpoint
  (Default `http://localhost:11434/v1`)

## Installation

Keine. Die Datei `mc.py` einfach ausführen:

```bash
python3 mc.py
```

Optional ausführbar machen:

```bash
chmod +x mc.py
./mc.py
```

## Benutzung

```bash
python3 mc.py                                   # interaktiver Chat
python3 mc.py "schreib fizzbuzz.py und führ es aus"   # Prompt direkt mitgeben
python3 mc.py --model qwen3-coder:30b "..."     # anderes Modell
python3 mc.py --base-url http://server:11434/v1 "..."  # anderer Server
python3 mc.py --list-models                      # Modelle des Servers auflisten
python3 mc.py --yes "..."                        # ohne Rückfragen (Vorsicht!)
```

### `mc.py` oder `po.py` — was starte ich?

Für den Chat startest du **`mc.py`**. **`po.py`** ist eine Vorstufe dazu: Es
macht aus einem knappen Wunsch einen ausformulierten Auftrag und ruft `mc.py`
danach selbst auf.

| Situation | Start |
|---|---|
| Neues Projekt, du hast nur einen Satz im Kopf | `python3 po.py` |
| Du weißt genau, was gebaut werden soll | `python3 mc.py "…"` |
| An einem Projekt weiterarbeiten, hin und her | `python3 mc.py` (interaktiv) |
| Laufende Sitzungen im Browser oder am Handy steuern | `python3 mc_web.py` ([mehr](#mc_webpy--laufende-sitzungen-im-browser-steuern)) |

**`mc.py` interaktiv.** Ohne Aufgabe gestartet bleibt `mc.py` offen. Es meldet
Modell, Arbeitsverzeichnis und aktive Schutzmechanismen und wartet dann am
Prompt `du [dev]>` auf den ersten Auftrag:

![mc.py startet im Chat-Modus und nimmt den ersten Auftrag entgegen](docs/screenshots/mc-chat-start.png)

Ohne `--yes` fragt `mc.py` vor jedem Schreiben und vor jedem Kommando nach.
`j` führt aus, Enter oder `n` lehnt ab, und jeder andere Text geht als
Begründung zurück an das Modell („nimm Port 5030 statt 5020“):

![mc.py zeigt den Dateiinhalt und fragt vor dem Schreiben und vor dem Ausführen nach](docs/screenshots/mc-chat-rueckfrage.png)

Nach dem Abschluss fasst `mc.py` zusammen, bietet einen Git-Commit als
Sicherungspunkt an und nimmt den nächsten Auftrag entgegen. Der Verlauf bleibt
erhalten, „ergänze …“ bezieht sich also auf das eben Gebaute. `exit` oder
Ctrl-D beendet den Chat, `/help` zeigt die Slash-Kommandos:

![mc.py schließt den ersten Auftrag ab und nimmt einen Folgeauftrag entgegen](docs/screenshots/mc-chat-folgeauftrag.png)

**Rückfragen und Annahmen.** Lässt ein Auftrag etwas Wichtiges offen, fragt `mc.py`
mit zwei oder drei Vorschlägen nach. Mit `--yes` wartet es höchstens fünf Minuten
(`MC_ASK_TIMEOUT` in Sekunden, `0` = nie fragen), dann entscheidet es selbst; in
Skripten ohne Terminal fragt es nie. Am Ende steht unter „Das habe ich angenommen“,
was es für dich entschieden hat.

**`po.py` als Vorstufe.** `po.py` fragt nach dem Wunsch, stellt höchstens eine
Rückfrage mit Vorschlägen und zeigt seine Annahmen und den fertigen Auftragstext. Enter startet `mc.py` damit,
ein Text ändert den Auftrag, `n` bricht ab. Bei größeren Wünschen entsteht
stattdessen ein Plan aus mehreren Schritten, die nacheinander als eigene
`mc.py`-Läufe gebaut werden. `--yes` und `--check` werden an `mc.py`
durchgereicht, `--no-run` gibt nur den Auftrag aus:

![po.py macht aus einem Wunsch einen ausformulierten Auftrag und fragt nach Freigabe](docs/screenshots/po-dialog.png)

`po.py` neigt dazu, einen Wunsch großzügig auszulegen. Es hilft, gleich
dazuzuschreiben, was nicht gebraucht wird („nur diese eine Datei, keine
Tests, kein Packaging“).

Die Bilder stammen aus echten Sitzungen gegen ein lokales Modell
(`Inkling-2-Mini-4bit` über Splash), aufgezeichnet in einem Pseudo-Terminal
und als Bild gerendert.

### `mc` getrennt vom Projekt betreiben (empfohlen)

Damit sich `mc.py` **nicht** mit dem bearbeiteten Projekt vermischt, sollte das
Tool **außerhalb** des Projektverzeichnisses liegen. Wichtig: `mc` arbeitet immer
auf dem **Arbeitsverzeichnis** (nicht dort, wo `mc.py` liegt) — die Trennung ist
also problemlos.

**Empfohlenes Setup:** `mc.py` einmal an einen festen Ort legen, z. B.
`~/tools/mc.py` (oder `C:\tools\mc.py`), und von dort aus jedes beliebige Projekt
bearbeiten:

```bash
# Variante A — Zielverzeichnis explizit angeben (kein cd nötig):
python3 ~/tools/mc.py --dir /pfad/zu/meinprojekt "modernisiere das Layout"

# Variante B — ins Projekt wechseln und mc von außerhalb aufrufen:
cd /pfad/zu/meinprojekt
python3 ~/tools/mc.py "modernisiere das Layout"
```

In **beiden** Fällen bleibt `mc.py` in `~/tools`, bearbeitet wird nur
`/pfad/zu/meinprojekt`. Es landet **keine** Tool-Datei im Projekt, und der
Projektüberblick/`find`/`git`/Schreibvorgänge beziehen sich ausschließlich auf das
Zielverzeichnis.

Komfort-Tipp — einen kurzen Alias/Wrapper anlegen, dann ruft man nur noch `mc`:

```bash
# in ~/.zshrc bzw. ~/.bashrc:
alias mc='python3 ~/tools/mc.py'
# danach z.B.:  mc --dir ~/code/website "füge eine Kontaktseite hinzu"
```

**Prompt mitgeben:** alles nach den Optionen wird als Aufgabe genommen
(`python3 mc.py "deine aufgabe"`). Ohne Prompt startet der interaktive Modus —
dort beendet `exit`, `quit` oder `Ctrl-D` die Sitzung. Ein einzelnes `Ctrl-C`
waehrend eines laufenden Auftrags bricht NUR diesen Auftrag ab und kehrt zur
Eingabe zurueck; erst ein zweites `Ctrl-C` (an der Eingabe selbst) beendet
mc.py ganz.

**Server & Modell mitgeben:** per Flag (`--base-url`, `--model`) oder per
Env-Variable (`MC_BASE_URL`, `MC_MODEL`); das Flag hat Vorrang.

**Modelle auflisten:** `python3 mc.py --list-models` fragt `/models` am Server ab
und zeigt alle IDs (kombinierbar mit `--base-url`). Liefert der Endpoint Preise
(z. B. **OpenRouter**), steht dahinter **`gratis`** bzw. der Preis
(`$Prompt/$Completion pro Mio Tok`), plus eine Zeile „(N davon gratis)". Kostenlose
OpenRouter-Modelle erkennt man zusätzlich am `:free`-Suffix in der ID. Bei lokalem
Ollama gibt es keine Preise → nur die IDs.

### Optionen

| Flag             | Bedeutung                                              |
|------------------|--------------------------------------------------------|
| `--model M`      | Modell wählen (Default `gemma-4-26b-a4b-it@mxfp4`)     |
| `--base-url URL` | Server-Basis-URL (Default `http://localhost:1234/v1`) |
| `--list-models`  | Verfügbare Modelle des Servers anzeigen und beenden   |
| `--max-steps N`  | Max. Agenten-Schritte pro Aufgabe (Default 40)        |
| `--dir`, `-C PFAD` | Zielverzeichnis, in dem gearbeitet wird (statt cwd) |
| `--plan`         | Erst Plan zeigen + bestätigen lassen, dann umsetzen   |
| `--no-validate`  | Validierung geschriebener Dateien abschalten          |
| `--keep-context N` | Letzte N Schritte bleiben voll im Kontext (Default 3) |
| `--no-prune`     | Kontext-Beschneidung abschalten (volle Historie)      |
| `--no-fence`     | Fence-Modus abschalten → Dateiinhalte als JSON-Strings (Fence ist **Default**) |
| `--check`        | Selbsttest-Modus: `finish` erst nach echter Ausführung/Prüfung (s. u.) |
| `--proxy URL`    | HTTP(S)-Proxy (z. B. Zscaler/Firmennetz)              |
| `--ca-bundle P`  | Pfad zu eigenem CA-Zertifikat (z. B. Zscaler-Root)    |
| `--insecure`     | TLS-Prüfung abschalten (nur als Notnagel)             |
| `-v`, `--verbose`| Passive Statuszeilen (Verbindung, Anfrage, Antwort)   |
| `--yes`          | Alle Schreib-/Run-Aktionen ohne Freigabe ausführen    |
| `-h`, `--help`   | Hilfe anzeigen                                         |

### Plan-Modus (`--plan`)

Mit `--plan` legt der Agent nicht sofort los, sondern **erstellt zuerst einen
Plan** (geplante Dateien, Schritte, Annahmen), zeigt ihn und **fragt nach**, bevor
er etwas ändert:

```text
── Plan ──
1. Projektstruktur: einkaufsliste/ mit main.py, shopping_list.py, cli.py …
2. Funktionen: anzeigen, hinzufügen, entfernen, speichern/laden …
...
Plan ok? [Enter]=ja · Text=Änderungswunsch · n=abbrechen>
```

- **Enter** → Plan wird umgesetzt.
- **Text eingeben** → fließt als Änderungswunsch in den Plan ein.
- **`n`** → abbrechen, nichts wird geändert.

Die Plan-Phase ist **deterministisch im Tool** umgesetzt (nicht dem Modell
überlassen) und damit zuverlässig — gut für größere/mehrdeutige Aufgaben. Ohne
`--plan` arbeitet `mc` direkt los. `--plan` funktioniert auch zusammen mit
`--yes` (dann wird der Plan angezeigt, aber automatisch akzeptiert statt
nachzufragen) — praktisch für unbeaufsichtigte Läufe, die trotzdem erst
planen sollen. Unabhängig davon kann der Agent über die `ask`-Aktion
jederzeit selbst nachfragen, wenn etwas unklar ist.

Mit `--check` (siehe unten) fragt die Plan-Phase zusätzlich nach einem
eigenen Abschnitt **„Pruefschritte:"** — den konkreten Kommandos, mit denen
das Modell später jeden Teil der Aufgabe wirklich verifizieren will.

### Selbsttest-Modus (`--check`)

Ohne `--check` akzeptiert `mc` ein `finish` auch dann, wenn das Modell seine
Arbeit nie tatsächlich ausgeführt hat — es könnte plausibel klingenden, aber
ungetesteten Code abliefern. Mit `--check` wird `finish` **zurückgewiesen**,
solange seit der letzten Änderung kein erfolgreicher `run` stattfand:

```bash
python3 mc.py --check --plan --max-steps 60 "Erstelle ... und pruefe es wirklich."
```

- Im **System-Prompt** wird zusätzlich ein Prüf-Workflow vorgegeben:
  Abhängigkeiten installieren, Syntax/Build real prüfen, Dienste per
  `"background":true` starten und mit `curl` testen — **auch Fehlerfälle**
  wie eine unbekannte ID (soll 404 liefern, nicht stillschweigend Erfolg).
- Mit `--plan` zusammen (empfohlen) benennt das Modell in der Plan-Phase
  selbst konkrete Prüfkommandos (Abschnitt „Pruefschritte:"). Versucht es
  danach ein verfrühtes `finish`, zitiert `mc` **diese selbst genannten
  Schritte wörtlich zurück** („Das sind DEINE EIGENEN Pruefschritte aus
  deinem Plan — hast du WIRKLICH JEDEN davon ausgeführt?") statt einer
  generischen Erinnerung. Das hält das Modell an seinem eigenen Versprechen
  fest, nicht an einer abstrakten Regel — in der Praxis der Unterschied
  zwischen „nur das Backend getestet, Frontend nie gestartet" (ohne
  Pruefschritte-Abschnitt) und einem vollständig abgearbeiteten
  GET/POST/PUT/DELETE-plus-404-Test (mit Abschnitt).
- Die Zurückweisung greift **maximal 3×**, danach wird `finish` akzeptiert
  (Sicherheitsventil gegen Endlosschleifen).
- `run`-Kommandos, die während `--check` als Dauerläufer gestartet werden
  sollen, brauchen `"background":true` — sonst blockiert der Agent sich mit
  einem Dev-Server selbst, bis der Timeout greift.
- `--max-steps` sollte höher als der Default gesetzt werden: jede
  Nachbesserungsrunde kostet zusätzliche Schritte.
- **Browser-Check für Oberflächen.** `curl` sieht nur das HTML, nicht ob das
  JavaScript läuft. Wurden Oberflächen-Dateien geändert (`.html`, `.css`,
  `.js`, `.jsx`, `.ts`, `.tsx`, `.vue`, `.svelte`), verlangt `mc` vor dem
  `finish` einen fehlerfreien `browser_check`. Hat die Seite Knöpfe oder
  Felder, muss das Modell sie dabei auch einmal bedient haben (zusammen
  höchstens zwei Nachfragen).
  Die Aktion lädt eine **lokale** Seite in einem Headless-Browser (Chrome,
  Chromium, Edge oder Brave) und meldet JavaScript-Fehler samt Quellzeile,
  nicht geladene Dateien, den Text, der wirklich sichtbar ist, und Elemente,
  die als `hidden` markiert sind, aber trotzdem angezeigt werden (das
  Stylesheet überschreibt `hidden`); ein Bildschirmfoto landet unter
  `.mc-runtime/browser/letzter-check.png`. Ohne installierten Browser entfällt
  die Forderung; `MC_BROWSER=<pfad>` nennt einen, `MC_BROWSER=0` schaltet ab.

  **Bedienen und sehen:** `browser_check` kann die Seite vorher wie ein Nutzer
  bedienen, mit echten Maus- und Tastatur-Ereignissen: `"steps":[{"do":"click",
  "target":"Neu"},{"do":"type","target":"Name","text":"Ada"},{"do":"wait",
  "text":"Ada"}]`. Es gibt `click`, `type`, `select`, `press`, `hold` und `wait`; `target`
  ist die sichtbare Beschriftung oder ein CSS-Selektor. `hold` hält Tasten eine
  Zeit lang gedrückt (`{"do":"hold","text":"ArrowRight+Space","seconds":2}`,
  höchstens 10 s): so kann das Modell ein Spiel wirklich spielen, denn dort zählt,
  ob eine Taste unten ist. Auch 3D-Seiten (WebGL, z.B. three.js) werden gezeichnet.

  **Bildkritik mit frischem Blick:** Mit `"critique":"<ein Satz, was das Bild
  zeigt>"` stellt `browser_check` eine zweite, eigene Anfrage an das Modell, die
  nur das Bildschirmfoto sieht, nicht den Verlauf und nicht den Code, und streng
  bis zu acht schwache Stellen nennt (wo, was, wie es aussehen sollte). Der
  Anlass: Wer etwas gebaut hat, beurteilt sein eigenes Bild zu milde.
  `Muse-Glimmer-1.5-30B` meldete als Erbauer eines Spiels alle Schwächen als
  behoben; frisch und nur mit dem Bild gefragt, nannte dasselbe Modell die
  einfarbige Fläche mit harter Kante, Bäume aus glatten Kegeln ohne Stamm und
  Münzen ohne Glanz.

  **Vorher und nachher vergleichen (`compare`):** Die Kritik an einem einzelnen
  Bild findet immer Schwächen, sagt aber nicht, ob eine Änderung etwas gebracht
  hat. Legt das Modell vorher mit `"save"` ein Bild ab und gibt es danach
  zusammen mit `critique` als `"compare":"<pfad.png>"` an, bekommt der Prüfer
  beide Bilder in zufälliger Reihenfolge und ohne zu wissen, welches das neue
  ist. Er urteilt A, B oder gleich; `mc.py` übersetzt das in „das neue ist
  besser“, „das frühere ist besser“ oder „kein deutlicher Unterschied“. Probe
  mit `Muse-Glimmer-1.5-30B` an vier Bildpaaren (zweimal dasselbe Bild, eine
  kleine Verbesserung, ein großer Umbau und derselbe Umbau rückwärts): viermal
  das richtige Urteil. Vier Paare sind eine Stichprobe, keine Messreihe.

  Verdeckte, gesperrte oder
  fehlende Elemente werden mit Grund gemeldet. Versteht das Modell Bilder, bekommt
  es das Bildschirmfoto dazu (erkannt über die Modell-Angaben des Servers;
  `MC_VISION=1`/`0` erzwingt es bzw. schaltet es ab).

  **Ein Spiel wirklich testen (`watch`, `fps`):** Ob sich ein Spiel richtig
  anfühlt, steht in keinem Standbild. Mit `"watch":"<JavaScript-Ausdruck>"`
  liest `browser_check` während der Schritte laufend einen Wert in der Seite
  mit, etwa `window.spielstand`, eine Funktion der Seite, die `{leben, punkte,
  x}` liefert. Das Ergebnis nennt den Stand je Schritt (bei `hold` zu Beginn
  und am Ende des Haltens, daraus ergibt sich das Tempo) und die Ereignisse:
  Werte, die nur selten wechseln, also ein verlorenes Leben oder neue Punkte,
  mit der Zeit des Wechsels. Von bis zu drei Ereignissen entsteht im selben
  Augenblick ein Momentfoto (`.mc-runtime/browser/moment-1.png` …), zuerst von
  dem, was fällt. Daran sieht das Modell, ob sich Figur und Gegner beim Treffer
  überhaupt berührten. `"fps":30` oder `"fps":120` lässt die Seite so oft je
  Sekunde zeichnen wie ein Bildschirm mit dieser Bildrate: Ein Spiel, das
  „einen Schritt je Bild“ rechnet, legt dann in derselben Zeit einen anderen
  Weg zurück. Der Anlass: Bei einem Jump-and-Run fand erst der Mensch, dass es
  auf seinem Bildschirm doppelt so schnell lief und ein Treffer ohne Berührung
  zählte; das Modell hatte beides nicht bemerkt. Beides gibt es nur für lokale
  Seiten. Der Skill `spieltest` (unter `mc_skills/`) macht daraus einen Ablauf:
  Zustand lesbar machen, jede Welt anspielen, jeden verlorenen Treffer am
  Momentfoto prüfen, Bildraten vergleichen, beheben, dieselben Züge erneut messen.

  **Warten, bis etwas eintritt (`until`):** `{"do":"wait","until":"<JavaScript-Ausdruck>",
  "seconds":120}` wartet, bis der Ausdruck in der Seite wahr wird, höchstens
  180 s je Schritt und 300 s je Aufruf. Mit `watch` steht dazwischen immer
  wieder der Stand im Ergebnis. Gedacht ist das für einen Testspieler: Feste
  Tastenfolgen kommen nie bis ans Ende einer Spielwelt, ein Autopilot im Spiel
  (`?bot=1`, drückt nur dieselben Tasten wie ein Mensch) schon. Tritt die
  Bedingung nicht ein, ist das ein Befund mit dem letzten Stand und einem Foto
  der Stelle. Auch `until` gibt es nur für lokale Seiten. Welche Momentfotos
  ans Modell gehen, richtet sich nach der Reihenfolge der Felder in `watch`:
  das Wichtigste zuerst (`{leben, zustand, punkte, x, y}`).

  **Bilder im Verlauf:** Die letzten 20 Ergebnisse mit Bildschirmfoto behalten
  ihr Bild. Ältere verlieren es in Blöcken von zehn, nicht eines je Schritt:
  Sonst ändert sich ab dem 21. Foto bei jedem Schritt der Anfang des Verlaufs,
  und ein lokaler Server muss alles neu lesen (gemessen mit einem Verlauf von
  rund 290.000 Token: aus etwa 10 Sekunden je Schritt wurden 110).

  **Was `browser_check` von selbst mitprüft:** Jede lokale Seite wird zusätzlich
  bei Handybreite (390 px) vermessen; ist sie zu breit, nennt der Hinweis das
  Element, das hinausragt. Hat das Modell beim Bedienen etwas gespeichert oder
  gelöscht (`fetch`/XHR), lädt `mc` die Seite danach neu und vergleicht die
  beschrifteten Zahlen: Steht vorher „Anzahl: 5" und danach „Anzahl: 4", wurde
  die Anzeige vermutlich nicht aktualisiert. Punktestände, Filter-Treffer,
  Uhrzeiten und laufende Zähler zählen nicht. Beides sind Hinweise, sie sperren
  nichts. Ob eine Funktion in der Oberfläche ganz fehlt, erkennt das nicht
  zuverlässig; dafür gibt es `po.py --abnahme`.

  **Fremde Webseiten (`--web`):** Ohne diesen Schalter öffnet `browser_check`
  nur lokale Adressen. Mit `--web` (oder `MC_WEB=1`) darf es auch öffentliche
  Seiten öffnen, bedienen und mit `"save":"news.png"` ein Bild im Projekt
  ablegen, z.B. `mc.py --web "Such auf Wikipedia Claude Shannon und speichere
  einen Screenshot"`. Der Browser startet mit leerem Profil, also ohne deine
  Anmeldungen; Downloads, Geräte im eigenen Netz und Rückfragen fremder Seiten
  werden abgelehnt. Seitentext wird dem Modell als fremder Inhalt gekennzeichnet,
  dem es nicht folgen soll. Das senkt das Risiko untergeschobener Anweisungen,
  schließt es aber nicht aus. Sicherheitsabfragen umgeht `mc` nicht (DuckDuckGo
  zeigte im Test eine). `--no-net` hat Vorrang.

### Verbose-Modus

Mit `-v` / `--verbose` (oder `MC_VERBOSE=1`) gibt `mc` passive Statuszeilen aus —
praktisch zum Nachvollziehen, wo es z. B. hinter einem Proxy hängt:

```text
$ python3 mc.py -v --list-models
· verbinde mit https://server/v1/models …
· verbunden (HTTP 200), lese Modell-Liste …

$ python3 mc.py -v "..."
· verbinde mit https://server/v1/chat/completions …
· verbunden (HTTP 200), frage Modell 'gemma-4-26b-a4b-it@mxfp4', warte auf Antwort …
· Antwort beginnt …
· Antwort vollständig (53 Zeichen).
```

Ein gesetzter Proxy wird ebenfalls geloggt (Passwort wird maskiert).

### Firmennetz / Zscaler

In Umgebungen mit Zscaler (oder anderem Firmenproxy) schlägt der direkte Zugriff
oft fehl:

- **`getaddrinfo failed`** → DNS wird nicht direkt aufgelöst, der Traffic muss
  durch den Proxy. Proxy setzen:

  ```bash
  python3 mc.py --proxy http://dein-proxy:8080 --list-models
  # oder per Env-Variable:
  export HTTPS_PROXY=http://dein-proxy:8080
  ```

- **`remote end closed connection without response`** (bzw. *connection reset /
  refused*) → der Proxy wird zwar erreicht, weist die Verbindung aber ab. Meist:
  Proxy braucht **Login**, oder **falscher Host/Port**. Zugangsdaten mitgeben und
  Proxy gegenprüfen:

  ```bash
  python3 mc.py --proxy http://USER:PASS@proxy:8080 "..."
  echo $HTTPS_PROXY                                  # echten Proxy prüfen
  curl -v -x http://proxy:8080 https://server/v1/models   # direkt testen
  ```

- **`CERTIFICATE_VERIFY_FAILED`** → Zscaler bricht HTTPS mit eigenem Zertifikat
  auf. Firmen-CA angeben (empfohlen) oder Prüfung umgehen:

  ```bash
  python3 mc.py --ca-bundle /pfad/zur/zscaler-root.pem "..."
  python3 mc.py --insecure "..."        # nur als Notnagel
  ```

- **`timed out` bei einem lokalen Proxy** (z. B. `127.0.0.1:9001`) → der Port
  lauscht zwar, spricht aber ein anderes Protokoll. Lokale Firmen-Agents (Zscaler
  u. a.) sind oft **SOCKS**-Proxies, kein reines HTTP. Erst Typ bestimmen:

  ```bash
  curl.exe -v -k --proxy http://127.0.0.1:9001    https://dein-server.example/v1/models
  curl.exe -v -k --proxy socks5h://127.0.0.1:9001 https://dein-server.example/v1/models
  ```

  Die Variante, die JSON liefert, ist die richtige. Für SOCKS dann `mc` mit
  `socks5h://` aufrufen (siehe „SOCKS-Proxy" unten).

- **Proxy ermitteln, falls unbekannt:**

  ```bash
  python3 mc.py --debug-net          # DNS-Test + System-Proxy / PAC-URL / Registry
  ```

  Unter Windows steckt der Proxy hinter Zscaler meist in einer **PAC-Datei**
  (`AutoConfigURL`), nicht in einem festen Host. `--debug-net` zeigt die PAC-URL;
  diese im Browser öffnen und den `PROXY host:port`-Eintrag für den Zielhost
  übernehmen.

Entsprechende Env-Variablen: `MC_PROXY`, `MC_CA_BUNDLE` (sowie die Standard-Vars
`HTTP_PROXY` / `HTTPS_PROXY`, die `mc` automatisch beachtet). `mc` gibt bei
solchen Fehlern direkt einen passenden Hinweis aus.

#### SOCKS-Proxy

Für SOCKS-Proxies (häufig bei lokalen Zscaler-/SASE-Agents) wird das Paket
**PySocks** benötigt:

```bash
python -m pip install PySocks
python3 mc.py --proxy socks5h://127.0.0.1:9001 --base-url https://server/v1 -v --list-models
```

`socks5h://` löst DNS **am Proxy** auf — wichtig, wenn der lokale Rechner externe
Namen nicht selbst auflösen kann (das war die Ursache von `getaddrinfo failed`).
Unterstützt: `socks5://`, `socks5h://`, `socks4://`, `socks4a://`.

### Konfig-Datei (`~/.mc.json`) — empfohlen für den Alltag

Statt vor jedem Aufruf Env-Variablen zu setzen (unter Windows besonders
lästig), stehen die Einstellungen einmal in `~/.mc.json` — danach reicht
`python mc.py "aufgabe"`:

```json
{
  "base_url": "https://dein-endpoint.example/v1",
  "model": "gemma-4-26b-a4b-it@mxfp4",
  "headers": {"X-Trace-Id": "abc123"},
  "check": true,
  "max_steps": 60
}
```

Unterstützte Schlüssel: `base_url`, `model`, `api_key`, `headers` (Objekt oder
String), `proxy`, `ca_bundle`, `check`, `fence`, `verbose`, `max_steps`,
`keep_context`, `tool_mode`, `context_length`, `frequency_penalty`,
`max_tokens_per_call`, `max_tokens_growth`, `finish_grace_steps`, `max_steps_growth`, `browser`, `net`, `sandbox`. Ein anderer Ort geht per `MC_CONFIG=<pfad>`. **Rangfolge
überall: CLI-Flag > Env-Variable > `mc.json` im Projekt > Konfig-Datei > eingebauter Default.**
`po.py` liest dieselben Dateien.

### Einstellungen pro Projekt (`mc.json`)

Liegt im Projektordner eine `mc.json`, gilt sie für dieses Projekt und geht der
`~/.mc.json` vor. Format und Schlüssel sind gleich:

```json
{"model": "qwen4-coder", "max_steps": 80, "check": true, "net": false}
```

In `mc_web.py` bearbeitest du sie über **Einstellungen für diesen Ordner**.

Eine `mc.json` kann mit einem fremden Projekt kommen oder vom Modell stammen.
Deshalb gelten `base_url`, `api_key`, `headers`, `proxy`, `ca_bundle`, `browser`
sowie das *Einschalten* von `net` und `web` und das *Abschalten* von `sandbox`
erst nach deiner Bestätigung. `mc.py` fragt dafür einmal im Terminal und merkt
sich genau diese Werte in `~/.mc/vertraut.json`; ohne Terminal werden sie mit
einem Hinweis übergangen. Nennt ein Projekt einen eigenen Endpunkt, geht dein
allgemeiner Schlüssel nicht dorthin. Steht ein Schlüssel in der `mc.json`,
kommt sie in die `.gitignore`, und das Modell kann sie nicht lesen.

### Umgebungsvariablen

| Variable        | Default                     | Zweck                                  |
|-----------------|-----------------------------|----------------------------------------|
| `MC_BASE_URL`   | `http://localhost:1234/v1`  | Basis-URL der Schnittstelle            |
| `MC_MODEL`      | `gemma-4-26b-a4b-it@mxfp4`  | Default-Modell                         |
| `MC_API_KEY`    | *(leer)*                    | Optionaler Bearer-Token, falls nötig   |
| `MC_HEADERS`    | *(leer)*                    | Zusätzliche HTTP-Header pro Request     |
| `MC_CONFIG`     | `~/.mc.json`                | Pfad zur Konfig-Datei (siehe oben)     |
| `MC_PROXY`      | *(leer)*                    | HTTP(S)-Proxy (Zscaler/Firmennetz)     |
| `MC_CA_BUNDLE`  | *(leer)*                    | Pfad zu eigenem CA-Zertifikat          |
| `MC_VERBOSE`    | *(leer)*                    | `1` = passive Statuszeilen einschalten |
| `MC_MAX_STEPS`  | `40`                        | Max. Antworten des Modells pro Aufgabe (mehrere Aktionen in einer Antwort zählen einmal) |
| `MC_MAX_STEPS_GROWTH` | `2` | Wird das Limit knapp und das Modell schreibt noch neue Änderungen, wächst es um je die Hälfte, höchstens bis zu diesem Faktor; `1` = nie |
| `MC_FINISH_GRACE_STEPS` | `3`                 | Zugabe aufs Schrittlimit je Abschluss-Nachfrage (Check, Plan, Notizen, Diff-Review); `0` = keine |
| `MC_BROWSER` | automatisch gefunden      | Pfad zum Browser für `browser_check`; `0` = Browser-Check aus |
| `MC_ASK_TIMEOUT` | `300`              | So viele Sekunden wartet eine Rückfrage mit `--yes` auf Antwort; `0` = nie fragen |
| `MC_SITZUNG` | `1`                    | `0` = Lauf nicht für `mc_web.py` unter `~/.mc/sitzungen` mitschreiben |
| `MC_WEB` | `0`                        | `1` (oder `--web`) = `browser_check` darf auch fremde Webseiten öffnen |
| `MC_VISION` | `auto`                    | Bildschirmfotos an das Modell mitgeben: `auto` = wenn der Server es als bildfähig ausweist, sonst `1`/`0` |
| `MC_NET` | `1`                        | Internet für Kommandos des Modells; `0` (oder `--no-net`) = nur lokale Adressen |
| `MC_SANDBOX` | `1`                    | Projektgrenze unter macOS per `sandbox-exec` durchsetzen; `0` = aus |
| `MC_LOGO` | `1`                       | `0` = beim Start eine Textzeile statt des Logos (in Protokollen immer so) |
| `MC_KEEP_CONTEXT` | `3`                       | Letzte N Schritte voll im Kontext (Beschneidung) |
| `MC_FENCE`      | `1` (an)                    | `0` = Fence-Modus abschalten (JSON-Strings) |
| `MC_TOOL_MODE`  | `text`                      | `native` = strukturierte Tool-Aufrufe statt Action-Fences |
| `MC_CONTEXT_LENGTH` | `32768`                 | Kontextbudget fuer Cloud-Pruning und `/model-reset` |
| `MC_FREQUENCY_PENALTY` | `0.3`, bei Splash `0` | Anti-Wiederholungs-Bremse im Request; `0` = Feld weglassen |
| `MC_MAX_TOKENS` | `4000`                     | Antwort-Limit pro einzelnem Request; `0` = keins |
| `MC_MAX_TOKENS_GROWTH` | `8`                 | Im nativen Modus wird das Antwort-Limit bei einer abgeschnittenen Antwort ohne Kontextdruck verdoppelt, höchstens bis zu diesem Vielfachen und einem Viertel des Kontextfensters; `1` = aus |

### Native Tools und Prompt-Cache

Der bisherige Text-/Fence-Modus bleibt Standard. Fuer Modelle mit nativen
Tool-Aufrufen kann derselbe Agent optional strukturierte Funktionen verwenden:

```bash
python3 mc.py --tool-mode native --context-length 32768 --check --dir ./projekt "Deine Aufgabe"
```

Alternativ: `MC_TOOL_MODE=native`, `"tool_mode": "native"` in der Konfiguration
oder interaktiv `/settings tool_mode native`. Zurueck mit `--tool-mode text`.
`--fence` und `--no-fence` betreffen nur den Text-Modus. Modell und Endpoint
muessen das Chat-Completions-Tool-Protokoll unterstuetzen; es gibt keinen
stillen automatischen Wechsel des Modus bei einem API-Fehler.

Ohne ausdrueckliches `--tool-mode` schaltet `mc` in zwei Faellen selbst auf
`native` um und meldet das beim Start: wenn Ollama fuer das Modell
Tool-Calling meldet, und wenn der Endpunkt ein Splash-Server ist
(`owned_by: "splash"` in `/v1/models`). Bei Splash wird ausserdem die
`frequency_penalty` nicht gesendet: Splash wendet sie streng an, in laengerem
Code verschwinden dann Zeilenumbrueche und Einrueckung. `MC_FREQUENCY_PENALTY`
bzw. `"frequency_penalty"` in der Konfiguration erzwingt einen Wert fuer jeden
Endpunkt.

Beide Modi verwenden dieselben Werkzeuge, Freigaben, Schreibschutz- und
Finish-Pruefungen. Native Argumente werden vor Ausfuehrung validiert.
Mehrere Aufrufe laufen sequenziell; nach einem Fehler werden verbleibende
Aufrufe als nicht ausgefuehrt beantwortet. Abgeschnittene native Antworten
werden vollstaendig neu angefordert, niemals als halbe Schreibaktion ausgefuehrt.
Riss die Antwort dabei das Antwort-Limit, ohne dass der Kontext knapp war,
verdoppelt `mc` das Limit fuer den Rest des Laufs und wiederholt denselben
Aufruf unveraendert -- hoechstens bis zum `MC_MAX_TOKENS_GROWTH`-fachen von
`MC_MAX_TOKENS` (Default 8 x 4000 = 32000) und hoechstens bis zu einem Viertel
des bekannten Kontextfensters. Erst an dieser Obergrenze wird um einen
kleineren Aufruf gebeten; nach drei erfolglosen Versuchen endet der Lauf.
`--resume` bewahrt Aufruf-IDs und Ergebnisse; bei einer unterbrochenen Aktion
wird das Modell aufgefordert, erst den tatsaechlichen Zustand zu pruefen.

Bei Cloud-Endpunkten bleibt die Historie jetzt bis zum Kontextbudget stabil,
statt bei jedem Schritt alte Nachrichten zu veraendern. Das ermoeglicht dem
Anbieter Prompt-Cache-Treffer, garantiert sie aber nicht. `--context-length`
muss zum Modell passen: Default 32768 Tokens, mit Reserve fuer die konfigurierte
Antwortlaenge (`MC_MAX_TOKENS`, Default 4000). Ein gemeldetes kleineres Fenster
hat Vorrang. `--context-length 0` aktiviert bei unbekanntem Cloud-Fenster die
bisherige sofortige Kuerzung. Unbekannte lokale Fenster werden weiterhin
vorsichtig sofort gekuerzt; `--no-prune` schaltet Kuerzung ganz ab.

Alte native Aufrufe werden nur zusammen mit ihren Ergebnissen zusammengefasst.
Tool-Argumente und Schemas zaehlen zum geschaetzten Kontextverbrauch.
Die Abschlussstatistik zeigt vom Anbieter gemeldete Cache-Tokens; sie sind
bereits in den Prompt-Tokens enthalten, keine zusaetzlichen Tokens.

**Eigene HTTP-Header:** `MC_HEADERS` sendet zusätzliche Header bei jedem Request
mit (Chat *und* `--list-models`). Mehrere durch `;` oder Zeilenumbruch trennen,
je `Name: Wert`:

```bash
export MC_HEADERS="X-Trace-Id: abc123; X-App: minicoder"
```

## Aktionen des Agenten

| Aktion       | JSON                                                            | Rückfrage |
|--------------|----------------------------------------------------------------|-----------|
| `read_file`   | `{"action":"read_file","path":"..."}`                         | nein      |
| `write_file`  | `{"action":"write_file","path":"...","content":"...","overwrite":false}` | **ja**    |
| `write_files` | `{"action":"write_files","files":[{"path":"...","content":"..."}, ...]}` | **ja** |
| `edit_file`   | `{"action":"edit_file","path":"...","old":"...","new":"...","replace_all":false}` | **ja**    |
| `list_dir`    | `{"action":"list_dir","path":"..."}`                          | nein      |
| `find`        | `{"action":"find","pattern":"..."}`                           | nein      |
| `grep`        | `{"action":"grep","pattern":"..."}`                           | nein      |
| `ask`         | `{"action":"ask","question":"..."}`                           | fragt     |
| `run`         | `{"action":"run","command":"...","background":false,"timeout":120}` | **ja** |
| `browser_check` | `{"action":"browser_check","url":"http://127.0.0.1:5020/"}` (oder `"path":"index.html"`) | nein |
| `finish`      | `{"action":"finish","summary":"..."}`                         | —         |

`list_dir` und der Projektüberblick beim Start zeigen die eigenen Dateien von
`mc` nicht (`mc_run.log`, `mc_verlauf.json`, `.mc-runtime/`): Sie sind Zubehör,
kein Projektbestand. Mit `read_file` bleiben sie lesbar, wenn ausdrücklich
danach gefragt wird.

`run` akzeptiert zwei optionale Felder: `"background":true` startet einen
Dauerläufer (Dev-Server o. ä.) nicht-blockierend im Hintergrund — alle so
gestarteten Prozesse werden beim Programmende automatisch beendet (POSIX
über die Prozessgruppe, Windows über `taskkill /T`, jeweils samt
Kindprozessen). Auf POSIX gilt das auch für Prozesse, die ein normales `run`
per Shell-`&` hinterlässt: `mc` erkennt sie nach dem Kommando, meldet ihre
PID und behandelt sie wie einen `"background":true`-Start; läuft ein normales
`run` in den Timeout, wird seine ganze Prozessgruppe beendet. Als eigener
Prozess gilt dabei die ganze Prozessgruppe eines Starts: bei
`rm -f daten.db && python app.py` im Hintergrund also auch der Server, nicht
nur die Start-Shell – `kill` auf ihn ist erlaubt, und das Aufräumen am Ende
trifft ihn mit;
`"timeout"` (Sekunden, max. 300, Default 120) begrenzt normale, blockierende
Kommandos. Offensichtlich destruktive Kommandos (`sudo`, `rm -rf /` o. ä.)
werden unabhängig von `--yes` immer abgelehnt.

**Overwrite-Gate:** `write_file`/`write_files` auf eine **bereits existierende
Datei, die in diesem Lauf nie mit `read_file` gelesen wurde**, wird
**abgelehnt** — blindes Überschreiben würde den bestehenden Inhalt vernichten
(der klassische Fall: derselbe Prompt wird ein zweites Mal im selben
Projektordner ausgeführt, und das Modell hält alles für „neu"). Die
Fehlermeldung leitet das Modell an: erst `read_file`, dann gezielt
`edit_file` — oder, wenn der komplette Neuschrieb wirklich beabsichtigt ist,
die Aktion mit `"overwrite":true` wiederholen. Nach 2 Ablehnungen pro Pfad
greift ein Notausgang gegen Endlosschleifen (dann warnen die nachgelagerten
Checks wie bisher).

`edit_file` ist bewusst fehlertolerant gebaut, weil kleine Modelle den
exakten Text selten perfekt treffen: Weicht `old` **nur bei Leerraum am
Zeilenende** ab, wird automatisch der exakte Datei-Text übernommen. Wird
`old` gar nicht gefunden, liefert die Fehlermeldung die **ähnlichste Stelle
wörtlich aus der Datei** (ab Zeile N, mit Ähnlichkeits-Prozent) — das Modell
kann sie dann kopieren statt erneut zu raten. Für **Umbenennungen** (derselbe
Name an vielen Stellen) lehrt der System-Prompt: pro Datei **ein** `edit_file`
mit dem kurzen Namen und `"replace_all":true` statt vieler Einzel-Edits.

Schreibt eine Aktion eine **bereits bestehende, nicht-triviale** Datei auf
unter 40 % ihrer bisherigen Größe, gibt `mc` eine deutliche Warnung im
Ergebnis zurück (`ACHTUNG: ... hatte vorher X Zeichen, jetzt nur Y ...`) —
der häufigste Fall ist ein Modell, das versehentlich `write_file` statt
`read_file` nutzt und dabei den Inhalt zerstört.

### Projektkontext & Datei-Erkennung

Damit der Agent nicht ins Leere rät, bekommt er:

- **beim Start einen rekursiven Dateiüberblick** des Arbeitsverzeichnisses (so
  „sieht" er, was existiert);
- die **`find`-Aktion** mit **unscharfer** Suche — Groß-/Kleinschreibung sowie
  Leer- und Sonderzeichen werden ignoriert, d. h. „hello world" findet
  `helloworld.py` oder `HelloWorld.js`;
- die **`grep`-Aktion** (Inhaltssuche): sucht Text/Regex **in** Dateiinhalten
  und liefert `Datei:Zeile:Treffer` — für Änderungen an bestehendem Code der
  schnellste Weg: erst `grep` („wo ist die DELETE-Route?"), dann gezielt
  `read_file` + `edit_file`, statt viele Dateien komplett zu lesen;
- die Regel, eine bestehende Datei beim „Ändern" erst zu **suchen** und zu
  bearbeiten, statt blind eine neue anzulegen.

(Ordner wie `.git`, `__pycache__`, `node_modules`, `venv` werden dabei übersprungen.)

### Weiterentwicklung bestehender Projekte

Der wichtigste Praxisfall nach dem ersten Wurf: **denselben oder einen neuen
Prompt im selben Projektordner ausführen**. Kleine Modelle behandeln dabei
gern alles als „neu" — sie überschreiben Bestehendes oder starten Generatoren
neu. `mc` fängt das an mehreren Stellen **deterministisch im Tool** ab (nicht
per Hoffnung auf Modell-Disziplin):

- **Ist-Zustand-Hinweise:** Vor dem ersten Modell-Aufruf prüft `mc` selbst,
  ob im Arbeitsverzeichnis schon ein Projekt liegt (Marker wie `package.json`,
  `requirements.txt`, `vite.config.js` …) und ob in der Aufgabe genannte
  Dateien bereits existieren. Wenn ja, wird der Aufgabe ein Hinweis angehängt:
  *„Das ist eine WEITERENTWICKLUNG, kein Neubau — erst lesen, dann gezielt
  ändern, keinen Generator erneut ausführen."* Konkrete Hinweise direkt in
  der Aufgabe wirken bei kleinen Modellen deutlich besser als Regeln im
  System-Prompt. (Kein zusätzlicher LLM-Aufruf — reiner Dateisystem-Check.)
- **Overwrite-Gate** (siehe oben): blindes Überschreiben nie gelesener
  Dateien wird abgelehnt statt nur bedauert.
- **Generator-Konflikt-Check:** `npm create …`/`npx create-…` & Co. auf ein
  **existierendes, nicht-leeres Zielverzeichnis** wird vorab abgelehnt —
  solche Scaffolder fragen sonst interaktiv „Overwrite?" und hängen bis zum
  Timeout.
- **Kein stilles Warten auf Eingaben:** `run`-Kommandos laufen mit
  geschlossenem stdin. Ein Kommando, das interaktiv fragt (npm, pip u. a.),
  bekommt sofort EOF und scheitert mit lesbarer Meldung, statt den
  Timeout auszusitzen; die Timeout-Meldung erklärt zusätzlich beide
  möglichen Ursachen (Dauerläufer → `"background":true`, wartende Eingabe →
  non-interaktive Flags wie `-y`/`CI=true`).

Im Praxistest heißt das: Der **zweite Lauf desselben CRUD-Prompts** im selben
Ordner liest nur noch (list_dir/read_file), verifiziert per curl und beendet
sauber — **null Überschreibungen**, 17 statt 32 Schritte, halber Token-Verbrauch.

### Größere Projekte (viele Dateien / Verzeichnisse)

Für Projekte wie ein React-Frontend mit Flask-Backend:

- **`write_files`** legt mehrere Dateien (über mehrere Verzeichnisse) in **einem**
  Schritt an — verschachtelte Pfade werden automatisch erstellt. **Maximal 3
  Dateien pro Block** — größere Blöcke lehnt das Tool ab (mit Aufforderung zum
  Aufteilen), weil große Einzelantworten das Haupt-Truncation-Risiko sind. Die
  Regel wird damit **im Tool erzwungen**, nicht nur im Prompt erbeten.
- **`--max-steps N`** (Default 40) anheben, falls viele Schritte nötig sind.
- Der Agent wird angewiesen, für **neue Gerüste** offizielle Generatoren via `run`
  zu nutzen (z. B. `npm create vite@latest frontend -- --template react`) und
  danach gezielt einzelne Dateien anzupassen.

#### Fence-Modus: Dateiinhalte ohne JSON-Escaping (Default; `--no-fence` schaltet ab)

Die häufigste Fehlerklasse im Benchmark waren **Escaping-Fehler**: Modelle
müssen ganze Code-Dateien als JSON-Strings verpacken (jedes `"` und jeder
Zeilenumbruch escaped) — daran zerbrachen qwopus (fehlendes `}`), gemma4
(überzählige `]`) und die fable-Finetunes (`\\n`/single-quotes), obwohl der
Code selbst gut war. Der Fence-Modus behebt das an der Wurzel: **Metadaten als
JSON, Inhalte roh in ```content-Blöcken** — das Format, auf das Modelle am
besten trainiert sind. Nach den durchweg besseren Messwerten ist er inzwischen
**der Default** (`--no-fence` bzw. `MC_FENCE=0` stellt das alte
JSON-String-Verhalten wieder her):

    ```action
    {"action":"write_file","path":"hello.py"}
    ```
    ```content
    print('hello')
    ```

- `write_files`: je Datei ein Block, in derselben Reihenfolge wie die Pfade.
- **`edit_file` genauso:** `old`/`new` gehören im Fence-Modus **nicht** als
  JSON-Strings ins Action-JSON, sondern als rohe ```old- und ```new-Blöcke
  dahinter. Das war in den Weiterentwicklungs-Tests die mit Abstand größte
  Fehlerquelle (rohe Zeilenumbrüche in JSON-Strings → „Invalid control
  character"/„Unterminated string" in Serie); mit den Blöcken sank die
  JSON-Fehlerrate der betroffenen Läufe auf **0**.
- Enthält ein Inhalt selbst ```-Zeilen (z. B. Markdown): längerer Zaun
  (````content), schließender Zaun muss mindestens so lang sein (CommonMark).
- **Der Parser versteht immer beide Formate** — explizites `content` im JSON
  hat Vorrang, Fences füllen nur Lücken. Das Flag ändert nur, was der
  System-Prompt dem Modell beibringt.
- Fehlende Blöcke oder Anzahl-Mismatch werden als präziser Fehler
  zurückgespeist; die Auto-Continuation erkennt auch abgerissene
  ```content-Blöcke.

Erster Praxislauf (gemma4:26b-mlx, CRUD-Aufgabe): Modell folgte dem Format
vollständig (7 content-Blöcke, **0** JSON-content-Strings, **0**
Parse-/Escaping-Fehler), 6/6 Dateien — wobei die Finish-Verifikation einmal
eine vergessene Datei anmahnte, die das Modell dann nachlieferte.

#### Kontext-Beschneidung: ältere Schritte kürzen — aber cache-freundlich

Die Message-Historie wächst pro Schritt kräftig, weil jede Tool-Ausgabe und
jeder Schreib-Block (mit **komplettem Dateiinhalt**) dauerhaft mitgeschickt
wird — der Inhalt steht sogar doppelt drin (im Action-Block *und* im
Ergebnis). Auf lokalen Maschinen ist das Prompt-Processing der Flaschenhals:
jeder Schritt wird langsamer und teurer.

Deshalb kürzt `mc` **ältere** Schritte automatisch auf Kurzfassungen
(`(write_files ausgeführt: backend/app.py (1968 Z), … — Inhalte gekürzt)`);
die letzten **N** Schritte (Default 3, `--keep-context N`) bleiben
vollständig. System-Prompt und Aufgabentext werden nie angetastet. Die
Information geht nicht verloren — die Dateien liegen auf der Platte, und der
Agent wird im Kurztext darauf hingewiesen, bei Bedarf `read_file`/`grep` zu
nutzen. `--no-prune` schaltet das Verhalten ab.

**Aber erst bei Kontextdruck.** LM Studio & Co. (llama.cpp) haben einen
**Prompt-/KV-Cache**: Enthält ein Request den vorigen als *Präfix*, müssen
nur die **neuen** Tokens verarbeitet werden — und ein Agenten-Schritt ist
genau das (alte Historie + neue Antwort + neues Ergebnis). Eine frühere
`mc`-Version kürzte vor *jedem* Schritt und zerstörte damit genau diesen
Cache: pro Schritt wurde eine Nachricht **mitten in der Historie** verändert
(die gerade aus dem Vollständig-Fenster fiel), ab dort musste der Server die
kompletten letzten N Schritte — die größten Brocken — jedes Mal neu
vorverarbeiten. Jetzt lässt `mc` die Historie **unangetastet wachsen**,
solange sie sicher ins **geladene** Kontextfenster passt (via LM Studios
`/api/v0/models` abgefragt), und kürzt erst beim Überschreiten von ~70 %
davon **einmal im Batch** — danach ist das Präfix wieder stabil und der
Cache baut sich einmalig neu auf. Ob es wirkt, zeigt das
LM-Studio-Server-Log (Prompt-Cache-Treffer bzw. Zahl der zu verarbeitenden
Tokens). Ist das Fenster nicht abfragbar (z.B. Ollama, Cloud-Endpoints),
bleibt das alte Verhalten: dort ist Überlauf-Schutz wichtiger als
Cache-Optimierung, und bei Cloud-Anbietern sparen gekürzte Prompts direkt
Tokens und damit Geld.

#### Bestandscode: erst verstehen, dann planen, dann ändern

Kleine Modelle haben bei **bestehenden** Projekten einen Neubau-Reflex:
statt die betroffene Stelle zu suchen und gezielt zu ändern, schreiben sie
Dateien lieber komplett neu — Verstehen ist für sie teuer und unbelohnt.
Dagegen setzt `mc` vier ineinandergreifende Mechanismen:

1. **Projekt-Steckbrief & Code-Struktur im Startkontext** (automatisch, ohne
   Modell-Aufruf): erkannter Stack samt real vorhandener Kommandos
   (`pip install -r requirements.txt`, `npm run build`, …), die letzten
   Git-Commits, und je Quelldatei die **Funktionen/Klassen/Routen mit
   Zeilennummern** (Python via `ast`, JS/TS per Regex-Näherung). Ein Modell,
   das Struktur statt nur Dateinamen sieht, startet mit der Grundannahme
   *es gibt schon Code*.
2. **`--analyse` — die zweistufige Arbeitsweise**: Bei Aufgaben an
   Bestandscode arbeitet der Agent erst in einer reinen **Analyse-Phase**,
   deren Aktionsprotokoll **gar keine Schreibaktionen enthält** (was nicht im
   Protokoll steht, kann ein kleines Modell auch nicht benutzen — Weglassen
   ist zuverlässiger als Verbieten). Die Phase endet mit einer
   `plan`-Aktion: ein nummerierter Änderungsplan, je Punkt eine konkrete
   Änderung mit Dateipfad. Der Plan wird erst akzeptiert, wenn mindestens
   eine Datei gelesen wurde. Danach werden `write_file`/`edit_file`/`run`
   freigeschaltet und die Punkte nacheinander umgesetzt; beim `finish` wird
   das Modell einmalig an seinem **eigenen Plan** gemessen.
3. **Neubau-Bremse**: In einem Projekt mit Bestandscode wird das Anlegen
   *rein neuer* Dateien abgelehnt, solange im Lauf noch kein einziges
   `find`/`grep`/`read_file`/`list_dir` ausgeführt wurde. Ein leeres
   Suchergebnis schaltet ausdrücklich frei — erzwungen wird nur der erste
   Blick in den Bestand, nicht ein bestimmtes Ergebnis. Dazu die
   Prompt-Regel: ein leeres Suchergebnis heißt *Muster verbreitern und
   erneut suchen*, nicht *gibt es nicht*.
4. **Edit-Toleranz-Kaskade**: Die häufigste Fehlerklasse bei Änderungen an
   Bestandsdateien ist ein `old`, das zu 99 % stimmt — falsche Einrückung,
   doppeltes Escaping, eine halluzinierte Zeile in der Blockmitte. Nach dem
   exakten Match versucht `edit_file` deshalb der Reihe nach: zeilenweise
   getrimmter Vergleich (mit automatischer Einrückungs-Anpassung von `new`),
   Entfernen einer doppelten Escape-Ebene, und Block-Anker-Matching (erste
   und letzte Zeile exakt, Mitte ≥ 75 % ähnlich). Jede Stufe verlangt
   **Eindeutigkeit**, und ein Größen-Wächter lehnt Treffer ab, die deutlich
   größer sind als `old` — lieber ein erklärter Fehler als ein stiller
   Treffer an der falschen Stelle. Ohne die Kaskade führt ein harter
   Fehlschlag erfahrungsgemäß genau dorthin, wo wir nicht hinwollen: das
   Modell gibt auf und schreibt die ganze Datei neu.

#### Terminal-Komfort & `/skills` (optionales Modul `mc_terminal.py`)

Liegt `mc_terminal.py` neben `mc.py`, bekommt der interaktive Modus
Slash-Kommandos, Tab-Vervollständigung und eine persistente
Eingabe-History (`~/.mc/history`, Pfeil-hoch/Ctrl-R). Fehlt die Datei,
läuft `mc.py` unverändert im Ein-Datei-Betrieb — das Modul ist der
erste Schritt einer behutsamen Aufteilung der inzwischen recht groß
gewordenen Einzeldatei. Namenskonvention dabei: **alles, was zu `mc`
gehört, trägt das Präfix `mc_`** — Module wie `mc_terminal.py` genauso
wie Verzeichnisse wie `mc_skills/`.

**Skills** sind wiederverwendbare Aufgaben-Vorlagen als Textdateien:
`~/.mc/skills/<name>.md` (global) bzw. `mc_skills/<name>.md` (pro
Projekt, gewinnt bei Namensgleichheit). `$ARGUMENTS` wird durch alles
hinter dem Kommando ersetzt; optionale `---`-Kopfzeilen setzen Flags
**nur für diese Aufgabe**:

```markdown
---
analyse: true
check: true
beschreibung: Aenderung an bestehendem Projekt
---
Setze folgende Aenderung am BESTEHENDEN Projekt um: $ARGUMENTS
```

Aufruf: `/weiterentwickeln Gewicht-Feld ergänzen` (interaktiv oder als
Einmal-Aufgabe: `python3 mc.py "/weiterentwickeln …"`). Das erste Wort
einer Eingabe wird auch **ohne** Slash als Skill erkannt, wenn es exakt
einem Skill-Namen entspricht. Mehrere Skills für eine Aufgabe stehen
hintereinander: `/design /seo Baue die Startseite`.

Ein Skill kann **Vorlagen** mitbringen: ein Ordner `<name>/` neben `<name>.md`
mit fertigen Bausteinen (Code, Bilder, Beispiele). In der Aufgabe steht dann
nur die Liste der Dateien mit je einer Zeile, was drin ist (die erste Zeile der
Datei); das Modell liest, was es braucht, und übernimmt daraus. Die Vorlagen
eines globalen Skills legt `mc.py` dafür ins Projekt unter `mc_skills/<name>/`,
weil das Modell außerhalb des Projektordners nichts lesen darf. Dateien, die
dort schon liegen, bleiben unverändert. Höchstens 40 Dateien je Skill und
400 KB je Datei. `/skills` listet alles, `/help` zeigt
auch die eingebauten Kommandos, und bei Vertippern gibt es „Meintest
du …?"-Vorschläge.

**Skill `design`.** `mc_skills/design.md` hängt an eine beliebige Aufgabe
einen Gestaltungsauftrag an: Design-Variablen (Abstände, Schriftskala,
Farben, Dunkelmodus), Typografie, Aufbau, Bausteine mit allen Zuständen
(Dialoge statt `alert()`, Toasts, Leer-, Lade- und Fehlerzustand) und
Feinschliff. Aufruf: `python3 mc.py "/design Baue eine …"`. Derselbe
CRUD-Auftrag, dasselbe lokale Modell (`Inkling-2-Mini-4bit`), je ein Lauf:

| Ohne Skill | Mit Skill und Browser-Check |
|---|---|
| ![CRUD-App ohne Design-Skill](docs/screenshots/design-ohne-skill.png) | ![CRUD-App mit Design-Skill](docs/screenshots/design-mit-skill.png) |

Der Skill allein reichte nicht: Der Lauf lief ins Schrittlimit und die Seite
blieb im Browser bei „Personen werden geladen…“ stehen, obwohl die API-Abnahme
bestand. Erst mit dem Browser-Check (siehe `--check`) fand und behob das
Modell den JavaScript-Fehler selbst. `Muse-Glimmer-1.5-30B` baute mit demselben
Aufruf eine App ohne JavaScript-Fehler, zeigte aber Lade-, Fehler- und
Leerzustand gleichzeitig an; auch das meldet der Browser-Check, und das Modell
behob es in einem Folgelauf mit einer CSS-Regel:

![CRUD-App von Muse Glimmer mit Design-Skill](docs/screenshots/design-muse-mit-skill.png)

Der Skill muss im Projekt unter `mc_skills/` oder global unter
`~/.mc/skills/` liegen.

**Skill `spielgrafik`.** `mc_skills/spielgrafik.md` ist das Gegenstück für
Spiele (Canvas oder three.js): erst ansehen, die fünf schwächsten Stellen des
Bildes aufschreiben, verbessern, wieder ansehen, mindestens drei Durchgänge.
Dazu handwerkliche Regeln für Licht, Palette, Flächen, Tiefe, Figuren mit
Posen, Rückmeldung und Anzeige. Er setzt voraus, dass das Modell sein Spiel
sehen und anspielen kann; dafür zeichnet `browser_check` auch 3D und hält
Tasten (`hold`). Ein Jump-and-Run mit three.js, gebaut von
`Muse-Glimmer-1.5-30B`, oben vor und unten nach einem Lauf mit dem Skill
(Kristallhöhle und Vulkan):

![Spiel vor und nach dem Skill spielgrafik](docs/screenshots/spielgrafik-vorher-nachher.jpg)

Der Skill bringt **Bausteine** als Vorlagen mit (`mc_skills/spielgrafik/`):
`natur.js` (Tanne, Laubbaum, Busch, Fels, Grasbüschel, Wolke), `dinge.js`
(Münze, Sprungfeder, Stacheln, Fahne, Plattform), `grund.js` (fester Zufall,
Einfärben je Ecke, weicher Bodenschatten) und eine `LIESMICH.md` mit den acht
Handgriffen, durch die aus einem Grundkörper ein Gegenstand wird: mehrere
Teile, gebrochener Umriss, Stand auf dem Boden, Farbverlauf im Ding,
Unregelmäßigkeit mit festem Zufall, Rand oder Fase, Glanz nach Material, kleine
Bewegung. Der Anlass: Modelle beschreiben einen schönen Baum richtig und bauen
dann doch einen Kegel. Ein Baustein, den sie lesen und übernehmen können, ist
verlässlicher als jede Beschreibung. Die Bausteine brauchen nur three.js, das
sie als Wert bekommen (`tanne(THREE, {hoehe: 3, seed: 7})`). Die Vorschau
(`vorschau.html`) zeigt jeden Baustein neben der rohen Grundform:

![Bausteine des Skills spielgrafik neben den rohen Grundformen](docs/screenshots/spielgrafik-bausteine.jpg)

Dasselbe Spiel, links vor und rechts nach einem Lauf mit Bausteinen und
Bildkritik (`Muse-Glimmer-1.5-30B`, 36 Minuten, 109 Schritte, 22 Bildkritiken):
Das Modell las die `LIESMICH.md`, kopierte die Bausteine in seinen
ausgelieferten Ordner und ersetzte die Kegel und glatten Kästen durch Felsen,
Kristalle, Grasbüschel und Plattformen mit überstehender Decke. Die Level
blieben gleich.

![Zwei Welten vor und nach dem Lauf mit Bausteinen](docs/screenshots/spielgrafik-mit-bausteinen.jpg)

Der Baustein `plattform` hatte in der ersten Fassung einen Fehler, der erst im
fertigen Spiel auffiel: Der Rumpf lief nach unten so schräg zu, dass kein Licht
auf ihn fiel, und die Unterseite war ein schwarzer Zackenrand. Jetzt steht die
Vorderseite fast senkrecht, die Erde hat Schichten, Steine und Wurzeln, und die
Decke hängt in einem Stück mit runden Lappen über.

**Skill `spieltest`.** `mc_skills/spieltest.md` ist das Gegenstück für das
Spielgefühl: Zustand lesbar machen (`window.spielstand`), jede Welt mit
`hold`-Schritten und `watch` anspielen, jeden verlorenen Treffer am Momentfoto
prüfen, denselben Zug mit `fps` 30 und 120 vergleichen, beheben und dieselben
Züge erneut messen. Probe mit einem kleinen Canvas-Spiel, in das zwei Fehler
eingebaut waren (Trefferbereich dreimal so breit wie der gezeichnete Gegner,
ein Schritt je gezeichnetem Bild): `Muse-Glimmer-1.5-30B` fand beide nach zwölf
Schritten aus den Messwerten („bei 30 fps 360 px, bei 120 fps nach 2 s am
rechten Rand, und Leben fallen, während noch sichtbare Luft zwischen Figur und
Gegner ist“) und stellte auf feste Zeitschritte und kleinere Trefferbereiche
um. In dieser ersten Fassung baute das Modell dabei ungefragt zwei Welten und
einen Endgegner dazu, weil der Skill sie erwähnte; seither sagt er
ausdrücklich, dass nur getestet wird, was da ist. Ob das reicht, ist nicht
nachgemessen.

Vor diesem Lauf hatte das Modell die 3D-Ansicht nie gesehen, weil der
Test-Browser kein WebGL zeigte, und nur eine flache Ersatzansicht geprüft. Was
von der Verbesserung auf das Sehen und was auf die Regeln zurückgeht, ist nicht
getrennt gemessen. Texturen und Posen kamen von einem lokalen Bilddienst, den
ein eigener Skill unter `~/.mc/skills/` beschreibt: so lernt das Modell
Dienste des eigenen Rechners kennen, ohne dass sie fest in `mc.py` stehen.

**Einstellungen & Profile in der Sitzung:**

- `/settings` zeigt alle Laufzeit-Einstellungen (model, base_url, check,
  analyse, fence, verbose, prune, max_steps, keep_context, yes,
  context_length, think, api_key); `/settings check true` ändert eine
  davon sofort — ändert sich etwas, das im System-Prompt steckt
  (fence/check), wird er neu aufgebaut. `api_key` wird in der `/settings`-
  Anzeige nie im Klartext gezeigt (nur „gesetzt (verborgen)“/„nicht
  gesetzt“) — für `/profil speichern` wird trotzdem der echte Wert
  gesichert, sonst ließe sich das Profil nicht sinnvoll wiederherstellen.
- `/settings think false` (oder `--no-think`) schaltet Reasoning/Thinking
  ab (`reasoning_effort=none` + `enable_thinking=false` im Request) —
  gegen "Thinking"-Modelle, die ihr Antwort-Token-Budget beim Nachdenken
  (`reasoning_content`) aufbrauchen können, BEVOR sichtbarer Text
  entsteht (real beobachtet bei gemma4 über vMLX: 700 Reasoning-Chunks,
  0 Content-Chunks). mc.py erkennt `reasoning_content` jetzt im Streaming
  getrennt von `content` und unterscheidet bei einer leeren Antwort zwei
  Ursachen: echtes Kontext-Überlauf (wie bisher) vs. Budget beim
  Nachdenken aufgebraucht (kein Kontext-Problem — Kürzen hilft hier
  nichts, `/settings think false` schon). Von Endpoints ohne Reasoning
  werden die Zusatzfelder folgenlos ignoriert.
- `/model <id>` wechselt das Modell direkt, `/model` ohne Argument
  zeigt eine nummerierte Auswahlliste; `/models` listet alle Modelle
  des Endpoints (mit Preisen, falls er sie meldet).
- `/model-reset` erkennt den lokalen Engine-Typ (LM Studio über
  `/api/v0/models`, Ollama über `/api/tags`, vMLX/oMLX über `owned_by`
  in `/v1/models`) und lädt das aktuelle Modell explizit mit dem
  eingestellten `context_length` neu — Gegenmittel zum JIT-Reload-Default,
  der beim automatischen Neuladen greifen kann und kleiner sein kann als
  eine zuvor manuell gesetzte Fenstergröße (oder, wie sich gezeigt hat,
  auch einfach eine harte Modell-/Hardware-Grenze aufdecken kann — siehe
  blog.md Kapitel 33/34). Bei vMLX ist das Kontextfenster nur per
  Server-Start-Flag (`--max-model-len`) änderbar, bei oMLX nur über eine
  separate Admin-Anmeldung im Dashboard (nicht denselben API-Key wie
  `/v1/*`) — in beiden Fällen meldet `/model-reset` das ehrlich samt
  aktuellem Wert, statt ein Neuladen vorzutäuschen. Bei Cloud-Endpunkten
  (OpenRouter etc.) meldet es sauber „nicht anwendbar". Das tatsächlich
  nutzbare Kontextfenster (nicht das theoretische Maximum) fließt bei
  LM Studio, vMLX UND oMLX automatisch in die Kontext-Kürzung ein
  (`_loaded_ctx_tokens`).
- `/mode dev|chat` schaltet zwischen dem vollen Werkzeug-/Aktions-Prompt
  (`dev`, Standard) und reiner Unterhaltung ohne Dev-Prompt (`chat`) um —
  sinnvoll für Smalltalk/Rückfragen, die keine Aktionen brauchen. `/mode`
  ohne Argument zeigt den aktuellen Modus.
- `/profil speichern <name>` sichert den kompletten Einstellungs-Satz
  unter `~/.mc/profile/<name>.json`, `/profil laden <name>` stellt ihn
  wieder her (auch in späteren Sitzungen), `/profil liste` zeigt alle —
  z.B. ein Profil „lokal" (LM Studio, gemma) und eins „cloud"
  (OpenRouter, laguna) zum schnellen Umschalten.

#### Kontext-Paket: Batch-Lesen, Erkundungs-Unteraufträge, Plan-Datei, Diff-Review, `--resume`

Fünf Mechanismen nach dem Vorbild „Zustand auslagern, Umläufe sparen":

- **`read_files`**: mehrere Dateien in *einem* Schritt lesen (max. 5) —
  das Lese-Gegenstück zu `write_files`. Bei >90 % Prompt-Token-Anteil
  spart jeder eingesparte Umlauf bares Geld bzw. lokale Rechenzeit.
- **`explore`**: breite Erkundungen laufen als isolierter Unterauftrag
  mit *frischem* Kontext (nur Lese-Aktionen, max. 10 Schritte) — in den
  Haupt-Verlauf kommt **nur die Zusammenfassung**. Schützt kleine
  Kontextfenster davor, an Erkundungen zu ersticken.
- **Plan als Datei**: Der Änderungsplan der Analyse-Phase wird
  zusätzlich als `mc_plan.md` mit Abhak-Kästchen gesichert. Er überlebt
  Kontext-Kürzungen und Abbrüche — ein Folgelauf bekommt offene Punkte
  (`- [ ]`) automatisch als Hinweis vorgelegt und macht dort weiter.
  Bei sauberem finish wird die Datei aufgeräumt.
- **Diff-Selbstreview**: Vor dem akzeptierten finish bekommt das Modell
  einmalig sein **Gesamtwerk als Diff** vorgelegt (git status + Diff,
  gekappt): nichts vergessen, keine Debug-Reste, keine ungewollten
  Änderungen? Nutzt die ohnehin vorhandene Git-Absicherung.
- **`--resume`**: sichert den Verlauf nach jedem Schritt in
  `mc_verlauf.json` und setzt ihn beim nächsten Start fort — auch nach
  einem harten Abbruch. Die System-Message wird dabei immer frisch
  gebaut (aktueller Projektstand, aktuelle Prompts).

#### Auto-Continuation bei abgeschnittenen Antworten

Lange Antworten (große Multi-File-Blöcke) können **abgeschnitten** werden — sei es
durch ein Ausgabe-Token-Limit oder einen **Proxy/Verbindungsabbruch** mitten im
Stream. Dann fehlt das schließende `}` / der ```` ``` ````-Fence, und der
Action-Block wäre ungültig. `mc` erkennt das an **zwei** Signalen und fordert das
Modell automatisch zur **Fortsetzung** auf (bis zu 4×), bevor geparst wird:

- `finish_reason == "length"` (offizielles Token-Limit-Signal), **und**
- ein **Strukturcheck**: offener ```` ```action ````-Block ohne schließenden Fence
  — dieser fängt auch **Proxy-Abbrüche** ab, bei denen gar kein `finish_reason`
  ankommt.

Die abgeschnittenen Teile werden zusammengefügt, sodass am Ende ein vollständiger,
gültiger Block entsteht. Das ist die robuste Wurzel-Lösung — größen- und
modellunabhängig, **ohne** kaputtes JSON im Parser zu flicken.

`mc` zeigt bei jeder Fortsetzung **immer** (auch ohne `-v`) die erkannte Ursache,
damit man Gegenmaßnahmen treffen kann:

```text
⚠ Antwort abgeschnitten: Token-Limit (Ausgabe gekappt). Fordere Fortsetzung 1/4 …
⚠ Antwort abgeschnitten: Verbindung/Proxy hat den Stream abgebrochen — ggf. Proxy-/Netzwerk-Timeout erhoehen. Fordere Fortsetzung 1/4 …
```

So sieht man, ob ein **Token-Limit** (Modell/Server-Seite) oder ein
**Proxy-/Verbindungsabbruch** vorlag — im zweiten Fall hilft es, den Proxy- bzw.
Netzwerk-Timeout zu erhöhen.

#### Weitere Robustheits-Netze

Vier weitere Mechanismen, jeder auf einen real beobachteten Vorfall
zurückführbar:

- **Netzwerk-Retry:** Ein Fehler **vor** den ersten Antwort-Bytes (z. B.
  Read-Timeout, weil der Endpoint gerade ein Modell lädt) bricht den Lauf
  nicht mehr ab, sondern wird bis zu 3× mit Backoff (10 s/20 s) wiederholt.
  Reißt der Stream **mittendrin** ab, wird das Teilstück behalten und über
  die Auto-Continuation vervollständigt — auch abgerissene Prosa ohne
  offenen Fence gilt dabei als unvollständig.
- **Leere Antworten:** Lokale Server liefern bei überschrittenem
  **geladenem** Kontextfenster keinen Fehler, sondern schlicht nichts.
  Früher galt das als „Textantwort = fertig" und der Lauf endete
  stillschweigend mitten in der Aufgabe. Jetzt: Kontext hart auf den letzten
  Schritt beschneiden, bis zu 2× neu anfragen, danach sauberer Abbruch mit
  Erklärung (Modell mit größerem Kontext laden / `--keep-context` senken).
- **Lese-Schleifen-Erkennung:** Exakt dieselbe Lese-Aktion (read_file,
  list_dir, find, grep) direkt hintereinander wird abgefangen — beobachtet
  wurde dreimal `read_file` derselben 7-KB-Datei in Folge, was den Kontext
  vollpumpt und kleine Kontextfenster in genau den stillen Overflow von oben
  treibt.
- **Schrittbudget-Hinweis:** Bei ≤ 5 verbleibenden Schritten bekommt das
  Modell einen Hinweis, dass der Lauf gleich hart endet: Aufgabe **jetzt**
  abschließen, nichts Neues anfangen, `finish` mit ehrlicher Zusammenfassung
  (inkl. offener Punkte). Beobachteter Auslöser: die eigentliche Arbeit war
  nach 15 Schritten fertig, dann folgten 35 Schritte
  Verifikations-Perfektionismus bis zum Abbruch **ohne** finish.

Beispiel:

```bash
python3 mc.py --base-url https://server/v1 --max-steps 60 \
  "Erstelle ein Flask-Backend (backend/) mit /api/hello und ein React-Frontend (frontend/). Nutze write_files."
```

Hinweis: Realistisch wird das erst mit ausreichend großem **Kontextfenster** des
Servers (`num_ctx`, siehe oben) — bei kleinem Default „vergisst" das Modell bei
vielen Dateien früh Angelegtes.

Messungen mit vielen Modellen (dieselbe App von zwei Dutzend Modellen, ein
Belastungstest mit 41 Wünschen, Stromkosten, gemietete GPUs) stehen in [`docs/modellvergleich.md`](docs/modellvergleich.md).

## Verfügbare Modelle

Vom jeweiligen Endpoint abfragbar:

```bash
curl -s "$MC_BASE_URL/models" | python3 -m json.tool
# bzw. lokal (LM Studio):  curl -s http://localhost:1234/v1/models | python3 -m json.tool
```

Welche Modelle bereitstehen, hängt vom Server ab. Im Modell-Vergleich (siehe
unten) hat sich `gemma-4-26b-a4b-it@mxfp4` als zuverlässigstes lokales
Modell erwiesen; auch `qwen3-coder:30b` (Ollama) funktioniert gut, ist
lokal aber deutlich langsamer.

## Validierung & Git-Absicherung

Weil Modelle unzuverlässig sind (mal 6/6, mal kaputtes JSON), prüft `mc`
geschriebene Dateien und kann einen ganzen Lauf zurücknehmen:

- **Finish-Verifikation**: Beim `finish` prüft `mc` deterministisch, ob alle
  **in der Aufgabe wörtlich genannten Dateipfade** existieren und die
  geschriebenen Dateien valide sind. Fehlt etwas, wird das `finish`
  **zurückgewiesen** (max. 2×) und das Modell aufgefordert, **nur die
  fehlenden Dateien** nachzuliefern — fängt den Fall ab, dass sich ein Modell
  nach einem verworfenen Schritt in Prosa für „fertig" erklärt, obwohl Dateien
  fehlen. (Laufzeit-Artefakte wie `.db` und URLs werden ignoriert.)
- **Validierung nach dem Schreiben** (Default an, `--no-validate` schaltet ab):
  geänderte Dateien bekannter Typen werden geprüft — `.py` (Syntax via `ast`),
  `.json`, `.yaml`/`.yml` (wenn PyYAML da), `.php` (`php -l`, wenn installiert).
  Andere/nachsichtige Typen (HTML, CSS, JS) werden übersprungen. Schlägt eine
  Prüfung fehl, wird der Fehler **in den Loop zurückgespeist**, sodass das Modell
  die Datei selbst korrigiert (Auto-Retry über die normalen Schritte).
- **Git-Absicherung** — **nur wenn gefahrlos möglich**: `git` muss installiert
  sein **und** der Arbeitsbaum beim Start **sauber** (keine offenen Änderungen).
  Findet `mc` in einem sonst sauberen Verzeichnis **noch gar kein Git-Repo**
  vor (der Normalfall, wenn man `mc` in einem frischen Projektverzeichnis
  benutzt — siehe [„`mc` getrennt vom Projekt betreiben"](#mc-getrennt-vom-projekt-betreiben-empfohlen)),
  legt `mc` **automatisch eines an**: `git init`, eine `.gitignore` mit den
  üblichen Ausschlüssen (`node_modules/`, `venv/`, `__pycache__/`, `*.db`,
  `dist/`, `build/`, `.DS_Store` — nur falls noch keine vorhanden ist) und ein
  Baseline-Commit des bereits Vorhandenen. Das ist risikoarm und jederzeit
  rückgängig zu machen (nur ein lokales `.git`-Verzeichnis, kein Remote, kein
  Push). Ein bereits vorhandenes, aber **unsauberes** Repo (offene Änderungen)
  bleibt dabei unangetastet — kein automatischer Eingriff in bestehende Arbeit.
  - Endet ein Lauf mit einem **sauberen `finish`** (keine offenen Probleme),
    committet `mc` die berührten Dateien automatisch als einen
    Sicherungspunkt — mit der `finish`-Zusammenfassung als Commit-Message.
    Das funktioniert auch **unbeaufsichtigt mit `--yes`**, nicht nur
    interaktiv.
  - Endet ein Lauf **nicht sauber** (Schrittlimit erreicht oder noch
    ungültige Dateien), bietet `mc` interaktiv an, den Lauf per Git zu
    verwerfen (getrackte Dateien → zurück auf HEAD, neu angelegte →
    gelöscht). Bei `--yes` wird in diesem Fall **nichts automatisch
    verworfen** — automatisches Löschen ohne Rückfrage wäre riskanter als
    einen unfertigen Stand einfach liegen zu lassen; die Änderungen bleiben
    einfach uncommitted und damit jederzeit manuell prüf- und verwerfbar.
  - Ist keine der Bedingungen erfüllbar (kein Git installiert, oder ein
    bereits vorhandenes Repo mit offenen Änderungen), ist die gesamte
    Git-Absicherung still deaktiviert — Änderungen sind dann endgültig.

So bleibt von einem misslungenen Lauf nichts Kaputtes liegen und ein
gelungener Lauf hinterlässt einen nachvollziehbaren Commit — auch ganz ohne
manuellen `git init` vorher.

## Sicherheit

- **Bestätigung** vor jedem Schreibvorgang und jedem Shell-Kommando
  (außer mit `--yes`).
- **Validierung** geschriebener Dateien (py/json/yaml/php, JSX/TSX per
  esbuild/oxlint aus `node_modules/.bin` falls vorhanden) + automatische
  **Git-Absicherung** (Auto-Init, Auto-Commit bei sauberem `finish`,
  Rollback-Angebot sonst — siehe oben). HTML-Dateien: eingebettetes
  `<script>`-JS (ohne `src`, ohne `importmap`/JSON-Typ) wird ebenfalls auf
  Syntaxfehler geprüft — projektlokal per esbuild/oxlint, sonst per
  system-weitem `node --check` als Fallback (funktioniert auch ohne
  npm-Projekt, z.B. bei einer einzelnen `index.html` mit CDN-Importen).
- **Overwrite-Gate**: das Überschreiben einer existierenden, im Lauf nie
  gelesenen Datei wird abgelehnt (erst lesen, dann `edit_file` — bewusster
  Neuschrieb nur per `"overwrite":true`).
- **Warnung bei drastischem Dateischrumpfen**: überschreibt eine Aktion eine
  bestehende, nicht-triviale Datei mit unter 40 % ihrer bisherigen Größe
  (typischer Fall: `write_file` versehentlich statt `read_file` benutzt),
  bekommt das Modell das im Ergebnis explizit mitgeteilt.
- **Destruktive Kommandos werden abgelehnt**: `run` prüft jedes Kommando
  gegen ein Muster für offensichtlich gefährliche Aufrufe — Unix (`sudo`,
  `rm -rf /` bzw. `~`, `dd ... of=/dev/`, `shutdown`/`reboot`, `mkfs`)
  **und Windows** (`del /s`, `rmdir /s`, `format c:`, `reg delete`,
  `diskpart`) — auch mit `--yes`.
- Schrittlimit pro Aufgabe (Default **40**, via `--max-steps` / `MC_MAX_STEPS`)
  als Schutz vor Endlosschleifen. Die einmaligen Abschluss-Nachfragen von `mc`
  selbst (Check, Browser, Plan, Notizen, Diff-Review) zählen nicht dagegen: jede
  verlängert das Limit um `MC_FINISH_GRACE_STEPS` Schritte (Default 3). Es gibt
  höchstens sechs davon je Aufgabe (Browser bis zu zweimal), die Zugabe ist also
  auf 18 Schritte begrenzt. Gezählt werden Antworten des Modells: Mehrere Aktionen
  in einer Antwort sind ein Schritt. Schreibt das Modell kurz vor dem Limit noch
  neue Änderungen, wächst es bis höchstens auf das Doppelte
  (`MC_MAX_STEPS_GROWTH`); reines Lesen, Prüfen oder dieselbe Änderung noch
  einmal verlängert nichts.
- **120 s** Timeout pro Shell-Kommando (bis **300 s** einstellbar über
  `"timeout"` in der `run`-Aktion); Dauerläufer gehören mit
  `"background":true` gestartet, damit sie den Agenten nicht blockieren.
- Tool-Ausgaben an das Modell werden auf **8000 Zeichen** gekürzt.

Trotzdem gilt: `run` führt beliebige Shell-Kommandos aus. `mc` am besten in
einem Projektverzeichnis nutzen, dem du vertraust — und `--yes` nur bewusst.

## Beispiel

```text
$ python3 mc.py --yes "Erstelle fizzbuzz.py das FizzBuzz von 1 bis 15 ausgibt, führe es dann aus."

── Schritt 1 ─────────────────────────────
Ich lege die Datei an.
✓ OK, 182 Zeichen nach fizzbuzz.py geschrieben.

── Schritt 2 ─────────────────────────────
» run python fizzbuzz.py
✓ exit=127

── Schritt 3 ─────────────────────────────
Python nicht gefunden, ich versuche python3.
» run python3 fizzbuzz.py
✓ exit=0

✓ FizzBuzz von 1 bis 15 erfolgreich erstellt und ausgeführt.
```

## po.py — Product-Owner-Dialog vor mc.py

`mc` setzt eine Aufgabe woertlich und praezise um — das macht es
zuverlaessig, aber nicht kreativ: ein knapper Wunsch bleibt ein knapper
Wunsch. `po.py` ist ein eigenstaendiges, kleines Werkzeug davor: es
nimmt einen knappen Wunsch entgegen, stellt bei echter Mehrdeutigkeit
GENAU EINE Rueckfrage, und formuliert sonst eine ausformulierte,
eigene Ideen einbringende Aufgabenbeschreibung — die dann `mc`
umsetzt. `mc.py` selbst bleibt dabei komplett unangetastet; `po.py`
haengt sich nur davor.

```bash
python3 po.py "Baue ein kleines Tetris" --dir meinprojekt/
```

Ablauf:
1. `po.py` liest den Ist-Zustand von `--dir` (vorhandene Dateien,
   `MC-NOTIZEN.md`) und schickt den Wunsch zusammen mit diesem Kontext
   an das Modell.
2. Bei einer Rueckfrage wird sie ausgegeben und auf eine Antwort
   gewartet (`> `-Prompt) — der Dialog laeuft weiter, bis maximal eine
   Frage beantwortet und eine Spezifikation fertig ist.
3. Die fertige Aufgabe wird angezeigt; `[Enter]` startet `mc.py` direkt
   damit, ein Text schlaegt eine Aenderung vor (geht zurueck an
   `po.py`), `n` bricht ab.
4. `mc.py` laeuft danach ganz normal als Subprozess mit der fertigen
   Aufgabe samt Abnahmekriterien als Argument.

### Unabhaengige Abnahme (`--abnahme`)

Wer baut, prueft sich selbst zu freundlich. Mit `--abnahme` startet `po.py`
nach dem Bauen einen frischen Lauf, der nur den woertlichen Wunsch kennt. Er
arbeitet auf einer **Kopie** des Projekts, benutzt die Anwendung (auch im
Browser), legt das erwartete Ergebnis vorher fest und versucht, sie
kaputtzumachen. Befunde ab "mittel" gehen an einen neuen Bau-Lauf, hoechstens
zweimal; danach wird jeweils neu abgenommen. Bleibt etwas offen oder kommt kein
brauchbarer Bericht, endet `po.py` mit Exit-Code 2.

```bash
python3 po.py --abnahme --check "Kunden sollen sich selbst anmelden koennen"
python3 po.py --nur-abnahme --yes "Kunden sollen sich selbst anmelden koennen"   # nur pruefen
```

Gemessen mit Muse Glimmer an zwei Funktionen mit gruenen Tests: In 4 und 8
Minuten fand die Abnahme alle drei schweren Fehler, die vorher eine Pruefung
von Hand gefunden hatte, und zwei weitere, die dabei uebersehen worden waren.
Die Kopie enthaelt auch die Daten des Projekts; sie wird danach geloescht.

Im [langen Belastungstest](docs/modellvergleich.md#langer-belastungstest-41-wünsche-an-dieselbe-app-muse-glimmer-dezember-2026)
fand die Abnahme bei sechs von acht Wuenschen Fehler trotz gruener Tests. Sie
uebersah aber abgeschnittene Balken in einem Diagramm: Grafische Ergebnisse
zusaetzlich selbst ansehen.

Wichtige Optionen (siehe `python3 po.py --help` fuer alle):

| Option | Bedeutung |
|---|---|
| `--dir <pfad>` | Projektverzeichnis (Kontext + wird an `mc.py` weitergereicht, Default `.`) |
| `--no-run` | `mc.py` NICHT automatisch starten — nur die fertige Aufgabe ausgeben (z.B. zum Kopieren) |
| `--check` / `--plan` / `--yes` / `--no-net` | 1:1 an `mc.py` durchgereicht |
| `--base-url` / `--model` / `--api-key` | wie bei `mc.py`, Default aus `MC_BASE_URL` / `MC_MODEL` / `MC_API_KEY` |

`po.py` nutzt denselben Endpunkt/dieselben Env-Variablen wie `mc.py`
(inkl. `MC_HEADERS` fuer zusaetzliche HTTP-Header).

## mc_web.py — laufende Sitzungen im Browser steuern

`mc_web.py` ist eine eigene kleine Oberfläche, die getrennt von `mc.py` läuft
und nur die Python-Standardbibliothek braucht (macOS und Linux). Sie zeigt alle
Läufe dieses Rechners, auch die im Terminal gestarteten.

```bash
python3 mc_web.py --ordner ~/projekte
```

Danach `http://127.0.0.1:5080` öffnen. Mit `--merken` werden Ordner, Adressen
und Port gespeichert, künftig genügt dann `python3 mc_web.py`. Beim ersten Start wird einmalig ein
Passwort angezeigt, ein eigenes setzt `python3 mc_web.py --passwort`.

![Ein Lauf wartet auf die Freigabe, eine Datei zu schreiben](docs/screenshots/mc-web.png)

Du kannst dort live mitlesen, Änderungen und Kommandos erlauben oder mit
Begründung ablehnen, mitten im Lauf einen Hinweis geben (gilt ab dem nächsten
Schritt), pausieren, stoppen, neue Aufträge starten sowie Bildschirmfotos und
Änderungen ansehen. Wird `mc_web.py` beendet, laufen die Sitzungen weiter.
Modell und Endpunkt kommen wie immer aus `~/.mc.json` oder den Umgebungsvariablen.

**Gründlich prüfen:** Der Schalter beim Eingabefeld und beim neuen Auftrag ist
der Check-Modus (`--check`): mc muss das Ergebnis ausprobieren, bevor es fertig
meldet. Er ist an, außer die `mc.json` des Ordners sagt etwas anderes, und gilt
für diese Sitzung. Umlegen wirkt sofort, auch mitten in einem Auftrag.

Die Liste links lässt sich mit dem Knopf oben links einklappen, der Browser merkt
sich das. Eingeklappt zeigt eine Zahl am Knopf, wie viele Läufe auf dich warten.

Solange nichts Neues im Verlauf erscheint, steht darunter, was gerade passiert und
seit wann: „Modell denkt nach“, „Modell schreibt den nächsten Schritt“ oder „mc führt
den Schritt aus“. Sobald Text kommt, verschwindet die Anzeige.

**Arbeitsverzeichnis und App-Start.** Bei einem neuen Auftrag wählst du den
Ordner innerhalb von `--ordner` (mehrfach angebbar) aus oder legst einen
Unterordner an, z.B. `./tetris`. Ist mc fertig, erscheint **App starten**:
Backend und Frontend laufen dann weiter, auch wenn du die Seite schließt. Eine
Leiste im Projekt zeigt, ob die App läuft und jeder Dienst antwortet, mit
**App öffnen**, **App beenden** und der Ausgabe, z.B. nach einem Absturz. Das
Starten geht auch im Terminal:

```bash
python3 mc.py --dir ~/projekte/tetris --start
```

Was gestartet wird, steht in `mc-start.json` im Projekt. mc legt die Datei bei
Aufträgen aus der Oberfläche selbst an, du kannst sie aber auch schreiben:

```json
{"dienste": [
  {"name": "backend",  "befehl": "cd backend && .venv/bin/python app.py", "port": 5001},
  {"name": "frontend", "befehl": "cd frontend && npm run dev", "port": 5173, "oeffnen": true}]}
```

Ohne diese Datei werden Vite und andere npm-Projekte, Flask, FastAPI und
einzelne HTML-Seiten erkannt. Die Dienste laufen innerhalb derselben
Projektgrenze wie alle Kommandos des Modells.

![Tetris mit Vite und Flask, aus einem Satz gebaut und über die Oberfläche gestartet](docs/screenshots/mc-web-tetris.png)

**Dateien mitgeben.** Beim neuen Auftrag, über die Büroklammer oder per
Hineinziehen lädst du Dateien jeder Art hoch, z.B. eine CSV zum Auswerten. Sie
landen in `uploads/` im Projekt, überschreiben nie etwas und bleiben aus Git
heraus. mc erfährt den Pfad mit deiner Nachricht. Größer als 500 MB nur mit
`--max-mb`. Excel, PDF und Ähnliches liest mc mit Python; Bilder sieht das
Modell, wenn es Bilder versteht.

**Vom Handy über ein VPN** (WireGuard, Tailscale …): zusätzlich die
VPN-Adresse des Rechners angeben, z.B. `--host 10.8.0.1`. Beim Aufruf über einen
Rechnernamen auch `--name mein-mac.example`; der eigene Name (`mein-mac.local`)
geht immer. `--host 0.0.0.0` macht die Seite im ganzen Netz erreichbar.

**Zur Sicherheit:** Wer sich hier anmeldet, kann Kommandos auf dem Rechner
freigeben. Deshalb gilt ohne `--host` nur der eigene Rechner, immer mit Passwort,
und startbar sind nur Projekte aus `--ordner` und `--projekt`. Gestartete Apps
sind über die Ports 5081 bis 5099 erreichbar, ebenfalls nur für Angemeldete. Die Verbindung
selbst ist nicht verschlüsselt, das übernimmt das VPN: nie direkt ins Internet
stellen. Unter macOS verhindert die Projektgrenze, dass Kommandos des Modells
sich selbst etwas freigeben; ohne diese Durchsetzung (`sandbox-exec`) ist das
nicht garantiert.

**Mehrere Aufträge:** In verschiedenen Ordnern laufen sie nebeneinander. Im selben
Ordner arbeitet immer nur einer; für einen zweiten bietet die Oberfläche an, ihn
als Zusatz zu schicken oder danach zu starten. `mc.py` im Terminal warnt nur.

**Später weitermachen:** Öffne eine beendete Sitzung und schreib den nächsten
Auftrag. Das Modell kennt das bisherige Gespräch, auch nach einem Neustart des
Rechners. Das geht für Projekte in den freigegebenen Ordnern. **Löschen**
entfernt eine beendete Sitzung; die Dateien im Projekt bleiben.

**Tagesstatistik:** Unten links zeigt **Statistik**, wie viele Token pro Tag
gesendet, neu gelesen und empfangen wurden, dazu Anfragen, Läufe und Modellzeit,
aufgeteilt nach Projekt und Modell. Im Terminal:

```bash
python3 mc.py --statistik        # letzte 7 Tage
python3 mc.py --statistik 30
```

![Tagesstatistik in der Weboberfläche](docs/screenshots/mc-web-statistik.png)

Über **Vergleichspreis eintragen** gibst du pro Modell an, was es bei einem
Anbieter kosten würde. Dann steht überall dabei, wie viel du gegenüber diesem Preis
gespart hast (ohne Strom). Viele Anbieter berechnen wiederholte Eingabe günstiger.
Trägst du auch diesen Preis ein, siehst du zwei Beträge: **Gespart**, wenn der
Anbieter so viel wiedererkennt wie dein Rechner, und **Ohne Cache-Rabatt**, wenn er
nichts wiedererkennt. In Wirklichkeit läge es dazwischen.

Gezählt wird, was der Modell-Server nach jeder Antwort meldet, auch für `po.py`
und Läufe im Terminal; abgebrochene Anfragen fehlen. Die Zahlen liegen ohne
Inhalte unter `~/.mc/verbrauch/`, eine Datei pro Tag.

**Hilfe:** Unten links öffnet **Hilfe** kurze Anleitungen zum Aufklappen: Auftrag
geben, mitlesen und steuern, weitermachen, App starten, Einstellungen je Ordner,
Statistik, Passwort. Was in `~/.mc/hilfe.txt` steht, erscheint dort unter **Eigene
Notizen**, z.B. die Befehle, mit denen du deine Modelle startest.

**Modell wechseln:** Das gleichnamige Thema der Hilfe zeigt, was gerade gilt
(Endpunkt, Modell und woher die Angaben stammen), und fragt den Modell-Server,
welche Modelle er anbietet. Kennt er den eingestellten Namen nicht, steht dort
eine Warnung. Der Name muss genau stimmen: Splash etwa lehnt Anfragen an ein
anderes als das geladene Modell ab.

![Hilfe: Modell wechseln](docs/screenshots/mc-web-hilfe.png)

- **Für ein Projekt:** beim neuen Auftrag **Einstellungen für diesen Ordner**,
  dort Modell und bei Bedarf Endpunkt. Gilt ab dem nächsten Auftrag in diesem
  Ordner, ohne Neustart.
- **Für alle Projekte:** Hat `mc_web.py` beim Start `MC_BASE_URL` und `MC_MODEL`
  mitbekommen, dann beenden und mit den neuen Werten starten; laufende Aufträge
  arbeiten dabei weiter. Stehen beide stattdessen in `~/.mc.json`, genügt es, die
  Datei zu ändern: sie wird bei jedem Auftrag neu gelesen.
- **Im Modell-Server ein anderes Modell laden,** hier mit Splash auf demselben
  Port. Das zweite Modell liegt in einem Ordner, `--model` legt den Namen fest:

```bash
splash serve --model-dir /pfad/zum/modell --model mein/modell-b --port 8001
MC_BASE_URL=http://127.0.0.1:8001/v1 MC_MODEL=mein/modell-b python3 mc_web.py
```

Eine offene Sitzung behält ihr Modell, bis du sie beendest und dort weiterschreibst.
Zwei große Modelle gleichzeitig brauchen doppelt so viel Arbeitsspeicher; sollen
beide laufen, bekommt das zweite einen eigenen Port, und der Endpunkt wird je
Projekt gewählt.

`mc.py` legt jeden Lauf unter `~/.mc/sitzungen/<Datum-Uhrzeit-Kürzel>/` ab, nur
für dich lesbar. Sitzungen aus der Oberfläche bleiben, bis du sie löschst, von
Läufen im Terminal die letzten 60. `MC_SITZUNG=0` schaltet das und die
Statistik ab. Rückfragen von
`po.py` selbst erscheinen dort noch nicht, wohl aber die `mc.py`-Läufe, die es
startet.

## Ideen für Erweiterungen

- Git-Kontext (Branch, Diff) automatisch in den Prompt geben
- Konfigurierbare Allow-/Deny-Liste für `run`-Kommandos

## Lizenz & Haftung

Lizenziert unter der **MIT-Lizenz** — siehe [`LICENSE`](LICENSE).

Die Software wird **komplett ohne jegliche Gewährleistung und ohne jede Haftung**
bereitgestellt; die Nutzung erfolgt auf eigenes Risiko. Das Tool kann auf
Anweisung eines Sprachmodells Dateien überschreiben und beliebige Shell-Kommandos
ausführen — der Autor haftet nicht für daraus entstehende Schäden, Datenverluste
oder Kosten. Details im Haftungsausschluss in der `LICENSE`-Datei.

## Dateien

| Datei              | Inhalt                                       |
|--------------------|----------------------------------------------|
| `mc.py`            | Das komplette Tool                           |
| `po.py`            | Product-Owner-Dialog vor `mc.py` (eigene CLI, siehe oben) |
| `tests/test_mc.py` | pytest-Suite für die deterministischen Teile (`python3 -m pytest tests/`; braucht `pytest`, die Vibelove-Tests zusätzlich `flask` — am einfachsten in einem venv außerhalb des Repos) |
| `mc_benchmark/runner.py` | Standard-CRUD-Benchmark über mehrere Modelle (OpenRouter); räumt zwischen den Läufen Port 5020 frei |
| `mc_benchmark/abnahme.py` | Abnahme-Batterie für eine Benchmark-App (8 Kern- und 3 Validierungsfälle); nutzt ein projektlokales `.venv` oder `venv` |
| `README.md`        | Diese Datei                                  |
| `requirements.txt` | Abhängigkeiten (keine — nur Stdlib-Hinweis)  |
| `mc_konf.py` | Einstellungen pro Projekt (`mc.json`) samt Bestätigung heikler Werte |
| `mc_verbrauch.py` | Tagesstatistik der Token (`mc.py --statistik` und Weboberfläche) |
| `mc_start.py` | Liest `mc-start.json` oder erkennt, wie ein Projekt gestartet wird (`mc.py --start`) |
| `mc_web.py`, `mc_web_ui/`, `mc_sitzung.py` | Weboberfläche für laufende Sitzungen und das Mitschreiben dafür (optional, `mc.py` läuft auch ohne) |
| `docs/screenshots/` | Bilder für diese README (Terminal-Sitzungen von `mc.py` und `po.py`, Vergleich mit und ohne Design-Skill) |
| `docs/modellvergleich.md` | Messungen mit vielen Modellen: CRUD-Benchmark, Belastungstest mit 41 Wünschen, Stromkosten, gemietete GPUs |
| `mc_skills/` | Mitgelieferte Skills, u. a. `design.md` (Gestaltungsauftrag), `spielgrafik.md` mit dem Vorlagen-Ordner `spielgrafik/` (Spiele schöner machen), `spieltest.md` (Spiele anspielen und messen) und `crud-personen.md` (Benchmark-Aufgabe) |
| `LICENSE`          | MIT-Lizenz + Haftungsausschluss              |
