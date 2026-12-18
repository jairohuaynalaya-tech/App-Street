"""Genera la revista "Street" en HTML (instalable como app) a partir de los datos del agente."""
import hashlib
import html
import shutil
from datetime import date, datetime
from pathlib import Path

import requests

from scraper import USER_AGENT

CARPETA = Path(__file__).parent / "reportes"
MESES = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]
DIAS = ["LUN", "MAR", "MIÉ", "JUE", "VIE", "SÁB", "DOM"]

e = lambda s: html.escape(str(s or ""))


def _img(url: str | None, ancho: int = 700) -> str:
    """Descarga la foto a reportes/img/ (la revista se ve sin internet) y devuelve la ruta local."""
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    if "cdn.shopify.com" in url or "/cdn/shop/" in url:  # Shopify sirve la imagen al tamaño pedido
        url += ("&" if "?" in url else "?") + f"width={ancho}"
    base = hashlib.sha1(url.encode()).hexdigest()[:16]
    carpeta = CARPETA / "img"
    existente = next(carpeta.glob(base + ".*"), None) if carpeta.exists() else None
    if existente:
        return f"img/{existente.name}"
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
        r.raise_for_status()
    except requests.RequestException:
        return url  # si falla, se usa la imagen online
    cab = r.content[:12]  # la extensión según el contenido real (jpg, png, gif o webp)
    ext = "png" if cab.startswith(b"\x89PNG") else "gif" if cab.startswith(b"GIF8") else \
          "webp" if cab[8:12] == b"WEBP" else "jpg"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / f"{base}.{ext}").write_bytes(r.content)
    return f"img/{base}.{ext}"


def _precio(v: float | None, moneda: str | None = "EUR") -> str:
    if v is None:
        return ""
    simbolo = "€" if (moneda or "EUR").upper() == "EUR" else (moneda or "")
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").replace(",00", "") + f" {simbolo}"


def _fecha(iso: str | None) -> tuple[str, str, str, str]:
    """(día, MES, DÍA_SEMANA, hora)"""
    if not iso:
        return "?", "POR CONFIRMAR", "", ""
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        d = datetime.fromisoformat(iso[:10])
    hora = d.strftime("%H:%M") if "T" in iso else ""
    return str(d.day), MESES[d.month - 1], DIAS[d.weekday()], hora


def _rango(ini: str | None, fin: str | None) -> str:
    if not ini:
        return "Fecha por confirmar"
    d1, m1, *_ = _fecha(ini)
    if not fin or fin == ini:
        return f"{d1} {m1}"
    d2, m2, *_ = _fecha(fin)
    return f"{d1}–{d2} {m1}" if m1 == m2 else f"{d1} {m1} – {d2} {m2}"


def _tarjeta_producto(p: dict, grande: bool = False) -> str:
    sticker = f'<span class="sticker">-{p["descuento"]:g}%</span>' if p.get("descuento") else ""
    antes = f'<s>{_precio(p["precio_original"], p["moneda"])}</s>' if p.get("descuento") else ""
    return f"""
      <a class="prod{' prod--xl' if grande else ''}" href="{e(p['url'])}" target="_blank" rel="noopener">
        <figure><img src="{e(_img(p.get('imagen'), 900 if grande else 600))}" alt="{e(p['nombre'])}" loading="lazy">{sticker}</figure>
        <span class="etiqueta">{e(p['tienda'])}</span>
        <h3>{e(p['nombre'])}</h3>
        <p class="precio">{antes} <b>{_precio(p['precio'], p['moneda'])}</b></p>
      </a>"""


def _agrupar(conciertos: list[dict]) -> list[list[dict]]:
    """Junta las fechas de un mismo artista en el mismo recinto (Quevedo x6 → una entrada)."""
    grupos: dict[tuple, list[dict]] = {}
    for c in conciertos:
        grupos.setdefault((c["titulo"].lower(), (c.get("lugar") or "").lower()), []).append(c)
    return sorted(grupos.values(), key=lambda g: g[0].get("fecha") or "9999")


def _concierto(grupo: list[dict], urls_nuevos: set) -> str:
    c = grupo[0]
    dia, mes, sem, hora = _fecha(c.get("fecha"))
    nuevo = any(x["url"] in urls_nuevos for x in grupo)
    todas_agotadas = all(x.get("agotado") for x in grupo)
    badges = ("<span class='badge badge--nuevo'>Nuevo anuncio</span>" if nuevo else "") + \
             ("<span class='badge badge--agotado'>Agotado</span>" if todas_agotadas else "")
    nota = f"<p class='nota'>{e(c['nota'])}</p>" if c.get("nota") else ""
    if len(grupo) > 1:
        fechas = " · ".join(f"{_fecha(x.get('fecha'))[0]} {_fecha(x.get('fecha'))[1]}"
                            + (" (agotado)" if x.get("agotado") and not todas_agotadas else "") for x in grupo)
        extra_fechas = f"<p class='fechas'>{len(grupo)} fechas: {e(fechas)}</p>"
        sem, hora = "", f"+{len(grupo) - 1} fechas"
    else:
        extra_fechas = ""
    return f"""
      <a class="ticket" href="{e(c['url'])}" target="_blank" rel="noopener">
        <div class="ticket__fecha"><b>{e(dia)}</b><span>{e(mes)}</span><small>{e(sem)} {e(hora)}</small></div>
        <div class="ticket__info">
          <h3>{e(c['titulo'])}</h3>
          <p>{e(c.get('lugar'))}</p>{extra_fechas}{nota}
        </div>
        <div class="ticket__extra">{badges}<span class="flecha">↗</span></div>
      </a>"""


def _evento(ev: dict, nuevo: bool) -> str:
    return f"""
      <a class="evento" href="{e(ev.get('url'))}" target="_blank" rel="noopener">
        <span class="evento__fecha">{e(_rango(ev.get('fecha_inicio'), ev.get('fecha_fin')))}</span>
        {"<span class='badge badge--nuevo'>Nuevo</span>" if nuevo else ""}
        <span class="etiqueta">{e(ev.get('tipo') or 'Evento')}</span>
        <h3>{e(ev['nombre'])}</h3>
        <p>{e(ev.get('descripcion'))}</p>
        <p class="lugar">📍 {e(ev.get('lugar'))}</p>
      </a>"""


def _noticias(items: list[dict], nuevas: list[dict], oscuro: bool = False) -> str:
    if not items:
        return ""
    urls_nuevas = {n["url"] for n in nuevas}
    filas = "".join(
        f"""<li><a href="{e(n['url'])}" target="_blank" rel="noopener">
          <span class="noticia__meta">{e(_fecha(n.get('fecha'))[0])} {e(_fecha(n.get('fecha'))[1])} · {e(n.get('fuente'))}</span>
          <b>{e(n['titulo'])}</b>{"<span class='badge badge--nuevo'>Nuevo</span>" if n['url'] in urls_nuevas else ""}</a></li>"""
        for n in items[:8])
    return f'<ul class="noticias{" noticias--oscuro" if oscuro else ""}">{filas}</ul>'


def generar(escaparate: dict, conciertos: list[dict], conciertos_nuevos: list[dict],
            eventos: list[dict], eventos_nuevos: list[dict], tiendas: list[str],
            anuncios: list[dict] = (), anuncios_nuevos: list[dict] = (),
            noticias: list[dict] = (), noticias_nuevas: list[dict] = ()) -> Path:
    hoy = date.today()
    num = hoy.isocalendar()[1]
    urls_c_nuevos = {c["url"] for c in conciertos_nuevos}
    claves_ev_nuevos = {(x["nombre"], x.get("fecha_inicio")) for x in eventos_nuevos}

    drops = escaparate["drops"][:12]
    titulo_drops = "Drops de la semana"
    if not drops:  # sin novedades recientes: enseñamos lo último publicado
        drops = sorted((p for p in escaparate.get("todos", []) if p.get("publicado")),
                       key=lambda p: p["publicado"], reverse=True)[:12]
        titulo_drops = "Lo último en tienda"
    ofertas = escaparate["ofertas"][:8]

    # Portada: mejor una prenda (hoodie, camiseta...) que un accesorio
    candidatas = [p for p in drops + ofertas if p.get("imagen")]
    portada = next((p for p in candidatas if any(w in (p["nombre"] + " " + (p.get("categoria") or "")).lower()
                                                 for w in ("hoodie", "sudadera", "tee", "camiseta", "jacket"))),
                   candidatas[0] if candidatas else None)
    prox_concierto = conciertos[0] if conciertos else None
    prox_evento = eventos[0] if eventos else None
    mejor_oferta = ofertas[0] if ofertas else None

    titulares = []
    if prox_concierto:
        d, m, *_ = _fecha(prox_concierto.get("fecha"))
        titulares.append(f"{prox_concierto['titulo']} · {prox_concierto.get('lugar') or ''} · {d} {m}")
    for c in conciertos_nuevos[:4]:
        titulares.append(f"Nuevo anuncio: {c['titulo']}")
    for n in list(anuncios_nuevos)[:3] + list(noticias_nuevas)[:2]:
        titulares.append(n["titulo"])
    if mejor_oferta:
        titulares.append(f"-{mejor_oferta['descuento']:g}% en {mejor_oferta['nombre']}")
    if prox_evento:
        titulares.append(f"{prox_evento['nombre']} · {_rango(prox_evento.get('fecha_inicio'), prox_evento.get('fecha_fin'))}")
    titulares = titulares or ["Madrid no duerme"]
    ticker = "".join(f"<span>{e(t)}</span><i>✦</i>" for t in titulares) * 3

    indice = []
    if prox_concierto:
        d, m, sem, hora = _fecha(prox_concierto.get("fecha"))
        indice.append(("En directo", prox_concierto["titulo"], f"{sem} {d} {m} · {prox_concierto.get('lugar') or ''}", "#directo"))
    if mejor_oferta:
        indice.append(("Rebaja top", mejor_oferta["nombre"],
                       f"{_precio(mejor_oferta['precio'], mejor_oferta['moneda'])} (-{mejor_oferta['descuento']:g}%) · {mejor_oferta['tienda']}", "#rebajas"))
    if prox_evento:
        indice.append(("En la calle", prox_evento["nombre"],
                       f"{_rango(prox_evento.get('fecha_inicio'), prox_evento.get('fecha_fin'))} · {prox_evento.get('lugar') or ''}", "#calle"))
    indice_html = "".join(
        f'<li><a href="{h}"><span class="num">0{i}</span><span class="kicker">{e(k)}</span>'
        f'<b>{e(t)}</b><small>{e(s)}</small></a></li>' for i, (k, t, s, h) in enumerate(indice, 1))

    portada_html = ""
    if portada:
        portada_html = f"""
    <section class="cover">
      <a class="cover__img" href="{e(portada['url'])}" target="_blank" rel="noopener">
        <img src="{e(_img(portada['imagen'], 1200))}" alt="{e(portada['nombre'])}">
        <span class="cover__pie">{e(portada['tienda'])} — {e(portada['nombre'])} · {_precio(portada['precio'], portada['moneda'])}</span>
      </a>
      <div class="cover__texto">
        <p class="kicker">Edición {num} · Madrid</p>
        <h2>Lo que <em>se mueve</em> esta semana en la calle</h2>
        <ol class="indice">{indice_html}</ol>
      </div>
    </section>"""

    sec_drops = "".join(_tarjeta_producto(p) for p in drops) or "<p class='vacio'>Sin drops nuevos esta semana.</p>"
    sec_ofertas = "".join(_tarjeta_producto(p, i == 0) for i, p in enumerate(ofertas)) or \
        "<p class='vacio'>Ninguna rebaja en tus tiendas ahora mismo.</p>"
    sec_conc = "".join(_concierto(g, urls_c_nuevos) for g in _agrupar(conciertos)) or \
        "<p class='vacio'>Ningún artista de tu playlist tiene fecha en Madrid todavía.</p>"
    sec_ev = "".join(_evento(x, (x["nombre"], x.get("fecha_inicio")) in claves_ev_nuevos) for x in eventos) or \
        "<p class='vacio'>No hay eventos guardados.</p>"

    pagina = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Street — Edición {num}</title>
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="iconos/icono-180.png">
<link rel="icon" type="image/png" href="iconos/icono-192.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Street">
<meta name="apple-mobile-web-app-status-bar-style" content="black">
<meta name="theme-color" content="#111111">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Playfair+Display:ital,wght@1,500;1,700&family=Space+Grotesk:wght@400;500;700&family=Space+Mono&display=swap" rel="stylesheet">
<style>
:root{{--papel:#eeeae2;--tinta:#111;--gris:#6b665e;--acento:#ff4a1c;--linea:#111;
  --titular:'Anton',Impact,'Arial Narrow Bold',sans-serif;--serif:'Playfair Display',Georgia,serif;
  --texto:'Space Grotesk',system-ui,sans-serif;--mono:'Space Mono',ui-monospace,monospace}}
*{{box-sizing:border-box;margin:0;padding:0}}
html{{scroll-behavior:smooth}}
body{{background:var(--papel);color:var(--tinta);font-family:var(--texto);line-height:1.4;-webkit-font-smoothing:antialiased}}
body::before{{content:"";position:fixed;inset:0;pointer-events:none;z-index:50;opacity:.22;mix-blend-mode:multiply;
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='200' height='200'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='.5'/%3E%3C/svg%3E")}}
a{{color:inherit;text-decoration:none}}
img{{display:block;width:100%;height:100%;object-fit:cover;background:#d9d4ca}}
.envoltura{{max-width:1320px;margin:0 auto;padding:0 clamp(16px,3vw,40px)}}

.ticker{{background:var(--tinta);color:var(--papel);overflow:hidden;white-space:nowrap;font-family:var(--mono);
  font-size:12px;letter-spacing:.08em;text-transform:uppercase;padding:9px 0}}
.ticker__pista{{display:inline-block;animation:correr 60s linear infinite}}
.ticker span{{padding:0 18px}} .ticker i{{color:var(--acento);font-style:normal}}
@keyframes correr{{to{{transform:translateX(-33.33%)}}}}
@media (prefers-reduced-motion:reduce){{.ticker__pista{{animation:none}}}}

.cabecera{{border-bottom:3px solid var(--linea);padding:18px 0 10px}}
.cabecera__meta{{display:flex;justify-content:space-between;gap:12px;font-family:var(--mono);font-size:11px;
  text-transform:uppercase;letter-spacing:.1em;border-bottom:1px solid var(--linea);padding-bottom:10px}}
.logo{{position:relative;font-family:var(--titular);font-weight:400;font-size:clamp(78px,20vw,290px);line-height:.85;
  letter-spacing:-.01em;text-align:center;margin:16px 0 14px;text-transform:uppercase}}
.logo em{{position:absolute;right:2%;bottom:-.08em;transform:rotate(-6deg);font-family:var(--serif);font-style:italic;
  font-weight:500;font-size:.2em;color:var(--acento);letter-spacing:0;text-transform:none;white-space:nowrap;
  background:var(--papel);padding:0 .25em;line-height:1.2}}
.lema{{display:flex;justify-content:space-between;font-family:var(--mono);font-size:11px;text-transform:uppercase;letter-spacing:.1em}}

.cover{{display:grid;grid-template-columns:1.25fr 1fr;gap:clamp(20px,3vw,48px);padding:36px 0 56px;border-bottom:1px solid var(--linea)}}
.cover__img{{position:relative;aspect-ratio:4/5;overflow:hidden}}
.cover__img img{{transition:transform .8s ease}} .cover__img:hover img{{transform:scale(1.03)}}
.cover__pie{{position:absolute;left:0;bottom:0;background:var(--papel);font-family:var(--mono);font-size:11px;
  text-transform:uppercase;padding:8px 12px;letter-spacing:.06em}}
.cover__texto{{display:flex;flex-direction:column;justify-content:space-between;gap:28px}}
.kicker{{font-family:var(--mono);font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:var(--acento)}}
.cover h2{{font-family:var(--titular);font-weight:400;font-size:clamp(46px,6vw,92px);line-height:.92;text-transform:uppercase}}
.cover h2 em{{font-family:var(--serif);text-transform:none;font-weight:500;color:var(--acento)}}
.indice{{list-style:none;border-top:3px solid var(--linea)}}
.indice li{{border-bottom:1px solid var(--linea)}}
.indice a{{display:grid;grid-template-columns:44px 1fr;column-gap:12px;padding:14px 0;transition:padding .2s}}
.indice a:hover{{padding-left:8px}}
.indice .num{{grid-row:span 3;font-family:var(--titular);font-size:34px;line-height:1}}
.indice b{{font-size:18px;font-weight:700;line-height:1.15}} .indice small{{color:var(--gris);font-size:13px}}

.seccion{{padding:56px 0;border-bottom:1px solid var(--linea)}}
.seccion__cab{{display:flex;align-items:baseline;justify-content:space-between;gap:16px;border-top:3px solid var(--linea);
  padding-top:12px;margin-bottom:28px}}
.seccion__cab h2{{font-family:var(--titular);font-weight:400;font-size:clamp(44px,7vw,104px);line-height:.9;text-transform:uppercase}}
.seccion__cab h2 span{{font-family:var(--serif);font-style:italic;text-transform:none;color:var(--acento);font-size:.5em;margin-right:.3em}}
.seccion__cab p{{max-width:320px;font-size:14px;color:var(--gris);text-align:right}}

.rejilla{{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:28px 20px}}
.rejilla--ofertas{{grid-template-columns:repeat(4,1fr)}}
.prod figure{{position:relative;aspect-ratio:3/4;overflow:hidden;margin-bottom:10px}}
.prod img{{transition:transform .6s ease,filter .3s}} .prod:hover img{{transform:scale(1.05)}}
.prod--xl{{grid-column:span 2;grid-row:span 2}} .prod--xl figure{{aspect-ratio:auto;height:calc(100% - 92px);min-height:360px}}
.prod--xl h3{{font-size:22px}}
.etiqueta{{display:inline-block;font-family:var(--mono);font-size:10px;letter-spacing:.12em;text-transform:uppercase;
  border:1px solid var(--linea);padding:2px 6px;margin-bottom:6px}}
.prod h3{{font-size:15px;font-weight:500;line-height:1.2;margin-bottom:4px}}
.precio b{{font-weight:700}} .precio s{{color:var(--gris);margin-right:6px}}
.sticker{{position:absolute;top:12px;right:12px;width:62px;height:62px;border-radius:50%;background:var(--acento);color:#fff;
  display:grid;place-items:center;font-family:var(--titular);font-size:19px;transform:rotate(-12deg);box-shadow:2px 2px 0 var(--tinta)}}

.seccion--oscura{{background:var(--tinta);color:var(--papel);border:0;margin:0 calc(-1*clamp(16px,3vw,40px));
  padding-left:clamp(16px,3vw,40px);padding-right:clamp(16px,3vw,40px)}}
.seccion--oscura .seccion__cab{{border-color:var(--papel)}} .seccion--oscura .seccion__cab p{{color:#a8a298}}
.ticket{{display:grid;grid-template-columns:110px 1fr auto;align-items:center;gap:20px;padding:18px 0;
  border-bottom:1px dashed #555;transition:background .2s,padding .2s}}
.ticket:hover{{background:#1d1d1d;padding-left:12px;padding-right:12px}}
.ticket__fecha{{display:flex;flex-direction:column;line-height:1;border-right:1px solid #444;padding-right:16px}}
.ticket__fecha b{{font-family:var(--titular);font-weight:400;font-size:54px}}
.ticket__fecha span{{font-family:var(--titular);font-size:20px;color:var(--acento)}}
.ticket__fecha small{{font-family:var(--mono);font-size:10px;color:#a8a298;margin-top:6px}}
.ticket h3{{font-family:var(--titular);font-weight:400;font-size:clamp(24px,3vw,38px);text-transform:uppercase;line-height:1}}
.ticket p{{color:#c9c3b8;font-size:14px;margin-top:4px}} .ticket .nota{{color:var(--acento);font-family:var(--mono);font-size:11px}}
.ticket .fechas{{font-family:var(--mono);font-size:11px;color:#8f897f;text-transform:uppercase}}
.ticket__extra{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:flex-end}}
.flecha{{font-size:26px}}
.badge{{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.1em;padding:4px 8px;border-radius:99px}}
.badge--nuevo{{background:var(--acento);color:#fff}} .badge--agotado{{border:1px solid #777;color:#aaa}}

.eventos{{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:20px}}
.evento{{border:1px solid var(--linea);padding:22px;display:flex;flex-direction:column;gap:8px;background:#f6f3ed;
  transition:transform .2s,box-shadow .2s}}
.evento:hover{{transform:translate(-3px,-3px);box-shadow:6px 6px 0 var(--tinta)}}
.evento__fecha{{font-family:var(--titular);font-size:34px;line-height:1;color:var(--acento)}}
.evento h3{{font-family:var(--serif);font-style:italic;font-size:26px;line-height:1.05}}
.evento p{{font-size:14px}} .evento .lugar{{font-family:var(--mono);font-size:11px;color:var(--gris);margin-top:auto}}
.evento .badge{{align-self:flex-start}}
.consejo{{margin-top:28px;border-left:4px solid var(--acento);padding:12px 18px;font-size:14px;max-width:760px}}
.consejo a{{text-decoration:underline}}
.vacio{{font-family:var(--serif);font-style:italic;font-size:22px;color:var(--gris)}}
.subtitulo{{font-family:var(--serif);font-style:italic;font-weight:500;font-size:28px;margin:44px 0 12px}}
.noticias{{list-style:none;border-top:1px solid var(--linea)}}
.noticias li{{border-bottom:1px solid var(--linea)}}
.noticias a{{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 14px;padding:14px 0;transition:padding .2s}}
.noticias a:hover{{padding-left:8px}}
.noticias b{{font-weight:500;font-size:17px;line-height:1.25;flex:1 1 320px}}
.noticia__meta{{font-family:var(--mono);font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:var(--gris);flex:0 0 150px}}
.noticias--oscuro,.noticias--oscuro li{{border-color:#444}} .noticias--oscuro .noticia__meta{{color:#8f897f}}

.atrasada{{background:var(--acento);color:#fff;text-align:center;font-family:var(--mono);font-size:12px;
  text-transform:uppercase;letter-spacing:.08em;padding:8px 12px}}
.atrasada[hidden]{{display:none}}
.colofon{{padding:40px 0 60px;display:flex;justify-content:space-between;gap:20px;flex-wrap:wrap;font-family:var(--mono);
  font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--gris)}}
.colofon b{{font-family:var(--titular);font-size:40px;color:var(--tinta);font-weight:400;letter-spacing:0}}

@media (max-width:900px){{
  .cover{{grid-template-columns:1fr}} .rejilla--ofertas{{grid-template-columns:repeat(2,1fr)}}
  .seccion__cab{{flex-direction:column;align-items:flex-start}} .seccion__cab p{{text-align:left}}
  .ticket{{grid-template-columns:80px 1fr}} .ticket__extra{{grid-column:2;justify-content:flex-start}}
  .ticket__fecha b{{font-size:40px}} .lema span:nth-child(2){{display:none}}
}}
@media (max-width:520px){{ .rejilla{{grid-template-columns:repeat(2,1fr);gap:20px 12px}} .prod--xl{{grid-column:span 2;grid-row:auto}}
  .prod--xl figure{{height:auto;aspect-ratio:3/4;min-height:0}} }}
</style></head>
<body>
<div class="ticker" aria-label="Titulares"><div class="ticker__pista">{ticker}</div></div>
<p class="atrasada" id="atrasada" data-fecha="{hoy.isoformat()}" hidden>Esta edición es del {hoy.day} {MESES[hoy.month-1]}. La de hoy aún no se ha generado.</p>
<div class="envoltura">
  <header class="cabecera">
    <div class="cabecera__meta"><span>Edición nº {num}</span><span>{DIAS[hoy.weekday()]} {hoy.day} {MESES[hoy.month-1]} {hoy.year}</span><span>Madrid</span></div>
    <h1 class="logo">Street<em>revista de calle</em></h1>
    <div class="lema"><span>Drops · Rebajas · Directos · Pop-ups</span><span>{e(' / '.join(tiendas))}</span><span>Hecho por tu agente</span></div>
  </header>
  {portada_html}
  <section class="seccion" id="drops">
    <div class="seccion__cab"><h2><span>01</span>{e(titulo_drops)}</h2><p>Lo último que han subido tus tiendas. Toca una prenda para ir a la web.</p></div>
    <div class="rejilla">{sec_drops}</div>
  </section>
  <section class="seccion" id="rebajas">
    <div class="seccion__cab"><h2><span>02</span>Rebajas</h2><p>Prendas con precio tachado ahora mismo, ordenadas por descuento.</p></div>
    <div class="rejilla rejilla--ofertas">{sec_ofertas}</div>
  </section>
  <section class="seccion seccion--oscura" id="directo">
    <div class="seccion__cab"><h2><span>03</span>En directo</h2><p>Artistas de tu playlist con fecha en Madrid. Las entradas vuelan: los anuncios nuevos llevan etiqueta.</p></div>
    <div>{sec_conc}</div>
    {'<h3 class="subtitulo">Últimos anuncios en prensa</h3>' + _noticias(list(anuncios), list(anuncios_nuevos), True) if anuncios else ''}
  </section>
  <section class="seccion" id="calle">
    <div class="seccion__cab"><h2><span>04</span>En la calle</h2><p>Pop-ups, mercados y ferias de moda urbana en Madrid.</p></div>
    <div class="eventos">{sec_ev}</div>
    {'<h3 class="subtitulo">En las noticias</h3>' + _noticias(list(noticias), list(noticias_nuevas)) if noticias else ''}
    <p class="consejo">¿Has visto un pop-up en Instagram? Añádelo a <b>eventos_manual.yaml</b> y saldrá en la próxima edición.
      Para la agenda completa de pop-ups de Madrid: <a href="https://popupsmadrid.es/calendario-pop-up-madrid-2/" target="_blank" rel="noopener">popupsmadrid.es</a>.</p>
  </section>
  <footer class="colofon"><b>Street</b><span>{escaparate['total']} prendas vigiladas · {len(conciertos)} fechas · {len(eventos)} eventos</span>
    <span>Generado el {datetime.now():%d/%m/%Y %H:%M}</span></footer>
</div>
<script>
if ("serviceWorker" in navigator && location.protocol.startsWith("http")) navigator.serviceWorker.register("sw.js");
// Si la app muestra una edición de otro día, lo avisamos arriba
(function () {{
  var aviso = document.getElementById("atrasada"), d = new Date();
  var hoy = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  if (aviso.dataset.fecha < hoy) aviso.hidden = false;
}})();
</script>
</body></html>"""

    CARPETA.mkdir(exist_ok=True)
    ruta = CARPETA / f"revista-{hoy.isoformat()}.html"
    ruta.write_text(pagina, encoding="utf-8")
    (CARPETA / "revista.html").write_text(pagina, encoding="utf-8")
    (CARPETA / "index.html").write_text(pagina, encoding="utf-8")  # portada de la app web
    # Archivos de la app (icono, manifiesto, modo sin conexión)
    app = Path(__file__).parent / "app"
    shutil.copytree(app, CARPETA, dirs_exist_ok=True)
    return ruta
