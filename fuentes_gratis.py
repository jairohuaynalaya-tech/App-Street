"""Fuente gratuita (sin IA ni claves) de conciertos: la agenda de Madrid de La Ganzúa.

Se consulta respetando su robots.txt y con pausas entre peticiones.
"""
import re
import time
from datetime import date

import requests
from bs4 import BeautifulSoup

from scraper import USER_AGENT, _robots_permite

PAUSA = 1.5


def _get(url: str) -> requests.Response | None:
    if not _robots_permite(url):
        return None
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    except requests.RequestException:
        return None
    time.sleep(PAUSA)
    return r if r.ok else None


def agenda_laganzua(max_paginas: int = 25) -> list[dict]:
    """Todos los conciertos de Madrid de este año y el siguiente."""
    eventos = []
    hoy = date.today()
    for anio in (hoy.year, hoy.year + 1):
        for pagina in range(1, max_paginas + 1):
            url = f"https://www.laganzua.net/conciertos/madrid/{anio}" + (f"/pagina-{pagina}" if pagina > 1 else "")
            r = _get(url)
            if r is None:
                break
            lis = BeautifulSoup(r.text, "html.parser").select("#events-list li[data-date]")
            if not lis:
                break
            for li in lis:
                a = li.select_one("h2 a")
                if not a:
                    continue
                nombre = re.sub(r"\s+en Madrid$", "", a.get_text(strip=True), flags=re.I)
                lugar = None
                for p in li.select("p.subdatos"):
                    if p.find("br"):  # "Madrid<br/>Sala X"
                        lugar = p.get_text("|", strip=True).split("|")[-1]
                img = li.select_one("a.cover img")
                eventos.append({"titulo": nombre, "fecha": li["data-date"][:16], "lugar": lugar,
                                "url": a["href"], "imagen": img["src"] if img and img.get("src") else None,
                                "agotado": "agotad" in li.get_text(" ").lower(), "fuente": "laganzua.net"})
    return eventos
