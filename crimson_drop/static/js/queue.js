// Cola de descargas: render con claves (solo se toca el DOM que cambia) y repintado
// agrupado por requestAnimationFrame, así cientos de pistas no traban la interfaz.

import { api } from './api.js';
import { ACTIVE, FINISHED, emit, on, persist, setSetting, state } from './store.js';
import { $, fmtBytes, fmtDuration, fmtEta, h, icon, img, setIcon, setText, toast } from './util.js';

const rows = new Map();          // key -> referencias DOM de la fila
const jobIndex = new Map();      // jobId -> item
const deadJobs = new Set();      // trabajos de filas quitadas: se ignoran sus eventos tardíos
const dirty = new Set();
const run = new Set();           // claves de la tanda de descargas en curso
let frame = 0;
let els = {};
let footSig = '';                // último pie pintado: solo se toca el DOM si cambió
let lastTitle = '';

const ACTIONS = {
  pending: ['x', 'Quitar de la cola'],
  queued: ['stop', 'Cancelar'],
  fetching: ['stop', 'Cancelar'],
  downloading: ['stop', 'Cancelar'],
  processing: ['stop', 'Cancelar'],
  saving: ['stop', 'Cancelar'],
  done: ['folder', 'Mostrar en la carpeta'],
  error: ['retry', 'Reintentar'],
  cancelled: ['retry', 'Reintentar'],
};

export function initQueue() {
  els = {
    list: $('#queue-list'),
    body: $('.queue-body'),
    empty: $('#queue-empty'),
    count: $('#queue-count'),
    stats: $('#foot-stats'),
    start: $('#btn-start'),
    startText: $('#btn-start-text'),
    progress: $('#btn-progress'),
    open: $('#btn-open'),
    zip: $('#btn-zip'),
    eject: $('#btn-eject'),
    auto: $('#auto-start'),
  };
  els.list.addEventListener('click', onListClick);
  els.start.addEventListener('click', () => startDownloads());
  $('#btn-clear-done').addEventListener('click', clearDone);
  $('#btn-clear-all').addEventListener('click', clearAll);
  els.open.addEventListener('click', openDestination);
  els.zip.addEventListener('click', makeZip);
  els.eject.addEventListener('click', ejectDrive);
  els.auto.checked = !!state.settings.autoStart;
  els.auto.addEventListener('change', () => {
    setSetting('autoStart', els.auto.checked);
    if (els.auto.checked) startDownloads({ quiet: true });
  });
  on('dest', paintFooter);
  // Al volver a la ventana se pinta enseguida lo que avanzó mientras estaba minimizada.
  document.addEventListener('visibilitychange', () => { if (!document.hidden && dirty.size) flush(); });
  renderQueue();
}

// ── Consultas ──────────────────────────────────────────────────────────────
export const hasKey = (key) => state.queue.some((item) => item.key === key);
const findItem = (key) => state.queue.find((item) => item.key === key);
const isBusy = () => state.queue.some((item) => ACTIVE.has(item.status));

// ── Altas y cambios ────────────────────────────────────────────────────────
export function addItems(entries, { autostart = true } = {}) {
  const known = new Set(state.queue.map((item) => item.key));
  const added = [];
  let dupes = 0;
  for (const entry of entries) {
    if (!entry?.key || !entry.url) continue;
    if (known.has(entry.key)) { dupes++; continue; }
    const item = {
      key: entry.key,
      url: entry.url,
      title: entry.title || entry.url,
      channel: entry.channel || '',
      thumb: entry.thumb || '',
      duration: entry.duration ?? null,
      playlist: entry.playlist || null,
      fmt: entry.fmt || state.settings.fmt,
      status: 'pending',
      progress: 0,
      resolving: !!entry.resolving,
      jobId: null,
    };
    state.queue.push(item);
    known.add(item.key);
    added.push(item);
  }
  if (added.length) {
    renderQueue();
    revealRow(added[0].key);
    // Solo las primeras: 500 animaciones a la vez (una playlist grande) trababan la ventana.
    for (const item of added.slice(0, 12)) flashRow(item.key);
    persist();
    emit('queue');
    if (autostart && state.settings.autoStart) startDownloads({ quiet: true });
  }
  return { added, dupes };
}

export function updateItem(key, patch) {
  const item = findItem(key);
  if (!item) return null;
  Object.assign(item, patch);
  markDirty(key);
  persist();
  return item;
}

function removeItems(items) {
  if (!items.length) return;
  const keys = new Set(items.map((i) => i.key));
  const active = items.filter((i) => ACTIVE.has(i.status) && i.jobId).map((i) => i.jobId);
  const jobIds = items.filter((i) => i.jobId).map((i) => i.jobId);
  jobIds.forEach((id) => { deadJobs.add(id); jobIndex.delete(id); });
  state.queue = state.queue.filter((i) => !keys.has(i.key));
  keys.forEach((k) => run.delete(k));
  if (active.length) api.post('/api/jobs/cancel', { ids: active }).catch(() => {});
  if (jobIds.length) setTimeout(() => api.post('/api/jobs/clear', { ids: jobIds }).catch(() => {}), 400);
  renderQueue();
  persist();
  emit('queue');
}

// ── Eventos del servidor ───────────────────────────────────────────────────
const JOB_FIELDS = ['status', 'stage', 'progress', 'speed', 'eta', 'size', 'filepath', 'error', 'existed', 'note'];
const META_STATES = new Set(['downloading', 'processing', 'saving', 'done']);

export function applyJob(job) {
  if (deadJobs.has(job.id)) return;
  let item = jobIndex.get(job.id);
  if (!item) {
    // Respuesta y evento pueden cruzarse: se enlaza por clave a la fila que espera ese trabajo.
    item = state.queue.find((i) => i.key === job.key && !i.jobId && (i.status === 'queued' || i.status === 'pending'));
    if (!item) return;
    item.jobId = job.id;
    jobIndex.set(job.id, item);
  }
  const previous = item.status;
  for (const field of JOB_FIELDS) item[field] = job[field];
  if (META_STATES.has(job.status)) {
    // Solo cuando el motor ya leyó el video: trae el título limpio "Artista - Canción".
    if (job.title) item.title = job.title;
    if (job.channel) item.channel = job.channel;
    if (job.duration) item.duration = job.duration;
    item.resolving = false;
  }
  markDirty(item.key);
  if (previous !== item.status && FINISHED.has(item.status)) {
    persist();
    checkRunFinished();
  }
}

/** Sincroniza la cola guardada con los trabajos que el servidor conoce (tras recargar). */
export function hydrate(jobs) {
  const byId = new Map(jobs.map((job) => [job.id, job]));
  for (const item of state.queue) {
    const job = item.jobId && byId.get(item.jobId);
    if (job) {
      jobIndex.set(job.id, item);
      if (ACTIVE.has(job.status)) run.add(item.key);
      applyJob(job);
    } else {
      if (ACTIVE.has(item.status)) item.status = 'pending';
      if (item.jobId) jobIndex.delete(item.jobId);
      item.jobId = null;
      item.resolving = false;
      markDirty(item.key);
    }
  }
  persist();
  paintFooter();
}

// ── Descargar ──────────────────────────────────────────────────────────────
export async function startDownloads({ only, quiet = false } = {}) {
  const items = (only || state.queue).filter((item) => item.status === 'pending');
  if (!items.length) return;
  if (!state.settings.dest) {
    if (!quiet) toast('Elige primero un destino: tu USB o una carpeta.', { type: 'error' });
    return;
  }
  for (const item of items) {
    Object.assign(item, { status: 'queued', progress: 0, error: null, stage: '', jobId: null });
    run.add(item.key);
    markDirty(item.key);
  }
  try {
    const { jobs } = await api.post('/api/jobs', {
      items: items.map((i) => ({
        key: i.key, url: i.url, title: i.resolving ? '' : i.title, channel: i.channel,
        thumb: i.thumb, duration: i.duration, fmt: i.fmt, playlist: i.playlist,
      })),
      settings: state.settings,
    }, { timeout: 30000 });
    for (const job of jobs) applyJob(job);
  } catch (err) {
    for (const item of items) {
      if (item.status === 'queued' && !item.jobId) {
        item.status = 'pending';
        run.delete(item.key);
        markDirty(item.key);
      }
    }
    toast(err.message, { type: 'error' });
  }
  persist();
}

function checkRunFinished() {
  if (!run.size) return;
  const runItems = state.queue.filter((i) => run.has(i.key));
  if (runItems.some((i) => ACTIVE.has(i.status) || i.status === 'pending')) return;
  const ok = runItems.filter((i) => i.status === 'done').length;
  const failed = runItems.filter((i) => i.status === 'error').length;
  run.clear();
  const where = state.destInfo?.label || 'el destino';
  if (!ok && !failed) return;
  const message = failed
    ? `${ok} listas y ${failed} con error en ${where}.`
    : `¡Listo! ${ok} ${ok === 1 ? 'archivo guardado' : 'archivos guardados'} en ${where}.`;
  const action = state.destInfo?.isUsb
    ? { label: 'Expulsar USB', run: ejectDrive }
    : { label: 'Abrir carpeta', run: openDestination };
  toast(message, { type: failed ? 'error' : 'ok', action });
}

// ── Acciones de fila ───────────────────────────────────────────────────────
function onListClick(event) {
  const button = event.target.closest('button[data-act]');
  const row = event.target.closest('.q-item');
  if (!row) return;
  const item = findItem(row.dataset.key);
  if (!item) return;

  if (!button) {
    if (item.status === 'done' && event.detail === 2) reveal(item);
    return;
  }
  switch (button.dataset.act) {
    case 'fmt': {
      if (ACTIVE.has(item.status) || item.status === 'done') return;
      item.fmt = item.fmt === 'mp3' ? 'mp4' : 'mp3';
      if (item.status !== 'pending') resetToPending(item);
      markDirty(item.key);
      persist();
      break;
    }
    case 'remove':
      removeItems([item]);
      break;
    case 'action':
      if (item.status === 'pending') removeItems([item]);
      else if (ACTIVE.has(item.status)) cancel(item);
      else if (item.status === 'done') reveal(item);
      else retry(item);
      break;
    default:
  }
}

function resetToPending(item) {
  if (item.jobId) {
    deadJobs.add(item.jobId);
    jobIndex.delete(item.jobId);
    api.post('/api/jobs/clear', { ids: [item.jobId] }).catch(() => {});
  }
  Object.assign(item, { status: 'pending', jobId: null, error: null, progress: 0, existed: false, note: null });
}

function cancel(item) {
  if (!item.jobId) return;
  api.post('/api/jobs/cancel', { ids: [item.jobId] }).catch((err) => toast(err.message, { type: 'error' }));
}

function retry(item) {
  resetToPending(item);
  markDirty(item.key);
  startDownloads({ only: [item] });
}

function reveal(item) {
  if (!item.filepath) return;
  api.post('/api/open', { path: item.filepath, reveal: true }).catch((err) => toast(err.message, { type: 'error' }));
}

// ── Acciones del pie ───────────────────────────────────────────────────────
function clearDone() {
  const done = state.queue.filter((i) => i.status === 'done');
  if (!done.length) { toast('No hay descargas terminadas que limpiar.'); return; }
  removeItems(done);
}

function clearAll() {
  if (!state.queue.length) return;
  const snapshot = state.queue.filter((i) => !ACTIVE.has(i.status)).map((i) => ({ ...i }));
  removeItems([...state.queue]);
  toast('Cola vaciada.', {
    action: {
      label: 'Deshacer',
      run: () => {
        for (const item of snapshot) {
          if (hasKey(item.key)) continue;
          if (item.jobId) { deadJobs.add(item.jobId); item.jobId = null; }
          state.queue.push(item);
        }
        renderQueue();
        persist();
        emit('queue');
      },
    },
  });
}

function openDestination() {
  const path = state.destInfo?.root || state.settings.dest;
  if (!path) { toast('Primero elige un destino.', { type: 'error' }); return; }
  api.post('/api/open', { path }).catch((err) => toast(err.message, { type: 'error' }));
}

async function makeZip() {
  const ids = state.queue.filter((i) => i.status === 'done' && i.jobId).map((i) => i.jobId);
  if (!ids.length) { toast('Aún no hay archivos terminados en esta sesión para empaquetar.'); return; }
  els.zip.disabled = true;
  try {
    const res = await api.post('/api/zip', { ids }, { timeout: 180000 });
    const link = h('a', { href: res.url, download: res.name, hidden: true });
    document.body.append(link);
    link.click();
    link.remove();
    toast(`ZIP listo con ${res.count} ${res.count === 1 ? 'archivo' : 'archivos'}.`, { type: 'ok' });
  } catch (err) {
    toast(err.message, { type: 'error' });
  } finally {
    els.zip.disabled = false;
  }
}

async function ejectDrive() {
  const info = state.destInfo;
  if (!info?.isUsb) return;
  if (isBusy()) { toast('Espera a que terminen las descargas antes de expulsar.', { type: 'error' }); return; }
  els.eject.disabled = true;
  try {
    await api.post('/api/eject', { drive: info.driveId }, { timeout: 45000 });
    toast(`Ya puedes retirar ${info.name} con seguridad.`, { type: 'usb' });
  } catch (err) {
    toast(err.message, { type: 'error' });
  } finally {
    els.eject.disabled = false;
  }
}

// ── Render ─────────────────────────────────────────────────────────────────
export function renderQueue() {
  const keys = new Set(state.queue.map((i) => i.key));
  for (const [key, row] of rows) {
    if (!keys.has(key)) { row.el.remove(); rows.delete(key); }
  }
  let previous = null;
  for (const item of state.queue) {
    let row = rows.get(item.key);
    if (!row) { row = buildRow(item); rows.set(item.key, row); }
    paintRow(row, item);
    const expected = previous ? previous.nextSibling : els.list.firstChild;
    if (row.el !== expected) els.list.insertBefore(row.el, expected);
    previous = row.el;
  }
  els.empty.hidden = state.queue.length > 0;
  paintFooter();
}

function buildRow(item) {
  const r = {
    thumb: img(item.thumb),
    title: h('div', { class: 'q-title' }),
    channel: h('span', { class: 'q-channel' }),
    sep: h('span', { 'aria-hidden': 'true', text: '·' }),
    state: h('span', { class: 'q-state' }),
    fmt: h('button', { class: 'q-fmt', type: 'button', 'data-act': 'fmt', title: 'Cambiar entre MP3 y MP4' }),
    actIcon: icon('x'),
    bar: h('i'),
    cls: '',
    thumbSrc: item.thumb,
  };
  r.act = h('button', { class: 'icon-btn ghost sm q-act', type: 'button', 'data-act': 'action' }, r.actIcon);
  r.remove = h('button', { class: 'icon-btn ghost sm q-rem', type: 'button', 'data-act': 'remove', title: 'Quitar', 'aria-label': 'Quitar' }, icon('x'));
  r.el = h('li', { class: 'q-item', 'data-key': item.key },
    h('div', { class: 'q-thumb' }, r.thumb),
    h('div', { class: 'q-main' }, r.title, h('div', { class: 'q-sub' }, r.channel, r.sep, r.state)),
    r.fmt, r.act, r.remove,
    h('div', { class: 'q-bar' }, r.bar));
  return r;
}

function describe(item) {
  switch (item.status) {
    case 'pending':
      return item.resolving ? 'Leyendo información…' : (fmtDuration(item.duration) || 'Listo para descargar');
    case 'queued': return 'En espera…';
    case 'fetching': return `${item.stage && item.stage !== 'En espera' ? item.stage : 'Analizando'}…`;
    case 'downloading': {
      const parts = [`${Math.floor((item.progress || 0) * 100)}%`];
      if (item.speed) parts.push(`${fmtBytes(item.speed)}/s`);
      if (item.eta) parts.push(`quedan ${fmtEta(item.eta)}`);
      return parts.join(' · ');
    }
    case 'processing': return `${item.stage || 'Procesando'}…`;
    case 'saving': {
      if (item.stage?.startsWith('Terminando')) return `${item.stage}…`;
      const parts = [`${item.stage || 'Guardando'} ${Math.floor((item.progress || 0) * 100)}%`];
      if (item.speed) parts.push(`${fmtBytes(item.speed)}/s`);
      return parts.join(' · ');
    }
    case 'done': {
      if (item.existed) return '✓ Ya estaba en el destino';
      return `✓ Listo · ${fmtBytes(item.size)}${item.note ? ' · otra versión' : ''}`;
    }
    case 'error': return item.error || 'Error';
    case 'cancelled': return 'Cancelado';
    default: return '';
  }
}

function paintRow(r, item) {
  const status = item.status || 'pending';
  const cls = `q-item is-${status}${item.resolving ? ' is-resolving' : ''}`;
  if (r.cls !== cls) { r.el.className = cls; r.cls = cls; }
  setText(r.title, item.title);
  setAttr(r.title, 'title', item.title);
  setText(r.channel, item.channel);
  if (r.sep.hidden !== !item.channel) r.sep.hidden = !item.channel;
  setText(r.state, describe(item));
  setAttr(r.state, 'title', item.status === 'error' ? item.error || '' : (item.note || ''));
  if (item.thumb && item.thumb !== r.thumbSrc) { r.thumb.src = item.thumb; r.thumbSrc = item.thumb; }
  setText(r.fmt, item.fmt.toUpperCase());
  r.fmt.classList.toggle('mp4', item.fmt === 'mp4');
  r.fmt.disabled = ACTIVE.has(status) || status === 'done';
  const [iconName, label] = ACTIONS[status] || ACTIONS.pending;
  setIcon(r.actIcon, iconName);
  setAttr(r.act, 'title', label);
  setAttr(r.act, 'aria-label', label);
  const bar = status === 'downloading' || status === 'saving' ? `scaleX(${item.progress || 0})` : '';
  if (r.barTransform !== bar) { r.barTransform = bar; r.bar.style.transform = bar; }
}

/** Escribe un atributo solo si cambió (evita recalcular estilos en cada tick de progreso). */
function setAttr(el, name, value) {
  const v = value ?? '';
  if (el.getAttribute(name) !== v) el.setAttribute(name, v);
}

/**
 * Muestra una fila moviendo SOLO la lista de la cola (scrollIntoView también movía la página
 * entera y la hacía saltar). Si la cola no tiene barra propia (ventana angosta), no se mueve nada.
 */
function revealRow(key) {
  const el = rows.get(key)?.el;
  const box = els.body;
  if (!el || !box || getComputedStyle(box).overflowY === 'visible') return;
  const top = el.offsetTop;
  const bottom = top + el.offsetHeight;
  const view = box.scrollTop;
  if (top >= view && bottom <= view + box.clientHeight) return;
  const target = top < view ? Math.max(0, top - 8) : bottom - box.clientHeight + 8;
  const far = Math.abs(target - view) > box.clientHeight * 2;
  box.scrollTo({ top: target, behavior: far ? 'auto' : 'smooth' });
}

function flashRow(key) {
  rows.get(key)?.el.animate(
    [{ background: 'rgba(255,36,66,.28)', borderColor: 'rgba(255,36,66,.7)' }, {}],
    { duration: 900, easing: 'cubic-bezier(.2,.8,.2,1)' },
  );
}

function markDirty(key) {
  dirty.add(key);
  if (frame) return;
  // Minimizada no hay requestAnimationFrame: un temporizador mantiene al día el % del título.
  frame = document.hidden ? setTimeout(flush, 500) : requestAnimationFrame(flush);
}

function flush() {
  if (frame) { cancelAnimationFrame(frame); clearTimeout(frame); }
  frame = 0;
  const byKey = dirty.size > 4 ? new Map(state.queue.map((i) => [i.key, i])) : null;
  for (const key of dirty) {
    const row = rows.get(key);
    const item = row && (byKey ? byKey.get(key) : findItem(key));
    if (item) paintRow(row, item);
  }
  dirty.clear();
  paintFooter();
}

function paintFooter() {
  if (!els.stats) return;
  let pending = 0; let active = 0; let done = 0; let errors = 0;
  for (const item of state.queue) {
    if (item.status === 'pending') pending++;
    else if (ACTIVE.has(item.status)) active++;
    else if (item.status === 'done') done++;
    else if (item.status === 'error') errors++;
  }
  setText(els.count, String(state.queue.length));

  // Progreso global de la tanda actual
  let pct = 0;
  if (run.size) {
    let sum = 0;
    for (const item of state.queue) {
      if (!run.has(item.key)) continue;
      if (FINISHED.has(item.status)) sum += 1;
      else if (item.status === 'downloading') sum += (item.progress || 0) * 0.85;
      else if (item.status === 'processing') sum += 0.88;
      else if (item.status === 'saving') sum += 0.9 + (item.progress || 0) * 0.1;
    }
    pct = Math.min(sum / run.size, 1);
  }

  const parts = [];
  if (pending) parts.push([pending, ' en cola']);
  if (active) parts.push([active, ' descargando']);
  if (done) parts.push([done, done === 1 ? ' lista' : ' listas']);
  if (errors) parts.push([errors, errors === 1 ? ' con error' : ' con error']);
  // El pie se repinta en cada cuadro con progreso: solo se reconstruye si cambió algo visible.
  const sig = `${parts.join('|')}|${state.destInfo?.label || ''}|${state.destInfo?.root || ''}`;
  if (sig !== footSig) {
    footSig = sig;
    const stats = parts.map(([n, label]) => h('span', null, h('b', { text: String(n) }), label));
    if (state.destInfo?.label) stats.push(h('span', { class: 'dest-to', title: state.destInfo.root, text: `→ ${state.destInfo.label}` }));
    els.stats.replaceChildren(...stats);
  }

  const btn = els.start;
  if (pending) {
    btn.disabled = false;
    btn.classList.remove('is-busy');
    setText(els.startText, active ? `Descargar ${pending} más` : `Descargar ${pending} ${pending === 1 ? 'archivo' : 'archivos'}`);
  } else if (active) {
    btn.disabled = true;
    btn.classList.add('is-busy');
    setText(els.startText, `Descargando… ${Math.round(pct * 100)}%`);
  } else {
    btn.disabled = true;
    btn.classList.remove('is-busy');
    setText(els.startText, done && !errors && state.queue.length === done ? 'Todo listo en tu destino' : 'Añade canciones para empezar');
  }
  els.progress.style.transform = `scaleX(${active ? pct : 0})`;
  els.eject.hidden = !state.destInfo?.isUsb;
  els.zip.disabled = !done;
  const title = active ? `(${Math.round(pct * 100)}%) Crimson Drop` : 'Crimson Drop';
  if (title !== lastTitle) { lastTitle = title; document.title = title; }
}
