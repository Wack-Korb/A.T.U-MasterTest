"""Zeitgesteuerte Prüfung des Importordners (Standard: montags 10:00 Uhr)."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from core.db import jetzt
from core.importer import DATEITYPEN, ImportErgebnis, datei_hash, importiere


def _ist_wochendatei(p: Path) -> bool:
    """CSV (Standard) oder .xlsx; Sperrdateien von Excel (~$...) werden ignoriert."""
    return p.is_file() and p.suffix.lower() in DATEITYPEN and not p.name.startswith("~$")


@dataclass
class PruefErgebnis:
    ordner: Path
    fehler: str = ""
    ergebnisse: list[ImportErgebnis] = field(default_factory=list)
    uebersprungen: list[tuple[str, str]] = field(default_factory=list)  # (datei, grund)

    @property
    def anzahl_importiert(self) -> int:
        return sum(1 for e in self.ergebnisse if e.status == "ok")

    def zusammenfassung(self) -> str:
        if self.fehler:
            return self.fehler
        teile = [f"{self.anzahl_importiert} Datei(en) importiert"]
        fehl = sum(1 for e in self.ergebnisse if e.status == "fehler")
        if fehl:
            teile.append(f"{fehl} mit Fehler")
        if self.uebersprungen:
            teile.append(f"{len(self.uebersprungen)} übersprungen")
        if not self.ergebnisse and not self.uebersprungen:
            return "Keine neuen Dateien gefunden"
        return ", ".join(teile)


def letzter_termin(jetzt_: datetime, wochentag: int, stunde: int, minute: int) -> datetime:
    """Der letzte planmäßige Prüftermin, der nicht in der Zukunft liegt."""
    tage_zurueck = (jetzt_.weekday() - wochentag) % 7
    termin = (jetzt_ - timedelta(days=tage_zurueck)).replace(
        hour=stunde, minute=minute, second=0, microsecond=0)
    if termin > jetzt_:
        termin -= timedelta(days=7)
    return termin


def naechster_termin(jetzt_: datetime, wochentag: int, stunde: int, minute: int) -> datetime:
    return letzter_termin(jetzt_, wochentag, stunde, minute) + timedelta(days=7)


def letzter_lauf(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM job_runs ORDER BY id DESC LIMIT 1").fetchone()


def pruefung_faellig(conn: sqlite3.Connection, jetzt_: datetime, wochentag: int,
                     stunde: int, minute: int) -> bool:
    """True, wenn seit dem letzten planmäßigen Termin keine Prüfung gelaufen ist."""
    lauf = letzter_lauf(conn)
    termin = letzter_termin(jetzt_, wochentag, stunde, minute)
    if lauf is None:
        return True
    return datetime.fromisoformat(lauf["zeitpunkt"]) < termin


def _bekannte_dateien(conn: sqlite3.Connection) -> tuple[set[str], set[str]]:
    """(Prüfsummen aller Importversuche, Namen erfolgreicher Importe)."""
    shas = {r[0] for r in conn.execute("SELECT sha256 FROM imports")}
    namen = {r[0].lower() for r in conn.execute("SELECT dateiname FROM imports WHERE status = 'ok'")}
    return shas, namen


def ordner_pruefen(conn: sqlite3.Connection, ordner: Path, ausloeser: str,
                   wartezeit: float = 30.0,
                   fortschritt: Callable[[float, str], None] | None = None) -> PruefErgebnis:
    """Importiert alle neuen Wochendateien (.csv, zusätzlich .xlsx) aus dem Ordner.

    Dateien, die gerade noch geschrieben werden (Größe ändert sich innerhalb
    der Wartezeit), werden übersprungen und beim nächsten Mal erneut versucht.
    Fehlerhafte Dateien werden nur einmal protokolliert, nicht jede Woche neu.
    """
    ordner = Path(ordner)
    ergebnis = PruefErgebnis(ordner)
    if not ordner.is_dir():
        ergebnis.fehler = f"Ordner nicht gefunden: {ordner}"
    else:
        shas, namen = _bekannte_dateien(conn)
        dateien = sorted(p for p in ordner.iterdir() if _ist_wochendatei(p))
        anzahl = max(len(dateien), 1)
        for nr, pfad in enumerate(dateien):
            def melde_datei(anteil: float, text: str, nr=nr, name=pfad.name):
                if fortschritt:
                    fortschritt((nr + anteil) / anzahl, f"Datei {nr + 1}/{len(dateien)} · {name}: {text}")
            try:
                if pfad.name.lower() in namen:
                    continue
                alter = time.time() - pfad.stat().st_mtime
                if alter < wartezeit:
                    melde_datei(0.0, "wartet, bis die Datei vollständig geschrieben ist")
                    groesse = pfad.stat().st_size
                    time.sleep(wartezeit)
                    if pfad.stat().st_size != groesse:
                        ergebnis.uebersprungen.append((pfad.name, "wird noch geschrieben"))
                        continue
                inhalt = pfad.read_bytes()
                if datei_hash(inhalt) in shas:
                    continue
                ergebnis.ergebnisse.append(importiere(conn, inhalt, pfad.name, "ordner", melde_datei))
            except OSError as e:
                ergebnis.uebersprungen.append((pfad.name, f"nicht lesbar: {e}"))
        if fortschritt:
            fortschritt(1.0, "Ordnerprüfung abgeschlossen")

    with conn:
        conn.execute(
            "INSERT INTO job_runs (zeitpunkt, ausloeser, ergebnis, anzahl_importiert, fehler) "
            "VALUES (?, ?, ?, ?, ?)",
            (jetzt(), ausloeser, ergebnis.zusammenfassung(), ergebnis.anzahl_importiert,
             1 if ergebnis.fehler or any(e.status == "fehler" for e in ergebnis.ergebnisse) else 0),
        )
    return ergebnis


def neue_dateien_im_ordner(conn: sqlite3.Connection, ordner: Path) -> list[str]:
    """Für die Anzeige: Dateinamen im Ordner, die noch nicht importiert wurden (nur nach Name)."""
    ordner = Path(ordner)
    if not ordner.is_dir():
        return []
    _, namen = _bekannte_dateien(conn)
    fehler_namen = {r[0].lower() for r in conn.execute(
        "SELECT dateiname FROM imports WHERE status = 'fehler'")}
    return sorted(p.name for p in ordner.iterdir()
                  if _ist_wochendatei(p)
                  and p.name.lower() not in namen and p.name.lower() not in fehler_namen)
