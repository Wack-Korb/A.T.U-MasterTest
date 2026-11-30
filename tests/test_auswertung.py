from datetime import date

import pytest
from conftest import wochendatei, zeile

from core import auswertung, importer, stammdaten
from core.auswertung import Filter


@pytest.fixture
def daten(conn_mit_stammdaten):
    c = conn_mit_stammdaten
    zeilen_2025 = [zeile(menge=1, tag=date(2025, 1, 6)), zeile(filiale="F_0002", menge=4, tag=date(2025, 1, 7))]
    zeilen_2026 = [
        zeile(menge=2, tag=date(2026, 1, 5)),                                # F_0001 BA2120 KW2
        zeile(filiale="F_0002", menge=3, tag=date(2026, 1, 6)),              # F_0002 BA2120 KW2
        zeile(filiale="F_0002", artikel="WA1255", wack="1230", bez="P21S FELGENREINIGER 750ML",
              menge=1, tag=date(2026, 1, 13)),                               # KW3
        zeile(filiale="F_9999", menge=10, tag=date(2026, 1, 13)),            # unbekannte Filiale
    ]
    importer.importiere(c, wochendatei(zeilen_2025), "2025.csv", "upload")
    importer.importiere(c, wochendatei(zeilen_2026), "2026.csv", "upload")
    return c


def test_umsatz_menge_mal_uvp_des_jahres(daten):
    df = auswertung.lade_daten(daten)
    z = df[(df.jahr == 2026) & (df.filial_id == "F_0001")].iloc[0]
    assert z["umsatz"] == pytest.approx(33.60)   # 2 x 16,80
    z25 = df[(df.jahr == 2025) & (df.filial_id == "F_0001")].iloc[0]
    assert z25["umsatz"] == pytest.approx(15.50)  # UVP 2025


def test_nicht_zugeordnet_bleibt_erhalten(daten):
    df = auswertung.lade_daten(daten)
    f = Filter(jahr=2026)
    k = auswertung.kennzahlen(df, auswertung.lade_filialen_df(daten), f)
    assert k.stueck == 16
    assert k.zeilen_nicht_zugeordnet == 1
    nz = auswertung.nicht_zugeordnet(df, f)
    assert "F_9999" in set(nz["Wert"])
    t = auswertung.vergleichstabelle(df, auswertung.lade_filialen_df(daten), f, ["gebiet"])
    assert auswertung.NICHT_ZUGEORDNET in set(t["Gebiet"])


def test_produktgruppe_aus_regel():
    assert stammdaten.produktgruppe_aus_ref("1230") == "P21S"
    assert stammdaten.produktgruppe_aus_ref("2100") == "A1"
    assert stammdaten.produktgruppe_aus_ref("1700") == "CW"
    assert stammdaten.produktgruppe_aus_ref("8181") == "Zubehör"
    assert stammdaten.produktgruppe_aus_ref("V101002") == "Bars"


def test_kennzahlen_und_vorjahr(daten):
    df = auswertung.lade_daten(daten)
    fdf = auswertung.lade_filialen_df(daten)
    k = auswertung.kennzahlen(df, fdf, Filter(jahr=2026, kw_von=2, kw_bis=2))
    assert k.stueck == 5
    assert k.stueck_vj == 5          # KW 2/2025: 1 + 4
    assert k.stueck_veraenderung == 0
    assert k.aktive_filialen == 2     # F_0003 ist inaktiv
    assert k.stueck_pro_filiale == 2.5


def test_filterkombinationen(daten):
    df = auswertung.lade_daten(daten)
    fdf = auswertung.lade_filialen_df(daten)
    f = Filter(jahr=2026, gebiete=["Gebiet 2"], produktgruppen=["P21S"])
    assert auswertung.filtern(df, f)["stueck"].sum() == 1
    f = Filter(jahr=2026, staedte=["Beispielstadt"], kw_von=2, kw_bis=2)
    assert auswertung.filtern(df, f)["stueck"].sum() == 3
    f = Filter(jahr=2026, vls=["VL Platzhalter 1"], bps=["BP 2"])
    assert auswertung.filtern(df, f).empty
    k = auswertung.kennzahlen(df, fdf, Filter(jahr=2026, staedte=["Beispielstadt"]))
    assert k.aktive_filialen == 1


def test_vergleichstabelle_gebiet(daten):
    df = auswertung.lade_daten(daten)
    fdf = auswertung.lade_filialen_df(daten)
    t = auswertung.vergleichstabelle(df, fdf, Filter(jahr=2026, kw_von=1, kw_bis=3), ["gebiet"])
    g2 = t[t["Gebiet"] == "Gebiet 2"].iloc[0]
    assert g2["Stück 2026"] == 4
    assert g2["Stück 2025"] == 4
    assert g2["Diff. Stk."] == 0
    assert g2["Aktive Filialen"] == 1
    assert g2["Umsatz 2026"] == pytest.approx(3 * 16.8 + 21.0)


def test_stammdatenaenderung_wirkt_sofort(daten):
    stammdaten.aendern(daten, "filialen", [{"schluessel": "F_0001", "feld": "vertriebsleiter",
                                            "neu": "VL Platzhalter 9"}])
    df = auswertung.lade_daten(daten)
    assert set(df[df.filial_id == "F_0001"]["vertriebsleiter"]) == {"VL Platzhalter 9"}
