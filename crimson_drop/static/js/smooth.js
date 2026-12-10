// Desplazamiento suave y estable con la rueda del mouse.
//
// 1) Si en Windows está desactivado "Animar controles y elementos dentro de las ventanas" (pasa al
//    elegir "mejor rendimiento"), Edge y Chrome dejan de animar el desplazamiento: cada clic de la
//    rueda teletransporta la página ~100 px de golpe. En ese caso la animación se hace aquí,
//    siguiendo a la rueda sin retraso: el primer cuadro ya se mueve y en ~130 ms llega al 90 %.
//    El primer clic de la rueda se deja al navegador y se mide: así cada clic recorre exactamente
//    lo mismo que siempre (Windows deja elegir cuántas líneas por clic), solo que deslizándose.
// 2) Muchas ruedas (sobre todo con uso) mandan clics falsos en sentido contrario en medio de un
//    giro: abajo, abajo, ARRIBA, abajo… y la página da un tirón hacia atrás. Un cambio de sentido
//    en pleno giro se retiene 40 ms: si el siguiente clic lo confirma, se aplica; si la rueda sigue
//    en el sentido de antes, o era un clic suelto pegado al final del giro, era un rebote y se descarta.
// 3) Si la página cambia de alto a mitad del deslizamiento (carga una imagen o una fila más arriba),
//    el deslizamiento se adapta en vez de cortarse.
// Si el navegador ya desplaza suave, no se toca nada. El touchpad (pasos pequeños) siempre es nativo.

import { state } from './store.js';

const TAU = 55;        // ms: constante de tiempo de la curva de frenado
const MIN_STEP = 40;   // pasos menores vienen del touchpad o de ruedas de alta resolución: ya son suaves
const LINE = 40;       // px por línea cuando el navegador informa en líneas
const BURST = 400;     // ms: clics más separados que esto son otro gesto
const CONFIRM = 40;    // ms: espera para ver si un cambio de sentido se confirma o era un rebote
const GLITCH = 120;    // ms: un clic al revés tan pegado al giro, y sin otro detrás, es un rebote

let mode = 'detect';   // 'detect' | 'js' | 'native'
let ratio = 0;         // px que el navegador mueve por cada unidad de deltaY (0 = aún sin medir)
let measuring = null;  // medición en curso del primer clic
const anims = new Map(); // elemento desplazable -> animación en curso
let lastDir = 0;
let lastAt = -Infinity;
let held = null;       // cambio de sentido en espera de confirmación

export function initSmoothScroll() {
  try {
    mode = localStorage.getItem('cd.wheel') || mode;
    ratio = Number(localStorage.getItem('cd.wheelRatio')) || 0;
  } catch { /* sin almacenamiento */ }
  // En Chromium para Windows, "reducir movimiento" sale del mismo ajuste que apaga el
  // desplazamiento suave: si está activo, se sabe de entrada que hace falta.
  if (mode === 'detect' && matchMedia('(prefers-reduced-motion: reduce)').matches) mode = 'js';
  window.addEventListener('wheel', onWheel, { passive: false });
  // Arrastrar la barra, tocar o usar el teclado: manda el usuario, la animación se detiene.
  window.addEventListener('pointerdown', stopAll, true);
  window.addEventListener('keydown', stopAll, true);
}

function onWheel(event) {
  if (event.defaultPrevented || event.ctrlKey || event.shiftKey || mode === 'native'
    || state.settings.smoothScroll === false) return;
  const dy = event.deltaMode === 1 ? event.deltaY * LINE
    : event.deltaMode === 2 ? event.deltaY * innerHeight
      : event.deltaY;
  if (Math.abs(dy) < MIN_STEP || Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
    if (anims.size) stopAll(); // touchpad: desplazamiento nativo, sin pelear con una animación
    return;
  }

  if (measuring) { measuring.tainted = true; return; } // mientras se mide, todo nativo
  if (mode === 'detect' || !ratio) {
    const root = document.scrollingElement;
    if (!anims.size && scrollTarget(event.target, dy) === root && room(root, dy) > 600) {
      measure(root, dy);
      return;
    }
    if (mode === 'detect') return;
  }

  const px = dy * (ratio || 1);
  const now = performance.now();
  const dir = Math.sign(px);
  if (held) {
    clearTimeout(held.timer);
    const h = held;
    held = null;
    if (dir === h.dir) apply(h.target, h.px); // el cambio de sentido era real
    // si no, era un rebote de la rueda: se descarta
  } else if (lastDir && dir !== lastDir && now - lastAt < BURST) {
    event.preventDefault();
    const target = scrollTarget(event.target, px);
    if (target) held = { target, px, dir, glitchy: now - lastAt < GLITCH, timer: setTimeout(release, CONFIRM) };
    return;
  }
  lastDir = dir;
  lastAt = now;
  const el = scrollTarget(event.target, px);
  if (!el) return; // nada que desplazar en esa dirección
  event.preventDefault();
  apply(el, px);
}

function release() {
  const h = held;
  held = null;
  if (!h || h.glitchy) return; // clic suelto al revés justo al terminar un giro: rebote
  lastDir = h.dir;
  lastAt = performance.now();
  apply(h.target, h.px);
}

/** El contenedor que debe moverse: el más cercano que todavía pueda avanzar en esa dirección. */
function scrollTarget(node, dy) {
  let el = node instanceof Element ? node : node?.parentElement;
  for (; el && el !== document.body && el !== document.documentElement; el = el.parentElement) {
    const style = getComputedStyle(el);
    if (!/(auto|scroll|overlay)/.test(style.overflowY) || el.scrollHeight <= el.clientHeight + 1) continue;
    if (canMove(el, dy)) return el;
    if (style.overscrollBehaviorY !== 'auto') return null; // "contain": no se pasa al de afuera
  }
  const root = document.scrollingElement;
  return canMove(root, dy) ? root : null;
}

function canMove(el, dy) {
  return room(el, dy) > 0.5;
}

/** Cuánto le queda al contenedor por avanzar en esa dirección (contando la animación en curso). */
function room(el, dy) {
  const at = anims.get(el)?.to ?? el.scrollTop;
  return dy > 0 ? el.scrollHeight - el.clientHeight - at : at;
}

function apply(el, dy) {
  if (!el.isConnected) return;
  let a = anims.get(el);
  if (!a) {
    a = { pos: el.scrollTop, to: el.scrollTop, set: el.scrollTop, last: 0, raf: 0 };
    anims.set(el, a);
  }
  const max = el.scrollHeight - el.clientHeight;
  a.to = Math.max(0, Math.min(max, a.to + dy));
  if (!a.raf) {
    a.last = performance.now();
    a.raf = requestAnimationFrame((t) => step(el, a, t));
  }
}

function step(el, a, now) {
  a.raf = 0;
  if (!el.isConnected) { anims.delete(el); return; }
  // Algo más corrió el contenedor (el navegador al cargar contenido arriba, o el código de la app):
  // se sigue desde donde quedó, sin tirones ni cortes. Barra, teclado y touchpad ya detuvieron todo.
  const shift = el.scrollTop - a.set;
  if (shift) { a.pos += shift; a.to += shift; }
  a.to = Math.max(0, Math.min(el.scrollHeight - el.clientHeight, a.to));
  const dt = Math.max(1, Math.min(64, now - a.last));
  a.last = now;
  a.pos += (a.to - a.pos) * (1 - Math.exp(-dt / TAU));
  if (Math.abs(a.to - a.pos) < 1) a.pos = a.to; // el último píxel no se arrastra
  el.scrollTop = a.pos;
  a.set = el.scrollTop; // lo que el navegador aplicó de verdad (redondeo a píxel)
  if (a.pos === a.to || Math.abs(el.scrollTop - a.to) < 0.5) { anims.delete(el); return; }
  a.raf = requestAnimationFrame((t) => step(el, a, t));
}

function stopAll() {
  for (const a of anims.values()) cancelAnimationFrame(a.raf);
  anims.clear();
  if (held) { clearTimeout(held.timer); held = null; }
}

/**
 * Primer clic de la rueda: se deja al navegador y se mira qué hace (una sola vez; queda guardado).
 * Salto instantáneo (todo en el primer cuadro y luego quieto) = hace falta suavizar, y lo que
 * saltó es la distancia que el usuario espera por clic.
 */
function measure(el, dy) {
  const start = el.scrollTop;
  const current = { tainted: false };
  measuring = current;
  const samples = [];
  const look = () => {
    samples.push(el.scrollTop);
    if (samples.length < 5) { requestAnimationFrame(look); return; }
    measuring = null;
    const moved = samples.map((y) => Math.abs(y - start));
    const total = moved[moved.length - 1];
    if (current.tainted || total < 10) return; // no concluyente: se mide en el próximo clic
    if (Math.abs(moved[1] - total) < 1) {
      mode = 'js'; // todo de golpe y luego quieto: el navegador no anima
      ratio = Math.max(0.25, Math.min(4, total / Math.abs(dy)));
      try {
        localStorage.setItem('cd.wheel', mode);
        localStorage.setItem('cd.wheelRatio', String(ratio));
      } catch { /* sin almacenamiento */ }
    } else {
      mode = 'native'; // ya es suave (no se guarda: se vuelve a comprobar en la próxima apertura)
    }
  };
  requestAnimationFrame(look);
}
