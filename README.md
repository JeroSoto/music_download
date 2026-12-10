# 🩸 Crimson Drop

> **De YouTube a tu USB, en un toque.**
> Pega un enlace (o busca una canción), elige tu memoria USB y pulsa **Descargar**. Crimson Drop baja el audio en MP3 o el video en MP4, lo etiqueta, le pone portada y lo deja listo para el auto, la tele o el reproductor.

Interfaz *glass* en negro, rojo y blanco, motor real de descargas (yt-dlp + ffmpeg) y detección de memorias USB en vivo. Pensada para abrirse al instante y no trabarse nunca, aunque la cola tenga cientos de canciones.

---

## ✨ Qué hace

| | |
|---|---|
| ⚡ **Pegar y listo** | Pega un enlace con <kbd>Ctrl</kbd>+<kbd>V</kbd> en cualquier parte, arrástralo a la ventana o escríbelo. Aparece en la cola al instante con su miniatura. |
| 🔎 **Buscador integrado** | Escribe un artista o canción y busca en YouTube sin salir de la app (con atajos: Reggaetón, Lofi, Rock en español…). |
| 📜 **Playlists y mixes** | Abre playlists completas (cientos de videos en ~2 s) y elige cuáles quieres. También mixes, Shorts, YouTube Music, SoundCloud y +1000 sitios. |
| 💾 **Directo a la USB** | Detecta tu memoria al conectarla, la elige como destino, muestra el espacio libre y te avisa si está en NTFS (muchos autos no lo leen). |
| 🎵 **MP3 perfecto para el auto** | 128–320 kbps, etiquetas ID3v2.3 + ID3v1, portada JPEG cuadrada, artista/título limpios ("Artista - Canción" sin "(Official Video)"). |
| 🎬 **MP4 compatible** | Prioriza H.264 + AAC (lo que leen autos, TVs y consolas) hasta 1080p. |
| 🔢 **Orden garantizado** | Numeración opcional "01 - …" que continúa donde quedó, y una carpeta por playlist. |
| 🚀 **Rápida** | Descargas en paralelo (1–6), todo se procesa en el disco local y se copia a la USB al final con su propio % (convertir sobre la USB es lentísimo). |
| 🛡️ **Nunca se queda pegada** | Cada descarga corre en su propio proceso: cancelar es instantáneo, si una deja de avanzar se reinicia sola y los cortes de red se reintentan. |
| 🔁 **Otra versión si el video ya no existe** | Si YouTube retiró el video (pasa mucho con pistas "- Topic" de playlists viejas), busca la misma canción en otro video, nunca un en vivo, cover ni remix. |
| 🪟 **Cualquier tamaño de ventana** | Se adapta desde 320 px hasta pantallas 4K y ventanas bajas de portátil; abre ajustada a tu pantalla y recuerda el tamaño que le diste. |
| ⏏️ **Expulsar seguro** | Expulsa la USB desde la app cuando termina. |
| 📦 **ZIP** | Empaqueta lo descargado en un .zip (sin recomprimir: se crea al instante). |

---

## 🚀 Uso rápido (Windows)

1. Instala **Python 3.10+** (marca *Add python.exe to PATH*) y **Node.js LTS** (YouTube lo exige para descargar).
2. Haz doble clic en **`Crimson Drop.bat`**.
   - La primera vez instala todo solo (1–2 min).
   - Después abre en ~1 segundo, en su propia ventana, sin consola.
   - Al cerrar la ventana, el motor se apaga solo (si quedan descargas, espera a que terminen).

---

## 🧑‍💻 Abrir y ejecutar en VS Code

1. `Archivo › Abrir carpeta…` → esta carpeta. Acepta las extensiones recomendadas (Python).
2. `Terminal › Ejecutar tarea…` → **Crimson Drop: instalar dependencias** (solo la primera vez).
3. Ejecuta con **Ejecutar › Iniciar depuración** (o <kbd>F5</kbd>; en portátiles suele ser <kbd>Fn</kbd>+<kbd>F5</kbd>) eligiendo *Crimson Drop*, o con **Terminal › Ejecutar tarea… › Crimson Drop: ejecutar**.
4. Tras cambiar código, detén la sesión (cuadrado rojo o <kbd>Shift</kbd>+<kbd>F5</kbd>) y vuelve a ejecutar para cargar los cambios.

O desde la terminal:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m crimson_drop
```

Opciones: `--no-window` (no abre ventana), `--port 8765`, `--auto-exit` (se cierra con la ventana), `--verbose`.

Pruebas: tarea **Crimson Drop: pruebas** o `python -m unittest discover -s tests -v`.

---

## 🗂️ Estructura

```text
├── Crimson Drop.bat            # Lanzador de doble clic (instala la 1.ª vez y abre la app)
├── requirements.txt            # yt-dlp[default] + imageio-ffmpeg (ffmpeg incluido)
├── crimson_drop/
│   ├── __main__.py             # Arranque, instancia única y ventana tipo app (Edge/Chrome --app)
│   ├── server.py               # Servidor HTTP local (stdlib): API JSON + eventos en vivo (SSE)
│   ├── jobs.py                 # Cola, vigilante anti-cuelgues, reintentos y cancelación inmediata
│   ├── worker.py               # Proceso trabajador: descarga UNA pista y reporta su avance
│   ├── procs.py                # Procesos hijos sin ventana, atados a un Job Object de Windows
│   ├── downloader.py           # yt-dlp + ffmpeg: formatos, etiquetas, portada, copia segura, otra versión
│   ├── dialogs.py              # Selector de carpetas nativo en su propio proceso
│   ├── engine.py               # Resolver enlaces, búsqueda con caché y errores en español
│   ├── naming.py               # Limpieza de títulos y nombres seguros para FAT32/autos
│   ├── drives.py               # Detección de USB en vivo, espacio libre y expulsión
│   ├── config.py               # Rutas, ffmpeg y runtime JS
│   └── static/                 # Interfaz: HTML + CSS + módulos JS (sin frameworks ni build)
│       ├── index.html
│       ├── css/app.css
│       └── js/ (main, api, store, queue, finder, dest, settings, util)
├── tests/                      # Pruebas: nombres, copia segura, vigilante, cancelación, ventana
├── docs/IEEE-830_Especificacion_Requisitos.md
└── .vscode/                    # Depuración (F5), tareas y ajustes del proyecto
```

---

## ⚙️ Cómo está optimizada

- **Arranque instantáneo:** la interfaz carga en milisegundos (~115 KB, sin fuentes ni librerías externas); yt-dlp se precarga en segundo plano (~0,5 s).
- **Feedback inmediato:** un video pegado aparece en la cola al instante con su miniatura; el título llega en ~200 ms (oEmbed) sin esperar la extracción completa de yt-dlp.
- **Interfaz que no se traba:** la cola usa render con claves y repintado agrupado por `requestAnimationFrame`; solo se toca el DOM que cambia. Las listas largas usan `content-visibility` con filas de alto fijo, así la barra de desplazamiento no salta.
- **Desplazamiento fluido siempre:** si Windows tiene apagado *Animar controles y elementos dentro de las ventanas* (pasa con "mejor rendimiento"), Edge mueve la página a saltos con la rueda del mouse. La app lo detecta, desliza cada clic de la rueda en ~0,3 s con la misma distancia de siempre y descarta los rebotes de ruedas gastadas. Se puede apagar en Ajustes › Rendimiento › *Desplazamiento suave*.
- **Desplazamiento sólido:** una sola barra por panel (en ventanas angostas, solo la de la página) para que la rueda del mouse nunca quede atrapada; la barra "Todo / Añadir" de la playlist queda fija arriba; nada se monta sobre las canciones y ninguna acción automática mueve la página.
- **Glass eficiente:** el fondo es estático (degradados), así el desenfoque de los paneles no se recalcula en cada fotograma; las animaciones solo usan `transform`/`opacity`.
- **Eventos en vivo (SSE):** sin sondeos; el progreso se limita a ~6 actualizaciones/s por pista y se envía en lotes.
- **Descarga inteligente:** procesamiento en disco local + traslado final a la USB, fragmentos concurrentes, reintentos automáticos y salto de archivos que ya existen.
- **A prueba de cuelgues:** cada pista se descarga en un proceso aparte (uno queda precargado de reserva, así arranca al instante). Un vigilante reinicia lo que deja de avanzar (hasta 3 intentos), cancelar termina el proceso con ffmpeg y node incluidos, y toda consulta a YouTube tiene tiempo límite. Si la ventana pierde la conexión (equipo suspendido), un latido cada 5 s la reconecta y resincroniza sola.
- **Copia segura a la USB:** se escribe como `.part` y solo al final se renombra, con espacio comprobado antes de empezar y `fsync` para que "Listo" signifique que los datos ya están en la memoria.

## 🔒 Seguridad

El servidor escucha solo en `127.0.0.1`, valida la cabecera `Host` (anti DNS-rebinding), exige una cabecera propia en cada POST (anti CSRF) y bloquea rutas fuera de `static/`. Los títulos de videos nunca se insertan como HTML.

## 🩹 Problemas comunes

| Síntoma | Solución |
|---|---|
| "Instala Node.js o Deno" | Instala Node.js LTS y reinicia la app. |
| Fallan descargas que antes funcionaban | Ajustes › **Actualizar motor** (YouTube cambia seguido) y reinicia. |
| "El video ya no está disponible en YouTube" | El video fue retirado. Con *Buscar otra versión* activado (por defecto) la app baja la misma canción desde otro video. |
| El auto no lee la USB | Debe estar en **FAT32** o **exFAT**; activa "Nombres sin tildes" para equipos antiguos. |
| Algo raro | Revisa `.cache/crimson-drop.log`. |

---

## ⚖️ Uso responsable

Descarga solo contenido propio, libre de derechos o cuyo uso personal esté permitido. Respeta los derechos de autor y los términos de servicio de cada plataforma.

La especificación formal de requisitos (IEEE Std 830-1998) está en [`docs/IEEE-830_Especificacion_Requisitos.md`](docs/IEEE-830_Especificacion_Requisitos.md).
