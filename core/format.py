"""Deutsche Zahlen- und Datumsformate für die Anzeige."""

from __future__ import annotations

import math
from datetime import date, datetime


def _ist_leer(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def zahl(x, nachkomma: int = 0) -> str:
    """1234567.8 -> '1.234.568' bzw. '1.234.567,80'."""
    if _ist_leer(x):
        return "–"
    if not isinstance(x, (int, float)):
        try:
            x = float(x)
        except (TypeError, ValueError):
            return str(x)   # Text bleibt Text
    s = f"{x:,.{nachkomma}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def euro(x, nachkomma: int = 2) -> str:
    return "–" if _ist_leer(x) else f"{zahl(x, nachkomma)} €"


def prozent(x, nachkomma: int = 1, vorzeichen: bool = True) -> str:
    if _ist_leer(x):
        return "–"
    s = zahl(x, nachkomma)
    if vorzeichen and x > 0:
        s = "+" + s
    return f"{s} %"


def datum(x) -> str:
    """ISO-Text oder Datum -> 'TT.MM.JJJJ' (mit Uhrzeit, falls vorhanden)."""
    if not x:
        return ""
    if isinstance(x, str):
        try:
            x = datetime.fromisoformat(x)
        except ValueError:
            return x
    if isinstance(x, datetime):
        return x.strftime("%d.%m.%Y %H:%M") if (x.hour or x.minute) else x.strftime("%d.%m.%Y")
    if isinstance(x, date):
        return x.strftime("%d.%m.%Y")
    return str(x)


def kw_liste(kws: list) -> str:
    """[[2026, 1], [2026, 2], [2026, 3], [2026, 9]] -> 'KW 1–3, 9/2026'."""
    if not kws:
        return "–"
    nach_jahr: dict[int, list[int]] = {}
    for j, kw in kws:
        nach_jahr.setdefault(int(j), []).append(int(kw))
    teile = []
    for j in sorted(nach_jahr):
        wochen = sorted(set(nach_jahr[j]))
        bereiche, start, vor = [], wochen[0], wochen[0]
        for w in wochen[1:] + [None]:
            if w is not None and w == vor + 1:
                vor = w
                continue
            bereiche.append(f"{start}" if start == vor else f"{start}–{vor}")
            if w is not None:
                start = vor = w
        teile.append(f"KW {', '.join(bereiche)}/{j}")
    return "; ".join(teile)
