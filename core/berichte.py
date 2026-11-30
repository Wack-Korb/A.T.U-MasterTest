"""PDF-Berichte: Wochenreport (für den Außendienst) und Jahresüberblick (für die Geschäftsführung)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pandas as pd
from fpdf import FPDF

from core import analysen, auswertung, format
from core.auswertung import Filter
from core.export import spalten_art

GOLD = (176, 138, 62)          # etwas dunkler als am Bildschirm, für Druck auf Weiß
GOLD_HELL = (201, 164, 92)
ANTHRAZIT = (43, 43, 43)
GRAU = (140, 140, 140)
ZEBRA = (245, 243, 238)
GRUEN = (10, 140, 35)
ROT = (200, 50, 50)

WINDOWS_FONTS = Path("C:/Windows/Fonts")


def _wert(x, art: str) -> str:
    if art == "int":
        return format.zahl(x)
    if art == "dez":
        return format.zahl(x, 2)
    if art == "eur":
        return format.euro(x)
    if art == "pct":
        return format.prozent(x)
    if art == "anteil":
        return format.prozent(x, vorzeichen=False)
    return "" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x)


class Bericht(FPDF):
    """A4-Bericht mit Kopfband, Seitenzahlen und Tabellen-Helfern."""

    def __init__(self, titel: str, untertitel: str, quer: bool = False):
        super().__init__(orientation="L" if quer else "P", unit="mm", format="A4")
        self.titel, self.untertitel = titel, untertitel
        self.set_auto_page_break(auto=True, margin=16)
        self.set_margins(12, 12, 12)
        self._schrift_laden()
        self.add_page()

    # ---------------------------------------------------------------- Schrift
    def _schrift_laden(self) -> None:
        """Arial (Windows) für Umlaute und €-Zeichen; sonst eingebaute Schrift mit Ersatzzeichen."""
        normal, fett = WINDOWS_FONTS / "arial.ttf", WINDOWS_FONTS / "arialbd.ttf"
        if normal.exists() and fett.exists():
            self.add_font("Text", "", str(normal))
            self.add_font("Text", "B", str(fett))
            self.schrift, self.unicode = "Text", True
        else:
            self.schrift, self.unicode = "Helvetica", False

    def t(self, s: str) -> str:
        """Text für die eingebaute Schrift absichern (nur nötig ohne Arial)."""
        s = str(s)
        if self.unicode:
            return s
        for alt, neu in (("€", "EUR"), ("–", "-"), ("—", "-"), ("Ø", "Avg."), ("▲", "+"), ("▼", "-"),
                         ("„", '"'), ("“", '"'), ("·", "-"), ("×", "x"), ("…", "...")):
            s = s.replace(alt, neu)
        return s.encode("latin-1", "replace").decode("latin-1")

    def font(self, stil: str = "", groesse: float = 9) -> None:
        self.set_font(self.schrift, stil, groesse)

    # ---------------------------------------------------------------- Kopf/Fuß
    def header(self) -> None:
        self.set_fill_color(0, 0, 0)
        self.rect(0, 0, self.w, 20, "F")
        self.set_xy(12, 5)
        self.font("B", 15)
        self.set_text_color(*GOLD_HELL)
        self.cell(0, 6, self.t(self.titel))
        self.set_xy(12, 12)
        self.font("", 8.5)
        self.set_text_color(220, 220, 220)
        self.cell(0, 5, self.t(self.untertitel))
        self.set_y(26)
        self.set_text_color(0, 0, 0)

    def footer(self) -> None:
        self.set_y(-11)
        self.font("", 7.5)
        self.set_text_color(*GRAU)
        self.cell(0, 5, self.t(f"A.T.U Abverkauf · erstellt am {datetime.now():%d.%m.%Y %H:%M}"), align="L")
        self.cell(0, 5, f"Seite {self.page_no()}/{{nb}}", align="R")

    # ---------------------------------------------------------------- Bausteine
    def abschnitt(self, text: str, min_platz: float = 30) -> None:
        if self.get_y() + min_platz > self.h - self.b_margin:
            self.add_page()
        self.ln(2)
        self.font("B", 12)
        self.set_text_color(*GOLD)
        self.cell(0, 7, self.t(text), new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*GOLD_HELL)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(2)
        self.set_text_color(0, 0, 0)

    def hinweis(self, text: str) -> None:
        self.font("", 8)
        self.set_text_color(*GRAU)
        self.multi_cell(0, 4, self.t(text), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.ln(1)

    def kacheln(self, eintraege: list[tuple[str, str, float | None]]) -> None:
        """Kennzahlen-Kacheln: (Bezeichnung, Wert, Veränderung in % oder None)."""
        breite = (self.w - self.l_margin - self.r_margin - 3 * (len(eintraege) - 1)) / len(eintraege)
        y = self.get_y()
        for i, (label, wert, delta) in enumerate(eintraege):
            x = self.l_margin + i * (breite + 3)
            self.set_fill_color(*ZEBRA)
            self.rect(x, y, breite, 20, "F")
            self.set_fill_color(*GOLD_HELL)
            self.rect(x, y, 1.2, 20, "F")
            self.set_xy(x + 3, y + 2)
            self.font("", 7)
            self.set_text_color(*GRAU)
            self.cell(breite - 4, 4, self.t(label.upper()))
            self.set_xy(x + 3, y + 7)
            self.font("B", 12)
            self.set_text_color(0, 0, 0)
            self.cell(breite - 4, 6, self.t(wert))
            if delta is not None:
                self.set_xy(x + 3, y + 14)
                self.font("B", 8)
                self.set_text_color(*(GRUEN if delta > 0 else ROT if delta < 0 else GRAU))
                pfeil = "▲ " if delta > 0 else "▼ " if delta < 0 else ""
                self.cell(breite - 4, 4, self.t(f"{pfeil}{format.prozent(delta)} ggü. Vorjahr"))
        self.set_text_color(0, 0, 0)
        self.set_y(y + 24)

    def tabelle(self, df: pd.DataFrame, breiten: list[float] | None = None, max_zeilen: int | None = None) -> None:
        """Tabelle mit wiederholtem Kopf bei Seitenumbruch, Zahlen rechtsbündig, Diff. farbig."""
        if df.empty:
            self.hinweis("Keine Daten im gewählten Bereich.")
            return
        if max_zeilen:
            df = df.head(max_zeilen)
        verfuegbar = self.w - self.l_margin - self.r_margin
        spalten = list(df.columns)
        arten = [spalten_art(str(s)) for s in spalten]
        if breiten is None:
            text_n = sum(1 for a in arten if a == "text")
            zahl_b = min(24.0, (verfuegbar * 0.62) / max(len(spalten) - text_n, 1))
            text_b = (verfuegbar - zahl_b * (len(spalten) - text_n)) / max(text_n, 1)
            breiten = [text_b if a == "text" else zahl_b for a in arten]

        def kopf():
            """Spaltenköpfe, bei Bedarf zweizeilig umbrochen (keine Überlappung)."""
            self.font("B", 7.5)
            zeilen_h = 3.6
            texte = [self.multi_cell(b - 1.5, zeilen_h, self.t(str(s)), dry_run=True, output="LINES")
                     for s, b in zip(spalten, breiten)]
            hoehe = max(len(t) for t in texte) * zeilen_h + 2.6
            x0, y0 = self.l_margin, self.get_y()
            self.set_fill_color(*ANTHRAZIT)
            self.rect(x0, y0, sum(breiten), hoehe, "F")
            self.set_text_color(*GOLD_HELL)
            x = x0
            for zeilen, b, a in zip(texte, breiten, arten):
                y = y0 + hoehe - 1.3 - len(zeilen) * zeilen_h   # unten ausgerichtet
                for z in zeilen:
                    self.set_xy(x + 0.75, y)
                    self.cell(b - 1.5, zeilen_h, z, align="L" if a == "text" else "R")
                    y += zeilen_h
                x += b
            self.set_xy(x0, y0 + hoehe)
            self.set_text_color(0, 0, 0)

        kopf()
        self.font("", 7.5)
        for nr, (_, zeile) in enumerate(df.iterrows()):
            if self.get_y() + 6 > self.h - self.b_margin:
                self.add_page()
                kopf()
                self.font("", 7.5)
            self.set_fill_color(*(ZEBRA if nr % 2 else (255, 255, 255)))
            for s, b, a in zip(spalten, breiten, arten):
                wert = zeile[s]
                text = _wert(wert, a)
                if a == "text":
                    # zu lange Texte kürzen
                    while text and self.get_string_width(self.t(text)) > b - 1.5:
                        text = text[:-2] + "…" if len(text) > 2 else ""
                farbe = (0, 0, 0)
                if str(s).startswith("Diff") and isinstance(wert, (int, float)) and not pd.isna(wert):
                    farbe = GRUEN if wert > 0 else ROT if wert < 0 else (0, 0, 0)
                self.set_text_color(*farbe)
                self.cell(b, 5.5, self.t(text), fill=True, align="L" if a == "text" else "R")
            self.ln()
        self.set_text_color(0, 0, 0)
        self.ln(2)

    def balken_vergleich(self, namen: list[str], akt: list[float], vj: list[float],
                         jahr: int, einheit: str = "€", hoehe: float = 50) -> None:
        """Einfaches gruppiertes Balkendiagramm (aktuelles Jahr Gold, Vorjahr Grau) mit einer Achse."""
        if self.get_y() + hoehe + 14 > self.h - self.b_margin:
            self.add_page()
        x0, y0 = self.l_margin + 16, self.get_y() + 2
        breite = self.w - self.r_margin - x0
        maximum = max([*akt, *vj, 1])
        gruppe = breite / max(len(namen), 1)
        b = min(6.0, gruppe * 0.32)
        # Achse und Hilfslinien
        self.font("", 6.5)
        self.set_draw_color(220, 220, 220)
        for anteil in (0, 0.5, 1):
            y = y0 + hoehe * (1 - anteil)
            self.line(x0, y, x0 + breite, y)
            self.set_xy(self.l_margin, y - 2)
            self.set_text_color(*GRAU)
            self.cell(15, 4, self.t(format.zahl(maximum * anteil)), align="R")
        for i, name in enumerate(namen):
            mitte = x0 + gruppe * (i + 0.5)
            for wert, farbe, versatz in ((akt[i], GOLD_HELL, -b - 0.4), (vj[i], GRAU, 0.4)):
                h = hoehe * (wert / maximum) if maximum else 0
                self.set_fill_color(*farbe)
                if h > 0:
                    self.rect(mitte + versatz, y0 + hoehe - h, b, h, "F")
            self.set_xy(mitte - gruppe / 2, y0 + hoehe + 1)
            self.set_text_color(60, 60, 60)
            self.cell(gruppe, 4, self.t(name), align="C")
        # Legende
        self.set_xy(x0, y0 + hoehe + 6)
        for text, farbe in ((str(jahr), GOLD_HELL), (str(jahr - 1), GRAU)):
            self.set_fill_color(*farbe)
            self.rect(self.get_x(), self.get_y() + 1, 3, 3, "F")
            self.set_x(self.get_x() + 4)
            self.cell(18, 5, self.t(text))
        self.set_text_color(*GRAU)
        self.cell(0, 5, self.t(f"Einheit: {einheit}"))
        self.set_text_color(0, 0, 0)
        self.set_y(y0 + hoehe + 13)

    def als_bytes(self) -> bytes:
        return bytes(self.output())


# ================================================================= Wochenreport


def wochenreport_pdf(df: pd.DataFrame, fdf: pd.DataFrame, f: Filter, mit_vl_details: bool = False) -> bytes:
    """Wochenreport für die Berichts-KW (= letzte KW im Filter), angelehnt an „Vertriebsleiter Ausdruck“."""
    kw, jahr = f.kw_bis, f.jahr
    nur_kw = replace(f, kw_von=kw, kw_bis=kw)
    kumuliert = replace(f, kw_von=1, kw_bis=kw)
    filter_text = " · ".join(t for t in f.beschreibung().split(" · ")[2:]) or "alle Filialen und Artikel"
    pdf = Bericht(f"Wochenreport KW {kw}/{jahr}", f"Abverkauf A.T.U · Filter: {filter_text}", quer=True)
    pdf.alias_nb_pages()

    k_kw = auswertung.kennzahlen(df, fdf, nur_kw)
    k_kum = auswertung.kennzahlen(df, fdf, kumuliert)
    pdf.abschnitt(f"Kennzahlen KW {kw} und kumuliert KW 1–{kw}")
    pdf.kacheln([
        (f"Stück KW {kw}", format.zahl(k_kw.stueck), k_kw.stueck_veraenderung),
        (f"Umsatz KW {kw}", format.euro(k_kw.umsatz, 0), k_kw.umsatz_veraenderung),
        (f"Stück KW 1–{kw}", format.zahl(k_kum.stueck), k_kum.stueck_veraenderung),
        (f"Umsatz KW 1–{kw}", format.euro(k_kum.umsatz, 0), k_kum.umsatz_veraenderung),
        ("Aktive Filialen", format.zahl(k_kum.aktive_filialen), None),
    ])
    pdf.hinweis(f"Vergleich jeweils mit denselben Kalenderwochen {jahr - 1}. "
                "Umsatz = Menge × ATU-UVP ohne MwSt des Verkaufsjahres.")

    pdf.abschnitt("Nach Gebiet")
    pdf.tabelle(analysen.kw_und_kumuliert(df, f, "gebiet"))
    pdf.abschnitt("Nach Vertriebsleiter")
    pdf.tabelle(analysen.kw_und_kumuliert(df, f, "vertriebsleiter"))
    pdf.abschnitt(f"Produkte (sortiert nach Umsatz KW 1–{kw})")
    pdf.tabelle(analysen.kw_und_kumuliert(df, f, "artikel"))

    if mit_vl_details:
        basis = auswertung.filtern(df, kumuliert)
        vls = (basis.groupby("vertriebsleiter")["umsatz"].sum().sort_values(ascending=False).index.tolist())
        for vl in vls:
            if vl == auswertung.NICHT_ZUGEORDNET:
                continue
            f_vl = replace(f, vls=[vl])
            pdf.abschnitt(f"Vertriebsleiter {vl} – Filialen", min_platz=40)
            pdf.tabelle(analysen.kw_und_kumuliert(df, f_vl, "filiale"))
    return pdf.als_bytes()


# ================================================================= Jahresüberblick


def jahresueberblick_pdf(j: analysen.Jahresueberblick, f: Filter) -> bytes:
    filter_text = " · ".join(t for t in f.beschreibung().split(" · ")[2:]) or "alle Filialen und Artikel"
    pdf = Bericht(f"Jahresüberblick {j.jahr} (KW 1–{j.bis_kw})",
                  f"Vergleich mit KW 1–{j.bis_kw} {j.jahr - 1} · Filter: {filter_text}")
    pdf.alias_nb_pages()
    pdf.abschnitt("Kennzahlen seit Jahresbeginn")
    pdf.kacheln([
        ("Umsatz", format.euro(j.umsatz, 0), j.umsatz_veraenderung),
        ("Stück", format.zahl(j.stueck), j.stueck_veraenderung),
        ("Ø Umsatz / Filiale", format.euro(j.umsatz_pro_filiale, 0),
         auswertung.veraenderung(j.umsatz_pro_filiale or 0, j.umsatz_pro_filiale_vj or 0)),
    ])
    pdf.kacheln([
        ("Ø Stück / Filiale", format.zahl(j.stueck_pro_filiale, 1),
         auswertung.veraenderung(j.stueck_pro_filiale or 0, j.stueck_pro_filiale_vj or 0)),
        ("Aktive Filialen", format.zahl(j.aktive_filialen), None),
        (f"Umsatz {j.jahr - 1} (gleicher Zeitraum)", format.euro(j.umsatz_vj, 0), None),
    ])

    tabellen = analysen.jahresueberblick_tabellen(j)
    pdf.abschnitt("Umsatzentwicklung je Monat", min_platz=75)
    pdf.balken_vergleich(list(j.monate["name"]), list(j.monate["umsatz"]), list(j.monate["umsatz_vj"]), j.jahr)
    pdf.tabelle(tabellen["Monate"])
    pdf.abschnitt("Quartale")
    pdf.tabelle(tabellen["Quartale"])
    pdf.abschnitt("Produktgruppen (Anteil am Umsatz)")
    pdf.tabelle(tabellen["Produktgruppen"])
    for name in ("Top 5 Produkte", "Flop 5 Produkte", "Top 5 Gebiete", "Flop 5 Gebiete"):
        pdf.abschnitt(f"{name} (Veränderung Umsatz in € ggü. Vorjahr)")
        pdf.tabelle(tabellen[name])
    if "Mehrjahresvergleich" in tabellen:
        pdf.abschnitt(f"Mehrjahresvergleich (jeweils KW 1–{j.bis_kw})")
        pdf.tabelle(tabellen["Mehrjahresvergleich"])
    return pdf.als_bytes()
