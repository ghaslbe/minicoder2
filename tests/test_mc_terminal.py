# Tests fuer mc_terminal.py (Slash-Kommandos, /skills) — ohne Netzwerk/LLM.
# Ausfuehren:  python3 -m pytest tests/ -q

import importlib.util
import os

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "mc_terminal", os.path.join(os.path.dirname(__file__), "..", "mc_terminal.py"))
mt = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mt)


@pytest.fixture(autouse=True)
def _skill_dirs(tmp_path, monkeypatch):
    """Jeder Test: eigene Skill-Verzeichnisse (global + projekt)."""
    monkeypatch.chdir(tmp_path)
    global_dir = tmp_path / "global-skills"
    projekt_dir = tmp_path / "mc_skills"
    global_dir.mkdir()
    monkeypatch.setattr(mt, "SKILL_DIRS", (str(global_dir), str(projekt_dir)))
    yield global_dir, projekt_dir


def _skill(d, name, text):
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(str(d), name), "w", encoding="utf-8") as f:
        f.write(text)


def test_frontmatter_wird_getrennt():
    meta, body = mt._split_frontmatter("---\ncheck: true\nbeschreibung: X\n---\nAufgabe hier")
    assert meta == {"check": "true", "beschreibung": "X"}
    assert body == "Aufgabe hier"


def test_ohne_frontmatter_bleibt_alles_body():
    meta, body = mt._split_frontmatter("Nur Text")
    assert meta == {} and body == "Nur Text"


def test_projekt_skill_ueberschreibt_globalen(_skill_dirs):
    global_dir, projekt_dir = _skill_dirs
    _skill(global_dir, "fix.md", "GLOBAL")
    _skill(projekt_dir, "fix.md", "PROJEKT")
    assert mt.load_skills()["fix"]["body"] == "PROJEKT"


def test_render_mit_und_ohne_platzhalter():
    sk = {"body": "Pruefe $ARGUMENTS genau."}
    assert mt.render_skill(sk, "backend") == "Pruefe backend genau."
    sk2 = {"body": "Pruefe alles."}
    assert mt.render_skill(sk2, "backend") == "Pruefe alles.\n\nbackend"
    assert mt.render_skill(sk2, "") == "Pruefe alles."


def test_expand_skill_mit_flags(_skill_dirs):
    _, projekt_dir = _skill_dirs
    _skill(projekt_dir, "gewicht.md",
           "---\ncheck: true\n---\nErgaenze das Feld $ARGUMENTS.")
    art, wert, flags = mt.expand_input("/gewicht huftgold")
    assert art == "task"
    assert wert == "Ergaenze das Feld huftgold."
    assert flags == {"check": True, "analyse": False}


def test_mehrere_skills_fuer_eine_aufgabe(_skill_dirs):
    global_dir, projekt_dir = _skill_dirs
    _skill(global_dir, "medien.md", "$ARGUMENTS\n\nDIENSTE: Bild auf Port 1.")
    _skill(projekt_dir, "optik.md", "---\ncheck: true\n---\n$ARGUMENTS\n\nOPTIK: erst ansehen.")
    _skill(projekt_dir, "plan.md", "---\nanalyse: true\n---\nErst lesen.")
    art, wert, flags = mt.expand_input("/medien /optik Mach es schoen")
    assert art == "task" and wert == "Mach es schoen\n\nOPTIK: erst ansehen.\n\nDIENSTE: Bild auf Port 1."
    assert flags == {"check": True, "analyse": False}
    # ohne Platzhalter wird angehaengt; Flags aller Skills zaehlen; Zeilenumbruch trennt auch
    _, wert, flags = mt.expand_input("/plan /optik\n/medien Los")
    assert wert == "Erst lesen.\n\nLos\n\nDIENSTE: Bild auf Port 1.\n\nOPTIK: erst ansehen."
    assert flags == {"check": True, "analyse": True}
    # derselbe Skill zweimal, ein unbekannter Name oder ein Pfad gehoeren zur Aufgabe
    assert mt.expand_input("/medien /medien x")[1].startswith("/medien x\n\n")
    assert mt.expand_input("/medien /tmp/datei.txt lesen")[1].startswith("/tmp/datei.txt lesen\n\n")
    assert mt.expand_input("/medien")[1] == "\n\nDIENSTE: Bild auf Port 1."


def test_skill_bringt_vorlagen_mit(_skill_dirs):
    # Ein Ordner <name>/ neben <name>.md: die Aufgabe nennt die Dateien, mehr nicht.
    g, p = _skill_dirs
    (g / "bauen.md").write_text("---\ncheck: true\n---\nBAUEN: $ARGUMENTS", encoding="utf-8")
    (g / "bauen" / "teile").mkdir(parents=True)
    (g / "bauen" / "baum.js").write_text("// Tanne aus Stufen statt aus einem Kegel\nexport function tanne() {}\n", encoding="utf-8")
    (g / "bauen" / "teile" / "bild.png").write_bytes(b"\x89PNG\0\0")
    (g / "bauen" / ".versteckt").write_text("x", encoding="utf-8")
    (g / "bauen" / "riesig.js").write_text("x" * (mt.VORLAGEN_BYTES + 1), encoding="utf-8")
    (g / "ohne.md").write_text("OHNE: $ARGUMENTS", encoding="utf-8")
    art, text, flags = mt.expand_input("/ohne /bauen ein Wald")
    assert art == "task" and text.startswith("OHNE: BAUEN: ein Wald")
    assert "- mc_skills/bauen/baum.js — Tanne aus Stufen statt aus einem Kegel" in text
    assert "- mc_skills/bauen/teile/bild.png\n" in text and "versteckt" not in text and "riesig" not in text
    assert flags == {"check": True, "analyse": False,
                     "vorlagen": [("bauen", str(g / "bauen"), ["baum.js", "teile/bild.png"])]}
    # auch ohne Slash, und ein Skill ohne Ordner bleibt, wie er war
    assert mt.expand_input("bauen x")[2]["vorlagen"][0][0] == "bauen"
    assert mt.expand_input("/ohne x") == ("task", "OHNE: x", {"check": False, "analyse": False})


def test_bare_word_dispatch(_skill_dirs):
    _, projekt_dir = _skill_dirs
    _skill(projekt_dir, "review.md", "Review: $ARGUMENTS")
    art, wert, _ = mt.expand_input("review backend/app.py")
    assert art == "task" and wert == "Review: backend/app.py"


def test_normale_eingabe_geht_durch(_skill_dirs):
    art, wert, _ = mt.expand_input("baue eine app")
    assert art == "pass" and wert == "baue eine app"


def test_unbekanntes_kommando_mit_vorschlag(_skill_dirs):
    _, projekt_dir = _skill_dirs
    _skill(projekt_dir, "gewicht.md", "X")
    art, wert, _ = mt.expand_input("/gewich")
    assert art == "print"
    assert "Meintest du" in wert and "/gewicht" in wert


def test_skills_liste_und_model(_skill_dirs):
    _, projekt_dir = _skill_dirs
    _skill(projekt_dir, "fix.md", "---\nbeschreibung: Repariert\nanalyse: ja\n---\nX")
    art, wert, _ = mt.expand_input("/skills")
    assert art == "print" and "/fix" in wert and "Repariert" in wert and "analyse" in wert
    art, wert, _ = mt.expand_input("/model neu-modell")
    assert art == "model" and wert == "neu-modell"
    art, wert, _ = mt.expand_input("/model", model="altes-modell")
    assert art == "model_pick" and wert is None
    art, wert, _ = mt.expand_input("/model-reset")
    assert art == "model_reset" and wert is None


def test_mode_kommando():
    art, wert, _ = mt.expand_input("/mode")
    assert art == "mode_show" and wert is None
    art, wert, _ = mt.expand_input("/mode dev")
    assert art == "mode" and wert == "dev"
    art, wert, _ = mt.expand_input("/mode chat")
    assert art == "mode" and wert == "chat"
    art, wert, _ = mt.expand_input("/mode CHAT")
    assert art == "mode" and wert == "chat"
    art, wert, _ = mt.expand_input("/mode unsinn")
    assert art == "print" and "dev|chat" in wert


# ------------------------- Settings & Profile -------------------------------

def test_settings_parsing():
    art, wert, _ = mt.expand_input("/settings")
    assert art == "settings_show"
    art, wert, _ = mt.expand_input("/settings check true")
    assert art == "setting" and wert == ("check", "true")
    art, wert, _ = mt.expand_input("/settings max_steps 60")
    assert art == "setting" and wert == ("max_steps", "60")
    art, wert, _ = mt.expand_input("/models")
    assert art == "models"


def test_profil_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(mt, "PROFILE_DIR", str(tmp_path / "profile"))
    pfad = mt.save_profile("mein Profil!", {"check": True, "max_steps": 60})
    assert pfad and pfad.endswith("mein-Profil.json")
    assert mt.load_profile("mein Profil!") == {"check": True, "max_steps": 60}
    assert mt.list_profiles() == ["mein-Profil"]
    art, wert, _ = mt.expand_input("/profil laden mein-Profil")
    assert art == "profil_load" and wert == "mein-Profil"
    art, wert, _ = mt.expand_input("/profil speichern anderes")
    assert art == "profil_save" and wert == "anderes"


def test_profil_fehlend_und_liste_leer(tmp_path, monkeypatch):
    monkeypatch.setattr(mt, "PROFILE_DIR", str(tmp_path / "leer"))
    assert mt.load_profile("gibtsnicht") is None
    assert mt.list_profiles() == []
    art, wert, _ = mt.expand_input("/profil")
    assert art == "print" and "Keine Profile" in wert
