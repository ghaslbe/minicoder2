"""mc_start.py -- weiss, wie ein gebautes Projekt gestartet wird (mc.py --start).

Vorrang hat mc-start.json im Projektordner:

  {"dienste": [
    {"name": "backend",  "befehl": "cd backend && .venv/bin/python app.py", "port": 5001},
    {"name": "frontend", "befehl": "cd frontend && npm run dev", "port": 5173, "oeffnen": true}]}

Fehlt die Datei, werden gaengige Aufbauten erkannt (Vite & Co., Flask/FastAPI,
einzelne HTML-Seite). Dieses Modul startet nichts, es liest nur.
"""
import json
import os
import re
import shlex

DATEI = "mc-start.json"
MAX_DIENSTE = 8
UNTERORDNER = ("backend", "server", "api", "frontend", "client", "web", "app", "ui")
REGEL = (
    " STARTING THE APP: if the project has something to start (web server, dev server), keep a file "
    f"{DATEI} in the project root so the user can start it with one click: "
    '{"dienste":[{"name":"backend","befehl":"cd backend && .venv/bin/python app.py","port":5001},'
    '{"name":"frontend","befehl":"cd frontend && npm run dev","port":5173,"oeffnen":true}]}. '
    "befehl runs in the project root and stays in the foreground; port is the fixed port the service "
    "really listens on; oeffnen marks the one the user opens. Install dependencies while building, not "
    "in befehl. Every service listens on 127.0.0.1 only (not 0.0.0.0), also when a phone should reach it: "
    "the mc web interface relays it. Avoid ports 5000, 5060, 5061, 5080-5099. If frontend and backend are separate, let the "
    "browser call the backend through relative paths (dev server proxy), never through a hard-coded "
    "http://localhost:<port>, because the page may be opened from another device.")


def _pruefe(daten):
    """(Dienste, Fehlertext) aus dem Inhalt von mc-start.json."""
    liste = daten.get("dienste") if isinstance(daten, dict) else None
    if not isinstance(liste, list) or not 1 <= len(liste) <= MAX_DIENSTE:
        return [], f'{DATEI}: "dienste" muss eine Liste mit 1 bis {MAX_DIENSTE} Eintraegen sein'
    fertig, namen, ports = [], set(), set()
    for nr, d in enumerate(liste, 1):
        if not isinstance(d, dict):
            return [], f"{DATEI}: Dienst {nr} ist kein Objekt"
        name, befehl, port = d.get("name"), d.get("befehl"), d.get("port")
        if not isinstance(name, str) or not re.fullmatch(r"[\w .-]{1,40}", name) or name in namen:
            return [], f'{DATEI}: Dienst {nr} braucht einen eigenen kurzen "name"'
        if not isinstance(befehl, str) or not befehl.strip() or len(befehl) > 2000 or "\0" in befehl:
            return [], f'{DATEI}: Dienst "{name}" braucht einen "befehl"'
        if port is not None and (isinstance(port, bool) or not isinstance(port, int)
                                 or not 1024 <= port <= 65535 or port in ports):
            return [], f'{DATEI}: "port" von "{name}" muss eine eigene Zahl von 1024 bis 65535 sein'
        namen.add(name)
        ports.add(port)
        fertig.append({"name": name, "befehl": befehl.strip(), "port": port, "oeffnen": d.get("oeffnen") is True})
    return fertig, ""


def _lies(pfad, grenze=200_000):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return f.read(grenze)
    except OSError:
        return ""


def _node(ort, cd):
    try:
        skripte = json.loads(_lies(os.path.join(ort, "package.json"))).get("scripts") or {}
    except (ValueError, AttributeError):
        return None
    skript = next((s for s in ("dev", "start", "serve") if isinstance(skripte.get(s), str)), None)
    if not skript:
        return None
    text = skripte[skript] + "".join(_lies(os.path.join(ort, f"vite.config.{e}")) for e in ("js", "ts", "mjs"))
    m = re.search(r"--port[= ](\d{4,5})|\bport:\s*(\d{4,5})|PORT=(\d{4,5})", text)
    port = int(next(filter(None, m.groups()))) if m else 5173 if "vite" in text else 3000
    return {"name": "frontend", "befehl": f"{cd}npm run {skript}", "port": port, "oeffnen": True}


def _python(ort, cd, wurzel):
    for name in ("app.py", "server.py", "main.py", "run.py", "backend.py"):
        text = _lies(os.path.join(ort, name))
        if not re.search(r"\bFlask\(|\bFastAPI\(|app\.run\(|uvicorn\.run\(|HTTPServer\(", text):
            continue
        python = "python3"
        for basis in (ort, wurzel):
            for v in (".venv", "venv"):
                if python == "python3" and os.path.exists(os.path.join(basis, v, "bin", "python")):
                    python = shlex.quote(os.path.relpath(os.path.join(basis, v, "bin", "python"), ort))
        if "FastAPI(" in text and "uvicorn.run(" not in text:
            return {"name": "backend", "befehl": f"{cd}{python} -m uvicorn {name[:-3]}:app --port 8000", "port": 8000, "oeffnen": False}
        m = re.search(r"\bport\s*=\s*(?:int\([^)\n]*?)?(\d{4,5})|[\"']PORT[\"']\s*,\s*[\"']?(\d{4,5})", text)
        port = int(next(filter(None, m.groups()))) if m else 5000
        return {"name": "backend", "befehl": f"{cd}{python} {name}", "port": port, "oeffnen": False}
    return None


def _erkenne(wurzel):
    gefunden = []
    for unter in ("", *UNTERORDNER):
        ort = os.path.join(wurzel, unter)
        if not os.path.isdir(ort) or os.path.islink(ort):
            continue
        cd = f"cd {unter} && " if unter else ""
        for d in (_python(ort, cd, wurzel), _node(ort, cd)):
            if d and all(d["name"] != g["name"] and d["port"] != g["port"] for g in gefunden):
                gefunden.append(d)
    if gefunden:
        return gefunden
    seiten = [n for n in sorted(os.listdir(wurzel)) if n.endswith(".html")]
    if len(seiten) == 1 or "index.html" in seiten:
        seite = "index.html" if "index.html" in seiten else seiten[0]
        return [{"name": "seite", "befehl": "python3 -m http.server 8090 --bind 127.0.0.1", "port": 8090,
                 "oeffnen": True, "pfad": "" if seite == "index.html" else seite}]
    return []


def lies(wurzel):
    """(Dienste, Herkunft, Fehlertext). Genau ein Dienst ist zum Oeffnen markiert,
    sofern einer einen Port hat."""
    pfad = os.path.join(wurzel, DATEI)
    if os.path.lexists(pfad):
        if os.path.islink(pfad):
            return [], DATEI, f"{DATEI} darf kein Verweis sein"
        try:
            dienste, fehler = _pruefe(json.loads(_lies(pfad)))
        except ValueError as e:
            dienste, fehler = [], f"{DATEI} ist kein gueltiges JSON: {e}"
        herkunft = DATEI
    else:
        try:
            dienste = _erkenne(wurzel)
        except OSError:
            dienste = []
        herkunft, fehler = "erkannt", "" if dienste else (
            f"Kein Start erkannt. Lege {DATEI} an oder bitte mc darum.")
    mit_port = [d for d in dienste if d["port"]]
    if mit_port:
        wahl = next((d for d in mit_port if d["oeffnen"]), mit_port[-1])
        for d in dienste:
            d["oeffnen"] = d is wahl
    return dienste, herkunft, fehler
