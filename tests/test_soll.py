"""Soll-Funktionen: Kurve, Ranking, Karte, Wochenreport, Jahresüberblick."""

from datetime import date
from io import BytesIO

import pandas as pd
import pytest
from conftest import wochendatei, zeile

from core import analysen, auswertung, berichte, export, importer
from core.auswertung import Filter


@pytest.fixture
def daten(conn_mit_stammdaten):
    c = conn_mit_stammdaten
    # PLZ ergänzen, damit die Karte Positionen hat
    c.execute("UPDATE stores SET plz = '10115' WHERE filial_id = 'F_0001'")   # Berlin
    c.execute("UPDATE stores SET plz = '80331' WHERE filial_id = 'F_0002'")   # München
    c.commit()
    z25 = [zeile(menge=4, tag=date(2025, 1, 7)), zeile(filiale="F_0002", menge=1, tag=date(2025, 1, 7)),
           zeile(menge=2, tag=date(2025, 1, 14)), zeile(filiale="F_0002", menge=2, tag=date(2025, 3, 4))]
    z26 = [zeile(menge=2, tag=date(2026, 1, 6)),                                   # KW 2
           zeile(filiale="F_0002", menge=5, tag=date(2026, 1, 6)),                 # KW 2
           zeile(menge=1, tag=date(2026, 1, 13)),                                  # KW 3
           zeile(filiale="F_0002", artikel="WA1255", wack="1230", bez="P21S", menge=3,
                 tag=date(2026, 1, 13)),                                           # KW 3
           zeile(filiale="F_0002", menge=1, tag=date(2026, 3, 3))]                # KW 10, März
    importer.importiere(c, wochendatei(z25), "2025.csv", "upload")
    importer.importiere(c, wochendatei(z26), "2026.csv", "upload")
    return auswertung.lade_daten(c), auswertung.lade_filialen_df(c)


def test_wochenverlauf(daten):
    df, _ = daten
    v = analysen.wochenverlauf(df, Filter(jahr=2026, kw_von=1, kw_bis=3))
    assert list(v["kw"]) == [1, 2, 3]
    assert list(v["stueck"]) == [0, 7, 4]
    assert list(v["stueck_vj"]) == [0, 5, 2]


def test_ranking_mit_vorwoche_und_vorjahr(daten):
    df, fdf = daten
    f = Filter(jahr=2026, kw_von=2, kw_bis=3)
    rt = analysen.ranking(df, fdf, f, "Vertriebsleiter", "Stück")
    assert list(rt["name"]) == ["VL Platzhalter 2", "VL Platzhalter 1"]
    assert list(rt["wert"]) == [8, 3]
    assert list(rt["rang"]) == [1, 2]
    assert list(rt["rang_vorwoche"]) == [1, 2]          # bis KW 2: VL2 = 5, VL1 = 2
    assert list(rt["wert_vj"]) == [1, 6]
    gewinner, verlierer = analysen.gewinner_verlierer(rt)
    assert list(gewinner["name"]) == ["VL Platzhalter 2"]
    assert list(verlierer["name"]) == ["VL Platzhalter 1"]


def test_ranking_pro_filiale(daten):
    df, fdf = daten
    rt = analysen.ranking(df, fdf, Filter(jahr=2026, kw_von=1, kw_bis=10), "Gebiet", "Umsatz pro Filiale")
    # Gebiet 2 hat 1 aktive Filiale (F_0003 inaktiv)
    g2 = rt[rt["name"] == "Gebiet 2"].iloc[0]
    assert g2["wert"] == pytest.approx(6 * 16.8 + 3 * 21.0)


def test_karte(daten):
    df, fdf = daten
    kd = analysen.karte(df, fdf, Filter(jahr=2026, kw_von=1, kw_bis=10))
    assert set(kd.staedte["stadt"]) == {"Musterstadt", "Beispielstadt"}
    berlin = kd.staedte[kd.staedte["stadt"] == "Musterstadt"].iloc[0]
    assert 52 < berlin["lat"] < 53 and 13 < berlin["lon"] < 14
    assert berlin["stueck"] == 3
    assert kd.anteil_verortet == 1.0
    assert kd.ohne_position.empty


def test_karte_ohne_plz(conn_mit_stammdaten):
    importer.importiere(conn_mit_stammdaten, wochendatei([zeile()]), "a.csv", "upload")
    df = auswertung.lade_daten(conn_mit_stammdaten)
    fdf = auswertung.lade_filialen_df(conn_mit_stammdaten)
    kd = analysen.karte(df, fdf, Filter(jahr=2026))
    assert len(kd.ohne_position) == 2      # beide aktiven Filialen ohne PLZ
    assert kd.anteil_verortet == 0.0


def test_plz_normalisieren():
    assert analysen.plz_normalisieren(1067) == "01067"
    assert analysen.plz_normalisieren("01067") == "01067"
    assert analysen.plz_normalisieren(None) == ""
    assert analysen.plz_normalisieren("A4400") == ""        # Österreich, nicht als 04400 deuten
    assert analysen.plz_normalisieren("#REF!") == ""
    assert analysen.plz_normalisieren("D-80331") == "80331"
    assert analysen.plz_normalisieren(80331.0) == "80331"
    assert len(analysen.plz_koordinaten()) > 8000


def test_ort_ersatz_bei_fehlender_plz():
    berlin = analysen.ort_position("Berlin")
    assert berlin and 52 < berlin[0] < 53
    lu = analysen.ort_position("Ludwigshafen")            # -> Ludwigshafen am Rhein
    assert lu and 49 < lu[0] < 50 and 8 < lu[1] < 9
    assert analysen.ort_position("Mülheim/Ruhr")
    assert analysen.ort_position("#N/A") is None


def test_jahresueberblick(daten):
    df, fdf = daten
    j = analysen.jahresueberblick(df, fdf, Filter(jahr=2026, kw_von=3, kw_bis=10))
    assert j.bis_kw == 10
    assert j.stueck == 12          # KW 1–10 (kw_von wird ignoriert)
    assert j.stueck_vj == 9
    maerz = j.monate[j.monate["monat"] == 3].iloc[0]
    assert maerz["stueck"] == 1 and maerz["stueck_vj"] == 2
    assert j.quartale["stueck"].sum() == 12
    assert j.produktgruppen["anteil"].sum() == pytest.approx(100)
    tabellen = analysen.jahresueberblick_tabellen(j)
    assert {"Kennzahlen", "Monate", "Top 5 Produkte", "Flop 5 Gebiete"} <= set(tabellen)
    # Excel-Export funktioniert
    xlsx = export.als_excel(tabellen)
    assert pd.read_excel(BytesIO(xlsx), sheet_name="Monate", header=2)["Stück 2026"].sum() == 12


def test_kw_und_kumuliert(daten):
    df, _ = daten
    t = analysen.kw_und_kumuliert(df, Filter(jahr=2026, kw_von=1, kw_bis=3), "vertriebsleiter")
    vl2 = t[t["Vertriebsleiter"] == "VL Platzhalter 2"].iloc[0]
    assert vl2["Stück KW 3"] == 3
    assert vl2["Stück KW 1–3"] == 8


def test_pdfs_werden_erzeugt(daten):
    df, fdf = daten
    f = Filter(jahr=2026, kw_von=1, kw_bis=10)
    woche = berichte.wochenreport_pdf(df, fdf, f)
    assert woche[:5] == b"%PDF-" and len(woche) > 2000
    jahr = berichte.jahresueberblick_pdf(analysen.jahresueberblick(df, fdf, f), f)
    assert jahr[:5] == b"%PDF-" and len(jahr) > 2000
