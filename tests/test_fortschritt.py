"""Fortschrittsanzeige beim Import (Prozent steigt, endet bei 100 %)."""

from datetime import date, timedelta

from conftest import wochendatei, zeile

from core import importer, ordnerpruefung


def _protokoll():
    werte: list[tuple[float, str]] = []
    return werte, lambda anteil, text: werte.append((anteil, text))


def test_fortschritt_steigt_bis_100(conn_mit_stammdaten):
    # genug Zeilen, damit mehrere Speicherblöcke entstehen
    zeilen = [zeile(menge=i % 7 + 1, tag=date(2026, 1, 5) + timedelta(days=i % 60), filiale=f"F_{i % 3 + 1:04d}")
              for i in range(12_000)]
    werte, melden = _protokoll()
    e = importer.importiere(conn_mit_stammdaten, wochendatei(zeilen), "gross.csv", "upload", melden)
    assert e.status == "ok"
    anteile = [a for a, _ in werte]
    assert anteile[0] == 0.0
    assert anteile[-1] == 1.0
    assert anteile == sorted(anteile), "Fortschritt darf nicht zurückspringen"
    assert len(anteile) > 10
    texte = {t for _, t in werte}
    assert {"Zeilen werden aufbereitet", "Zeilen werden gespeichert", "Fertig"} <= texte


def test_fortschritt_bei_duplikat_und_fehler(conn_mit_stammdaten):
    inhalt = wochendatei([zeile()])
    importer.importiere(conn_mit_stammdaten, inhalt, "a.csv", "upload")
    werte, melden = _protokoll()
    importer.importiere(conn_mit_stammdaten, inhalt, "a.csv", "upload", melden)
    assert werte[-1] == (1.0, "Bereits importiert")

    werte, melden = _protokoll()
    importer.importiere(conn_mit_stammdaten, b"x;y\n1;2", "kaputt.csv", "upload", melden)
    assert werte[-1] == (1.0, "Fehler")


def test_fortschritt_ordnerpruefung(conn_mit_stammdaten, tmp_path):
    for n in range(3):
        (tmp_path / f"kw{n}.csv").write_bytes(wochendatei([zeile(menge=n + 1)]))
    werte, melden = _protokoll()
    ordnerpruefung.ordner_pruefen(conn_mit_stammdaten, tmp_path, "manuell", wartezeit=0, fortschritt=melden)
    anteile = [a for a, _ in werte]
    assert anteile == sorted(anteile)
    assert werte[-1] == (1.0, "Ordnerprüfung abgeschlossen")
    assert any(t.startswith("Datei 3/3") for _, t in werte)
