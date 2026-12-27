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
    neu = mc_sitzung.Sitzung("/p", "m", False)
    assert os.path.isdir(alt[0].pfad), "laufende Sitzung geloescht"
    assert not os.path.isdir(alt[1].pfad) and not os.path.isdir(alt[2].pfad)
    assert os.path.isdir(alt[3].pfad) and os.path.isdir(fremd)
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
        c.request("GET" if daten is None else "POST", weg, None if daten is None else json.dumps(daten), kopf)
        r = c.getresponse()
        inhalt = r.read()
        c.close()
        return r.status, (json.loads(inhalt) if "json" in r.getheader("Content-Type") else inhalt), r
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
    kennung = web(f"/api/s/{bau.id}/app", {}, keks=keks)[1]["id"]
    assert web(f"/api/s/{bau.id}/app", {}, keks=keks)[1]["id"] == kennung, "zweimal gestartet"
    tor = warte(lambda: web(f"/api/s/{bau.id}/app", keks=keks)[1]["port"], 20)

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
