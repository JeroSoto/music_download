// Módulo de exploración de música libre de copyright (Royalty Free)
const FREE_MUSIC_CATALOG = [
    {
        id: 'fm-1',
        title: 'Lofi Summer Vibes',
        artist: 'Chillout Master',
        genre: 'Chill',
        duration: '2:45',
        sizeMB: 3.8,
        sampleTag: 'lofi-summer'
    },
    {
        id: 'fm-2',
        title: 'Acoustic Guitar Breeze',
        artist: 'Sunlight Acoustic',
        genre: 'Acoustic',
        duration: '3:10',
        sizeMB: 4.2,
        sampleTag: 'acoustic-breeze'
    },
    {
        id: 'fm-3',
        title: 'Cyberpunk Drive',
        artist: 'Neon Synthwave',
        genre: 'Electronic',
        duration: '3:30',
        sizeMB: 5.1,
        sampleTag: 'cyberpunk-drive'
    },
    {
        id: 'fm-4',
        title: 'Energetic Indie Rock',
        artist: 'Garage Band Pro',
        genre: 'Rock',
        duration: '2:55',
        sizeMB: 4.0,
        sampleTag: 'indie-rock'
    },
    {
        id: 'fm-5',
        title: 'Epic Cinematic Trailer',
        artist: 'Orchestral Universe',
        genre: 'Cinematic',
        duration: '2:15',
        sizeMB: 3.5,
        sampleTag: 'epic-trailer'
    },
    {
        id: 'fm-6',
        title: 'Midnight Coffee Lofi',
        artist: 'Urban Beats',
        genre: 'Chill',
        duration: '3:05',
        sizeMB: 4.4,
        sampleTag: 'midnight-coffee'
    }
];

function renderFreeMusicGrid(query = '', genreFilter = 'all') {
    const gridContainer = document.getElementById('free-music-grid');
    if (!gridContainer) return;
    gridContainer.innerHTML = '';

    const filtered = FREE_MUSIC_CATALOG.filter(track => {
        const matchesQuery = track.title.toLowerCase().includes(query.toLowerCase()) || 
                             track.artist.toLowerCase().includes(query.toLowerCase());
        const matchesGenre = genreFilter === 'all' || track.genre === genreFilter;
        return matchesQuery && matchesGenre;
    });

    if (filtered.length === 0) {
        gridContainer.innerHTML = `<p class="empty-state">No se encontraron canciones libres para ese filtro.</p>`;
        return;
    }

    filtered.forEach(track => {
        const card = document.createElement('div');
        card.className = 'music-card';
        card.innerHTML = `
            <div class="music-card-header">
                <div class="music-cover"><i class="fa-solid fa-music"></i></div>
                <div class="music-info">
                    <h4>${track.title}</h4>
                    <p>${track.artist} • <span class="badge-tag">${track.genre}</span></p>
                </div>
            </div>
            <div style="font-size:12px; color:var(--text-muted); padding:4px 0;"><i class="fa-solid fa-circle-play"></i> Muestra de Audio Libre (${track.duration})</div>
            <button class="btn btn-primary btn-sm btn-block" onclick="addFreeTrackToQueue('${track.id}')">
                <i class="fa-solid fa-plus"></i> Añadir a mi USB (${track.sizeMB} MB)
            </button>
        `;
        gridContainer.appendChild(card);
    });
}
