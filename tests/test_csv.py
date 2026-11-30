"""CSV-Import: Trennzeichen, Zeichensatz, Zahlen- und Datumsformate."""

from datetime import date

import pytest
from conftest import KOPF, wochendatei, wochendatei_xlsx, zeile

from core import importer


@pytest.mark.parametrize("trennzeichen,kodierung", [
    (";", "cp1252"),      # deutsches Excel-CSV
    (";", "utf-8-sig"),   # UTF-8 mit BOM
    (",", "utf-8"),
    ("\t", "utf-8"),
])
def test_trennzeichen_und_zeichensatz(conn_mit_stammdaten, trennzeichen, kodierung):
    inhalt = wochendatei([zeile(bez="ÖL-ADDITIV FÜR MOTOREN 250ML"), zeile(filiale="F_0002", menge=3)],
                         trennzeichen=trennzeichen, kodierung=kodierung)
    e = importer.importiere(conn_mit_stammdaten, inhalt, "kw.csv", "upload")
    assert e.status == "ok", e.meldung
    assert e.zeilen_uebernommen == 2
    bez = conn_mit_stammdaten.execute(
        "SELECT bezeichnung FROM sales_rows WHERE verkaufsfiliale = 'F_0001'").fetchone()[0]
    assert bez == "ÖL-ADDITIV FÜR MOTOREN 250ML"


def test_deutsche_zahlen_und_datumsformate(conn_mit_stammdaten):
    z1 = zeile(menge=1.5)                       # wird zu "1,5"
    z2 = zeile(menge=2)
    z2[7] = "2026-01-12"                        # ISO-Datum als Text
    z3 = zeile(menge=-1)                         # Retoure
    z3[7] = "12.01.2026 00:00"
    e = importer.importiere(conn_mit_stammdaten, wochendatei([z1, z2, z3]), "kw.csv", "upload")
    assert e.zeilen_uebernommen == 3
    rows = sorted(tuple(r) for r in conn_mit_stammdaten.execute(
        "SELECT kw, verkaufsmenge FROM sales_rows"))
    assert rows == [(2, 1.5), (3, -1.0), (3, 2.0)]


def test_fuehrende_nullen_bleiben_erhalten(conn_mit_stammdaten):
    z = zeile()
    z[3] = "0815"   # Lieferantenartikelnummer
    importer.importiere(conn_mit_stammdaten, wochendatei([z]), "kw.csv", "upload")
    assert conn_mit_stammdaten.execute(
        "SELECT lieferantenartikelnummer FROM sales_rows").fetchone()[0] == "0815"


def test_leere_csv(conn):
    e = importer.importiere(conn, b"", "leer.csv", "upload")
    assert e.status == "fehler"
    assert "Kopfzeile" in e.meldung


def test_falscher_dateityp(conn):
    e = importer.importiere(conn, b"irgendwas", "daten.pdf", "upload")
    assert e.status == "fehler"
    assert "nicht unterstützt" in e.meldung


def test_xlsx_wird_weiterhin_angenommen(conn_mit_stammdaten):
    e = importer.importiere(conn_mit_stammdaten, wochendatei_xlsx([zeile()]), "kw.xlsx", "upload")
    assert e.status == "ok"
    assert e.zeilen_uebernommen == 1


def test_gleiche_daten_als_csv_und_xlsx_sind_zeilen_duplikate(conn_mit_stammdaten):
    zeilen = [zeile(tag=date(2026, 1, 5)), zeile(filiale="F_0002", menge=3)]
    importer.importiere(conn_mit_stammdaten, wochendatei(zeilen), "kw02.csv", "upload")
    e = importer.importiere(conn_mit_stammdaten, wochendatei_xlsx(zeilen), "kw02_kopie.xlsx", "upload")
    assert e.status == "ok"
    assert e.zeilen_uebernommen == 0
    assert e.zeilen_uebersprungen == 2


def test_kopfzeile_mit_anderer_reihenfolge(conn_mit_stammdaten):
    kopf = list(reversed(KOPF))
    z = list(reversed(zeile()))
    e = importer.importiere(conn_mit_stammdaten, wochendatei([z], kopf=kopf), "kw.csv", "upload")
    assert e.zeilen_uebernommen == 1
