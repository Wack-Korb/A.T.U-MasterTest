"""Excel-Export (.xlsx) der Auswertungstabellen."""

from __future__ import annotations

import io
import re
from datetime import datetime

import pandas as pd


def spalten_art(spalte: str) -> str:
    """Erkennt am Spaltennamen, wie formatiert wird: int | dez | eur | pct | text."""
    s = spalte.lower()
    if s.startswith("anteil"):
        return "anteil"
    if "%" in s:
        return "pct"
    if re.fullmatch(r"wert \d{4}", s):   # z. B. "Wert 2026" im Jahresüberblick
        return "dez"
    if "umsatz" in s or "€" in s or s.startswith("uvp") or s.startswith("ek"):
        return "eur"
    if "stk./filiale" in s:
        return "dez"
    if "stück" in s or "stk" in s or "filialen" in s or "zeilen" in s:
        return "int"
    return "text"


def als_excel(tabellen: dict[str, pd.DataFrame], info: str = "") -> bytes:
    """Mehrere Tabellen -> eine .xlsx-Datei (ein Blatt je Tabelle).

    Prozentspalten enthalten Prozentwerte (12,5 = 12,5 %), sie werden als Zahl mit ' %' formatiert.
    """
    puffer = io.BytesIO()
    with pd.ExcelWriter(puffer, engine="xlsxwriter") as writer:
        wb = writer.book
        fmt = {
            "titel": wb.add_format({"bold": True, "font_size": 13, "font_color": "#8A6D2F"}),
            "info": wb.add_format({"italic": True, "font_color": "#555555"}),
            "kopf": wb.add_format({"bold": True, "bg_color": "#2B2B2B", "font_color": "#C9A45C",
                                   "border": 1, "text_wrap": True, "valign": "top"}),
            "int": wb.add_format({"num_format": "#,##0"}),
            "dez": wb.add_format({"num_format": "#,##0.00"}),
            "eur": wb.add_format({"num_format": '#,##0.00 "€"'}),
            "pct": wb.add_format({"num_format": '+0.0" %";-0.0" %";0.0" %"'}),
            "anteil": wb.add_format({"num_format": '0.0" %"'}),
            "text": wb.add_format({}),
        }
        for name, df in tabellen.items():
            blatt = (name.replace("×", "x").replace("/", "-"))[:31]
            df.to_excel(writer, sheet_name=blatt, startrow=3, index=False, header=False)
            ws = writer.sheets[blatt]
            ws.write(0, 0, name, fmt["titel"])
            ws.write(1, 0, (info + " · " if info else "") + "Erstellt: "
                     + datetime.now().strftime("%d.%m.%Y %H:%M"), fmt["info"])
            for i, spalte in enumerate(df.columns):
                ws.write(2, i, spalte, fmt["kopf"])
                art = spalten_art(str(spalte))
                laengste = df[spalte].astype(str).str.len().max() if not df.empty else 0
                laengste = 0 if pd.isna(laengste) else int(laengste)
                breite = max(12, min(45, laengste + 2))
                ws.set_column(i, i, breite if art == "text" else 14, fmt[art])
            ws.freeze_panes(3, 1)
            if not df.empty:
                ws.autofilter(2, 0, 2 + len(df), len(df.columns) - 1)
    return puffer.getvalue()
