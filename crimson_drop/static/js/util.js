// Utilidades de DOM, formato y notificaciones. Todo el texto entra con textContent
// (nunca innerHTML con datos externos): los títulos de YouTube no pueden inyectar HTML.

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const SVG_NS = 'http://www.w3.org/2000/svg';

export function icon(name, cls = '') {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', `i ${cls}`.trim());
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS(SVG_NS, 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.append(use);
  return svg;
}

export function setIcon(svg, name) {
  const use = svg.firstElementChild;
  const href = `#i-${name}`;
  if (use.getAttribute('href') !== href) use.setAttribute('href', href);
}

/** h('div', {class: 'x', onclick: fn}, 'texto', otroNodo) */
export function h(tag, props, ...children) {
  const el = document.createElement(tag);
  if (props) {
    for (const [key, value] of Object.entries(props)) {
      if (value == null || value === false) continue;
      if (key === 'class') el.className = value;
      else if (key === 'text') el.textContent = value;
      else if (key === 'dataset') Object.assign(el.dataset, value);
      else if (key.startsWith('on') && typeof value === 'function') el.addEventListener(key.slice(2), value);
      else if (typeof value === 'boolean') el.toggleAttribute(key, value);
      else el.setAttribute(key, value);
    }
  }
  for (const child of children.flat()) {
    if (child == null || child === false) continue;
    el.append(child.nodeType ? child : String(child));
  }
  return el;
}

export function img(src, alt = '') {
  const el = new Image();
  el.loading = 'lazy';
  el.decoding = 'async';
  el.alt = alt;
  el.referrerPolicy = 'no-referrer';
  el.draggable = false; // arrastrar una miniatura no debe abrir el aviso de "suelta el enlace"
  if (src) el.src = src;
  el.onerror = () => { el.style.visibility = 'hidden'; };
  return el;
}

export function setText(el, text) {
  const value = text ?? '';
  if (el.textContent !== value) el.textContent = value;
}

// ── Formato ────────────────────────────────────────────────────────────────
export function fmtDuration(seconds) {
  if (seconds == null || Number.isNaN(seconds)) return '';
  const s = Math.round(seconds);
  const hh = Math.floor(s / 3600);
  const mm = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, '0');
  return hh ? `${hh}:${String(mm).padStart(2, '0')}:${ss}` : `${mm}:${ss}`;
}

export function fmtBytes(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let value = bytes;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) { value /= 1024; i++; }
  return `${value.toFixed(value < 10 && i > 0 ? 1 : 0)} ${units[i]}`;
}

const compact = new Intl.NumberFormat('es', { notation: 'compact', maximumFractionDigits: 1 });
export const fmtViews = (n) => (n == null ? '' : `${compact.format(n)} vistas`);

export function fmtEta(seconds) {
  if (seconds == null || !Number.isFinite(seconds)) return '';
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))} s`;
  return `${Math.floor(seconds / 60)} min ${String(Math.round(seconds % 60)).padStart(2, '0')} s`;
}

// ── Enlaces ────────────────────────────────────────────────────────────────
const URL_RE = /(?:https?:\/\/[^\s<>"'`]+)|(?:\b(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)\/[^\s<>"'`]+)/gi;

export function extractUrls(text) {
  const found = new Set();
  for (const match of String(text || '').matchAll(URL_RE)) {
    let url = match[0].replace(/[),.;!?\]]+$/, '');
    if (!/^https?:\/\//i.test(url)) url = `https://${url}`;
    found.add(url);
  }
  return [...found];
}

const YT_ID = /^[\w-]{11}$/;

/** Analiza un enlace de YouTube sin red: {id, list} o null. */
export function parseYouTube(url) {
  let u;
  try { u = new URL(url); } catch { return null; }
  const host = u.hostname.toLowerCase().replace(/^(www\.|m\.|music\.)/, '');
  let id = null;
  if (host === 'youtu.be') id = u.pathname.split('/')[1];
  else if (host === 'youtube.com' || host === 'youtube-nocookie.com') {
    id = u.searchParams.get('v');
    const parts = u.pathname.split('/').filter(Boolean);
    if (!id && ['shorts', 'live', 'embed', 'v', 'e'].includes(parts[0])) id = parts[1];
  } else return null;
  return { id: id && YT_ID.test(id) ? id : null, list: u.searchParams.get('list') };
}

export const ytThumb = (id) => `https://i.ytimg.com/vi/${id}/mqdefault.jpg`;
export const ytWatch = (id) => `https://www.youtube.com/watch?v=${id}`;

// ── Varios ─────────────────────────────────────────────────────────────────
export function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

/** Ejecuta `worker` sobre `items` con concurrencia limitada. */
export async function pool(items, limit, worker) {
  const queue = [...items];
  const runners = Array.from({ length: Math.min(limit, queue.length) }, async () => {
    while (queue.length) await worker(queue.shift());
  });
  await Promise.all(runners);
}

export function isEditable(el) {
  return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
}

// ── Notificaciones ─────────────────────────────────────────────────────────
const TOAST_ICONS = { info: 'bolt', ok: 'check', error: 'alert', usb: 'usb' };

export function toast(message, { type = 'info', action, timeout = 3800 } = {}) {
  const box = document.getElementById('toasts');
  if (!box) return;
  while (box.children.length >= 4) box.firstElementChild.remove();
  const el = h('div', { class: `toast ${type}`, role: type === 'error' ? 'alert' : 'status' },
    icon(TOAST_ICONS[type] || 'bolt'),
    h('span', { class: 'msg', text: message }));
  const close = () => {
    if (!el.isConnected) return;
    el.classList.add('out');
    setTimeout(() => el.remove(), 200);
  };
  if (action) {
    el.append(h('button', {
      class: 'btn btn-ghost', type: 'button', text: action.label,
      onclick: () => { action.run(); close(); },
    }));
  }
  box.append(el);
  setTimeout(close, action ? Math.max(timeout, 7000) : timeout);
}
