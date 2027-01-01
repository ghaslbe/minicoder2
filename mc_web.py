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
import http.client
import http.cookies
import http.server
import ipaddress
import json
import os
import re
import secrets
import select
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlsplit

import mc_konf
import mc_sitzung
import mc_start
import mc_verbrauch

HIER = os.path.dirname(os.path.abspath(__file__))
OBERFLAECHE = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"),
               "/app.js": ("app.js", "text/javascript"), "/icon.svg": ("icon.svg", "image/svg+xml"),
               "/icon.png": ("icon.png", "image/png"), "/favicon.ico": ("icon.png", "image/png")}
ANMELDUNG_GILT = 30 * 86400
MAX_POST = 400_000
MAX_AUFTRAG = 100_000
UPLOADS = "uploads"
NAME_MUSTER = re.compile(r"^[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß _-]{0,59}$")


# ---------------------------- Passwort und Anmeldung ----------------------------

def einstellungen_pfad():
    return os.path.join(os.path.dirname(mc_sitzung.ordner().rstrip("/")), "web.json")


def _streuwert(passwort, salz):
    return hashlib.scrypt(passwort.encode(), salt=bytes.fromhex(salz), n=2 ** 14, r=8, p=1).hex()


def setze_passwort(passwort):
    os.makedirs(os.path.dirname(einstellungen_pfad()), mode=0o700, exist_ok=True)
    salz = secrets.token_hex(16)
    mc_sitzung.schreibe_json(einstellungen_pfad(), {**mc_sitzung.lies_json(einstellungen_pfad()), "salz": salz, "passwort": _streuwert(passwort, salz)})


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


# ------------------------------ Hilfe: welches Modell arbeitet ------------------------------

NOTIZEN = "hilfe.txt"       # eigene Notizen neben web.json, erscheinen in der Hilfe


def _vorgabe(name):
    """(Wert, Herkunft) fuer Auftraege ohne eigene mc.json, so wie mc.py es beim Start liest."""
    feld = mc_konf.FELDER[name]
    if os.environ.get(feld.umgebung):
        return os.environ[feld.umgebung], "start"
    wert = mc_konf.global_lesen().get(name)
    return (str(wert), "datei") if wert else (feld.standard, "standard")


class _KeineUmleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):        # der Schluessel geht nur an den eingestellten Endpunkt
        return None


def frage_modelle(endpunkt, schluessel="", frist=2.0):
    """Was der Modell-Server unter /models anbietet: (Namen, Fehlertext)."""
    if not re.match(r"https?://[^/]", endpunkt or ""):
        return [], "Der Endpunkt ist keine http-Adresse."
    anfrage = urllib.request.Request(endpunkt.rstrip("/") + "/models",
                                     headers={"Authorization": "Bearer " + schluessel} if schluessel else {})
    try:
        with urllib.request.build_opener(_KeineUmleitung).open(anfrage, timeout=frist) as antwort:
            daten = json.loads(antwort.read(2_000_000))
        return [str(m["id"]) for m in daten["data"] if isinstance(m, dict) and m.get("id")], ""
    except urllib.error.HTTPError as e:
        return [], f"Der Server antwortet mit Fehler {e.code}."
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return [], "Der Server antwortet nicht."


def _kurz(pfad):
    heim = os.path.expanduser("~")
    return "~" + pfad[len(heim):] if pfad.startswith(heim + os.sep) else pfad


def hilfe_daten():
    (endpunkt, endpunkt_aus), (modell, modell_aus) = _vorgabe("base_url"), _vorgabe("model")
    schluessel = os.environ["MC_API_KEY"] if "MC_API_KEY" in os.environ else str(mc_konf.global_lesen().get("api_key") or "")
    namen, fehler = frage_modelle(endpunkt, schluessel)
    datei = os.path.join(os.path.dirname(einstellungen_pfad()), NOTIZEN)
    try:
        with open(datei, encoding="utf-8", errors="replace") as f:
            notizen = f.read(20_000).strip()
    except OSError:
        notizen = ""
    return {"endpunkt": endpunkt, "endpunkt_aus": endpunkt_aus, "modell": modell, "modell_aus": modell_aus,
            "angebot": namen[:40], "angebot_zahl": len(namen), "server_fehler": fehler,
            "konf_datei": _kurz(os.environ.get("MC_CONFIG") or os.path.expanduser("~/.mc.json")),
            "notizen": notizen, "notizen_datei": _kurz(datei)}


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
            "modell": (meta.get("modell") or "").split("/")[-1], "auto": meta.get("auto"), "check": meta.get("check"), "start": meta.get("start"),
            "zuletzt": meta.get("fortgesetzt") or meta.get("start"),
            "art": meta.get("art") or "", "lebt": am_leben, "stand": stand}


def sitzungen():
    try:
        namen = sorted((n for n in os.listdir(mc_sitzung.ordner()) if mc_sitzung.ID_MUSTER.match(n)), reverse=True)
    except OSError:
        return []
    alle = [b for b in (beschreibe(os.path.join(mc_sitzung.ordner(), n)) for n in namen) if b]
    return sorted(alle, key=lambda b: (not b["lebt"], -(b["zuletzt"] or 0)))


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


def letzte_app(ort):
    """(Sitzungs-ID, Stand, laeuft) der App dieses Projekts: die laufende, sonst
    die zuletzt gestartete, sonst None."""
    letzte = None
    try:
        namen = sorted((n for n in os.listdir(mc_sitzung.ordner()) if mc_sitzung.ID_MUSTER.match(n)), reverse=True)
    except OSError:
        return None
    for name in namen:
        pfad = os.path.join(mc_sitzung.ordner(), name)
        meta = mc_sitzung.lies_json(os.path.join(pfad, "meta.json"))
        if meta.get("art") == "app" and os.path.realpath(meta.get("projekt") or "/") == os.path.realpath(ort):
            lebt = mc_sitzung.lebt(pfad)
            if lebt or not letzte:
                letzte = name, mc_sitzung.lies_json(os.path.join(pfad, "stand.json")), lebt
            if lebt:
                break
    return letzte


def laufende_app(ort):
    """(Sitzungs-ID, Stand) der gerade laufenden App dieses Projekts oder None."""
    app = letzte_app(ort)
    return app[:2] if app and app[2] else None


def port_offen(port):
    for host in ("127.0.0.1", "::1"):      # Vite lauscht oft nur auf ::1
        try:
            socket.create_connection((host, port), timeout=0.5).close()
            return True
        except OSError:
            pass
    return False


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
    """Die beim Start freigegebenen Ordner. Ein Ort heisst "<Ordner>/<Unterordner>/…";
    alles andere, auch ueber Verweise, ist nicht erreichbar."""

    def __init__(self, einzelne, ordner):
        self.wurzeln, self.einzelne = {}, set()
        for liste, einzeln in ((ordner, False), (einzelne, True)):
            for pfad in liste:
                pfad = os.path.realpath(os.path.expanduser(pfad))
                name, nr = os.path.basename(pfad) or "ordner", 2
                while name in self.wurzeln:
                    name, nr = f"{os.path.basename(pfad)} {nr}", nr + 1
                self.wurzeln[name] = pfad
                if einzeln:
                    self.einzelne.add(name)

    def pfad(self, ort):
        teile = str(ort or "").split("/")
        if teile[0] not in self.wurzeln or any(not t or t.startswith(".") or "\0" in t for t in teile[1:]):
            return ""
        pfad = os.path.join(self.wurzeln[teile[0]], *teile[1:])
        return pfad if os.path.isdir(pfad) and os.path.realpath(pfad) == pfad else ""

    def startbar(self, ort):
        """Nicht der freigegebene Sammelordner selbst: sonst laegen alle Projekte
        innerhalb der Projektgrenze eines einzigen Laufs."""
        return bool(self.pfad(ort)) and ("/" in ort or ort in self.einzelne)

    def ort(self, pfad):
        for name, wurzel in self.wurzeln.items():
            if pfad == wurzel or pfad.startswith(wurzel + os.sep):
                return name + pfad[len(wurzel):]
        return ""

    def liste(self, ort):
        if not ort:
            return sorted(self.wurzeln, key=str.lower)
        pfad = self.pfad(ort)
        if not pfad:
            raise ValueError("Diesen Ordner gibt es nicht.")
        with os.scandir(pfad) as eintraege:
            return sorted((e.name for e in eintraege if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")
                           and e.name not in ("node_modules", "__pycache__", "venv")), key=str.lower)[:500]

    def neu(self, ort, name):
        name = name.strip().removeprefix("./")
        if not NAME_MUSTER.match(name):
            raise ValueError("Der Ordnername darf nur Buchstaben, Ziffern, Leerzeichen, - und _ enthalten.")
        eltern = self.pfad(ort)
        if not eltern:
            raise ValueError("Diesen Ordner gibt es nicht.")
        try:
            os.mkdir(os.path.join(eltern, name))
        except FileExistsError:
            raise ValueError("Diesen Unterordner gibt es schon. Waehle ihn in der Liste aus.") from None
        return f"{ort}/{name}"


def dateiname(name):
    """Ein harmloser Name im Zielordner: kein Pfad, nicht versteckt, nicht zu lang."""
    name = unicodedata.normalize("NFC", name.replace("\\", "/").rsplit("/", 1)[-1])
    name = "".join(z for z in name if z.isprintable()).strip().lstrip(".-").strip()
    stamm, endung = os.path.splitext(name)
    while stamm and len((stamm + endung).encode()) > 180:
        stamm = stamm[:-1]
    return stamm + endung if stamm else ""


def speichere_upload(projekt, name, strom, laenge):
    """Legt eine Datei unter uploads/ ab, ohne je etwas zu ueberschreiben.
    Liefert den Pfad im Projekt. uploads/ bleibt aus Git heraus: dort liegen
    oft echte Daten, die nicht mit dem Code weitergegeben werden sollen."""
    name = dateiname(name)
    if not name:
        raise ValueError("Diese Datei hat keinen brauchbaren Namen.")
    ziel = os.path.join(projekt, UPLOADS)
    os.makedirs(ziel, exist_ok=True)
    if os.path.realpath(ziel) != ziel:
        raise ValueError(f"{UPLOADS} ist ein Verweis auf einen anderen Ordner.")
    if shutil.disk_usage(ziel).free < laenge + 500_000_000:
        raise ValueError("Auf dem Rechner ist nicht genug Platz frei.")
    try:
        with open(os.path.join(ziel, ".gitignore"), "x") as f:
            f.write("*\n")
    except FileExistsError:
        pass
    teil = os.path.join(ziel, f".teil-{secrets.token_hex(8)}")
    try:
        with open(teil, "xb") as f:
            offen = laenge
            while offen:
                stueck = strom.read(min(offen, 1 << 20))
                if not stueck:
                    raise ValueError("Die Uebertragung ist abgebrochen.")
                f.write(stueck)
                offen -= len(stueck)
        stamm, endung = os.path.splitext(name)
        for nr in range(1, 1000):
            frei = name if nr == 1 else f"{stamm}-{nr}{endung}"
            try:
                os.link(teil, os.path.join(ziel, frei))       # scheitert, wenn es den Namen gibt
                return f"{UPLOADS}/{frei}"
            except FileExistsError:
                continue
            except OSError:            # Dateisystem ohne harte Verweise (exFAT)
                if not os.path.lexists(os.path.join(ziel, frei)):
                    os.rename(teil, os.path.join(ziel, frei))
                    return f"{UPLOADS}/{frei}"
        raise ValueError("Zu viele Dateien mit diesem Namen.")
    finally:
        if os.path.exists(teil):
            os.unlink(teil)


def _janein(wert):
    return wert if isinstance(wert, bool) else None


def starte_lauf(pfad, auftrag, auto, app=False, weiter="", check=None):
    """Startet mc.py losgeloest von diesem Server; liefert die Sitzungs-ID.
    app=True startet das fertige Projekt statt eines Auftrags, weiter=<ID>
    setzt eine beendete Sitzung fort. check: gruendlich pruefen ja/nein, None =
    wie es fuer den Ordner oder allgemein eingestellt ist."""
    kennung, beginn = weiter or mc_sitzung.neue_id(), time.time()
    os.makedirs(mc_sitzung.ordner(), mode=0o700, exist_ok=True)
    ausgabe = os.path.join(mc_sitzung.ordner(), f".start-{kennung}.log")
    befehl = [sys.executable, "-u", os.path.join(HIER, "mc.py"), "--dir", pfad] + (["--start", "--yes"] if app else ["--yes"] if auto else [])
    umgebung = {**mc_konf.umgebung_fuer(pfad, os.environ), "MC_FERN": kennung, "MC_FERN_AUFTRAG": auftrag, "MC_SITZUNG": "1",
                "MC_FERN_WEITER": "1" if weiter else "",
                **({} if check is None else {"MC_CHECK": "1" if check else "0"})}
    with open(os.open(ausgabe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        prozess = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                   env=umgebung, start_new_session=True)
    threading.Thread(target=prozess.wait, daemon=True).start()       # keine Zombies
    meta = os.path.join(mc_sitzung.ordner(), kennung, "stand.json")
    grenze = time.time() + 20
    try:
        while time.time() < grenze:
            if (mc_sitzung.lies_json(meta).get("zeit") or 0) >= beginn:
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


# --------------------------- Laufende Apps erreichbar machen ---------------------------

class Durchreiche(socketserver.BaseRequestHandler):
    """Reicht eine Verbindung an die App auf 127.0.0.1 weiter, aber nur fuer
    Angemeldete. So muss die App selbst nicht im Netz lauschen. Je Verbindung
    eine Anfrage, damit die Anmeldung immer geprueft und nie weitergegeben wird."""

    def handle(self):
        try:
            self._handle()
        except OSError:
            pass

    def _absage(self, code, text):
        inhalt = text.encode()
        self.request.sendall(f"HTTP/1.1 {code}\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: {len(inhalt)}"
                             "\r\nConnection: close\r\n\r\n".encode() + inhalt)

    def _handle(self):
        self.request.settimeout(20)
        daten = b""
        while b"\r\n\r\n" not in daten:
            stueck = self.request.recv(65536)
            if not stueck or len(daten) > 100_000:
                return
            daten += stueck
        kopf, rest = daten.split(b"\r\n\r\n", 1)
        zeilen = kopf.decode("latin-1").split("\r\n")
        felder = [z.split(":", 1) for z in zeilen[1:] if ":" in z]
        felder = [(n.strip(), w.strip()) for n, w in felder]
        host = next((w for n, w in felder if n.lower() == "host"), "")
        if not host_ok(host, self.server.namen):
            return self._absage("403 Forbidden", "Dieser Name ist nicht freigegeben.")
        kekse = [k.strip() for n, w in felder if n.lower() == "cookie" for k in w.split(";") if k.strip()]
        eigene = self.server.cookie + "="
        if not any(k.startswith(eigene) and self.server.anmeldungen.gilt(k[len(eigene):]) for k in kekse):
            return self._absage("401 Unauthorized", "Bitte zuerst in der mc-Oberflaeche anmelden.")
        ziel, aufwertung = f"localhost:{self.server.ziel}", any(n.lower() == "upgrade" for n, _ in felder)
        neu = [zeilen[0], f"Host: {ziel}"]
        for n, w in felder:
            klein = n.lower()
            if klein in ("host", "cookie", "keep-alive") or (klein == "connection" and not aufwertung):
                continue
            if klein == "origin" and urlsplit(w).netloc == host:
                w = f"http://{ziel}"
            neu.append(f"{n}: {w}")
        fremde = [k for k in kekse if not k.startswith(eigene)]
        if fremde:
            neu.append("Cookie: " + "; ".join(fremde))
        if not aufwertung:
            neu.append("Connection: close")
        app = self._verbinde()
        if app is None:
            return self._absage("502 Bad Gateway", "Die App antwortet nicht. Laeuft sie noch?")
        with app:
            app.sendall("\r\n".join(neu).encode("latin-1") + b"\r\n\r\n" + rest)
            for s in (app, self.request):
                s.settimeout(60)
            offen = [app, self.request]
            while app in offen:
                bereit, _, _ = select.select(offen, [], [], 3600)
                if not bereit:
                    return
                for quelle in bereit:
                    stueck = quelle.recv(65536)
                    if stueck:
                        (self.request if quelle is app else app).sendall(stueck)
                    else:
                        offen.remove(quelle)
                        if quelle is self.request:
                            return

    def _verbinde(self):
        for host in ("127.0.0.1", "::1"):      # Vite lauscht oft nur auf ::1
            try:
                return socket.create_connection((host, self.server.ziel), timeout=5)
            except OSError:
                pass
        return None


class DurchreicheServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, adresse, ziel, cookie, anmeldungen, namen):
        if ":" in adresse[0]:
            self.address_family = socket.AF_INET6
        self.ziel, self.cookie, self.anmeldungen, self.namen = ziel, cookie, anmeldungen, namen
        super().__init__(adresse, Durchreiche)

    def handle_error(self, request, client_address):
        pass


class Apps:
    """Vergibt je laufender App einen Port gleich hinter dem der Oberflaeche."""

    def __init__(self, hosts, port, anmeldungen, namen):
        self.hosts, self.port, self.anmeldungen, self.namen = hosts, port, anmeldungen, namen
        self._offen, self._schloss = {}, threading.Lock()

    def port_fuer(self, kennung, ziel):
        with self._schloss:
            for alt in [k for k in self._offen if not mc_sitzung.lebt(os.path.join(mc_sitzung.ordner(), k))]:
                self._schliesse(alt)
            if kennung in self._offen:
                return self._offen[kennung][0]
            for port in range(self.port + 1, self.port + 20):
                if any(port == p for p, _ in self._offen.values()):
                    continue
                server = []
                try:
                    for host in self.hosts:
                        server.append(DurchreicheServer((host, port), ziel, cookie_name(self.port), self.anmeldungen, self.namen))
                except OSError:
                    for s in server:
                        s.server_close()
                    continue
                for s in server:
                    threading.Thread(target=s.serve_forever, daemon=True).start()
                self._offen[kennung] = (port, server)
                return port
        return 0

    def _schliesse(self, kennung):
        for s in self._offen.pop(kennung)[1]:
            s.shutdown()
            s.server_close()

    def ende(self):
        with self._schloss:
            for kennung in list(self._offen):
                self._schliesse(kennung)


# ------------------------------------ Server ------------------------------------

def cookie_name(port):
    return f"mc_web_{port}"


def host_ok(kopf, namen):
    """Nur IP-Adressen, localhost und ausdruecklich genannte Namen. Sonst koennte
    eine fremde Webseite ihren Namen auf diese Adresse umbiegen."""
    try:
        name = (urlsplit("//" + (kopf or "")).hostname or "").lower()
        if name == "localhost" or name in namen:
            return True
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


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
        return host_ok(self.headers.get("Host"), self.server.namen)

    def _cookie_name(self):
        return cookie_name(self.server.server_address[1])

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
                return self._sende(200, f.read(), art if art == "image/png" else art + "; charset=utf-8")
        if not teile.path.startswith("/api/"):
            return self._fehler(404, "Gibt es nicht.")
        if not self._angemeldet():
            return self._fehler(401, "Bitte anmelden.")
        if teile.path == "/api/uebersicht":
            return self._json({"sitzungen": sitzungen()})
        if teile.path == "/api/hilfe":
            return self._json(hilfe_daten())
        if teile.path == "/api/statistik":
            tage = parse_qs(teile.query).get("tage", ["7"])[0]
            return self._json({"tage": mc_verbrauch.tage(int(tage) if tage.isdigit() else 7), "preise": mc_verbrauch.preise()})
        if teile.path == "/api/ordner":
            ort = parse_qs(teile.query).get("ort", [""])[0]
            if not ort and len(self.server.projekte.wurzeln) == 1:
                ort = next(iter(self.server.projekte.wurzeln))
            try:
                liste, startbar = self.server.projekte.liste(ort), self.server.projekte.startbar(ort)
                return self._json({"ort": ort, "ordner": liste, "mehrere": len(self.server.projekte.wurzeln) > 1, "startbar": startbar,
                                   "check": mc_konf.lies(self.server.projekte.pfad(ort))[0].get("check") if startbar else None, "max_mb": self.server.max_mb})
            except (ValueError, OSError) as e:
                return self._fehler(400, str(e) if isinstance(e, ValueError) else "Dieser Ordner ist nicht lesbar.")
        if teile.path == "/api/konf":
            ort = parse_qs(teile.query).get("ort", [""])[0]
            if not self.server.projekte.startbar(ort):
                return self._fehler(400, "Bitte zuerst einen Projektordner auswaehlen.")
            return self._json(self._konf(self.server.projekte.pfad(ort)))
        m = re.fullmatch(r"/api/s/([0-9a-f-]+)/(verlauf|aenderungen|app|bild/(\d{1,6})\.png)", teile.path)
        pfad = sitzung_pfad(m.group(1)) if m else ""
        if not pfad:
            return self._fehler(404, "Diese Sitzung gibt es nicht (mehr).")
        if m.group(3):
            try:
                with open(os.path.join(pfad, "bilder", m.group(3) + ".png"), "rb") as f:
                    return self._sende(200, f.read(), "image/png")
            except OSError:
                return self._fehler(404, "Dieses Bild gibt es nicht.")
        if m.group(2) == "app":
            return self._app(pfad)
        if m.group(2) == "aenderungen":
            try:
                return self._json(aenderungen(pfad))
            except (OSError, subprocess.SubprocessError):
                return self._fehler(500, "Der Vergleich mit Git ist fehlgeschlagen.")
        return self._verlauf(pfad, parse_qs(teile.query))

    def _konf(self, pfad):
        """Die Einstellungen eines Projekts; geheime Werte verlassen den Rechner nicht."""
        werte, meldungen = mc_konf.lies(pfad)
        allgemein, felder = mc_konf.global_lesen(), []
        for name, f in mc_konf.FELDER.items():
            if f.art == "kopf":
                continue
            erbt = os.environ.get(f.umgebung) or allgemein.get(name)
            if isinstance(erbt, bool) or (f.art == "janein" and erbt is not None):
                erbt = "an" if str(erbt).lower() in mc_konf.JA else "aus"
            felder.append({"schluessel": name, "name": f.name, "hilfe": f.hilfe, "art": f.art, "wahl": f.wahl, "haupt": f.haupt,
                           "geheim": f.geheim, "gesetzt": name in werte, "wert": None if f.geheim else werte.get(name),
                           "standard": ("gesetzt" if erbt else "") if f.geheim else str(erbt if erbt is not None else f.standard)})
        offen = [] if mc_konf.vertraut(pfad, werte) else [mc_konf.FELDER[k].name or k for k in mc_konf.heikle(werte)]
        return {"felder": felder, "meldungen": meldungen, "unbestaetigt": offen}

    def _app(self, pfad):
        """Was sich im Projekt dieser Sitzung starten laesst und was davon laeuft."""
        ort = mc_sitzung.lies_json(os.path.join(pfad, "meta.json")).get("projekt") or ""
        dienste, herkunft, fehler = mc_start.lies(ort) if os.path.isdir(ort) else ([], "", "Den Projektordner gibt es nicht mehr.")
        antwort = {"dienste": dienste, "herkunft": herkunft, "fehler": fehler, "sitzung": "", "port": 0, "pfad": "",
                   "erlaubt": self.server.projekte.startbar(self.server.projekte.ort(os.path.realpath(ort)))}
        kennung, stand, laeuft = letzte_app(ort) or ("", {}, False)
        if laeuft and stand.get("app"):         # was wirklich laeuft, auch wenn mc-start.json inzwischen anders ist
            antwort["dienste"] = [{"befehl": "", **d} for d in stand["app"]]
        for d in antwort["dienste"]:
            d["antwortet"] = bool(d.get("port")) and port_offen(d["port"])
        if not laeuft:
            # Ein alter Abbruch zaehlt nicht mehr, sobald danach weitergebaut wurde.
            seither = mc_sitzung.lies_json(os.path.join(pfad, "stand.json")).get("zeit") or 0
            kaputt = stand.get("stand") not in (None, "gestoppt") and not stand.get("ok") and (stand.get("zeit") or 0) >= seither
            antwort.update(zustand="abgebrochen" if kaputt else "aus", ausgabe=kennung if kaputt else "")
        else:
            stumm = [d for d in antwort["dienste"] if d.get("port") and not d["antwortet"]]
            antwort.update(sitzung=kennung, ausgabe=kennung,
                           zustand="startet" if not stand.get("app") else "gestoert" if stumm else "laeuft")
            haupt = next((d for d in stand.get("app") or [] if d.get("oeffnen") and d.get("port")), None)
            if haupt:
                antwort.update(port=self.server.apps.port_fuer(kennung, haupt["port"]), pfad=haupt.get("pfad") or "")
        return self._json(antwort)

    def _fortsetzbar(self, pfad, b):
        """Der Projektordner, wenn sich diese beendete Sitzung fortsetzen laesst, sonst ""."""
        if b["lebt"] or b["art"] == "app" or not os.path.exists(os.path.join(pfad, "gespraech.json")):
            return ""
        ort = self.server.projekte.ort(os.path.realpath(mc_sitzung.lies_json(os.path.join(pfad, "meta.json")).get("projekt") or "/"))
        return self.server.projekte.pfad(ort) if self.server.projekte.startbar(ort) else ""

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
            b["weiter"] = bool(self._fortsetzbar(pfad, b))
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
        if urlsplit(self.path).path == "/api/hochladen":
            return self._hochladen(parse_qs(urlsplit(self.path).query))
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
        if self.path == "/api/ordner":
            try:
                return self._json({"ort": self.server.projekte.neu(str(daten.get("ort") or ""), str(daten.get("neu") or ""))})
            except (ValueError, OSError) as e:
                return self._fehler(400, str(e))
        if self.path == "/api/preis":
            try:
                mc_verbrauch.setze_preis(*(daten.get(k) for k in ("modell", "ein", "aus", "cache")))
            except (ValueError, OSError) as e:
                return self._fehler(400, str(e))
            return self._json({"ok": True})
        if self.path == "/api/konf":
            ort, werte = str(daten.get("ort") or ""), daten.get("werte")
            if not self.server.projekte.startbar(ort) or not isinstance(werte, dict):
                return self._fehler(400, "Bitte zuerst einen Projektordner auswaehlen.")
            try:
                mc_konf.aendere(self.server.projekte.pfad(ort), dict(werte))
            except (ValueError, OSError) as e:
                return self._fehler(400, str(e))
            return self._json({"ok": True})
        if self.path == "/api/start":
            return self._start(daten)
        m = re.fullmatch(r"/api/s/([0-9a-f-]+)/(senden|app|weiter|loeschen)", self.path)
        pfad = sitzung_pfad(m.group(1)) if m else ""
        if not pfad:
            return self._fehler(404, "Diese Sitzung gibt es nicht (mehr).")
        if m.group(2) == "app":
            return self._app_starten(pfad)
        if m.group(2) == "weiter":
            return self._weiter(pfad, str(daten.get("text") or "").strip(), bool(daten.get("danach")), _janein(daten.get("check")))
        if m.group(2) == "loeschen":
            with self.server.start_schloss:
                try:
                    mc_sitzung.loesche(pfad)
                except ValueError:
                    return self._fehler(409, "Diese Sitzung laeuft noch. Bitte zuerst stoppen.")
                except OSError as e:
                    return self._fehler(500, f"Loeschen fehlgeschlagen: {e.strerror}")
            return self._json({"ok": True})
        art, text = daten.get("art"), str(daten.get("text") or "")
        if art not in ("hinweis", "antwort", "pause", "weiter", "stopp", "check") or len(text) > MAX_AUFTRAG:
            return self._fehler(400, "Unbekannte Nachricht.")
        if not mc_sitzung.lebt(pfad):
            return self._fehler(409, "Dieser Lauf ist schon zu Ende.")
        if art in ("hinweis", "antwort") and not daten.get("danach") and not os.path.exists(os.path.join(pfad, "belegt.json")):
            # Ein neuer Auftrag an eine offene Sitzung: im Ordner darf kein anderer arbeiten.
            meta = mc_sitzung.lies_json(os.path.join(pfad, "meta.json"))
            if meta.get("art") != "app" and self._belegt(meta.get("projekt"), ohne=m.group(1)):
                return
        mc_sitzung.sende(pfad, art, text, str(daten.get("frage") or ""))
        self._json({"ok": True})

    def _belegt(self, projekt, ohne="", **mehr):
        """Antwortet mit dem Auftrag, der in diesem Ordner schon arbeitet. False, wenn er frei ist."""
        andere = mc_sitzung.belegung(projekt, ohne)
        if andere:
            self._json({"fehler": "In diesem Ordner arbeitet schon ein Auftrag.", "laeuft": andere[0], **mehr}, 409)
        return bool(andere)

    def _hochladen(self, frage):
        """Eine Datei als roher Anfrageinhalt, fuer einen Ordner oder eine Sitzung."""
        if not self._angemeldet():
            return self._fehler(401, "Bitte anmelden.")
        projekte, ort = self.server.projekte, frage.get("ort", [""])[0]
        sitzung = sitzung_pfad(frage.get("sitzung", [""])[0])
        if sitzung:
            ort = projekte.ort(os.path.realpath(mc_sitzung.lies_json(os.path.join(sitzung, "meta.json")).get("projekt") or "/"))
        if not projekte.startbar(ort):
            return self._fehler(403, "Dieses Projekt liegt nicht in einem freigegebenen Ordner (--ordner oder --projekt).")
        try:
            laenge = int(self.headers.get("Content-Length") or -1)
        except ValueError:
            laenge = -1
        if laenge < 0:
            return self._fehler(411, "Die Groesse der Datei fehlt.")
        if laenge > self.server.max_mb * 1_000_000:
            return self._fehler(413, f"Die Datei ist groesser als {self.server.max_mb} MB (mc_web.py --max-mb).")
        try:
            pfad = speichere_upload(projekte.pfad(ort), frage.get("name", [""])[0], self.rfile, laenge)
        except (ValueError, OSError) as e:
            return self._fehler(400, str(e))
        self._json({"pfad": pfad, "groesse": laenge})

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
        projekte = self.server.projekte
        try:
            ort = str(daten.get("ort") or "")
            if str(daten.get("neu") or "").strip():
                ort = projekte.neu(ort, str(daten["neu"]))
            if not projekte.startbar(ort):
                return self._fehler(400, "Bitte einen Ordner auswaehlen oder einen neuen Unterordner angeben.")
            if not daten.get("danach") and self._belegt(projekte.pfad(ort), ort=ort):
                return
            self._json({"id": starte_lauf(projekte.pfad(ort), auftrag, bool(daten.get("auto")), check=_janein(daten.get("check")))})
        except (ValueError, OSError) as e:
            self._fehler(400, str(e))

    def _weiter(self, pfad, auftrag, danach=False, check=None):
        if not auftrag or len(auftrag) > MAX_AUFTRAG or "\0" in auftrag:
            return self._fehler(400, "Bitte einen Auftrag eingeben.")
        with self.server.start_schloss:
            b = beschreibe(pfad)
            ort = self._fortsetzbar(pfad, b) if b else ""
            if not ort:
                return self._fehler(409, "Diese Sitzung laesst sich nicht fortsetzen.")
            if not danach and self._belegt(ort):
                return
            try:
                self._json({"id": starte_lauf(ort, auftrag, bool(b["auto"]), weiter=b["id"], check=b["check"] if check is None else check)})
            except (ValueError, OSError) as e:
                self._fehler(400, str(e))

    def _app_starten(self, pfad):
        ort = os.path.realpath(mc_sitzung.lies_json(os.path.join(pfad, "meta.json")).get("projekt") or "/")
        if not self.server.projekte.startbar(self.server.projekte.ort(ort)):
            return self._fehler(403, "Dieses Projekt liegt nicht in einem freigegebenen Ordner (--ordner oder --projekt).")
        with self.server.start_schloss:         # Doppelklick startet nicht zweimal
            laufend = laufende_app(ort)
            try:
                self._json({"id": laufend[0] if laufend else starte_lauf(ort, "", True, app=True)})
            except (ValueError, OSError) as e:
                self._fehler(400, str(e))


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, adresse, projekte, namen=(), anmeldungen=None, apps=None, max_mb=500):
        if ":" in adresse[0]:
            self.address_family = socket.AF_INET6
        super().__init__(adresse, Anfrage)
        self.start_schloss = threading.Lock()
        self.max_mb = max_mb
        self.projekte = projekte
        self.namen = {n.lower() for n in namen}
        self.anmeldungen = anmeldungen or Anmeldungen()
        self.apps = apps or Apps([adresse[0]], self.server_address[1], self.anmeldungen, self.namen)


def eigene_adressen():
    """Die Adressen dieses Rechners im Netz, fuer die Anzeige beim Start."""
    gefunden = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))          # sendet nichts, waehlt nur die Netzwerkkarte
            gefunden.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        gefunden += [i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    return [a for a in dict.fromkeys(gefunden) if not a.startswith("127.")]


def main():
    ap = argparse.ArgumentParser(description="Weboberflaeche fuer laufende mc.py-Sitzungen")
    ap.add_argument("--ordner", action="append", default=[],
                    help="Ordner, in dem Projekte gewaehlt und angelegt werden duerfen (mehrfach moeglich)")
    ap.add_argument("--projekt", action="append", default=[], help="einzelnes Projekt freigeben (mehrfach moeglich)")
    ap.add_argument("--host", action="append", default=[],
                    help="zusaetzliche Adresse, z.B. die VPN-Adresse dieses Rechners; 0.0.0.0 = ueberall im Netz "
                         "(Standard: nur 127.0.0.1)")
    ap.add_argument("--port", type=int, default=0, help="Standard: 5080")      # 5060 und 5061 sperrt Chrome
    ap.add_argument("--name", action="append", default=[], help="Rechnername, unter dem die Seite aufgerufen werden darf")
    ap.add_argument("--max-mb", type=int, default=500, help="groesste Datei beim Hochladen in MB (Standard: 500)")
    ap.add_argument("--merken", action="store_true",
                    help="Ordner, Projekte, Adressen, Port und Namen dieses Aufrufs als Standard speichern")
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
    gemerkt = mc_sitzung.lies_json(einstellungen_pfad()).get("start") or {}
    for name in ("ordner", "projekt", "host", "name", "port"):
        if not getattr(args, name):
            setattr(args, name, gemerkt.get(name) or getattr(args, name))
    args.port = args.port or 5080
    args.ordner, args.projekt = ([os.path.abspath(os.path.expanduser(p)) for p in liste] for liste in (args.ordner, args.projekt))
    for pfad in [*args.projekt, *args.ordner]:
        if not os.path.isdir(os.path.expanduser(pfad)):
            raise SystemExit(f"Diesen Ordner gibt es nicht: {pfad}")
    if not mc_sitzung.lies_json(einstellungen_pfad()).get("passwort"):
        passwort = secrets.token_urlsafe(12)
        setze_passwort(passwort)
        print(f"Dein Passwort (wird nur jetzt gezeigt): {passwort}\nEigenes setzen: python3 mc_web.py --passwort\n")
    if args.merken:
        mc_sitzung.schreibe_json(einstellungen_pfad(), {**mc_sitzung.lies_json(einstellungen_pfad()), "start": {
            n: getattr(args, n) for n in ("ordner", "projekt", "host", "name", "port")}})
        print("Gemerkt: kuenftig genuegt python3 mc_web.py")
    if not args.ordner and not args.projekt:
        print("Hinweis: ohne --ordner kannst du nur zusehen und steuern, aber keine Auftraege starten.")
    # Der eigene Rechnername ist unbedenklich, fremde Seiten koennen ihn nicht tragen.
    rechner = socket.gethostname().removesuffix(".local").lower()
    args.name = [*args.name, rechner, rechner + ".local"]
    projekte, anmeldungen = Projekte(args.projekt, args.ordner), Anmeldungen()
    server, hosts = [], list(dict.fromkeys(["127.0.0.1", *args.host]))
    if "0.0.0.0" in hosts:
        hosts = ["0.0.0.0", *(h for h in hosts if ":" in h)]      # schliesst alle IPv4-Adressen ein
    apps = Apps(hosts, args.port, anmeldungen, {n.lower() for n in args.name})
    for host in hosts:
        try:
            server.append(Server((host, args.port), projekte, args.name, anmeldungen, apps, args.max_mb))
        except OSError as e:
            raise SystemExit(f"{host}:{args.port} ist nicht nutzbar: {e}")
        for h in (["127.0.0.1", *eigene_adressen()] if host == "0.0.0.0" else [host]):
            print(f"mc im Browser: http://{f'[{h}]' if ':' in h else h}:{args.port}")
    if args.host:
        print("Achtung: im Netz erreichbar und unverschluesselt. Nur in einem Netz oder VPN nutzen, dem du vertraust, "
              "nie im Router fuers Internet freigeben.")
    for s in server[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        server[0].serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet. Laufende mc-Sitzungen laufen weiter.")


if __name__ == "__main__":
    main()
