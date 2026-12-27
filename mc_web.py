#!/usr/bin/env python3
"""mc_web.py -- Weboberflaeche zum Mitlesen und Steuern laufender mc.py-Sitzungen.

    python3 mc_web.py --ordner ~/projekte                 # nur auf diesem Rechner
    python3 mc_web.py --ordner ~/projekte --host 10.8.0.1 # zusaetzlich im VPN

Laeuft getrennt von mc.py und braucht nur die Standardbibliothek. Gelesen und
gesteuert wird allein ueber ~/.mc/sitzungen (siehe mc_sitzung.py). Wer sich hier
anmeldet, kann Kommandos auf diesem Rechner freigeben: deshalb immer ein
Passwort, standardmaessig nur 127.0.0.1, und nie direkt ins Internet stellen.
"""
import argparse
import getpass
import hashlib
import hmac
import http.cookies
import http.server
import ipaddress
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit

import mc_sitzung

HIER = os.path.dirname(os.path.abspath(__file__))
OBERFLAECHE = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
               "/app.js": ("app.js", "text/javascript")}
ANMELDUNG_GILT = 30 * 86400
MAX_POST = 400_000
MAX_AUFTRAG = 100_000
NAME_MUSTER = re.compile(r"^[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß _-]{0,59}$")


# ---------------------------- Passwort und Anmeldung ----------------------------

def einstellungen_pfad():
    return os.path.join(os.path.dirname(mc_sitzung.ordner().rstrip("/")), "web.json")


def _streuwert(passwort, salz):
    return hashlib.scrypt(passwort.encode(), salt=bytes.fromhex(salz), n=2 ** 14, r=8, p=1).hex()


def setze_passwort(passwort):
    os.makedirs(os.path.dirname(einstellungen_pfad()), mode=0o700, exist_ok=True)
    salz = secrets.token_hex(16)
    mc_sitzung.schreibe_json(einstellungen_pfad(), {"salz": salz, "passwort": _streuwert(passwort, salz)})


def passwort_stimmt(passwort):
    daten = mc_sitzung.lies_json(einstellungen_pfad())
    if not daten.get("passwort") or not daten.get("salz"):
        return False
    return hmac.compare_digest(_streuwert(passwort, daten["salz"]), daten["passwort"])


class Anmeldungen:
    """Gueltige Anmeldungen (nur im Speicher) und die Bremse gegen Durchprobieren."""

    def __init__(self):
        self._schloss = threading.Lock()
        self._gueltig = {}
        self._fehler = {}

    def wartezeit(self, wer):
        with self._schloss:
            anzahl, zuletzt = self._fehler.get(wer, (0, 0))
        if anzahl < 5:
            return 0
        return max(0, int(zuletzt + min(30 * 2 ** (anzahl - 5), 3600) - time.time()))

    def fehlschlag(self, wer):
        with self._schloss:
            if len(self._fehler) > 1000:
                self._fehler.clear()
            self._fehler[wer] = (self._fehler.get(wer, (0, 0))[0] + 1, time.time())

    def neu(self, wer):
        marke = secrets.token_urlsafe(32)
        with self._schloss:
            self._fehler.pop(wer, None)
            self._gueltig = {k: v for k, v in self._gueltig.items() if v > time.time()}
            self._gueltig[hashlib.sha256(marke.encode()).hexdigest()] = time.time() + ANMELDUNG_GILT
        return marke

    def gilt(self, marke):
        with self._schloss:
            return self._gueltig.get(hashlib.sha256(marke.encode()).hexdigest(), 0) > time.time()

    def weg(self, marke):
        with self._schloss:
            self._gueltig.pop(hashlib.sha256(marke.encode()).hexdigest(), None)


# ------------------------------ Sitzungen und Projekte ------------------------------

def sitzung_pfad(kennung):
    if not mc_sitzung.ID_MUSTER.match(kennung or ""):
        return ""
    pfad = os.path.join(mc_sitzung.ordner(), kennung)
    return pfad if os.path.isdir(pfad) and not os.path.islink(pfad) else ""


def beschreibe(pfad):
    meta = mc_sitzung.lies_json(os.path.join(pfad, "meta.json"))
    if not meta:
        return None
    stand = mc_sitzung.lies_json(os.path.join(pfad, "stand.json"))
    am_leben = mc_sitzung.lebt(pfad)
    if not am_leben and stand.get("stand") not in ("fertig", "gestoppt"):
        stand = {"stand": "abgebrochen", "zeit": stand.get("zeit")}
    return {"id": meta.get("id"), "titel": meta.get("titel") or "", "projekt": os.path.basename(meta.get("projekt") or ""),
            "modell": (meta.get("modell") or "").split("/")[-1], "auto": meta.get("auto"), "start": meta.get("start"),
            "lebt": am_leben, "stand": stand}


def sitzungen():
    try:
        namen = sorted((n for n in os.listdir(mc_sitzung.ordner()) if mc_sitzung.ID_MUSTER.match(n)), reverse=True)
    except OSError:
        return []
    alle = [b for b in (beschreibe(os.path.join(mc_sitzung.ordner(), n)) for n in namen) if b]
    return sorted(alle, key=lambda b: not b["lebt"])


def verlauf(pfad, ab):
    """(Ereignisse ab Byte-Position, neue Position, gekuerzt). ab=-1: nur das Ende."""
    try:
        with open(os.path.join(pfad, "verlauf.jsonl"), "rb") as f:
            groesse = f.seek(0, os.SEEK_END)
            gekuerzt = False
            if ab < 0:
                ab = max(0, groesse - 400_000)
                gekuerzt = ab > 0
            f.seek(min(ab, groesse))
            if gekuerzt:
                f.readline()
                ab = f.tell()
            daten = f.read(4_000_000)
    except OSError:
        return [], max(ab, 0), False
    daten = daten[:daten.rfind(b"\n") + 1]
    ereignisse = []
    for zeile in daten.splitlines():
        try:
            ereignisse.append(json.loads(zeile))
        except ValueError:
            pass
    return ereignisse, ab + len(daten), gekuerzt


def _git(ort, *args):
    r = subprocess.run(["git", "--no-pager", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
                        "-c", "core.quotePath=false", *args], cwd=ort, capture_output=True, timeout=20,
                       stdin=subprocess.DEVNULL)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""


def aenderungen(pfad):
    """Alles, was sich im Projekt seit dem Start dieses Laufs geaendert hat."""
    meta = mc_sitzung.lies_json(os.path.join(pfad, "meta.json"))
    ort = meta.get("projekt") or ""
    if not os.path.isdir(os.path.join(ort, ".git")):
        return {"text": "", "neu": [], "hinweis": "Dieses Projekt hat kein eigenes Git, deshalb gibt es keinen Vergleich."}
    basis = _git(ort, "rev-list", "-1", f"--before={int(meta.get('start') or 0)}", "HEAD").strip()
    basis = basis or _git(ort, "rev-list", "--max-parents=0", "HEAD").strip().split("\n")[0]
    text = _git(ort, "diff", "--no-ext-diff", "--no-textconv", "--stat=60", "--patch", basis) if basis else ""
    neu = _git(ort, "ls-files", "--others", "--exclude-standard").splitlines()
    return {"text": text[:400_000], "gekuerzt": len(text) > 400_000, "neu": neu[:300], "hinweis": ""}


class Projekte:
    def __init__(self, einzelne, ordner):
        self.einzelne = [os.path.realpath(os.path.expanduser(p)) for p in einzelne]
        self.ordner = os.path.realpath(os.path.expanduser(ordner)) if ordner else ""

    def alle(self):
        gefunden = {os.path.basename(p): p for p in self.einzelne}
        if self.ordner:
            for name in sorted(os.listdir(self.ordner), key=str.lower):
                pfad = os.path.join(self.ordner, name)
                if not name.startswith(".") and os.path.isdir(pfad) and not os.path.islink(pfad):
                    gefunden.setdefault(name, pfad)
        return gefunden

    def neu(self, name):
        if not self.ordner:
            raise ValueError("Neue Projekte gehen nur, wenn mc_web.py mit --ordner gestartet wurde.")
        if not NAME_MUSTER.match(name):
            raise ValueError("Der Projektname darf nur Buchstaben, Ziffern, Leerzeichen, - und _ enthalten.")
        pfad = os.path.join(self.ordner, name.strip())
        try:
            os.mkdir(pfad)
        except FileExistsError:
            raise ValueError("Ein Projekt mit diesem Namen gibt es schon.") from None
        return pfad


def starte_lauf(pfad, auftrag, auto):
    """Startet mc.py losgeloest von diesem Server; liefert die Sitzungs-ID."""
    kennung = mc_sitzung.neue_id()
    os.makedirs(mc_sitzung.ordner(), mode=0o700, exist_ok=True)
    ausgabe = os.path.join(mc_sitzung.ordner(), f".start-{kennung}.log")
    befehl = [sys.executable, "-u", os.path.join(HIER, "mc.py"), "--dir", pfad] + (["--yes"] if auto else [])
    umgebung = {**os.environ, "MC_FERN": kennung, "MC_FERN_AUFTRAG": auftrag, "MC_SITZUNG": "1"}
    with open(os.open(ausgabe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        prozess = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                   env=umgebung, start_new_session=True)
    threading.Thread(target=prozess.wait, daemon=True).start()       # keine Zombies
    meta = os.path.join(mc_sitzung.ordner(), kennung, "stand.json")
    grenze = time.time() + 20
    try:
        while time.time() < grenze:
            if os.path.exists(meta):
                return kennung
            if prozess.poll() is not None:
                break
            time.sleep(0.1)
        with open(ausgabe, encoding="utf-8", errors="replace") as f:
            ende = mc_sitzung.ANSI.sub("", f.read())[-600:].strip()
        if prozess.poll() is None:
            prozess.terminate()
        raise ValueError("mc.py ist nicht gestartet. " + ende)
    finally:
        os.unlink(ausgabe)


# ------------------------------------ Server ------------------------------------

class Anfrage(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "mc"
    sys_version = ""
    timeout = 60

    def log_message(self, *args):
        pass

    # ---- Antworten ----
    def _sende(self, code, inhalt, art, kopf=()):
        self.send_response(code)
        self.send_header("Content-Type", art)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                         "frame-ancestors 'none'")
        if code >= 400:
            self.send_header("Connection", "close")
            self.close_connection = True
        for name, wert in kopf:
            self.send_header(name, wert)
        self.end_headers()
        self.wfile.write(inhalt)

    def _json(self, daten, code=200, kopf=()):
        self._sende(code, json.dumps(daten, ensure_ascii=False).encode(), "application/json; charset=utf-8", kopf)

    def _fehler(self, code, text):
        self._json({"fehler": text}, code)

    # ---- Pruefungen ----
    def _host_ok(self):
        """Nur IP-Adressen, localhost und ausdruecklich genannte Namen. Sonst
        koennte eine fremde Webseite ihren Namen auf diese Adresse umbiegen."""
        name = (urlsplit("//" + (self.headers.get("Host") or "")).hostname or "").lower()
        if name == "localhost" or name in self.server.namen:
            return True
        try:
            ipaddress.ip_address(name)
            return True
        except ValueError:
            return False

    def _cookie_name(self):
        return f"mc_web_{self.server.server_address[1]}"

    def _marke(self):
        try:
            kekse = http.cookies.SimpleCookie(self.headers.get("Cookie") or "")
        except http.cookies.CookieError:
            return ""
        keks = kekse.get(self._cookie_name())
        return keks.value if keks else ""

    def _angemeldet(self):
        marke = self._marke()
        return bool(marke) and self.server.anmeldungen.gilt(marke)

    # ---- Wege ----
    def do_GET(self):
        try:
            self._get()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True

    def do_POST(self):
        try:
            self._post()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True

    def _get(self):
        if not self._host_ok():
            return self._fehler(403, "Dieser Name ist nicht freigegeben (mc_web.py --name).")
        teile = urlsplit(self.path)
        if teile.path in OBERFLAECHE:
            datei, art = OBERFLAECHE[teile.path]
            with open(os.path.join(HIER, "mc_web_ui", datei), "rb") as f:
                return self._sende(200, f.read(), art + "; charset=utf-8")
        if not teile.path.startswith("/api/"):
            return self._fehler(404, "Gibt es nicht.")
        if not self._angemeldet():
            return self._fehler(401, "Bitte anmelden.")
        if teile.path == "/api/uebersicht":
            return self._json({"sitzungen": sitzungen(), "projekte": list(self.server.projekte.alle()),
                               "neu": bool(self.server.projekte.ordner)})
        m = re.fullmatch(r"/api/s/([0-9a-f-]+)/(verlauf|aenderungen|bild/(\d{1,6})\.png)", teile.path)
        pfad = sitzung_pfad(m.group(1)) if m else ""
        if not pfad:
            return self._fehler(404, "Diese Sitzung gibt es nicht (mehr).")
        if m.group(3):
            try:
                with open(os.path.join(pfad, "bilder", m.group(3) + ".png"), "rb") as f:
                    return self._sende(200, f.read(), "image/png")
            except OSError:
                return self._fehler(404, "Dieses Bild gibt es nicht.")
        if m.group(2) == "aenderungen":
            try:
                return self._json(aenderungen(pfad))
            except (OSError, subprocess.SubprocessError):
                return self._fehler(500, "Der Vergleich mit Git ist fehlgeschlagen.")
        return self._verlauf(pfad, parse_qs(teile.query))

    def _verlauf(self, pfad, frage):
        """Wartet bis zu 20 s auf etwas Neues, damit die Seite nicht staendig fragt."""
        try:
            ab = int(frage.get("ab", ["-1"])[0])
        except ValueError:
            ab = -1
        bekannt = frage.get("stand", [""])[0]
        grenze = time.time() + 20
        while True:
            b = beschreibe(pfad)
            if b is None:
                return self._fehler(404, "Diese Sitzung gibt es nicht (mehr).")
            marke = f"{b['stand'].get('stand')}{b['stand'].get('zeit')}"
            ereignisse, bis, gekuerzt = verlauf(pfad, ab)
            if ereignisse or ab < 0 or marke != bekannt or time.time() > grenze:
                return self._json({"sitzung": b, "marke": marke, "ereignisse": ereignisse, "bis": bis, "gekuerzt": gekuerzt})
            time.sleep(0.3)

    def _post(self):
        if not self._host_ok():
            return self._fehler(403, "Dieser Name ist nicht freigegeben (mc_web.py --name).")
        herkunft = self.headers.get("Origin")
        # Der eigene Kopf laesst sich von fremden Seiten nicht mitschicken.
        if self.headers.get("X-MC") != "1" or (herkunft and urlsplit(herkunft).netloc != self.headers.get("Host")):
            return self._fehler(403, "Anfrage kommt nicht von dieser Oberflaeche.")
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            laenge = -1
        if not 0 <= laenge <= MAX_POST:
            return self._fehler(413, "Zu gross.")
        try:
            daten = json.loads(self.rfile.read(laenge) or b"{}")
        except ValueError:
            daten = None
        if not isinstance(daten, dict):
            return self._fehler(400, "Unlesbare Anfrage.")
        if self.path == "/api/anmelden":
            return self._anmelden(str(daten.get("passwort") or ""))
        if not self._angemeldet():
            return self._fehler(401, "Bitte anmelden.")
        if self.path == "/api/abmelden":
            self.server.anmeldungen.weg(self._marke())
            return self._json({"ok": True}, kopf=[("Set-Cookie", f"{self._cookie_name()}=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict")])
        if self.path == "/api/start":
            return self._start(daten)
        m = re.fullmatch(r"/api/s/([0-9a-f-]+)/senden", self.path)
        pfad = sitzung_pfad(m.group(1)) if m else ""
        if not pfad:
            return self._fehler(404, "Diese Sitzung gibt es nicht (mehr).")
        art, text = daten.get("art"), str(daten.get("text") or "")
        if art not in ("hinweis", "antwort", "pause", "weiter", "stopp") or len(text) > MAX_AUFTRAG:
            return self._fehler(400, "Unbekannte Nachricht.")
        if not mc_sitzung.lebt(pfad):
            return self._fehler(409, "Dieser Lauf ist schon zu Ende.")
        mc_sitzung.sende(pfad, art, text, str(daten.get("frage") or ""))
        self._json({"ok": True})

    def _anmelden(self, passwort):
        wer = self.client_address[0]
        warten = self.server.anmeldungen.wartezeit(wer)
        if warten:
            return self._fehler(429, f"Zu viele Versuche. Bitte {warten} Sekunden warten.")
        if len(passwort) > 500 or not passwort_stimmt(passwort):
            self.server.anmeldungen.fehlschlag(wer)
            return self._fehler(401, "Das Passwort stimmt nicht.")
        marke = self.server.anmeldungen.neu(wer)
        self._json({"ok": True}, kopf=[("Set-Cookie", f"{self._cookie_name()}={marke}; Max-Age={ANMELDUNG_GILT}; "
                                        "Path=/; HttpOnly; SameSite=Strict")])

    def _start(self, daten):
        auftrag = str(daten.get("auftrag") or "").strip()
        if not auftrag or len(auftrag) > MAX_AUFTRAG or "\0" in auftrag:
            return self._fehler(400, "Bitte einen Auftrag eingeben.")
        try:
            if daten.get("neu"):
                pfad = self.server.projekte.neu(str(daten["neu"]).strip())
            else:
                pfad = self.server.projekte.alle().get(str(daten.get("projekt") or ""))
            if not pfad:
                return self._fehler(400, "Bitte ein Projekt auswaehlen.")
            self._json({"id": starte_lauf(pfad, auftrag, bool(daten.get("auto")))})
        except (ValueError, OSError) as e:
            self._fehler(400, str(e))


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, adresse, projekte, namen=(), anmeldungen=None):
        if ":" in adresse[0]:
            self.address_family = __import__("socket").AF_INET6
        super().__init__(adresse, Anfrage)
        self.projekte = projekte
        self.namen = {n.lower() for n in namen}
        self.anmeldungen = anmeldungen or Anmeldungen()


def main():
    ap = argparse.ArgumentParser(description="Weboberflaeche fuer laufende mc.py-Sitzungen")
    ap.add_argument("--ordner", default="", help="Ordner, dessen Unterordner als Projekte waehlbar sind")
    ap.add_argument("--projekt", action="append", default=[], help="einzelnes Projekt freigeben (mehrfach moeglich)")
    ap.add_argument("--host", action="append", default=[],
                    help="zusaetzliche Adresse, z.B. die VPN-Adresse dieses Rechners (Standard: nur 127.0.0.1)")
    ap.add_argument("--port", type=int, default=5080)      # 5060 und 5061 sperrt Chrome
    ap.add_argument("--name", action="append", default=[], help="Rechnername, unter dem die Seite aufgerufen werden darf")
    ap.add_argument("--passwort", action="store_true", help="Passwort neu setzen und beenden")
    args = ap.parse_args()
    if mc_sitzung.fcntl is None:
        raise SystemExit("mc_web.py laeuft unter macOS und Linux, nicht unter Windows.")
    if args.passwort:
        eins = getpass.getpass("Neues Passwort (mindestens 10 Zeichen): ")
        if len(eins) < 10 or eins != getpass.getpass("Noch einmal: "):
            raise SystemExit("Nicht geaendert: zu kurz oder nicht gleich.")
        setze_passwort(eins)
        print("Passwort gespeichert. Ein laufendes mc_web.py bitte neu starten, damit alte Anmeldungen enden.")
        return
    for pfad in [*args.projekt, *([args.ordner] if args.ordner else [])]:
        if not os.path.isdir(os.path.expanduser(pfad)):
            raise SystemExit(f"Diesen Ordner gibt es nicht: {pfad}")
    if not mc_sitzung.lies_json(einstellungen_pfad()).get("passwort"):
        passwort = secrets.token_urlsafe(12)
        setze_passwort(passwort)
        print(f"Dein Passwort (wird nur jetzt gezeigt): {passwort}\nEigenes setzen: python3 mc_web.py --passwort\n")
    projekte, anmeldungen = Projekte(args.projekt, args.ordner), Anmeldungen()
    server = []
    for host in dict.fromkeys(["127.0.0.1", *args.host]):
        try:
            server.append(Server((host, args.port), projekte, args.name, anmeldungen))
        except OSError as e:
            raise SystemExit(f"{host}:{args.port} ist nicht nutzbar: {e}")
        print(f"mc im Browser: http://{f'[{host}]' if ':' in host else host}:{args.port}")
    if args.host:
        print("Achtung: im Netz erreichbar und unverschluesselt. Nur ueber ein VPN nutzen, nie direkt ins Internet stellen.")
    for s in server[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        server[0].serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet. Laufende mc-Sitzungen laufen weiter.")


if __name__ == "__main__":
    main()
