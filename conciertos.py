"""Busca conciertos en Madrid de los artistas de tu playlist.

Fuentes:
- conciertos.club, listados por estilo (sin IA; su robots.txt lo permite).
- Agenda de Madrid de La Ganzúa (sin IA).
- Opcional: búsqueda web con Claude (solo si hay clave de Claude; cuesta dinero).
- conciertos_manual.yaml, lo que añadas tú.
Los conciertos se guardan en datos/conciertos.json; los que no estaban antes
se marcan como anuncio nuevo y se avisan.
"""
import json
import re
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from scraper import USER_AGENT, _robots_permite

BASE = Path(__file__).parent
RUTA = BASE / "datos" / "conciertos.json"
WEB = "https://conciertos.club"
ESTILOS = ["urbana-reggaeton-trap", "hip-hop", "musica-latina", "pop-latino", "pop",
           "pop-rock-indie", "rock-rock-alternativo", "electronica-dance", "blues-rnb", "pop-electronico"]


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def cargar_artistas(ruta: Path = BASE / "artistas.txt") -> list[str]:
    return [l.strip() for l in ruta.read_text(encoding="utf-8-sig").splitlines()
            if l.strip() and not l.startswith("#")]


def _coincide(artista: str, titulo: str) -> bool:
    a, t = _norm(artista), _norm(titulo)
    if len(a) <= 3:  # nombres muy cortos (BM, Ovi...): solo si el título es exactamente ese nombre
        return a == t.strip()
    return re.search(rf"(?<![\w]){re.escape(a)}(?![\w])", t) is not None


def _leer_estilo(estilo: str) -> list[dict]:
    url = f"{WEB}/madrid/conciertos/estilos/{estilo}"
    if not _robots_permite(url):
        return []
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    if r.status_code != 200:
        return []
    soup = BeautifulSoup(r.text, "html.parser")
    eventos = []
    for li in soup.select("li"):
        a = li.select_one("a.nombre")
        if not a:
            continue
        # La fecha viene como "V9/4/27 21:00" en el bloque .time
        hora = li.select_one(".time")
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2})\D*(\d{1,2}:\d{2})?", hora.get_text(" ") if hora else "")
        fecha = None
        if m:
            d, mes, a2, hh = m.groups()
            fecha = f"20{a2}-{int(mes):02d}-{int(d):02d}" + (f"T{int(hh.split(':')[0]):02d}:{hh.split(':')[1]}" if hh else "")
        local = li.select_one("a.local")
        img = li.select_one(".img img")
        eventos.append({
            "titulo": a.get_text(strip=True),
            "fecha": fecha,
            "lugar": local.get_text(" ", strip=True).replace(". Madrid", "") if local else None,
            "url": WEB + a["href"],
            "imagen": WEB + img["data-src"] if img and img.get("data-src") else None,
            "agotado": "agotad" in li.get_text(" ").lower(),
            "fuente": "conciertos.club",
        })
    return eventos


RUTA_WEB = BASE / "datos" / "conciertos_web.json"

PROMPT_WEB = """Hoy es {hoy}. Busca en la web conciertos en Madrid o en la Comunidad de Madrid
(salas, estadios, festivales, fiestas populares) de estos artistas, con fecha a partir de hoy.
Fíjate sobre todo en anuncios recientes (últimas 2 semanas): giras nuevas, fechas añadidas, festivales con cartel nuevo.
Usa fuentes fiables (web del recinto, ticketeras, prensa musical) y no inventes fechas.

Artistas: {artistas}

Responde SOLO con un bloque ```json con una lista de objetos con estas claves:
artista (tal como aparece en la lista), titulo, fecha (AAAA-MM-DD o AAAA-MM-DDTHH:MM), lugar,
url (fuente), nota (p. ej. cuándo salen las entradas; o null). Si no encuentras nada, devuelve [].
"""


def _clave(c: dict) -> tuple:
    """Identifica un concierto aunque venga de fuentes distintas: artista + día."""
    artista = (c.get("artistas") or [c.get("titulo", "")])[0]
    return _norm(artista), (c.get("fecha") or "")[:10]


def buscar_en_web(artistas: list[str], modelo: str) -> list[dict]:
    """Busca anuncios con Claude y los acumula en datos/conciertos_web.json hasta que pasen."""
    from extractor import buscar_web_json
    hoy = datetime.now().date().isoformat()
    guardados = json.loads(RUTA_WEB.read_text(encoding="utf-8")) if RUTA_WEB.exists() else []
    validos = {_norm(a): a for a in artistas}
    for c in buscar_web_json(PROMPT_WEB.format(hoy=hoy, artistas=", ".join(artistas)), modelo, 15):
        if not isinstance(c, dict) or not c.get("url") or not c.get("fecha"):
            continue
        artista = validos.get(_norm(str(c.get("artista", ""))))
        if not artista:  # solo artistas de tu playlist
            continue
        guardados.append({"titulo": c.get("titulo") or artista, "artistas": [artista], "fecha": str(c["fecha"]),
                          "lugar": c.get("lugar"), "url": c["url"], "nota": c.get("nota"),
                          "imagen": None, "agotado": False, "fuente": "web"})
    unicos = {}
    for c in guardados:
        if (c.get("fecha") or "9999") >= hoy:
            unicos.setdefault(_clave(c), c)
    RUTA_WEB.parent.mkdir(exist_ok=True)
    RUTA_WEB.write_text(json.dumps(list(unicos.values()), ensure_ascii=False, indent=1), encoding="utf-8")
    return list(unicos.values())


def buscar(artistas: list[str], modelo: str | None = None,
           usar_web: bool = False) -> tuple[list[dict], list[dict], str | None]:
    """Devuelve (todos los conciertos de tus artistas, los recién anunciados, aviso si la web falló)."""
    previos = json.loads(RUTA.read_text(encoding="utf-8")) if RUTA.exists() else []
    anteriores_url = {c["url"]: c for c in previos}
    anteriores = {_clave(c): c for c in previos}
    aviso = None
    vistos: dict[str, dict] = {}
    for estilo in ESTILOS:
        for ev in _leer_estilo(estilo):
            if ev["url"] in vistos:
                continue
            quienes = [a for a in artistas if _coincide(a, ev["titulo"])]
            if quienes:
                ev["artistas"] = quienes
                vistos[ev["url"]] = ev
        time.sleep(1.5)

    # Agenda de La Ganzúa (gratis). Si conciertos.club ya tiene ese artista ese día, es el mismo
    # concierto; pero dos pases el mismo día dentro de La Ganzúa (16:00 y 21:00) sí se conservan.
    from fuentes_gratis import agenda_laganzua
    claves_club = {_clave(c) for c in vistos.values()}
    for ev in agenda_laganzua():
        if "vip" in _norm(ev["titulo"]):
            continue  # "Paquetes VIP" no es otro concierto
        ev["titulo"] = re.sub(r"\s*-\s*[^-]*fecha madrid.*$", "", ev["titulo"], flags=re.I).strip()
        quienes = [a for a in artistas if _coincide(a, ev["titulo"])]
        if not quienes:
            continue
        ev["artistas"] = quienes
        if _clave(ev) not in claves_club and ev["url"] not in vistos:
            vistos[ev["url"]] = ev

    ahora = datetime.now().isoformat(timespec="seconds")
    # Conciertos añadidos a mano (otras webs, ruedas de prensa...) que aún no han pasado
    manual = BASE / "conciertos_manual.yaml"
    if manual.exists():
        import yaml
        claves_ya = {_clave(c) for c in vistos.values()}
        for c in yaml.safe_load(manual.read_text(encoding="utf-8")) or []:
            c = {k: (str(v) if k == "fecha" else v) for k, v in c.items()}
            # si una agenda ya lo tiene (mismo artista y día), la versión de la agenda manda
            if _clave(c) in claves_ya:
                for v in vistos.values():  # conservamos tu nota (p. ej. cuándo salen las entradas)
                    if _clave(v) == _clave(c) and c.get("nota") and not v.get("nota"):
                        v["nota"] = c["nota"]
            elif c["url"] not in vistos and (c.get("fecha") or "9999") >= ahora[:10]:
                vistos[c["url"]] = {"fuente": "manual", "imagen": None, "agotado": False, **c}

    # Anuncios encontrados en la web por Claude (o los guardados de días anteriores)
    if usar_web and modelo:
        try:
            web = buscar_en_web(artistas, modelo)
        except Exception as e:  # sin SDK, sin clave o sin red: usamos lo ya guardado
            aviso = f"búsqueda web no disponible ({type(e).__name__}); uso los anuncios guardados"
            web = json.loads(RUTA_WEB.read_text(encoding="utf-8")) if RUTA_WEB.exists() else []
    else:
        web = json.loads(RUTA_WEB.read_text(encoding="utf-8")) if RUTA_WEB.exists() else []
    claves = {_clave(c) for c in vistos.values()}
    for c in web:
        if _clave(c) not in claves and c["url"] not in vistos and (c.get("fecha") or "9999") >= ahora[:10]:
            vistos[c["url"]] = c
            claves.add(_clave(c))

    nuevos = []
    for c in vistos.values():
        previo = anteriores_url.get(c["url"]) or anteriores.get(_clave(c))
        c["anunciado"] = previo.get("anunciado", ahora) if previo else ahora
        if previo is None:
            nuevos.append(c)

    lista = sorted(vistos.values(), key=lambda c: c.get("fecha") or "")
    RUTA.parent.mkdir(exist_ok=True)
    RUTA.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
    return lista, nuevos, aviso


def mostrar(conciertos: list[dict], nuevos: list[dict]) -> None:
    urls_nuevos = {c["url"] for c in nuevos}
    if not conciertos:
        print("  Ningún artista de tu playlist tiene concierto anunciado en Madrid.")
    for c in conciertos:
        marca = "🆕 " if c["url"] in urls_nuevos else "   "
        fecha = (c.get("fecha") or "fecha por confirmar")[:16].replace("T", " ")
        print(f"  {marca}🎤 {c['titulo']} — {fecha} · {c.get('lugar') or ''}{' (AGOTADO)' if c.get('agotado') else ''}")
