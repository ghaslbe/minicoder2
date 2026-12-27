"""mc_konf.py -- Einstellungen je Projekt: die Datei mc.json im Projektordner.

  {"model": "qwen4-coder", "max_steps": 80, "check": true}

Gleiches Format und gleiche Schluessel wie in ~/.mc.json. Rangfolge:
Kommandozeile > Umgebungsvariable > mc.json > ~/.mc.json > eingebauter Standard.

Eine mc.json kann mit einem fremden Projekt kommen oder vom Modell geschrieben
sein. Was Daten umlenken oder Schutz abschalten kann (Endpunkt, Schluessel,
Internet an …), gilt deshalb erst, wenn der Nutzer genau diese Werte einmal
bestaetigt hat; gemerkt wird das ausserhalb des Projekts in ~/.mc/vertraut.json.
"""
import difflib
import hashlib
import json
import os
import re
import secrets
import sys

DATEI = "mc.json"
JA, NEIN = ("1", "true", "yes", "ja", "an", "on"), ("0", "false", "no", "nein", "aus", "off")


class Feld:
    def __init__(self, umgebung, art, name="", hilfe="", standard="", wahl=(), heikel=None, haupt=False, geheim=False):
        self.umgebung, self.art, self.name, self.hilfe, self.standard = umgebung, art, name, hilfe, standard
        self.wahl, self.haupt, self.geheim = wahl, haupt, geheim
        # heikel: None = nie, "immer", oder der eine Wert, der eine Bestaetigung braucht
        self.heikel = heikel


FELDER = {
    "model": Feld("MC_MODEL", "text", "Modell", haupt=True),
    "base_url": Feld("MC_BASE_URL", "adresse", "Endpunkt", "Adresse des Modell-Servers, endet meist auf /v1", "http://localhost:1234/v1", heikel="immer", haupt=True),
    "api_key": Feld("MC_API_KEY", "text", "API-Schlüssel", heikel="immer", haupt=True, geheim=True),
    "max_steps": Feld("MC_MAX_STEPS", "zahl", "Schritte höchstens", "Sicherung gegen Endlosschleifen", "40", haupt=True),
    "check": Feld("MC_CHECK", "janein", "Vor dem Abschluss testen", standard="aus", haupt=True),
    "think": Feld("MC_THINK", "janein", "Nachdenken erlauben", standard="an", haupt=True),
    "net": Feld("MC_NET", "janein", "Internet für Kommandos", "Wird zum Installieren von Bibliotheken gebraucht", "an", heikel=True, haupt=True),
    "web": Feld("MC_WEB", "janein", "Fremde Webseiten öffnen", standard="aus", heikel=True, haupt=True),
    "tool_mode": Feld("MC_TOOL_MODE", "wahl", "Werkzeug-Modus", standard="text", wahl=("text", "native")),
    "vision": Feld("MC_VISION", "wahl", "Bilder ansehen", standard="auto", wahl=("auto", "1", "0")),
    "context_length": Feld("MC_CONTEXT_LENGTH", "zahl", "Kontextfenster", "In Token", "32768"),
    "keep_context": Feld("MC_KEEP_CONTEXT", "zahl", "Schritte ungekürzt behalten", standard="3"),
    "max_tokens_per_call": Feld("MC_MAX_TOKENS", "zahl", "Token je Antwort", standard="4000"),
    "max_tokens_growth": Feld("MC_MAX_TOKENS_GROWTH", "zahl", "Token-Zuwachs", "Faktor, wenn eine Antwort abgeschnitten wurde", "8"),
    "max_steps_growth": Feld("MC_MAX_STEPS_GROWTH", "komma", "Schritt-Zuwachs", "Faktor, solange es vorangeht", "2"),
    "finish_grace_steps": Feld("MC_FINISH_GRACE_STEPS", "zahl", "Zugabe beim Abschluss", standard="3"),
    "thinking_budget": Feld("MC_THINKING_BUDGET", "zahl", "Token zum Nachdenken", standard="0"),
    "temperature": Feld("MC_TEMPERATURE", "komma", "Temperatur"),
    "frequency_penalty": Feld("MC_FREQUENCY_PENALTY", "komma", "Wiederholungsstrafe"),
    "fence": Feld("MC_FENCE", "janein", "Text-Protokoll mit Blöcken", standard="an"),
    "analyse": Feld("MC_ANALYSE", "janein", "Erst analysieren", standard="aus"),
    "verbose": Feld("MC_VERBOSE", "janein", "Ausführliche Ausgabe", standard="aus"),
    "ask_timeout": Feld("MC_ASK_TIMEOUT", "zahl", "Auf Antworten warten", "In Sekunden, beim selbstständigen Arbeiten; 0 = nie fragen", "300"),
    "stall_timeout": Feld("MC_STALL_TIMEOUT", "zahl", "Geduld ohne Antwort", "In Sekunden", "150"),
    "max_reply_chars": Feld("MC_MAX_REPLY_CHARS", "zahl", "Zeichen je Antwort", standard="40000"),
    "provider": Feld("MC_PROVIDER", "text", "Anbieter", "Nur OpenRouter"),
    "sandbox": Feld("MC_SANDBOX", "janein", "Projektgrenze durchsetzen", standard="an", heikel=False),
    "proxy": Feld("MC_PROXY", "text", "Proxy", heikel="immer"),
    "ca_bundle": Feld("MC_CA_BUNDLE", "text", "CA-Zertifikat", heikel="immer"),
    "browser": Feld("MC_BROWSER", "text", "Browser", "Pfad, oder aus", heikel="immer"),
    "headers": Feld("MC_HEADERS", "kopf", heikel="immer", geheim=True),
}
# Zugangsdaten gehoeren zu ihrem Endpunkt und wandern nie zu einem anderen.
ZUGANG = ("api_key", "headers", "provider")


def _wert(name, roh):
    """Der gepruefte Wert; wirft ValueError mit einer verstaendlichen Meldung."""
    feld = FELDER[name]
    if feld.art == "kopf":
        if isinstance(roh, dict) or isinstance(roh, str):
            return roh
        raise ValueError("erwartet ein Objekt oder Text")
    if isinstance(roh, (dict, list)) or roh is None:
        raise ValueError("erwartet einen einzelnen Wert")
    text = str(roh).strip()
    if "\n" in text or "\r" in text or "\0" in text:
        raise ValueError("darf keinen Zeilenumbruch enthalten")
    if feld.art == "janein":
        if text.lower() in JA + NEIN:
            return text.lower() in JA
        raise ValueError("erwartet ja oder nein")
    if feld.art == "zahl":
        if re.fullmatch(r"\d{1,9}", text):
            return int(text)
        raise ValueError("erwartet eine ganze Zahl")
    if feld.art == "komma":
        if re.fullmatch(r"-?\d{1,6}([.,]\d{1,6})?", text):
            return float(text.replace(",", "."))
        raise ValueError("erwartet eine Zahl")
    if feld.art == "wahl":
        if text.lower() in feld.wahl:
            return text.lower()
        raise ValueError("erwartet " + ", ".join(feld.wahl))
    if feld.art == "adresse" and not re.match(r"https?://[^\s/]+", text):
        raise ValueError("erwartet eine Adresse mit http:// oder https://")
    if not text:
        raise ValueError("ist leer")
    return text


def zerlege(inhalt):
    """(Werte, Meldungen) aus dem Text einer mc.json."""
    try:
        daten = json.loads(inhalt.lstrip("\ufeff"))
    except ValueError as e:
        return {}, [f"{DATEI} ist kein gueltiges JSON und wird ignoriert: {e}"]
    if not isinstance(daten, dict):
        return {}, [f"{DATEI} muss ein JSON-Objekt enthalten: {{\"model\": \"...\"}}"]
    meldungen = []
    werte = {}
    for k, v in daten.items():
        name = str(k).strip().lower().replace("-", "_")
        if name not in FELDER:
            nah = difflib.get_close_matches(name, FELDER, 1)
            meldungen.append(f"{DATEI}: unbekannte Einstellung \"{k}\"" + (f", meintest du \"{nah[0]}\"?" if nah else ""))
            continue
        try:
            werte[name] = _wert(name, v)
        except ValueError as e:
            meldungen.append(f"{DATEI}: {name} {e}")
    return werte, meldungen


def lies(ordner):
    """(Werte, Meldungen) der mc.json in diesem Ordner; ({}, []) ohne Datei."""
    pfad = os.path.join(ordner, DATEI)
    if not os.path.lexists(pfad):
        return {}, []
    if os.path.islink(pfad) or not os.path.isfile(pfad):
        return {}, [f"{DATEI} ist keine gewoehnliche Datei und wird ignoriert"]
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            return zerlege(f.read(200_000))
    except OSError as e:
        return {}, [f"{DATEI} ist nicht lesbar: {e}"]


def hat_geheimes(ordner):
    return any(FELDER[k].geheim for k in lies(ordner)[0])


def heikle(werte):
    return {k: v for k, v in werte.items() if FELDER[k].heikel == "immer"
            or (isinstance(FELDER[k].heikel, bool) and v is FELDER[k].heikel)}


# ------------------------------ Bestaetigung ------------------------------

def _vertraut_pfad():
    basis = os.environ.get("MC_SITZUNGEN")
    return os.path.join(os.path.dirname(basis.rstrip("/")) if basis else os.path.expanduser("~/.mc"), "vertraut.json")


def _abdruck(werte):
    return hashlib.sha256(json.dumps(heikle(werte), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _vertraut():
    try:
        with open(_vertraut_pfad(), encoding="utf-8") as f:
            daten = json.load(f)
        return daten if isinstance(daten, dict) else {}
    except (OSError, ValueError):
        return {}


def vertraut(ordner, werte):
    return not heikle(werte) or _vertraut().get(os.path.realpath(ordner)) == _abdruck(werte)


def vertraue(ordner, werte):
    pfad = _vertraut_pfad()
    os.makedirs(os.path.dirname(pfad), mode=0o700, exist_ok=True)
    _schreibe(pfad, json.dumps({**_vertraut(), os.path.realpath(ordner): _abdruck(werte)}, indent=1), 0o600)


def _schreibe(pfad, text, rechte):
    neu = f"{pfad}.{secrets.token_hex(4)}.neu"
    with open(os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_EXCL, rechte), "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(neu, pfad)


def zeige(name, wert):
    if FELDER[name].geheim:
        return "(verborgen)"
    return ("ja" if wert else "nein") if isinstance(wert, bool) else str(wert)


# ------------------------------ Anwenden ------------------------------

def global_lesen():
    pfad = os.environ.get("MC_CONFIG") or os.path.expanduser("~/.mc.json")
    try:
        with open(pfad, encoding="utf-8") as f:
            daten = json.load(f)
        return daten if isinstance(daten, dict) else {}
    except (OSError, ValueError):
        return {}


def ordner_aus(argv):
    """--dir/-C aus den Argumenten, sonst das aktuelle Verzeichnis."""
    ordner = "."
    for i, a in enumerate(argv):
        if a in ("--dir", "-C") and i + 1 < len(argv):
            ordner = argv[i + 1]
        elif a.startswith("--dir="):
            ordner = a[6:]
        elif a.startswith("-C") and len(a) > 2:
            ordner = a[2:]
    return ordner


def ergaenze(konfig, argv, frage=None):
    """(Konfiguration mit mc.json, Meldungen, uebernommene Schluessel). frage(text)
    -> bool fragt den Nutzer; ohne sie bleibt Unbestaetigtes unbeachtet.
    Veraendert MC_API_KEY/MC_HEADERS nur, wenn das Projekt den Endpunkt wechselt."""
    ordner = ordner_aus(argv)
    werte, meldungen = lies(ordner)
    if not werte:
        return konfig, meldungen, []
    if any(a == "--base-url" or a.startswith("--base-url=") for a in argv) or os.environ.get("MC_BASE_URL"):
        # Der Endpunkt ist von aussen vorgegeben: die Zugangsdaten des Projekts
        # gehoeren zu dessen eigenem Endpunkt und gehen nicht dorthin.
        werte = {k: v for k, v in werte.items() if k not in ("base_url", *ZUGANG)}
    if not vertraut(ordner, werte):
        heikel = heikle(werte)
        liste = "\n".join(f"  {k} = {zeige(k, v)}" for k, v in heikel.items())
        if frage and frage(f"Die {DATEI} in diesem Projekt will Folgendes einstellen:\n{liste}"):
            vertraue(ordner, werte)
        else:
            werte = {k: v for k, v in werte.items() if k not in heikel}
            meldungen.append(f"{DATEI}: nicht bestaetigt und deshalb ignoriert: {', '.join(heikel)}. Zum Bestaetigen mc.py "
                             "einmal im Terminal in diesem Projekt starten oder die Einstellungen in mc_web speichern.")
    fertig = dict(konfig)
    if "base_url" in werte and str(werte["base_url"]).rstrip("/") != str(konfig.get("base_url") or "").rstrip("/"):
        weg = []
        for k in ZUGANG:
            if k not in werte:
                # beide Quellen leeren, nicht nur die erste gefundene
                da = [fertig.pop(k, None), os.environ.pop(FELDER[k].umgebung, None)]
                weg += [k] if any(da) else []
        if weg:
            meldungen.append(f"{DATEI} nennt einen eigenen Endpunkt: dein sonstiger Zugang ({', '.join(weg)}) wird dort nicht mitgeschickt.")
    fertig.update(werte)
    return fertig, meldungen, sorted(werte)


def frage_im_terminal(text):
    try:
        return input(text + "\nUebernehmen? Wird fuer genau diese Werte gemerkt. [j/N] ").strip().lower() in ("j", "ja", "y", "yes")
    except (EOFError, KeyboardInterrupt):
        print()
        return False


def fuer_programm(konfig, argv):
    """ergaenze() fuer mc.py und po.py: gefragt wird nur, wenn jemand am Terminal sitzt."""
    return ergaenze(konfig, argv, frage_im_terminal if sys.stdin.isatty() and sys.stderr.isatty() else None)


def umgebung_fuer(ordner, umgebung):
    """Umgebung fuer einen aus der Oberflaeche gestarteten Lauf: was das Projekt
    selbst festlegt, soll nicht von den Variablen des Webservers verdeckt werden."""
    werte, _ = lies(ordner)
    if not vertraut(ordner, werte):
        werte = {k: v for k, v in werte.items() if k not in heikle(werte)}
    namen = set(werte) | (set(ZUGANG) if "base_url" in werte else set())
    return {k: v for k, v in umgebung.items() if k not in {FELDER[n].umgebung for n in namen}}


# ------------------------------ Bearbeiten ------------------------------

def aendere(ordner, neu):
    """Setzt Werte (None = entfernen) in der mc.json, laesst alles andere
    stehen und bestaetigt das Ergebnis: der Nutzer hat es selbst
    eingegeben. Wirft ValueError bei ungueltigen Werten."""
    for k, v in neu.items():
        if k not in FELDER or FELDER[k].art == "kopf":
            raise ValueError(f"Unbekannte Einstellung: {k}")
        if v is not None:
            try:
                neu[k] = _wert(k, v)
            except ValueError as e:
                raise ValueError(f"{FELDER[k].name}: {e}") from None
    pfad = os.path.join(ordner, DATEI)
    if os.path.islink(pfad):
        raise ValueError(f"{DATEI} ist ein Verweis und wird nicht geaendert.")
    daten = {}
    if os.path.exists(pfad):
        with open(pfad, encoding="utf-8", errors="replace") as f:
            try:
                daten = json.loads(f.read().lstrip("\ufeff"))
            except ValueError:
                daten = None
        if not isinstance(daten, dict):
            raise ValueError(f"{DATEI} ist kein gueltiges JSON-Objekt. Bitte von Hand reparieren.")
    daten = {k: v for k, v in daten.items() if str(k).lower().replace("-", "_") not in neu}
    daten.update({k: v for k, v in neu.items() if v is not None})
    text = json.dumps(daten, indent=2, ensure_ascii=False) + "\n"
    werte, _ = zerlege(text)
    geheim = any(FELDER[k].geheim for k in werte)
    if geheim:
        _aus_git_heraushalten(ordner)
    _schreibe(pfad, text, 0o600 if geheim else 0o644)
    vertraue(ordner, werte)
    return werte


def _aus_git_heraushalten(ordner):
    """Eine mc.json mit Schluessel darf nicht in einen Commit geraten."""
    pfad = os.path.join(ordner, ".gitignore")
    if os.path.islink(pfad):
        raise ValueError(".gitignore ist ein Verweis; der Schluessel wird so nicht gespeichert.")
    alt = ""
    if os.path.exists(pfad):
        with open(pfad, encoding="utf-8", errors="replace") as f:
            alt = f.read()
    if DATEI not in alt.split():
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(("" if not alt or alt.endswith("\n") else "\n") + DATEI + "\n")


def schuetze_schluessel(ordner):
    """Vor jedem Lauf: auch eine von Hand geschriebene mc.json mit Schluessel
    aus Git heraushalten. Liefert eine Warnung, falls sie schon drin ist."""
    if not hat_geheimes(ordner) or not os.path.isdir(os.path.join(ordner, ".git")):
        return ""
    try:
        _aus_git_heraushalten(ordner)
    except (OSError, ValueError):
        pass
    import subprocess
    r = subprocess.run(["git", "-c", "core.fsmonitor=false", "ls-files", "--", DATEI], cwd=ordner, capture_output=True, text=True)
    return (f"{DATEI} enthaelt Zugangsdaten und ist bereits in Git. Nimm sie mit \"git rm --cached {DATEI}\" heraus."
            if r.returncode == 0 and r.stdout.strip() else "")
