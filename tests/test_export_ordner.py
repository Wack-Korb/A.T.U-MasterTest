import io
import os
import time
from datetime import datetime

import pandas as pd
import pytest
from conftest import wochendatei, zeile

from core import auswertung, export, format, ordnerpruefung
from core.auswertung import Filter


def test_export_enthaelt_gleiche_werte(conn_mit_stammdaten):
    from core import importer
    importer.importiere(conn_mit_stammdaten, wochendatei([zeile(), zeile(filiale="F_0002", menge=3)]),
                        "a.csv", "upload")
    df = auswertung.lade_daten(conn_mit_stammdaten)
    t = auswertung.vergleichstabelle(df, auswertung.lade_filialen_df(conn_mit_stammdaten),
                                     Filter(jahr=2026), ["gebiet"])
    daten = export.als_excel({"Gebiet": t}, info="Test")
    gelesen = pd.read_excel(io.BytesIO(daten), sheet_name="Gebiet", header=2)
    assert list(gelesen.columns) == list(t.columns)
    assert gelesen["Stück 2026"].sum() == t["Stück 2026"].sum()
    assert gelesen["Umsatz 2026"].sum() == pytest.approx(t["Umsatz 2026"].sum())


def test_termine():
    # Montag 10:00
    mo = datetime(2026, 11, 30, 9, 59)          # Montag kurz vor 10
    assert ordnerpruefung.letzter_termin(mo, 0, 10, 0) == datetime(2026, 11, 23, 10, 0)
    assert ordnerpruefung.letzter_termin(datetime(2026, 11, 30, 10, 0), 0, 10, 0) == datetime(2026, 11, 30, 10, 0)
    assert ordnerpruefung.naechster_termin(datetime(2026, 12, 2, 8, 0), 0, 10, 0) == datetime(2026, 12, 7, 10, 0)


def test_ordnerpruefung_und_nachholen(conn_mit_stammdaten, tmp_path):
    c = conn_mit_stammdaten
    ordner = tmp_path / "eingang"
    ordner.mkdir()
    (ordner / "kw01.csv").write_bytes(wochendatei([zeile()]))
    (ordner / "~$kw01.csv").write_bytes(b"sperrdatei")
    (ordner / "notiz.txt").write_text("ignorieren")

    assert ordnerpruefung.pruefung_faellig(c, datetime.now(), 0, 10, 0)
    assert ordnerpruefung.neue_dateien_im_ordner(c, ordner) == ["kw01.csv"]
    e = ordnerpruefung.ordner_pruefen(c, ordner, "nachgeholt", wartezeit=0)
    assert e.anzahl_importiert == 1
    assert not ordnerpruefung.pruefung_faellig(c, datetime.now(), 0, 10, 0)

    # zweiter Lauf: nichts Neues
    e2 = ordnerpruefung.ordner_pruefen(c, ordner, "manuell", wartezeit=0)
    assert e2.anzahl_importiert == 0
    assert e2.zusammenfassung() == "Keine neuen Dateien gefunden"
    assert c.execute("SELECT COUNT(*) FROM job_runs").fetchone()[0] == 2


def test_fehlerhafte_datei_nur_einmal(conn_mit_stammdaten, tmp_path):
    c = conn_mit_stammdaten
    (tmp_path / "falsch.csv").write_bytes(wochendatei([[1, 2]], kopf=["A", "B"]))
    alt = time.time() - 120
    os.utime(tmp_path / "falsch.csv", (alt, alt))
    e = ordnerpruefung.ordner_pruefen(c, tmp_path, "manuell", wartezeit=30)
    assert e.ergebnisse[0].status == "fehler"
    e2 = ordnerpruefung.ordner_pruefen(c, tmp_path, "manuell", wartezeit=30)
    assert e2.ergebnisse == []


def test_ordner_fehlt(conn, tmp_path):
    e = ordnerpruefung.ordner_pruefen(conn, tmp_path / "gibtsnicht", "zeitplan")
    assert "nicht gefunden" in e.fehler


def test_formate():
    assert format.zahl(1234567.8) == "1.234.568"
    assert format.euro(1234.5) == "1.234,50 €"
    assert format.prozent(12.345) == "+12,3 %"
    assert format.prozent(None) == "–"
    assert format.kw_liste([[2026, 1], [2026, 2], [2026, 3], [2026, 9]]) == "KW 1–3, 9/2026"
