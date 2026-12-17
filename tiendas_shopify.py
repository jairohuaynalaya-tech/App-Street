"""Lee colecciones de tiendas Shopify por su JSON público (sin IA).

Cualquier tienda Shopify expone /collections/<nombre>/products.json.
"""
import time
from urllib.parse import urlparse

import requests

from extractor import Producto
from scraper import USER_AGENT, PaginaNoPermitida, _robots_permite

PAUSA = 2  # segundos entre peticiones, para no saturar la tienda


def es_shopify(url: str) -> bool:
    return "/collections/" in url


def productos_de_coleccion(url_coleccion: str, moneda: str = "EUR", max_paginas: int = 4) -> list[Producto]:
    url_coleccion = url_coleccion.split("?")[0].rstrip("/")
    partes = urlparse(url_coleccion)
    raiz = f"{partes.scheme}://{partes.netloc}"
    base_json = f"{url_coleccion}/products.json"
    if not _robots_permite(base_json):
        raise PaginaNoPermitida(f"robots.txt no permite leer {base_json}")

    productos: list[Producto] = []
    for pagina in range(1, max_paginas + 1):
        r = requests.get(base_json, params={"limit": 250, "page": pagina},
                         headers={"User-Agent": USER_AGENT}, timeout=30)
        if r.status_code == 429:  # demasiadas peticiones: esperamos y reintentamos una vez
            time.sleep(15)
            r = requests.get(base_json, params={"limit": 250, "page": pagina},
                             headers={"User-Agent": USER_AGENT}, timeout=30)
        r.raise_for_status()
        lote = r.json().get("products", [])
        for p in lote:
            disponibles = [v for v in p.get("variants", []) if v.get("available", True)]
            if not disponibles:
                continue  # agotado
            precios = [float(v["price"]) for v in disponibles if v.get("price")]
            antes = [float(v["compare_at_price"]) for v in disponibles if v.get("compare_at_price")]
            colores = next((o.get("values", []) for o in p.get("options", [])
                            if o.get("name", "").lower() in ("color", "colour", "colores")), [])
            imagenes = p.get("images") or []
            productos.append(Producto(
                nombre=p["title"],
                marca=p.get("vendor"),
                categoria=p.get("product_type") or None,
                precio=min(precios) if precios else None,
                precio_original=max(antes) if antes else None,
                moneda=moneda,
                url=f"{raiz}/products/{p['handle']}",
                imagen=imagenes[0]["src"] if imagenes else None,
                colores=colores,
                publicado=p.get("published_at") or p.get("created_at"),
            ))
        if len(lote) < 250:
            break
        time.sleep(PAUSA)
    time.sleep(PAUSA)
    return productos
