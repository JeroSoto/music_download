// Cliente del servidor local. Cada POST lleva X-Crimson: el servidor rechaza peticiones
// que no la traigan, así ninguna web externa puede usar la API a tus espaldas.
// Toda petición tiene tiempo límite: la interfaz nunca se queda esperando para siempre.

const POST_HEADERS = { 'Content-Type': 'application/json', 'X-Crimson': '1' };
const DEFAULT_TIMEOUT = 20000;

async function handle(res) {
  let data = null;
  try { data = await res.json(); } catch { /* respuesta vacía */ }
  if (!res.ok) throw new Error(data?.error || `Error ${res.status}`);
  return data;
}

function request(path, init, timeout) {
  const controller = new AbortController();
  const timer = timeout ? setTimeout(() => controller.abort(), timeout) : 0;
  return fetch(path, { ...init, signal: controller.signal })
    .then(handle, (err) => {
      if (err?.name === 'AbortError') throw new Error('El motor tardó demasiado en responder. Intenta de nuevo.');
      if (err instanceof TypeError) throw new Error('Sin conexión con el motor local. ¿Se cerró la app?');
      throw err;
    })
    .finally(() => clearTimeout(timer));
}

export const api = {
  /** `timeout` en ms (0 = sin límite, solo para diálogos donde decide la persona). */
  get(path, params, { timeout = DEFAULT_TIMEOUT } = {}) {
    const qs = params ? `?${new URLSearchParams(params)}` : '';
    return request(path + qs, {}, timeout);
  },
  post(path, body = {}, { timeout = DEFAULT_TIMEOUT, keepalive = false } = {}) {
    return request(path, { method: 'POST', headers: POST_HEADERS, body: JSON.stringify(body), keepalive }, timeout);
  },
};

/**
 * Canal de eventos en vivo con latido: el servidor manda "ping" cada 5 s. Si pasan 16 s sin
 * noticias (equipo suspendido, conexión muerta a medias...), se cierra y se abre de nuevo;
 * al reconectar llega un "hello" con el estado real y la cola se resincroniza sola.
 */
export function connectEvents(handlers, { onOpen, onError } = {}) {
  let source = null;
  let lastSeen = 0;
  let retryTimer = 0;
  const STALE_MS = 16000;

  const seen = () => { lastSeen = Date.now(); };

  function open() {
    clearTimeout(retryTimer);
    source?.close();
    source = new EventSource('/api/events');
    seen();
    for (const [name, fn] of Object.entries(handlers)) {
      source.addEventListener(name, (event) => {
        seen();
        try { fn(JSON.parse(event.data)); } catch (err) { console.error(name, err); }
      });
    }
    source.addEventListener('ping', seen);
    source.addEventListener('open', () => { seen(); onOpen?.(); });
    source.addEventListener('error', () => {
      onError?.();
      // EventSource reintenta solo, salvo que el servidor lo haya cerrado del todo.
      if (source.readyState === EventSource.CLOSED) retryTimer = setTimeout(open, 2000);
    });
  }

  setInterval(() => {
    if (Date.now() - lastSeen > STALE_MS) {
      onError?.();
      open();
    }
  }, 4000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && Date.now() - lastSeen > STALE_MS) open();
  });

  open();
  return { reconnect: open };
}
