// Cliente del servidor local. Cada POST lleva X-Crimson: el servidor rechaza peticiones
// que no la traigan, así ninguna web externa puede usar la API a tus espaldas.

const POST_HEADERS = { 'Content-Type': 'application/json', 'X-Crimson': '1' };

async function handle(res) {
  let data = null;
  try { data = await res.json(); } catch { /* respuesta vacía */ }
  if (!res.ok) throw new Error(data?.error || `Error ${res.status}`);
  return data;
}

function networkError(err) {
  if (err instanceof TypeError) throw new Error('Sin conexión con el motor local. ¿Se cerró la app?');
  throw err;
}

export const api = {
  get(path, params) {
    const qs = params ? `?${new URLSearchParams(params)}` : '';
    return fetch(path + qs).then(handle, networkError);
  },
  post(path, body = {}) {
    return fetch(path, { method: 'POST', headers: POST_HEADERS, body: JSON.stringify(body) })
      .then(handle, networkError);
  },
};

/** Abre el canal de eventos en vivo. EventSource se reconecta solo si el servidor cae. */
export function connectEvents(handlers, { onOpen, onError } = {}) {
  const source = new EventSource('/api/events');
  for (const [name, fn] of Object.entries(handlers)) {
    source.addEventListener(name, (event) => {
      try { fn(JSON.parse(event.data)); } catch (err) { console.error(name, err); }
    });
  }
  source.addEventListener('open', () => onOpen?.());
  source.addEventListener('error', () => onError?.());
  return source;
}
