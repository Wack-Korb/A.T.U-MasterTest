# A.T.U Abverkaufs-Dashboard

Web-App (Python + Streamlit), die die wöchentlichen A.T.U-Abverkaufszahlen einliest, mit
Stammdaten anreichert und auswertet. Sie ersetzt die manuelle Pflege von `Master Kopie 1.xlsm`.
Die Anforderungen stehen in [SPEC.md](SPEC.md). Umgesetzt sind die **Muss- und Soll-Funktionen**:

- **Wochenanalyse:** Kennzahlen, Jahresvergleichs-Kurve je KW, Deutschlandkarte nach Städten
  (Klick filtert), Ranking mit Rangveränderung zur Vorwoche, Gewinner/Verlierer zum Vorjahr,
  Tabellen und Excel-Export, Wochenreport als PDF.
- **Jahresüberblick** (für die Geschäftsführung): Werte seit Jahresbeginn gegen den gleichen
  Zeitraum im Vorjahr, Monate/Quartale, Ø je Filiale, Top/Flop, Produktgruppen-Anteile,
  Mehrjahresvergleich – als PDF und Excel.

## Installation (einmalig)

Voraussetzung: Python 3.12 (z. B. `winget install Python.Python.3.12 --scope user`).

```powershell
# im Projektordner
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Passwort einrichten
Copy-Item .streamlit\secrets.toml.example .streamlit\secrets.toml
# danach in .streamlit\secrets.toml das Passwort ändern
```

## Starten

```powershell
.\.venv\Scripts\streamlit.exe run app.py
```

Die App öffnet sich unter <http://localhost:8501>. Kolleg:innen im selben Netz erreichen sie
über `http://<Rechnername>:8501`.

## Erste Schritte

1. **Stammdaten** → Tab „Aktualisieren (Excel)“ → `Master Kopie 1.xlsm` hochladen → „Änderungen übernehmen“.
2. **Datenimport** → ATU-Wochendatei (.csv) hochladen oder in den Importordner legen und
   „Ordner jetzt prüfen“ klicken.
3. **Dashboard** → Filter in der Seitenleiste setzen, Tabellen ansehen, als Excel exportieren.

## Konfiguration (`config.toml`)

| Einstellung | Bedeutung | Standard |
|---|---|---|
| `import_ordner` | Ordner mit den ATU-Wochendateien | `daten/eingang` |
| `db_pfad` | Datenbank-Datei | `daten/atu.sqlite` |
| `pruef_wochentag` | Tag der automatischen Prüfung (0 = Montag) | `0` |
| `pruef_uhrzeit` | Uhrzeit der automatischen Prüfung | `10:00` |

Das Passwort steht in `.streamlit/secrets.toml` (wird nicht eingecheckt).

## Automatische Ordnerprüfung (montags 10:00 Uhr)

Die Prüfung läuft über die Windows-Aufgabenplanung. Einrichten (einmalig, ohne Admin-Rechte):

```powershell
powershell -ExecutionPolicy Bypass -File .\aufgabe_einrichten.ps1
```

Die Aufgabe startet `import_job.py`. Ist der Rechner zum Termin aus, holt Windows die Prüfung nach.
Zusätzlich prüft die App beim Start, ob eine Prüfung ausgefallen ist, und holt sie nach.
In der App gibt es außerdem den Button „Ordner jetzt prüfen“.

## Datensicherung

Alle Daten liegen in der Datei `daten/atu.sqlite`. Zum Sichern diese Datei kopieren
(am besten, wenn die App nicht läuft).

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## Karte und Geodaten

Die Karte nutzt lokal mitgelieferte Geodaten (Quellen und Lizenzen in
[assets/geo/QUELLEN.md](assets/geo/QUELLEN.md); PLZ-Daten © GeoNames, CC BY 4.0).
Die Position einer Filiale ergibt sich aus ihrer PLZ. Fehlt die PLZ oder ist sie ungültig
(z. B. „#REF!“), wird der Ortsname verwendet. Filialen außerhalb Deutschlands erscheinen nicht.

## Datenschutz

Kundendaten (Excel-Dateien, Datenbank) und das Passwort werden nicht ins Repository
eingecheckt – das regelt `.gitignore`. Die App läuft nur im internen Netz.
