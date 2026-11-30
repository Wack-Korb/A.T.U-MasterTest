"""Import der wöchentlichen ATU-Datei (CSV; .xlsx wird zusätzlich angenommen).

Ablauf: Datei lesen (Zeichensatz und Trennzeichen automatisch) -> Kopfzeile finden -> Pflichtspalten prüfen ->
Zeilen normalisieren -> Duplikate (Datei und Zeile) prüfen -> speichern ->
Warnungen (unbekannte Filialen/Artikel, fehlende Preise, überlappende KWs).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

from openpyxl import load_workbook

from core.db import jetzt

# Feldname in der DB -> normalisierter Spaltenname in der ATU-Datei
FELDER: dict[str, str] = {
    "datum": "datum",
    "lieferantennummer": "lieferantennummer",
    "artikelnummer": "artikelnummer",
    "lieferantenartikelnummer": "lieferantenartikelnummer",
    "bezeichnung": "bezeichnung",
    "verkaufsfiliale": "verkaufsfiliale",
    "verkaufsmenge": "verkaufsmenge",
    "vorgangsdatum": "vorgangsdatum",
    "landmeld": "landmeld",
}
PFLICHT = ["artikelnummer", "verkaufsfiliale", "verkaufsmenge", "vorgangsdatum"]
SPALTEN_REIHENFOLGE = list(FELDER)

EXCEL_NULLDATUM = datetime(1899, 12, 30)


class ImportFehler(Exception):
    """Datei kann nicht importiert werden (z. B. Pflichtspalte fehlt)."""


@dataclass
class ImportErgebnis:
    dateiname: str
    status: str  # ok | duplikat | fehler
    meldung: str = ""
    import_id: int | None = None
    zeilen_gelesen: int = 0
    zeilen_uebernommen: int = 0
    zeilen_uebersprungen: int = 0
    warnungen: list[dict] = field(default_factory=list)


# ---------------------------------------------------------------- Hilfen


def normalisiere_kopf(wert) -> str:
    """'Datum - NICHT ALS FILTER' -> 'datumnichtalsfilter'."""
    if wert is None:
        return ""
    s = str(wert).strip().lower()
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    return re.sub(r"[^a-z0-9]", "", s)


EXCEL_FEHLER = {"#N/A", "#NV", "#REF!", "#BEZUG!", "#VALUE!", "#WERT!", "#DIV/0!", "#NAME?",
                "#NULL!", "#NUM!", "#ZAHL!"}


def text(wert) -> str:
    """Zellwert als bereinigter Text (Zahlen ohne '.0', Excel-Fehlerwerte wie #N/A -> leer)."""
    if wert is None:
        return ""
    if isinstance(wert, str) and wert.strip().upper() in EXCEL_FEHLER:
        return ""
    if isinstance(wert, float) and wert.is_integer():
        return str(int(wert))
    if isinstance(wert, (datetime, date)):
        return wert.isoformat()[:10]
    return str(wert).strip()


def lies_datum(wert) -> date | None:
    """Akzeptiert Datum, Excel-Seriennummer oder Text (TT.MM.JJJJ / JJJJ-MM-TT)."""
    if wert is None or wert == "":
        return None
    if isinstance(wert, datetime):
        return wert.date()
    if isinstance(wert, date):
        return wert
    if isinstance(wert, (int, float)):
        if 1 <= wert < 2958466:
            return (EXCEL_NULLDATUM + timedelta(days=float(wert))).date()
        return None
    s = str(wert).strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M:%S",
                "%d.%m.%Y %H:%M", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    try:  # Seriennummer als Text
        return lies_datum(float(s.replace(",", ".")))
    except ValueError:
        return None


def lies_zahl(wert) -> float | None:
    if wert is None or wert == "":
        return None
    if isinstance(wert, bool):
        return None
    if isinstance(wert, (int, float)):
        return float(wert)
    s = str(wert).strip().replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def zeilen_hash(zeile: dict) -> str:
    """SHA-256 über alle 9 Felder der ATU-Datei (normalisiert)."""
    teile = []
    for f in SPALTEN_REIHENFOLGE:
        v = zeile.get(f)
        if isinstance(v, float):
            v = repr(int(v)) if v.is_integer() else repr(v)
        teile.append("" if v is None else str(v))
    return hashlib.sha256("\x1f".join(teile).encode("utf-8")).hexdigest()


def datei_hash(inhalt: bytes) -> str:
    return hashlib.sha256(inhalt).hexdigest()


# ---------------------------------------------------------------- Lesen


def finde_spalten(kopf: list) -> dict[str, int]:
    """Ordnet Feldnamen den Spaltenpositionen zu (exakt vor Präfix)."""
    normal = [normalisiere_kopf(k) for k in kopf]
    zuordnung: dict[str, int] = {}
    for feld, name in FELDER.items():
        for i, k in enumerate(normal):
            if k == name and i not in zuordnung.values():
                zuordnung[feld] = i
                break
    for feld, name in FELDER.items():  # z. B. "Datum - NICHT ALS FILTER NUTZEN"
        if feld in zuordnung:
            continue
        for i, k in enumerate(normal):
            if k.startswith(name) and i not in zuordnung.values():
                zuordnung[feld] = i
                break
    return zuordnung


DATEITYPEN = (".csv", ".xlsx")  # CSV ist das Standardformat der ATU-Datei


def _csv_text(inhalt: bytes) -> str:
    """Erkennt den Zeichensatz: UTF-8 (mit/ohne BOM), sonst Windows-1252 (typisch für Excel-CSV)."""
    for kodierung in ("utf-8-sig", "cp1252"):
        try:
            return inhalt.decode(kodierung)
        except UnicodeDecodeError:
            continue
    return inhalt.decode("latin-1")


def _csv_trennzeichen(text_: str) -> str:
    """Erkennt das Trennzeichen (; , Tab |). Standard bei deutschen Dateien: Semikolon."""
    probe = "\n".join(text_.splitlines()[:20])
    try:
        return csv.Sniffer().sniff(probe, delimiters=";,\t|").delimiter
    except csv.Error:
        zaehler = {z: probe.count(z) for z in ";,\t|"}
        return max(zaehler, key=zaehler.get) if any(zaehler.values()) else ";"


def _zeilen_aus_csv(inhalt: bytes) -> list[list]:
    text_ = _csv_text(inhalt)
    if not text_.strip():
        return []
    leser = csv.reader(io.StringIO(text_, newline=""), delimiter=_csv_trennzeichen(text_))
    return [[(z.strip() if z.strip() != "" else None) for z in zeile] for zeile in leser]


def _zeilen_aus_xlsx(inhalt: bytes) -> list[list]:
    try:
        wb = load_workbook(io.BytesIO(inhalt), read_only=True, data_only=True)
    except Exception as e:  # beschädigte oder falsche Datei
        raise ImportFehler(f"Datei kann nicht als Excel (.xlsx) gelesen werden: {e}") from e
    try:
        # Erstes Blatt mit passender Kopfzeile
        for ws in wb.worksheets:
            zeilen = [list(r) for r in ws.iter_rows(values_only=True)]
            if _finde_kopf(zeilen) is not None:
                return zeilen
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)] if wb.worksheets else []
    finally:
        wb.close()


def _finde_kopf(zeilen: list[list]) -> tuple[int, dict] | None:
    """Sucht die Kopfzeile in den ersten 10 Zeilen (mind. 3 Pflichtspalten erkannt)."""
    bester = None
    for nr, row in enumerate(zeilen[:10]):
        zuordnung = finde_spalten(list(row or []))
        treffer = sum(1 for p in PFLICHT if p in zuordnung)
        if treffer >= 3 and (bester is None or len(zuordnung) > len(bester[1])):
            bester = (nr, zuordnung)
    return bester


class Fortschritt:
    """Meldet den Fortschritt (0–100 %) an eine Funktion, z. B. einen Fortschrittsbalken.

    Meldet nur, wenn sich die ganze Prozentzahl ändert (schont die Oberfläche).
    """

    def __init__(self, melden: Callable[[float, str], None] | None):
        self._melden = melden
        self._letzter = -1

    def __call__(self, anteil: float, text: str) -> None:
        if self._melden is None:
            return
        anteil = max(0.0, min(1.0, anteil))
        prozent = int(anteil * 100)
        if prozent != self._letzter or anteil >= 1.0:
            self._letzter = prozent
            self._melden(anteil, text)

    def abschnitt(self, von: float, bis: float, text: str) -> Callable[[float], None]:
        """Unterfortschritt: 0..1 innerhalb eines Abschnitts -> von..bis insgesamt."""
        return lambda a: self(von + (bis - von) * a, text)


def lies_wochendatei(inhalt: bytes, dateiname: str = "datei.csv",
                     fortschritt: Callable[[float], None] | None = None) -> tuple[list[dict], list[dict]]:
    """Liest die Wochendatei (.csv oder .xlsx). Gibt (gültige Zeilen, ungültige Zeilen) zurück.

    Wirft ImportFehler, wenn das Format nicht passt oder Pflichtspalten fehlen.
    fortschritt: wird mit 0..1 aufgerufen, während die Zeilen aufbereitet werden.
    """
    endung = Path(dateiname).suffix.lower()
    if endung == ".xlsx" or inhalt[:2] == b"PK":   # .xlsx ist ein ZIP-Archiv
        zeilen = _zeilen_aus_xlsx(inhalt)
    elif endung in ("", ".csv", ".txt"):
        zeilen = _zeilen_aus_csv(inhalt)
    else:
        raise ImportFehler(f"Dateityp „{endung}“ wird nicht unterstützt. Erwartet: .csv")

    kopf = _finde_kopf(zeilen)
    if kopf is None:
        raise ImportFehler(
            "Keine Kopfzeile gefunden. Erwartet werden u. a. die Spalten "
            + ", ".join(p.capitalize() for p in PFLICHT) + "."
        )
    kopf_nr, zuordnung = kopf
    fehlend = [p for p in PFLICHT if p not in zuordnung]
    if fehlend:
        raise ImportFehler("Pflichtspalte fehlt: " + ", ".join(f.capitalize() for f in fehlend))

    gueltig: list[dict] = []
    ungueltig: list[dict] = []
    daten_zeilen = zeilen[kopf_nr + 1:]
    gesamt = max(len(daten_zeilen), 1)
    for nr, row in enumerate(daten_zeilen):
        if fortschritt and nr % 2000 == 0:
            fortschritt(nr / gesamt)
        if not row or all(v is None or str(v).strip() == "" for v in row):
            continue
        roh = {f: (row[i] if i < len(row) else None) for f, i in zuordnung.items()}
        zeile = {f: None for f in SPALTEN_REIHENFOLGE}
        for f in ("lieferantennummer", "artikelnummer", "lieferantenartikelnummer",
                  "bezeichnung", "verkaufsfiliale", "landmeld"):
            zeile[f] = text(roh.get(f)) or None
        d = lies_datum(roh.get("datum"))
        zeile["datum"] = d.isoformat() if d else (text(roh.get("datum")) or None)
        vd = lies_datum(roh.get("vorgangsdatum"))
        zeile["vorgangsdatum"] = vd.isoformat() if vd else (text(roh.get("vorgangsdatum")) or None)
        zeile["verkaufsmenge"] = lies_zahl(roh.get("verkaufsmenge"))

        if vd is None or zeile["verkaufsmenge"] is None or not zeile["verkaufsfiliale"] \
                or not zeile["artikelnummer"]:
            zeile["grund"] = "ungültig (Datum, Menge, Filiale oder Artikel fehlt)"
            ungueltig.append(zeile)
            continue
        iso = vd.isocalendar()
        zeile["jahr"], zeile["kw"] = iso.year, iso.week
        gueltig.append(zeile)
    return gueltig, ungueltig


# ---------------------------------------------------------------- Prüfen


def ist_duplikat_datei(conn: sqlite3.Connection, dateiname: str, sha: str) -> sqlite3.Row | None:
    """Wurde diese Datei (gleicher Name oder Inhalt) schon erfolgreich importiert?"""
    return conn.execute(
        "SELECT id, dateiname, zeitpunkt FROM imports "
        "WHERE status = 'ok' AND (sha256 = ? OR lower(dateiname) = lower(?)) "
        "ORDER BY id LIMIT 1",
        (sha, dateiname),
    ).fetchone()


def _vorhandene_hashes(conn: sqlite3.Connection, hashes: list[str],
                       fortschritt: Callable[[float], None] | None = None) -> set[str]:
    gefunden: set[str] = set()
    for i in range(0, len(hashes), 500):
        if fortschritt:
            fortschritt(i / max(len(hashes), 1))
        teil = hashes[i:i + 500]
        platz = ",".join("?" * len(teil))
        gefunden.update(
            r[0] for r in conn.execute(
                f"SELECT DISTINCT row_hash FROM sales_rows WHERE row_hash IN ({platz})", teil
            )
        )
    return gefunden


def _warnungen(conn: sqlite3.Connection, zeilen: list[dict], kws_vorher: set) -> list[dict]:
    warnungen: list[dict] = []
    filialen = {z["verkaufsfiliale"] for z in zeilen}
    bekannt_f = {r[0] for r in conn.execute("SELECT filial_id FROM stores")}
    unbekannt_f = sorted(filialen - bekannt_f)
    if unbekannt_f:
        warnungen.append({
            "typ": "unbekannte_filiale",
            "text": f"{len(unbekannt_f)} Filiale(n) nicht in den Stammdaten",
            "werte": unbekannt_f,
        })

    artikel = {z["artikelnummer"] for z in zeilen}
    bekannt_a = {r[0] for r in conn.execute("SELECT atu_ref FROM articles")}
    unbekannt_a = sorted(artikel - bekannt_a)
    if unbekannt_a:
        warnungen.append({
            "typ": "unbekannter_artikel",
            "text": f"{len(unbekannt_a)} Artikel nicht in den Stammdaten",
            "werte": unbekannt_a,
        })

    preise = {(r[0], r[1]) for r in conn.execute(
        "SELECT atu_ref, jahr FROM prices WHERE uvp IS NOT NULL")}
    ohne_preis = sorted({f"{z['artikelnummer']} ({z['jahr']})" for z in zeilen
                         if z["artikelnummer"] in bekannt_a
                         and (z["artikelnummer"], z["jahr"]) not in preise})
    if ohne_preis:
        warnungen.append({
            "typ": "fehlender_preis",
            "text": f"{len(ohne_preis)} Artikel ohne UVP für das Verkaufsjahr (Umsatz = 0)",
            "werte": ohne_preis,
        })

    ueberlappend = sorted({(z["jahr"], z["kw"]) for z in zeilen} & kws_vorher)
    if ueberlappend:
        warnungen.append({
            "typ": "ueberlappende_kw",
            "text": f"{len(ueberlappend)} KW(s) waren schon aus früheren Importen vorhanden",
            "werte": [f"KW {kw}/{j}" for j, kw in ueberlappend],
        })
    return warnungen


# ---------------------------------------------------------------- Import


BLOCKGROESSE = 5000  # Zeilen je Schreibvorgang (für die Fortschrittsanzeige)


def importiere(conn: sqlite3.Connection, inhalt: bytes, dateiname: str, quelle: str,
               fortschritt: Callable[[float, str], None] | None = None) -> ImportErgebnis:
    """Importiert eine Wochendatei. quelle: 'ordner' oder 'upload'.

    fortschritt: optional, wird mit (Anteil 0..1, Text) aufgerufen, z. B. für einen Balken.
    """
    melde = Fortschritt(fortschritt)
    melde(0.0, "Datei wird geprüft")
    sha = datei_hash(inhalt)
    doppelt = ist_duplikat_datei(conn, dateiname, sha)
    if doppelt:
        melde(1.0, "Bereits importiert")
        return ImportErgebnis(
            dateiname, "duplikat",
            f"Bereits importiert am {doppelt['zeitpunkt'][:16].replace('T', ' ')} "
            f"als „{doppelt['dateiname']}“. Kein zweiter Import.",
            import_id=doppelt["id"],
        )

    melde(0.05, "Datei wird gelesen")
    try:
        zeilen, ungueltig = lies_wochendatei(
            inhalt, dateiname, melde.abschnitt(0.10, 0.45, "Zeilen werden aufbereitet"))
    except ImportFehler as e:
        cur = conn.execute(
            "INSERT INTO imports (dateiname, sha256, quelle, zeitpunkt, status, meldung) "
            "VALUES (?, ?, ?, ?, 'fehler', ?)",
            (dateiname, sha, quelle, jetzt(), str(e)),
        )
        conn.commit()
        melde(1.0, "Fehler")
        return ImportErgebnis(dateiname, "fehler", str(e), import_id=cur.lastrowid)

    melde(0.45, "Duplikate werden geprüft")
    kws_vorher = {(r[0], r[1]) for r in conn.execute("SELECT DISTINCT jahr, kw FROM sales_rows")}

    for z in zeilen:
        z["row_hash"] = zeilen_hash(z)
    vorhanden = _vorhandene_hashes(conn, [z["row_hash"] for z in zeilen],
                                   melde.abschnitt(0.50, 0.60, "Duplikate werden geprüft"))

    neu: list[dict] = []
    uebersprungen: list[dict] = list(ungueltig)
    gesehen: set[str] = set()
    for z in zeilen:
        if z["row_hash"] in vorhanden:
            z["grund"] = "schon vorhanden (identische Zeile)"
            uebersprungen.append(z)
        elif z["row_hash"] in gesehen:
            z["grund"] = "doppelt in dieser Datei"
            uebersprungen.append(z)
        else:
            gesehen.add(z["row_hash"])
            neu.append(z)

    melde(0.60, "Zuordnung zu Stammdaten wird geprüft")
    warnungen = _warnungen(conn, zeilen, kws_vorher) if zeilen else []
    if ungueltig:
        warnungen.append({
            "typ": "ungueltige_zeilen",
            "text": f"{len(ungueltig)} Zeile(n) ungültig und nicht übernommen",
            "werte": [],
        })
    if not zeilen and not ungueltig:
        warnungen.append({"typ": "leer", "text": "Die Datei enthält keine Datenzeilen", "werte": []})

    kws = sorted({(z["jahr"], z["kw"]) for z in neu})
    menge_gelesen = sum(z["verkaufsmenge"] or 0 for z in zeilen) + sum(
        z["verkaufsmenge"] or 0 for z in ungueltig)
    menge_ueber = sum(z["verkaufsmenge"] or 0 for z in uebersprungen)

    with conn:
        cur = conn.execute(
            """INSERT INTO imports (dateiname, sha256, quelle, zeitpunkt, status, meldung,
                   zeilen_gelesen, zeilen_uebernommen, zeilen_uebersprungen,
                   menge_gelesen, menge_uebersprungen, kws, warnungen)
               VALUES (?, ?, ?, ?, 'ok', ?, ?, ?, ?, ?, ?, ?, ?)""",
            (dateiname, sha, quelle, jetzt(), None,
             len(zeilen) + len(ungueltig), len(neu), len(uebersprungen),
             menge_gelesen, menge_ueber, json.dumps(kws), json.dumps(warnungen, ensure_ascii=False)),
        )
        import_id = cur.lastrowid
        speichern = melde.abschnitt(0.65, 0.97, "Zeilen werden gespeichert")
        sql_neu = (f"""INSERT INTO sales_rows (import_id, {", ".join(SPALTEN_REIHENFOLGE)}, jahr, kw, row_hash)
                       VALUES (?, {", ".join("?" * len(SPALTEN_REIHENFOLGE))}, ?, ?, ?)""")
        for i in range(0, len(neu), BLOCKGROESSE):
            speichern(i / max(len(neu), 1))
            conn.executemany(sql_neu, [
                (import_id, *[z[f] for f in SPALTEN_REIHENFOLGE], z["jahr"], z["kw"], z["row_hash"])
                for z in neu[i:i + BLOCKGROESSE]])
        melde(0.97, "Übersprungene Zeilen werden protokolliert")
        conn.executemany(
            f"""INSERT INTO skipped_rows (import_id, grund, {", ".join(SPALTEN_REIHENFOLGE)})
                VALUES (?, ?, {", ".join("?" * len(SPALTEN_REIHENFOLGE))})""",
            [(import_id, z["grund"], *[z.get(f) for f in SPALTEN_REIHENFOLGE]) for z in uebersprungen],
        )

    melde(1.0, "Fertig")
    meldung = f"{len(neu)} Zeilen übernommen"
    if uebersprungen:
        meldung += f", {len(uebersprungen)} übersprungen"
    return ImportErgebnis(
        dateiname, "ok", meldung, import_id=import_id,
        zeilen_gelesen=len(zeilen) + len(ungueltig),
        zeilen_uebernommen=len(neu), zeilen_uebersprungen=len(uebersprungen),
        warnungen=warnungen,
    )


def importiere_pfad(conn: sqlite3.Connection, pfad: Path, quelle: str) -> ImportErgebnis:
    return importiere(conn, Path(pfad).read_bytes(), Path(pfad).name, quelle)


# ---------------------------------------------------------------- Historie


def import_loeschen(conn: sqlite3.Connection, import_id: int) -> None:
    """Löscht einen Import mit allen seinen Zeilen."""
    with conn:
        conn.execute("DELETE FROM imports WHERE id = ?", (import_id,))


def finde_duplikate(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Identische Zeilen im gesamten Bestand (eine Zeile je Gruppe, mit Anzahl)."""
    return conn.execute(
        """SELECT row_hash, COUNT(*) AS anzahl, MIN(id) AS behalten_id,
                  verkaufsfiliale, artikelnummer, bezeichnung, vorgangsdatum, verkaufsmenge
           FROM sales_rows GROUP BY row_hash HAVING COUNT(*) > 1
           ORDER BY vorgangsdatum"""
    ).fetchall()


def duplikate_bereinigen(conn: sqlite3.Connection) -> int:
    """Entfernt alle Kopien identischer Zeilen, die älteste bleibt. Gibt Anzahl gelöschter Zeilen."""
    with conn:
        cur = conn.execute(
            """DELETE FROM sales_rows WHERE id NOT IN (
                   SELECT MIN(id) FROM sales_rows GROUP BY row_hash)"""
        )
        return cur.rowcount
