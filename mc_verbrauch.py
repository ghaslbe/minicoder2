"""Tagesstatistik: was mc.py und po.py an das Modell senden und von ihm bekommen.

Jede Anfrage haengt eine Zeile an ~/.mc/verbrauch/JJJJ-MM-TT.jsonl an, mit den
Zahlen, die der Modell-Server selbst meldet. Inhalte stehen dort nie. Gelesen
wird das von mc_web.py und von `mc.py --statistik [TAGE]`.
"""
import datetime
import json
import os
import time

import mc_sitzung

SUMMEN = ("anfragen", "gesendet", "cache", "empfangen", "sekunden", "kosten")
_gelesen = {}       # Datei -> ((Zeit, Groesse), Tageswerte); vergangene Tage aendern sich nicht mehr


def ordner():
    return os.path.join(os.path.dirname(mc_sitzung.ordner().rstrip("/")), "verbrauch")


def merke(modell, projekt, usage, sekunden, lauf=""):
    """Eine beantwortete Anfrage. Darf einen Lauf nie stoeren, deshalb ohne Fehler nach aussen."""
    if os.environ.get("MC_SITZUNG") == "0":
        return
    try:
        zahl = lambda w: w if isinstance(w, (int, float)) and w > 0 else 0
        zeile = {"zeit": round(time.time(), 1), "modell": str(modell or ""), "projekt": os.path.basename(str(projekt or "").rstrip("/")),
                 "gesendet": zahl(usage.get("prompt_tokens")), "empfangen": zahl(usage.get("completion_tokens")),
                 "cache": zahl((usage.get("prompt_tokens_details") or {}).get("cached_tokens")),
                 "sekunden": round(zahl(sekunden), 2), "kosten": zahl(usage.get("cost")), "lauf": lauf}
        os.makedirs(ordner(), mode=0o700, exist_ok=True)
        pfad = os.path.join(ordner(), time.strftime("%Y-%m-%d") + ".jsonl")
        fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:                                # ein einziges write: mehrere Laeufe schreiben gleichzeitig
            os.write(fd, (json.dumps({k: w for k, w in zeile.items() if w}, ensure_ascii=False) + "\n").encode())
        finally:
            os.close(fd)
    except (OSError, AttributeError, TypeError, ValueError):
        pass


def _leer():
    return dict.fromkeys(SUMMEN, 0)


def _dazu(ziel, zeile):
    ziel["anfragen"] += 1
    for k in SUMMEN[1:]:
        ziel[k] += zeile.get(k) or 0


def _tag(name):
    pfad = os.path.join(ordner(), name + ".jsonl")
    leer = {"tag": name, **_leer(), "laeufe": 0, "projekte": [], "modelle": []}
    try:
        st = os.stat(pfad)
        marke = (st.st_mtime_ns, st.st_size)
        if _gelesen.get(pfad, (None,))[0] == marke:
            return _gelesen[pfad][1]
        with open(pfad, encoding="utf-8", errors="replace") as f:
            zeilen = f.readlines()
    except OSError:
        return leer
    laeufe, projekte, modelle = set(), {}, {}
    for text in zeilen:
        try:
            z = json.loads(text)
        except ValueError:
            continue
        if not isinstance(z, dict):
            continue
        _dazu(leer, z)
        _dazu(projekte.setdefault(z.get("projekt") or "ohne Projekt", _leer()), z)
        _dazu(modelle.setdefault((z.get("modell") or "unbekannt").split("/")[-1], _leer()), z)
        if z.get("lauf"):
            laeufe.add(z["lauf"])
    ordne = lambda d: sorted(({"name": n, **w} for n, w in d.items()), key=lambda w: -(w["gesendet"] + w["empfangen"]))
    tag = {**leer, "laeufe": len(laeufe), "projekte": ordne(projekte), "modelle": ordne(modelle)}
    _gelesen[pfad] = (marke, tag)
    return tag


def _preisdatei():
    return os.path.join(os.path.dirname(ordner()), "preise.json")


def preise():
    """Vergleichspreise in Dollar je 1 Mio. Token: {Modell: {"ein", "aus", "cache"}}.
    "cache" fehlt, wenn Eingabe aus dem Zwischenspeicher so viel kostet wie neue."""
    alle = mc_sitzung.lies_json(_preisdatei())
    return {m: p for m, p in alle.items() if isinstance(p, dict)} if isinstance(alle, dict) else {}


def setze_preis(modell, ein, aus, cache=None):
    """Ohne ein und aus wird der Preis entfernt. ValueError bei Unsinn."""
    alle, modell = preise(), str(modell or "").split("/")[-1].strip()
    if not modell:
        raise ValueError("Bitte ein Modell angeben.")
    if ein is None and aus is None:
        alle.pop(modell, None)
    else:
        werte = {"ein": ein, "aus": aus, **({} if cache is None else {"cache": cache})}
        if not all(type(w) in (int, float) and 0 <= w <= 10000 for w in werte.values()):
            raise ValueError("Preise bitte als Zahl in Dollar je 1 Mio. Token angeben.")
        alle[modell] = werte
    os.makedirs(os.path.dirname(_preisdatei()), mode=0o700, exist_ok=True)
    mc_sitzung.schreibe_json(_preisdatei(), alle)


def _gespart(w, p, rabatt=True):
    """Was diese Token zum Vergleichspreis gekostet haetten, None ohne Preis.
    rabatt=False: als haette der Anbieter keine Eingabe wiedererkannt."""
    if not p:
        return None
    aus_cache = p.get("cache", p["ein"]) if rabatt else p["ein"]
    return ((w["gesendet"] - w["cache"]) * p["ein"] + w["cache"] * aus_cache + w["empfangen"] * p["aus"]) / 1e6


def tage(anzahl):
    """Die letzten Tage bis heute, auch leere, der aelteste zuerst. "gespart" ist
    None, solange fuer kein Modell des Tages ein Vergleichspreis eingetragen ist."""
    heute, alle, p = datetime.date.today(), [], preise()
    for n in range(max(1, min(int(anzahl), 366)) - 1, -1, -1):
        t = _tag((heute - datetime.timedelta(n)).isoformat())
        modelle = [{**m, "gespart": _gespart(m, p.get(m["name"])), "gespart_voll": _gespart(m, p.get(m["name"]), rabatt=False)}
                   for m in t["modelle"]]
        bekannt = [m for m in modelle if m["gespart"] is not None]
        alle.append({**t, "modelle": modelle, **{k: sum(m[k] for m in bekannt) if bekannt else None for k in ("gespart", "gespart_voll")}})
    return alle


def _kurz(n):
    for teiler, wort in ((1e9, " Mrd."), (1e6, " Mio.")):
        if n >= teiler:
            return f"{n / teiler:.1f}".replace(".", ",") + wort
    return f"{int(n):,}".replace(",", ".")


def dauer(sekunden):
    m = round(sekunden / 60)
    return f"{m // 60} Std {m % 60} Min" if m >= 60 else f"{m} Min" if m else f"{round(sekunden)} s"


def _datum(tag):
    return ".".join(reversed(tag.split("-")))


def _dollar(n):
    return f"{n:,.2f}".translate(str.maketrans(",.", ".,")) + " $"


def drucke(anzahl=7):
    alle = [t for t in tage(anzahl) if t["anfragen"]]
    if not alle:
        print("Noch keine Zahlen. Ab jetzt wird jede Anfrage an das Modell gezaehlt.")
        return
    gespart = any(t["gespart"] is not None for t in alle)
    print(f"{'Tag':<11}{'Laeufe':>7}{'Anfragen':>10}{'gesendet':>12}{'neu gelesen':>13}{'empfangen':>12}{'Modellzeit':>16}" + (f"{'gespart':>12}" if gespart else ""))
    for t in alle:
        print(f"{_datum(t['tag']):<11}{t['laeufe']:>7}{_kurz(t['anfragen']):>10}{_kurz(t['gesendet']):>12}"
              f"{_kurz(t['gesendet'] - t['cache']):>13}{_kurz(t['empfangen']):>12}{dauer(t['sekunden']):>16}" + (f"{_dollar(t['gespart'] or 0):>12}" if gespart else ""))
    if gespart:
        summe, voll = (sum(t[k] or 0 for t in alle) for k in ("gespart", "gespart_voll"))
        print(f"\nZusammen {_dollar(summe)} gespart gegenueber den eingetragenen Preisen, ohne Strom.")
        if voll - summe >= 0.005:
            print(f"Ohne Cache-Rabatt waeren es {_dollar(voll)}: wenn der Anbieter wiederholte Eingabe nie "
                  f"wiedererkennt\nund alles voll berechnet. Real laege es dazwischen.")
    letzter = alle[-1]
    print(f"\n{_datum(letzter['tag'])} nach Projekt:")
    for p in letzter["projekte"][:10]:
        print(f"  {p['name'][:32]:<33}{_kurz(p['gesendet']):>11} gesendet {_kurz(p['empfangen']):>10} empfangen")
