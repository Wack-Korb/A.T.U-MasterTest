from datetime import date, datetime

from conftest import KOPF, wochendatei, zeile

from core import auswertung, importer


def test_kopfzeile_wird_auch_unterhalb_gefunden(conn_mit_stammdaten):
    inhalt = wochendatei([zeile()], leerzeilen_oben=3)
    e = importer.importiere(conn_mit_stammdaten, inhalt, "kw01.csv", "upload")
    assert e.status == "ok"
    assert e.zeilen_uebernommen == 1


def test_pflichtspalte_fehlt_wird_abgelehnt(conn):
    kopf = [k for k in KOPF if k != "Verkaufsmenge"]
    inhalt = wochendatei([zeile()[:6] + zeile()[7:]], kopf=kopf)
    e = importer.importiere(conn, inhalt, "kaputt.csv", "upload")
    assert e.status == "fehler"
    assert "Verkaufsmenge" in e.meldung
    row = conn.execute("SELECT status FROM imports WHERE id = ?", (e.import_id,)).fetchone()
    assert row["status"] == "fehler"
    assert conn.execute("SELECT COUNT(*) FROM sales_rows").fetchone()[0] == 0


def test_datei_duplikat_auch_umbenannt(conn_mit_stammdaten):
    inhalt = wochendatei([zeile()])
    assert importer.importiere(conn_mit_stammdaten, inhalt, "kw01.csv", "upload").status == "ok"
    assert importer.importiere(conn_mit_stammdaten, inhalt, "kw01.csv", "upload").status == "duplikat"
    assert importer.importiere(conn_mit_stammdaten, inhalt, "umbenannt.csv", "upload").status == "duplikat"
    assert conn_mit_stammdaten.execute("SELECT COUNT(*) FROM imports").fetchone()[0] == 1


def test_zeilen_duplikate_ueber_dateien_und_in_datei(conn_mit_stammdaten):
    kw1 = [zeile(menge=2), zeile(filiale="F_0002", menge=3)]
    importer.importiere(conn_mit_stammdaten, wochendatei(kw1), "kw01.csv", "upload")

    # Datei für KW 2 enthält KW 1 noch einmal + eine Zeile doppelt
    kw2_zeile = zeile(menge=5, tag=date(2026, 1, 12))
    inhalt = wochendatei(kw1 + [kw2_zeile, kw2_zeile])
    e = importer.importiere(conn_mit_stammdaten, inhalt, "kw02.csv", "upload")
    assert e.status == "ok"
    assert e.zeilen_gelesen == 4
    assert e.zeilen_uebernommen == 1
    assert e.zeilen_uebersprungen == 3
    gruende = [r[0] for r in conn_mit_stammdaten.execute(
        "SELECT grund FROM skipped_rows WHERE import_id = ?", (e.import_id,))]
    assert sorted(gruende) == sorted(["schon vorhanden (identische Zeile)"] * 2 + ["doppelt in dieser Datei"])
    assert any(w["typ"] == "ueberlappende_kw" for w in e.warnungen)

    # Abnahme 5: Summe im Dashboard = Summe Datei - übersprungene Menge
    df = auswertung.lade_daten(conn_mit_stammdaten)
    imp = conn_mit_stammdaten.execute(
        "SELECT menge_gelesen, menge_uebersprungen FROM imports WHERE id = ?", (e.import_id,)).fetchone()
    assert df[df.import_id == e.import_id]["stueck"].sum() == imp["menge_gelesen"] - imp["menge_uebersprungen"]
    # KW 2/2026 (05./06.01.) bleibt unverändert bei 5 Stück
    assert df[(df.jahr == 2026) & (df.kw == 2)]["stueck"].sum() == 5


def test_excel_seriennummer_und_textdatum(conn_mit_stammdaten):
    z1 = zeile()
    z1[7] = 46027  # Excel-Seriennummer = 05.01.2026
    z2 = zeile(menge=1)
    z2[7] = "12.01.2026"
    e = importer.importiere(conn_mit_stammdaten, wochendatei([z1, z2]), "d.csv", "upload")
    assert e.zeilen_uebernommen == 2
    kws = sorted(r[0] for r in conn_mit_stammdaten.execute("SELECT kw FROM sales_rows"))
    assert kws == [2, 3]  # 05.01.2026 = KW 2, 12.01.2026 = KW 3


def test_iso_kw_am_jahreswechsel(conn_mit_stammdaten):
    # 29.12.2025 liegt in KW 1/2026, 01.01.2027 in KW 53/2026
    z1 = zeile(tag=datetime(2025, 12, 29))
    z2 = zeile(tag=datetime(2027, 1, 1), menge=7)
    importer.importiere(conn_mit_stammdaten, wochendatei([z1, z2]), "j.csv", "upload")
    rows = sorted(tuple(r) for r in conn_mit_stammdaten.execute("SELECT jahr, kw FROM sales_rows"))
    assert rows == [(2026, 1), (2026, 53)]


def test_unbekannte_filiale_und_artikel_als_warnung(conn_mit_stammdaten):
    inhalt = wochendatei([zeile(filiale="F_9999"), zeile(artikel="XX0001", wack="9999", bez="UNBEKANNT")])
    e = importer.importiere(conn_mit_stammdaten, inhalt, "u.csv", "upload")
    typen = {w["typ"] for w in e.warnungen}
    assert {"unbekannte_filiale", "unbekannter_artikel"} <= typen
    assert e.zeilen_uebernommen == 2  # trotzdem gespeichert


def test_ungueltige_zeilen_werden_uebersprungen(conn_mit_stammdaten):
    kaputt = zeile()
    kaputt[7] = "kein datum"
    e = importer.importiere(conn_mit_stammdaten, wochendatei([zeile(), kaputt]), "x.csv", "upload")
    assert e.zeilen_uebernommen == 1
    assert e.zeilen_uebersprungen == 1


def test_import_loeschen_entfernt_zeilen(conn_mit_stammdaten):
    e = importer.importiere(conn_mit_stammdaten, wochendatei([zeile(), zeile(menge=9)]), "a.csv", "upload")
    importer.import_loeschen(conn_mit_stammdaten, e.import_id)
    assert conn_mit_stammdaten.execute("SELECT COUNT(*) FROM sales_rows").fetchone()[0] == 0
    assert conn_mit_stammdaten.execute("SELECT COUNT(*) FROM skipped_rows").fetchone()[0] == 0
    # danach kann dieselbe Datei wieder importiert werden
    assert importer.importiere(conn_mit_stammdaten, wochendatei([zeile(), zeile(menge=9)]),
                               "a.csv", "upload").status == "ok"


def test_duplikate_bereinigen(conn_mit_stammdaten):
    e = importer.importiere(conn_mit_stammdaten, wochendatei([zeile()]), "a.csv", "upload")
    # künstlich eine identische Zeile einfügen (z. B. Altbestand)
    conn_mit_stammdaten.execute(
        "INSERT INTO sales_rows (import_id, datum, lieferantennummer, artikelnummer, "
        "lieferantenartikelnummer, bezeichnung, verkaufsfiliale, verkaufsmenge, vorgangsdatum, "
        "landmeld, jahr, kw, row_hash) SELECT import_id, datum, lieferantennummer, artikelnummer, "
        "lieferantenartikelnummer, bezeichnung, verkaufsfiliale, verkaufsmenge, vorgangsdatum, "
        "landmeld, jahr, kw, row_hash FROM sales_rows WHERE import_id = ?", (e.import_id,))
    conn_mit_stammdaten.commit()
    assert len(importer.finde_duplikate(conn_mit_stammdaten)) == 1
    assert importer.duplikate_bereinigen(conn_mit_stammdaten) == 1
    assert conn_mit_stammdaten.execute("SELECT COUNT(*) FROM sales_rows").fetchone()[0] == 1
    assert importer.finde_duplikate(conn_mit_stammdaten) == []
