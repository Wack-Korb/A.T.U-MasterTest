from pathlib import Path

import pytest
from conftest import ARTIKEL, FILIALEN, PROJEKT, stammdaten_datei

from core import stammdaten


def test_erstimport_einfache_tabelle(conn_mit_stammdaten):
    assert len(stammdaten.lade_filialen(conn_mit_stammdaten)) == 3
    artikel = stammdaten.lade_artikel(conn_mit_stammdaten)
    assert artikel["BA2120"]["uvp_2026"] == 16.8
    assert artikel["BA2120"]["ek_2025"] == 8.0
    assert artikel["WA1255"]["produktgruppe"] == "P21S"   # Regel, weil Datei keine Gruppe hat
    log = conn_mit_stammdaten.execute(
        "SELECT COUNT(*) FROM masterdata_changes WHERE quelle = 'erstimport'").fetchone()[0]
    assert log == 5


def test_aktualisierung_mit_vorschau(conn_mit_stammdaten):
    c = conn_mit_stammdaten
    filialen = [dict(f) for f in FILIALEN if f["filial_id"] != "F_0002"]   # F_0002 fehlt
    filialen[0]["vertriebsleiter"] = "VL Platzhalter 7"                    # geändert
    filialen.append({"filial_id": "F_0004", "name_nr": "Musterfiliale D l 4", "ort": "Neustadt",
                     "vertriebsleiter": "VL Platzhalter 1", "bp1": "BP 1", "gebiet": "Gebiet 1",
                     "status": "aktiv"})
    gelesen = stammdaten.lies_stammdaten_datei(stammdaten_datei(filialen))
    v = stammdaten.vorschau_filialen(c, gelesen)
    assert [d["filial_id"] for d in v.neu] == ["F_0004"]
    assert v.geaendert == [{"schluessel": "F_0001", "feld": "vertriebsleiter",
                            "alt": "VL Platzhalter 1", "neu": "VL Platzhalter 7"}]
    assert v.fehlend == ["F_0002"]
    # Vorschau schreibt noch nichts
    assert stammdaten.lade_filialen(c)["F_0001"]["vertriebsleiter"] == "VL Platzhalter 1"

    anzahl = stammdaten.uebernehmen(c, v, "import", fehlende_inaktiv=True)
    assert anzahl == {"neu": 1, "geaendert": 1, "inaktiv": 1}
    bestand = stammdaten.lade_filialen(c)
    assert bestand["F_0001"]["vertriebsleiter"] == "VL Platzhalter 7"
    assert bestand["F_0002"]["status"] == "inaktiv"
    log = c.execute("SELECT feld, alt, neu FROM masterdata_changes WHERE quelle = 'import' "
                    "AND schluessel = 'F_0001'").fetchone()
    assert tuple(log) == ("vertriebsleiter", "VL Platzhalter 1", "VL Platzhalter 7")


def test_preisaenderung_und_neues_jahr(conn_mit_stammdaten):
    artikel = [dict(a) for a in ARTIKEL]
    artikel[0]["uvp_2026"] = 17.5
    gelesen = stammdaten.lies_stammdaten_datei(stammdaten_datei(artikel=artikel))
    v = stammdaten.vorschau_artikel(conn_mit_stammdaten, gelesen)
    assert v.geaendert == [{"schluessel": "BA2120", "feld": "uvp_2026", "alt": 16.8, "neu": 17.5}]
    stammdaten.uebernehmen(conn_mit_stammdaten, v, "import")
    assert stammdaten.lade_artikel(conn_mit_stammdaten)["BA2120"]["uvp_2026"] == 17.5
    # Produktgruppe wurde nicht überschrieben (Datei hat keine Spalte dafür)
    assert stammdaten.lade_artikel(conn_mit_stammdaten)["BA2120"]["produktgruppe"] == "Bars"

    stammdaten.aendern(conn_mit_stammdaten, "artikel",
                       [{"schluessel": "WA1255", "feld": "uvp_2027", "neu": 22.0}])
    assert stammdaten.lade_artikel(conn_mit_stammdaten)["WA1255"]["uvp_2027"] == 22.0


def test_manuell_und_mehrfach(conn_mit_stammdaten):
    c = conn_mit_stammdaten
    n = stammdaten.mehrfach_aendern(c, ["F_0002", "F_0003"], "vertriebsleiter", "VL Platzhalter 5")
    assert n == 2
    # gleicher Wert erneut -> keine Änderung, kein Protokoll
    assert stammdaten.mehrfach_aendern(c, ["F_0002"], "vertriebsleiter", "VL Platzhalter 5") == 0
    stammdaten.neu_anlegen(c, "filialen", {"filial_id": "F_0010", "name_nr": "Neue Filiale l 10"})
    assert stammdaten.lade_filialen(c)["F_0010"]["status"] == "aktiv"
    with pytest.raises(ValueError):
        stammdaten.neu_anlegen(c, "filialen", {"filial_id": "F_0010"})


MASTER = PROJEKT / "Master Kopie 1.xlsm"


@pytest.mark.skipif(not MASTER.exists(), reason="Master-Datei nicht vorhanden")
def test_erstimport_aus_master_datei(conn):
    """Abnahme 2: Anzahl Filialen und Artikel wie im Excel."""
    from openpyxl import load_workbook

    wb = load_workbook(MASTER, read_only=True, data_only=True)
    erwartet_f = sum(1 for r in wb[stammdaten.BLATT_FILIALEN].iter_rows(min_row=5, max_col=1, values_only=True)
                     if r[0] not in (None, ""))
    erwartet_a = len({r[0] for r in wb[stammdaten.BLATT_PREISE].iter_rows(min_row=2, max_col=1, values_only=True)
                      if r[0] not in (None, "")})  # eindeutige ATU-Refs
    wb.close()

    gelesen = stammdaten.lies_stammdaten_datei(Path(MASTER).read_bytes())
    stammdaten.uebernehmen(conn, stammdaten.vorschau_filialen(conn, gelesen), "erstimport")
    v_art = stammdaten.vorschau_artikel(conn, gelesen)
    stammdaten.uebernehmen(conn, v_art, "erstimport")
    print("Doppelte ATU-Refs in der Master-Datei:", v_art.doppelt)
    filialen = stammdaten.lade_filialen(conn)
    artikel = stammdaten.lade_artikel(conn)
    assert len(filialen) == erwartet_f
    assert len(artikel) == erwartet_a
    assert filialen["F_0001"]["vertriebsleiter"]
    assert artikel["WA1255"]["uvp_2026"] == 21
    assert artikel["WA1255"]["produktgruppe"] == "P21S"
