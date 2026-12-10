// Destino: memorias USB detectadas en vivo, "Esta PC" o una carpeta elegida a mano.

import { api } from './api.js';
import { ACTIVE, emit, setSetting, state } from './store.js';
import { $, debounce, fmtBytes, h, icon, toast } from './util.js';

let els = {};
let knownIds = null;
let centered = null; // destino que ya se mostró centrado en la lista

const norm = (p) => String(p || '').replace(/[\\/]+$/, '').toLowerCase();
const samePath = (a, b) => norm(a) === norm(b);
const driveName = (d) => (d.letter ? `${d.label} (${d.letter})` : d.label);

export function initDest() {
  els = { list: $('#dest-list'), folder: $('#folder-input'), pick: $('#btn-pick-folder') };
  els.folder.value = state.settings.folder ?? '';
  els.folder.addEventListener('input', debounce(() => {
    setSetting('folder', els.folder.value.trim());
    updateInfo();
  }, 250));
  els.pick.addEventListener('click', pickFolder);
  els.list.addEventListener('click', (event) => {
    const opt = event.target.closest('.dest-opt');
    if (opt) select(opt.dataset.path);
  });
  els.list.addEventListener('keydown', onKeys);
  render();
}

/** Llega con cada cambio de unidades (SSE). Auto-selecciona una USB recién conectada. */
export function setDrives(drives) {
  const previous = knownIds;
  state.drives = drives;
  knownIds = new Set(drives.map((d) => d.id));
  const busy = state.queue.some((i) => ACTIVE.has(i.status));

  if (previous) {
    const fresh = drives.filter((d) => !previous.has(d.id));
    const lostCurrent = !isAvailable(state.settings.dest);
    if (fresh.length) {
      const drive = fresh[0];
      const autoPick = !busy || lostCurrent;
      if (autoPick) choose(drive.path);
      toast(`USB conectada: ${driveName(drive)}${autoPick ? ' · ahora es tu destino' : ''}`, { type: 'usb' });
    } else if (lostCurrent && state.settings.dest) {
      choose(state.defaultDir);
      toast('Se desconectó la USB. El destino volvió a Esta PC.', { type: 'error' });
    }
  } else if (!state.settings.destKind || !isAvailable(state.settings.dest)) {
    // Primera vez o la USB de la última sesión ya no está: USB conectada > Esta PC.
    choose(drives[0]?.path || state.defaultDir);
  }
  render();
}

function isAvailable(path) {
  if (!path) return false;
  // Un destino USB solo es válido mientras esa unidad siga conectada.
  if (state.settings.destKind === 'usb') return state.drives.some((d) => samePath(d.path, path));
  return true;
}

function choose(path) {
  const isUsb = state.drives.some((d) => samePath(d.path, path));
  setSetting('destKind', isUsb ? 'usb' : samePath(path, state.defaultDir) ? 'local' : 'custom');
  setSetting('dest', path);
}

function select(path) {
  if (!path) return;
  choose(path);
  render();
}

async function pickFolder() {
  els.pick.disabled = true;
  try {
    const { path } = await api.post('/api/pick-folder', { initial: state.settings.dest }, { timeout: 0 });
    if (path) {
      setSetting('customDir', path);
      select(path);
    }
  } catch (err) {
    toast(err.message, { type: 'error' });
  } finally {
    els.pick.disabled = false;
  }
}

function onKeys(event) {
  if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
  const opts = [...els.list.querySelectorAll('.dest-opt')];
  const i = opts.indexOf(document.activeElement);
  if (i < 0) return;
  event.preventDefault();
  const next = opts[(i + (event.key === 'ArrowDown' ? 1 : -1) + opts.length) % opts.length];
  next.focus();
  select(next.dataset.path);
}

function option({ path, iconName, name, sub, meter, badge }) {
  const checked = samePath(path, state.settings.dest);
  return h('button', {
    class: 'dest-opt', type: 'button', role: 'radio', 'aria-checked': String(checked),
    tabindex: checked ? '0' : '-1', 'data-path': path, title: path,
  },
  h('span', { class: 'dest-ico' }, icon(iconName)),
  h('span', { style: 'min-width:0' },
    h('div', { class: 'dest-name', text: name }),
    h('div', { class: 'dest-sub', text: sub }),
    meter != null
      ? h('div', { class: `dest-meter${meter > 0.95 ? ' full' : ''}` }, h('i', { style: `transform:scaleX(${meter.toFixed(3)})` }))
      : null),
  badge || h('span'));
}

function fsBadge(fs) {
  if (!fs) return null;
  const upper = fs.toUpperCase();
  if (upper === 'NTFS') {
    return h('span', { class: 'badge warn', text: 'NTFS', title: 'Muchos autoestéreos no leen NTFS. Para el auto, formatea la USB en FAT32 o exFAT.' });
  }
  const tip = upper === 'FAT32' ? 'Compatible con casi cualquier auto y reproductor' : 'Compatible con autos y equipos modernos';
  return h('span', { class: 'badge', text: upper, title: tip });
}

function render() {
  if (!els.list) return;
  const opts = state.drives.map((d) => option({
    path: d.path,
    iconName: 'usb',
    name: driveName(d),
    sub: `${fmtBytes(d.free)} libres de ${fmtBytes(d.total)}`,
    meter: d.total ? 1 - d.free / d.total : 0,
    badge: fsBadge(d.fs),
  }));
  if (!state.drives.length) {
    opts.push(h('div', { class: 'dest-wait' },
      h('span', { class: 'dest-ico' }, icon('usb')),
      h('span', null, h('strong', { text: 'Conecta tu memoria USB' }), 'La detecto al instante y la elijo como destino.')));
  }
  if (state.defaultDir) {
    opts.push(option({ path: state.defaultDir, iconName: 'pc', name: 'Esta PC', sub: state.defaultDir }));
  }
  const custom = state.settings.customDir;
  if (custom && !samePath(custom, state.defaultDir) && !state.drives.some((d) => samePath(d.path, custom))) {
    opts.push(option({ path: custom, iconName: 'folder', name: 'Carpeta elegida', sub: custom }));
  }
  els.list.replaceChildren(...opts);
  // En ventanas bajas la lista se desplaza: el destino elegido se muestra al cambiar, pero
  // nunca se le quita la posición al usuario cuando solo se refresca el espacio libre.
  const chosen = els.list.querySelector('[aria-checked="true"]');
  if (chosen && centered !== state.settings.dest && els.list.scrollHeight > els.list.clientHeight) {
    centered = state.settings.dest;
    els.list.scrollTop = Math.max(0, chosen.offsetTop - els.list.offsetTop - (els.list.clientHeight - chosen.offsetHeight) / 2);
  }
  updateInfo();
}

function updateInfo() {
  const path = state.settings.dest;
  const folder = (state.settings.folder || '').trim();
  const drive = state.drives.find((d) => samePath(d.path, path));
  let name = 'Carpeta elegida';
  if (drive) name = driveName(drive);
  else if (samePath(path, state.defaultDir)) name = 'Esta PC';
  const sep = path.includes('/') && !path.includes('\\') ? '/' : '\\';
  const root = path ? (folder ? `${path.replace(/[\\/]+$/, '')}${sep}${folder}` : path) : '';
  state.destInfo = {
    path,
    root,
    name,
    isUsb: !!drive,
    driveId: drive?.id,
    label: path ? `${name}${folder ? ` › ${folder}` : ''}` : '',
  };
  emit('dest', state.destInfo);
}
