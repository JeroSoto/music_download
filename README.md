# 🎵 YouTube & Free Music USB Downloader - VSCode Project

Una aplicación web moderna, ultra rápida e intuitiva diseñada para convertir, buscar y descargar canciones o playlists de YouTube y bibliotecas de música libre, empaquetándolas en un archivo **.ZIP** de descarga directa para cargarlas fácilmente en cualquier memoria **USB**.

---

## 🌟 Características Principales

* ⚡ **Carga Inmediata y Ultra Ligera:** Construida con HTML5, CSS3 y JavaScript puro (Vanilla ES6+). Sin frameworks pesados ni dependencias complejas.
* 🔗 **Procesamiento de Enlaces de YouTube:** Pega enlaces individuales o playlists completas de YouTube de forma sencilla.
* 🎵 **Selector de Formato Flexible:** Elige entre descargar audio en **MP3** o video en **MP4** con un solo clic.
* 🎧 **Buscador de Música Libre Integrado:** Explora y escucha canciones de bibliotecas libres de derechos de autor (*Royalty-Free*) clasificadas por género o palabra clave.
* 📦 **Empaquetador a Archivo .ZIP:** Descarga todas tus canciones seleccionadas juntas en un solo archivo comprimido listo para descomprimir o guardar en tu memoria USB.
* 💾 **Optimizado para Memorias USB:** Diseñado específicamente para que cualquier persona pueda preparar su música para autos, reproductores portátiles o eventos sin complicaciones.
* 📑 **Documentado bajo Estándar IEEE-830:** Incluye la especificación técnica formal en el archivo `IEEE-830_Especificacion_Requisitos.md`.

---

## 📁 Estructura del Proyecto en VSCode

Al abrir este proyecto en Visual Studio Code, encontrarás la siguiente organización modular de archivos:

```text
youtube-usb-downloader/
│
├── index.html                           # Interfaz principal SPA (Carga Instantánea)
├── README.md                            # Guía completa de uso y configuración para VSCode
├── IEEE-830_Especificacion_Requisitos.md # Documento técnico formal de Requisitos (IEEE-830)
│
├── css/
│   └── styles.css                       # Estilos modernos con variables CSS, animaciones y diseño adaptable
│
└── js/
    ├── app.js                           # Controlador principal de la UI e interacciones
    ├── youtube.js                       # Módulo de ingesta y procesamiento de enlaces YouTube
    ├── free-music.js                    # Módulo de exploración y reproducción de música libre
    └── zip-exporter.js                  # Empaquetador de archivos ZIP para exportación a USB
```

---

## 🚀 Cómo Abrir y Ejecutar el Proyecto en VSCode

### Opción 1: Con la extensión Live Server (Recomendado)
1. Abre **Visual Studio Code**.
2. Ve a `Archivo > Abrir carpeta...` y selecciona la carpeta del proyecto (`youtube-usb-downloader`).
3. Instala la extensión **Live Server** (creada por *Ritwick Dey*) desde el panel de extensiones de VSCode (`Ctrl+Shift+X` o `Cmd+Shift+X`).
4. Haz clic derecho sobre el archivo `index.html` en el explorador de archivos y selecciona **"Open with Live Server"**.
5. Tu navegador predeterminado se abrirá automáticamente cargando la aplicación al instante.

### Opción 2: Apertura Directa en el Navegador
1. Navega en el explorador de tu sistema hasta la carpeta del proyecto.
2. Haz doble clic en el archivo `index.html` (se abrirá directamente en Chrome, Edge, Firefox o Safari).

---

## 📖 Guía de Uso Paso a Paso

### 1. Subir Enlaces o Playlists de YouTube
* Pega el enlace de un video o de una lista de reproducción en el campo principal.
* Haz clic en **"Procesar Enlace"** o presiona `Enter`.
* El sistema validará el enlace y agregará los elementos a la **Cola de Descarga**.

### 2. Buscar Canciones Libres de Derechos
* Haz clic en la pestaña **"Biblioteca Libre"**.
* Introduce un género (ej. *Chill*, *Rock*, *Electronic*, *Acoustic*) o palabra clave.
* Presiona el botón de **reproducción/preescucha** para escuchar la pista.
* Haz clic en **"Añadir a mi USB"** para incluirla en tu paquete.

### 3. Seleccionar Formato y Descargar Paquete ZIP
* En el panel derecho de la interfaz, selecciona tu formato preferido: **MP3 (Solo Audio)** o **MP4 (Video Completo)**.
* Haz clic en el botón principal **"📦 Crear Archivo .ZIP para USB"**.
* El navegador generará y descargará el archivo comprimido (ejemplo: `Mis_Canciones_USB.zip`).

### 4. Transferir a tu Memoria USB
1. Conecta tu memoria USB a tu computadora.
2. Abre la carpeta de descargas de tu navegador y localiza el archivo `.zip`.
3. Arrastra o copia el archivo `.zip` (o extrae sus canciones) directamente a la unidad de tu memoria USB.
4. ¡Listo! Ya tienes tu música lista para reproducir en cualquier equipo.

---

## 🛠️ Tecnologías Utilizadas

* **HTML5 Semantic Markup:** Carga ultrarrápida y estructura accesible.
* **CSS3 Flexbox & Grid:** Diseño responsive moderno en modo oscuro con soporte para pantallas táctiles y de escritorio.
* **JavaScript ES6+ (Vanilla):** Lógica modular sin bundlers ni frameworks pesados.
* **JSZip Library Standard:** Generación dinámica y compresión de archivos ZIP en el lado del cliente.
* **Font Awesome & Google Fonts (Inter):** Iconografía clara y tipografía limpia.

---

## 📄 Licencia y Documentación Técnica
* Para ver la especificación formal de requisitos de software (SRS) redactada según el estándar **IEEE Std 830-1998**, consulta el archivo `IEEE-830_Especificacion_Requisitos.md` dentro de esta misma carpeta.
