"""Tests schreiben nie in den echten Sitzungsordner des Benutzers und lesen
nicht dessen Einstellungen: eine ~/.mc.json wuerde Standardwerte verschieben,
auf die sich Tests verlassen (Schritt- und Antwortlimit)."""
import os
import tempfile

os.environ["MC_SITZUNG"] = "0"
os.environ.setdefault("MC_CONFIG", os.path.join(tempfile.gettempdir(), "mc-tests-ohne-einstellungen.json"))
