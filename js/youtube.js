// Módulo de ingesta y validación de URLs de YouTube
function isYouTubeUrl(url) {
    if (!url) return false;
    const cleanUrl = url.trim().toLowerCase();
    return cleanUrl.includes('youtube.com') || cleanUrl.includes('youtu.be');
}

function parseYouTubeMetaData(url, format = 'mp3') {
    const cleanUrl = url.trim();
    const isPlaylist = cleanUrl.includes('list=');
    
    if (isPlaylist) {
        return [
            {
                id: 'yt-' + Date.now() + '-1',
                title: 'YouTube Playlist Track 01 - Summer Hit',
                artist: 'YouTube Channel',
                source: 'YouTube Playlist',
                format: format,
                duration: '3:40',
                sizeMB: format === 'mp3' ? 4.5 : 22.0,
                url: cleanUrl
            },
            {
                id: 'yt-' + Date.now() + '-2',
                title: 'YouTube Playlist Track 02 - Acoustic Vibe',
                artist: 'YouTube Channel',
                source: 'YouTube Playlist',
                format: format,
                duration: '4:12',
                sizeMB: format === 'mp3' ? 5.2 : 28.5,
                url: cleanUrl
            }
        ];
    }

    let extractedTitle = 'YouTube Track ' + Math.floor(Math.random() * 8999 + 1000);
    if (cleanUrl.includes('v=')) {
        const vId = cleanUrl.split('v=')[1].split('&')[0];
        extractedTitle = `YouTube Music Video (${vId.substring(0, 6)})`;
    }

    return [{
        id: 'yt-' + Date.now(),
        title: extractedTitle,
        artist: 'Artista YouTube',
        source: 'YouTube Direct',
        format: format,
        duration: '3:30',
        sizeMB: format === 'mp3' ? 4.2 : 18.0,
        url: cleanUrl
    }];
}
