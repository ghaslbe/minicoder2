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
