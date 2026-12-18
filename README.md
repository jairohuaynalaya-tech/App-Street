# Street — tu agente de calle 🛍️🎤

App web (instalable en el iPhone) que GitHub actualiza **cada mañana a las 08:07** (Madrid), con un repaso de respaldo a mediodía. **Coste: 0 €.**

| Sección | Fuentes (todas gratuitas) |
|---|---|
| Drops y rebajas | Catálogo de Cold Culture y Satenier (JSON público de Shopify) |
| En directo | conciertos.club + agenda de Madrid de La Ganzúa, cruzadas con `artistas.txt` (tu playlist), + `conciertos_manual.yaml` |
| Últimos anuncios en prensa | Noticias de La Ganzúa y Bing Noticias. Cada día busca, además, un grupo distinto de tus artistas (en ~10 días los repasa todos) |
| En la calle | `eventos_manual.yaml` + noticias de pop-ups y mercados de Madrid (Bing Noticias, Neo2, Hypebeast, Esquire) |

Todo lo nuevo lleva la etiqueta **Nuevo** en la app y, si configuras Telegram, te llega un mensaje.

## Uso local
```powershell
python cazador.py todo --sin-ia   # lo mismo que hace GitHub cada mañana
python cazador.py revista         # regenera la revista con lo guardado
```

## Opcional
- **Telegram:** secrets `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en GitHub.
- **Claude (de pago):** si añades el secret `ANTHROPIC_API_KEY`, se suma una búsqueda web con IA. No hace falta para que funcione.

## Personalizar
- Tiendas: `config.yaml` · Artistas: `artistas.txt` · Conciertos a mano: `conciertos_manual.yaml` · Pop-ups a mano: `eventos_manual.yaml`.
- Si editas en tu PC, haz antes `git pull`, porque el robot guarda el historial cada día.

## Límites
- **Instagram:** no se lee automáticamente, porque pide iniciar sesión y sus normas lo prohíben.
- **Cobertura:** las noticias se filtran por palabras clave, así que puede colarse alguna irrelevante o escaparse algún anuncio muy pequeño.
- **Respeto a las webs:** se consulta su `robots.txt` y hay pausas entre peticiones. Las webs que no lo permiten (Google News, Time Out…) no se usan.
