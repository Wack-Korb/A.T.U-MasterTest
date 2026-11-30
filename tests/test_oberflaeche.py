"""Rauchtest der Oberfläche: Alle Seiten laufen ohne Fehler (Streamlit AppTest, ohne Browser)."""

from datetime import date

import pytest
import streamlit as st
from conftest import ARTIKEL, FILIALEN, PROJEKT, stammdaten_datei, wochendatei, zeile
from streamlit.testing.v1 import AppTest

from core import db, importer, stammdaten

SEITEN = ["seiten/dashboard.py", "seiten/datenimport.py", "seiten/stammdaten.py", "seiten/datenhistorie.py"]


@pytest.fixture
def umgebung(tmp_path, monkeypatch):
    monkeypatch.setenv("ATU_DB_PFAD", str(tmp_path / "ui.sqlite"))
    monkeypatch.setenv("ATU_IMPORT_ORDNER", str(tmp_path / "eingang"))
    (tmp_path / "eingang").mkdir()
    st.cache_resource.clear()
    st.cache_data.clear()
    conn = db.verbinden(tmp_path / "ui.sqlite")
    gelesen = stammdaten.lies_stammdaten_datei(stammdaten_datei(FILIALEN, ARTIKEL))
    stammdaten.uebernehmen(conn, stammdaten.vorschau_filialen(conn, gelesen), "erstimport")
    stammdaten.uebernehmen(conn, stammdaten.vorschau_artikel(conn, gelesen), "erstimport")
    importer.importiere(conn, wochendatei([zeile(tag=date(2025, 1, 6)), zeile(filiale="F_9999", menge=3)]),
                        "kw.csv", "upload")
    conn.close()
    yield
    st.cache_resource.clear()
    st.cache_data.clear()


def neue_app() -> AppTest:
    at = AppTest.from_file(str(PROJEKT / "app.py"), default_timeout=60)
    at.secrets["passwort"] = "test-passwort"
    return at


def test_ohne_passwort_gesperrt(umgebung):
    at = neue_app().run()
    assert not at.exception
    assert any("Passwort" in t.label for t in at.text_input)
    assert not at.tabs  # keine Inhalte sichtbar


def test_falsches_und_richtiges_passwort(umgebung):
    at = neue_app().run()
    at.text_input[0].input("falsch")
    at.button[0].click().run()
    assert any("falsch" in e.value for e in at.error)
    at.text_input[0].input("test-passwort")
    at.button[0].click().run()
    assert not at.exception
    assert at.session_state["angemeldet"]


@pytest.mark.parametrize("seite", SEITEN)
def test_seiten_laufen_ohne_fehler(umgebung, seite):
    at = neue_app()
    at.session_state["angemeldet"] = True
    at.run()
    at.switch_page(seite).run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.title


def test_jahresueberblick_ansicht(umgebung):
    at = neue_app()
    at.session_state["angemeldet"] = True
    at.session_state["ansicht"] = "Jahresüberblick"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    labels = [m.label for m in at.metric]
    assert any(l.startswith("Umsatz KW 1–") for l in labels)
    assert any("Jahresüberblick (PDF) erstellen" in b.label for b in at.button)


def test_wochenreport_knopf(umgebung):
    at = neue_app()
    at.session_state["angemeldet"] = True
    at.run()
    knopf = next(b for b in at.button if "Wochenreport" in b.label)
    knopf.click().run()
    assert not at.exception, [e.value for e in at.exception]
    # nach dem Erstellen wird statt „erstellen“ der Download angeboten
    assert not any("Wochenreport" in b.label and "erstellen" in b.label for b in at.button)


def test_dashboard_zeigt_kennzahlen(umgebung):
    at = neue_app()
    at.session_state["angemeldet"] = True
    at.run()
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert "Abverkauf Stück" in labels
    stueck = next(m for m in at.metric if m.label == "Abverkauf Stück")
    # 2026: 3 Stück (unbekannte Filiale, zählt trotzdem) · Vorjahr gleiche KW: 2 Stück
    assert stueck.value == "3"
    assert stueck.delta.startswith("+50,0 %")
    assert any("nicht vollständig zugeordnet" in e.label for e in at.expander)
