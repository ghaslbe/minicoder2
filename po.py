"""po.py -- Product-Owner-Miniagent zwischen vibelove und mc.py.

Nimmt einen knappen Nutzer-Wunsch entgegen und wandelt ihn in eine
ausformulierte, kreative Aufgabenbeschreibung fuer mc.py um -- ODER stellt
GENAU EINE Rueckfrage, wenn etwas echt mehrdeutig ist. Anders als mc.py:
keine Datei-/Shell-Aktionen, kein Fence-/JSON-Werkzeugprotokoll -- nur ein
einziger, klar strukturierter ```decision```-JSON-Block pro Antwort.

mc.py bekommt dadurch weiterhin exakt das, wofuer es gebaut ist: eine
praezise, bereits durchdachte Aufgabe -- die Kreativitaet/Ideenarbeit passiert
hier, VOR mc.py, nicht im Coding-Agenten selbst (der soll klein, zuverlaessig
und woertlich bleiben)."""

import io
import json
import os
import re
import time
import urllib.error
import urllib.request

IGNORE_DIRS = {'.git', 'node_modules', '__pycache__', 'dist', '.venv', 'venv'}

# Derselbe Dateiname/dasselbe Format wie mc.py's eigene MC_PLAN/
# _write_plan_file() (mc.py:147/3388) -- so erkennt auch ein normaler,
# nicht von po.py orchestrierter mc.py-Lauf einen offenen Plan ueber
# seine eigene task_hints()-Logik, falls die Kette hier abbricht.
PLAN_FILE_NAME = "mc_plan.md"
PLAN_ITEM_RE = re.compile(r"^- \[( |x)\] (\d+)\.\s*(.+)$", re.MULTILINE)

PO_SYSTEM_PROMPT = """You are a product owner working with a user to turn a short
feature request into a clear, creative, well-specified task for a coding agent
that will implement it afterward. You do NOT write code or files yourself --
you only think about WHAT should be built and WHY, not HOW.

Always reply in German (the user is German-speaking), with a short line of
reasoning first, then exactly ONE ```decision``` fenced JSON block, followed
by ONE more fenced block with the actual text content. Free text goes RAW
into its own fenced block, NEVER as a JSON string value -- long text inside a
JSON string is exactly the kind of escaping mistake small models make (a
stray quote or newline breaks the whole JSON). Two possible shapes:

First check which decisions the wish leaves open: where would two sensible
users want clearly DIFFERENT results (for one person or several with logins,
what happens to existing data, how something is calculated, who may see
what)? Name the most important one in your reasoning line.

If guessing that decision wrong would make a large part of the result useless
or affect existing data, and neither the wish nor the project context answers
it, ask exactly ONE clarifying question with 2-3 suggested answers, the
recommended one first (never for details you could reasonably decide
yourself; the question must be understandable without the suggestions):
```decision
{"type": "question"}
```
```question
<the one specific question, German, plain text>
```
```options
<suggested answers, German, short, ONE per line, no numbering>
```

Otherwise, produce the actual work item(s). Bring real product/design ideas
of your own beyond the bare minimum the user described -- that is your job
here, not just relaying the request verbatim -- but stay within the scope of
what was actually asked for and grounded in the EXISTING PROJECT CONTEXT
below (extend what is there, don't propose rewriting things that already
work). Two shapes here:

If the work is ONE self-contained unit, finalize a single spec:
```decision
{"type": "spec"}
```
```summary
<one short sentence for the user, German, plain text>
```
```assumptions
<what YOU decided for the user although the wish left it open and they might
want it different: up to 5 short German lines about behaviour, scope or data,
not technical details; leave this block out if there is nothing>
```
```instruction
<the full, self-contained, detailed task text for the coding agent, German,
plain text -- precise enough for a coding agent with NO memory of this
conversation that only sees this text as its task>
```
```acceptance
<a numbered list of concrete, checkable acceptance criteria, German, plain
text, ONE criterion per line -- derived ONLY from the instruction above,
never adding new scope. Prefer criteria that can be checked from files,
a build/test run, or an HTTP response (a file/route exists, a build exits
0, an endpoint returns a given status). If a criterion can only really be
judged by actually clicking/using it in a browser, phrase it that way
honestly instead of pretending it is file-checkable -- an automated
reviewer without browser access will mark those as unverified rather than
guessing, that is expected and fine.>
```

If the work naturally splits into several separately-buildable steps (e.g.
distinct features/layers that can each be built and finished on their own,
not just an arbitrary word-count split), produce an ordered plan instead --
each step becomes its OWN later coding-agent run with a FRESH, empty context,
so each step's instruction must be fully self-contained (assume the agent
building step 2 has no memory of step 1's conversation, only of the files
step 1 actually left behind):
```decision
{"type": "plan"}
```
```summary
<one short sentence for the user, German, plain text>
```
```assumptions
<as above>
```
```step-1
<full, self-contained instruction for step 1, German, plain text>
```
```step-2
<full, self-contained instruction for step 2, German, plain text>
```
(as many ```step-N blocks as needed, numbered in build order)

Rules:
- Ask AT MOST one question in the whole conversation before finalizing --
  do not interrogate the user with several rounds of questions.
- The ```decision``` JSON block contains ONLY the "type" field -- nothing
  else goes inside it.
- Prefer a single "spec" for anything reasonably small. Only use "plan" when
  the work genuinely has multiple independent, sequentially-buildable parts
  -- splitting for its own sake creates overhead, not reliability.
- Do not shrink the wish to its cheapest version. Decide what the user will
  expect it to do in daily use and put the work in the layer that needs: things
  that should happen by themselves, survive a restart, be the same on every
  device or be correct for ALL data belong on the server and in the database,
  not only in one browser. Never forbid a layer ("no backend changes") that the
  wish needs; limit scope only to protect things unrelated to it.
- A "spec" decision is INVALID without the ```acceptance``` block -- always
  include it, even for small tasks (a short list is fine)."""

DECISION_RE = re.compile(r"```decision\s*(.*?)```", re.DOTALL)
QUESTION_RE = re.compile(r"```question\s*\n?(.*?)```", re.DOTALL)
OPTIONS_RE = re.compile(r"```options\s*\n?(.*?)```", re.DOTALL)
ASSUMPTIONS_RE = re.compile(r"```assumptions\s*\n?(.*?)```", re.DOTALL)
SUMMARY_RE = re.compile(r"```summary\s*\n?(.*?)```", re.DOTALL)
INSTRUCTION_RE = re.compile(r"```instruction\s*\n?(.*?)```", re.DOTALL)
ACCEPTANCE_RE = re.compile(r"```acceptance\s*\n?(.*?)```", re.DOTALL)
STEP_HEAD_RE = re.compile(r"```step-(\d+)[ \t]*\n?")


def _zeilen(muster, reply, hoechstens):
    """Die Zeilen eines optionalen Blocks, ohne Aufzaehlungszeichen."""
    m = muster.search(reply)
    zeilen = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", z).strip() for z in (m.group(1).splitlines() if m else [])]
    return [z for z in zeilen if z][:hoechstens]


def _parse_steps(reply):
    """[(nummer, text), ...] und ob der letzte Block geschlossen ist. Ein Block
    reicht bis zur naechsten step-Ueberschrift, nicht bis zum naechsten ```:
    fehlte ein schliessender Zaun, verschwand sonst der FOLGENDE Schritt
    lautlos, und ein Codebeispiel im Schritt schnitt seinen Rest ab (beides
    real reproduziert)."""
    koepfe = list(STEP_HEAD_RE.finditer(reply))
    out, zu = [], True
    for i, m in enumerate(koepfe):
        ende = koepfe[i + 1].start() if i + 1 < len(koepfe) else len(reply)
        text = reply[m.end():ende].strip()
        zu = len(re.findall(r"```", text)) % 2 == 1     # innere Bloecke paarig + Schluss
        if zu:
            vor, _, nach = text.rpartition("```")
            text = (vor.rstrip() + "\n" + nach.strip()).strip()
        out.append((int(m.group(1)), text))
    return out, zu


def _konfiguration():
    """~/.mc.json und die mc.json des Projekts, genau wie bei mc.py. Header
    gehen ueber MC_HEADERS weiter: so gelten sie hier und im gestarteten mc.py."""
    try:
        import mc_konf
    except ImportError:
        return {}
    import sys
    konf, meldungen, _ = mc_konf.fuer_programm(mc_konf.global_lesen(), sys.argv[1:])
    for meldung in meldungen:
        print(f"⚠ {meldung}")
    kopf = konf.get("headers")
    if kopf and not os.environ.get("MC_HEADERS"):
        os.environ["MC_HEADERS"] = "\n".join(f"{k}: {v}" for k, v in kopf.items()) if isinstance(kopf, dict) else str(kopf)
    return konf


def _extra_headers():
    """Zusaetzliche HTTP-Header aus MC_HEADERS ('Name: Wert', getrennt durch
    ';' oder Zeilenumbruch) -- dieselbe Env-Var wie mc.py's eigene
    extra_headers(), damit ein Endpoint, der z.B. einen Routing-Header
    braucht, fuer po.py und mc.py gleichermassen funktioniert, ohne den
    Header irgendwo im Code oder in einer Konfigdatei festzuschreiben."""
    out = {}
    raw = os.environ.get("MC_HEADERS", "")
    for part in re.split(r"[;\n]", raw):
        part = part.strip()
        if not part or ":" not in part:
            continue
        name, val = part.split(":", 1)
        name = name.strip()
        if name:
            out[name] = val.strip()
    return out


_PROJEKT = ""       # setzt main(); als Bibliothek (vibelove) zaehlt po.py nicht mit


def _call_llm(messages, base_url, model, api_key, timeout=600, max_tokens=None,
              _token_field="max_tokens", think=True, on_event=None):
    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = {"model": model, "messages": messages, "stream": on_event is not None}
    if max_tokens is not None:
        payload[_token_field] = max_tokens
    if not think:
        # Manche Endpoints haben Reasoning standardmaessig an und koennen bei
        # einer langen PO-/Evaluator-Antwort das komplette Budget beim
        # Nachdenken aufbrauchen, bevor sichtbarer Text entsteht (siehe
        # mc.py --no-think, derselbe Mechanismus hier fuer PO/Evaluator).
        payload["reasoning_effort"] = "none"
        payload["enable_thinking"] = False
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    headers.update(_extra_headers())
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    begonnen = time.monotonic()
    try:
        if on_event:
            on_event({'type': 'phase', 'phase': 'waiting'})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if on_event and 'text/event-stream' in resp.headers.get('Content-Type', ''):
                return _read_stream(resp, on_event)
            obj = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raw = e.read()  # NUR einmal lesbar -- Aufrufer (refine()/evaluate())
                        # erwarten ihrerseits e.read(), deshalb unten bei
                        # Nicht-Treffer ein NEUES HTTPError mit demselben,
                        # wieder lesbarem Body weiterreichen statt e erneut zu werfen.
        body = raw.decode("utf-8", "replace")
        # Manche Reasoning-Modelle (real beobachtet: OpenAI direkt, gpt-5.6.x)
        # lehnen 'max_tokens' komplett ab und verlangen 'max_completion_tokens'
        # -- gleiches Symptom, das mc.py's _chat_once() fuer frequency_penalty
        # schon kennt. Einmaliger automatischer Retry mit dem anderen Feldnamen.
        if (e.code == 400 and _token_field == "max_tokens"
                and "max_completion_tokens" in body):
            return _call_llm(messages, base_url, model, api_key, timeout=timeout,
                             max_tokens=max_tokens, _token_field="max_completion_tokens",
                             think=think, on_event=on_event)
        raise urllib.error.HTTPError(e.url, e.code, e.msg, e.headers, io.BytesIO(raw)) from e
    if _PROJEKT and isinstance(obj.get("usage"), dict):
        try:
            import mc_verbrauch        # optional: Tagesstatistik
            mc_verbrauch.merke(model, _PROJEKT, obj["usage"], time.monotonic() - begonnen)
        except ImportError:
            pass
    return obj["choices"][0]["message"]["content"]


def _read_stream(response, on_event):
    parts, size, reasoning = [], 0, 0
    finish = None
    event_lines = []

    def consume(lines):
        nonlocal size, reasoning, finish
        data = '\n'.join(lines)
        if not data or data == '[DONE]':
            return
        obj = json.loads(data)
        if obj.get('error'):
            raise ValueError('Modell-Stream meldet einen Fehler: ' + str(obj['error'])[:400])
        choices = obj.get('choices') or []
        if not choices:
            return
        choice = choices[0]
        finish = choice.get('finish_reason') or finish
        delta = choice.get('delta') or {}
        thought = delta.get('reasoning_content') or delta.get('reasoning') or ''
        if thought or delta.get('reasoning_details'):
            reasoning += len(thought)
            on_event({'type': 'phase', 'phase': 'reasoning', 'reasoning_chars': reasoning})
        token = delta.get('content') or ''
        if token:
            size += len(token)
            if size > 1000000:
                raise ValueError('PO-Antwort zu gross; Generierung abgebrochen.')
            parts.append(token)
            on_event({'type': 'delta', 'text': token})

    for raw in response:
        line = raw.decode('utf-8', 'replace').rstrip('\r\n')
        if not line:
            if '\n'.join(event_lines) == '[DONE]':
                event_lines = []
                break
            consume(event_lines)
            event_lines = []
        elif line.startswith('data:'):
            event_lines.append(line[5:].lstrip())
    consume(event_lines)
    if finish == 'length':
        raise ValueError('PO-Antwort am Token-Limit abgeschnitten. Teilantwort bleibt sichtbar; Tokenbudget pruefen.')
    if finish not in ('stop', 'end_turn'):
        raise ValueError('PO-Stream ohne vollstaendigen Abschluss beendet. Teilantwort bleibt erhalten.')
    return ''.join(parts)


def refine(user_message, project_context, history, base_url, model, api_key, max_tokens=None, think=True, on_event=None):
    """Fuehrt EINEN Schritt des Produktdialogs aus.
    'history' ist die bisherige [{role, content}, ...]-Liste (ohne
    System-Prompt, wird von vibelove zwischen Aufrufen gehalten).
    Gibt (decision, neue_history) zurueck, decision ist eines von:
      {'type': 'question', 'question': str, 'options': [str, ...], 'raw': str}
      {'type': 'spec', 'summary': str, 'instruction': str, 'raw': str}
      {'type': 'plan', 'summary': str, 'steps': [{'num': int, 'instruction': str}, ...], 'raw': str}
      {'type': 'error', 'error': str, 'raw': str}
    'raw' ist die vollstaendige, unverarbeitete Modell-Antwort (inkl. der
    kurzen Begruendung vor dem ```decision-Block) -- fuers Terminal/die
    Detail-Ansicht, damit man sieht, WARUM der Product Owner entschieden
    hat, was er entschieden hat, nicht nur das Ergebnis."""
    history = history + [{"role": "user", "content": user_message}]
    messages = [{"role": "system",
                 "content": PO_SYSTEM_PROMPT + "\n\nEXISTING PROJECT CONTEXT:\n" + project_context}]
    messages.extend(history)

    try:
        options = {'on_event': on_event} if on_event else {}
        reply = _call_llm(messages, base_url, model, api_key, max_tokens=max_tokens, think=think, **options)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:500]
        return {"type": "error", "error": f"HTTP {e.code} vom Endpoint: {body}",
                "raw": "", "retryable": False}, history
    except Exception as e:
        return {"type": "error", "error": str(e), "raw": "", "retryable": False}, history

    history = history + [{"role": "assistant", "content": reply}]

    m = DECISION_RE.search(reply)
    if not m:
        return {"type": "error", "error": "Keine gueltige Entscheidung erhalten.",
                "raw": reply, "retryable": True}, history
    try:
        decision_type = json.loads(m.group(1)).get("type")
    except json.JSONDecodeError:
        return {"type": "error", "error": "Ungueltiges JSON im decision-Block.",
                "raw": reply, "retryable": True}, history

    if decision_type == "question":
        qm = QUESTION_RE.search(reply)
        if not qm:
            return {"type": "error", "error": "Kein ```question-Block gefunden.",
                    "raw": reply, "retryable": True}, history
        return {"type": "question", "question": qm.group(1).strip(),
                "options": _zeilen(OPTIONS_RE, reply, 4), "raw": reply}, history

    if decision_type == "spec":
        sm = SUMMARY_RE.search(reply)
        im = INSTRUCTION_RE.search(reply)
        am = ACCEPTANCE_RE.search(reply)
        if not sm or not im:
            return {"type": "error", "error": "Kein ```summary-/```instruction-Block gefunden.",
                    "raw": reply, "retryable": True}, history
        if not am or not am.group(1).strip():
            return {"type": "error", "error": "Kein ```acceptance-Block (Akzeptanzkriterien) gefunden.",
                    "raw": reply, "retryable": True}, history
        return {"type": "spec", "summary": sm.group(1).strip(),
                "instruction": im.group(1).strip(),
                "acceptance": am.group(1).strip(),
                "assumptions": _zeilen(ASSUMPTIONS_RE, reply, 6), "raw": reply}, history

    if decision_type == "plan":
        sm = SUMMARY_RE.search(reply)
        step_matches, letzter_zu = _parse_steps(reply)
        if not sm or not step_matches:
            return {"type": "error", "error": "Kein ```summary-/```step-N-Block gefunden.",
                    "raw": reply, "retryable": True}, history
        # Manche Modelle emittieren einen leeren step-N-Block und direkt
        # danach denselben step-N nochmal mit echtem Inhalt (Selbstkorrektur
        # mitten in der Antwort) -- bei doppelter Nummer gewinnt der LETZTE
        # nicht-leere Treffer, nicht einfach "erster Treffer gewinnt".
        by_num = {}
        for n, text in step_matches:
            if text or n not in by_num:
                by_num[n] = text
        steps = [{"num": n, "instruction": by_num[n]} for n in sorted(by_num)]
        leer = [s["num"] for s in steps if not s["instruction"]]
        if leer:
            return {"type": "error", "error": f"Leere(r) Schritt-Block(e) im Plan: {leer}.",
                    "raw": reply, "retryable": True}, history
        if [s["num"] for s in steps] != list(range(1, len(steps) + 1)) or not letzter_zu:
            return {"type": "error", "error": "Plan unvollstaendig: Schritte "
                    f"{[s['num'] for s in steps]}"
                    + ("" if letzter_zu else ", der letzte Block ist nicht mit ``` geschlossen")
                    + ". Sende den ganzen Plan erneut, lueckenlos ab step-1.",
                    "raw": reply, "retryable": True}, history
        return {"type": "plan", "summary": sm.group(1).strip(), "steps": steps,
                "assumptions": _zeilen(ASSUMPTIONS_RE, reply[:STEP_HEAD_RE.search(reply).start()], 6),
                "raw": reply}, history

    return {"type": "error", "error": "Unbekannter Entscheidungstyp.",
            "raw": reply, "retryable": True}, history


def refine_retrying(user_message, project_context, history, base_url, model, api_key, attempts=3, max_tokens=None, think=True, on_event=None):
    """Wie refine(), aber wiederholt automatisch bei RETRYABLE Fehlern
    (kaputtes Protokoll-Format -- bei einem kleinen Modell mit mehrteiliger
    strukturierter Ausgabe ein erwartbarer gelegentlicher Aussetzer, kein
    systematisches Problem). Echte HTTP-/Netzwerkfehler werden NICHT
    wiederholt (retryable=False) -- die aendern sich durch reines Neu-
    Versuchen typischerweise nicht und sollen nicht mehrfach denselben
    vermutlich falsch konfigurierten Endpunkt treffen."""
    last = None
    for attempt in range(attempts):
        options = {'on_event': on_event} if on_event else {}
        if on_event:
            on_event({'type': 'attempt', 'attempt': attempt + 1})
        decision, new_history = refine(user_message, project_context, history,
                                        base_url, model, api_key, max_tokens=max_tokens, think=think, **options)
        if decision["type"] != "error" or not decision.get("retryable"):
            return decision, new_history
        last = (decision, new_history)
    return last


EVALUATOR_SYSTEM_PROMPT = """You are a strict but fair QA reviewer checking a just-built
result against a FIXED list of acceptance criteria. You do NOT invent new
requirements beyond what is listed -- judging on anything not in the
criteria list is out of scope and must not affect your verdict.

You see the project's current files/notes and the tail of the coding
agent's own build/test output (e.g. curl tests it ran, build commands it
executed). You have NO way to click, run, or visually inspect anything
yourself.

For EACH criterion, decide exactly one of:
- PASS: clearly satisfied based on what you can see (a file/route exists,
  a build/test in the output succeeded, an endpoint returned the expected
  status).
- FAIL: clearly NOT satisfied based on concrete evidence you can see
  (missing file, a failing build/test, wrong status code, code that
  obviously cannot do what the criterion asks).
- UNVERIFIED: you cannot tell from files/logs alone, AND NOTHING in the
  output suggests it was even attempted or that it is broken -- e.g. a
  criterion that genuinely needs actual clicking/playing in a browser, and
  the coding agent never tried any automated check for it. Do NOT guess
  PASS or FAIL for these -- an honest UNVERIFIED is far better than a
  guess.

IMPORTANT distinction: UNVERIFIED is for things nobody could check with
the tools available -- it is NOT a safe fallback for something the coding
agent itself tried to test and failed at. If the output shows a test
script, harness, or verification attempt for a criterion that crashed,
errored out, or stopped partway through, that is real (if partial)
evidence of a problem -- treat it as FAIL for that criterion (name the
crashed/incomplete test as your evidence), not as UNVERIFIED. Reserve
UNVERIFIED strictly for criteria with NO verification attempt visible at
all in the output.

Always reply in German, with a short line of reasoning first, then exactly
these fenced blocks:
```decision
{"status": "PASS"}
```
(status is "PASS" only if EVERY criterion is PASS or UNVERIFIED -- ANY
single FAIL makes the overall status "FAIL". UNVERIFIED criteria never by
themselves cause FAIL.)
```criteria
<one line per criterion, format "<Nummer>. [PASS|FAIL|UNVERIFIED] <kurze
Begruendung/Evidenz>", German, plain text>
```
```feedback
<ONLY meaningful if status is FAIL: concrete, actionable instructions for
the coding agent describing exactly what to fix, referencing the failing
criteria by number. Leave this block EMPTY (just the fence, no text) if
status is PASS.>
```"""

EVAL_CRITERIA_RE = re.compile(r"```criteria\s*\n?(.*?)```", re.DOTALL)
EVAL_FEEDBACK_RE = re.compile(r"```feedback\s*\n?(.*?)```", re.DOTALL)


def evaluate(acceptance, project_context, build_output, base_url, model, api_key, max_tokens=None, think=True):
    """Prueft ein fertig gebautes Ergebnis gegen die vom Product Owner
    festgelegten Akzeptanzkriterien -- unabhaengig von mc.py's eigener
    Check-Nachfrage, die nur generisch fragt "hast du wirklich getestet",
    nicht anhand konkreter, vorher fixierter Kriterien. Bekommt NUR die
    Kriterien + einen Projekt-Snapshot + den Build-Output, erfindet keine
    eigenen Anforderungen (derselbe Scope-Schutz wie beim PO: nur pruefen,
    nicht neu spezifizieren -- s. EVALUATOR_SYSTEM_PROMPT).

    Gibt ein Dict zurueck:
      {'status': 'PASS'|'FAIL', 'criteria': str, 'feedback': str, 'raw': str}
      oder bei einem Protokoll-/Netzwerkfehler:
      {'status': 'error', 'error': str, 'raw': str}
    Absichtlich OHNE automatisches Retry (anders als refine_retrying) --
    der Aufrufer (vibelove) steckt bereits in einer eigenen Iterations-
    schleife; ein Evaluator-Fehler soll dort als "nicht pruefbar" behandelt
    werden, nicht den Build-Fortschritt blockieren."""
    messages = [
        {"role": "system", "content": EVALUATOR_SYSTEM_PROMPT},
        {"role": "user", "content":
            "ACCEPTANCE CRITERIA:\n" + acceptance
            + "\n\nPROJECT STATE:\n" + project_context
            + "\n\nBUILD/TEST OUTPUT (tail):\n" + build_output[-6000:]}
    ]
    try:
        reply = _call_llm(messages, base_url, model, api_key, max_tokens=max_tokens, think=think)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:500]
        return {"status": "error", "error": f"HTTP {e.code} vom Endpoint: {body}", "raw": ""}
    except Exception as e:
        return {"status": "error", "error": str(e), "raw": ""}

    dm = DECISION_RE.search(reply)
    cm = EVAL_CRITERIA_RE.search(reply)
    if not dm or not cm:
        return {"status": "error",
                "error": "Kein ```decision-/```criteria-Block gefunden.", "raw": reply}
    try:
        status = json.loads(dm.group(1)).get("status")
    except json.JSONDecodeError:
        return {"status": "error", "error": "Ungueltiges JSON im decision-Block.", "raw": reply}
    if status not in ("PASS", "FAIL"):
        return {"status": "error", "error": f"Unbekannter Status '{status}'.", "raw": reply}
    fm = EVAL_FEEDBACK_RE.search(reply)
    feedback = fm.group(1).strip() if fm else ""
    if status == "FAIL" and not feedback:
        return {"status": "error", "error": "FAIL-Status ohne feedback-Block.", "raw": reply}
    return {"status": status, "criteria": cm.group(1).strip(),
            "feedback": feedback, "raw": reply}


NOTES_MAX_CHARS = 8000


def _notes_excerpt(text, limit=NOTES_MAX_CHARS):
    """Notizen ganz; sind sie zu lang, Anfang UND Ende (Neues steht unten)."""
    if len(text) <= limit:
        return text
    return text[:limit * 5 // 8] + "\n[... gekuerzt ...]\n" + text[-(limit * 3 // 8):]


def gather_project_context(project_dir, max_files=200):
    """Kurzer Kontext-Text ueber ein Projektverzeichnis fuer refine() --
    damit Vorschaege am Bestehenden ansetzen statt generisch/losgeloest zu
    sein (dieselbe Absicht wie mc.py's eigene task_hints()). Genutzt sowohl
    von vibelove (ueber die aktive Projekt-Instanz) als auch von der
    eigenstaendigen Kommandozeile weiter unten."""
    parts = [f"Projektverzeichnis: {os.path.basename(os.path.abspath(project_dir))} "
             "(Arbeitsverzeichnis des Coding-Agenten -- Pfade in Auftraegen immer "
             "relativ dazu nennen)"]
    notes_path = os.path.join(project_dir, 'MC-NOTIZEN.md')
    if os.path.isfile(notes_path):
        try:
            with open(notes_path, 'r', encoding='utf-8', errors='replace') as f:
                parts.append("Projekt-Notizen:\n" + _notes_excerpt(f.read()))
        except OSError:
            pass
    files = []
    for dirpath, dirnames, filenames in os.walk(project_dir):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS and not d.startswith('.')]
        for fn in filenames:
            files.append(os.path.relpath(os.path.join(dirpath, fn), project_dir).replace(os.sep, '/'))
    if files:
        files.sort()
        parts.append("Vorhandene Dateien:\n" + "\n".join(files[:max_files]))
    else:
        parts.append("Das Projekt ist noch leer (Neubau).")
    return "\n\n".join(parts)


def write_plan_file(steps, project_dir):
    """Schreibt den Plan im GLEICHEN Format wie mc.py's eigene
    _write_plan_file() (mc.py:3388): '- [ ] N. <text>'. Absichtlich
    dieselbe Konvention, nicht nur Namensgleichheit -- ein einzelner
    mc.py-Lauf ausserhalb dieser Kette erkennt einen offenen Plan ueber
    dieselbe task_hints()-Logik."""
    path = os.path.join(project_dir, PLAN_FILE_NAME)
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("# Aenderungsplan (po.py)\n\n" + "\n".join(
                f"- [ ] {s['num']}. {s['instruction'].splitlines()[0][:200]}"
                for s in steps) + "\n")
        return path
    except OSError:
        return None


def read_plan_status(project_dir):
    """Liest den aktuellen Abhak-Status aus mc_plan.md. Gibt eine Liste von
    {'num': int, 'text': str, 'done': bool} zurueck (leer, falls keine
    Plan-Datei existiert)."""
    path = os.path.join(project_dir, PLAN_FILE_NAME)
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
    except OSError:
        return []
    return [{"num": int(num), "text": text.strip(), "done": mark == "x"}
            for mark, num, text in PLAN_ITEM_RE.findall(content)]


def mark_step_done(project_dir, step_num):
    """Hakt Schritt step_num in mc_plan.md ab -- als Sicherheitsnetz, falls
    der einzelne mc.py-Lauf fuer diesen Schritt es selbst vergessen hat
    (er wird explizit dazu angewiesen, aber small models vergessen Dinge)."""
    path = os.path.join(project_dir, PLAN_FILE_NAME)
    if not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        content = re.sub(rf"^- \[ \] {step_num}\.", f"- [x] {step_num}.", content,
                          count=1, flags=re.MULTILINE)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
    except OSError:
        pass


def ensure_clean_worktree(project_dir):
    """Committet liegen gebliebene Aenderungen VOR dem naechsten Schritt --
    dieselbe Logik wie vibelove's stelle_sauberen_arbeitsbaum_sicher()
    (vibelove/server.py:157): mc.py's eigene Git-Absicherung verlangt einen
    SAUBEREN Arbeitsbaum bei JEDEM Lauf, sonst bleibt GIT_ROLLBACK fuer den
    GESAMTEN Lauf deaktiviert -- bei einer Kette aus mehreren Schritten
    wuerde ein einziger dreckiger Zwischenstand sonst JEDEN nachfolgenden
    Schritt committlos machen. Ohne eigenes Git-Repo passiert nichts."""
    import subprocess
    if not os.path.isdir(os.path.join(project_dir, '.git')):
        return
    try:
        status = subprocess.run(['git', 'status', '--porcelain'], cwd=project_dir,
                                 capture_output=True, text=True, timeout=10)
        if not status.stdout.strip():
            return
        subprocess.run(['git', 'add', '-A'], cwd=project_dir, capture_output=True, timeout=15)
        subprocess.run(['git', 'commit', '-m', 'po.py: Zwischenstand (vor naechstem Schritt gesichert)'],
                        cwd=project_dir, capture_output=True, text=True, timeout=15)
    except Exception:
        pass


def _frage_nutzer(decision):
    """Stellt die eine Rueckfrage. Liefert die Antwort fuer den Product Owner
    oder None, wenn der Nutzer abbricht. Enter ueberlaesst ihm die Entscheidung."""
    wahl = decision.get("options") or []
    print(f"\n🧭 Product Owner: {decision['question']}")
    for nr, w in enumerate(wahl, 1):
        print(f"  {nr}) {w}")
    print("(" + ("Nummer oder eigene Antwort" if wahl else "Antwort") + " · Enter = entscheide du · q = abbrechen)")
    try:
        antwort = input("> ").strip()
    except EOFError:
        antwort = ""
    if antwort.lower() in ("q", "abbrechen"):
        return None
    if antwort.isdigit() and 1 <= int(antwort) <= len(wahl):
        antwort = wahl[int(antwort) - 1]
    return antwort or SELBST_ENTSCHEIDEN


SELBST_ENTSCHEIDEN = "Entscheide du, was am sinnvollsten ist, und nenne es unter den Annahmen. Keine weitere Frage."


def _zeige_annahmen(decision):
    if decision.get("assumptions"):
        print("Das nehme ich an (als Text eingeben, was anders sein soll):")
        for a in decision["assumptions"]:
            print(f"  • {a}")
        print()


def _run_mc(instruction, args, extra_mc_flags=(), umgebung=None):
    """Startet mc.py als Subprozess mit EINER Aufgabe -- gemeinsame Logik
    fuer den Einzel-Auftrag-Pfad (spec) und JEDEN Schritt der Ketten-
    Ausfuehrung (plan). Gibt den Returncode zurueck.

    Sichert VORHER einen sauberen Arbeitsbaum (ensure_clean_worktree):
    mc.py's eigene Git-Absicherung braucht einen sauberen Baum beim
    Start, sonst ist sie fuer den GESAMTEN Lauf stillschweigend
    deaktiviert -- egal ob dies der einzige Aufruf (spec) oder einer
    von mehreren (plan) ist."""
    ensure_clean_worktree(args.dir)
    import subprocess
    import sys
    mc_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mc.py")
    cmd = [sys.executable, mc_path, "--dir", args.dir,
           "--base-url", args.base_url, "--model", args.model]
    if args.check:
        cmd.append("--check")
    if getattr(args, "net", None) is not None:      # sonst gilt mc.py's eigene Einstellung
        cmd.append("--net" if args.net else "--no-net")
    for flag in extra_mc_flags:
        cmd.append(flag)
    if args.yes:
        cmd.append("--yes")
    cmd.append(instruction)
    env = {**os.environ, **(umgebung or {})}
    if args.api_key:
        env["MC_API_KEY"] = args.api_key
    return subprocess.run(cmd, env=env).returncode


ABNAHME_DATEI = "mc_abnahme.json"
ABNAHME_RUNDEN = 2      # so oft wird nach Befunden hoechstens nachgebessert
ABNAHME_AUFTRAG = """Du bist die unabhaengige Abnahme fuer ein fertig gebautes Projekt. Du hast es NICHT gebaut und glaubst nichts, was in Notizen, Tests oder Kommentaren steht: Du probierst es aus. Dies ist eine Kopie, du darfst Daten darin beliebig veraendern. Den Quellcode aenderst und reparierst du NICHT.

Das hat sich der Nutzer gewuenscht (woertlich, neuester Wunsch zuletzt):
{wunsch}

So gehst du vor:
1. Schreib zuerst auf, was der Nutzer nach diesem Wunsch im Alltag erwartet: jede Aussage des Wunsches einzeln, dazu was sich von selbst versteht. Lies dafuer den Wunsch, nicht den Code.
2. Lies nur so viel Code, wie du zum Starten und Bedienen brauchst. Starte die Anwendung auf Port {port}; auf dem ueblichen Port kann das Original laufen, den benutzt du nie. Ist der Port fest eingetragen, starte sie ueber einen kleinen Aufruf von aussen, statt den Code zu aendern.
3. Pruefe JEDE Erwartung durch echtes Benutzen, moeglichst auf dem Weg des Nutzers (Weboberflaeche: browser_check mit "steps"; Kommandozeile: aufrufen; Schnittstelle: anfragen). Leg dir das richtige Ergebnis VORHER selbst fest und vergleiche dann.
4. Was ohne Zutun passieren soll, darfst du nicht von Hand anstossen. Schaffe den Ausloeser oder den Zeitpunkt (zum Beispiel ueber die Daten der Kopie) und sieh nach, ob es wirklich geschieht, auch nach einem Neustart.
5. Versuche es kaputtzumachen: leere, riesige, negative, unsinnige und widerspruechliche Eingaben, doppelte und abgebrochene Vorgaenge. Pruefe nach jedem Versuch, ob der Rest der Anwendung noch funktioniert.
6. Die vorhandenen Tests laufen zu lassen ist KEINE Pruefung in diesem Sinn.

Melde nur, was du selbst beobachtet hast und wiederholen kannst. Kein Befund sind Geschmacksfragen, fehlende Extras, die niemand verlangt hat, und dein eigener Bedienfehler; pruefe das zuerst. Nichts zu finden ist ein gutes Ergebnis.
{vorher}
Schreib das Ergebnis in die Datei {datei} (gueltiges JSON) und beende dann mit finish:
{{"geprueft": ["<Erwartung>: <was du getan hast> -> <was herauskam>"], "befunde": [{{"titel": "<ein Satz>", "schritte": "<so laesst es sich wiederholen>", "erwartet": "<...>", "beobachtet": "<...>", "schwere": "schwer|mittel|gering"}}]}}
schwer = Gewuenschtes fehlt oder ist falsch, Daten gehen verloren, oder die Anwendung ist danach gestoert. mittel = geht nur auf Umwegen oder verwirrt. gering = Kleinigkeit."""


def _freier_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _befund_text(b):
    return (f"- [{b['schwere']}] {b['titel']}\n  Schritte: {b['schritte']}\n"
            f"  Erwartet: {b['erwartet']}\n  Beobachtet: {b['beobachtet']}")


def _lies_abnahme(pfad):
    """(geprueft, befunde) oder None, wenn kein brauchbarer Bericht vorliegt.
    Ohne eine einzige beschriebene Pruefung ist auch 'keine Befunde' keiner."""
    try:
        with open(pfad, encoding="utf-8") as f:
            daten = json.load(f)
        geprueft = [str(g) for g in daten["geprueft"] if str(g).strip()]
        befunde = [{k: str(b.get(k) or "-") for k in ("titel", "schritte", "erwartet", "beobachtet", "schwere")}
                   for b in daten["befunde"]]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return (geprueft, befunde) if geprueft else None


def abnahme(wunsch, args, vorher=()):
    """EINE unabhaengige Abnahme: frischer mc.py-Lauf auf einer KOPIE des
    Projekts, der nur den Wunsch kennt. Anders als evaluate() (liest Dateien
    und Bau-Protokoll) benutzt er die Anwendung. Real beobachtet: ueber 1000
    gruene Tests des Erbauers, und trotzdem fehlte die Haelfte des Gewuenschten."""
    import shutil
    import tempfile
    basis = tempfile.mkdtemp(prefix="mc-abnahme-")
    kopie = os.path.join(basis, os.path.basename(os.path.abspath(args.dir)))
    try:
        shutil.copytree(args.dir, kopie, symlinks=True,
                        ignore=shutil.ignore_patterns(".git", ".mc-runtime", "__pycache__",
                                                      PLAN_FILE_NAME, ABNAHME_DATEI))
        hinweis = ""
        if vorher:
            hinweis = ("\nEine fruehere Abnahme meldete dies, danach wurde nachgebessert. Pruefe jeden "
                       "Punkt erneut und achte darauf, ob dabei etwas anderes kaputtging:\n"
                       + "\n".join(map(_befund_text, vorher)) + "\n")
        auftrag = ABNAHME_AUFTRAG.format(wunsch=wunsch, port=_freier_port(), datei=ABNAHME_DATEI, vorher=hinweis)
        import argparse
        # Die Abnahme urteilt allein: Rueckfragen waeren hier fehl am Platz.
        _run_mc(auftrag, argparse.Namespace(**dict(vars(args), dir=kopie, check=False)), umgebung={"MC_ASK_TIMEOUT": "0"})
        return _lies_abnahme(os.path.join(kopie, ABNAHME_DATEI))
    finally:
        shutil.rmtree(basis, ignore_errors=True)


def abnahme_schleife(wunsch, args, runden=ABNAHME_RUNDEN):
    """Abnahme, Befunde an einen frischen Bau-Lauf geben, erneut abnehmen.
    True = nichts Ernstes offen, False = Befunde offen, None = kein Bericht."""
    befunde = ()
    for runde in range(runden + 1):
        print(f"\n=== Unabhaengige Abnahme{f' (nach Nachbesserung {runde})' if runde else ''} ===", flush=True)
        ergebnis = abnahme(wunsch, args, befunde)
        if ergebnis is None:
            print("⚠ Die Abnahme hat keinen brauchbaren Bericht geliefert -- das Ergebnis ist "
                  "NICHT unabhaengig geprueft.", flush=True)
            return None
        geprueft, alle = ergebnis
        befunde = [b for b in alle if b["schwere"].strip().lower() != "gering"]
        print(f"\n--- Abnahme: {len(geprueft)} Punkte geprueft, {len(alle)} Befund(e) ---", flush=True)
        for g in geprueft:
            print(f"  · {g}")
        for b in alle:
            print(_befund_text(b))
        print("---------------------", flush=True)
        if not befunde:
            return True
        if runde == runden:
            break
        _run_mc("Eine unabhaengige Abnahme hat die fertige Anwendung benutzt und meldet Probleme. "
                "Stell jedes zuerst selbst nach. Behebe die Ursache (nicht nur das Beispiel), ohne "
                "Funktionen zu entfernen oder Tests abzuschwaechen, und halte es mit einem Test fest. "
                "Ist ein Befund falsch, lass den Code und begruende es im finish.\n\n"
                f"Urspruenglicher Wunsch:\n{wunsch}\n\nBefunde:\n" + "\n".join(map(_befund_text, befunde)), args)
    print(f"⚠ Nach {runden} Nachbesserung(en) sind noch {len(befunde)} Befund(e) offen.", flush=True)
    return False


def run_plan_chained(steps, args):
    """Fuehrt einen mehrteiligen Plan aus: JEDER Schritt bekommt einen
    EIGENEN, frischen mc.py-Lauf (kein gemeinsamer, wachsender Kontext ueber
    mehrere Schritte hinweg -- genau das Problem, das lange Einzel-Laeufe
    dieser Session wiederholt zeigten: Details aus der Mitte einer langen
    Aufgabe gingen verloren). Der Plan wird als mc_plan.md abgelegt (gleiches
    Format wie mc.py's eigene _write_plan_file), damit auch ein einzelner,
    nicht ueber diese Kette laufender mc.py-Aufruf einen offenen Plan ueber
    seine eigene task_hints()-Logik erkennt.

    Nach JEDEM Schritt wird angehalten und das Ergebnis gezeigt, bevor es
    weitergeht (--yes-all-steps ueberspringt das) -- Kapitel 57: ein
    automatischer Verifikations-/Fortschritts-Schritt darf nicht selbst
    entscheiden, er soll nur informieren.

    Ausnahme: ein ABGEBROCHENER Lauf (Returncode ungleich 0, Punkt offen)
    bekommt einen zweiten, frischen Lauf auf dem vorhandenen Stand. Bricht
    auch der ab, endet die Kette mit --yes-all-steps, statt weitere Schritte
    auf eine fehlende Grundlage zu bauen (real beobachtet: Backend-Schritt
    abgebrochen, Oberflaeche trotzdem gebaut, 37 Tests rot).
    Gibt True zurueck, wenn kein Schritt abgebrochen blieb, None, wenn der
    Nutzer die Kette angehalten hat."""
    plan_path = write_plan_file(steps, args.dir)
    if plan_path:
        print(f"Plan gespeichert: {plan_path}", flush=True)

    for step in steps:
        status = read_plan_status(args.dir)
        entry = next((s for s in status if s["num"] == step["num"]), None)
        if entry and entry["done"]:
            print(f"\n=== Schritt {step['num']}/{len(steps)}: bereits erledigt, ueberspringe ===", flush=True)
            continue

        print(f"\n=== Schritt {step['num']} von {len(steps)} ===", flush=True)
        print(step["instruction"][:300] + ("..." if len(step["instruction"]) > 300 else ""), flush=True)

        per_step_instruction = (
            f"Dies ist SCHRITT {step['num']} eines mehrteiligen Plans "
            f"(gespeichert in {PLAN_FILE_NAME}). Setze GENAU diesen einen "
            f"Schritt um, sonst NICHTS -- auch wenn in {PLAN_FILE_NAME} "
            f"noch weitere offene Punkte stehen, die sind fuer SPAETERE, "
            f"eigene Laeufe. Hake am Ende NUR Punkt {step['num']} in "
            f"{PLAN_FILE_NAME} ab ('- [ ]' -> '- [x]').\n\n"
            f"Schritt {step['num']}: {step['instruction']}"
        )

        if args.no_run:
            print("(--no-run aktiv, mc.py wird fuer diesen Schritt nicht gestartet.)", flush=True)
            continue

        rc = _run_mc(per_step_instruction, args)

        status = read_plan_status(args.dir)
        entry = next((s for s in status if s["num"] == step["num"]), None)
        checked = bool(entry and entry["done"])
        if rc not in (0, 130, 143) and not checked:        # 130/143: vom Menschen beendet
            print(f"⚠ Schritt {step['num']}: Lauf abgebrochen (returncode {rc}) -- "
                  "zweiter Versuch auf dem vorhandenen Stand.", flush=True)
            rc = _run_mc("Ein frueherer Lauf fuer diesen Schritt ist mittendrin "
                         "abgebrochen; angefangene Aenderungen koennen schon im Projekt "
                         "stehen. Stelle zuerst fest, was davon da ist und funktioniert, "
                         "und bring den Schritt dann zu Ende.\n\n" + per_step_instruction, args)
            entry = next((s for s in read_plan_status(args.dir) if s["num"] == step["num"]), None)
            checked = bool(entry and entry["done"])
        abgebrochen = rc != 0 and not checked
        if not checked:
            print(f"⚠ Schritt {step['num']}: mc.py hat den Punkt in {PLAN_FILE_NAME} "
                  f"NICHT selbst abgehakt (returncode {rc}) -- unklar, ob er wirklich "
                  f"fertig ist. Bitte pruefen.", flush=True)

        if step is steps[-1]:
            return not abgebrochen
        if getattr(args, "yes_all_steps", False):
            if abgebrochen:
                print(f"Kette angehalten: Schritt {step['num']} ist nicht fertig, die "
                      f"folgenden bauen darauf auf. Offene Punkte: {PLAN_FILE_NAME}.", flush=True)
                return False
            continue
        try:
            fb = input("Weiter zum naechsten Schritt? [Enter]=ja · n=abbrechen> ").strip()
        except EOFError:
            fb = ""
        if fb.lower() in ("n", "nein", "no", "q", "abbrechen"):
            print("Kette angehalten. Restliche Schritte bleiben offen in "
                  f"{PLAN_FILE_NAME} und koennen spaeter fortgesetzt werden.", flush=True)
            return None
    return True


def _main():
    import argparse

    ap = argparse.ArgumentParser(
        description="po.py -- Produktdialog vor mc.py: verwandelt einen knappen "
                     "Wunsch in eine ausformulierte Aufgabe (oder einen mehrteiligen "
                     "Plan), stellt bei Bedarf EINE Rueckfrage, und stoesst danach "
                     "mc.py mit der fertigen Aufgabe an -- bei einem Plan als Kette "
                     "einzelner, frischer mc.py-Laeufe, einer je Schritt.")
    ap.add_argument("wunsch", nargs="*", help="Erster Wunsch (ohne Angabe: interaktive Nachfrage)")
    ap.add_argument("--dir", default=".", help="Projektverzeichnis (Kontext + wird an mc.py weitergereicht)")
    konf = _konfiguration()
    ap.add_argument("--base-url", default=os.environ.get("MC_BASE_URL") or konf.get("base_url") or "http://localhost:1234/v1")
    ap.add_argument("--model", default=os.environ.get("MC_MODEL") or konf.get("model") or "gemma-4-26b-a4b-it@mxfp4")
    ap.add_argument("--api-key", default=os.environ.get("MC_API_KEY") or konf.get("api_key") or "")
    ap.add_argument("--no-run", action="store_true",
                     help="mc.py NICHT automatisch starten -- nur die fertige Aufgabe/den Plan ausgeben")
    ap.add_argument("--check", action="store_true", help="an mc.py durchgereicht (--check)")
    ap.add_argument("--plan", action="store_true", help="an mc.py durchgereicht (--plan, nur bei Einzel-Auftraegen)")
    ap.add_argument("--net", action=argparse.BooleanOptionalAction, default=None,
                     help="an mc.py durchgereicht (--no-net sperrt das Internet fuer Kommandos)")
    ap.add_argument("--yes", action="store_true", help="an mc.py durchgereicht (--yes)")
    ap.add_argument("--yes-all-steps", action="store_true",
                     help="bei einem mehrteiligen Plan NICHT nach jedem Schritt anhalten")
    ap.add_argument("--abnahme", action="store_true",
                     help="danach unabhaengig abnehmen: ein frischer Lauf benutzt eine Kopie der fertigen "
                          "Anwendung; Befunde gehen zurueck an einen Bau-Lauf (hoechstens "
                          f"{ABNAHME_RUNDEN} Runden)")
    ap.add_argument("--nur-abnahme", action="store_true",
                     help="nichts bauen: das vorhandene Projekt gegen den angegebenen Wunsch abnehmen und berichten")
    args = ap.parse_args()
    global _PROJEKT
    _PROJEKT = os.path.abspath(args.dir)

    if args.nur_abnahme:
        if not args.wunsch:
            ap.error("--nur-abnahme braucht den Wunsch, gegen den geprueft wird")
        if not abnahme_schleife(" ".join(args.wunsch), args, runden=0):
            raise SystemExit(2)
        return

    context = gather_project_context(args.dir)
    history = []

    nachricht = " ".join(args.wunsch).strip()
    if not nachricht:
        try:
            nachricht = input("Was soll gebaut/geaendert werden? ").strip()
        except EOFError:
            nachricht = ""
    if not nachricht:
        print("Kein Wunsch erhalten.")
        return

    gesagt = []         # alles, was der Nutzer woertlich wollte -- Massstab der Abnahme
    fragen, stumm = 0, False
    while True:
        if not stumm:
            gesagt.append(nachricht)
        stumm = False
        decision, history = refine_retrying(nachricht, context, history,
                                             args.base_url, args.model, args.api_key)
        if decision["type"] == "error":
            print(f"Fehler: {decision['error']}")
            if decision.get("raw"):
                print("--- letzte Modell-Antwort (zur Diagnose) ---")
                print(decision["raw"])
            return
        if decision["type"] == "question":
            fragen += 1
            nachricht = _frage_nutzer(decision) if fragen == 1 else SELBST_ENTSCHEIDEN
            if nachricht is None:
                print("Abgebrochen.")
                return
            if nachricht != SELBST_ENTSCHEIDEN:       # sonst ist die Antwort fuer die Abnahme unverstaendlich
                gesagt.append(f"Rueckfrage: {decision['question']}\nAntwort: {nachricht}")
            stumm = True
            continue

        if decision["type"] == "plan":
            print(f"\n🧭 Product Owner: {decision['summary']}\n")
            _zeige_annahmen(decision)
            print(f"--- Plan ({len(decision['steps'])} Schritte) ---")
            for s in decision["steps"]:
                erste_zeile = s["instruction"].splitlines()[0] if s["instruction"] else "(leer)"
                print(f"  {s['num']}. {erste_zeile}")
            print("---------------------")
            try:
                fb = input("Plan ok? [Enter]=Kette starten · Text=Aenderungswunsch · n=abbrechen> ").strip()
            except EOFError:
                fb = ""
            if fb.lower() in ("n", "nein", "no", "q", "abbrechen"):
                print("Abgebrochen.")
                return
            if fb:
                nachricht = fb
                continue
            if args.no_run:
                run_plan_chained(decision["steps"], args)
                return
            fertig = run_plan_chained(decision["steps"], args)
            if fertig is False:
                raise SystemExit(1)
            if fertig and args.abnahme and not abnahme_schleife("\n".join(gesagt), args):
                raise SystemExit(2)
            return

        # decision["type"] == "spec"
        print(f"\n🧭 Product Owner: {decision['summary']}\n")
        _zeige_annahmen(decision)
        print("--- Auftragstext ---")
        print(decision["instruction"])
        print("---------------------")
        try:
            fb = input("Auftrag ok? [Enter]=bauen · Text=Aenderungswunsch · n=abbrechen> ").strip()
        except EOFError:
            fb = ""
        if fb.lower() in ("n", "nein", "no", "q", "abbrechen"):
            print("Abgebrochen.")
            return
        if fb:
            nachricht = fb
            continue
        break

    instruction = decision["instruction"]
    if args.no_run:
        print("\n(--no-run aktiv, mc.py wird nicht gestartet.)")
        return

    # Die Kriterien gehoeren zum Auftrag: ohne sie kennt der Coding-Agent nicht,
    # woran sein Ergebnis gemessen wird.
    if decision.get("acceptance"):
        instruction += ("\n\nAbnahmekriterien (vor dem finish einzeln pruefen):\n"
                        + decision["acceptance"])
    extra = ["--plan"] if args.plan else []
    _run_mc(instruction, args, extra_mc_flags=extra)
    if args.abnahme and not abnahme_schleife("\n".join(gesagt), args):
        raise SystemExit(2)


if __name__ == "__main__":
    _main()
