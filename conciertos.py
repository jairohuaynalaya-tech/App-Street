"""Busca conciertos en Madrid de los artistas de tu playlist (sin IA).

Fuente: listados por estilo de conciertos.club (su robots.txt lo permite).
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


def buscar(artistas: list[str]) -> tuple[list[dict], list[dict]]:
    """Devuelve (todos los conciertos de tus artistas, los recién anunciados)."""
    anteriores = {c["url"]: c for c in json.loads(RUTA.read_text(encoding="utf-8"))} if RUTA.exists() else {}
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

    ahora = datetime.now().isoformat(timespec="seconds")
    # Conciertos añadidos a mano (otras webs, ruedas de prensa...) que aún no han pasado
    manual = BASE / "conciertos_manual.yaml"
    if manual.exists():
        import yaml
        for c in yaml.safe_load(manual.read_text(encoding="utf-8")) or []:
            c = {k: (str(v) if k == "fecha" else v) for k, v in c.items()}
            if c["url"] not in vistos and (c.get("fecha") or "9999") >= ahora[:10]:
                vistos[c["url"]] = {"fuente": "manual", "imagen": None, "agotado": False, **c}
    nuevos = []
    for url, c in vistos.items():
        c["anunciado"] = anteriores.get(url, {}).get("anunciado", ahora)
        if url not in anteriores:
            nuevos.append(c)

    lista = sorted(vistos.values(), key=lambda c: c.get("fecha") or "")
    RUTA.parent.mkdir(exist_ok=True)
    RUTA.write_text(json.dumps(lista, ensure_ascii=False, indent=1), encoding="utf-8")
    return lista, nuevos


def mostrar(conciertos: list[dict], nuevos: list[dict]) -> None:
    urls_nuevos = {c["url"] for c in nuevos}
    if not conciertos:
        print("  Ningún artista de tu playlist tiene concierto anunciado en Madrid.")
    for c in conciertos:
        marca = "🆕 " if c["url"] in urls_nuevos else "   "
        fecha = (c.get("fecha") or "fecha por confirmar")[:16].replace("T", " ")
        print(f"  {marca}🎤 {c['titulo']} — {fecha} · {c.get('lugar') or ''}{' (AGOTADO)' if c.get('agotado') else ''}")
