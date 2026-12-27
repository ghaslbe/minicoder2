"""Tests schreiben nie in den echten Sitzungsordner des Benutzers."""
import os

os.environ["MC_SITZUNG"] = "0"
