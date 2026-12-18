"""Fuentes gratuitas (sin IA ni claves) para conciertos, anuncios y eventos.

- La Ganzúa: agenda de conciertos de Madrid (datos estructurados) y sus noticias.
- Bing Noticias (RSS): anuncios de conciertos y noticias de pop-ups en Madrid.
- Feeds de moda urbana: Neo2, Hypebeast, Esquire.
Todas se consultan respetando su robots.txt y con pausas entre peticiones.
"""
import json
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlparse

import requests
from bs4 import BeautifulSoup

from scraper import USER_AGENT, _robots_permite

BASE = Path(__file__).parent
PAUSA = 1.5
_robots_cache: dict[str, bool] = {}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _permitido(url: str) -> bool:
    host = urlparse(url).netloc
    if host not in _robots_cache:
        _robots_cache[host] = _robots_permite(url)
    return _robots_cache[host]


def _get(url: str) -> requests.Response | None:
    if not _permitido(url):
        return None
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    except requests.RequestException:
        return None
    time.sleep(PAUSA)
    return r if r.ok else None


def menciona(nombre: str, texto: str) -> bool:
    """¿Aparece el nombre como palabra completa? Los nombres muy cortos se ignoran (BM, Ovi...)."""
    n = _norm(nombre)
    if len(n) <= 3:
        return False
    return re.search(rf"(?<![\w]){re.escape(n)}(?![\w])", _norm(texto)) is not None


# ── RSS ──────────────────────────────────────────────────────────────

def leer_rss(url: str, fuente: str) -> list[dict]:
    r = _get(url)
    if r is None:
        return []
    try:
        raiz = ET.fromstring(r.content)
    except ET.ParseError:
        return []
    items = []
    for it in raiz.iter("item"):
        enlace = it.findtext("link") or ""
        if "bing.com" in enlace and "url=" in enlace:  # Bing enlaza a través de su redirección
            enlace = parse_qs(urlparse(enlace).query).get("url", [enlace])[0]
        try:
            fecha = parsedate_to_datetime(it.findtext("pubDate") or "").date().isoformat()
        except (TypeError, ValueError):
            fecha = date.today().isoformat()
        titulo = BeautifulSoup(it.findtext("title") or "", "html.parser").get_text(" ", strip=True)
        resumen = BeautifulSoup(it.findtext("description") or "", "html.parser").get_text(" ", strip=True)
        medio = it.findtext("{https://www.bing.com/news/search?q=rss}Source") or it.findtext("source") or fuente
        items.append({"titulo": titulo, "resumen": resumen[:300], "url": enlace, "fecha": fecha, "fuente": medio})
    return items


def bing_noticias(consulta: str) -> list[dict]:
    return leer_rss(f"https://www.bing.com/news/search?q={quote_plus(consulta)}&format=rss&cc=ES", "Bing Noticias")


# ── Conciertos con fecha: agenda de La Ganzúa ────────────────────────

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
                nombre = a.get_text(strip=True)
                nombre = re.sub(r"\s+en Madrid$", "", nombre, flags=re.I)
                lugar = None
                for p in li.select("p.subdatos"):
                    if p.find("br"):  # "Madrid<br/>Sala X"
                        lugar = p.get_text("|", strip=True).split("|")[-1]
                img = li.select_one("img.cover, a.cover img")
                eventos.append({"titulo": nombre, "fecha": li["data-date"][:16], "lugar": lugar,
                                "url": a["href"], "imagen": img["src"] if img and img.get("src") else None,
                                "agotado": "agotad" in li.get_text(" ").lower(), "fuente": "laganzua.net"})
    return eventos


# ── Anuncios de conciertos (noticias) ────────────────────────────────

LUGARES_MADRID = ["madrid", "movistar arena", "wizink", "metropolitano", "vistalegre", "las ventas", "la riviera",
                  "ifema", "torrejon", "getafe", "mostoles", "alcala de henares", "leganes", "fuenlabrada",
                  "mad cool", "tomavistas", "boombastic", "puro latino", "live las ventas", "la cubierta"]
PALABRAS_CONCIERTO = ["concierto", "gira", "tour", "entradas", "actuara", "actua", "festival", "fecha", "cartel",
                      "anuncia", "confirma", "sold out", "agota", "directo"]


def _es_anuncio_madrid(texto: str) -> bool:
    t = _norm(texto)
    return any(l in t for l in LUGARES_MADRID) and any(p in t for p in PALABRAS_CONCIERTO)


def anuncios_conciertos(artistas: list[str], por_dia: int = 20) -> list[dict]:
    """Noticias recientes que anuncian conciertos de tus artistas en Madrid."""
    candidatas: list[dict] = []
    # 1) Noticias de La Ganzúa (portada)
    r = _get("https://www.laganzua.net/noticias")
    if r is not None:
        soup = BeautifulSoup(r.text, "html.parser")
        vistos = set()
        for a in soup.select("a[href*='/noticias/']"):
            titulo = a.get("title") or a.get_text(" ", strip=True)
            if not titulo or a["href"] in vistos or not re.search(r"/noticias/\d+-", a["href"]):
                continue
            vistos.add(a["href"])
            titulo = re.sub(r"\s+\d{1,2} de \w+ de \d{4}.*$", "", titulo)  # quita "16 de diciembre de 2026 | Autor"
            candidatas.append({"titulo": titulo, "resumen": "", "url": a["href"],
                               "fecha": date.today().isoformat(), "fuente": "La Ganzúa"})
    # 2) Bing Noticias: búsquedas generales…
    for q in ["concierto Madrid anuncia", "gira 2027 Madrid entradas", "Movistar Arena concierto anuncia",
              "WiZink Center concierto", "Metropolitano concierto entradas", "festival Madrid 2027 cartel"]:
        candidatas += bing_noticias(q)
    # …y cada día un grupo distinto de tus artistas (en ~10 días se repasan todos)
    largos = [a for a in artistas if len(_norm(a)) > 3]
    if largos:
        grupos = max(1, -(-len(largos) // por_dia))
        hoy_grupo = date.today().toordinal() % grupos
        for a in largos[hoy_grupo * por_dia:(hoy_grupo + 1) * por_dia]:
            candidatas += bing_noticias(f'"{a}" concierto Madrid')

    limite = (date.today() - timedelta(days=30)).isoformat()
    anuncios, claves = [], set()
    for n in candidatas:
        texto = f"{n['titulo']} {n['resumen']}"
        quienes = [a for a in artistas if menciona(a, n["titulo"])]  # el artista tiene que salir en el titular
        if not quienes or not _es_anuncio_madrid(texto) or n["fecha"] < limite:
            continue
        clave = _norm(n["titulo"])[:80]
        if clave in claves:
            continue
        claves.add(clave)
        anuncios.append({**n, "artistas": quienes})
    return anuncios


# ── Pop-ups y eventos de moda (noticias) ─────────────────────────────

FEEDS_MODA = [("https://www.neo2.com/feed/", "Neo2"), ("https://hypebeast.com/feed", "Hypebeast"),
              ("https://www.esquire.com/es/rss/all.xml/", "Esquire")]
# Tiene que haber al menos una señal clara de cultura urbana / evento de moda…
SENALES_CALLE = ["pop-up", "pop up", "popup", "tienda efimera", "mercadillo", "market", "vintage", "streetwear",
                 "sneaker", "zapatilla", "drop", "capsula", "thrift", "skate", "segunda mano", "flagship",
                 "colaboracion", "collab", "edicion limitada"]
# …y no ser de sectores que no te interesan
EXCLUIR = ["belleza", "perfumeria", "maquillaje", "cosmetica", "supermercado", "drogueria", "decathlon",
           "muller", "mueble", "decoracion", "inmobiliari", "hotel de lujo"]


def noticias_calle() -> list[dict]:
    candidatas: list[dict] = []
    for q in ["pop-up Madrid moda", "pop up store Madrid", "streetwear Madrid", "sneakers Madrid tienda",
              "mercadillo moda Madrid", "marca abre tienda Madrid", "vintage market Madrid"]:
        candidatas += bing_noticias(q)
    for url, medio in FEEDS_MODA:
        candidatas += leer_rss(url, medio)

    limite = (date.today() - timedelta(days=30)).isoformat()
    salida, claves = [], set()
    for n in candidatas:
        t = _norm(f"{n['titulo']} {n['resumen']}")
        # "Madrid" en el titular: descarta fichas de producto y noticias de otras ciudades
        if "madrid" not in _norm(n["titulo"]) or n["fecha"] < limite:
            continue
        if not any(p in t for p in SENALES_CALLE) or any(p in _norm(n["titulo"]) for p in EXCLUIR):
            continue
        clave = _norm(n["titulo"])[:80]
        if clave in claves:
            continue
        claves.add(clave)
        salida.append(n)
    return salida


# ── Memoria: qué es nuevo desde la última revisión ───────────────────

def recordar(nombre_archivo: str, items: list[dict], dias: int = 30) -> tuple[list[dict], list[dict]]:
    """Guarda las noticias vistas y devuelve (todas las recientes, las que son nuevas)."""
    ruta = BASE / "datos" / nombre_archivo
    previas = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []
    vistas = {_norm(p["titulo"])[:80] for p in previas} | {p["url"] for p in previas}
    ahora = datetime.now().isoformat(timespec="seconds")
    nuevas = []
    for it in items:
        if _norm(it["titulo"])[:80] not in vistas and it["url"] not in vistas:
            it["visto"] = ahora
            nuevas.append(it)
    limite = (date.today() - timedelta(days=dias)).isoformat()
    todas = [p for p in previas + nuevas if p.get("fecha", "") >= limite]
    todas.sort(key=lambda p: (p.get("fecha", ""), p.get("visto", "")), reverse=True)
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(json.dumps(todas, ensure_ascii=False, indent=1), encoding="utf-8")
    return todas, nuevas
