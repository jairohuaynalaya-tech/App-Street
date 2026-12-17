"""Prueba la limpieza de HTML y la detección de novedades sin llamar a Claude.

Simula dos días en la tienda de ejemplo con productos escritos a mano.
Uso: python prueba_sin_ia.py
"""
import sys
import tempfile
from pathlib import Path

import alertas
import db
from extractor import Producto
from scraper import limpiar_html

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).parent
INTERESES = {"palabras_clave": ["jean", "cargo", "chaqueta", "hoodie", "oversize"],
             "marcas": [], "presupuesto_max": 200, "descuento_minimo": 20}

texto, _ = limpiar_html((BASE / "ejemplos/tienda_dia1.html").read_text(encoding="utf-8"), "https://urbano.demo/")
assert "tracking" not in texto and "Jean Baggy" in texto and "https://urbano.demo/p/jean-baggy-azul" in texto
print("✓ limpieza de HTML\n")

P = lambda n, precio, antes=None, slug="": Producto(
    nombre=n, marca="Urbano", precio=precio, precio_original=antes, moneda="PEN",
    url=f"https://urbano.demo/p/{slug}")
dia1 = [P("Jean Baggy Azul Lavado", 149.9, slug="jean"), P("Pantalón Cargo Verde", 129.9, slug="cargo"),
        P("Hoodie Oversize Negro", 99.9, 159.9, "hoodie"), P("Zapatillas Retro", 249.9, slug="zap"),
        P("Polo a Rayas", 59.9, slug="polo")]
dia2 = [P("Jean Baggy Azul Lavado", 104.9, 149.9, "jean"), P("Pantalón Cargo Verde", 129.9, slug="cargo"),
        P("Hoodie Oversize Negro", 99.9, 159.9, "hoodie"), P("Chaqueta Denim Oversize", 179.9, slug="chaqueta"),
        P("Zapatillas Retro", 249.9, slug="zap")]

con = db.conectar(Path(tempfile.mkdtemp()) / "prueba.db")
print("Día 1 (primera revisión: solo avisa lo que te interesa)")
h1 = db.registrar(con, "Urbano", dia1, INTERESES)
alertas.a_consola(h1)
print("\nDía 2")
h2 = db.registrar(con, "Urbano", dia2, INTERESES)
alertas.a_consola(h2)

tipos2 = {(h.tipo, h.producto.nombre) for h in h2}
assert ("bajó de precio", "Jean Baggy Azul Lavado") in tipos2
assert ("nuevo", "Chaqueta Denim Oversize") in tipos2
assert not any(h.producto.nombre == "Zapatillas Retro" for h in h2)  # sin cambios: no avisa
assert not any(h.producto.nombre == "Hoodie Oversize Negro" for h in h2)  # oferta ya avisada ayer
assert len(db.productos_recientes(con, 7)) == 6
print(f"\n✓ detección correcta · reporte: {alertas.a_html(h2)}")
