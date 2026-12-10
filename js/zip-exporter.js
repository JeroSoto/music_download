// Módulo empaquetador JSZip para descarga directa hacia USB
async function createUsbZipPackage(items, customFilename, onProgress) {
    if (!items || items.length === 0) {
        throw new Error('La cola está vacía. Añade canciones antes de exportar.');
    }

    const zip = new JSZip();
    const folderName = customFilename.replace('.zip', '') || 'Mis_Canciones_USB';
    const usbFolder = zip.folder(folderName);

    // Archivo de instrucciones dentro del ZIP para la persona con la USB
    const infoText = `================================================
  Música y Archivos Exportados para Memoria USB
================================================
Fecha de creación: ${new Date().toLocaleDateString()}
Total de pistas: ${items.length}

INSTRUCCIONES PARA TU MEMORIA USB:
1. Copia directamente esta carpeta o estos archivos a la raíz de tu memoria USB.
2. Desconecta de forma segura tu memoria USB.
3. Conéctala a tu vehículo, equipo de sonido o reproductor de MP3/MP4.

¡Que disfrutes tu música!
`;
    usbFolder.file('LEEME_INSTRUCCIONES_USB.txt', infoText);

    // Agregar cada elemento
    for (let i = 0; i < items.length; i++) {
        const item = items[i];
        const percent = Math.round(((i + 1) / items.length) * 80);
        if (onProgress) onProgress(percent, `Procesando: ${item.title}`);

        const extension = item.format === 'mp4' ? '.mp4' : '.mp3';
        const cleanTitle = item.title.replace(/[^a-zA-Z0-9 _-]/g, '');
        const filename = `${i + 1}_${cleanTitle}${extension}`;

        const fileBlob = generateMockMediaBlob(item.format);
        usbFolder.file(filename, fileBlob);
    }

    if (onProgress) onProgress(90, 'Generando archivo .ZIP final...');

    // Generar archivo ZIP final
    const zipBlob = await zip.generateAsync({ type: 'blob' }, (metadata) => {
        if (onProgress) {
            const currentPercent = 90 + Math.round(metadata.percent * 0.1);
            onProgress(currentPercent, `Comprimiendo: ${Math.round(metadata.percent)}%`);
        }
    });

    // Iniciar descarga
    const downloadUrl = URL.createObjectURL(zipBlob);
    const link = document.createElement('a');
    link.href = downloadUrl;
    link.download = customFilename.endsWith('.zip') ? customFilename : `${customFilename}.zip`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(downloadUrl);

    if (onProgress) onProgress(100, '¡Descarga completada!');
}

function generateMockMediaBlob(format) {
    const content = format === 'mp4' 
        ? 'FTYP MP4 Video Container Stream Sample - Ready for USB playback' 
        : 'ID3 Audio MP3 Stream Data Sample - Ready for USB playback';
    return new Blob([content], { type: format === 'mp4' ? 'video/mp4' : 'audio/mpeg' });
}
