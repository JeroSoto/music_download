# Especificación de Requisitos de Software (SRS)
## Proyecto: Crimson Drop — descargador de YouTube a memoria USB
### Conforme al estándar IEEE Std 830-1998

---

### Ficha del documento
* **Nombre del proyecto:** Crimson Drop (antes "YouTube & Free Music USB Downloader")
* **Versión:** 2.1.3
* **Fecha:** 10 de diciembre de 2026
* **Estado:** Especificación vigente (reemplaza a la v1.0.0)
* **Destinatarios:** desarrolladores en VS Code, usuarios finales, evaluadores

### Historial de cambios
| Versión | Fecha | Cambio |
|:--|:--|:--|
| 1.0.0 | 09/12/2026 | Maqueta web estática: generaba archivos de ejemplo, no descargaba contenido real. |
| 2.0.0 | 10/12/2026 | Aplicación real: motor local yt-dlp + ffmpeg, descarga directa a USB, búsqueda integrada, interfaz *glass* negro/rojo/blanco. Se retira la "biblioteca libre" simulada (sustituida por la búsqueda real). |
| 2.1.0 | 10/12/2026 | Estabilidad: descargas en procesos aislados con vigilante anti-cuelgues, cancelación inmediata, reintentos automáticos, copia a la USB con progreso y escritura atómica, otra versión si el video fue retirado, tiempos límite en toda consulta, reconexión automática de la interfaz y ventana adaptable a cualquier tamaño. |
| 2.1.1 | 10/12/2026 | Desplazamiento sólido: sin listas que atrapen la rueda del mouse, filas de alto fijo (la barra ya no salta), botón Descargar fijo al bajar por la cola, cada vista recuerda su posición y el aviso de arrastrar enlaces ya no puede quedarse pegado. |
| 2.1.2 | 10/12/2026 | En ventanas angostas, el pie de la cola ya no se monta sobre "Tu drop" y las canciones al desplazarse (vuelve a su lugar, sin quedar fijo). |
| 2.1.3 | 10/12/2026 | Desplazamiento fluido: la rueda del mouse desliza la página en vez de saltar aunque Windows tenga apagadas las animaciones, se filtran los rebotes de ruedas gastadas (tirones hacia atrás) y, con "reducir movimiento", las barras de progreso siguen animadas. Nuevo ajuste "Desplazamiento suave". |

---

## 1. Introducción

### 1.1 Propósito
Definir de forma verificable las funciones, interfaces, restricciones y requisitos no funcionales de **Crimson Drop**, una aplicación de escritorio local que descarga audio (MP3) o video (MP4) desde YouTube y otros sitios y los guarda directamente en una memoria USB, listos para autoestéreos, televisores y reproductores.

### 1.2 Alcance
Crimson Drop se compone de:
1. Un **servidor local** en Python (solo librería estándar) que expone una API JSON y un canal de eventos en vivo (SSE) en `127.0.0.1`.
2. Un **motor de descargas** basado en yt-dlp y ffmpeg.
3. Una **interfaz web** (HTML, CSS y módulos JavaScript sin frameworks) que se abre en una ventana dedicada tipo aplicación.

Permite: pegar enlaces (videos, playlists, mixes, Shorts), buscar en YouTube, elegir formato y calidad, detectar memorias USB en vivo, descargar en paralelo, cancelar/reintentar, abrir la carpeta, exportar ZIP y expulsar la USB de forma segura.

### 1.3 Definiciones y abreviaturas
* **SRS:** *Software Requirements Specification*.
* **SSE:** *Server-Sent Events*, canal HTTP unidireccional servidor → navegador.
* **yt-dlp:** herramienta de código abierto para extraer y descargar medios.
* **ffmpeg:** herramienta de conversión de audio/video.
* **ID3:** formato de etiquetas de los archivos MP3 (título, artista, portada).
* **FAT32 / exFAT / NTFS:** sistemas de archivos de memorias USB.
* **Runtime JS:** Node.js o Deno; YouTube lo exige para resolver sus desafíos de firma.

### 1.4 Referencias
1. IEEE Std 830-1998, *Recommended Practice for Software Requirements Specifications*.
2. ISO/IEC/IEEE 29148:2018, *Requirements engineering*.
3. Documentación de yt-dlp y ffmpeg.
4. WHATWG HTML Living Standard — Server-Sent Events.

### 1.5 Visión general
La sección 2 describe el producto y su contexto; la 3 enumera los requisitos específicos; la 4 la matriz de verificación.

---

## 2. Descripción general

### 2.1 Perspectiva del producto
```
┌──────────────── Ventana Crimson Drop (Edge/Chrome --app) ────────────────┐
│  Omnibox (enlace/búsqueda) · Playlists · Resultados · Destino · Cola     │
└───────────────┬──────────────────────────────────────▲───────────────────┘
       fetch (JSON, cabecera X-Crimson)          SSE (progreso, USB, motor)
                ▼                                      │
┌──────────────────────── Servidor local 127.0.0.1:8765 ──────────────────┐
│  server.py ─ jobs.py (cola, concurrencia) ─ drives.py (USB en vivo)      │
│        │                                                                 │
│  engine.py (resolver/buscar) ── downloader.py (yt-dlp + ffmpeg)          │
└────────┬──────────────────────────────────────┬──────────────────────────┘
         ▼                                      ▼
   Internet (YouTube, etc.)        Disco local (.cache/tmp) ──► Memoria USB
```

### 2.2 Funciones del producto
1. Ingesta de enlaces por pegado global, arrastre o escritura; resolución inmediata.
2. Búsqueda en YouTube con atajos de género.
3. Selector de playlist con casillas para elegir pistas.
4. Selección de formato (MP3/MP4) y calidad, global y por pista.
5. Detección de memorias USB, espacio libre y sistema de archivos.
6. Cola de descargas en paralelo con progreso, cancelación y reintento.
7. Post-proceso para autos: etiquetas, portada, nombres limpios, numeración.
8. Exportación ZIP, apertura de carpeta y expulsión segura.

### 2.3 Características de los usuarios
Usuarios sin conocimientos técnicos que preparan música para el auto, fiestas o reproductores; y desarrolladores que mantienen el proyecto en VS Code.

### 2.4 Restricciones
1. Requiere Python ≥ 3.10 y un runtime JS (Node.js o Deno) en el equipo.
2. Requiere conexión a Internet para resolver y descargar.
3. La expulsión segura de USB está implementada para Windows.
4. El servidor solo acepta conexiones desde el propio equipo.

### 2.5 Suposiciones y dependencias
* yt-dlp puede requerir actualizaciones cuando YouTube cambia; la app ofrece "Actualizar motor".
* ffmpeg se obtiene del paquete `imageio-ffmpeg` si no existe en el sistema.

---

## 3. Requisitos específicos

### 3.1 Interfaces externas
* **IU-01 (Estética):** tema oscuro *glass* con paleta negro/rojo/blanco, tipografía del sistema e iconos SVG propios (sin dependencias externas).
* **IU-02 (Ventana):** la app se abre en una ventana dedicada sin barra de direcciones cuando hay Edge/Chrome; si no, en el navegador predeterminado.
* **IU-03 (Adaptable):** distribución de dos columnas en escritorio y apilada en pantallas < 1100 px.
* **IS-01 (Software):** API HTTP JSON en `/api/*` y canal SSE en `/api/events`.
* **IH-01 (Hardware):** unidades extraíbles y discos USB externos (bus USB) en Windows; puntos de montaje en macOS/Linux.

### 3.2 Requisitos funcionales

| ID | Requisito | Descripción | Prioridad |
|:--|:--|:--|:--|
| **RF-01** | Ingesta de enlaces | Aceptar uno o varios enlaces pegados (Ctrl+V global), arrastrados o escritos. | Alta |
| **RF-02** | Respuesta inmediata | Un video de YouTube debe aparecer en la cola con miniatura sin esperar al servidor; el título se completa después. | Alta |
| **RF-03** | Playlists y mixes | Abrir listas completas (hasta 500 pistas) con selección individual o total. | Alta |
| **RF-04** | Búsqueda | Buscar en YouTube por texto, excluyendo directos no descargables. | Alta |
| **RF-05** | Formato y calidad | MP3 (128/192/256/320 kbps) o MP4 (360p–1080p, H.264 + AAC), configurable por pista. | Alta |
| **RF-06** | Destino USB | Detectar USB al conectarlas, seleccionarlas automáticamente y mostrar espacio libre y sistema de archivos (aviso si NTFS). | Alta |
| **RF-07** | Otros destinos | Permitir "Esta PC" (carpeta Música) o una carpeta elegida con el selector nativo, y una subcarpeta configurable. | Media |
| **RF-08** | Descarga en paralelo | Ejecutar entre 1 y 6 descargas simultáneas, configurable en vivo. | Alta |
| **RF-09** | Progreso en vivo | Mostrar porcentaje, velocidad, tiempo restante y etapa (analizando, convirtiendo, portada, guardando). | Alta |
| **RF-10** | Cancelar y reintentar | Cancelar sin dejar archivos parciales; reintentar pistas fallidas o canceladas. | Alta |
| **RF-11** | Etiquetado | Escribir título, artista, álbum, n.º de pista (ID3v2.3 + ID3v1) y portada JPEG cuadrada en MP3. | Alta |
| **RF-12** | Nombres limpios | Quitar ruido ("Official Video", emojis, hashtags), generar "Artista - Canción", evitar caracteres inválidos y nombres reservados; opción sin tildes. | Media |
| **RF-13** | Numeración | Prefijo "NN - " opcional que continúa la numeración existente en la carpeta. | Media |
| **RF-14** | Duplicados | No duplicar pistas en la cola ni volver a descargar archivos ya presentes en el destino. | Media |
| **RF-15** | ZIP | Empaquetar los archivos terminados en un ZIP descargable. | Baja |
| **RF-16** | Expulsión segura | Expulsar la USB desde la app cuando no haya descargas activas (Windows). | Media |
| **RF-17** | Persistencia | Conservar ajustes y cola entre sesiones. | Media |
| **RF-18** | Actualizar motor | Actualizar yt-dlp desde Ajustes. | Media |
| **RF-19** | Otra versión | Si el video fue retirado o está bloqueado, buscar la misma canción en otro video (YouTube Music primero) sin aceptar en vivo, covers ni remixes que la original no fuera; desactivable. | Alta |
| **RF-20** | Copia a la USB con progreso | Mostrar % y velocidad al copiar al destino, comprobar espacio antes de empezar y no dejar nunca un archivo a medias (`.part` + renombrado final). | Alta |
| **RF-21** | Ventana adaptable | La interfaz debe funcionar de 320 px a 4K y en ventanas bajas; la ventana abre ajustada a la pantalla y recuerda tamaño y posición. | Alta |

### 3.3 Requisitos no funcionales

#### 3.3.1 Rendimiento
* **RNF-01:** la interfaz debe responder en < 50 ms en local y pesar < 200 KB sin recursos externos (medido: ~115 KB).
* **RNF-02:** el motor debe quedar listo en < 2 s tras el arranque (medido: ~0,5 s).
* **RNF-03:** la resolución de un video individual de YouTube debe tardar < 1 s (oEmbed; medido: ~0,3 s).
* **RNF-04:** la interfaz no debe bloquearse con colas de 500+ pistas: render con claves, repintado por `requestAnimationFrame` y `content-visibility`.
* **RNF-05:** la conversión se realiza en disco local y el resultado se mueve a la USB al final.

#### 3.3.1-b Confiabilidad (la app no puede quedarse pegada)
* **RNF-16:** cada descarga corre en un proceso propio; cancelar debe terminarlo (con ffmpeg/node) en < 1 s (medido: ~0,06 s).
* **RNF-17:** un vigilante reinicia una descarga sin avance (90 s descargando, 150 s analizando, 120 s copiando; procesado proporcional a la duración), hasta 3 intentos; los fallos de red se reintentan solos.
* **RNF-18:** toda consulta a YouTube tiene tiempo límite (búsqueda 30 s, enlace/playlist 45 s) y toda petición de la interfaz también.
* **RNF-19:** la interfaz detecta un canal de eventos muerto (latido cada 5 s) y se reconecta y resincroniza sola.
* **RNF-20:** si la app se cierra de golpe, no quedan procesos huérfanos (Job Object de Windows).
* **RNF-21:** el desplazamiento nunca queda atrapado: con la rueda del mouse sobre cualquier lista, la página sigue moviéndose al llegar a su borde, y el alto de las listas no cambia al recorrerlas, y ningún elemento queda encima de las canciones en ninguna posición.
* **RNF-22:** el desplazamiento con la rueda del mouse es fluido aunque el sistema tenga las animaciones apagadas: cada clic de la rueda se desliza en varios cuadros (nunca salta de una vez), recorre la misma distancia que el navegador, un clic suelto en sentido contrario dentro de un giro no mueve la página hacia atrás, y el touchpad, Ctrl+rueda y Mayús+rueda conservan su comportamiento normal.

#### 3.3.2 Usabilidad
* **RNF-06:** añadir un enlace y descargarlo debe requerir como máximo 2 acciones (pegar + Descargar), o 1 con "Auto".
* **RNF-07:** todo error debe mostrarse en español comprensible, con acción de reintento cuando aplique.
* **RNF-08:** accesibilidad: foco visible, roles ARIA, navegación por teclado y respeto de `prefers-reduced-motion`.

#### 3.3.3 Seguridad y privacidad
* **RNF-09:** el servidor escucha solo en `127.0.0.1`, valida `Host` y exige la cabecera `X-Crimson` en todo POST.
* **RNF-10:** los archivos estáticos no pueden servirse fuera de `crimson_drop/static`.
* **RNF-11:** ningún dato externo (títulos, canales) se inserta como HTML.
* **RNF-12:** no se envían datos del usuario a terceros; sin analíticas ni rastreo.

#### 3.3.4 Mantenibilidad y portabilidad
* **RNF-13:** sin frameworks ni paso de compilación; módulos Python y ES separados por responsabilidad.
* **RNF-14:** proyecto listo para VS Code: depuración con F5, tareas de instalación/ejecución/pruebas y pruebas unitarias.
* **RNF-15:** funciona en Windows (objetivo principal), macOS y Linux.

---

## 4. Matriz de verificación

| Requisito | Criterio de aceptación | Verificación |
|:--|:--|:--|
| RF-01, RF-02 | Al pegar `https://youtu.be/<id>`, la tarjeta aparece al instante y el título llega en < 1 s. | Prueba manual de IU |
| RF-03 | Una playlist de 182 videos se abre en < 3 s y permite elegir pistas. | Prueba manual de IU |
| RF-05, RF-11 | El MP3 resultante es ID3v2.3, 192 kbps, con portada 600×600; el MP4 es H.264 + AAC. | Inspección con ffmpeg/mutagen |
| RF-10 | Tras cancelar no quedan archivos parciales ni temporales. | Prueba manual + revisión de carpetas |
| RF-12, RF-13 | Casos de `tests/test_naming.py`. | Pruebas unitarias |
| RNF-09, RNF-10 | POST sin cabecera → 403; Host ajeno → 403; `../` → 404. | Pruebas con `curl` |
| RF-19 | Un video retirado ("Video unavailable") termina como "✓ Listo · otra versión" con la canción correcta. | Prueba real + `tests/test_transfer.py` |
| RF-20 | Copia entre discos con progreso, sin `.part` sobrante si falla; error claro sin espacio. | `tests/test_transfer.py` |
| RF-21 | Sin desbordes de 320×600 a 2560×1300; botón Descargar siempre visible o alcanzable. | Prueba de IU en varios tamaños |
| RNF-16, RNF-17, RNF-20 | Cancelar mata también a los nietos; una descarga colgada se reinicia y luego falla con mensaje claro. | `tests/test_reliability.py` |
| RNF-21 | Con 300+ pistas: la rueda sobre la cola mueve la página en ventana angosta; `scrollHeight` constante al recorrer la cola; añadir 182 pistas sin tareas largas. | Prueba de IU con rueda real y medición de cuadros |
| RNF-22 | Con animaciones de Windows apagadas: un clic de rueda mueve 100 px repartidos en 15+ cuadros sin cuadros lentos; repetir una secuencia real de 175 eventos con rebotes da tantos cambios de sentido como giros reales. | Prueba de IU con rueda real y medición de cuadros |

---

*Fin del documento — IEEE Std 830-1998.*
