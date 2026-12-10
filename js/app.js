// Controlador Principal de la Interfaz (Vanilla JS)
let appState = {
    queue: [],
    selectedFormat: 'mp3',
    currentGenre: 'all'
};

document.addEventListener('DOMContentLoaded', () => {
    initTabs();
    initFormatSelector();
    initYoutubeIngestion();
    initFreeMusicLibrary();
    initZipExporter();
    updateQueueUI();
});

// 1. Manejo de Pestañas
function initTabs() {
    const tabBtns = document.querySelectorAll('.tab-btn');
    tabBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            tabBtns.forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            
            btn.classList.add('active');
            const targetId = btn.getAttribute('data-tab');
            document.getElementById(targetId).classList.add('active');
        });
    });
}

// 2. Selector de Formato MP3/MP4
function initFormatSelector() {
    const radioCards = document.querySelectorAll('.radio-card');
    radioCards.forEach(card => {
        card.addEventListener('click', () => {
            radioCards.forEach(c => c.classList.remove('active'));
            card.classList.add('active');
            const input = card.querySelector('input');
            input.checked = true;
            appState.selectedFormat = input.value;
        });
    });
}

// 3. Ingesta de YouTube
function initYoutubeIngestion() {
    const btnAdd = document.getElementById('btn-add-youtube');
    const urlInput = document.getElementById('youtube-url-input');
    const btnClear = document.getElementById('btn-clear-url');
    const dropZone = document.getElementById('youtube-drop-zone');

    if (btnClear) btnClear.addEventListener('click', () => urlInput.value = '');

    if (btnAdd) {
        btnAdd.addEventListener('click', () => {
            const url = urlInput.value;
            if (!url) {
                showToast('⚠️ Por favor pega un enlace de YouTube primero.');
                return;
            }
            if (!isYouTubeUrl(url)) {
                showToast('❌ Enlace no válido. Asegúrate de incluir youtube.com o youtu.be');
                return;
            }

            const items = parseYouTubeMetaData(url, appState.selectedFormat);
            appState.queue.push(...items);
            urlInput.value = '';
            updateQueueUI();
            showToast(`✅ ¡Añadida(s) ${items.length} canción(es) a la cola!`);
        });
    }

    // Drag & Drop
    if (dropZone) {
        dropZone.addEventListener('dragover', (e) => {
            e.preventDefault();
            dropZone.classList.add('dragover');
        });

        dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));

        dropZone.addEventListener('drop', (e) => {
            e.preventDefault();
            dropZone.classList.remove('dragover');
            const text = e.dataTransfer.getData('text');
            if (text && isYouTubeUrl(text)) {
                const items = parseYouTubeMetaData(text, appState.selectedFormat);
                appState.queue.push(...items);
                updateQueueUI();
                showToast('✅ ¡Enlace soltado y añadido a tu USB!');
            } else {
                showToast('⚠️ Arrastra un enlace válido de YouTube.');
            }
        });
    }
}

// 4. Biblioteca Libre
function initFreeMusicLibrary() {
    renderFreeMusicGrid();

    const searchInput = document.getElementById('library-search-input');
    if (searchInput) {
        searchInput.addEventListener('input', (e) => {
            renderFreeMusicGrid(e.target.value, appState.currentGenre);
        });
    }

    const chips = document.querySelectorAll('.chip');
    chips.forEach(chip => {
        chip.addEventListener('click', () => {
            chips.forEach(c => c.classList.remove('active'));
            chip.classList.add('active');
            appState.currentGenre = chip.getAttribute('data-genre');
            renderFreeMusicGrid(searchInput ? searchInput.value : '', appState.currentGenre);
        });
    });
}

function addFreeTrackToQueue(trackId) {
    const track = FREE_MUSIC_CATALOG.find(t => t.id === trackId);
    if (!track) return;

    appState.queue.push({
        id: 'fm-' + Date.now(),
        title: track.title,
        artist: track.artist,
        source: 'Biblioteca Libre',
        format: 'mp3',
        duration: track.duration,
        sizeMB: track.sizeMB
    });

    updateQueueUI();
    showToast(`🎵 "${track.title}" añadida a la cola USB.`);
}

// 5. Actualización de UI de la Cola
function updateQueueUI() {
    const countBadge = document.getElementById('queue-count');
    const queueContainer = document.getElementById('queue-list-container');
    const emptyMsg = document.getElementById('empty-queue-msg');
    const summaryTracks = document.getElementById('summary-total-tracks');
    const summarySize = document.getElementById('summary-total-size');

    if (countBadge) countBadge.textContent = appState.queue.length;
    if (summaryTracks) summaryTracks.textContent = appState.queue.length;

    const totalSize = appState.queue.reduce((acc, cur) => acc + cur.sizeMB, 0).toFixed(1);
    if (summarySize) summarySize.textContent = `${totalSize} MB`;

    if (!queueContainer) return;

    if (appState.queue.length === 0) {
        if (emptyMsg) emptyMsg.classList.remove('hidden');
        queueContainer.innerHTML = '';
        if (emptyMsg) queueContainer.appendChild(emptyMsg);
        return;
    }

    if (emptyMsg) emptyMsg.classList.add('hidden');
    queueContainer.innerHTML = '';

    appState.queue.forEach((item, index) => {
        const itemEl = document.createElement('div');
        itemEl.className = 'queue-item';
        itemEl.innerHTML = `
            <div class="queue-item-info">
                <i class="fa-solid ${item.format === 'mp4' ? 'fa-file-video' : 'fa-file-audio'} queue-item-icon"></i>
                <div>
                    <strong>${item.title}</strong>
                    <div style="font-size:12px; color:var(--text-muted)">
                        ${item.artist} • ${item.duration} • ${item.sizeMB} MB 
                        <span class="queue-tag ${item.format}">${item.format.toUpperCase()}</span>
                    </div>
                </div>
            </div>
            <button class="btn-icon" onclick="removeQueueItem(${index})" title="Eliminar"><i class="fa-solid fa-trash"></i></button>
        `;
        queueContainer.appendChild(itemEl);
    });
}

function removeQueueItem(index) {
    appState.queue.splice(index, 1);
    updateQueueUI();
}

function initZipExporter() {
    const clearBtn = document.getElementById('btn-clear-queue');
    if (clearBtn) {
        clearBtn.addEventListener('click', () => {
            appState.queue = [];
            updateQueueUI();
            showToast('🗑️ Cola vaciada.');
        });
    }

    const downloadBtn = document.getElementById('btn-download-zip');
    if (downloadBtn) {
        downloadBtn.addEventListener('click', async () => {
            if (appState.queue.length === 0) {
                showToast('⚠️ La cola está vacía. Añade canciones antes de exportar.');
                return;
            }

            const filenameInput = document.getElementById('zip-filename-input').value || 'Mis_Canciones_USB.zip';
            const progressContainer = document.getElementById('progress-container');
            const progressFill = document.getElementById('progress-bar-fill');
            const progressText = document.getElementById('progress-status-text');
            const progressPct = document.getElementById('progress-percentage');

            if (progressContainer) progressContainer.classList.remove('hidden');

            try {
                await createUsbZipPackage(appState.queue, filenameInput, (pct, status) => {
                    if (progressFill) progressFill.style.width = `${pct}%`;
                    if (progressPct) progressPct.textContent = `${pct}%`;
                    if (progressText) progressText.textContent = status;
                });
                showToast('🎉 ¡Descarga iniciada! Listo para guardar en tu USB.');
            } catch (err) {
                showToast(`❌ Error: ${err.message}`);
            }

            setTimeout(() => {
                if (progressContainer) progressContainer.classList.add('hidden');
            }, 3500);
        });
    }
}

// Toast Notifier
function showToast(message) {
    const container = document.getElementById('toast-container');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.innerHTML = message;
    container.appendChild(toast);
    setTimeout(() => {
        toast.remove();
    }, 3500);
}
