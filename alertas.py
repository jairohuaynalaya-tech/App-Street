"""Muestra hallazgos en consola, los guarda como reporte HTML y (opcional) los manda por Telegram."""
import html
import os
from datetime import datetime
from pathlib import Path

import requests

from db import Hallazgo

CARPETA_REPORTES = Path(__file__).parent / "reportes"
ICONOS = {"nuevo": "🆕", "bajó de precio": "📉", "en oferta": "🔥"}


def a_consola(hallazgos: list[Hallazgo]) -> None:
    if not hallazgos:
        print("  Nada nuevo que avisar.")
        return
    for h in hallazgos[:20]:
        estrella = "⭐ " if h.te_interesa else ""
        print(f"  {ICONOS.get(h.tipo, '•')} {estrella}[{h.tipo}] {h.producto.nombre} — {h.detalle}")
        if h.producto.url:
            print(f"      {h.producto.url}")
    if len(hallazgos) > 20:
        print(f"  … y {len(hallazgos) - 20} más (los verás en la revista)")


def a_html(hallazgos: list[Hallazgo], resumen_md: str | None = None) -> Path:
    CARPETA_REPORTES.mkdir(exist_ok=True)
    ruta = CARPETA_REPORTES / f"reporte-{datetime.now():%Y-%m-%d_%H%M}.html"
    tarjetas = []
    for h in hallazgos:
        p = h.producto
        img = f'<img src="{html.escape(p.imagen)}" alt="">' if p.imagen else '<div class="sin-img"></div>'
        enlace = html.escape(p.url or "#")
        tarjetas.append(f"""
        <a class="tarjeta{' interesa' if h.te_interesa else ''}" href="{enlace}" target="_blank">
          {img}
          <div class="info">
            <span class="tipo">{ICONOS.get(h.tipo, '')} {html.escape(h.tipo)}</span>
            <strong>{html.escape(p.nombre)}</strong>
            <span>{html.escape(p.marca or '')} · {html.escape(h.tienda)}</span>
            <span class="precio">{html.escape(h.detalle)}</span>
          </div>
        </a>""")
    resumen = f"<section class='resumen'><pre>{html.escape(resumen_md)}</pre></section>" if resumen_md else ""
    ruta.write_text(f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><title>Cazador de tendencias</title>
<style>
 body{{font-family:system-ui,sans-serif;margin:2rem;background:#faf7f2;color:#222}}
 h1{{font-weight:800}} .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:1rem}}
 .tarjeta{{background:#fff;border-radius:12px;overflow:hidden;text-decoration:none;color:inherit;box-shadow:0 1px 4px #0001}}
 .tarjeta.interesa{{outline:3px solid #e4572e}} .tarjeta img,.sin-img{{width:100%;height:240px;object-fit:cover;background:#eee}}
 .info{{padding:.75rem;display:flex;flex-direction:column;gap:.25rem}} .tipo{{font-size:.8rem;text-transform:uppercase;color:#e4572e}}
 .precio{{font-weight:700}} .resumen pre{{white-space:pre-wrap;font-family:inherit;background:#fff;padding:1rem;border-radius:12px}}
</style></head><body>
<h1>Cazador de tendencias — {datetime.now():%d/%m/%Y %H:%M}</h1>
{resumen}
<p>{len(hallazgos)} hallazgos · con borde rojo: coinciden con tus intereses</p>
<div class="grid">{''.join(tarjetas)}</div>
</body></html>""", encoding="utf-8")
    return ruta


def a_telegram(hallazgos: list[Hallazgo], conciertos_nuevos: list[dict] = (),
               eventos_nuevos: list[dict] = (), anuncios_nuevos: list[dict] = (),
               noticias_nuevas: list[dict] = ()) -> bool:
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return False
    importantes = [h for h in hallazgos if h.te_interesa][:10]
    if not (importantes or conciertos_nuevos or eventos_nuevos or anuncios_nuevos or noticias_nuevas):
        return False
    lineas = ["🛍️ STREET · tu agente"]
    lineas += [f"🎤 NUEVO CONCIERTO: {c['titulo']} — {(c.get('fecha') or '')[:10]} · {c.get('lugar') or ''}\n{c['url']}"
               for c in conciertos_nuevos]
    lineas += [f"📰 {n['titulo']}\n{n['url']}" for n in list(anuncios_nuevos)[:5]]
    lineas += [f"📍 {e['nombre']} — {e.get('fecha_inicio') or ''} · {e.get('lugar') or ''}\n{e.get('url') or ''}"
               for e in eventos_nuevos]
    lineas += [f"🛍️ {n['titulo']}\n{n['url']}" for n in list(noticias_nuevas)[:5]]
    lineas += [f"{ICONOS.get(h.tipo, '•')} {h.producto.nombre} — {h.detalle}\n{h.producto.url or ''}"
               for h in importantes]
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                  json={"chat_id": chat, "text": "\n\n".join(lineas)[:4000],  # límite de Telegram: 4096
                        "disable_web_page_preview": True}, timeout=20)
    return True
