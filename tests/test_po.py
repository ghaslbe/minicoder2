import os
import sys
from types import SimpleNamespace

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
    monkeypatch.setattr(po, "_run_mc", lambda instruction, args, extra_mc_flags=(): auftraege.append(instruction))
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

    def lauf(instruction, args, extra_mc_flags=()):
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
