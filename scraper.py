"""Descarga una página de tienda y la reduce a texto útil para Claude."""
import json
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

USER_AGENT = "CazadorTendencias/0.1 (proyecto personal de estudiante)"
MAX_CARACTERES = 120_000  # tope para no mandar páginas gigantes al modelo


class PaginaNoPermitida(Exception):
    pass


def _robots_permite(url: str) -> bool:
    partes = urlparse(url)
    rp = RobotFileParser(f"{partes.scheme}://{partes.netloc}/robots.txt")
    try:
        rp.read()
    except Exception:
        return True  # sin robots.txt legible: se asume permitido
    return rp.can_fetch(USER_AGENT, url)


def obtener_html(tienda: dict) -> tuple[str, str]:
    """Devuelve (html, url_base). Acepta `url` o `archivo` local."""
    if tienda.get("archivo"):
        ruta = Path(__file__).parent / tienda["archivo"]
        return ruta.read_text(encoding="utf-8"), tienda.get("url_base", "https://demo.local/")

    url = tienda["url"]
    if not _robots_permite(url):
        raise PaginaNoPermitida(f"robots.txt de {urlparse(url).netloc} no permite leer {url}")
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    resp.raise_for_status()
    return resp.text, url


def limpiar_html(html: str, url_base: str) -> tuple[str, bool]:
    """Quita scripts y estilos, conserva texto, enlaces, imágenes y datos JSON-LD.

    Devuelve (texto, recortado).
    """
    soup = BeautifulSoup(html, "html.parser")

    # Muchas tiendas publican sus productos como JSON-LD (schema.org/Product)
    datos_estructurados = []
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            datos_estructurados.append(json.loads(s.string or ""))
        except json.JSONDecodeError:
            pass

    for tag in soup(["script", "style", "noscript", "svg", "iframe", "header", "footer", "nav"]):
        tag.decompose()

    for a in soup.find_all("a", href=True):
        a.insert_after(f" <{urljoin(url_base, a['href'])}> ")
    for img in soup.find_all("img", src=True):
        img.insert_after(f" [img {urljoin(url_base, img['src'])}] ")

    texto = " ".join(soup.get_text(" ").split())
    if datos_estructurados:
        texto = "DATOS JSON-LD:\n" + json.dumps(datos_estructurados, ensure_ascii=False)[:40_000] + "\n\nTEXTO:\n" + texto

    recortado = len(texto) > MAX_CARACTERES
    return texto[:MAX_CARACTERES], recortado
