# Especificación de Requisitos de Software (SRS)
## Proyecto: YouTube & Free Music USB Downloader App
### Cumplimiento del Estándar IEEE Std 830-1998

---

### **Ficha del Documento**
* **Nombre del Proyecto:** YouTube & Free Music USB Downloader Web App
* **Versión:** 1.0.0
* **Fecha:** 9 de diciembre de 2026
* **Estado:** Documento de Especificación Final
* **Autor:** Equipo de Desarrollo de Software
* **Destinatarios:** Desarrolladores VSCode, Usuarios Finales, Evaluadores del Sistema

---

## 1. Introducción

### 1.1 Propósito
El propósito de este documento de Especificación de Requisitos de Software (SRS) es definir de manera clara, rigurosa y verificable las funcionalidades, interfaces, restricciones y requisitos no funcionales para la aplicación web **YouTube & Free Music USB Downloader**. Este documento servirá como guía principal para la arquitectura, codificación, pruebas y despliegue del proyecto dentro del entorno de desarrollo **Visual Studio Code (VSCode)**.

### 1.2 Alcance del Sistema
El sistema es una **Single Page Application (SPA)** de carga instantánea desarrollada con HTML5, CSS3 y JavaScript moderno (ES6+), diseñada para ejecutarse directamente en cualquier navegador web sin necesidad de servidores pesados o instalaciones complejas.

La aplicación permite a cualquier persona:
1. Pegar enlaces individuales o playlists completas de YouTube.
2. Seleccionar la conversión de salida entre formato de audio **MP3** o formato de video **MP4**.
3. Buscar y preescuchar canciones de **bibliotecas libres de derechos de autor** (Royalty-Free Music Libraries) directamente desde la interfaz.
4. Procesar y empaquetar múltiples descargas en un único archivo comprimido **.ZIP**, facilitando su transferencia inmediata a una memoria **USB** o almacenamiento local.
5. Disfrutar de una interfaz visual altamente intuitiva, libre de distracciones y con tiempos de carga inmediatos.

### 1.3 Personal Involucrado
* **Usuario Final:** Persona sin conocimientos técnicos avanzados que desea bajar música/videos para escucharlos sin conexión desde una memoria USB.
* **Desarrollador / Mantenedor (VSCode):** Programador responsable del mantenimiento de los archivos `index.html`, `styles.css` y módulos de `js/`.
* **Diseñador UI/UX:** Responsable de garantizar que la curva de aprendizaje sea nula y la interfaz responda al instante.

### 1.4 Definiciones, Acrónimos y Abreviaturas
* **SRS:** *Software Requirements Specification* (Especificación de Requisitos de Software).
* **IEEE 830:** Estándar internacional para la redacción de requisitos de software.
* **SPA:** *Single Page Application* (Aplicación de Página Única), caracterizada por cargas inmediatas sin refresco de pantalla.
* **MP3:** Formato estándar de audio comprimido.
* **MP4:** Formato estándar de video digital.
* **ZIP:** Formato de almacenamiento de archivos comprimidos.
* **USB:** *Universal Serial Bus* (unidad de memoria portátil destino de los archivos).
* **DOM:** *Document Object Model* (Estructura de la página web manipulada por JavaScript).

### 1.5 Referencias
1. IEEE Std 830-1998: *IEEE Recommended Practice for Software Requirements Specifications*.
2. ISO/IEC/IEEE 29148:2018: *Systems and software engineering — Life cycle processes — Requirements engineering*.
3. MDN Web Docs: HTML5 File API, Blob API y Web Storage APIs.
4. JSZip Library Standard: Especificación de compresión del lado del cliente en JavaScript.

---

## 2. Descripción General

### 2.1 Perspectiva del Producto
La aplicación opera como un cliente web autónomo preparado para ejecutarse desde VSCode (utilizando extensiones como *Live Server* o abriendo directamente el archivo `index.html`). No requiere una infraestructura de backend costosa ni bases de datos para su uso básico. Interactúa de forma transparente con APIs de música y servicios de procesamiento, entregando los resultados de forma limpia en el navegador del usuario.

```
+-----------------------------------------------------------------------+
|                 Navegador Web (VSCode / Chrome / Firefox)             |
|                                                                       |
|  +--------------------+   +---------------------+   +--------------+  |
|  | Entradas YouTube   |   | Bibliotecas Libres  |   | Gestor ZIP   |  |
|  | Enlaces/Playlists  |   | Búsqueda de Audio   |   | Generador JS |  |
|  +---------+----------+   +----------+----------+   +-------+------+  |
|            |                         |                      |         |
|            +-------------------------+----------------------+         |
|                                      v                                |
|                        [ Empaquetador / Descarga ]                    |
+------------------------------------+----------------------------------+
                                     |
                                     v
                  +-----------------------------------+
                  | Memoria USB / Almacenamiento Local|
                  +-----------------------------------+
```

### 2.2 Funciones del Producto
El sistema ofrece las siguientes macro-funcionalidades:
1. **Gestión de Enlaces de YouTube:** Campo de texto interactivo con soporte para pegar URLs individuales o de listas de reproducción (*playlists*).
2. **Selector de Formato:** Opción sencilla mediante un clic para conmutar entre **MP4 (Video)** y **MP3 (Audio)**.
3. **Explorador de Música Libre:** Pestaña o sección dedicada para consultar bibliotecas públicas de audio libre de copyright por palabras clave o género.
4. **Cola de Descarga y Empaquetado ZIP:** Visualización interactiva de las canciones preparadas y generación en tiempo real de un archivo `.zip` de descarga unificada.
5. **Guía visual de Exportación a USB:** Indicadores visuales claros para copiar el archivo empaquetado a la unidad extraíble USB conectada.

### 2.3 Características de los Usuarios
* **Habilidades Técnicas:** Nivel básico/usuario común. No requiere experiencia en comandos ni configuración.
* **Frecuencia de Uso:** Ocasional a frecuente (ideal para recopilar listas de música para vehículos, reproductores portátiles o fiestas).

### 2.4 Restricciones
1. **Dependencia del Navegador:** El usuario debe contar con un navegador web moderno (Chrome, Edge, Firefox, Safari).
2. **Almacenamiento USB:** El usuario debe conectar la memoria USB físicamente al puerto de su ordenador y seleccionar dicha unidad al guardar o extraer el archivo ZIP.
3. **Carga Inmediata:** La aplicación no debe requerir recargas de página (*zero page reload*) para garantizar fluidez absoluta.

### 2.5 Suposiciones y Dependencias
* Se asume que el usuario tiene conexión a Internet para procesar enlaces de YouTube y consultar las bibliotecas libres.
* Se asume que el dispositivo cuenta con permisos suficientes para guardar archivos descritos mediante `Blob` o compresión ZIP en el sistema de archivos local.

---

## 3. Requisitos Específicos

### 3.1 Requisitos de Interfaz de Usuario (UI)
* **RF-UI-01 (Diseño Intuitivo):** La interfaz utilizará una distribución limpia basada en tarjetas (*cards*), sombras suaves y colores contrastantes para botones de acción principal.
* **RF-UI-02 (Respuesta Inmediata):** Transiciones suaves en CSS sin retardos perceptibles. La respuesta a eventos de clic debe ser inferior a 100ms.
* **RF-UI-03 (Modo Oscuro / Moderno):** Paleta de colores ajustada a estética moderna (Dark Slate / Neon Accents) compatible con lectura cómoda en cualquier pantalla.

### 3.2 Requisitos Funcionales (RF)

| ID | Requisito Funcional | Descripción | Prioridad |
|:---|:-------------------|:------------|:----------|
| **RF-01** | Ingesta de URLs YouTube | El sistema debe permitir al usuario pegar uno o varios enlaces de YouTube (videos o playlists) mediante una caja de texto o zona drag & drop. | Alta |
| **RF-02** | Validación de Enlace | El sistema debe validar automáticamente que el enlace coincida con el formato de URL estándar de YouTube (`youtube.com` o `youtu.be`). | Alta |
| **RF-03** | Selector MP3/MP4 | El usuario podrá seleccionar con un clic el formato de conversión deseado: MP3 (solo audio) o MP4 (video con audio). | Alta |
| **RF-04** | Buscador de Música Libre | El sistema incluirá una pestaña para buscar temas libres de derechos por término de búsqueda (ej. "Chill", "Rock", "Electronic", "Acoustic"). | Media |
| **RF-05** | Preescucha de Audio | El sistema permitirá reproducir un fragmento previo de las canciones de la biblioteca libre antes de añadirlas a la cola. | Media |
| **RF-06** | Cola de Descargas | El sistema debe mostrar una lista interactiva con los elementos seleccionados, permitiendo eliminar temas individuales. | Alta |
| **RF-07** | Generación de Archivo ZIP | El sistema empaquetará todas las canciones seleccionadas en un único archivo comprimido con nombre personalizable (ej. `Mis_Canciones_USB.zip`). | Alta |
| **RF-08** | Descarga Directa | El sistema iniciará la descarga en el navegador con un solo clic sobre el botón "Descargar para USB". | Alta |
| **RF-09** | Instrucción Visual USB | El sistema mostrará un banner informativo indicando al usuario cómo arrastrar o descomprimir la carpeta `.zip` dentro de su memoria USB. | Media |
| **RF-10** | Limpieza de Cola | Opción para vaciar la cola de canciones activas con un solo botón. | Baja |

---

### 3.3 Requisitos No Funcionales (RNF)

#### 3.3.1 Rendimiento (Performance)
* **RNF-01 (Carga Instantánea):** El peso total inicial de la aplicación (HTML, CSS y JS compilado) no superará los 1.5 MB, logrando un tiempo de carga inicial (*First Contentful Paint*) menor a 500ms.
* **RNF-02 (Procesamiento Lado Cliente):** La compresión ZIP se ejecutará en segundo plano usando Web Workers o eventos asíncronos (`async/await`), evitando congelar la interfaz del usuario.

#### 3.3.2 Usabilidad
* **RNF-03 (Simplicidad extrema):** Cualquier persona debe ser capaz de completar la tarea de añadir un enlace y obtener su paquete USB en menos de 3 clics.
* **RNF-04 (Feedback Visual):** Todo proceso de carga o empaquetado debe mostrar una barra de progreso o un spinner indicador de estado.

#### 3.3.3 Confiabilidad y Seguridad
* **RNF-05 (Manejo de Errores):** Si se introduce una URL no válida, el sistema debe mostrar una alerta clara y no romper la ejecución.
* **RNF-06 (Privacidad):** No se almacenarán datos personales ni cookies de rastreo en el navegador del usuario.

#### 3.3.4 Portabilidad y Mantenibilidad
* **RNF-07 (Compatibilidad Multiplataforma):** La aplicación debe funcionar sin modificaciones en Windows, macOS, Linux y dispositivos móviles.
* **RNF-08 (Compatibilidad VSCode):** El código debe ser 100% modular, formateado bajo estándares ES6+, permitiendo su edición directa en VSCode sin necesidad de compiladores complejos (Zero Build Tools Required).

---

## 4. Matriz de Trazabilidad y Aceptación

| Requisito | Criterio de Aceptación | Método de Verificación |
|:----------|:----------------------|:----------------------|
| **RF-01 / RF-02** | Al pegar `https://www.youtube.com/watch?v=xyz`, la app detecta el título y habilita la descarga. | Prueba funcional manual |
| **RF-03** | El botón de conmutación cambia de MP3 a MP4 visualmente y ajusta el tipo de salida. | Prueba UI |
| **RF-07 / RF-08** | El archivo `.zip` descargado contiene las pistas seleccionadas y se abre sin errores en Windows/Mac. | Prueba de integración de ZIP |
| **RNF-01** | La página abre al instante al hacer doble clic en `index.html` o con *Live Server*. | Medición de rendimiento (Lighthouse) |

---

*Fin del documento IEEE Std 830-1998.*
