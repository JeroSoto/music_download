// Omnibox inteligente: pega enlaces (se añaden al instante) o escribe para buscar en YouTube.

import { api } from './api.js';
import { currentQuality, on, setSetting, state } from './store.js';
import { addItems, hasKey, updateItem } from './queue.js';
import {
  $, $$, extractUrls, fmtDuration, fmtViews, h, icon, img, parseYouTube, pool, setIcon, setText,
  toast, ytThumb, ytWatch,
} from './util.js';

const QUICK_SEARCHES = [
  'Éxitos 2026', 'Reggaetón', 'Lofi para estudiar', 'Rock en español', 'Salsa', 'Cumbia',
  'Electrónica', 'Baladas', 'Música para el auto', 'Música sin copyright',
];

const QUALITIES = {
  mp3: [['128', '128 kbps'], ['192', '192 kbps'], ['256', '256 kbps'], ['320', '320 kbps']],
  mp4: [['360', '360p'], ['480', '480p'], ['720', '720p HD'], ['1080', '1080p']],
};

let mode = 'link';
const scrollMemo = { link: 0, search: 0 }; // cada vista recuerda hasta dónde bajaste
let searchSeq = 0;
let resultsData = new Map();
let els = {};

export function initFinder() {
  els = {
    form: $('#omnibox'),
    input: $('#omnibox-input'),
    icon: $('#omnibox-icon'),
    submit: $('#omnibox-submit'),
    paste: $('#omnibox-paste'),
    hero: $('#link-hero'),
    playlists: $('#playlists'),
    recent: $('#recent'),
    recentList: $('#recent-list'),
    viewLink: $('#view-link'),
    viewSearch: $('#view-search'),
    results: $('#results'),
    body: $('#finder-body'),
    chips: $('#search-chips'),
    modeSeg: $('.finder-head > .seg'),
    fmtSeg: $('#fmt-switch'),
    quality: $('#quality-select'),
  };

  $$('.seg-btn[data-mode]').forEach((btn) => btn.addEventListener('click', () => setMode(btn.dataset.mode, true)));
  els.form.addEventListener('submit', onSubmit);
  els.input.addEventListener('input', syncOmnibox);
  els.input.addEventListener('keydown', (e) => { if (e.key === 'Escape') { els.input.value = ''; syncOmnibox(); } });
  els.paste.addEventListener('click', pasteFromClipboard);

  els.chips.replaceChildren(...QUICK_SEARCHES.map((q) => h('button', {
    class: 'chip', type: 'button', text: q,
    onclick: () => { els.input.value = q; runSearch(q); },
  })));
  els.results.addEventListener('click', onResultClick);
  els.results.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.r-card')) { e.preventDefault(); onResultClick(e); }
  });
  showSearchIntro();

  // Formato y calidad
  $$('.seg-btn[data-fmt]').forEach((btn) => btn.addEventListener('click', () => setSetting('fmt', btn.dataset.fmt)));
  els.quality.addEventListener('change', () => {
    setSetting(state.settings.fmt === 'mp4' ? 'mp4Quality' : 'mp3Quality', els.quality.value);
  });
  on('settings', (key) => { if (['fmt', 'mp3Quality', 'mp4Quality'].includes(key)) syncFormat(); });
  on('queue', syncQueuedMarks);
  syncFormat();
  syncOmnibox();
}

export function focusOmnibox() {
  els.input.focus();
  els.input.select();
}

// ── Modo y omnibox ─────────────────────────────────────────────────────────
function setMode(next, focus = false) {
  if (mode !== next) {
    scrollMemo[mode] = els.body.scrollTop;
    mode = next;
    const index = next === 'search' ? 1 : 0;
    els.modeSeg.style.setProperty('--idx', index);
    $$('.seg-btn[data-mode]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.mode === next)));
    els.viewLink.hidden = next !== 'link';
    els.viewSearch.hidden = next !== 'search';
    els.input.placeholder = next === 'search'
      ? 'Busca una canción, artista o álbum…'
      : 'Pega un enlace de YouTube, una playlist o un Short…';
    syncOmnibox();
    els.body.scrollTop = scrollMemo[next] || 0;
  }
  if (focus) els.input.focus();
}

function syncOmnibox() {
  const value = els.input.value.trim();
  const isLink = value ? extractUrls(value).length > 0 : mode === 'link';
  setIcon(els.icon, isLink ? 'link' : 'search');
  setIcon(els.submit.querySelector('.i'), isLink ? 'plus' : 'search');
  setText(els.submit.querySelector('span'), isLink ? 'Añadir' : 'Buscar');
}

function syncFormat() {
  const fmt = state.settings.fmt;
  els.fmtSeg.style.setProperty('--idx', fmt === 'mp4' ? 1 : 0);
  $$('.seg-btn[data-fmt]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.fmt === fmt)));
  const value = currentQuality();
  els.quality.replaceChildren(...QUALITIES[fmt].map(([v, label]) => h('option', { value: v, text: label })));
  els.quality.value = value;
}

function shake() {
  els.form.classList.remove('shake');
  void els.form.offsetWidth; // reinicia la animación
  els.form.classList.add('shake');
}

function onSubmit(event) {
  event.preventDefault();
  const value = els.input.value.trim();
  if (!value) { shake(); els.input.focus(); return; }
  handleText(value);
}

async function pasteFromClipboard() {
  try {
    const text = await navigator.clipboard.readText();
    if (text.trim()) handleText(text);
    else toast('El portapapeles está vacío.');
  } catch {
    els.input.focus();
    toast('Pulsa Ctrl+V para pegar el enlace.');
  }
}

/** Punto de entrada común: pegar, soltar, escribir. Enlaces → cola; texto → búsqueda. */
export function handleText(text) {
  const urls = extractUrls(text);
  if (urls.length) {
    setMode('link');
    els.input.value = '';
    syncOmnibox();
    return addLinks(urls);
  }
  const query = String(text).trim();
  if (!query) return undefined;
  els.input.value = query;
  return runSearch(query);
}

// ── Enlaces ────────────────────────────────────────────────────────────────
async function addLinks(urls) {
  if (urls.length > 1) toast(`Procesando ${urls.length} enlaces…`);
  await pool(urls, 4, async (url) => {
    const yt = parseYouTube(url);
    if (yt?.id) await addVideoFast(url, yt);
    else await resolveGeneric(url);
  });
}

async function addVideoFast(url, yt) {
  const key = `yt:${yt.id}`;
  // Aparece en la cola al instante con su miniatura; el título llega en ~200 ms.
  const { added } = addItems([{ key, url: ytWatch(yt.id), title: 'Leyendo título…', thumb: ytThumb(yt.id), resolving: true }]);
  if (!added.length) {
    toast('Esa canción ya está en tu cola.');
    if (yt.list) offerPlaylist({ url: `https://www.youtube.com/playlist?list=${yt.list}`, mix: yt.list.startsWith('RD') }, null, url);
    return;
  }
  try {
    const res = await api.post('/api/resolve', { url }, { timeout: 50000 });
    const entry = res.entries[0];
    updateItem(key, { title: entry.title, channel: entry.channel, duration: entry.duration, resolving: false });
    pushRecent(entry);
    if (res.playlist) offerPlaylist(res.playlist, entry.title);
    else toast(`Añadida: ${shorten(entry.title)}`, { type: 'ok', timeout: 2400 });
  } catch (err) {
    const item = updateItem(key, { resolving: false });
    if (item?.status === 'pending') updateItem(key, { title: url, status: 'error', error: err.message });
    toast(err.message, { type: 'error' });
  }
}

function offerPlaylist(playlist, title, originalUrl) {
  const what = playlist.mix ? 'un mix' : 'una playlist';
  const label = playlist.mix ? 'Ver mix' : 'Ver playlist';
  const target = playlist.mix && originalUrl ? originalUrl : playlist.url;
  toast(title ? `"${shorten(title, 40)}" es parte de ${what}.` : `Ese enlace pertenece a ${what}.`, {
    action: { label, run: () => resolveGeneric(target, true) },
  });
}

async function resolveGeneric(url, forcePlaylist = false) {
  const ghost = h('div', { class: 'pl-card' },
    h('div', { class: 'pl-head' },
      h('div', { class: 'pl-cover skeleton' }, h('div', { class: 'r-thumb', style: 'height:100%' })),
      h('div', null, h('h3', { text: forcePlaylist ? 'Leyendo la playlist…' : 'Leyendo el enlace…' }),
        h('p', { text: url })),
      h('span')));
  els.playlists.prepend(ghost);
  syncHero();
  try {
    const res = await api.post('/api/resolve', { url, playlist: forcePlaylist }, { timeout: 50000 });
    ghost.remove();
    if (res.kind === 'playlist') {
      renderPlaylist(res);
    } else {
      const { added } = addItems(res.entries);
      if (added.length) {
        pushRecent(res.entries[0]);
        toast(`Añadida: ${shorten(res.entries[0].title)}`, { type: 'ok', timeout: 2400 });
      } else {
        toast('Eso ya está en tu cola.');
      }
    }
  } catch (err) {
    ghost.remove();
    toast(err.message, { type: 'error' });
  }
  syncHero();
}

function renderPlaylist(res) {
  const entries = res.entries;
  const selected = new Set(entries.map((_, i) => i));
  const total = entries.reduce((acc, e) => acc + (e.duration || 0), 0);

  const selectAll = h('input', { type: 'checkbox', class: 'check', checked: true, 'aria-label': 'Seleccionar todo' });
  const counter = h('span', { class: 'muted' });
  const addBtn = h('button', { class: 'btn btn-red sm', type: 'button' }, icon('plus'), h('span'));
  const list = h('ul', { class: 'pl-list' }); // sin barra propia: se desplaza con el panel

  const rowsEls = entries.map((entry, i) => {
    const box = h('input', { type: 'checkbox', class: 'check', checked: true, tabindex: '-1', 'aria-label': entry.title });
    const li = h('li', { class: 'pl-row', 'data-i': String(i) },
      box,
      h('span', { class: 'n', text: String(i + 1) }),
      img(entry.thumb),
      h('span', { class: 't', text: entry.title, title: entry.title }),
      h('span', { class: 'd', text: fmtDuration(entry.duration) }));
    li.box = box;
    return li;
  });
  list.append(...rowsEls);

  const refresh = () => {
    const n = selected.size;
    selectAll.checked = n === entries.length;
    selectAll.indeterminate = n > 0 && n < entries.length;
    setText(counter, `${n} de ${entries.length} seleccionadas`);
    setText(addBtn.querySelector('span'), n ? `Añadir ${n}` : 'Elige canciones');
    addBtn.disabled = !n;
  };

  list.addEventListener('click', (event) => {
    const li = event.target.closest('.pl-row');
    if (!li) return;
    const i = Number(li.dataset.i);
    if (selected.has(i)) selected.delete(i); else selected.add(i);
    li.box.checked = selected.has(i);
    li.classList.toggle('is-off', !selected.has(i));
    refresh();
  });
  selectAll.addEventListener('change', () => {
    const on = selectAll.checked;
    rowsEls.forEach((li, i) => {
      if (on) selected.add(i); else selected.delete(i);
      li.box.checked = on;
      li.classList.toggle('is-off', !on);
    });
    refresh();
  });

  const card = h('section', { class: 'pl-card', 'aria-label': `Playlist ${res.title}` },
    h('div', { class: 'pl-head' },
      h('div', { class: 'pl-cover' }, img(entries[0]?.thumb), h('span', { text: String(entries.length) })),
      h('div', null,
        h('h3', { text: res.title, title: res.title }),
        h('p', { text: [res.channel, `${entries.length} videos`, total ? fmtDuration(total) : ''].filter(Boolean).join(' · ') })),
      h('button', {
        class: 'icon-btn ghost sm', type: 'button', 'aria-label': 'Descartar playlist', title: 'Descartar',
        onclick: () => { card.remove(); syncHero(); },
      }, icon('x'))),
    h('div', { class: 'pl-tools' },
      h('label', { class: 'check-label' }, selectAll, 'Todo'),
      counter,
      h('span', { class: 'spacer' }),
      addBtn),
    list);

  addBtn.addEventListener('click', () => {
    const chosen = entries.filter((_, i) => selected.has(i)).map((e) => ({ ...e, playlist: res.title }));
    const { added, dupes } = addItems(chosen);
    const extra = dupes ? ` (${dupes} ya estaban)` : '';
    toast(`${added.length} añadidas de "${shorten(res.title, 36)}"${extra}.`, { type: 'ok' });
    card.remove();
    added.slice(0, 3).forEach(pushRecent);
    syncHero();
  });

  refresh();
  els.playlists.prepend(card);
  syncHero();
}

// ── Recientes ──────────────────────────────────────────────────────────────
function pushRecent(entry) {
  if (!entry) return;
  const existing = els.recentList.querySelector(`[data-key="${CSS.escape(entry.key)}"]`);
  existing?.remove();
  els.recentList.prepend(h('li', { class: 'recent-item', 'data-key': entry.key },
    img(entry.thumb),
    h('div', { style: 'min-width:0' },
      h('div', { class: 't', text: entry.title, title: entry.title }),
      h('div', { class: 's', text: [entry.channel, fmtDuration(entry.duration)].filter(Boolean).join(' · ') })),
    h('span', { class: 'ok' }, icon('check'), 'En la cola')));
  while (els.recentList.children.length > 6) els.recentList.lastElementChild.remove();
  syncHero();
}

function syncHero() {
  const busy = els.playlists.children.length > 0 || els.recentList.children.length > 0;
  els.hero.hidden = busy;
  els.recent.hidden = els.recentList.children.length === 0;
}

// ── Búsqueda ───────────────────────────────────────────────────────────────
function showSearchIntro() {
  els.results.replaceChildren(h('p', { class: 'results-empty', text: 'Busca canciones, artistas o álbumes. Haz clic en un resultado para añadirlo.' }));
}

function skeletonCard() {
  return h('div', { class: 'r-card skeleton', 'aria-hidden': 'true' },
    h('div', { class: 'r-thumb' }), h('div', { class: 'r-title' }), h('div', { class: 'r-sub' }));
}

async function runSearch(query) {
  setMode('search');
  const seq = ++searchSeq;
  els.results.replaceChildren(...Array.from({ length: 12 }, skeletonCard));
  try {
    const { entries } = await api.get('/api/search', { q: query }, { timeout: 35000 });
    if (seq !== searchSeq) return;
    resultsData = new Map(entries.map((e) => [e.key, e]));
    if (!entries.length) {
      els.results.replaceChildren(h('p', { class: 'results-empty', text: `Sin resultados para "${query}".` }));
      return;
    }
    els.results.replaceChildren(...entries.map(resultCard));
    els.body.scrollTop = 0; // resultados nuevos: siempre desde arriba (antes quedaba a media lista)
  } catch (err) {
    if (seq !== searchSeq) return;
    els.results.replaceChildren(h('p', { class: 'results-empty', text: err.message }));
  }
}

function resultCard(entry) {
  const queued = hasKey(entry.key);
  const addIcon = icon(queued ? 'check' : 'plus');
  return h('article', {
    class: `r-card${queued ? ' is-queued' : ''}`, tabindex: '0', role: 'button',
    'data-key': entry.key, 'aria-label': `Añadir ${entry.title}`,
  },
  h('div', { class: 'r-thumb' },
    img(entry.thumb),
    entry.duration ? h('span', { class: 'r-dur', text: fmtDuration(entry.duration) }) : null,
    h('span', { class: 'r-add', 'aria-hidden': 'true' }, addIcon)),
  h('h4', { class: 'r-title', text: entry.title, title: entry.title }),
  h('p', { class: 'r-sub', text: [entry.channel, fmtViews(entry.views)].filter(Boolean).join(' · ') }));
}

function onResultClick(event) {
  const card = event.target.closest('.r-card');
  if (!card || card.classList.contains('skeleton')) return;
  const entry = resultsData.get(card.dataset.key);
  if (!entry) return;
  if (hasKey(entry.key)) { toast('Ya está en tu cola.'); return; }
  addItems([entry]);
  toast(`Añadida: ${shorten(entry.title)}`, { type: 'ok', timeout: 2000 });
}

function syncQueuedMarks() {
  for (const card of els.results.querySelectorAll('.r-card[data-key]')) {
    const queued = hasKey(card.dataset.key);
    if (card.classList.contains('is-queued') === queued) continue;
    card.classList.toggle('is-queued', queued);
    setIcon(card.querySelector('.r-add .i'), queued ? 'check' : 'plus');
  }
}

function shorten(text, max = 48) {
  const value = String(text || '');
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}
