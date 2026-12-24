(function () {
    'use strict';

    let _qionDB = null;

    function _abrirDB() {
        if (_qionDB) return Promise.resolve(_qionDB);
        return new Promise((resolve, reject) => {
            const req = indexedDB.open('qion-offline', 1);
            req.onupgradeneeded = (e) => {
                const db = e.target.result;
                if (!db.objectStoreNames.contains('agenda'))    db.createObjectStore('agenda',    { keyPath: 'id' });
                if (!db.objectStoreNames.contains('pacientes')) db.createObjectStore('pacientes', { keyPath: 'id' });
                if (!db.objectStoreNames.contains('meta'))      db.createObjectStore('meta');
            };
            req.onsuccess = (e) => { _qionDB = e.target.result; resolve(_qionDB); };
            req.onerror   = ()  => { reject(req.error); };
        });
    }

    function _salvarStore(storeName, registros) {
        return _abrirDB().then((db) => new Promise((resolve, reject) => {
            const tx    = db.transaction(storeName, 'readwrite');
            const store = tx.objectStore(storeName);
            store.clear();
            registros.forEach((r) => { store.put(r); });
            tx.oncomplete = resolve;
            tx.onerror    = () => { reject(tx.error); };
        }));
    }

    function _salvarMeta(chave, valor) {
        return _abrirDB().then((db) => new Promise((resolve, reject) => {
            const tx = db.transaction('meta', 'readwrite');
            tx.objectStore('meta').put(valor, chave);
            tx.oncomplete = resolve;
            tx.onerror    = () => { reject(tx.error); };
        }));
    }

    function _lerStore(storeName) {
        return _abrirDB().then((db) => new Promise((resolve, reject) => {
            const tx  = db.transaction(storeName, 'readonly');
            const req = tx.objectStore(storeName).getAll();
            req.onsuccess = () => { resolve(req.result || []); };
            req.onerror   = () => { reject(req.error); };
        })).catch(() => []);
    }

    function _lerMeta(chave) {
        return _abrirDB().then((db) => new Promise((resolve, reject) => {
            const tx  = db.transaction('meta', 'readonly');
            const req = tx.objectStore('meta').get(chave);
            req.onsuccess = () => { resolve(req.result ?? null); };
            req.onerror   = () => { reject(req.error); };
        })).catch(() => null);
    }

    function sincronizarCache() {
        if (!navigator.onLine) return;
        Promise.all([
            fetch('/api/agenda-hoje').then((r) => (!r.ok || r.redirected) ? [] : r.json().catch(() => [])),
            fetch('/api/pacientes').then((r)   => (!r.ok || r.redirected) ? [] : r.json().catch(() => [])),
        ]).then((results) => Promise.all([
            _salvarStore('agenda',    results[0]),
            _salvarStore('pacientes', results[1]),
            _salvarMeta('ultima_sync', new Date().toISOString()),
        ])).catch(() => {
            // Falha silenciosa — offline ou sessão não iniciada
        });
    }

    document.addEventListener('DOMContentLoaded', sincronizarCache);
    window.addEventListener('online', sincronizarCache);
    setInterval(sincronizarCache, 5 * 60 * 1000);

    window.qionOffline = { lerStore: _lerStore, lerMeta: _lerMeta };
}());
