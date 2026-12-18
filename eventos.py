"""Pop-ups y eventos de streetwear en Madrid.

Junta dos fuentes:
- eventos_manual.yaml: lo que añades tú (por ejemplo, lo que ves en Instagram).
- Búsqueda web con Claude (herramienta web_search): necesita el SDK de Claude y credenciales.
"""
import json
from datetime import date
from pathlib import Path

import yaml

BASE = Path(__file__).parent
RUTA = BASE / "datos" / "eventos.json"

PROMPT = """Hoy es {hoy}. Busca en la web pop-ups, mercados, lanzamientos (drops con tienda física),
fiestas de marca y ferias de streetwear, sneakers o moda urbana en Madrid (ciudad y alrededores)
que se celebren entre hoy y dentro de 10 semanas. Prioriza marcas independientes y de cultura urbana.
Descarta eventos ya pasados y los que no son de moda (belleza, decoración...).

Responde SOLO con un bloque ```json con una lista de objetos con estas claves:
nombre, tipo, fecha_inicio (AAAA-MM-DD), fecha_fin (AAAA-MM-DD o null), lugar, descripcion (1 frase), url (fuente).
Si no encuentras nada fiable, devuelve [].
"""


def cargar_manual() -> list[dict]:
    ruta = BASE / "eventos_manual.yaml"
    if not ruta.exists():
        return []
    eventos = yaml.safe_load(ruta.read_text(encoding="utf-8")) or []
    for e in eventos:
        e["fuente"] = "manual"
        for k in ("fecha_inicio", "fecha_fin"):
            if e.get(k):
                e[k] = str(e[k])
    return eventos


def buscar_en_web(modelo: str) -> list[dict]:
    from extractor import buscar_web_json
    eventos = [e for e in buscar_web_json(PROMPT.format(hoy=date.today().isoformat()), modelo, 8)
               if isinstance(e, dict) and e.get("nombre")]
    for e in eventos:
        e["fuente"] = "web"
    return eventos


def actualizar(modelo: str, usar_web: bool = True) -> tuple[list[dict], list[dict], str | None]:
    """Devuelve (eventos próximos, nuevos desde la última vez, aviso si la web falló)."""
    anteriores = json.loads(RUTA.read_text(encoding="utf-8")) if RUTA.exists() else []
    claves_previas = {(e["nombre"].lower(), e.get("fecha_inicio")) for e in anteriores}
    aviso = None
    web: list[dict] = []
    if usar_web:
        try:
            web = buscar_en_web(modelo)
        except Exception as e:  # sin SDK, sin credenciales o sin red
            aviso = f"búsqueda web no disponible ({type(e).__name__}); uso los eventos guardados"
            web = [e for e in anteriores if e.get("fuente") == "web"]

    hoy = date.today().isoformat()
    todos: dict[tuple, dict] = {}
    for e in cargar_manual() + web:
        fin = e.get("fecha_fin") or e.get("fecha_inicio") or "9999"
        if fin >= hoy:
            todos.setdefault((e["nombre"].lower(), e.get("fecha_inicio")), e)
    lista = sorted(todos.values(), key=lambda e: e.get("fecha_inicio") or "9999")
    nuevos = [e for k, e in todos.items() if k not in claves_previas]

    RUTA.parent.mkdir(exist_ok=True)
    RUTA.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
    return lista, nuevos, aviso


def mostrar(eventos: list[dict], nuevos: list[dict]) -> None:
    ids_nuevos = {id(e) for e in nuevos}
    if not eventos:
        print("  No hay eventos próximos guardados.")
    for e in eventos:
        marca = "🆕 " if id(e) in ids_nuevos else "   "
        fechas = e.get("fecha_inicio") or "fecha por confirmar"
        if e.get("fecha_fin") and e["fecha_fin"] != e.get("fecha_inicio"):
            fechas += f" → {e['fecha_fin']}"
        print(f"  {marca}📍 {e['nombre']} — {fechas} · {e.get('lugar') or ''}")
