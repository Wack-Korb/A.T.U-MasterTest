"""Ordnerprüfung für die Windows-Aufgabenplanung (montags 10:00 Uhr).

Aufruf:  .venv\\Scripts\\python.exe import_job.py
Importiert alle neuen Wochendateien (.csv) aus dem Importordner (siehe config.toml).
Rückgabewert 0 = alles ok, 1 = Fehler (Ordner fehlt oder Datei fehlerhaft).
"""

import sys

from core import db
from core.config import lade_konfiguration
from core.ordnerpruefung import ordner_pruefen


def main() -> int:
    cfg = lade_konfiguration()
    conn = db.verbinden(cfg.db_pfad)
    try:
        ergebnis = ordner_pruefen(conn, cfg.import_ordner, "zeitplan")
    finally:
        conn.close()
    print(ergebnis.zusammenfassung())
    for e in ergebnis.ergebnisse:
        print(f"  {e.dateiname}: {e.status} – {e.meldung}")
    fehler = bool(ergebnis.fehler) or any(e.status == "fehler" for e in ergebnis.ergebnisse)
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
