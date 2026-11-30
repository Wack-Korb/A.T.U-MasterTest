# SPEC – A.T.U Abverkaufs-Dashboard

## 1. Zweck
Die wöchentlichen Abverkaufszahlen von A.T.U werden automatisch eingelesen, mit Stammdaten angereichert und in einem interaktiven Dashboard ausgewertet. Die App ersetzt die manuelle Pflege von `Master Kopie 1.xlsm`: Kopieren, SVERWEIS-Spalten J–S füllen, Pivots aktualisieren und die Datei für den Außendienst ablegen. Ziel ist, den wöchentlichen Aufwand auf das Ablegen der ATU-Datei zu reduzieren.

Gegenüber der bisherigen Excel-Datei soll das Dashboard:
- **moderner** sein: zeitgemäße Oberfläche im Corporate Design statt verteilter Pivot-Blätter
- **leistungsfähiger** sein: schnelle Auswertung auch bei vielen Wochen und Zeilen, ohne große Datei und ohne manuelles Aktualisieren
- **übersichtlicher** sein: alle Kennzahlen, Diagramme und Rankings zentral an einer Stelle, mit einheitlichen, kombinierbaren Filtern statt vieler einzelner Datenschnitte

## 2. Nutzer
- **Innendienst Consumer / KFZ:** importiert und prüft die Daten und pflegt die Stammdaten.
- **Vertrieb / Außendienst (VL, Business Partner):** liest das Dashboard und erhält den Wochenreport.
- **Geschäftsführung:** liest das Dashboard und leitet daraus wichtige Kennzahlen ab, z. B. für Jahresgespräche mit A.T.U. Dafür braucht sie vor allem Jahresvergleich, Umsatzentwicklung und Rankings auf einen Blick sowie den Excel-Export bzw. Wochenreport als Unterlage.
- V1: wenige gleichzeitige Nutzer im internen Netz, Zugang über ein gemeinsames Passwort.

## 3. Funktionen

### Muss
1. **Automatischer Import:** Der Server prüft **jeden Montag um 10:00 Uhr** einen konfigurierbaren Laufwerksordner (z. B. `T:\Consumer\ATU\ATU Daten\04Verkaufsbeauskunftung`) auf neue `.csv`-Dateien und importiert sie ohne Klick.
   - Jede Datei wird nur einmal importiert. Erkennung über Dateiname und Prüfsumme (SHA-256).
   - Zeilen werden **immer angehängt**. Überschneidende KWs werden nicht als Ganzes ersetzt.
   - **Zeilen-Duplikatprüfung:** Zusätzlich wird jede Verkaufszeile geprüft. Stimmt eine Zeile in **allen** Feldern der Wochendatei mit einer bereits gespeicherten Zeile überein, wird sie nicht übernommen. Die Felder sind Datum, Lieferantennummer, Artikelnummer, Lieferantenartikelnummer, Bezeichnung, Verkaufsfiliale, Verkaufsmenge, Vorgangsdatum und LandMeld. Das gilt auch für identische Zeilen innerhalb derselben Datei. Die Anzahl der übersprungenen Zeilen steht im Importergebnis und in der Datenhistorie, die übersprungenen Zeilen selbst lassen sich dort einsehen.
   - Zusätzlich gibt es einen manuellen Upload per Drag & Drop. Dabei gilt dieselbe Duplikatprüfung.
2. **Datenaufbereitung:** Jede Rohzeile wird beim Auswerten über Schlüssel zugeordnet:
   - über die Filiale (`Verkaufsfiliale` → `Filial-ID`): Filialname, Vertriebsleiter, Business Partner 1/2, Filialleiter, Gebiet, Bezirk, Bundesland, Status
   - über den Artikel (`Artikelnummer` = ATU-Ref): Bezeichnung, Produktgruppe, Preis
   - aus dem Vorgangsdatum: Kalenderwoche und Jahr (ISO 8601)
   - **Umsatz** = Verkaufsmenge × ATU-UVP ohne MwSt des Verkaufsjahres
3. **Import-Prüfung:** Unbekannte Filialen, unbekannte Artikel und fehlende Preise für ein Jahr erscheinen als Warnung beim Import und in der Datenhistorie. Die Zeilen werden trotzdem gespeichert und unter „nicht zugeordnet“ ausgewiesen.
4. **Dashboard:**
   - Kennzahlen: Stück, Umsatz, Anzahl aktiver Filialen, Stück pro Filiale, Veränderung gegenüber dem Vorjahr in %
   - Tabellen angelehnt an die Excel-Pivots: nach Gebiet (ADM), Vertriebsleiter (Stück/Wert), Produkt (Stück/Wert), Filiale und Filiale × Produkt, jeweils mit Abverkauf, Diff. Stk. und Diff. % gegenüber dem Vorjahr
5. **Filter:** Kalenderwoche (Bereich oder Mehrfachauswahl), Jahr, Gebiet, Business Partner, Vertriebsleiter, Stadt, Filiale, Artikel und Produktgruppe. Die Filter sind kombinierbar und wirken auf alle Elemente. Der Filterzustand steht in der URL.
6. **Stammdaten:** Die Stammdaten ändern sich regelmäßig, z. B. wenn Ansprechpartner (Vertriebsleiter, Business Partner, Filialleiter) wechseln, Filialen schließen oder neue Preise gelten. Sie lassen sich daher jederzeit auf zwei Wegen aktualisieren:
   - **Erstbefüllung** aus `Master Kopie 1.xlsm`: Blatt „Filialen mit Gebieten (neu)“ (Kopfzeile in Zeile 4) und Blatt „ATU Preise“
   - **Aktualisierung per Import, beliebig oft:** Eine Excel-Datei mit Filialen und/oder Preisen wird hochgeladen und über die Filial-ID bzw. ATU-Ref abgeglichen.
     - Vor dem Übernehmen zeigt eine **Vorschau**, was sich ändert: neue Datensätze, geänderte Felder (alt → neu) und Datensätze, die in der Datei fehlen.
     - Neue und geänderte Datensätze werden nach Bestätigung übernommen. Fehlende werden nicht gelöscht, sondern können optional auf „inaktiv“ gesetzt werden.
   - **Manuelles Anpassen:** Filialen und Artikel/Preise lassen sich in der App suchen, bearbeiten und neu anlegen, auch mehrere auf einmal. Beispiel: Allen Filialen eines Gebiets einen neuen Vertriebsleiter zuweisen.
   - **Änderungsprotokoll:** Jede Änderung wird mit Zeitpunkt, Feld, altem und neuem Wert sowie Quelle (Import oder manuell) gespeichert und ist in der App einsehbar.
   - Änderungen wirken sofort auf alle Auswertungen, auch rückwirkend, weil die Zuordnung beim Abfragen erfolgt.
7. **Datenhistorie:** Liste aller Importe mit Datei, Zeitpunkt, Quelle (Ordner/Upload), Zeilenzahl (gelesen / übernommen / als Duplikat übersprungen), enthaltenen KWs und Warnungen. Ein Import lässt sich komplett löschen, mit Bestätigung. Der Button **„Duplikate bereinigen“** durchsucht den gesamten Datenbestand nach identischen Zeilen, zeigt sie in einer Vorschau und entfernt nach Bestätigung alle Kopien bis auf eine.
8. **Export:** Die aktuell gefilterte Ansicht, Tabelle oder das Ranking lässt sich als **Excel (.xlsx)** speichern.
9. **Zugang:** Ein gemeinsames Passwort aus der Konfiguration. Die Anmeldung gilt für die Browser-Sitzung. Keine Rollen.

### Soll – sichtbare Highlights
Alle vier sind gewünscht. Sie sind in der Reihenfolge der Umsetzung aufgeführt.
1. **Jahresvergleichs-Kurve:** großes Liniendiagramm mit Abverkauf pro KW, aktuelles Jahr (Gold) gegen Vorjahr (Anthrazit/Grau), umschaltbar zwischen Stück und Umsatz. Darüber eine Kennzahl mit der Veränderung in %.
2. **Ranking mit Gewinnern und Verlierern:** Ranking der Vertriebsleiter bzw. Gebiete nach Umsatz oder Stück pro Filiale. Die Top 3 bekommen eine Gold-, Silber- oder Bronze-Markierung, Pfeile zeigen den Rang gegenüber der Vorwoche. Daneben stehen je 5 Gewinner und Verlierer gegenüber dem Vorjahr.
3. **Deutschlandkarte nach Städten:** Auf einer Deutschland-Umrisskarte erscheint jede Stadt mit A.T.U-Filiale (Feld „Ort“) als goldener Punkt. Größe und Farbintensität des Punkts richten sich nach Umsatz bzw. Stück. Beim Überfahren mit der Maus sieht man Stadt, Anzahl der Filialen, Umsatz, Stück und Veränderung zum Vorjahr. Ein Klick auf eine Stadt setzt den Filter „Stadt“. Die Position einer Stadt wird über die PLZ der Filiale aus einer lokal mitgelieferten Tabelle (PLZ → Koordinaten) bestimmt. Die Geodaten werden nicht aus dem Internet geladen. Filialen, deren PLZ sich keiner Position zuordnen lässt, stehen in einer Liste unter der Karte.
4. **Ein-Klick-Wochenreport:** ein PDF für die gewählte KW, angelehnt an das Blatt „Vertriebsleiter Ausdruck“. Ein Klick auf „Wochenreport (PDF)“ erzeugt es und bietet es zum Download an.

### Soll – Jahresüberblick für die Geschäftsführung
5. **Ansicht „Jahresüberblick“** als eigener Bereich im Dashboard. Sie ist kompakt und hat wenige, große Kennzahlen:
   - Umsatz und Stück **seit Jahresbeginn** gegenüber dem gleichen Zeitraum im Vorjahr (bis zur selben KW), mit Veränderung in € bzw. Stück und in %
   - Umsatzentwicklung je **Monat und Quartal**, aktuelles Jahr gegen Vorjahr
   - Ø Umsatz und Ø Stück pro aktiver Filiale gegenüber dem Vorjahr
   - Top 5 und Flop 5 bei **Produkten bzw. Produktgruppen** sowie bei **Gebieten** nach Veränderung zum Vorjahr
   - Anteil der Produktgruppen am Umsatz
   - Mehrjahresvergleich, sobald Daten aus mehr als zwei Jahren vorliegen
6. **Ausgabe als Gesprächsunterlage:** Der Jahresüberblick lässt sich als PDF und als Excel-Datei mit allen Kennzahlen ausgeben, z. B. für Jahresgespräche mit A.T.U.

### Bewusst nicht (V1)
- Benutzerkonten, Rollen, Single Sign-on
- Automatisches Ersetzen ganzer KWs. Bereinigt werden nur identische Zeilen, siehe Zeilen-Duplikatprüfung.
- Erkennung von „fast gleichen“ Zeilen, z. B. korrigierte Mengen für denselben Verkauf. Solche Korrekturen werden als eigene Zeile gezählt.
- CSV-Export (Exporte nur als Excel)
- Einkaufspreise und Margenberechnung (Purchasing Price wird nur gespeichert, nicht ausgewertet)
- Karte mit Flächen für Gebiete (ADM) oder Bundesländer, nur Städte als Punkte. Keine Online-Karte mit Straßen (z. B. OpenStreetMap-Kacheln).
- Versand per E-Mail, Cloud-Ablage für den Außendienst, Ausführen der Excel-Makros
- Historische Zuordnung („welcher VL war im März zuständig“): Es gilt immer der aktuelle Stand der Stammdaten
- Betrieb im Internet bzw. außerhalb des internen Netzes

## 4. Daten

### Wochendatei (ATU „Verkaufsbeauskunftung“, `.csv`)
- **Format:** CSV-Textdatei. Das Trennzeichen (Semikolon, Komma, Tabulator) und der Zeichensatz (UTF-8 oder Windows-1252) werden automatisch erkannt.
- **Zahlen:** Deutsche Schreibweise mit Komma wird verstanden.
- **Datum:** Erkannt werden TT.MM.JJJJ, JJJJ-MM-TT und Excel-Seriennummern.
- **Excel als Ausweichformat:** Eine als `.xlsx` gespeicherte Datei wird ebenfalls angenommen.

Spalten werden am Namen der Kopfzeile erkannt, nicht an der Position:

| Feld | Bedeutung |
|---|---|
| Datum | Meldedatum (nicht zur Auswertung) |
| Lieferantennummer | z. B. 2887 |
| Artikelnummer | ATU-Ref, z. B. `WA1255` → Schlüssel zum Artikel |
| Lieferantenartikelnummer | Dr. Wack-Ref, z. B. `1230` |
| Bezeichnung | Artikeltext |
| Verkaufsfiliale | z. B. `F_0116` → Schlüssel zur Filiale |
| Verkaufsmenge | Stück (auch negativ bei Retouren) |
| Vorgangsdatum | Verkaufsdatum → KW und Jahr |
| LandMeld | z. B. BRD |

Fehlen Pflichtspalten (Artikelnummer, Verkaufsfiliale, Verkaufsmenge, Vorgangsdatum), wird die Datei abgelehnt und in der Historie als Fehler vermerkt.

### Stammdaten
- **Filialen** (ca. 600): Filial-ID (`F_0001`), Nr., Name, Name + Nr., Bezirk, Bundesland, Straße, PLZ, Ort, Land, Vertriebsleiter, BusinessPartner1, BusinessPartner2, Filialleiter, Gebiet, Status (aktiv/inaktiv).
- **Artikel** (ca. 80): ATU-Ref, Dr. Wack-Ref, Name, Produktgruppe, Notiz, UVP ohne MwSt je Jahr, Einkaufspreis je Jahr. Die Preise werden als eigene Tabelle (Artikel, Jahr, UVP, EK) gespeichert, damit neue Jahre ohne Schemaänderung hinzukommen.

### Speicherung
SQLite-Datei (Pfad konfigurierbar, in Stufe 2 auf dem Server) mit den Tabellen `sales_rows` (Rohzeilen + `import_id` + `row_hash`: SHA-256 über alle Felder der Wochendatei, mit eindeutigem Index für die Duplikatprüfung), `skipped_rows` (als Duplikat übersprungene Zeilen je Import), `imports`, `stores`, `articles`, `prices`, `masterdata_changes` (Änderungsprotokoll). Ein Backup erfolgt durch Kopieren der Datei. Größenordnung: ca. 50.000–200.000 Zeilen pro Jahr. SQLite reicht dafür aus.

## 5. Oberfläche
- **Navigation** (Seitenleiste): Dashboard · Datenimport · Stammdaten · Datenhistorie
- **Design** angelehnt an das Corporate Design von dr-wack.com: schwarzer Hintergrund, goldene Überschriften, Akzente und aktive Zustände, anthrazitfarbene Karten und Tabellen, helle Schrift. Die Farben sind zentral im Streamlit-Theme und in einer CSS-Datei definiert.
- **Filter:** in der Seitenleiste unter der Navigation, damit sie beim Scrollen sichtbar bleiben. Ein Button „Filter zurücksetzen“ setzt alle auf den Ausgangszustand.
- **Dashboard-Aufbau:** Kennzahlen-Kacheln → Jahresvergleichs-Kurve → Karte und Ranking nebeneinander → Tabellen in Tabs (Gebiet, VL, Produkt, Filiale, Filiale × Produkt) → Buttons „Excel-Export“ und „Wochenreport (PDF)“. Oben kann man zwischen den Ansichten **„Wochenanalyse“** (Standard) und **„Jahresüberblick“** umschalten.
- **Datenimport:** Status des überwachten Ordners (Pfad, letzte Prüfung, nächste Prüfung „Mo, 10:00“), Button „Ordner jetzt prüfen“, Drag-&-Drop-Feld, Ergebnis des letzten Imports mit Warnungen.
- **Stammdaten:** drei Tabs (Filialen, Artikel & Preise, Änderungsprotokoll) mit Suche, Bearbeitung direkt in der Tabelle, Mehrfachbearbeitung und einem Button „Stammdaten aktualisieren (Excel)“ mit Änderungsvorschau.
- **Datenhistorie:** Tabelle der Importe mit Details und Löschen.
- **Sprache:** Deutsch. Zahlen und Datum im deutschen Format (1.234,56 €, KW 48/2026).
- Optimiert für Desktop-Bildschirme ab 1280 px, auf Tablets bedienbar.

## 6. Technik und Grenzen

### Technologie
- **Sprache und Framework:** Python (≥ 3.12) mit **Streamlit** als Web-Oberfläche. Oberfläche, Logik und Datenzugriff laufen in einem Python-Prozess, ein getrenntes Frontend gibt es nicht.
- **Bibliotheken:**

  | Bibliothek | Zweck |
  |---|---|
  | `streamlit` | Oberfläche |
  | `pandas` | Datenaufbereitung |
  | `openpyxl` | `.xlsx` und `.xlsm` lesen |
  | `plotly` | Diagramme und Karte |
  | `xlsxwriter` | Excel-Export |
  | `fpdf2` | PDF-Wochenreport und PDF-Jahresüberblick |

  Die Datenbank läuft über `sqlite3` aus der Python-Standardbibliothek. Die Versionen sind in `requirements.txt` festgeschrieben.
- **Datenbank:** SQLite-Datei (siehe Abschnitt 4, Speicherung).
- **Projektaufbau:**
  - `app.py` mit `st.navigation` für die vier Seiten und den Seiten unter `pages/`
  - Fachlogik getrennt von der Oberfläche in `core/`: Import, Duplikatprüfung, Zuordnung, Kennzahlen und Export
  - `import_job.py` für die zeitgesteuerte Ordnerprüfung
  - Tests mit `pytest` für die Fachlogik (`core/`)
- **Diagramme:** Plotly. Die Karte ist ein Plotly-Diagramm mit dem Umriss Deutschlands aus einer lokal mitgelieferten GeoJSON-Datei und Stadtpunkten, deren Koordinaten aus einer lokal mitgelieferten PLZ-Tabelle stammen (frei lizenzierte Daten, z. B. OpenGeoDB/GeoNames). Ein Klick auf einen Punkt wird über die Auswahl-Ereignisse von `st.plotly_chart` als Filter übernommen.
- **Design:** dunkles Theme in `.streamlit/config.toml` mit Schwarz als Hintergrund, Gold als Akzentfarbe und Anthrazit für Flächen, ergänzt um eigenes CSS für Überschriften, Kennzahlen-Kacheln und das Ranking. Alle Farben sind an einer Stelle definiert.
- **Leistung:** Abfragen werden mit `st.cache_data` zwischengespeichert und nach jedem Import oder jeder Stammdatenänderung gezielt verworfen. So bleiben Filterwechsel auch bei mehreren 100.000 Zeilen flüssig.
- **Wochenreport und Jahresüberblick:** werden serverseitig als PDF erzeugt und über einen Download-Button ausgegeben. Der Druckdialog des Browsers wird nicht benötigt.
- **Zugang:** gemeinsames Passwort aus `.streamlit/secrets.toml` (nicht im Repository). Der Anmeldestatus gilt für die Browser-Sitzung (`st.session_state`).
- **Ordnerprüfung:** zeitgesteuert **jeden Montag um 10:00 Uhr** (Ortszeit Europe/Berlin), keine laufende Überwachung.
  - `import_job.py` wird über die **Windows-Aufgabenplanung** gestartet. Die Import-Logik ist dieselbe wie beim Button in der App.
  - Bei jeder Prüfung werden alle `.csv`-Dateien im Ordner importiert, die noch nicht importiert wurden.
  - Eine Datei, die zu diesem Zeitpunkt noch geschrieben wird (Größe ändert sich innerhalb von 30 s), wird übersprungen und bei der nächsten Prüfung erneut versucht.
  - **Nachholen:** Beim Start der App wird geprüft, ob die letzte Montagsprüfung ausgefallen ist. Wenn ja, wird sie nachgeholt.
  - **Manuell:** Der Button „Ordner jetzt prüfen“ startet die Prüfung sofort, z. B. wenn die ATU-Datei später kommt.
- **Konfiguration:**
  - `config.toml`: Importordner, Pfad der Datenbank, Prüfzeitpunkt (Standard: Montag, 10:00 Uhr)
  - `.streamlit/secrets.toml`: Passwort
- **Start:** `pip install -r requirements.txt`, dann `streamlit run app.py`. Danach ist die App unter `http://localhost:8501` erreichbar bzw. über den Rechnernamen im internen Netz.
- **Voraussetzung:** Python ist auf diesem Rechner derzeit **nicht installiert** und muss vorher eingerichtet werden, z. B. mit `winget install Python.Python.3.12`. Anschließend wird eine virtuelle Umgebung (`.venv`) im Projekt angelegt.

### Stufenplan
- **Stufe 1 – Test lokal (diese Runde):** Die App läuft auf dem eigenen Arbeitsplatz-PC (`streamlit run app.py`). Funktionen und Daten sind dieselben wie später auf dem Server. Die Ordnerprüfung kann über den Button oder die Aufgabenplanung des PCs getestet werden.
- **Stufe 2 – Interner Server (später):** Dieselbe App mit derselben Konfiguration auf einem Server im internen Netz. Der Streamlit-Prozess und die Aufgabenplanung laufen dort dauerhaft, und mehrere Kolleg:innen greifen über den Browser zu. Ein Umbau des Codes ist nicht nötig, nur Pfade und Passwort werden angepasst.
- **Nicht vorgesehen:** öffentliches Hosting wie Streamlit Community Cloud oder GitHub Pages, weil dort Kundendaten das interne Netz verlassen würden.

### Grenzen
  - Die Aufgabenplanung bzw. der Rechner muss zum Prüfzeitpunkt laufen. Andernfalls holt die App die Prüfung beim nächsten Start nach. Ein Betrieb als Windows-Dienst ist nicht Teil von V1.
  - Das gemeinsame Passwort ist nur ein einfacher Zugangsschutz und kein Sicherheitskonzept. Die App ist nur für das interne Netz gedacht.
  - **Streamlit-typische Einschränkungen:** Das Layout ist weniger frei gestaltbar als bei einer selbst gebauten Web-Oberfläche. Animationen und pixelgenaues Corporate Design sind nur eingeschränkt möglich. Jede Eingabe lädt die Seite serverseitig neu, deshalb ist das Zwischenspeichern der Abfragen Pflicht.
  - Kundendaten (Wochendateien, `Master Kopie 1.xlsm`, Datenbank, Backups) werden **nicht ins Repository eingecheckt**. Das sichert eine `.gitignore` für `*.xlsx`, `*.xlsm`, `*.csv`, `*.sqlite`, `*.db` und `.streamlit/secrets.toml` ab.
  - **Duplikatprüfung auf zwei Ebenen:**
    - Identische Dateien (gleicher Name oder gleiche Prüfsumme) werden gar nicht importiert.
    - Identische Verkaufszeilen (alle Felder gleich) werden beim Import übersprungen, auch wenn sie in einer anderen Datei stecken. Beispiel: Die Datei für KW 48 enthält noch einmal KW 47. Dann werden nur die neuen Zeilen übernommen.
  - **Risiko der Zeilenprüfung:** Wenn ATU zwei echte, getrennte Verkäufe in genau gleicher Form meldet (gleiche Filiale, gleicher Artikel, gleiches Datum, gleiche Menge und keine Belegnummer), würde der zweite fälschlich als Duplikat entfernt. Das muss mit echten Wochendateien geprüft werden. Siehe Abnahmekriterium 5a.
  - Die Mehrbenutzerfähigkeit ist durch den zentralen Server mit SQLite vorbereitet. Ein späterer Wechsel auf eine größere Datenbank ist nicht Teil von V1.
  - Kundendaten verlassen den Rechner bzw. das Netz nicht.

## 7. Abnahmekriterien

Die Kriterien 1–15 gelten für Stufe 1 (lokal) und Stufe 2 (Server) gleichermaßen. Für Stufe 2 kommen S1 und S2 hinzu.

1. Nach `pip install -r requirements.txt` und `streamlit run app.py` ist die App im Browser erreichbar. Ohne Passwort ist kein Zugriff möglich, mit dem richtigen Passwort ist man angemeldet.
2. Der Stammdaten-Import aus `Master Kopie 1.xlsm` legt alle Filialen aus „Filialen mit Gebieten (neu)“ und alle Artikel und Preise aus „ATU Preise“ an. Die Anzahl stimmt mit dem Excel überein.
3. Eine neue `.csv` im Importordner wird am folgenden Montag um 10:00 Uhr ohne Klick importiert und erscheint in der Datenhistorie. Über „Ordner jetzt prüfen“ ist sie sofort importiert. War der Server zum Prüfzeitpunkt aus, wird die Prüfung beim nächsten Start nachgeholt.
4. Dieselbe Datei erneut abzulegen oder hochzuladen führt zu keinem zweiten Import, sondern zu einem Hinweis. Das gilt auch, wenn die Datei umbenannt wurde.
5. Für eine importierte KW gilt: Summe der Verkaufsmenge im Dashboard = Summe der Quelldatei − Menge der als Duplikat übersprungenen Zeilen. Das ist die Querprüfung aus der Excel-Anleitung. Die Differenz ist in der Datenhistorie nachvollziehbar.
5a. Zeilen-Duplikate:
   - Eine Datei, die neben einer neuen KW eine bereits importierte KW erneut enthält, erhöht die Werte der alten KW nicht. Die übersprungenen Zeilen sind in der Datenhistorie sichtbar.
   - „Duplikate bereinigen“ findet künstlich eingefügte identische Zeilen und entfernt sie nach Bestätigung.
   - Mit einer echten Wochendatei ist geprüft, ob sie bereits in sich identische Zeilen enthält. Wenn ja, ist mit der Fachabteilung geklärt, ob das echte Mehrfachverkäufe sind.
6. Der Umsatz einer Beispielzeile ist korrekt, z. B. 2 × BARSLEAKS 150 ml (UVP 16,80 €) = 33,60 €.
7. Unbekannte Filialen oder Artikel erscheinen als Warnung und unter „nicht zugeordnet“, statt verloren zu gehen.
8. Jede Kombination der Filter (KW, Gebiet, BP, VL, Stadt, Filiale, Artikel) aktualisiert Kennzahlen, Diagramme, Ranking, Karte und Tabellen konsistent.
9. Für eine Stichprobe (ein Gebiet, ein VL, ein Produkt) stimmen die Tabellen „nach Gebiet / VL / Produkt“ mit den entsprechenden Pivot-Werten der Excel-Referenz überein, bei gleicher Datenbasis.
10. Eine Änderung eines Vertriebsleiters an einer Filiale in den Stammdaten ist sofort in allen Auswertungen sichtbar, egal ob sie manuell oder per Import gemacht wurde.
10a. Ein erneuter Stammdaten-Import mit geänderten Ansprechpartnern zeigt vor dem Übernehmen eine Vorschau mit allen Änderungen (alt → neu). Nach der Bestätigung sind die Änderungen übernommen und im Änderungsprotokoll sichtbar.
11. Nach dem Löschen eines Imports in der Datenhistorie sind seine Zeilen aus allen Auswertungen verschwunden.
12. Der Excel-Export der gefilterten Tabelle lässt sich in Excel öffnen und enthält dieselben Werte wie die Ansicht.
13. **Highlights:** Jahresvergleichs-Kurve, Ranking mit Gewinnern und Verlierern, Deutschlandkarte mit Stadtpunkten und Klickfilter (mind. 95 % der aktiven Filialen sind über ihre PLZ auf der Karte verortet) und Wochenreport (PDF-Download) sind vorhanden und funktionieren mit den gesetzten Filtern.
14. Der Jahresüberblick zeigt Umsatz und Stück seit Jahresbeginn gegenüber dem gleichen Zeitraum im Vorjahr. Die Werte stimmen mit der Summe der Wochenwerte bis zur selben KW überein. Die Ansicht lässt sich als PDF und als Excel ausgeben.
15. Das Design zeigt schwarzen Hintergrund, goldene Überschriften und Akzente sowie anthrazitfarbene Elemente durchgängig auf allen vier Seiten.
16. Die Tests (`pytest`) für Import, Duplikatprüfung, Zuordnung, Umsatzberechnung und Jahresvergleich laufen fehlerfrei.
17. Im Repository befinden sich keine Kundendaten und kein Passwort.

**Zusätzlich für Stufe 2 (Server):**
- **S1.** Zwei Kolleg:innen können gleichzeitig von verschiedenen Rechnern im internen Netz zugreifen und sehen denselben Datenstand.
- **S2.** Die Aufgabenplanung auf dem Server startet `import_job.py` montags um 10:00 Uhr. Der Lauf ist in der Datenhistorie sichtbar.
