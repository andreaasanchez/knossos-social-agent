# Knossos · Agentes de contenido para redes

Dos agentes que trabajan solos. Las personas solo aprueban.

```
            (día 20 de cada mes)                         (cada jueves)
🧭 Director editorial ──► línea editorial del mes ──► ✍️ Agente de contenido ──► posts de la semana siguiente
   prioridades del CEO        │                                                       │
                               ▼                                                       ▼
                     👤 Aprobar línea editorial                          👤 Aprobar y programar (post a post)
                     (se puede ajustar en el chat)                                    │
                                                                                      ▼
                                                                         📅 Zoho Social (empresa + CEO)
```

- **Director editorial** (`agent/editorial.py`): lee `config.yaml → editorial` (prioridades, campañas, qué evitar),
  la estrategia y lo ya publicado, y prepara el mes: resumen, campañas, foco semanal y calendario con brief por post.
  El CEO puede conversar con él en la app («este mes empujamos X», «mueve el 05 al viernes»).
- **Agente de contenido** (`agent/content.py` + `agent/pipeline.py`): solo escribe lo que está en una línea editorial
  aprobada: textos por red (incluida la versión del CEO) e imágenes.
- **Worker** (`worker.py`): lanza todo automáticamente y avisa por Zoho Cliq o email. También recuerda
  los posts sin aprobar que salen en menos de 48 h. **Si un post no se aprueba, no se publica.**
- **App** (`app.py`): pestaña «Línea editorial» (revisar, conversar, aprobar) y «Revisión» (editar texto o imagen,
  pedir cambios, descartar o **Aprobar y programar**, que lo deja programado en Zoho Social al momento).

## Editar a mano y dar contexto

- **Línea editorial → «Editar a mano»**: tabla editable (añadir, borrar o cambiar posts), resumen y foco de cada semana.
  Si cambias el brief de un post ya creado, se reescribe y vuelve a pedir aprobación; si solo cambias fecha u hora,
  se mueve sin reescribir.
- **Pestaña «Contexto»**: tres cajas de texto que leen los dos agentes: general (siempre), de un mes y de una semana.
  Si se contradicen, manda la más específica. Se guardan en `context/`.

## Probar en PyCharm

1. *File → Open* → esta carpeta. Crea un intérprete *Virtualenv* con Python 3.11 o superior.
2. PyCharm detecta `requirements.txt` y ofrece instalarlo. Después, en su terminal: `playwright install chromium`.
3. Copia `.env.example` a `.env` y rellénalo (para la demo no hace falta).
4. Arriba a la derecha tienes ya creadas las configuraciones de ejecución (carpeta `.run/`):
   `1 App demo (sin IA)`, `2 App real`, `3 Forzar linea editorial`, `4 Forzar contenido semanal`, `5 Worker automatico`.

## Búsqueda web

El director editorial busca novedades (Zoho, IA, transformación digital en España/Portugal) al planificar
y cita la fuente en el brief de cada post. Se configura en `config.yaml → editorial` (`web_search`, `max_searches`,
`blocked_domains`). **Requisito: un administrador debe activar la búsqueda web en la Claude Console**
(console.anthropic.com), y cada búsqueda tiene un coste pequeño aparte de los tokens.

## Puesta en marcha

```bash
cp .env.example .env        # claves de Anthropic y Zoho, avisos, contraseña
docker compose up -d --build   # app en :8501 + worker, siempre encendidos
```
Sin Docker: `pip install -r requirements.txt && playwright install chromium`, y dos procesos:
`streamlit run app.py` y `python worker.py` (o `python worker.py --once` en un cron cada 10 min).

Pruebas: `MOCK=1` (sin IA) y `ZOHO_DRY_RUN=1` (aprobar no envía nada a Zoho).
Forzar trabajos: `python worker.py --force editorial` · `python worker.py --force content`.

## Configuración (`config.yaml`)

- `editorial`: **lo que el CEO quiere empujar**. Se actualiza cuando cambian las prioridades.
- `automation`: día de la línea editorial, si requiere aprobación, día y hora de creación de contenido.
- `strategy`: rol, objetivo de leads, cliente ideal, reparto del embudo y `offers` (únicas ofertas permitidas).
- `brand`, `pillars`, `facts`, `ceo`, `cadence`, `channels`: marca, temas, cifras reales, voz del CEO, horas y redes.

## Avisos

- **Zoho Cliq**: crea un webhook entrante (canal o bot) y pon su URL en `CLIQ_WEBHOOK_URL`.
- **Email**: datos SMTP (Zoho Mail: `smtp.zoho.eu:465`) y destinatarios en `NOTIFY_TO`.
- `APP_URL`: dirección de la app, para que el aviso lleve el enlace.

## Credenciales de Zoho Social (EU)

1. https://api-console.zoho.eu → **Self Client** → código con `ZohoSocial.Publish.CREATE,ZohoSocial.Media.CREATE`
   (y los de lectura de *Get Portals* / *Get Brands* para sacar los IDs).
2. `curl -X POST https://accounts.zoho.eu/oauth/v2/token -d grant_type=authorization_code -d client_id=... -d client_secret=... -d code=...`
3. `portal_id` y `brand_id` con *Get Portals* / *Get Brands* (https://www.zoho.com/social/api/introduction.html).
4. En Zoho Social, todas las cuentas (página de LinkedIn, X, Facebook y el LinkedIn personal del CEO) en la misma marca.

## Datos

- `editorial/<AAAA-MM>.json`: línea editorial y conversación de cada mes.
- `weeks/<AAAA-Www>/`: posts, imágenes y estado de cada semana. Es el historial que evita repetir temas.
- `context/`: cajas de contexto (general, por mes y por semana).
- `backups/`: copia comprimida diaria de las carpetas anteriores (se guardan 30 días).
- Todo se guarda al instante en disco: cerrar la app o reiniciar el servidor no borra nada.
- En la pestaña «Historial» se ven todos los meses y semanas anteriores.
- Copia `backups/` fuera del servidor de vez en cuando (o sincronízala con WorkDrive/Drive).
- No uses servicios con disco temporal (p. ej. Streamlit Community Cloud): borran los datos al reiniciar.
