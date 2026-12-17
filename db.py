"""Historial de productos y precios en SQLite, y detección de novedades."""
import hashlib
import json
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from extractor import Producto

RUTA_DB = Path(__file__).parent / "datos" / "cazador.db"


def conectar(ruta: Path = RUTA_DB) -> sqlite3.Connection:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta)
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE IF NOT EXISTS productos (
            id TEXT PRIMARY KEY, tienda TEXT, nombre TEXT, marca TEXT, categoria TEXT,
            url TEXT, imagen TEXT, moneda TEXT, colores TEXT,
            primera_vez TEXT, ultima_vez TEXT, publicado TEXT
        );
        CREATE TABLE IF NOT EXISTS precios (
            producto_id TEXT, fecha TEXT, precio REAL, precio_original REAL
        );
    """)
    columnas = {c["name"] for c in con.execute("PRAGMA table_info(productos)")}
    if "publicado" not in columnas:  # bases creadas con la versión anterior
        con.execute("ALTER TABLE productos ADD COLUMN publicado TEXT")
    return con


def _es_reciente(fecha_iso: str, dias: int) -> bool:
    try:
        fecha = datetime.fromisoformat(fecha_iso.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return False
    return datetime.now() - fecha <= timedelta(days=dias)


def _id(tienda: str, p: Producto) -> str:
    clave = f"{tienda}|{p.url or p.nombre.lower()}"
    return hashlib.sha1(clave.encode()).hexdigest()[:16]


def _normalizar(s: str | None) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


@dataclass
class Hallazgo:
    tipo: str            # "nuevo", "bajó de precio", "en oferta"
    tienda: str
    producto: Producto
    detalle: str
    te_interesa: bool


def descuento(p: Producto) -> float:
    if p.precio and p.precio_original and p.precio_original > p.precio:
        return float(round(100 * (1 - p.precio / p.precio_original)))
    return 0.0


def te_interesa(p: Producto, intereses: dict) -> bool:
    texto = _normalizar(f"{p.nombre} {p.marca} {p.categoria}")
    palabras = [_normalizar(w) for w in intereses.get("palabras_clave", [])]
    marcas = [_normalizar(m) for m in intereses.get("marcas", [])]
    # Sin palabras clave ni marcas: te interesa todo lo de tus colecciones
    coincide = (not palabras and not marcas) or any(w in texto for w in palabras) or any(m in texto for m in marcas)
    tope = intereses.get("presupuesto_max")
    dentro_presupuesto = tope is None or p.precio is None or p.precio <= tope
    return coincide and dentro_presupuesto


def registrar(con: sqlite3.Connection, tienda: str, productos: list[Producto],
              intereses: dict) -> list[Hallazgo]:
    """Guarda los productos y devuelve lo que vale la pena avisar."""
    ahora = datetime.now().isoformat(timespec="seconds")
    primera_revision = con.execute(
        "SELECT COUNT(*) FROM productos WHERE tienda = ?", (tienda,)).fetchone()[0] == 0
    desc_min = intereses.get("descuento_minimo", 0)
    hallazgos: list[Hallazgo] = []

    for p in productos:
        pid = _id(tienda, p)
        previo = con.execute("SELECT 1 FROM productos WHERE id = ?", (pid,)).fetchone()
        ultimo_precio = con.execute(
            "SELECT precio, precio_original FROM precios WHERE producto_id = ? ORDER BY fecha DESC LIMIT 1", (pid,)
        ).fetchone()
        ya_estaba_en_oferta = bool(
            ultimo_precio and ultimo_precio["precio_original"] and ultimo_precio["precio"] == p.precio)
        interesa = te_interesa(p, intereses)
        d = descuento(p)

        if previo is None:
            con.execute(
                "INSERT INTO productos VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, tienda, p.nombre, p.marca, p.categoria, p.url, p.imagen, p.moneda,
                 json.dumps(p.colores, ensure_ascii=False), ahora, ahora, p.publicado))
            # En la primera revisión todo es "nuevo": solo avisamos lo que te interesa
            # y, si la tienda da fecha de publicación, solo lo publicado hace poco.
            if primera_revision:
                avisar = interesa and (p.publicado is None or _es_reciente(p.publicado, 14))
            else:
                avisar = True
            if avisar:
                hallazgos.append(Hallazgo("nuevo", tienda, p, _precio_txt(p), interesa))
        else:
            con.execute("UPDATE productos SET ultima_vez = ?, imagen = COALESCE(?, imagen) WHERE id = ?",
                        (ahora, p.imagen, pid))
            if ultimo_precio and p.precio and ultimo_precio["precio"] and p.precio < ultimo_precio["precio"]:
                hallazgos.append(Hallazgo(
                    "bajó de precio", tienda, p,
                    f"{ultimo_precio['precio']:g} → {p.precio:g} {p.moneda or ''}".strip(), interesa))

        if d >= desc_min and d > 0 and not ya_estaba_en_oferta and not any(h.producto is p for h in hallazgos):
            if interesa or not primera_revision:
                hallazgos.append(Hallazgo("en oferta", tienda, p, f"-{d:g}% ({_precio_txt(p)})", interesa))

        con.execute("INSERT INTO precios VALUES (?,?,?,?)", (pid, ahora, p.precio, p.precio_original))

    con.commit()
    hallazgos.sort(key=lambda h: (not h.te_interesa, -descuento(h.producto)))
    return hallazgos


def _precio_txt(p: Producto) -> str:
    if p.precio is None:
        return "sin precio"
    txt = f"{p.precio:g} {p.moneda or ''}".strip()
    if p.precio_original and p.precio_original > p.precio:
        txt += f" (antes {p.precio_original:g})"
    return txt


def escaparate(con: sqlite3.Connection, dias_drop: int = 14) -> dict:
    """Estado actual para la revista: drops recientes y ofertas vigentes."""
    filas = [dict(f) for f in con.execute("""
        SELECT p.*, pr.precio, pr.precio_original FROM productos p
        JOIN precios pr ON pr.producto_id = p.id
        WHERE pr.fecha = (SELECT MAX(fecha) FROM precios WHERE producto_id = p.id)
          AND p.ultima_vez = (SELECT MAX(ultima_vez) FROM productos WHERE tienda = p.tienda)
    """)]
    unicos: dict[str, dict] = {}
    for f in filas:  # un mismo producto puede estar en varias colecciones
        f["tienda"] = f["tienda"].split(" · ")[0]
        unicos.setdefault(f["url"] or f["id"], f)
    filas = list(unicos.values())
    for f in filas:
        f["descuento"] = descuento(Producto(nombre=f["nombre"], precio=f["precio"],
                                            precio_original=f["precio_original"]))
    drops = sorted((f for f in filas if f["publicado"] and _es_reciente(f["publicado"], dias_drop)),
                   key=lambda f: f["publicado"], reverse=True)
    ofertas = sorted((f for f in filas if f["descuento"] > 0), key=lambda f: -f["descuento"])
    return {"drops": drops, "ofertas": ofertas, "todos": filas, "total": len(filas)}


def productos_recientes(con: sqlite3.Connection, dias: int) -> list[dict]:
    desde = (datetime.now() - timedelta(days=dias)).isoformat(timespec="seconds")
    filas = con.execute("""
        SELECT p.tienda, p.nombre, p.marca, p.categoria, p.colores, p.url, p.moneda,
               p.primera_vez,
               (SELECT precio FROM precios WHERE producto_id = p.id ORDER BY fecha DESC LIMIT 1) AS precio,
               (SELECT precio_original FROM precios WHERE producto_id = p.id ORDER BY fecha DESC LIMIT 1) AS precio_original,
               (SELECT MAX(precio) FROM precios WHERE producto_id = p.id) AS precio_max
        FROM productos p WHERE p.ultima_vez >= ?
    """, (desde,)).fetchall()
    return [dict(f) for f in filas]
