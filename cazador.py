"""Cazador de tendencias: tiendas, conciertos y eventos streetwear en Madrid.

Uso:
  python cazador.py todo          # revisa todo y genera la revista Street
  python cazador.py revisar       # solo tiendas (novedades, bajadas, ofertas)
  python cazador.py conciertos    # artistas de tu playlist con fecha en Madrid
  python cazador.py eventos       # pop-ups y eventos (búsqueda web con Claude)
  python cazador.py revista       # regenera la revista con los datos guardados
  python cazador.py resumen       # resumen de tendencias + ideas de contenido (Claude)
  python cazador.py todo --sin-ia # todo menos lo que necesita a Claude
"""
import argparse
import json
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

import alertas
import conciertos as mod_conciertos
import db
import eventos as mod_eventos
import fuentes_gratis
import revista
from scraper import PaginaNoPermitida, limpiar_html, obtener_html
from tiendas_shopify import es_shopify, productos_de_coleccion

BASE = Path(__file__).parent


def cargar_config(ruta: str) -> dict:
    with open(BASE / ruta, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _productos(tienda: dict, cfg: dict, sin_ia: bool):
    if tienda.get("url") and es_shopify(tienda["url"]):
        return productos_de_coleccion(tienda["url"], cfg.get("moneda", "EUR"))
    if sin_ia:
        print("  (se salta: esta tienda necesita a Claude)")
        return None
    from extractor import extraer_productos
    html, url_base = obtener_html(tienda)
    texto, recortado = limpiar_html(html, url_base)
    if recortado:
        print("  ⚠️  Página muy grande: se analizó solo la primera parte.")
    return extraer_productos(texto, cfg["modelo"])


def revisar(cfg: dict, con, sin_ia: bool = False) -> list:
    todos = []
    for tienda in cfg["tiendas"]:
        nombre = tienda["nombre"]  # cada colección lleva su propio historial
        print(f"\n🔎 {nombre}")
        try:
            productos = _productos(tienda, cfg, sin_ia)
        except PaginaNoPermitida as e:
            print(f"  ⛔ {e}")
            continue
        except ImportError as e:
            print(f"  ❌ No se pudo cargar el SDK de Claude en este equipo ({e}).")
            continue
        except Exception as e:  # red, credenciales, HTML raro...: seguimos con la siguiente
            print(f"  ❌ No se pudo revisar: {type(e).__name__}: {e}")
            continue
        if productos is None:
            continue
        print(f"  {len(productos)} productos disponibles")
        hallazgos = db.registrar(con, nombre, productos, cfg["intereses"])
        alertas.a_consola(hallazgos)
        todos.extend(hallazgos)
    return todos


def main() -> None:
    load_dotenv(BASE / ".env")
    sys.stdout.reconfigure(encoding="utf-8")  # emojis en la consola de Windows

    ap = argparse.ArgumentParser(description="Cazador de tendencias y ofertas de moda")
    ap.add_argument("accion", choices=["todo", "revisar", "conciertos", "eventos", "revista", "resumen"])
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--sin-ia", action="store_true", help="no usar Claude (útil en equipos donde el SDK no carga)")
    args = ap.parse_args()

    cfg = cargar_config(args.config)
    con = db.conectar(BASE / "datos" / (Path(args.config).stem + ".db"))
    accion = args.accion
    hallazgos, c_nuevos, ev_nuevos, an_nuevos, no_nuevas = [], [], [], [], []

    if accion in ("todo", "revisar"):
        hallazgos = revisar(cfg, con, args.sin_ia)

    if accion in ("todo", "conciertos"):
        print("\n🎤 Conciertos en Madrid de tu playlist")
        lista, c_nuevos, aviso = mod_conciertos.buscar(mod_conciertos.cargar_artistas(), cfg["modelo"],
                                                      usar_web=not args.sin_ia)
        if aviso:
            print(f"  ⚠️  {aviso}")
        mod_conciertos.mostrar(lista, c_nuevos)
        print("\n📰 Anuncios de tus artistas en las noticias")
        _, an_nuevos = fuentes_gratis.recordar(
            "anuncios.json", fuentes_gratis.anuncios_conciertos(mod_conciertos.cargar_artistas()))
        for n in an_nuevos:
            print(f"  🆕 {n['titulo']} ({n['fuente']})")
        if not an_nuevos:
            print("  Nada nuevo.")

    if accion in ("todo", "eventos"):
        print("\n📍 Pop-ups y eventos streetwear")
        lista, ev_nuevos, aviso = mod_eventos.actualizar(cfg["modelo"], usar_web=not args.sin_ia)
        if aviso:
            print(f"  ⚠️  {aviso}")
        mod_eventos.mostrar(lista, ev_nuevos)
        _, no_nuevas = fuentes_gratis.recordar("noticias_calle.json", fuentes_gratis.noticias_calle())
        for n in no_nuevas:
            print(f"  🆕 📰 {n['titulo']} ({n['fuente']})")

    if accion in ("todo", "revista", "revisar"):
        leer = lambda ruta, defecto: json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else defecto
        conc = leer(mod_conciertos.RUTA, [])
        evs = leer(mod_eventos.RUTA, None) or mod_eventos.cargar_manual()
        anuncios = leer(BASE / "datos" / "anuncios.json", [])
        noticias = leer(BASE / "datos" / "noticias_calle.json", [])
        tiendas = list(dict.fromkeys(t.get("tienda") or t["nombre"] for t in cfg["tiendas"]))
        ruta = revista.generar(db.escaparate(con, cfg.get("dias_drop", 14)), conc, c_nuevos, evs, ev_nuevos,
                               tiendas, anuncios, an_nuevos, noticias, no_nuevas)
        print(f"\n📰 Revista: {ruta}")

    if hallazgos or c_nuevos or ev_nuevos or an_nuevos or no_nuevas:
        if alertas.a_telegram(hallazgos, c_nuevos, ev_nuevos, an_nuevos, no_nuevas):
            print("📨 Avisos enviados a Telegram")

    if accion == "resumen":
        from extractor import resumir_tendencias
        recientes = db.productos_recientes(con, cfg.get("dias_resumen", 7))
        if not recientes:
            sys.exit("Aún no hay datos. Ejecuta primero: python cazador.py revisar")
        resumen = resumir_tendencias(json.dumps(recientes, ensure_ascii=False), cfg["intereses"], cfg["modelo"])
        print(resumen)
        print(f"\n📄 Reporte: {alertas.a_html([], resumen)}")


if __name__ == "__main__":
    main()
