(function () {
    'use strict';
    if ('serviceWorker' in navigator) {
        navigator.serviceWorker.register('/sw.js').catch((e) => {
            console.warn('[QiON] falha ao registrar service worker:', e);
        });
    }
    window.addEventListener('offline', function () {
        document.getElementById('offline-bar').style.display = 'block';
    });
    window.addEventListener('online', function () {
        document.getElementById('offline-bar').style.display = 'none';
    });
}());
