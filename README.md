# ASFALTO — tu agente de calle 🛍️🎤

Agente que vigila tus tiendas, tus artistas y la escena streetwear de Madrid, y lo junta todo en una revista: **reportes/revista.html**.

| Sección | De dónde sale | ¿Necesita Claude? |
|---|---|---|
| Drops y rebajas | Cold Culture y Satenier (JSON público de Shopify) | No |
| En directo | Artistas de `artistas.txt` (tu playlist de Spotify) cruzados con conciertos.club + `conciertos_manual.yaml` | No |
| En la calle | `eventos_manual.yaml` + búsqueda web con Claude | Solo la búsqueda web |
| Resumen de tendencias | Claude | Sí |

## Uso
```powershell
python cazador.py todo            # revisa todo y genera la revista
python cazador.py todo --sin-ia   # lo mismo pero sin Claude (funciona en el portátil de la uni)
python cazador.py conciertos      # solo conciertos
python cazador.py revista         # regenera la revista con lo guardado
```

## Instalación
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Para lo que usa Claude: `ant auth login`, o una `ANTHROPIC_API_KEY` en `.env` (copia `.env.example`).
Para recibir avisos en el móvil: crea un bot de Telegram con @BotFather y pon `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en `.env`.

> ⚠️ En el portátil de la uni, el control de aplicaciones bloquea una librería del SDK de Claude. Usa `--sin-ia` ahí, o ejecútalo completo en tu PC.

## Personalizar
- **Tiendas:** `config.yaml` (sirve cualquier URL de colección de Shopify).
- **Artistas:** `artistas.txt` (uno por línea). Si cambias la playlist, actualiza la lista.
- **Conciertos que no salen solos:** `conciertos_manual.yaml`.
- **Pop-ups vistos en Instagram:** `eventos_manual.yaml`.

## Límites
- **Instagram:** no se lee automáticamente. Hace falta iniciar sesión y sus normas prohíben la lectura automática. Los pop-ups que veas ahí, añádelos a mano.
- **Conciertos:** conciertos.club cubre la mayoría de salas de Madrid, pero no todas. Las fiestas populares y los festivales a veces no salen. Por eso existe `conciertos_manual.yaml`.
- **Respeto a las webs:** se consulta su `robots.txt`, hay pausas entre peticiones y basta con 1–2 revisiones al día.
