import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import po


def test_kontext_nennt_keinen_absoluten_pfad_und_zeigt_neue_notizen(tmp_path):
    (tmp_path / "MC-NOTIZEN.md").write_text("ANFANG " + "x" * 20000 + " NEUESTES", encoding="utf-8")
    text = po.gather_project_context(str(tmp_path))
    assert str(tmp_path) not in text and tmp_path.name in text
    assert "ANFANG" in text and "NEUESTES" in text and len(text) < 9000


def test_abnahmekriterien_gehen_an_mc(monkeypatch, tmp_path):
    monkeypatch.setattr(po, "refine_retrying", lambda *a, **k: (
        {"type": "spec", "summary": "s", "instruction": "Baue X.", "acceptance": "1. X geht"}, []))
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    monkeypatch.setattr(sys, "argv", ["po.py", "--dir", str(tmp_path), "wunsch"])
    auftraege = []
    monkeypatch.setattr(po, "_run_mc", lambda instruction, args, extra_mc_flags=(), **k: auftraege.append(instruction))
    po._main()
    assert "Baue X." in auftraege[0] and "1. X geht" in auftraege[0]


def test_net_einstellung_wird_durchgereicht(monkeypatch, tmp_path):
    import subprocess
    cmds = []
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: cmds.append(cmd) or SimpleNamespace(returncode=0, stdout=""))
    args = SimpleNamespace(dir=str(tmp_path), base_url="u", model="m", check=False, yes=False, api_key="", net=None)
    po._run_mc("a", args)
    args.net = False
    po._run_mc("a", args)
    args.net = True
    po._run_mc("a", args)
    assert not {"--net", "--no-net"} & set(cmds[0])
    assert "--no-net" in cmds[1] and "--net" in cmds[2]


def _plan(*bloecke):
    return '```decision\n{"type": "plan"}\n```\n```summary\nKurz\n```\n' + "\n".join(bloecke)


def _refine(monkeypatch, antwort):
    monkeypatch.setattr(po, "_call_llm", lambda *a, **k: antwort)
    return po.refine("wunsch", "", [], "http://x", "m", "")[0]


def test_fehlender_zaun_verschluckt_keinen_schritt(monkeypatch):
    d = _refine(monkeypatch, _plan("```step-1\nEins", "```step-2\nZwei\n```", "```step-3\nDrei\n```"))
    assert [(s["num"], s["instruction"]) for s in d["steps"]] == [(1, "Eins"), (2, "Zwei"), (3, "Drei")]


def test_codebeispiel_im_schritt_schneidet_nichts_ab(monkeypatch):
    d = _refine(monkeypatch, _plan("```step-1\nVorher\n```bash\nls\n```\nNachher\n```", "```step-2\nZwei\n```\nViel Erfolg!"))
    eins, zwei = (s["instruction"] for s in d["steps"])
    assert "ls" in eins and eins.endswith("Nachher") and zwei.startswith("Zwei") and "```" not in zwei


def test_lueckenhafter_oder_abgeschnittener_plan_wird_neu_angefordert(monkeypatch):
    for bloecke in (("```step-1\nEins\n```", "```step-3\nDrei\n```"), ("```step-1\nEins\n```", "```step-2\nZwei, mitten im")):
        d = _refine(monkeypatch, _plan(*bloecke))
        assert d["type"] == "error" and d["retryable"], bloecke


def _kette(monkeypatch, tmp_path, ergebnisse, **extra):
    """ergebnisse: je mc-Lauf (returncode, abgehakt?)."""
    laeufe = []

    def lauf(instruction, args, extra_mc_flags=(), umgebung=None):
        rc, fertig = ergebnisse[len(laeufe)]
        laeufe.append(instruction)
        if fertig:
            po.mark_step_done(str(tmp_path), int(instruction.split("SCHRITT ")[1].split()[0]))
        return rc
    monkeypatch.setattr(po, "_run_mc", lauf)
    schritte = [{"num": 1, "instruction": "Backend"}, {"num": 2, "instruction": "Oberflaeche"}]
    ok = po.run_plan_chained(schritte, SimpleNamespace(dir=str(tmp_path), no_run=False, yes_all_steps=True, **extra))
    return ok, laeufe


def test_abgebrochener_schritt_bekommt_zweiten_lauf(monkeypatch, tmp_path):
    ok, laeufe = _kette(monkeypatch, tmp_path, [(1, False), (0, True), (0, True)])
    assert ok and len(laeufe) == 3 and "abgebrochen" in laeufe[1] and "Backend" in laeufe[1] and "Oberflaeche" in laeufe[2]


def test_kette_baut_nicht_auf_abgebrochenem_schritt_weiter(monkeypatch, tmp_path):
    ok, laeufe = _kette(monkeypatch, tmp_path, [(1, False), (1, False)])
    assert not ok and len(laeufe) == 2 and not any("Oberflaeche" in x for x in laeufe)


def test_nur_vergessener_haken_haelt_die_kette_nicht_auf(monkeypatch, tmp_path):
    ok, laeufe = _kette(monkeypatch, tmp_path, [(0, False), (0, True)])
    assert ok and len(laeufe) == 2


def _abnahme_args(tmp_path, **extra):
    return SimpleNamespace(**{**dict(dir=str(tmp_path / "app"), check=True, yes=True, net=False, base_url="u", model="m", api_key=""), **extra})


def _mit_berichten(monkeypatch, tmp_path, berichte):
    """Jeder Abnahme-Lauf schreibt den naechsten Bericht, Bau-Laeufe nur mit."""
    import json
    app = tmp_path / "app"
    app.mkdir()
    (app / "app.py").write_text("x = 1\n")
    (app / ".git").mkdir()
    bau, pruef = [], []

    def lauf(instruction, args, extra_mc_flags=(), umgebung=None):
        if "unabhaengige Abnahme fuer" in instruction:
            pruef.append((instruction, args))
            assert args.dir != str(app) and os.path.exists(os.path.join(args.dir, "app.py"))
            assert not os.path.exists(os.path.join(args.dir, ".git"))
            open(os.path.join(args.dir, "app.py"), "w").write("kaputt")
            bericht = berichte.pop(0)
            if bericht is not None:
                with open(os.path.join(args.dir, po.ABNAHME_DATEI), "w") as f:
                    f.write(bericht if isinstance(bericht, str) else json.dumps(bericht))
        else:
            assert args.dir == str(app)
            bau.append(instruction)
        return 0
    monkeypatch.setattr(po, "_run_mc", lauf)
    return app, bau, pruef


_BEFUND = {"titel": "Speichern geht nicht", "schritte": "1. klicken", "erwartet": "gespeichert", "beobachtet": "500", "schwere": "schwer"}


def test_abnahme_gibt_befunde_zurueck_und_prueft_erneut(monkeypatch, tmp_path, capsys):
    app, bau, pruef = _mit_berichten(monkeypatch, tmp_path, [
        {"geprueft": ["a"], "befunde": [_BEFUND]}, {"geprueft": ["a"], "befunde": []}])
    assert po.abnahme_schleife("Ich will speichern", _abnahme_args(tmp_path)) is True
    assert len(bau) == 1 and "Speichern geht nicht" in bau[0] and "Ich will speichern" in bau[0]
    assert "Speichern geht nicht" not in pruef[0][0] and "Speichern geht nicht" in pruef[1][0]
    assert (app / "app.py").read_text() == "x = 1\n"            # nur die Kopie wurde angefasst
    assert not os.path.exists(pruef[0][1].dir)


def test_abnahme_endet_nach_zwei_runden(monkeypatch, tmp_path, capsys):
    _, bau, pruef = _mit_berichten(monkeypatch, tmp_path, [{"geprueft": ["a"], "befunde": [_BEFUND]}] * 3)
    assert po.abnahme_schleife("w", _abnahme_args(tmp_path)) is False
    assert len(bau) == 2 and len(pruef) == 3 and "noch 1 Befund" in capsys.readouterr().out


def test_abnahme_ohne_bericht_gilt_nicht_als_bestanden(monkeypatch, tmp_path, capsys):
    for bericht in (None, "kein json", {"geprueft": [], "befunde": []}, {"befunde": []}):
        import shutil
        shutil.rmtree(tmp_path / "app", ignore_errors=True)
        _, bau, _ = _mit_berichten(monkeypatch, tmp_path, [bericht])
        assert po.abnahme_schleife("w", _abnahme_args(tmp_path)) is None and not bau
        assert "NICHT unabhaengig geprueft" in capsys.readouterr().out


def test_geringe_befunde_loesen_keine_nachbesserung_aus(monkeypatch, tmp_path):
    _, bau, _ = _mit_berichten(monkeypatch, tmp_path, [{"geprueft": ["a"], "befunde": [dict(_BEFUND, schwere="gering")]}])
    assert po.abnahme_schleife("w", _abnahme_args(tmp_path)) is True and not bau


_SPEC = ('```decision\n{"type": "spec"}\n```\n```summary\nS\n```\n```assumptions\n- nur eine Person\n2. ohne Login\n```\n'
         '```instruction\nBaue X.\n```\n```acceptance\n1. geht\n```')
_FRAGE = '```decision\n{"type": "question"}\n```\n```question\nFuer wen?\n```\n```options\n1. Nur ich\n- Mehrere mit Login\n\n```'


def test_frage_mit_vorschlaegen_und_annahmen_werden_gelesen(monkeypatch):
    f = _refine(monkeypatch, _FRAGE)
    assert f["question"] == "Fuer wen?" and f["options"] == ["Nur ich", "Mehrere mit Login"]
    assert _refine(monkeypatch, _FRAGE.split("```options")[0])["options"] == []
    assert _refine(monkeypatch, _SPEC)["assumptions"] == ["nur eine Person", "ohne Login"]
    plan = _refine(monkeypatch, _plan("```assumptions\nA\n```", "```step-1\nBaue\n```assumptions\nfalsch\n```\n```"))
    assert plan["assumptions"] == ["A"] and len(plan["steps"]) == 1


@pytest.mark.parametrize("eingabe,erwartet", [("2", "Mehrere mit Login"), ("ganz anders", "ganz anders"), ("", po.SELBST_ENTSCHEIDEN), ("9", "9")])
def test_antwort_auf_die_frage(monkeypatch, tmp_path, capsys, eingabe, erwartet):
    antworten, gesendet, gebaut = [_FRAGE, _FRAGE, _SPEC], [], []
    monkeypatch.setattr(po, "_call_llm", lambda m, *a, **k: gesendet.append(m[-1]["content"]) or antworten.pop(0))
    monkeypatch.setattr("builtins.input", lambda p="": eingabe if p == "> " else "")
    monkeypatch.setattr(po, "_run_mc", lambda i, *a, **k: gebaut.append(i))
    monkeypatch.setattr(sys, "argv", ["po.py", "--dir", str(tmp_path), "wunsch"])
    po._main()
    assert gesendet == ["wunsch", erwartet, po.SELBST_ENTSCHEIDEN], "hoechstens eine Frage an den Nutzer"
    assert "• ohne Login" in capsys.readouterr().out and "Baue X." in gebaut[0]
