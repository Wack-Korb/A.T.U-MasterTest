"""Gemeinsame Test-Hilfen. Alle Namen sind Platzhalter (keine echten Personen)."""

from __future__ import annotations

import csv
import io
import sys
from datetime import date, datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from core import db, stammdaten  # noqa: E402

KOPF = ["Datum - NICHT ALS FILTER NUTZEN", "Lieferantennummer", "Artikelnummer",
        "Lieferantenartikelnummer", "Bezeichnung", "Verkaufsfiliale", "Verkaufsmenge",
        "Vorgangsdatum", "LandMeld"]


def zeile(filiale="F_0001", artikel="BA2120", menge=2, tag=date(2026, 1, 5),
          wack="V101002", bez="BARSLEAKS ORIGINAL 150ML"):
    return [tag, 2887, artikel, wack, bez, filiale, menge, tag, "BRD"]


def _csv_wert(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (date, datetime)):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, float):
        return str(v).replace(".", ",")
    return str(v)


def wochendatei(zeilen: list[list], kopf=KOPF, leerzeilen_oben: int = 0,
                trennzeichen: str = ";", kodierung: str = "cp1252") -> bytes:
    """ATU-Wochendatei als CSV (Standard: deutsches Excel-CSV mit Semikolon, Windows-1252)."""
    puffer = io.StringIO(newline="")
    schreiber = csv.writer(puffer, delimiter=trennzeichen, lineterminator="\r\n")
    for _ in range(leerzeilen_oben):
        schreiber.writerow([])
    schreiber.writerow(kopf)
    for z in zeilen:
        schreiber.writerow([_csv_wert(v) for v in z])
    return puffer.getvalue().encode(kodierung)


def wochendatei_xlsx(zeilen: list[list], kopf=KOPF, leerzeilen_oben: int = 0) -> bytes:
    """Dieselbe Datei als .xlsx (Ausweichformat)."""
    wb = Workbook()
    ws = wb.active
    for _ in range(leerzeilen_oben):
        ws.append([])
    ws.append(kopf)
    for z in zeilen:
        ws.append(z)
    puffer = io.BytesIO()
    wb.save(puffer)
    return puffer.getvalue()


def stammdaten_datei(filialen: list[dict] | None = None, artikel: list[dict] | None = None) -> bytes:
    """Einfache Stammdaten-Datei (nicht Master-Format)."""
    wb = Workbook()
    wb.remove(wb.active)
    if filialen is not None:
        ws = wb.create_sheet("Filialen")
        kopf = ["Filial-ID", "Filiale + Nr.", "Ort", "Vertriebsleiter", "Business Partner 1",
                "Gebiet", "Status"]
        ws.append(kopf)
        for f in filialen:
            ws.append([f.get(k) for k in ("filial_id", "name_nr", "ort", "vertriebsleiter", "bp1",
                                           "gebiet", "status")])
    if artikel is not None:
        ws = wb.create_sheet("Preise")
        ws.append(["ATU-Ref", "Dr. Wack-Ref", "Art.-Name", "Purchasing Price ATU 2025",
                   "ATU-Preise UVP ohne MwSt 2025", "ATU-Preise UVP ohne MwSt 2026"])
        for a in artikel:
            ws.append([a.get("atu_ref"), a.get("wack_ref"), a.get("name"), a.get("ek_2025"),
                       a.get("uvp_2025"), a.get("uvp_2026")])
    puffer = io.BytesIO()
    wb.save(puffer)
    return puffer.getvalue()


FILIALEN = [
    {"filial_id": "F_0001", "name_nr": "Musterfiliale A l 1", "ort": "Musterstadt",
     "vertriebsleiter": "VL Platzhalter 1", "bp1": "BP 1", "gebiet": "Gebiet 1", "status": "aktiv"},
    {"filial_id": "F_0002", "name_nr": "Musterfiliale B l 2", "ort": "Beispielstadt",
     "vertriebsleiter": "VL Platzhalter 2", "bp1": "BP 2", "gebiet": "Gebiet 2", "status": "aktiv"},
    {"filial_id": "F_0003", "name_nr": "Musterfiliale C l 3", "ort": "Beispielstadt",
     "vertriebsleiter": "VL Platzhalter 2", "bp1": "BP 2", "gebiet": "Gebiet 2", "status": "inaktiv"},
]
ARTIKEL = [
    {"atu_ref": "BA2120", "wack_ref": "V101002", "name": "BARSLEAKS ORIGINAL 150ML",
     "ek_2025": 8.0, "uvp_2025": 15.5, "uvp_2026": 16.8},
    {"atu_ref": "WA1255", "wack_ref": "1230", "name": "P21S FELGENREINIGER 750ML",
     "ek_2025": 7.64, "uvp_2025": 21.0, "uvp_2026": 21.0},
]


@pytest.fixture
def conn(tmp_path):
    c = db.verbinden(tmp_path / "test.sqlite")
    yield c
    c.close()


@pytest.fixture
def conn_mit_stammdaten(conn):
    gelesen = stammdaten.lies_stammdaten_datei(stammdaten_datei(FILIALEN, ARTIKEL))
    stammdaten.uebernehmen(conn, stammdaten.vorschau_filialen(conn, gelesen), "erstimport")
    stammdaten.uebernehmen(conn, stammdaten.vorschau_artikel(conn, gelesen), "erstimport")
    return conn
