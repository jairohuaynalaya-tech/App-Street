"""Usa Claude para sacar productos de una página y para resumir tendencias."""
from typing import Optional

from pydantic import BaseModel, Field

_client = None


def cliente():
    # Import diferido: así el resto del proyecto funciona aunque el SDK no cargue.
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


class Producto(BaseModel):
    nombre: str
    marca: Optional[str] = None
    categoria: Optional[str] = Field(None, description="Tipo de prenda: jean, polera, zapatillas, chaqueta...")
    precio: Optional[float] = Field(None, description="Precio actual (el que se paga hoy)")
    precio_original: Optional[float] = Field(None, description="Precio tachado/anterior si está en oferta")
    moneda: Optional[str] = None
    url: Optional[str] = None
    imagen: Optional[str] = None
    colores: list[str] = []
    publicado: Optional[str] = Field(None, description="Fecha de publicación ISO si aparece")


class Extraccion(BaseModel):
    productos: list[Producto]


SISTEMA_EXTRACCION = (
    "Extraes productos de moda de páginas de tiendas online. "
    "Devuelve solo productos reales que se venden en la página (ignora menús, banners y textos legales). "
    "Usa los enlaces <...> y [img ...] que aparecen junto a cada producto. "
    "Si un dato no aparece, déjalo vacío: nunca lo inventes."
)


def extraer_productos(texto_pagina: str, modelo: str) -> list[Producto]:
    resp = cliente().messages.parse(
        model=modelo,
        max_tokens=16000,
        output_config={"effort": "low"},
        system=SISTEMA_EXTRACCION,
        messages=[{"role": "user", "content": texto_pagina}],
        output_format=Extraccion,
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude no procesó esta página (refusal).")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("La página tiene demasiados productos para una sola pasada.")
    return resp.parsed_output.productos


def resumir_tendencias(datos: str, intereses: dict, modelo: str) -> str:
    resp = cliente().messages.create(
        model=modelo,
        max_tokens=8000,
        system=(
            "Eres un analista de moda que ayuda a un creador de contenido. "
            "Responde en español, en Markdown, breve y concreto."
        ),
        messages=[{
            "role": "user",
            "content": (
                f"Mis intereses: {intereses}\n\n"
                f"Productos vistos en mis tiendas en los últimos días (JSON):\n{datos}\n\n"
                "Escríbeme:\n"
                "1. **Tendencias**: prendas, colores y marcas que más aparecen o son nuevas.\n"
                "2. **Mejores ofertas** para mí (máx. 5, con precio y enlace).\n"
                "3. **3 ideas de contenido** (TikTok/Reels) basadas en estas tendencias."
            ),
        }],
    )
    return "".join(b.text for b in resp.content if b.type == "text")
