"""mc_sitzung.py und mc_web.py: mitlesen, steuern, und wer das darf."""
import http.client
import json
import os
import subprocess
import sys
import threading
import time

import pytest

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WURZEL)
import mc_sitzung  # noqa: E402
import mc_start  # noqa: E402
import mc_verbrauch  # noqa: E402
import mc_web  # noqa: E402

pytestmark = pytest.mark.skipif(mc_sitzung.fcntl is None, reason="nur POSIX")


@pytest.fixture
def heim(tmp_path, monkeypatch):
    monkeypatch.setenv("MC_SITZUNGEN", str(tmp_path / "mc" / "sitzungen"))
    return tmp_path


def warte(bedingung, sek=8):
    ende = time.time() + sek
    while time.time() < ende:
        wert = bedingung()
        if wert:
            return wert
        time.sleep(0.03)
    raise AssertionError("Zeit abgelaufen")


def stand(s):
    return mc_sitzung.lies_json(os.path.join(s.pfad, "stand.json"))


# ------------------------------ Sitzung ------------------------------

def test_sitzung_schreibt_mit_und_erkennt_das_ende(heim):
    s = mc_sitzung.Sitzung("/p", "m", False, fern=mc_sitzung.neue_id())
    s.text("\x1b[31mrot\x1b[0m und ")
    s.text("weiter\n")
    s.ereignis("info", text="x")
    ereignisse, bis, _ = mc_web.verlauf(s.pfad, 0)
    assert "".join(e["text"] for e in ereignisse if e["art"] == "text") == "rot und weiter\n"
    assert mc_web.verlauf(s.pfad, bis)[0] == []
    assert mc_sitzung.lebt(s.pfad) and os.stat(s.pfad).st_mode & 0o077 == 0
    s.ende(ok=True)
    assert not mc_sitzung.lebt(s.pfad) and stand(s)["stand"] == "fertig"


def test_stand_sagt_ob_das_modell_denkt_schreibt_oder_mc_arbeitet(heim, monkeypatch):
    import mc
    s = mc_sitzung.Sitzung(str(heim), "m", True)
    gesehen = []

    class Antwort:
        status = 200
        __enter__ = lambda self: self
        __exit__ = lambda self, *a: False

        def __iter__(self):
            for delta in ({"reasoning_content": "hm"}, {"content": "Ich lese."}, {"content": " Gleich."},
                          {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "run", "arguments": "{}"}}]}):
                gesehen.append(stand(s).get("tut"))
                yield b"data: " + json.dumps({"choices": [{"delta": delta}]}).encode()
            gesehen.append(stand(s).get("tut"))
            yield b"data: [DONE]"

    monkeypatch.setattr(mc, "SITZUNG", s)
    monkeypatch.setattr(mc, "build_opener", lambda: type("O", (), {"open": lambda self, req, timeout=0: Antwort()})())
    try:
        mc._chat_once([{"role": "user", "content": "hi"}], "m", tools=[])
        assert gesehen == ["denkt", "denkt", "text", "text", "schreibt"]
        assert stand(s)["tut"] == "arbeitet" and stand(s)["stand"] == "laeuft"
    finally:
        s.ende(ok=True)
    s.tut("denkt")                       # nach dem Ende aendert sich nichts mehr
    assert stand(s)["stand"] == "fertig"


def test_antwort_nur_auf_die_offene_frage(heim):
    s = mc_sitzung.Sitzung("/p", "m", False, fern=mc_sitzung.neue_id())
    mc_sitzung.sende(s.pfad, "antwort", "ja", "alte-frage")      # vor der Frage: zaehlt nicht
    erg = []
    faden = threading.Thread(target=lambda: erg.append(s.eingabe("? ", "freigabe", "Schreiben?")))
    faden.start()
    frage = warte(lambda: stand(s).get("frage"))
    mc_sitzung.sende(s.pfad, "antwort", "ja", "falsch")
    time.sleep(0.6)
    assert not erg
    mc_sitzung.sende(s.pfad, "antwort", "nimm Port 5030", frage)
    faden.join(5)
    assert erg == ["nimm Port 5030"] and stand(s)["stand"] == "laeuft"
    s.ende()


def test_hinweis_pause_und_spaeter_hinweis_als_auftrag(heim):
    s = mc_sitzung.Sitzung("/p", "m", False, fern=mc_sitzung.neue_id(), auftrag="Erster")
    assert s.eingabe("", "auftrag") == "Erster"
    mc_sitzung.sende(s.pfad, "hinweis", "Nimm Blau")
    warte(s.hat_hinweise)
    assert s.hinweise() == "Nimm Blau" and not s.hat_hinweise()
    mc_sitzung.sende(s.pfad, "pause")
    warte(lambda: s._pause)
    faden = threading.Thread(target=s.zwischen_schritten)
    faden.start()
    warte(lambda: stand(s)["stand"] == "pause")
    mc_sitzung.sende(s.pfad, "weiter")
    faden.join(5)
    assert not faden.is_alive() and stand(s)["stand"] == "laeuft"
    s.ende()


def test_aufraeumen_laesst_fremdes_und_lebendes_stehen(heim, monkeypatch):
    monkeypatch.setattr(mc_sitzung, "BEHALTEN", 1)
    alt = [mc_sitzung.Sitzung("/p", "m", False, fern=f"2020010{i}-000000-aaaaaa") for i in range(1, 5)]
    fremd = os.path.join(mc_sitzung.ordner(), "meine-notizen")
    os.mkdir(fremd)
    for s in alt[1:]:
        s.ende()
        meta = os.path.join(s.pfad, "meta.json")
        mc_sitzung.schreibe_json(meta, {**mc_sitzung.lies_json(meta), "fern": False})
    eigen = mc_sitzung.Sitzung("/p", "m", False, fern="20190101-000000-aaaaaa")
    eigen.ende()
    neu = mc_sitzung.Sitzung("/p", "m", False)
    assert os.path.isdir(alt[0].pfad), "laufende Sitzung geloescht"
    assert not os.path.isdir(alt[1].pfad) and not os.path.isdir(alt[2].pfad)
    assert os.path.isdir(alt[3].pfad) and os.path.isdir(fremd)
    assert os.path.isdir(eigen.pfad), "Gespraech aus der Oberflaeche von selbst geloescht"
    neu.ende()
    alt[0].ende()


TERMINAL = """
import sys; sys.path.insert(0, %r)
import mc_sitzung
s = mc_sitzung.Sitzung("/p", "m", False)
print("ID", s.id, flush=True)
try:
    print("ANTWORT", s.eingabe("Frage? ", "freigabe"), flush=True)
    import time; time.sleep(20)
except KeyboardInterrupt:
    print("STOPP", s.gestoppt(), flush=True)
"""


@pytest.mark.parametrize("weg", ["web", "terminal"])
def test_lauf_im_terminal_nimmt_beide_antworten_und_laesst_sich_stoppen(heim, weg):
    # SIGINT ist hier abgeschaltet wie bei Hintergrund-Laeufen einer Shell.
    p = subprocess.Popen(["/bin/sh", "-c", 'trap "" INT; exec "$0" -c "$1"', sys.executable, TERMINAL % WURZEL],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ))
    try:
        pfad = os.path.join(mc_sitzung.ordner(), p.stdout.readline().split()[1])
        frage = warte(lambda: mc_sitzung.lies_json(os.path.join(pfad, "stand.json")).get("frage"))
        time.sleep(0.2)
        if weg == "web":
            mc_sitzung.sende(pfad, "antwort", "ja-web", frage)
        else:
            p.stdin.write("ja-terminal\n")
            p.stdin.flush()
        zeile = p.stdout.readline()
        while "ANTWORT" not in zeile:
            zeile = p.stdout.readline()
        assert f"ja-{weg}" in zeile
        mc_sitzung.sende(pfad, "stopp")
        assert "STOPP True" in p.stdout.readline()
    finally:
        p.kill()
        p.wait()


# ------------------------------ Server ------------------------------

@pytest.fixture
def web(heim):
    (heim / "projekte" / "alpha").mkdir(parents=True)
    (heim / "projekte" / ".geheim").mkdir()
    (heim / "projekte" / "verweis").symlink_to("/etc")
    mc_web.setze_passwort("richtig-und-lang")
    server = mc_web.Server(("127.0.0.1", 0), mc_web.Projekte([], [str(heim / "projekte")]), ["mac.example"])
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def ruf(weg, daten=None, keks="", **kopf):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        kopf = {k.replace("_", "-"): v for k, v in kopf.items()}
        if keks:
            kopf["Cookie"] = keks
        if daten is not None:
            kopf.setdefault("X-MC", "1")
        c.request("GET" if daten is None else "POST", weg, daten if daten is None or isinstance(daten, bytes) else json.dumps(daten), kopf)
        r = c.getresponse()
        inhalt = r.read()
        c.close()
        return r.status, (json.loads(inhalt) if "json" in r.getheader("Content-Type") else inhalt), r
    ruf.server = server
    yield ruf
    server.shutdown()
    server.server_close()


def anmelden(web):
    code, _, r = web("/api/anmelden", {"passwort": "richtig-und-lang"})
    assert code == 200
    keks = r.getheader("Set-Cookie")
    assert "HttpOnly" in keks and "SameSite=Strict" in keks
    return keks.split(";")[0]


def test_ohne_anmeldung_geht_nichts(web):
    s = mc_sitzung.Sitzung("/p", "m", False)
    for weg in ("/api/uebersicht", f"/api/s/{s.id}/verlauf", f"/api/s/{s.id}/aenderungen", f"/api/s/{s.id}/bild/1.png"):
        assert web(weg)[0] == 401, weg
        assert web(weg, keks="mc_web_1=falsch")[0] == 401, weg
    for weg in ("/api/start", f"/api/s/{s.id}/senden"):
        assert web(weg, {"art": "stopp"})[0] == 401, weg
    assert os.listdir(os.path.join(s.pfad, "eingang")) == []
    s.ende()


def test_fremde_seiten_und_fremde_namen_abgewiesen(web):
    keks = anmelden(web)
    assert web("/api/uebersicht", keks=keks, Host="boese.example")[0] == 403
    assert web("/api/uebersicht", keks=keks, Host="mac.example:5080")[0] == 200
    assert web("/api/start", {}, keks=keks, Origin="http://boese.example")[0] == 403
    assert web("/api/start", {}, keks=keks, X_MC="0")[0] == 403
    kopf = web("/")[2]
    assert "script-src 'self'" in kopf.getheader("Content-Security-Policy")


def test_durchprobieren_wird_gebremst(web):
    codes = [web("/api/anmelden", {"passwort": f"falsch{i}"})[0] for i in range(6)]
    assert codes == [401] * 5 + [429]
    assert web("/api/anmelden", {"passwort": "richtig-und-lang"})[0] == 429


def test_abmelden_macht_den_keks_wertlos(web):
    keks = anmelden(web)
    assert web("/api/uebersicht", keks=keks)[0] == 200
    web("/api/abmelden", {}, keks=keks)
    assert web("/api/uebersicht", keks=keks)[0] == 401


def test_nur_freigegebene_ordner_und_keine_pfade(web, heim, monkeypatch):
    gestartet = []
    monkeypatch.setattr(mc_web, "starte_lauf", lambda *a, **k: gestartet.append(a) or "x")
    (heim / "projekte" / "alpha" / "innen").mkdir()
    keks = anmelden(web)
    d = web("/api/ordner", keks=keks)[1]
    assert d["ort"] == "projekte" and d["ordner"] == ["alpha"] and not d["startbar"]
    assert web("/api/ordner?ort=projekte/alpha", keks=keks)[1]["ordner"] == ["innen"]
    for ort in ("/etc", "projekte/..", "projekte/../..", "projekte//etc", "projekte/verweis", "projekte/.geheim", "fremd"):
        assert web("/api/ordner?ort=" + ort, keks=keks)[0] == 400, ort
        assert web("/api/start", {"ort": ort, "auftrag": "tu was"}, keks=keks)[0] == 400, ort
        assert web("/api/start", {"ort": ort, "neu": "x", "auftrag": "tu was"}, keks=keks)[0] == 400, ort
    for neu in ("../raus", "a/b", "alpha", ".punkt", "-rf"):
        assert web("/api/start", {"ort": "projekte", "neu": neu, "auftrag": "tu was"}, keks=keks)[0] == 400, neu
    assert web("/api/start", {"ort": "projekte", "auftrag": "tu was"}, keks=keks)[0] == 400      # der Sammelordner selbst
    assert not gestartet
    wurzel = os.path.realpath(heim / "projekte")
    assert web("/api/start", {"ort": "projekte/alpha/innen", "auftrag": "a"}, keks=keks)[0] == 200
    assert web("/api/start", {"ort": "projekte", "neu": "./tetris", "auftrag": "b"}, keks=keks)[0] == 200
    assert gestartet == [(wurzel + "/alpha/innen", "a", False), (wurzel + "/tetris", "b", False)]
    assert os.path.isdir(wurzel + "/tetris")
    for weg in ("/api/s/../../verlauf", "/mc.py", "/../mc_web.py", "/api/s/20200101-000000-aaaaaa/verlauf"):
        assert web(weg, keks=keks)[0] == 404, weg


def test_verlauf_bild_und_steuern(web, tmp_path):
    keks = anmelden(web)
    s = mc_sitzung.Sitzung("/p/alpha", "x/muse", False, fern=mc_sitzung.neue_id())
    s.titel("Baue etwas")
    (tmp_path / "b.png").write_bytes(b"PNG")
    s.bild(str(tmp_path / "b.png"), "Start")
    code, d, _ = web(f"/api/s/{s.id}/verlauf", keks=keks)
    assert code == 200 and [e["art"] for e in d["ereignisse"]] == ["auftrag", "bild"] and d["sitzung"]["modell"] == "muse"
    assert web(f"/api/s/{s.id}/bild/1.png", keks=keks)[1] == b"PNG"
    assert web(f"/api/s/{s.id}/senden", {"art": "loeschen"}, keks=keks)[0] == 400
    assert web(f"/api/s/{s.id}/senden", {"art": "hinweis", "text": "Blau"}, keks=keks)[0] == 200
    warte(s.hat_hinweise)
    s.ende(ok=True)
    assert web(f"/api/s/{s.id}/senden", {"art": "hinweis", "text": "zu spaet"}, keks=keks)[0] == 409


# ------------------------------ App starten ------------------------------

def schreibe(ort, **dateien):
    for name, text in dateien.items():
        ziel = ort / name.replace("__", "/").replace("_", ".")
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text(text)


def test_start_wird_erkannt(tmp_path):
    schreibe(tmp_path, backend__app_py="app = Flask(__name__)\napp.run(port=5001)", frontend__package_json='{"scripts":{"dev":"vite"}}',
             frontend__vite_config_js="server: { port: 5174 }")
    (tmp_path / "backend/.venv/bin").mkdir(parents=True)
    (tmp_path / "backend/.venv/bin/python").write_text("")
    dienste, herkunft, fehler = mc_start.lies(str(tmp_path))
    assert (herkunft, fehler) == ("erkannt", "")
    assert [(d["befehl"], d["port"], d["oeffnen"]) for d in dienste] == [
        ("cd backend && .venv/bin/python app.py", 5001, False), ("cd frontend && npm run dev", 5174, True)]


@pytest.mark.parametrize("inhalt", ["{", "[]", '{"dienste":[]}', '{"dienste":[{"name":"a","befehl":""}]}',
                                    '{"dienste":[{"name":"a","befehl":"x","port":80}]}',
                                    '{"dienste":[{"name":"a","befehl":"x","port":4000},{"name":"b","befehl":"y","port":4000}]}'])
def test_kaputte_startbeschreibung_wird_erklaert(tmp_path, inhalt):
    (tmp_path / "mc-start.json").write_text(inhalt)
    dienste, _, fehler = mc_start.lies(str(tmp_path))
    assert not dienste and "mc-start.json" in fehler


def freier_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


APP = """
import http.server
class A(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        t = repr(dict(self.headers)).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(t))); self.end_headers(); self.wfile.write(t)
http.server.HTTPServer(("127.0.0.1", %d), A).serve_forever()
"""


def test_app_laeuft_hinter_der_anmeldung_und_endet_mit_stopp(web, heim):
    port = freier_port()
    ort = heim / "projekte" / "alpha"
    (ort / "dienst.py").write_text(APP % port)
    (ort / "mc-start.json").write_text(json.dumps({"dienste": [{"name": "web", "befehl": "python3 dienst.py", "port": port}]}))
    bau = mc_sitzung.Sitzung(os.path.realpath(ort), "m", False)
    keks = anmelden(web)
    d = web(f"/api/s/{bau.id}/app", keks=keks)[1]
    assert d["erlaubt"] and not d["sitzung"] and d["dienste"][0]["port"] == port
    assert d["zustand"] == "aus" and not d["dienste"][0]["antwortet"]
    kennung = web(f"/api/s/{bau.id}/app", {}, keks=keks)[1]["id"]
    assert web(f"/api/s/{bau.id}/app", {}, keks=keks)[1]["id"] == kennung, "zweimal gestartet"
    tor = warte(lambda: web(f"/api/s/{bau.id}/app", keks=keks)[1]["port"], 20)
    d = web(f"/api/s/{bau.id}/app", keks=keks)[1]
    assert d["zustand"] == "laeuft" and d["ausgabe"] == kennung and d["dienste"][0]["antwortet"]

    def hole(**kopf):
        c = http.client.HTTPConnection("127.0.0.1", tor, timeout=10)
        c.request("GET", "/", headers=kopf)
        r = c.getresponse()
        return r.status, r.read().decode()
    assert hole()[0] == 401
    assert hole(Cookie=keks.split("=")[0] + "=falsch")[0] == 401
    assert hole(Cookie=keks, Host="boese.example")[0] == 403
    code, kopf = hole(Cookie=keks + "; eigenes=1")
    assert code == 200 and "eigenes=1" in kopf and keks.split("=", 1)[1] not in kopf, "Anmeldung an die App verraten"
    assert f"localhost:{port}" in kopf
    assert web(f"/api/s/{kennung}/senden", {"art": "stopp"}, keks=keks)[0] == 200
    warte(lambda: not mc_sitzung.lebt(os.path.join(mc_sitzung.ordner(), kennung)), 15)
    import mc
    assert not mc._port_offen(port), "App laeuft nach dem Stopp weiter"
    assert web(f"/api/s/{bau.id}/app", keks=keks)[1]["zustand"] == "aus", "gewollt beendet ist kein Abbruch"
    bau.ende()


def test_app_zustand_nennt_abbruch_und_stummen_dienst(web, heim):
    port, ort = freier_port(), heim / "projekte" / "alpha"
    (ort / "mc-start.json").write_text(json.dumps({"dienste": [{"name": "web", "befehl": "python3 dienst.py", "port": port}]}))
    bau, keks = mc_sitzung.Sitzung(os.path.realpath(ort), "m", False), anmelden(web)
    zustand = lambda: web(f"/api/s/{bau.id}/app", keks=keks)[1]
    app = mc_sitzung.Sitzung(os.path.realpath(ort), "", True, app=True)
    assert zustand()["zustand"] == "startet"
    app.app([{"name": "web", "port": port, "oeffnen": True, "pfad": ""}])
    d = zustand()
    assert d["zustand"] == "gestoert" and d["dienste"][0]["name"] == "web" and not d["dienste"][0]["antwortet"]
    app.ende(ok=False)
    d = zustand()
    assert d["zustand"] == "abgebrochen" and d["ausgabe"] == app.id and not d["sitzung"]
    time.sleep(0.01)
    bau._setze("laeuft")
    assert zustand()["zustand"] == "aus", "nach neuem Bauen zaehlt der alte Abbruch nicht mehr"
    bau.ende()


def test_app_nur_in_freigegebenen_ordnern(web, tmp_path):
    fremd = mc_sitzung.Sitzung(str(tmp_path), "m", False)
    keks = anmelden(web)
    assert web(f"/api/s/{fremd.id}/app", keks=keks)[1]["erlaubt"] is False
    assert web(f"/api/s/{fremd.id}/app", {}, keks=keks)[0] == 403
    fremd.ende()


def test_startregel_nur_wo_sie_gebraucht_wird(tmp_path, monkeypatch):
    import mc
    monkeypatch.chdir(tmp_path)
    assert "mc-start.json" not in mc.system_prompt(True)
    (tmp_path / "mc-start.json").write_text("{}")
    assert "mc-start.json" in mc.system_prompt(True)


# ------------------------------ Dateien hochladen ------------------------------

def lade_hoch(web, keks, name, inhalt, ort="projekte/alpha", **kopf):
    from urllib.parse import quote
    return web(f"/api/hochladen?ort={quote(ort)}&name={quote(name)}", inhalt, keks=keks, **kopf)


def test_hochladen_jeder_art_ohne_ueberschreiben(web, heim):
    keks = anmelden(web)
    ziel = heim / "projekte" / "alpha" / "uploads"
    roh = bytes(range(256)) * 9000
    assert lade_hoch(web, keks, "Umsätze 2026.csv", b"a;b\n1;2\n")[1]["pfad"] == "uploads/Umsätze 2026.csv"
    assert lade_hoch(web, keks, "Umsätze 2026.csv", roh)[1]["pfad"] == "uploads/Umsätze 2026-2.csv"
    assert lade_hoch(web, keks, "leer.xyz", b"")[0] == 200
    assert (ziel / "Umsätze 2026.csv").read_bytes() == b"a;b\n1;2\n" and (ziel / "Umsätze 2026-2.csv").read_bytes() == roh
    assert (ziel / ".gitignore").read_text() == "*\n"
    assert not [n for n in os.listdir(ziel) if n.startswith(".teil")]


def test_hochladen_bleibt_im_ordner(web, heim):
    keks = anmelden(web)
    alpha = heim / "projekte" / "alpha"
    for name, wird in (("../../x.sh", "x.sh"), ("/etc/passwd", "passwd"), ("..\\..\\y.txt", "y.txt"), (".gitignore", "gitignore"),
                       ("-rf", "rf"), ("a\nb.txt", "ab.txt")):
        assert lade_hoch(web, keks, name, b"1")[1]["pfad"] == "uploads/" + wird, name
    for name in ("", "..", "/", "..."):
        assert lade_hoch(web, keks, name, b"1")[0] == 400, name
    assert len(lade_hoch(web, keks, "ä" * 400 + ".csv", b"1")[1]["pfad"].encode()) < 200
    for ort in ("projekte", "projekte/..", "projekte/verweis", "/etc"):
        assert lade_hoch(web, keks, "x", b"1", ort=ort)[0] == 403, ort
    (alpha / "innen").mkdir()
    (alpha / "innen" / "uploads").symlink_to(heim)
    assert lade_hoch(web, keks, "x", b"1", ort="projekte/alpha/innen")[0] == 400
    assert not (heim / "x").exists()


def test_hochladen_nur_angemeldet_und_begrenzt(web, heim, monkeypatch):
    assert lade_hoch(web, "", "x.csv", b"1")[0] == 401
    keks = anmelden(web)
    assert lade_hoch(web, keks, "x.csv", b"1", X_MC="0")[0] == 403
    monkeypatch.setattr(web.server, "max_mb", 0)
    assert lade_hoch(web, keks, "x.csv", b"1")[0] == 413
    assert not (heim / "projekte" / "alpha" / "uploads").exists()


def test_abgebrochene_uebertragung_hinterlaesst_nichts(tmp_path):
    import io
    ort = os.path.realpath(tmp_path)
    with pytest.raises(ValueError):
        mc_web.speichere_upload(ort, "x.csv", io.BytesIO(b"nur ein Teil"), 5000)
    assert os.listdir(os.path.join(ort, "uploads")) == [".gitignore"]


def test_mc_liest_binaerdateien_nicht_als_text(tmp_path, monkeypatch):
    import mc
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(mc, "PROJECT_ROOT", os.path.realpath(tmp_path))
    for name, inhalt, wort in (("t.xlsx", b"PK\3\4\0\0", "zipfile"), ("b.jpg", b"\xff\xd8\xff\xe0abc", "browser_check"),
                               ("r.pdf", b"%PDF-1.7 abc", "run"), ("u.csv", "a;ä".encode("utf-16"), "utf-16")):
        (tmp_path / name).write_bytes(inhalt)
        ok, text = mc.do_read_file({"path": name})
        assert ok and wort in text and "keine Textdatei" in text, name
    (tmp_path / "n.csv").write_bytes("a;ä\n".encode("latin-1"))
    assert "a;" in mc.do_read_file({"path": "n.csv"})[1]


def test_einstellungen_je_ordner_ohne_schluessel_zu_verraten(web, heim, monkeypatch):
    monkeypatch.setenv("MC_CONFIG", str(heim / "global.json"))
    (heim / "global.json").write_text(json.dumps({"model": "ueberall", "api_key": "global-geheim"}))
    ort = heim / "projekte" / "alpha"
    assert web("/api/konf?ort=projekte/alpha")[0] == 401
    keks = anmelden(web)
    for schlecht in ("projekte", "projekte/..", "projekte/verweis"):
        assert web("/api/konf?ort=" + schlecht, keks=keks)[0] == 400
        assert web("/api/konf", {"ort": schlecht, "werte": {"model": "x"}}, keks=keks)[0] == 400
    assert web("/api/konf", {"ort": "projekte/alpha", "werte": {"model": "m", "api_key": "projekt-geheim"}}, keks=keks)[0] == 200
    d = web("/api/konf?ort=projekte/alpha", keks=keks)[1]
    felder = {f["schluessel"]: f for f in d["felder"]}
    assert felder["model"]["wert"] == "m" and felder["model"]["standard"] == "ueberall" and felder["api_key"]["gesetzt"]
    assert "geheim" not in json.dumps(d).replace('"geheim": ', "") and not d["unbestaetigt"]
    assert web("/api/konf", {"ort": "projekte/alpha", "werte": {"max_steps": "x"}}, keks=keks)[0] == 400
    (ort / "mc.json").write_text(json.dumps({"web": True}))
    assert web("/api/konf?ort=projekte/alpha", keks=keks)[1]["unbestaetigt"] == ["Fremde Webseiten öffnen"]


def test_ueberall_im_netz_und_gemerkter_start(heim):
    port = freier_port()
    (heim / "projekte").mkdir()
    befehl = [sys.executable, "-u", os.path.join(WURZEL, "mc_web.py")]
    for zusatz in (["--host", "0.0.0.0", "--port", str(port), "--ordner", str(heim / "projekte"), "--merken"], []):
        p = subprocess.Popen(befehl + zusatz, stdout=subprocess.PIPE, text=True, env=dict(os.environ))
        try:
            zeile = p.stdout.readline()
            while "mc im Browser" not in zeile:
                assert zeile, "Server ist nicht gestartet"
                zeile = p.stdout.readline()
            for adresse in ["127.0.0.1", *mc_web.eigene_adressen()[:1]]:
                c = http.client.HTTPConnection(adresse, port, timeout=5)
                c.request("GET", "/api/uebersicht")
                assert c.getresponse().status == 401, adresse
        finally:
            p.terminate()
            p.wait()
    vorher = mc_sitzung.lies_json(mc_web.einstellungen_pfad())
    mc_web.setze_passwort("ein neues Passwort")
    assert mc_sitzung.lies_json(mc_web.einstellungen_pfad())["start"] == vorher["start"], "Passwortwechsel vergisst den Start"


# ------------------------------ Weitermachen und loeschen ------------------------------

def test_sitzung_fortsetzen_behaelt_alles_und_vergisst_den_alten_stopp(heim, tmp_path):
    s = mc_sitzung.Sitzung("/p", "alt", True, fern="20260101-000000-abcdef")
    s.titel("Erster Auftrag")
    s.sichere([{"role": "user", "content": "hallo"}])
    (tmp_path / "b.png").write_bytes(b"x")
    s.bild(str(tmp_path / "b.png"))
    with pytest.raises(OSError):
        mc_sitzung.Sitzung("/p", "m", True, fern=s.id, weiter=True)
    s.ende()
    mc_sitzung.sende(s.pfad, "stopp")
    n = mc_sitzung.Sitzung("/p", "neu", True, fern=s.id, weiter=True, auftrag="weiter so")
    time.sleep(0.4)
    assert n.pfad == s.pfad and not n.gestoppt() and n.eingabe("", "auftrag") == "weiter so"
    n.titel("Zweiter Auftrag")
    n.bild(str(tmp_path / "b.png"))
    n.ende()
    meta = mc_sitzung.lies_json(os.path.join(n.pfad, "meta.json"))
    assert meta["titel"] == "Erster Auftrag" and meta["modell"] == "neu" and meta["fortgesetzt"] >= meta["start"]
    assert n.gespraech() == [{"role": "user", "content": "hallo"}] and sorted(os.listdir(os.path.join(n.pfad, "bilder"))) == ["1.png", "2.png"]
    texte = [e.get("text") for e in mc_web.verlauf(n.pfad, 0)[0] if e["art"] == "auftrag"]
    assert texte == ["Erster Auftrag", "Zweiter Auftrag"]
    with pytest.raises(OSError):
        mc_sitzung.Sitzung("/p", "m", True, fern="20260101-000000-ffffff", weiter=True)


def test_weitermachen_und_loeschen_ueber_die_oberflaeche(web, heim, monkeypatch):
    ort = heim / "projekte" / "alpha"
    (ort / "behalten.txt").write_text("x")
    s = mc_sitzung.Sitzung(str(ort), "m", True, fern=mc_sitzung.neue_id())
    weg = f"/api/s/{s.id}/"
    assert web(weg + "loeschen", {})[0] == 401 and web(weg + "weiter", {"text": "x"})[0] == 401
    keks = anmelden(web)
    assert web(weg + "loeschen", {}, keks=keks)[0] == 409, "laufende Sitzung geloescht"
    s.ende()
    assert not web(weg + "verlauf", keks=keks)[1]["sitzung"]["weiter"], "ohne Gespraech nichts zum Fortsetzen"
    s.sichere([{"role": "user", "content": "a"}])
    assert web(weg + "verlauf", keks=keks)[1]["sitzung"]["weiter"]
    gestartet = []
    monkeypatch.setattr(mc_web, "starte_lauf", lambda *a, **k: gestartet.append((a, k)) or s.id)
    assert web(weg + "weiter", {"text": " "}, keks=keks)[0] == 400
    assert web(weg + "weiter", {"text": "los"}, keks=keks)[1] == {"id": s.id}
    assert web(weg + "weiter", {"text": "los", "check": True}, keks=keks)[0] == 200
    assert gestartet == [((os.path.realpath(ort), "los", True), {"weiter": s.id, "check": c}) for c in (None, True)]
    fremd = mc_sitzung.Sitzung("/etc", "m", True)
    fremd.sichere([])
    fremd.ende()
    assert web(f"/api/s/{fremd.id}/weiter", {"text": "los"}, keks=keks)[0] == 409
    assert web(weg + "loeschen", {}, keks=keks)[0] == 200
    assert not os.path.exists(s.pfad) and (ort / "behalten.txt").exists() and os.path.isdir(fremd.pfad)
    assert web(weg + "verlauf", keks=keks)[0] == 404


# ------------------------------ Rueckfragen und Annahmen ------------------------------

@pytest.fixture
def frager(heim, monkeypatch):
    import mc
    monkeypatch.setattr(mc, "AUTO_YES", True, raising=False)
    monkeypatch.setattr(mc, "FRAGEN", [])
    monkeypatch.setattr(mc, "OFFENE_FRAGEN", [])
    s = mc_sitzung.Sitzung("/p", "m", True, fern=mc_sitzung.neue_id())
    monkeypatch.setattr(mc, "SITZUNG", s)
    yield mc, s
    s.ende()


def test_selbststaendiger_lauf_fragt_und_nimmt_den_vorschlag(frager):
    mc, s = frager
    def antworten():
        st = warte(lambda: stand(s).get("frage") and stand(s))
        assert st["wahl"] == ["Nur ich", "Team"] and st["bis"] > time.time() + 200
        mc_sitzung.sende(s.pfad, "antwort", "2", st["frage"])
    f = threading.Thread(target=antworten)
    f.start()
    assert mc.do_ask({"question": "Fuer wen?", "options": ["Nur ich", "Team", " "]}) == (True, "Antwort des Nutzers: Team")
    f.join()
    assert not mc.OFFENE_FRAGEN and "QUESTIONS:" in mc.system_prompt(False)


def test_ohne_antwort_geht_es_weiter_und_die_annahme_steht_am_ende(frager, monkeypatch, capsys):
    mc, s = frager
    monkeypatch.setattr(mc, "ASK_TIMEOUT", 1)
    beginn = time.time()
    assert "Keine Antwort" in mc.do_ask({"question": "Fuer wen?"})[1] and 0.9 < time.time() - beginn < 4
    assert stand(s)["stand"] == "laeuft"
    monkeypatch.setattr(mc, "ASK_TIMEOUT", 0)
    assert "niemand" in mc.do_ask({"question": "Und was noch?"})[1] and "QUESTIONS:" not in mc.system_prompt(False)
    mc._zeige_annahmen({"assumptions": ["Nur eine Person"]})
    text = capsys.readouterr().out
    assert "Das habe ich angenommen" in text and "• Nur eine Person" in text
    assert "selbst entschieden: Fuer wen?" in text and "selbst entschieden: Und was noch?" in text


def test_lauf_ohne_nutzer_wartet_nie(monkeypatch, capsys):
    import mc
    monkeypatch.setattr(mc, "AUTO_YES", True, raising=False)
    monkeypatch.setattr(mc, "SITZUNG", None)
    monkeypatch.setattr(sys, "stdin", open(os.devnull))
    assert "niemand" in mc.do_ask({"question": "Fuer wen?"})[1]
    mc.OFFENE_FRAGEN.clear()


FRIST = """
import sys; sys.path.insert(0, %r)
import mc_sitzung
s = mc_sitzung.Sitzung("/p", "m", True)
print("ERGEBNIS", s.eingabe("Frage? ", "frage", "F", 1), s.eingabe("Frage? ", "frage", "F", 30), flush=True)
"""


def test_frist_unterbricht_auch_die_eingabe_im_terminal(heim):
    p = subprocess.Popen([sys.executable, "-c", FRIST % WURZEL], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ))
    time.sleep(1.8)
    aus, _ = p.communicate("spaet\n", timeout=10)
    assert "ERGEBNIS None spaet" in aus


def test_symbol_auch_vor_der_anmeldung(web):
    for weg, art, anfang in (("/icon.svg", "image/svg+xml", b"<svg"), ("/icon.png", "image/png", b"\x89PNG"), ("/favicon.ico", "image/png", b"\x89PNG")):
        code, inhalt, r = web(weg)
        assert code == 200 and inhalt.startswith(anfang) and r.getheader("Content-Type").startswith(art)


# ------------------------------ Ein Auftrag je Ordner ------------------------------

def test_auftraege_im_selben_ordner_nacheinander(heim):
    ids = [f"2026010{i}-000000-aaaaaa" for i in range(1, 6)]
    a, b, c = (mc_sitzung.Sitzung(p, "m", True, fern=i, auftrag="Auftrag " + i[7]) for p, i in zip(("/p", "/p", "/p/unter"), ids))
    anders, offen = mc_sitzung.Sitzung("/p2", "m", True, fern=ids[3]), mc_sitzung.Sitzung("/p", "m", True, fern=ids[4])
    assert a.nimm_ordner(True) == ([], False) and anders.nimm_ordner(True) == ([], False)
    folge = []
    def nimm(s, name):
        s.nimm_ordner(True)
        folge.append(name)
    f1 = threading.Thread(target=nimm, args=(b, "b"))
    f1.start()
    warte(lambda: stand(b).get("stand") == "ansteht")
    assert stand(b)["hinter"] == "Auftrag 1"
    f2 = threading.Thread(target=nimm, args=(c, "c"))
    f2.start()
    warte(lambda: stand(c).get("stand") == "ansteht")
    assert [x["id"] for x in mc_sitzung.belegung("/p")] == [a.id, b.id, c.id], "erst wer arbeitet, dann die Schlange"
    assert not folge
    a.gib_ordner_frei()
    f1.join(5)
    time.sleep(0.8)
    assert folge == ["b"]
    b.ende()                    # auch ein beendeter Lauf gibt den Ordner frei
    f2.join(5)
    assert folge == ["b", "c"] and stand(c)["stand"] == "laeuft"
    c.gib_ordner_frei()
    assert a.nimm_ordner(True)[1], "der eigene Lauf muss von der fremden Arbeit erfahren"
    a.gib_ordner_frei()
    assert not mc_sitzung.belegung("/p")
    for s in (a, c, anders, offen):
        s.ende()


def test_absturz_gibt_den_ordner_frei(heim):
    p = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {WURZEL!r})\nimport mc_sitzung, time\n"
                          "s = mc_sitzung.Sitzung('/p', 'm', True); s.nimm_ordner(True); print('da', flush=True); time.sleep(30)"],
                         stdout=subprocess.PIPE, text=True, env=dict(os.environ))
    p.stdout.readline()
    assert len(mc_sitzung.belegung("/p")) == 1
    p.kill()
    p.wait()
    assert not mc_sitzung.belegung("/p")


def test_gruendlich_pruefen_umschalten(web, heim, monkeypatch):
    import mc
    ort = heim / "projekte" / "alpha"
    keks = anmelden(web)
    s = mc_sitzung.Sitzung(str(ort), "m", True, fern=mc_sitzung.neue_id(), check=False)
    weg = f"/api/s/{s.id}/"
    monkeypatch.setattr(mc, "SITZUNG", s)
    monkeypatch.setattr(mc, "CHECK", False)
    zeige = lambda: web(weg + "verlauf", keks=keks)[1]["sitzung"]["check"]
    assert zeige() is False and not mc._check_uebernehmen()
    assert web(weg + "senden", {"art": "check", "text": "an"}, keks=keks)[0] == 200
    warte(zeige)
    assert mc._check_uebernehmen() and mc.CHECK and not mc._check_uebernehmen()
    s.titel("Baue etwas")                                    # ueberschreibt den Schalter nicht
    assert zeige() is True
    assert mc._apply_setting("check", "aus")[0] and zeige() is False      # /check im Terminal zeigt sich auch
    mc_sitzung.sende(s.pfad, "check", "vielleicht")
    mc_sitzung.sende(s.pfad, "hinweis", "x")
    warte(s.hat_hinweise)
    assert s.neuer_check() is None and zeige() is False
    s.ende()
    alt = mc_sitzung.Sitzung(str(ort), "m", True)            # App-Start oder aelteres mc.py: kein Schalter
    mc_sitzung.sende(alt.pfad, "check", "an")
    mc_sitzung.sende(alt.pfad, "hinweis", "x")
    warte(alt.hat_hinweise)
    assert alt.check is None and mc_web.beschreibe(alt.pfad)["check"] is None
    alt.ende()


@pytest.mark.parametrize("projekt,wahl,ergebnis", [({}, True, True), ({}, None, False), ({"check": True}, False, False),
                                                   ({"check": True}, None, True)])
def test_schalter_schlaegt_die_einstellung_des_ordners(web, heim, monkeypatch, projekt, wahl, ergebnis):
    ort = heim / "projekte" / "alpha"
    (ort / "mc.json").write_text(json.dumps(projekt))
    keks = anmelden(web)
    assert web("/api/ordner?ort=projekte/alpha", keks=keks)[1]["check"] is projekt.get("check")
    for name in ("MC_CHECK", "MC_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MC_CONFIG", "/nonexistent")
    monkeypatch.setenv("MC_BASE_URL", "http://127.0.0.1:9/v1")
    code, d, _ = web("/api/start", {"ort": "projekte/alpha", "auftrag": "x", "auto": True, **({} if wahl is None else {"check": wahl})}, keks=keks)
    assert code == 200, d
    pfad = os.path.join(mc_sitzung.ordner(), d["id"])
    assert mc_web.beschreibe(pfad)["check"] is ergebnis
    if mc_sitzung.lebt(pfad):
        mc_sitzung.sende(pfad, "stopp")
        time.sleep(0.5)
        mc_sitzung.sende(pfad, "stopp")
    warte(lambda: not mc_sitzung.lebt(pfad), 20)


def test_oberflaeche_fragt_bei_belegtem_ordner(web, heim, monkeypatch):
    ort = os.path.realpath(heim / "projekte" / "alpha")
    keks = anmelden(web)
    gestartet = []
    monkeypatch.setattr(mc_web, "starte_lauf", lambda *a, **k: gestartet.append((a, k)) or "neu")
    a = mc_sitzung.Sitzung(ort, "m", True, fern=mc_sitzung.neue_id(), auftrag="Der erste")
    a.nimm_ordner(True)
    offen = mc_sitzung.Sitzung(ort, "m", True, fern=mc_sitzung.neue_id())
    alt = mc_sitzung.Sitzung(ort, "m", True, fern=mc_sitzung.neue_id())
    alt.sichere([])
    alt.ende()
    wege = [("/api/start", {"ort": "projekte/alpha", "auftrag": "x"}), (f"/api/s/{alt.id}/weiter", {"text": "x"}),
            (f"/api/s/{offen.id}/senden", {"art": "hinweis", "text": "x"})]
    for weg, daten in wege:
        code, d, _ = web(weg, daten, keks=keks)
        assert code == 409 and d["laeuft"]["id"] == a.id and d["laeuft"]["titel"] == "Der erste", weg
        assert web(weg, {**daten, "danach": True}, keks=keks)[0] == 200, weg
    assert len(gestartet) == 2
    code, d, _ = web("/api/start", {"ort": "projekte/alpha", "neu": "unter", "auftrag": "x"}, keks=keks)
    assert code == 409 and d["ort"] == "projekte/alpha/unter"
    assert web(f"/api/s/{a.id}/senden", {"art": "hinweis", "text": "Zusatz"}, keks=keks)[0] == 200
    assert web(f"/api/s/{offen.id}/senden", {"art": "stopp"}, keks=keks)[0] == 200
    a.gib_ordner_frei()
    assert web(*wege[0], keks=keks)[0] == 200
    a.ende()
    offen.ende()


def test_statistik_zaehlt_je_tag_projekt_und_modell(web, heim, monkeypatch, capsys):
    usage = {"prompt_tokens": 1000, "completion_tokens": 50, "prompt_tokens_details": {"cached_tokens": 900}}
    mc_verbrauch.merke("a/Muse", "/x/alpha", usage, 2.5, "lauf-1")
    assert not os.path.exists(mc_verbrauch.ordner()), "MC_SITZUNG=0 schaltet auch die Statistik ab"
    monkeypatch.setenv("MC_SITZUNG", "1")
    for lauf, projekt in (("lauf-1", "/x/alpha"), ("lauf-1", "/x/alpha/"), ("lauf-2", "/y/beta")):
        mc_verbrauch.merke("a/Muse", projekt, usage, 2.5, lauf)
    mc_verbrauch.merke("Muse", "/y/beta", {"prompt_tokens": None, "completion_tokens": 7}, 1)     # po.py, karger Server
    mc_verbrauch.merke("Muse", "/y/beta", None, 1)                                                # stoert nie
    pfad = os.path.join(mc_verbrauch.ordner(), time.strftime("%Y-%m-%d") + ".jsonl")
    with open(pfad, "a") as f:
        f.write("halbe Zeile {\n[1]\n")
    assert os.stat(pfad).st_mode & 0o777 == 0o600
    assert web("/api/statistik")[0] == 401
    tage = web("/api/statistik?tage=30", keks=anmelden(web))[1]["tage"]
    heute = tage[-1]
    assert len(tage) == 30 and tage[0]["anfragen"] == 0 and heute["tag"] == time.strftime("%Y-%m-%d")
    assert (heute["anfragen"], heute["gesendet"], heute["cache"], heute["empfangen"], heute["laeufe"]) == (4, 3000, 2700, 157, 2)
    assert [(p["name"], p["gesendet"]) for p in heute["projekte"]] == [("alpha", 2000), ("beta", 1000)]
    assert [m["name"] for m in heute["modelle"]] == ["Muse"]
    mc_verbrauch.drucke()
    assert "3.000" in capsys.readouterr().out
    keks = anmelden(web)
    assert heute["gespart"] is None and web("/api/preis", {"modell": "Muse", "ein": 1, "aus": 2})[0] == 401
    for falsch in ({"modell": "", "ein": 1, "aus": 2}, {"modell": "Muse", "ein": "viel", "aus": 2}, {"modell": "Muse", "ein": 1}, {"modell": "Muse", "ein": -1, "aus": 2}):
        assert web("/api/preis", falsch, keks=keks)[0] == 400
    gespart = lambda: web("/api/statistik", keks=keks)[1]["tage"][-1]["gespart"]
    assert web("/api/preis", {"modell": "a/Muse", "ein": 100, "aus": 1000}, keks=keks)[0] == 200
    assert gespart() == pytest.approx(3000 * 100 / 1e6 + 157 * 1000 / 1e6)
    web("/api/preis", {"modell": "Muse", "ein": 100, "aus": 1000, "cache": 10}, keks=keks)
    assert gespart() == pytest.approx(300 * 100 / 1e6 + 2700 * 10 / 1e6 + 157 * 1000 / 1e6)
    assert mc_verbrauch.tage(1)[0]["gespart_voll"] == pytest.approx(3000 * 100 / 1e6 + 157 * 1000 / 1e6)
    mc_verbrauch.drucke()
    aus = capsys.readouterr().out
    assert "0,21 $ gespart" in aus and "Ohne Cache-Rabatt waeren es 0,46 $" in aus
    web("/api/preis", {"modell": "Muse"}, keks=keks)
    assert gespart() is None


def test_statistik_zaehlt_gleichzeitige_laeufe_vollstaendig(heim, monkeypatch):
    monkeypatch.setenv("MC_SITZUNG", "1")
    faeden = [threading.Thread(target=lambda: [mc_verbrauch.merke("m", "p", {"prompt_tokens": 1}, 0) for _ in range(100)]) for _ in range(8)]
    [f.start() for f in faeden]; [f.join() for f in faeden]
    assert mc_verbrauch.tage(1)[0]["gesendet"] == 800


# ------------------------------ Hilfe ------------------------------

def _modell_server(antwort):
    """Kleiner Server, der wie ein Modell-Server auf /v1/models antwortet."""
    import http.server
    gesehen = []

    class Modelle(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            gesehen.append((self.path, self.headers.get("Authorization")))
            code, kopf, inhalt = antwort
            self.send_response(code)
            for k, v in kopf.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(inhalt)))
            self.end_headers()
            self.wfile.write(inhalt)

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Modelle)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/v1", gesehen


def test_hilfe_zeigt_endpunkt_modell_und_was_der_server_anbietet(web, heim, monkeypatch):
    liste = json.dumps({"data": [{"id": "haus/modell-a"}, {"id": "modell-b"}, {"ohne": 1}]}).encode()
    fern, adresse, gesehen = _modell_server((200, {}, liste))
    monkeypatch.setenv("MC_CONFIG", str(heim / "global.json"))
    (heim / "global.json").write_text(json.dumps({"model": "aus-datei", "base_url": adresse + "/", "api_key": "global-geheim"}))
    for name in ("MC_BASE_URL", "MC_MODEL", "MC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert web("/api/hilfe")[0] == 401
    keks = anmelden(web)
    code, d = web("/api/hilfe", keks=keks)[:2]
    assert code == 200 and (d["endpunkt"], d["endpunkt_aus"], d["modell"], d["modell_aus"]) == (adresse + "/", "datei", "aus-datei", "datei")
    assert d["angebot"] == ["haus/modell-a", "modell-b"] and d["angebot_zahl"] == 2 and d["server_fehler"] == ""
    assert gesehen == [("/v1/models", "Bearer global-geheim")] and "global-geheim" not in json.dumps(d)
    assert d["konf_datei"] == str(heim / "global.json") and d["notizen"] == ""
    # Was die Oberflaeche beim Start mitbekommen hat, geht vor: so liest es auch mc.py.
    monkeypatch.setenv("MC_MODEL", "vom-start")
    monkeypatch.setenv("MC_BASE_URL", "http://127.0.0.1:9/v1")
    d = web("/api/hilfe", keks=keks)[1]
    assert (d["modell"], d["modell_aus"], d["endpunkt"], d["endpunkt_aus"]) == ("vom-start", "start", "http://127.0.0.1:9/v1", "start")
    assert d["angebot"] == [] and d["server_fehler"] == "Der Server antwortet nicht."
    fern.shutdown()


def test_hilfe_standard_und_eigene_notizen(web, heim, monkeypatch):
    monkeypatch.setenv("MC_CONFIG", str(heim / "gibt-es-nicht.json"))
    for name in ("MC_BASE_URL", "MC_MODEL", "MC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    gefragt = []
    monkeypatch.setattr(mc_web, "frage_modelle", lambda endpunkt, schluessel="": gefragt.append((endpunkt, schluessel)) or (["m"], ""))
    keks = anmelden(web)
    d = web("/api/hilfe", keks=keks)[1]
    assert (d["endpunkt"], d["endpunkt_aus"], d["modell"], d["modell_aus"]) == ("http://localhost:1234/v1", "standard", "", "standard")
    assert gefragt == [("http://localhost:1234/v1", "")] and d["notizen"] == "" and d["notizen_datei"].endswith("hilfe.txt")
    (heim / "mc" / "hilfe.txt").write_text("Modell B starten:\n  server --modell b\n", encoding="utf-8")
    assert web("/api/hilfe", keks=keks)[1]["notizen"] == "Modell B starten:\n  server --modell b"
    (heim / "mc" / "hilfe.txt").write_text("x" * 50_000)
    assert len(web("/api/hilfe", keks=keks)[1]["notizen"]) == 20_000


def test_modellabfrage_geht_nur_an_den_eingestellten_server():
    fremd, fremde_adresse, beim_fremden = _modell_server((200, {}, b'{"data": [{"id": "falle"}]}'))
    leitet, adresse, gesehen = _modell_server((302, {"Location": fremde_adresse + "/models"}, b""))
    assert mc_web.frage_modelle(adresse, "geheim") == ([], "Der Server antwortet mit Fehler 302.")
    assert gesehen == [("/v1/models", "Bearer geheim")] and beim_fremden == []
    for keine in ("", "file:///etc/passwd", "ftp://127.0.0.1/x", "127.0.0.1:1234/v1", "http://"):
        assert mc_web.frage_modelle(keine, "geheim") == ([], "Der Endpunkt ist keine http-Adresse."), keine
    kaputt, adresse, _ = _modell_server((200, {}, b"<html>kein json</html>"))
    assert mc_web.frage_modelle(adresse) == ([], "Der Server antwortet nicht.")
    verboten, adresse, _ = _modell_server((401, {}, b"{}"))
    assert mc_web.frage_modelle(adresse) == ([], "Der Server antwortet mit Fehler 401.")
    for s in (fremd, leitet, kaputt, verboten):
        s.shutdown()
