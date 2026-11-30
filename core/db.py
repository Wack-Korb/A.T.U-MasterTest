"""Datenbank: Verbindung und Tabellen (SQLite)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS imports (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    dateiname             TEXT NOT NULL,
    sha256                TEXT NOT NULL,
    quelle                TEXT NOT NULL,          -- ordner | upload
    zeitpunkt             TEXT NOT NULL,
    status                TEXT NOT NULL,          -- ok | fehler
    meldung               TEXT,
    zeilen_gelesen        INTEGER DEFAULT 0,
    zeilen_uebernommen    INTEGER DEFAULT 0,
    zeilen_uebersprungen  INTEGER DEFAULT 0,
    menge_gelesen         REAL DEFAULT 0,
    menge_uebersprungen   REAL DEFAULT 0,
    kws                   TEXT,                   -- JSON-Liste [[jahr, kw], ...]
    warnungen             TEXT                    -- JSON-Liste von Warnungen
);
CREATE INDEX IF NOT EXISTS ix_imports_sha ON imports(sha256);

CREATE TABLE IF NOT EXISTS sales_rows (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    import_id                 INTEGER NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    datum                     TEXT,
    lieferantennummer         TEXT,
    artikelnummer             TEXT,
    lieferantenartikelnummer  TEXT,
    bezeichnung               TEXT,
    verkaufsfiliale           TEXT,
    verkaufsmenge             REAL,
    vorgangsdatum             TEXT,
    landmeld                  TEXT,
    jahr                      INTEGER,
    kw                        INTEGER,
    row_hash                  TEXT NOT NULL
);
-- bewusst NICHT eindeutig, damit "Duplikate bereinigen" Altbestände finden kann
CREATE INDEX IF NOT EXISTS ix_sales_hash ON sales_rows(row_hash);
CREATE INDEX IF NOT EXISTS ix_sales_jahr_kw ON sales_rows(jahr, kw);
CREATE INDEX IF NOT EXISTS ix_sales_import ON sales_rows(import_id);

CREATE TABLE IF NOT EXISTS skipped_rows (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    import_id                 INTEGER NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    grund                     TEXT NOT NULL,
    datum                     TEXT,
    lieferantennummer         TEXT,
    artikelnummer             TEXT,
    lieferantenartikelnummer  TEXT,
    bezeichnung               TEXT,
    verkaufsfiliale           TEXT,
    verkaufsmenge             REAL,
    vorgangsdatum             TEXT,
    landmeld                  TEXT
);
CREATE INDEX IF NOT EXISTS ix_skipped_import ON skipped_rows(import_id);

CREATE TABLE IF NOT EXISTS stores (
    filial_id        TEXT PRIMARY KEY,
    nr               TEXT,
    bezirk           TEXT,
    name             TEXT,
    name_nr          TEXT,
    bundesland       TEXT,
    strasse          TEXT,
    land             TEXT,
    plz              TEXT,
    ort              TEXT,
    vertriebsleiter  TEXT,
    bp1              TEXT,
    bp2              TEXT,
    filialleiter     TEXT,
    gebiet           TEXT,
    status           TEXT
);

CREATE TABLE IF NOT EXISTS articles (
    atu_ref        TEXT PRIMARY KEY,
    wack_ref       TEXT,
    name           TEXT,
    produktgruppe  TEXT,
    notiz          TEXT
);

CREATE TABLE IF NOT EXISTS prices (
    atu_ref  TEXT NOT NULL,
    jahr     INTEGER NOT NULL,
    uvp      REAL,
    ek       REAL,
    PRIMARY KEY (atu_ref, jahr)
);

CREATE TABLE IF NOT EXISTS masterdata_changes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    zeitpunkt   TEXT NOT NULL,
    tabelle     TEXT NOT NULL,   -- filialen | artikel
    schluessel  TEXT NOT NULL,
    feld        TEXT NOT NULL,
    alt         TEXT,
    neu         TEXT,
    quelle      TEXT NOT NULL    -- erstimport | import | manuell
);

CREATE TABLE IF NOT EXISTS job_runs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    zeitpunkt           TEXT NOT NULL,
    ausloeser           TEXT NOT NULL,   -- zeitplan | manuell | nachgeholt
    ergebnis            TEXT,            -- Text für die Anzeige
    anzahl_importiert   INTEGER DEFAULT 0,
    fehler              INTEGER DEFAULT 0
);
"""


def verbinden(pfad: Path | str) -> sqlite3.Connection:
    """Öffnet die Datenbank und legt fehlende Tabellen an."""
    pfad = Path(pfad)
    if str(pfad) != ":memory:":
        pfad.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(pfad), timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(pfad) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    return conn


def jetzt() -> str:
    return datetime.now().isoformat(timespec="seconds")


def datenstand(conn: sqlite3.Connection) -> tuple:
    """Kennung des aktuellen Datenstands.

    Ändert sich bei jedem Import, jeder Löschung und jeder Stammdatenänderung,
    auch wenn diese von einem anderen Prozess (Aufgabenplanung) kommt.
    Dient als Schlüssel für den Zwischenspeicher der Auswertungen.
    """
    row = conn.execute(
        """SELECT (SELECT COALESCE(MAX(id), 0) FROM imports),
                  (SELECT COUNT(*) FROM sales_rows),
                  (SELECT COALESCE(MAX(id), 0) FROM masterdata_changes),
                  (SELECT COUNT(*) FROM stores),
                  (SELECT COUNT(*) FROM prices)"""
    ).fetchone()
    return tuple(row)
