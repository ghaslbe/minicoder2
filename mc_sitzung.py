"""mc_sitzung.py -- macht einen laufenden mc.py-Lauf von aussen lesbar und steuerbar.

Jeder Lauf bekommt einen Ordner unter ~/.mc/sitzungen/<id>/ (nur fuer den
eigenen Benutzer lesbar):

  meta.json        Projekt, Modell, Startzeit
  lebt             gesperrt, solange der Lauf lebt (sicherer als eine PID)
  belegt.json      da, solange an einem Auftrag gearbeitet oder darauf gewartet wird
  stand.json       laeuft | wartet | ansteht | pause | fertig | gestoppt, dazu die offene Frage
  verlauf.jsonl    alles, was im Terminal steht, dazu Fragen, Antworten, Bilder
  eingang/*.json   Nachrichten an den Lauf (Hinweis, Antwort, Pause, Stopp)
  bilder/*.png     Bildschirmfotos aus browser_check
  gespraech.json   das Gespraech mit dem Modell, zum spaeteren Weitermachen

Der Ordner ist die einzige Verbindung zu mc_web.py: faellt die Oberflaeche aus,
laeuft mc.py unbeeindruckt weiter. Kommandos des Modells koennen hier nicht
schreiben (Projektgrenze), es kann sich also nichts selbst freigeben.
MC_SITZUNG=0 schaltet das Mitschreiben ab.
"""
import json
import os
import re
import secrets
import shutil
import signal
import threading
import time

try:
    import fcntl
except ImportError:      # Windows: Mitlesen geht nicht, mc.py laeuft normal
    fcntl = None

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x01|\x02")
BEHALTEN = 60                      # so viele beendete Laeufe aus dem Terminal bleiben erhalten
MAX_VERLAUF = 30_000_000           # Zeichen; danach wird nicht weiter mitgeschrieben
ID_MUSTER = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")


def ordner():
    return os.path.expanduser(os.environ.get("MC_SITZUNGEN") or "~/.mc/sitzungen")


def neue_id():
    return time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)


def schreibe_json(pfad, daten):
    """Atomar: ein Leser sieht nie eine halbe Datei."""
    neu = f"{pfad}.{secrets.token_hex(4)}.neu"
    with open(os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False)
    os.replace(neu, pfad)


def lies_json(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            daten = json.load(f)
        return daten if isinstance(daten, dict) else {}
    except (OSError, ValueError):
        return {}


def lebt(pfad):
    """True, solange der Lauf seine Sperre haelt."""
    if fcntl is None:
        return False
    try:
        with open(os.path.join(pfad, "lebt")) as f:
            try:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except OSError:
                return True
            return False
    except OSError:
        return False


def ueberlappt(a, b):
    """Derselbe Ordner, oder einer liegt im anderen."""
    a, b = os.path.realpath(a or "/"), os.path.realpath(b or "/")
    return a == b or a.startswith(b.rstrip("/") + os.sep) or b.startswith(a.rstrip("/") + os.sep)


def _alle_ids():
    try:
        return [n for n in os.listdir(ordner()) if ID_MUSTER.match(n)]
    except OSError:
        return []


def belegung(projekt, ohne=""):
    """Laufende Auftraege in diesem Projektordner: erst die arbeitenden, dann
    die wartenden in ihrer Reihenfolge. Offene Sitzungen ohne Auftrag zaehlen nicht."""
    gefunden = []
    for name in _alle_ids():
        pfad = os.path.join(ordner(), name)
        b = lies_json(os.path.join(pfad, "belegt.json")) if name != ohne else None
        if not b:
            continue
        meta = lies_json(os.path.join(pfad, "meta.json"))
        if ueberlappt(meta.get("projekt"), projekt) and lebt(pfad):
            gefunden.append({"id": name, "titel": meta.get("titel") or "", "art": b.get("art"), "seit": b.get("seit") or 0})
    return sorted(gefunden, key=lambda b: (b["art"] != "arbeitet", b["seit"], b["id"]))


def sende(pfad, art, text="", frage=""):
    """Legt eine Nachricht in den Eingang eines Laufs."""
    name = f"{time.time_ns()}-{secrets.token_hex(3)}.json"
    schreibe_json(os.path.join(pfad, "eingang", name), {"art": art, "text": text, "frage": frage})


class _Antwort(Exception):
    """Unterbricht input(), sobald die Antwort aus der Oberflaeche da ist."""


class Sitzung:
    def __init__(self, projekt, modell, auto, fern="", auftrag="", app=False, weiter=False, check=None):
        """weiter=True setzt die beendete Sitzung mit der ID 'fern' fort.
        check = Check-Modus dieser Sitzung, None = laesst sich nicht umschalten."""
        os.makedirs(ordner(), mode=0o700, exist_ok=True)
        self.id = fern if ID_MUSTER.match(fern) else neue_id()
        self.pfad = os.path.join(ordner(), self.id)
        self.weiter = weiter
        self.projekt = projekt
        self._belegt, self._frei_seit = False, 0
        alt = {}
        if weiter:
            self._sperre = self._uebernimm()
            alt = lies_json(os.path.join(self.pfad, "meta.json"))
        else:
            os.mkdir(self.pfad, 0o700)
            for unter in ("eingang", "bilder"):
                os.mkdir(os.path.join(self.pfad, unter), 0o700)
            self._sperre = open(os.path.join(self.pfad, "lebt"), "w")
            fcntl.flock(self._sperre, fcntl.LOCK_EX)
        self.fern = fern = bool(fern)    # aus der Oberflaeche gestartet: kein Terminal da
        self._schloss = threading.RLock()
        self._puffer = ""
        self._laenge = 0
        self.check, self._check_neu = check, False
        self._hinweise = [auftrag] if auftrag.strip() else []
        self._antworten = {}
        self._frage = ""
        self._wartet = False       # input() laeuft und darf unterbrochen werden
        self._zeit_um = False      # die Frist der offenen Frage ist abgelaufen
        self._pause = False
        self._stopp = False
        self._stopp_neu = False
        self._ende = False
        self._bilder = max([int(n[:-4]) for n in os.listdir(os.path.join(self.pfad, "bilder")) if n[:-4].isdigit()], default=0)
        self._stand, self._tut = "laeuft", ""
        self._datei = open(os.open(os.path.join(self.pfad, "verlauf.jsonl"),
                                   os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a", encoding="utf-8")
        schreibe_json(os.path.join(self.pfad, "meta.json"), {
            **alt, **({"fortgesetzt": time.time()} if weiter else {"start": time.time()}), "id": self.id, "projekt": projekt, "modell": modell, "auto": bool(auto),
            "fern": fern, "pid": os.getpid(), "check": check,
            **({"titel": " ".join(auftrag.split())[:200]} if auftrag.strip() and not alt.get("titel") else {}),
            **({"art": "app", "titel": "App: " + os.path.basename(projekt)} if app else {})})
        if weiter:
            self.ereignis("info", text="Fortgesetzt am " + time.strftime("%d.%m.%Y um %H:%M"))
        self._setze("laeuft")
        try:
            signal.signal(signal.SIGUSR1, self._signal)
            self._signal_ok = True
        except (ValueError, AttributeError):
            self._signal_ok = False
        self._faden = threading.Thread(target=self._wache, daemon=True)
        self._faden.start()
        _aufraeumen(self.id)

    def _uebernimm(self):
        """Die Sperre einer beendeten Sitzung. Leser halten sie nur kurz; bleibt
        sie belegt, laeuft die Sitzung schon."""
        if os.path.islink(self.pfad) or not os.path.isdir(self.pfad):
            raise FileNotFoundError(self.pfad)
        sperre = open(os.path.join(self.pfad, "lebt"), "a")
        for versuch in range(40):
            try:
                fcntl.flock(sperre, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if versuch == 39:
                    sperre.close()
                    raise
                time.sleep(0.05)
        if os.path.exists(os.path.join(self.pfad, "belegt.json")):
            os.unlink(os.path.join(self.pfad, "belegt.json"))        # Rest eines Absturzes
        for name in os.listdir(os.path.join(self.pfad, "eingang")):
            os.unlink(os.path.join(self.pfad, "eingang", name))      # z.B. ein alter Stopp
        return sperre

    # ---- Immer nur ein Auftrag je Projektordner ----
    def nimm_ordner(self, warten):
        """Belegt den Projektordner fuer einen Auftrag. Arbeitet dort schon ein
        anderer Lauf: mit warten=True hinten anstellen, sonst trotzdem belegen.
        Liefert (die anderen Auftraege beim Aufruf, ob seit dem letzten eigenen
        Auftrag ein anderer Lauf hier gearbeitet hat)."""
        if self._belegt:
            return [], False
        ort, seit, zuerst, hinter = os.path.join(self.pfad, "belegt.json"), time.time(), None, None
        try:
            while True:
                with open(os.path.join(ordner(), ".ordnerwahl"), "a") as wahl:
                    fcntl.flock(wahl, fcntl.LOCK_EX)
                    andere = belegung(self.projekt, self.id)
                    zuerst = andere if zuerst is None else zuerst
                    vor = [a for a in andere if a["art"] == "arbeitet" or (a["seit"], a["id"]) < (seit, self.id)]
                    if not vor or not warten:
                        schreibe_json(ort, {"art": "arbeitet", "seit": seit})
                        break
                    if hinter is None:
                        schreibe_json(ort, {"art": "ansteht", "seit": seit})
                if vor[0]["id"] != hinter:
                    if hinter is None:
                        self.ereignis("info", text=f"Wartet auf den laufenden Auftrag in diesem Ordner: {vor[0]['titel'] or vor[0]['id']}")
                    hinter = vor[0]["id"]
                    self._setze("ansteht", hinter=vor[0]["titel"])
                time.sleep(0.5)
        except BaseException:
            self.gib_ordner_frei()
            raise
        self._belegt = True
        if hinter:
            self.ereignis("info", text="Jetzt an der Reihe")
            self._setze("laeuft")
        return zuerst, bool(hinter) or self._fremde_arbeit()

    def _fremde_arbeit(self):
        if not self._frei_seit:
            return False
        return any(n != self.id and (lies_json(os.path.join(ordner(), n, "stand.json")).get("zeit") or 0) > self._frei_seit
                   and ueberlappt(lies_json(os.path.join(ordner(), n, "meta.json")).get("projekt"), self.projekt) for n in _alle_ids())

    def gib_ordner_frei(self):
        self._belegt, self._frei_seit = False, time.time()
        try:
            os.unlink(os.path.join(self.pfad, "belegt.json"))
        except OSError:
            pass

    # ---- Gespraech, zum spaeteren Weitermachen ----
    def sichere(self, nachrichten):
        try:
            schreibe_json(os.path.join(self.pfad, "gespraech.json"), {"nachrichten": nachrichten})
        except (OSError, TypeError, ValueError):
            pass

    def gespraech(self):
        alt = lies_json(os.path.join(self.pfad, "gespraech.json")).get("nachrichten")
        return alt if isinstance(alt, list) else []

    # ---- Mitschreiben ----
    def text(self, daten):
        with self._schloss:
            self._puffer += ANSI.sub("", daten)
            if len(self._puffer) > 4000:
                self._leeren()

    def _leeren(self):
        with self._schloss:
            if self._puffer:
                stueck, self._puffer = self._puffer, ""
                self._melde({"art": "text", "text": stueck})

    def _melde(self, ereignis):
        if self._laenge > MAX_VERLAUF and ereignis["art"] == "text":
            return
        zeile = json.dumps({**ereignis, "zeit": round(time.time(), 1)}, ensure_ascii=False) + "\n"
        self._laenge += len(zeile)
        try:
            self._datei.write(zeile)
            self._datei.flush()
        except (OSError, ValueError):
            pass                   # Mitschreiben darf den Lauf nie stoppen

    def ereignis(self, art, **felder):
        with self._schloss:
            self._leeren()
            self._melde({"art": art, **felder})

    def bild(self, pfad, titel=""):
        with self._schloss:
            self._bilder += 1
            name = f"{self._bilder}.png"
        try:
            shutil.copyfile(pfad, os.path.join(self.pfad, "bilder", name))
        except OSError:
            return
        self.ereignis("bild", name=name, titel=titel)

    def tut(self, was):
        """Womit der Lauf gerade beschaeftigt ist: denkt (noch keine Antwort da) |
        text (sichtbare Antwort) | schreibt (Tool-Aufruf) | arbeitet (fuehrt aus)."""
        if self._stand == "laeuft" and was != self._tut and not self._ende:
            self._leeren()
            self._setze("laeuft", tut=was)

    def _setze(self, stand, **felder):
        self._stand, self._tut = stand, felder.get("tut", "")
        try:
            schreibe_json(os.path.join(self.pfad, "stand.json"), {"stand": stand, "zeit": time.time(), **felder})
        except OSError:
            pass

    # ---- Eingang ----
    def _wache(self):
        while not self._ende:
            time.sleep(0.25)
            self._leeren()
            self._eingang()

    def _eingang(self):
        ort = os.path.join(self.pfad, "eingang")
        try:
            namen = sorted(n for n in os.listdir(ort) if n.endswith(".json"))
        except OSError:
            return
        for name in namen:
            post = lies_json(os.path.join(ort, name))
            try:
                os.unlink(os.path.join(ort, name))
            except OSError:
                continue
            art, text = post.get("art"), str(post.get("text") or "")
            with self._schloss:
                if art == "hinweis" and text.strip():
                    self._hinweise.append(text.strip())
                    self.ereignis("nachricht", text=text.strip())
                elif art == "antwort" and post.get("frage") and post["frage"] == self._frage:
                    self._antworten[self._frage] = text
                    if self._wartet and self._signal_ok:
                        os.kill(os.getpid(), signal.SIGUSR1)
                elif art == "check" and self.check is not None and text in ("an", "aus"):
                    self.setze_check(text == "an")
                    self._check_neu = True
                elif art == "pause":
                    self._pause = True
                elif art == "weiter":
                    self._pause = False
                elif art == "stopp":
                    self._pause = False
                    self._stopp = self._stopp_neu = True
                    self.ereignis("info", text="Stopp angefordert")
                    if self._signal_ok:
                        os.kill(os.getpid(), signal.SIGUSR1)

    def _signal(self, nummer, rahmen):
        if self._stopp_neu:
            # Wie Ctrl-C im Terminal. Nicht SIGINT selbst: das ist in Laeufen,
            # die eine Shell im Hintergrund gestartet hat, oft abgeschaltet.
            self._stopp_neu = False
            raise KeyboardInterrupt
        if self._wartet and (self._zeit_um or self._frage in self._antworten):
            self._wartet = False
            raise _Antwort()

    def _klingeln(self, kennung):
        with self._schloss:
            if self._wartet and self._frage == kennung:
                self._zeit_um = True
                os.kill(os.getpid(), signal.SIGUSR1)

    # ---- Stellen, an denen mc.py nachfragt ----
    def eingabe(self, prompt, art, text="", frist=0, wahl=()):
        """Wie input(), nur dass die Antwort auch aus der Oberflaeche kommen darf.
        art: freigabe | frage | plan | auftrag. Mit frist (Sekunden) kommt None
        zurueck, wenn bis dahin niemand geantwortet hat. wahl: Vorschlaege."""
        if frist and not self.fern and not self._signal_ok:
            return None            # input() liesse sich nicht unterbrechen
        with self._schloss:
            if art == "auftrag" and self._hinweise:
                # Kam nach dem letzten Schritt noch etwas: gilt als naechster Auftrag.
                return self.hinweise()
            self._stopp = False
            kennung = self._frage = secrets.token_hex(6)
        klar = text or ANSI.sub("", prompt).strip()
        bis = time.time() + frist if frist else 0
        mehr = {**({"wahl": list(wahl)} if wahl else {}), **({"bis": bis} if bis else {})}
        self.ereignis("frage", frage=kennung, typ=art, text=klar, **mehr)
        self._setze("wartet", frage=kennung, typ=art, text=klar, **mehr)
        self._zeit_um = False
        wecker = None
        antwort = None
        try:
            if self.fern:
                while kennung not in self._antworten and not (bis and time.time() > bis):
                    time.sleep(0.1)
                    if art == "auftrag":
                        with self._schloss:
                            if self._hinweise:
                                self._antworten[kennung] = self.hinweise()
            else:
                try:
                    self._wartet = True
                    if bis:
                        wecker = threading.Timer(frist, self._klingeln, (kennung,))
                        wecker.daemon = True
                        wecker.start()
                    if kennung in self._antworten:      # schneller als das Terminal
                        raise _Antwort()
                    antwort = input(prompt)
                except _Antwort:
                    print()
                finally:
                    self._wartet = False
            with self._schloss:
                antwort = self._antworten.pop(kennung, None) if antwort is None else antwort
                if antwort is None and bis:
                    self.ereignis("info", text="Keine Antwort, mc entscheidet selbst")
                    return None
                antwort = antwort or ""
            self.ereignis("antwort", frage=kennung, text=antwort)
            return antwort
        finally:
            if wecker:
                wecker.cancel()
            with self._schloss:
                self._frage = ""
                self._antworten.clear()
            self._setze("laeuft")

    def hinweise(self):
        """Holt die seit dem letzten Mal eingetroffenen Hinweise ab."""
        with self._schloss:
            alle, self._hinweise = self._hinweise, []
        return "\n\n".join(alle)

    def hat_hinweise(self):
        return bool(self._hinweise)

    def zwischen_schritten(self):
        """Haelt hier an, solange pausiert ist."""
        if not self._pause:
            return
        self.ereignis("info", text="Pause")
        self._setze("pause")
        while self._pause:
            time.sleep(0.2)
        self.ereignis("info", text="Weiter")
        self._setze("laeuft")

    def _merke(self, **felder):
        with self._schloss:         # Titel und Schalter kommen aus verschiedenen Faeden
            ort = os.path.join(self.pfad, "meta.json")
            schreibe_json(ort, {**lies_json(ort), **felder})

    def setze_check(self, an):
        """Haelt den Check-Modus dieser Sitzung fest, damit die Oberflaeche ihn zeigt."""
        if self.check is None or an == self.check:
            return
        self.check = an
        try:
            self._merke(check=an)
        except OSError:
            pass
        self.ereignis("info", text="Gründlich prüfen " + ("eingeschaltet" if an else "ausgeschaltet"))

    def neuer_check(self):
        """Der in der Oberflaeche umgeschaltete Modus, einmalig; sonst None."""
        with self._schloss:
            neu, self._check_neu = self._check_neu, False
        return self.check if neu else None

    def titel(self, text):
        if not lies_json(os.path.join(self.pfad, "meta.json")).get("titel"):
            self._merke(titel=" ".join(text.split())[:200])
        self.ereignis("auftrag", text=text)

    def app(self, dienste):
        """Die App laeuft und ist erreichbar (mc.py --start)."""
        self._setze("laeuft", app=dienste)

    def gestoppt(self):
        return self._stopp

    def ende(self, ok=None):
        if self._ende:
            return
        self._ende = True
        self._leeren()
        self.gib_ordner_frei()
        self._setze("gestoppt" if self._stopp else "fertig", ok=ok)
        try:
            self._sperre.close()
        except OSError:
            pass


class Mitschrift:
    """Haengt sich vor stdout/stderr und gibt alles auch an die Sitzung."""

    def __init__(self, strom, sitzung):
        self._strom, self._sitzung = strom, sitzung

    def write(self, daten):
        self._sitzung.text(daten)
        return self._strom.write(daten)

    def __getattr__(self, name):
        return getattr(self._strom, name)


def loesche(pfad):
    """Entfernt eine beendete Sitzung mit allem, was sie mitgeschrieben hat. Das
    Projekt bleibt unberuehrt."""
    if os.path.islink(pfad) or not ID_MUSTER.match(os.path.basename(pfad)) or lebt(pfad):
        raise ValueError("Diese Sitzung laeuft noch.")
    weg = os.path.join(os.path.dirname(pfad), ".weg-" + os.path.basename(pfad))
    os.rename(pfad, weg)           # sofort aus der Liste, nie halb geloescht sichtbar
    shutil.rmtree(weg)


def _aufraeumen(eigene):
    """Entfernt die aeltesten beendeten Laeufe; nur Ordner mit unserem Namensmuster.
    Gespraeche aus der Oberflaeche bleiben, bis der Nutzer sie selbst loescht."""
    try:
        alle = sorted(n for n in os.listdir(ordner()) if ID_MUSTER.match(n) and n != eigene)
    except OSError:
        return
    metas = {n: lies_json(os.path.join(ordner(), n, "meta.json")) for n in alle}
    alle = [n for n in alle if not metas[n].get("fern") or metas[n].get("art") == "app"]
    for name in alle[:-BEHALTEN]:
        pfad = os.path.join(ordner(), name)
        if not os.path.islink(pfad) and not lebt(pfad):
            shutil.rmtree(pfad, ignore_errors=True)


def starte(projekt, modell, auto, app=False, check=None):
    """Liefert eine Sitzung oder None (abgeschaltet, nicht moeglich)."""
    if fcntl is None or os.environ.get("MC_SITZUNG", "1").lower() in ("0", "false", "aus", "off", "no", "nein"):
        return None
    try:
        return Sitzung(projekt, modell, auto, fern=os.environ.pop("MC_FERN", ""),
                       auftrag=os.environ.pop("MC_FERN_AUFTRAG", ""), app=app, check=check,
                       weiter=bool(os.environ.pop("MC_FERN_WEITER", "")))
    except OSError:
        return None
