# Modellvergleich

Messungen aus der Entwicklung von `mc`, früher Teil der README. Die Geschichte dazu
steht in [`blog.md`](../blog.md).

### Praxistest: Todo-App (Flask + React)

Getestet mit `qwen3-coder:30b` und `num_ctx = 128k`. Auftrag: *„Erstelle eine
kleine Todo-App: Flask-Backend mit REST-API (GET/POST/DELETE /api/todos) in
backend/ inkl. requirements.txt, und ein React-Frontend in frontend/ … nutze
write_files."*

Ergebnis: **6 Dateien in nur 3 Schritten** (zwei `write_files`-Bündel + `finish`):

```
backend/app.py            Flask + Flask-CORS, In-Memory-Todos, GET/POST/DELETE
backend/requirements.txt  Flask==2.3.3, Flask-CORS==4.0.0
frontend/package.json     React 18, react-scripts
frontend/src/index.js     ReactDOM-Einstiegspunkt
frontend/src/App.jsx      Todos anzeigen/hinzufügen/löschen, fetch -> :5000
frontend/public/index.html
```

Der Code war in sich stimmig und syntaktisch gültig (Python-`ast`- und
JSON-Check bestanden); Frontend und Backend passten zusammen (Port 5000, CORS
aktiv). Für ein kleines Projekt also durchaus brauchbar — als Gerüst zum
Weiterarbeiten, nicht als fertiges Produkt.

> Server-Setup beim Test: Ollama auf einem **Mac mini M4 Pro (24 GB RAM)**.
> `qwen3-coder:30b` (≈18 GB im Q4-Quant) passt damit in den Unified Memory;
> ein großes `num_ctx` (128k) kostet zusätzlich KV-Cache-Speicher, läuft auf
> 24 GB aber noch. Die Antwortzeit pro Schritt liegt dadurch bei einigen
> Sekunden bis ~1–2 Minuten je nach Dateimenge.

### Modell-Challenge: dieselbe CRUD-App von mehreren Modellen

Gleiche Aufgabe an mehrere Modelle (je `--yes --max-steps 30`, 10-Min-Timeout):
eine **Personenverwaltung** mit Flask + SQLite Backend (CRUD-API für
name/adresse/telefon) und React-Frontend (Tabelle + Anlegen/Bearbeiten/Löschen).
Lokale Modelle auf dem Mac mini M4 Pro (24 GB, `num_ctx` 128k); Cloud-Modelle via
OpenRouter.

| Modell | Wo | Zeit | Dateien | Kosten | Ergebnis |
|---|---|---:|:---:|---:|---|
| **z-ai/glm-5.2** | ☁️ Cloud (OpenRouter) | **48 s** | 6/6 | $0.0174 | ✅ vollständig, alle 4 Endpunkte, sauberes CRUD-Frontend |
| **deepseek/deepseek-v4-pro** | ☁️ Cloud (OpenRouter) | 55 s | 6/6 | $0.0101 | ✅ vollständig, alle 4 Endpunkte, sauberes CRUD-Frontend |
| **google/gemma-4-26b-a4b-it** | ☁️ Cloud (OpenRouter) | 26–189 s | 6/6 | ~$0.002 | ✅ **5/5 Läufe vollständig** — zuverlässigster Kandidat; dasselbe Modell wie lokal `gemma4:26b-mlx`, nur viel schneller |
| **Ornith-1.0-35B (Q3_K_L)** | 💻 Lokal (Mac mini) | 97–1007 s | 0–7 / 6 | – | ⚠️ **hohe Varianz über 6 Läufe:** Dateien 0/4/5/6/6/7, nur ~½ vollständig; bester Lauf 168 s/6-6 war das obere Ende, nicht typisch. Schnell wenn's klappt, aber unzuverlässig (JSON-Fehler/leere Antworten); nach System-Message-Fix, s. u. |
| Ornith-1.0-35B (IQ3_XS) | 💻 Lokal (Mac mini) | 234 s | 5/6 | – | ⚠️ stärker quantisiert: langsamer, `package.json` fehlte, **3× Auto-Continuation** nötig (Antworten rissen ab), Backend ohne 404 — Quant-Verlust ggü. Q3_K_L sichtbar |
| **qwen3-coder:30b** | 💻 Lokal (Mac mini) | 593 s | 6/6 | – | ✅ vollständig (1 Lauf) |
| qwen3-coder-30B-**A3B** (UD-Q4_K_XL) | 💻 Lokal (Mac mini) | 248–845 s | 0–7 / 6 | – | ⚠️ über 5 Läufe nur **2/5 vollständig** (~40 %); 2 Totalausfälle (0 Dateien, JSON-Fehler + Prosa-„fertig"). Trotz MoE/3B-aktiv **kein** Tempovorteil — Bandbreite limitiert |
| **gemma4:26b-mlx** | 💻 Lokal (Mac mini) | 285–492 s | 6/6 | – | ✅ **5/5 Läufe vollständig** (langsamer als Cloud, aber genauso zuverlässig); 3 Läufe wurden von Validierung/Auto-Continuation gerettet |
| gemma3:4b | 💻 Lokal (Mac mini) | 189 s | 2 | – | ⚠️ nur DB-Stub (kein `@app.route`), kein Frontend |
| gemma3:12b | 💻 Lokal (Mac mini) | 186 s | 0 | – | ❌ Code ok, aber `write_files`-JSON ungültig → nichts geschrieben |
| **qwopus3.6:27b (Q4_K_M)** | 💻 Lokal (Mac mini) | 338 s | 6/6 | – | ✅ vollständig (inkl. CSS-Styling & Bearbeiten) — **erst nach Prompt-Fix**: 1. Versuch scheiterte an abgeschnittenem JSON (fehlendes letztes `}`) |
| gemma-4-12B-coder-fable5 (Q4_K_M) | 💻 Lokal (Mac mini) | 464 s | 0 | – | ❌ Coder-Finetune, aber JSON dauerhaft kaputt (`\\n`, single-quotes) → nichts geschrieben |
| coe-gemma4-coding (14B) | 💻 Lokal (Mac mini) | abgebr. | 0 | – | ❌ produzierte nur einen kaputten „thought"-Stream (endlose Punkte), unbrauchbar |
| gpt-oss:20b | 💻 Lokal (Mac mini) | 1 s | 0 | – | ❌ leere Antwort (Reasoning-Modell, `/v1`-inkompatibel) |
| qwen3.6:35b-mlx | 💻 Lokal (Mac mini) | – | – | – | ⏳ Server liefert HTTP 500 (Modell noch nicht lauffähig) |
| qwen3.6:27b-mlx | 💻 Lokal (Mac mini) | – | – | – | ⏳ Server liefert HTTP 500 (Modell noch nicht lauffähig) |

> **Lokal** = Ollama auf dem Mac mini M4 Pro (24 GB, `num_ctx` 128k), kostenlos
> aber langsam. **Cloud** = OpenRouter (bezahlt pro Token, dafür sehr schnell).

Alle ✅-Apps bestanden Python-`ast`- und JSON-Checks und sind FE↔BE konsistent
(Felder, Port 5000, Endpunkte). Kosten = Summe aller Requests der Aufgabe laut
OpenRouter `usage.cost`.

**Erkenntnisse:**

- **Agentisch trainierte Modelle treffen das Protokoll am besten.** `Ornith-1.0-35B`
  (speziell für agentisches Coding trainiert) lieferte die volle App in **168 s** —
  der **schnellste lokale Volllauf** überhaupt, schneller als qwen3-coder (593 s),
  gemma4:26b (261 s) und qwopus (338 s). Es traf die Action-Blöcke diszipliniert,
  obwohl es ein Reasoning-Modell ist (viel internes „Denken", sauberer finaler
  Output). Allerdings deckte es auch einen **latenten Tool-Bug** auf (siehe unten).
- **Ein neues Modell findet alte Tool-Bugs.** Ornith brach zunächst *sofort leer*
  ab (`data: [DONE]` ohne Inhalt). Ursache war nicht das Modell, sondern dass `mc`
  **zwei aufeinanderfolgende `system`-Messages** schickte (Prompt + Projekt-
  überblick) — Orniths Chat-Template verträgt das nicht. Die anderen Modelle
  tolerierten es stillschweigend. Fix: beide zu **einer** System-Message gebündelt.
- **Cloud schlägt lokal deutlich bei Tempo/Aufwand:** `glm-5.2` und
  `deepseek-v4-pro` liefern die komplette App in **~50 s für 1–2 Cent** — rund
  **12× schneller** als das lokale `qwen3-coder:30b` (≈10 Min), das dafür
  kostenlos und offline ist.
- **Gleiches Modell, lokal vs. Cloud:** `gemma4:26b` liefert beidseitig die volle
  App — lokal in **285–492 s**, via OpenRouter (`google/gemma-4-26b-a4b-it`) in
  **26–189 s** für ~$0.002. Der Tempogewinn ist groß; lokal punktet mit
  Offline-Betrieb und Datenschutz.
- **Verlässlichkeit ist eine Modell-Eigenschaft, nicht „Cloud vs. lokal".** Über je
  5 Läufe war Gemma **beidseits 5/5 vollständig** (Cloud *und* lokal), während
  `Ornith-1.0-35B` lokal nur **~50 %** schaffte (Dateien 0–7, JSON-Fehler, leere
  Antworten). Ein Single-Run-Benchmark täuscht also — der erste makellose
  Ornith-Lauf (168 s/6-6) war das obere Ende, nicht typisch. Manche Modelle treffen
  das Protokoll stur, andere schwanken stark, **egal wo sie laufen**.
- **Die Robustheits-Mechanik greift messbar.** Bei den lokalen Gemma-Läufen wurden
  **3 von 5** vom Tool gerettet: 2× schlug die **Validierung** an (ungültige Datei →
  Modell korrigierte sich → final valide), 1× fing die **Auto-Continuation** eine
  abgeschnittene Antwort ab. Ohne diese Netze wären 3 Läufe unvollständig gewesen,
  mit ihnen waren alle 5 komplett. (Aber: gegen einen *kompletten* Abbruch — JSON-
  Fehler **und** Prosa-„fertig" ohne geschriebene Datei — hilft auch das nicht; das
  zeigten die A3B-Totalausfälle, wo es nichts zu validieren/fortzusetzen gab.)
- **Mehr aktive Parameter ≠ Tempo, MoE ≠ Verlässlichkeit.** Die MoE-Variante
  `qwen3-coder-30B-A3B` (nur 3B aktiv) war auf dem Mini **nicht schneller**
  (248–845 s vs. 593 s beim dichten 30B) und über 5 Läufe nur **2/5 vollständig**.
  Auf 24 GB limitiert die Speicherbandbreite/das Laden der vollen Gewichte, nicht
  die aktiven Parameter — und die Zuverlässigkeit bleibt eine Frage des konkreten
  Modells, nicht der Architektur.

### Nachtrag Dezember 2026: drei lokale Modelle über Splash (M5 Max, 128 GB)

Anderer, neuerer Auftrag als in der Tabelle oben: der Standard-Benchmark aus
`mc_benchmark/runner.py` (Flask + SQLite, HTML-Oberfläche, Port 5020,
`--yes --check`, Schrittlimit 40), geprüft mit `mc_benchmark/abnahme.py`.
Server: Splash 1.9.2 (`splash serve --model-dir … --draft-model … --port 8001`),
`mc.py` ohne Zusatz-Flags — es wählt bei Splash selbst native Tool-Aufrufe und
lässt die `frequency_penalty` weg. Je ein Lauf, Qwen4 zwei:

| Modell | Ausgang | Dauer | Schritte | Requests | Abnahme | Ø Tok/s |
|---|---|---:|---:|---:|---|---:|
| `Muse-Glimmer-1.5-30B-MLX-4bit` | ✅ sauberer `finish` | **62 s** | 20 | 17 | 8/8 · 3/3 | 162 |
| `Inkling-2-Mini-4bit` | ✅ sauberer `finish` | 137 s | 28 | 29 | 8/8 · 3/3 | 218 |
| `Qwen4-35B-A3B-6bit` (Lauf 1) | ⚠️ Schrittlimit, App fertig | 87 s | 40 | 34 | 8/8 · 3/3 | 244 |
| `Qwen4-35B-A3B-6bit` (Lauf 2) | ⚠️ Schrittlimit, App fertig | 132 s | 40 | 41 | 8/8 · 3/3 | 244 |

- **Qwen4** schreibt jedes Mal eine App mit voller Abnahme, prüft danach aber
  weiter und läuft ins Schrittlimit; `--max-steps` höher zu setzen ist
  ungetestet.
- **Inkling** brach vor der Änderung am Antwort-Limit ab (dreimal 4000 Tokens
  an der `index.html`); mit `MC_MAX_TOKENS=8000` lief es in 103 s durch, in der
  Tabelle hob `mc.py` das Limit selbst an.
- Mit dem alten Default (`frequency_penalty: 0.3`, Textmodus) scheiterte Qwen4
  nach 95 s am Schrittlimit ohne lauffähige App — Splash 1.9.2 wendet die
  Penalty streng an, Zeilenumbrüche und Einrückung verschwinden aus dem Code.
- Tok/s ist der Mittelwert aus Splashs eigenem Log. Die Oberflächen wurden
  nicht im Browser geöffnet. Details: `blog.md`, Kapitel 92.

### Langer Belastungstest: 41 Wünsche an dieselbe App (Muse Glimmer, Dezember 2026)

Kein Vergleich, sondern ein Dauertest mit einem Modell: `Muse-Glimmer-1.5-30B-MLX-4bit`
über Splash auf dem M5 Max baute die Personenverwaltung aus dem Benchmark weiter
aus. 41 einfach formulierte Wünsche liefen nacheinander durch `po.py` und `mc.py`,
ohne Internet und ohne Hilfe am Code. Danach folgten drei Runden, in denen das
Modell gemeldete Fehler selbst behob. Es bekam dafür nur Beschreibungen wie von
einem Benutzer.

| | |
|---|---:|
| Läufe (41 Wünsche + 3 Fehlerrunden) | 44 |
| Reine Laufzeit | 15,1 h |
| Schritte | 7.253 |
| Token, fast alles wiederholte Eingabe | 461 Mio. |
| Code der App ohne Tests | rund 51.600 Zeilen |
| Eigene Tests der App | 1.455 |

| Abschnitt | Prüfung | Dauer je Wunsch (Median) | Schritte (Median) |
|---|---|---:|---:|
| Wunsch 1–33 | eigene Tests + Standardprüfung | 8 min | 83 |
| Wunsch 34–41 | zusätzlich `--abnahme` | 44 min | 288 |

Der Unterschied kommt nicht allein von der Abnahme: Die späteren Wünsche waren auch
schwerer und die App größer.

**Erkenntnisse:**

- **Kein Wunsch blieb liegen.** 38 von 41 bestanden die Standardprüfung ohne
  Nachbessern, zwei brauchten eine Runde, einer musste nach dem Schrittlimit
  fortgesetzt werden.
- **Grüne Tests heißen nicht fehlerfrei.** Die unabhängige Abnahme fand bei sechs
  von acht Wünschen noch Fehler, obwohl die eigenen Tests vorher grün waren.
- **Auch die Abnahme übersieht etwas.** In den Diagrammen waren die größten Balken
  oben abgeschnitten, 41, 40 und 39 sahen gleich hoch aus. Über 1.400 Tests und die
  Abnahme fanden das nicht, erst der Blick auf das Bild. Als der Fehler benannt
  war, prüfte die Abnahme ihn mit Pixelzahlen nach.
- **Fehler beheben klappt nach Beschreibung.** Alle 19 Punkte aus den drei
  Fehlerrunden sind behoben und einzeln nachgeprüft, ohne Hinweis auf die Ursache.
- **Ein langer Lauf findet auch Fehler im Werkzeug.** `po.py` verlor einen
  Planschritt, deshalb starteten Abläufe in der App nie. Das lag nicht am Modell.
- **Eigene Messwerte des Modells nachmessen.** Für die Namenssuche bei 50.000
  Personen meldete es 62 s vorher und 0,6 s nachher, die Nachmessung ergab 24,5
  und 0,46 s (die alte Fassung dabei auf der schon umgestellten Datenbank).

Einschränkung: ein Modell, ein Durchgang. Die Wünsche 1–25 und 28 sind nur mit der
Standardprüfung geprüft, dort können noch Fehler stecken. Die ganze Geschichte samt
bekannter Reste steht in `blog.md`, Kapitel 92.

### Was kostet „lokal" wirklich? (Strom)

„Lokal = kostenlos" gilt nur, wenn der Rechner ohnehin läuft. Rechnet man den
**Strom** mit, ergibt sich (Mac mini M4 Pro, **0,33 €/kWh**):

Apple nennt **155 W** max. Dauerleistung; real messen Tester unter Last aber nur
**~65–95 W**. Für LLM-Inferenz (GPU-lastig) ist **~90 W** eine vernünftige Annahme
→ rund **0,00082 ct/s**.

Formel: `Kosten = Leistung(kW) × Dauer(h) × Strompreis(€/kWh)`

| Modell (lokal) | Dauer | Strom @ ~90 W |
|---|---:|---:|
| qwen3-coder:30b | 593 s | ~0,49 ct |
| gemma4:26b-mlx | 261 s | ~0,22 ct |

**Pointe:** Beim selben Modell `gemma4:26b` kostet der lokale Lauf **~0,22 ct
Strom**, der Cloud-Lauf über OpenRouter nur **~0,13 ct** ($0.0014) — und ist dabei
5× schneller. Ein günstiges Cloud-Modell kann das lokale Setup also auch beim
*Preis* schlagen, sobald man Strom einrechnet. Bei teureren Cloud-Modellen
(z. B. `glm-5.2` mit ~1,7 ct) kehrt sich das wieder um — da ist lokal billiger.

> Stromverbrauchs-Quellen siehe unten. Rechnerkauf, Abschreibung und Leerlauf
> sind hier bewusst ausgeklammert — es geht nur um die reine Energie pro Lauf.
- **Coding-Spezialist gewinnt lokal — aber nicht allein:** `qwen3-coder:30b` und
  `gemma4:26b-mlx` ziehen die Multi-File-Aufgabe sauber durch; gemma4 ist dabei
  mit 261 s sogar gut 2× schneller. Die kleineren Gemmas (4b/12b) scheitern.
- **Frisch geladene Modelle erst prüfen:** `qwen3.6:27b/35b-mlx` tauchten zwar in
  der Modellliste auf, lieferten aber serverseitig **HTTP 500** — also (noch)
  nicht lauffähig (Download/MLX-Konvertierung oder fehlende Ollama-Unterstützung).
  Ein Listen-Eintrag heißt nicht automatisch „einsatzbereit".
- **Protokoll-Disziplin schlägt Code-Qualität — und die Lösung ist Aufteilung,
  nicht Nachsicht.** Mehrere Modelle scheiterten *nur* am JSON-Mantel, nicht am
  Code: `gemma3:12b` (doppelter `files`-Key/Escapes), die `fable`-Coder-Finetunes
  (`\\n`/single-quotes) und besonders **`qwopus3.6:27b`, das den besten Code aller
  Modelle lieferte** (Backend + gestyltes Frontend), aber im 1. Versuch an einem
  fehlenden `}` scheiterte — die Antwort war hinter einem einzigen Mega-Block
  abgeschnitten. **Die saubere Behebung** war nicht, den Parser kaputtes JSON
  flicken zu lassen, sondern die Abschneidung selbst zu behandeln:
  **Auto-Continuation** (siehe oben) erkennt abgeschnittene Antworten — per
  `finish_reason` *und* Strukturcheck (fängt auch Proxy-Abbrüche) — und fordert
  automatisch die Fortsetzung an, bis der Block vollständig ist. Damit ist das
  Problem größen- und modellunabhängig gelöst, statt sich auf Modell-Disziplin
  (kleine Blöcke) zu verlassen. Lektion: Bei Text-Protokoll-Agenten ist die
  maximale *Einzel*-Antwort das Risiko — robust wird es erst, wenn das Tool
  abgeschnittene Antworten erkennt und zusammensetzt.
- **Reasoning-Modelle** wie `gpt-oss:20b` brauchen ihren Reasoning-Channel —
  über die OpenAI-`/v1`-Schicht kommt hier nichts an.
- **128k Kontext ist auf 24 GB teuer:** bremst das lokale 30B stark; in der Cloud
  spielt das keine Rolle.

### GPU-Vergleich: dieselbe Aufgabe auf gemieteten NVIDIA-GPUs (vast.ai)

Dieselbe CRUD-Aufgabe, **dasselbe Modell** (`gemma4:26b`, je `--yes
--max-steps 30`), aber quer über die Hardware: gemietete NVIDIA-GPUs auf
vast.ai (frische Instanz, Ollama installiert, Modell gepullt, dann der Lauf)
gegen lokales Apple Silicon (MLX-Build):

| System | Wo | Build | CRUD-Zeit | Dateien | GPU-Preis |
|---|---|---|---:|:---:|---:|
| **RTX 5090** (guter Host) | ☁️ vast.ai | GGUF | **109 s** | 6/6 | ~$0.35/h |
| **Mac mini M4 Pro** (16 GB) | 💻 lokal | MLX | 142 s | 6/6 | – |
| MacBook **M1 Max** (32 GB) | 💻 lokal | MLX | 152 s | 6/6 | – |
| **RTX 4090** | ☁️ vast.ai | GGUF | 169 s | 6/6 | $0.36/h |
| **RTX 3090** | ☁️ vast.ai | GGUF | 240 s | 6/6 | $0.12/h |
| RTX 5090 (anderer Host) | ☁️ vast.ai | GGUF | 314 s | 6/6 | $0.35/h |

> M1 Max: 2 Läufe — der erste scheiterte am JSON-Mantel (2/6, überzählige
> Klammer), der Re-Run lief 6/6. Alle anderen Werte sind Einzelläufe.

**Erkenntnisse:**

- **Das Generationen-Ranking stimmt (5090 > 4090 > 3090) — aber die
  Host-Varianz auf Mietplattformen ist riesig.** Dieselbe RTX 5090 lieferte
  auf einem Host **109 s**, auf einem anderen **314 s** (Faktor ~3!) — geteilte
  Maschinen, unterschiedliche CPU/PCIe-Anbindung, Thermik. Ein
  Single-Run-Benchmark auf Miet-GPUs lügt also doppelt: Modell-Varianz *und*
  Host-Varianz.
- **Apple Silicon mit MLX ist überraschend stark:** der kleine M4 Pro (16 GB)
  schlägt die RTX 4090, die M1 Max liegt gleichauf. Caveat: MLX- vs.
  GGUF-Build desselben Modells — nicht 100 % Äpfel-zu-Äpfel, aber die
  Größenordnung steht. (Die Mac-Werte hier sind schneller als die 285–492 s
  weiter oben, weil ohne serverseitigen 128k-Kontext gemessen — der KV-Cache
  kostet massiv.)
- **vast.ai ist eine Lotterie:** für 4 erfolgreiche Läufe wurden ~10 Instanzen
  gemietet — kaputte GPU-Durchreichung (CDI-Fehler), Container ohne
  erreichbares SSH, ein Host-Absturz mitten im Modell-Download. Robust wurde
  es erst mit **Reliability-Filter** (≥ 0.98) und **SSH-Probe vor Nutzung**;
  defekte Hosts werden verworfen und das nächste Angebot probiert.
  Gesamtkosten aller Experimente inkl. aller Fehlversuche: **~$0.91**.
- **Der Overhead übersteigt die Aufgabe:** Instanz-Boot plus 18-GB-Download
  (je nach Host-Netz 101–575 s) kosten zusammen mehr Zeit als die eigentliche
  Generierung. Für eine Einzelaufgabe lohnt das Mieten nicht — für Serien
  (Benchmarks, Batch-Jobs) schon, weil der Overhead nur einmal anfällt.

### Live-Verifikation: generierte App starten & erweitern

Die von `qwopus3.6` generierte CRUD-App wurde nicht nur statisch geprüft, sondern
**wirklich gestartet**: Flask-Backend (SQLite) hochgefahren, drei Kontakte per API
angelegt, und das React-Frontend im Browser geladen. Ergebnis: funktionsfähige
Oberfläche — Liste aus der DB, Anlegen/**Bearbeiten** (Formular füllt sich,
„Speichern"/„Abbrechen")/Löschen, sauberes CSS.

Anschließend wurde `mc` auf **dieselbe, bestehende App** angesetzt:

> „Füge einen Footer `(c) qwopus 2026` hinzu und eine Unterseite, die die App
> erklärt — ohne zusätzliche Bibliotheken, CRUD beibehalten."

`mc` (qwopus3.6) hat dafür `App.jsx` zuerst **gelesen**, dann gezielt erweitert:
eine Tab-Navigation (Personenverwaltung / „Über diese App") über einen
`useState`-Umschalter (kein react-router), eine Erklärseite und den Footer — und
das Styling in `index.html` ergänzt. Die bestehende CRUD-Funktion blieb intakt.
Das zeigt, dass `mc` nicht nur grüne Wiese kann, sondern **bestehenden Code findet,
liest und chirurgisch erweitert**.

In einer zweiten Iteration wurde das Frontend **refaktoriert**: die Logik in
eigene Komponenten aufgeteilt (`PersonenView.jsx`, `HilfeView.jsx`), echtes
**Hash-Routing** ohne Library eingebaut (`window.location.hash` + `hashchange`),
sodass die Hilfe eine **eigene URL** (`#/hilfe`) hat, und die Hilfeseite zu einer
ausführlichen Schritt-für-Schritt-Anleitung ausgebaut. Auch das live im Browser
verifiziert (beide URLs, korrekte Ansichten, Footer durchgehend). `mc` bewältigt
also auch strukturelle Umbauten, nicht nur additive Ergänzungen.

Für **punktuelle** Änderungen an großen Dateien nutzt `mc` die
[`edit_file`-Aktion](../README.md#aktionen-des-agenten) (gezieltes Ersetzen statt die ganze
Datei neu zu schreiben). In der Praxis bestätigt: Die fehlerhafte DELETE-Route
(404-Fix) und das Einfügen von Datenbank-/API-Abschnitten in die Hilfe liefen
jeweils mit **1× read_file + 1× edit_file** — ohne die komplette Datei zu senden,
was Tokens spart und das Truncation-Risiko vermeidet.
