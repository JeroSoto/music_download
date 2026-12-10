// Estado global mínimo con persistencia en localStorage y un bus de eventos sencillo.

const DEFAULTS = Object.freeze({
  fmt: 'mp3',
  mp3Quality: '192',
  mp4Quality: '720',
  dest: '',
  folder: 'Crimson Drop',
  cover: true,
  clean: true,
  numbering: false,
  playlistFolders: true,
  ascii: false,
  parallel: 3,
  autoStart: false,
  substitute: true,
  smoothScroll: true,
});

export const ACTIVE = new Set(['queued', 'fetching', 'downloading', 'processing', 'saving']);
export const FINISHED = new Set(['done', 'error', 'cancelled']);

function read(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}

function restoreQueue() {
  const saved = read('cd.queue', []);
  if (!Array.isArray(saved)) return [];
  return saved
    .filter((item) => item && item.key && item.url)
    .map((item) => ({
      ...item,
      // Si la app se cerró mientras leía el título, no dejar la fila "leyendo" para siempre.
      title: !item.title || item.title === 'Leyendo título…' ? item.url : item.title,
      resolving: false,
      progress: item.status === 'done' ? 1 : 0,
      speed: null,
      eta: null,
      status: item.status || 'pending',
    }));
}

export const state = {
  settings: { ...DEFAULTS, ...read('cd.settings', {}) },
  queue: restoreQueue(),
  drives: [],
  defaultDir: '',
  engine: { ready: false },
  online: false,
  hydrated: false,
};

// ── Bus de eventos ─────────────────────────────────────────────────────────
const listeners = new Map();
export function on(topic, fn) {
  if (!listeners.has(topic)) listeners.set(topic, new Set());
  listeners.get(topic).add(fn);
}
export function emit(topic, data) {
  listeners.get(topic)?.forEach((fn) => fn(data));
}

// ── Persistencia (con espera para no escribir en cada tick de progreso) ───
const SLIM_KEYS = ['key', 'url', 'title', 'channel', 'thumb', 'duration', 'fmt', 'playlist', 'jobId',
  'status', 'filepath', 'error', 'existed', 'size', 'note'];
let saveTimer = 0;

export function persist() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    try {
      localStorage.setItem('cd.settings', JSON.stringify(state.settings));
      const slim = state.queue.map((item) => Object.fromEntries(SLIM_KEYS.map((k) => [k, item[k]])));
      localStorage.setItem('cd.queue', JSON.stringify(slim));
    } catch { /* almacenamiento lleno o bloqueado: no es crítico */ }
  }, 300);
}

export function setSetting(key, value) {
  if (state.settings[key] === value) return;
  state.settings[key] = value;
  persist();
  emit('settings', key);
}

export const currentQuality = () =>
  state.settings.fmt === 'mp4' ? state.settings.mp4Quality : state.settings.mp3Quality;
