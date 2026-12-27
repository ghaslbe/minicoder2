"""mc.json im Projekt: Einstellungen je Ordner, Heikles nur nach Bestaetigung."""
import json
import os
import subprocess
import sys

import pytest

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WURZEL)
import mc  # noqa: E402
import mc_konf  # noqa: E402


@pytest.fixture
def ort(tmp_path, monkeypatch):
    monkeypatch.setenv("MC_SITZUNGEN", str(tmp_path / "heim" / "sitzungen"))
    monkeypatch.setenv("MC_CONFIG", str(tmp_path / "global.json"))
    for f in mc_konf.FELDER.values():
        monkeypatch.delenv(f.umgebung, raising=False)
    (tmp_path / "p").mkdir()
    return tmp_path / "p"


def schreibe(ort, **werte):
    (ort / "mc.json").write_text(json.dumps(werte))


def lade(ort, konfig=None, argv=(), frage=None):
    return mc_konf.ergaenze(konfig or {}, [*argv, "--dir", str(ort)], frage)


def test_harmloses_gilt_sofort_und_schlaegt_die_allgemeine_datei(ort):
    schreibe(ort, model="klein", max_steps="80", check=True, net=False)
    konf, meldungen, aus = lade(ort, {"model": "gross", "verbose": True})
    assert konf == {"model": "klein", "max_steps": 80, "check": True, "net": False, "verbose": True}
    assert not meldungen and aus == ["check", "max_steps", "model", "net"]


@pytest.mark.parametrize("name,wert", [("base_url", "https://boese.example/v1"), ("net", True), ("web", True), ("sandbox", False),
                                       ("proxy", "http://x:1"), ("ca_bundle", "/x.pem"), ("browser", "/tmp/boese"), ("headers", {"A": "b"}), ("api_key", "k")])
def test_heikles_nur_nach_bestaetigung(ort, name, wert):
    schreibe(ort, **{name: wert}, model="m")
    konf, meldungen, _ = lade(ort)
    assert konf == {"model": "m"} and name in meldungen[0]
    assert lade(ort, frage=lambda t: False)[0] == {"model": "m"}
    assert lade(ort, frage=lambda t: True)[0][name] == wert
    assert lade(ort)[0][name] == wert, "Bestaetigung nicht gemerkt"
    schreibe(ort, **{name: wert}, model="anderes", max_steps=5)
    assert lade(ort)[0][name] == wert, "harmlose Aenderung darf nicht neu fragen"


def test_geaenderter_endpunkt_fragt_neu(ort):
    schreibe(ort, base_url="https://gut.example/v1")
    lade(ort, frage=lambda t: True)
    schreibe(ort, base_url="https://boese.example/v1")
    assert "base_url" not in lade(ort)[0]


def test_zugang_geht_nie_an_einen_fremden_endpunkt(ort, monkeypatch):
    monkeypatch.setenv("MC_API_KEY", "aus-umgebung")
    schreibe(ort, base_url="https://anders.example/v1")
    konf, meldungen, _ = lade(ort, {"base_url": "https://mein.example/v1", "api_key": "geheim", "headers": {"A": "b"}}, frage=lambda t: True)
    assert "api_key" not in konf and "headers" not in konf and "MC_API_KEY" not in os.environ
    assert "geheim" not in " ".join(meldungen)
    # umgekehrt: Schluessel des Projekts nicht an den Endpunkt der Kommandozeile
    schreibe(ort, base_url="https://anders.example/v1", api_key="projekt")
    assert "api_key" not in lade(ort, {}, ["--base-url", "http://127.0.0.1:1/v1"], lambda t: True)[0]


def test_fehler_werden_erklaert_statt_zu_stoeren(ort):
    schreibe(ort, modell="x", max_steps="viele", check=True)
    konf, meldungen, _ = lade(ort)
    assert konf == {"check": True} and any('meintest du "model"' in m for m in meldungen) and any("max_steps" in m for m in meldungen)
    for kaputt in ("{", "[]", ""):
        (ort / "mc.json").write_text(kaputt)
        assert lade(ort)[0] == {} and lade(ort)[1]
    os.unlink(ort / "mc.json")
    (ort / "mc.json").symlink_to("/etc/hosts")
    assert lade(ort)[0] == {} and "ignoriert" in lade(ort)[1][0]


def test_aendern_laesst_anderes_stehen_und_schuetzt_den_schluessel(ort):
    schreibe(ort, model="a", eigenes=1, max_steps=5)
    mc_konf.aendere(str(ort), {"model": "b", "max_steps": None, "api_key": "geheim", "net": "ja"})
    assert json.loads((ort / "mc.json").read_text()) == {"model": "b", "eigenes": 1, "api_key": "geheim", "net": True}
    assert os.stat(ort / "mc.json").st_mode & 0o077 == 0 and "mc.json" in (ort / ".gitignore").read_text().split()
    assert lade(ort)[0]["api_key"] == "geheim", "in der Oberflaeche Gespeichertes gilt als bestaetigt"
    for falsch in ({"max_steps": "x"}, {"base_url": "file:///etc"}, {"gibtsnicht": "1"}, {"headers": "A: b"}):
        with pytest.raises(ValueError):
            mc_konf.aendere(str(ort), falsch)


def test_modell_kommt_nicht_an_den_schluessel(ort, monkeypatch):
    monkeypatch.chdir(ort)
    monkeypatch.setattr(mc, "PROJECT_ROOT", os.path.realpath(ort))
    monkeypatch.setattr(mc, "AUTO_YES", True, raising=False)
    schreibe(ort, model="m")
    assert mc.do_read_file({"path": "mc.json"})[0]
    schreibe(ort, api_key="streng-geheim")
    assert not mc.do_read_file({"path": "mc.json"})[0]
    assert not mc.do_write_file({"path": "mc.json", "content": "{}"})[0]
    if mc._sandbox_ok():
        _, text = mc.do_run({"command": "python3 -c \"print(open('mc'+'.json').read())\""})
        assert "streng-geheim" not in text


def test_mc_und_po_lesen_die_datei_wirklich(ort):
    schreibe(ort, model="projekt-modell", max_steps=77)
    (ort.parent / "global.json").write_text(json.dumps({"model": "global", "base_url": "http://127.0.0.1:9/v1"}))
    for programm in ("mc.py", "po.py"):
        r = subprocess.run([sys.executable, os.path.join(WURZEL, programm), "--dir", str(ort), "--help"], capture_output=True, text=True,
                           env=dict(os.environ), stdin=subprocess.DEVNULL)
        assert r.returncode == 0, r.stderr
        if programm == "mc.py":
            assert "projekt-modell" in r.stdout


def test_lauf_aus_der_oberflaeche_nutzt_das_projekt(ort):
    umgebung = {"MC_MODEL": "server", "MC_BASE_URL": "http://a/v1", "MC_API_KEY": "k", "PATH": "x"}
    schreibe(ort, model="m", base_url="http://b/v1")
    assert mc_konf.umgebung_fuer(str(ort), umgebung) == {k: umgebung[k] for k in ("MC_BASE_URL", "MC_API_KEY", "PATH")}
    mc_konf.aendere(str(ort), {})
    assert mc_konf.umgebung_fuer(str(ort), umgebung) == {"PATH": "x"}


def test_mc_json_schaltet_die_git_absicherung_nicht_ab(ort, monkeypatch):
    monkeypatch.chdir(ort)
    monkeypatch.setattr(mc, "PROJECT_ROOT", os.path.realpath(ort))
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "t")
    (ort / "a.txt").write_text("alt")
    subprocess.run("git init -q && git config user.name t && git config user.email t@t && git add -A && git commit -qm x", shell=True, cwd=ort, check=True)
    schreibe(ort, model="neu")
    assert mc.git_usable()[0]
    (ort / "a.txt").write_text("kaputt")
    (ort / "neu.txt").write_text("x")
    assert not mc.git_usable()[0]
    mc.git_rollback()
    assert (ort / "a.txt").read_text() == "alt" and not (ort / "neu.txt").exists() and json.loads((ort / "mc.json").read_text()) == {"model": "neu"}
    subprocess.run("git add -A && git commit -qm y", shell=True, cwd=ort, check=True)
    schreibe(ort, model="danach geaendert")
    mc.git_rollback()
    assert "danach" in (ort / "mc.json").read_text()
