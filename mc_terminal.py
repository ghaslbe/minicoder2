"""
mc_terminal - Terminal-Komfort fuer mc.py (optionales Modul)
============================================================

Slash-Kommandos, /skills und readline-History fuer den interaktiven Modus.
Bewusst als EIGENES Modul: mc.py laeuft auch ohne diese Datei unveraendert
weiter (Ein-Datei-Betrieb bleibt moeglich) — ist sie vorhanden, wird der
Komfort automatisch aktiv.

Skills sind Aufgaben-VORLAGEN als Textdateien (.md/.txt):
  ~/.mc/skills/<name>.md   (global)
  mc_skills/<name>.md      (pro Projekt — gewinnt bei Namensgleichheit)

Namenskonvention: alles, was zu mc gehoert (Module, Verzeichnisse),
traegt das Praefix mc_ — so bleibt es im Projekt erkennbar.

Aufbau einer Skill-Datei (Kopfzeilen optional):
  ---
  check: true
  analyse: true
  beschreibung: Kurztext fuer die /skills-Liste
  ---
  Der eigentliche Aufgaben-Text. $ARGUMENTS wird durch das ersetzt,
  was hinter dem Kommando steht.

Aufruf: /<name> [argumente]  — oder als erstes Wort ohne Slash, wenn es
exakt einem Skill-Namen entspricht (Bare-Word-Dispatch). Mehrere Skills
fuer eine Aufgabe: /<a> /<b> [argumente]. Auch im
Einmal-Modus: python3 mc.py "/name argumente".
"""

import difflib
import os
import re

try:
    import readline
except ImportError:  # z.B. Windows ohne readline-Modul
    readline = None

HISTORY_FILE = os.path.join(os.path.expanduser("~"), ".mc", "history")
HISTORY_MAX = 200
SKILL_DIRS = (os.path.join(os.path.expanduser("~"), ".mc", "skills"),
              "mc_skills")
SKILL_EXTS = (".md", ".txt")
BUILTINS = {
    "/help": "Diese Uebersicht",
    "/skills": "Verfuegbare Skills auflisten",
    "/model": "Modell wechseln: /model <id> direkt, /model ohne Argument = Auswahlliste",
    "/models": "Modelle des Endpoints auflisten (mit Preisen, falls gemeldet)",
    "/model-reset": "Modell am lokalen Endpunkt (LM Studio/Ollama) explizit neu laden "
                    "-- fest gesetztes Kontextfenster statt JIT-Reload-Default",
    "/mode": "Modus wechseln: /mode dev (Werkzeuge/Aktionen, Standard) oder "
             "/mode chat (nur Unterhaltung, kein Dev-Prompt); ohne Argument = Anzeige",
    "/settings": "Einstellungen anzeigen bzw. aendern: /settings <name> <wert>",
    "/profil": "Einstellungs-Profile: /profil speichern|laden <name>, /profil liste",
}
PROFILE_DIR = os.path.join(os.path.expanduser("~"), ".mc", "profile")
_TRUTHY = ("1", "true", "yes", "ja", "wahr")


def _split_frontmatter(text):
    """Trennt optionale ---Kopfzeilen--- vom Vorlagen-Text."""
    m = re.match(r"---[ \t]*\n(.*?)\n---[ \t]*\n(.*)$", text, re.DOTALL)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()
    return meta, m.group(2)


def load_skills():
    """Skill-Name -> {path, meta, body}. Projekt-Skills ueberschreiben
    globale gleichen Namens (deshalb wird das globale Verzeichnis zuerst
    gelesen). Wird pro Eingabe neu geladen — Aenderungen an Skill-Dateien
    wirken sofort, ohne Neustart."""
    skills = {}
    for d in SKILL_DIRS:
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            base, ext = os.path.splitext(fn)
            if ext.lower() not in SKILL_EXTS or not base:
                continue
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    meta, body = _split_frontmatter(f.read())
            except OSError:
                continue
            skills[base.lower()] = {"path": os.path.join(d, fn),
                                    "meta": meta, "body": body.strip()}
    return skills


def render_skill(skill, args):
    """Setzt die Argumente in die Vorlage ein: explizit via $ARGUMENTS,
    sonst angehaengt (damit '/fix backend' auch ohne Platzhalter wirkt)."""
    body = skill["body"]
    if "$ARGUMENTS" in body:
        return body.replace("$ARGUMENTS", args)
    return body + ("\n\n" + args if args else "")


# Vorlagen: ein Ordner <name>/ neben <name>.md. Ein Skill kann so fertige
# Bausteine mitbringen (Code, Bilder, Beispiele), statt alles in Worten zu
# beschreiben. In der Aufgabe steht nur die Liste; das Modell liest, was es
# braucht. Die Dateien liegen fuer das Modell immer unter mc_skills/<name>/
# im Projekt (mc.py kopiert die eines globalen Skills dorthin).
VORLAGEN_MAX = 40           # Dateien je Skill
VORLAGEN_BYTES = 400_000    # je Datei
_KOMMENTAR = ("<!--", "-->", "/**", "/*", "*/", "//", "#", '"""', "--", "*")


def _vorlage_zeile(pfad):
    """Erste Zeile einer Textdatei ohne Kommentarzeichen: sagt, was drin ist."""
    try:
        with open(pfad, "rb") as f:
            kopf = f.read(600)
        if b"\0" in kopf:
            return ""
        for zeile in kopf.decode("utf-8", "ignore").splitlines():
            zeile = zeile.strip()
            for z in _KOMMENTAR:
                zeile = zeile.removeprefix(z).removesuffix(z).strip()
            if zeile and not zeile.startswith("!"):
                return zeile[:160]
    except OSError:
        pass
    return ""


def skill_vorlagen(skill):
    """Dateien im Vorlagen-Ordner eines Skills: [(Pfad im Ordner, Beschreibung)]."""
    ordner = os.path.splitext(skill.get("path") or "")[0]
    gefunden = []
    if not ordner or not os.path.isdir(ordner) or os.path.islink(ordner):
        return ordner, gefunden
    for dirpath, dirnames, filenames in os.walk(ordner):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".")
                             and not os.path.islink(os.path.join(dirpath, d)))
        for fn in sorted(filenames):
            voll = os.path.join(dirpath, fn)
            if fn.startswith(".") or os.path.islink(voll) or not os.path.isfile(voll):
                continue
            if os.path.getsize(voll) > VORLAGEN_BYTES or len(gefunden) >= VORLAGEN_MAX:
                continue
            gefunden.append((os.path.relpath(voll, ordner).replace(os.sep, "/"), _vorlage_zeile(voll)))
    return ordner, gefunden


def _mit_vorlagen(skills, namen, text, flags):
    """Haengt die Vorlagen-Listen der benutzten Skills an die Aufgabe und
    meldet sie in flags["vorlagen"] (nur wenn es welche gibt)."""
    bereit = []
    for n in namen:
        ordner, dateien = skill_vorlagen(skills[n])
        if not dateien:
            continue
        bereit.append((n, ordner, [d for d, _ in dateien]))
        text += (f"\n\nVORLAGEN ZUM SKILL {n} (fertige Bausteine, sie liegen im Projekt unter mc_skills/{n}/):\n"
                 + "\n".join(f"- mc_skills/{n}/{d}" + (f" — {was}" if was else "") for d, was in dateien)
                 + "\nLies die passende Vorlage mit read_file, BEVOR du so etwas selbst schreibst. Uebernimm "
                 "daraus, was passt: kopieren und anpassen ist erwuenscht. Die Vorlagen selbst aenderst du nicht.")
    if bereit:
        flags = dict(flags, vorlagen=bereit)
    return text, flags


def skill_flags(skill):
    """Kopfzeilen-Flags eines Skills (check/analyse) als Dict."""
    meta = skill.get("meta", {})
    return {k: str(meta.get(k, "")).lower() in _TRUTHY
            for k in ("check", "analyse")}


def _suggest(word, candidates, n=3):
    return difflib.get_close_matches(word, candidates, n=n, cutoff=0.5)


def skills_overview(skills):
    """Menschlich lesbare /skills-Liste."""
    if not skills:
        return ("Keine Skills gefunden. Lege Vorlagen als .md/.txt ab in:\n  "
                + "\n  ".join(SKILL_DIRS))
    zeilen = ["Verfuegbare Skills (/name [argumente]):"]
    for name in sorted(skills):
        meta = skills[name]["meta"]
        desc = meta.get("beschreibung") or meta.get("description") or ""
        flags = [k for k, v in skill_flags(skills[name]).items() if v]
        suffix = (" [" + ",".join(flags) + "]") if flags else ""
        zeilen.append(f"  /{name}{suffix}" + (f" — {desc}" if desc else ""))
    return "\n".join(zeilen)


def _skill_kette(skills, name, rest):
    """'/a /b Aufgabe': mehrere Skills fuer EINE Aufgabe. Die Aufgabe geht in
    den letzten Skill, dessen Text in den davor; ein Flag gilt, sobald einer
    der Skills es setzt."""
    namen = [name]
    while rest.startswith("/") and len(namen) < 5:
        kopf, *mehr = rest.split(None, 1)
        if kopf[1:].lower() not in skills or kopf[1:].lower() in namen:
            break
        namen.append(kopf[1:].lower())
        rest = mehr[0].strip() if mehr else ""
    text, flags = rest, {"check": False, "analyse": False}
    for n in reversed(namen):
        text = render_skill(skills[n], text)
        flags = {k: flags[k] or v for k, v in skill_flags(skills[n]).items()}
    return ("task",) + _mit_vorlagen(skills, namen, text, flags)


def expand_input(user, model=""):
    """Verarbeitet eine Eingabe VOR dem Modell-Aufruf.

    Rueckgabe (art, wert, flags):
      ("task", text, flags)  Skill expandiert — text ist die neue Aufgabe,
                             flags z.B. {"check": True, "analyse": False}
      ("print", text, {})    Info ausgeben (Hilfe/Liste/Fehlermeldung),
                             danach auf die naechste Eingabe warten
      ("model", id, {})      Modellwechsel gewuenscht
      ("pass", user, {})     keine Slash-/Skill-Eingabe — unveraendert
                             als normale Aufgabe weiterreichen
    """
    text = user.strip()
    skills = load_skills()
    first = text.split(None, 1)[0].lower() if text else ""

    # Bare-Word-Dispatch: erstes Wort ist exakt ein Skill-Name.
    if not text.startswith("/") and first in skills:
        rest = text[len(first):].strip()
        sk = skills[first]
        return ("task",) + _mit_vorlagen(skills, [first], render_skill(sk, rest), skill_flags(sk))
    if not text.startswith("/"):
        return "pass", user, {}

    cmd, _, rest = text.partition(" ")
    cmd = cmd.lower()
    rest = rest.strip()
    if cmd == "/help":
        zeilen = ["Eingebaute Kommandos:"]
        zeilen += [f"  {k} — {v}" for k, v in BUILTINS.items()]
        return "print", "\n".join(zeilen) + "\n\n" + skills_overview(skills), {}
    if cmd == "/skills":
        return "print", skills_overview(skills), {}
    if cmd == "/model":
        if rest:
            return "model", rest, {}
        return "model_pick", None, {}
    if cmd == "/models":
        return "models", None, {}
    if cmd == "/model-reset":
        return "model_reset", None, {}
    if cmd == "/mode":
        r = rest.strip().lower()
        if not r:
            return "mode_show", None, {}
        if r not in ("dev", "chat"):
            return "print", "Nutzung: /mode dev|chat", {}
        return "mode", r, {}
    if cmd == "/settings":
        if not rest:
            return "settings_show", None, {}
        teile = rest.split(None, 1)
        if len(teile) < 2:
            return "print", ("Nutzung: /settings <name> <wert> — ohne "
                             "Argumente zeigt /settings alle Werte."), {}
        return "setting", (teile[0], teile[1].strip()), {}
    if cmd == "/profil":
        sub, _, name = rest.partition(" ")
        sub, name = sub.lower(), name.strip()
        if sub in ("speichern", "save") and name:
            return "profil_save", name, {}
        if sub in ("laden", "load") and name:
            return "profil_load", name, {}
        if not sub or sub in ("liste", "list"):
            profile = list_profiles()
            if not profile:
                return "print", (f"Keine Profile gespeichert ({PROFILE_DIR}). "
                                 f"Anlegen: /profil speichern <name>"), {}
            return "print", ("Gespeicherte Profile (/profil laden <name>):\n  "
                             + "\n  ".join(profile)), {}
        return "print", "Nutzung: /profil speichern|laden <name> · /profil liste", {}
    name = cmd[1:]
    if name in skills:
        return _skill_kette(skills, name, rest)
    kandidaten = ([f"/{s}" for s in skills] + list(BUILTINS))
    tipps = _suggest(cmd, kandidaten)
    msg = f"Unbekanntes Kommando: {cmd}."
    if tipps:
        msg += " Meintest du: " + ", ".join(tipps) + "?"
    msg += " (/help zeigt alles)"
    return "print", msg, {}


def _profil_pfad(name):
    sauber = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip()).strip("-")
    return os.path.join(PROFILE_DIR, sauber + ".json") if sauber else ""


def save_profile(name, settings):
    """Speichert ein Einstellungs-Profil unter ~/.mc/profile/<name>.json.
    Gibt den Pfad zurueck (oder '' bei ungueltigem Namen/Fehler)."""
    import json as _json
    pfad = _profil_pfad(name)
    if not pfad:
        return ""
    try:
        os.makedirs(PROFILE_DIR, exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as f:
            _json.dump(settings, f, indent=2, ensure_ascii=False)
        return pfad
    except OSError:
        return ""


def load_profile(name):
    """Laedt ein Profil — None, wenn es fehlt oder unlesbar ist."""
    import json as _json
    pfad = _profil_pfad(name)
    try:
        with open(pfad, "r", encoding="utf-8") as f:
            daten = _json.load(f)
        return daten if isinstance(daten, dict) else None
    except (OSError, ValueError):
        return None


def list_profiles():
    try:
        return sorted(os.path.splitext(f)[0] for f in os.listdir(PROFILE_DIR)
                      if f.endswith(".json"))
    except OSError:
        return []


def _completer_factory():
    """Ganze-Zeile-Vervollstaendigung fuer '/'-Eingaben: Kandidaten werden
    bei JEDEM Tab neu aus den Skill-Verzeichnissen erzeugt (dynamisch)."""
    state_matches = []

    def complete(text, state):
        nonlocal state_matches
        if state == 0:
            line = readline.get_line_buffer()
            if not line.startswith("/"):
                return None
            cands = sorted([f"/{s} " for s in load_skills()]
                           + [b + " " for b in BUILTINS])
            state_matches = [c for c in cands if c.startswith(line)]
        return state_matches[state] if state < len(state_matches) else None

    return complete


def init_readline():
    """History (persistent) + Tab-Vervollstaendigung aktivieren.
    Gibt True zurueck, wenn readline verfuegbar ist."""
    if readline is None:
        return False
    try:
        os.makedirs(os.path.dirname(HISTORY_FILE), exist_ok=True)
        readline.set_history_length(HISTORY_MAX)
        try:
            readline.read_history_file(HISTORY_FILE)
        except OSError:
            pass
        readline.set_completer_delims("")  # ganze Zeile vervollstaendigen
        readline.set_completer(_completer_factory())
        readline.parse_and_bind("tab: complete")
        return True
    except Exception:
        return False


def save_history():
    if readline is None:
        return
    try:
        readline.write_history_file(HISTORY_FILE)
    except OSError:
        pass


if __name__ == "__main__":
    print("mc_terminal ist ein Zusatz-Modul und wird nicht direkt gestartet.\n"
          "Der Einstieg ist mc.py (laedt dieses Modul automatisch, wenn es "
          "daneben liegt):\n\n"
          "  python3 mc.py            # interaktiv: /help, /settings, /skills ...\n"
          "  python3 mc.py \"aufgabe\"  # Einmal-Modus")
