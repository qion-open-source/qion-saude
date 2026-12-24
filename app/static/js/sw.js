const SHELL_V = 'v23';
const SHELL_CACHE = `qion-shell-${SHELL_V}`;
const PAGES_CACHE = `qion-pages-${SHELL_V}`;
const LIMITE_ESTATICO_MS = 8000;

const SHELL_ASSETS = [
    '/offline',
    '/static/css/tokens.css',
    '/static/css/components.css',
    '/static/css/layout.css',
    '/static/css/forms.css',
    '/static/css/tables.css',
    '/static/css/sidebar.css',
    '/static/css/utilities.css',
    '/static/js/qion.js',
    '/static/js/modules/constants.js',
    '/static/js/modules/format.js',
    '/static/js/modules/ui.js',
    '/static/js/modules/filtro-chips.js',
    '/static/js/modules/forms.js',
    '/static/js/modules/validation.js',
    '/static/js/modules/htmx.js',
    '/static/js/modules/acoes.js',
    '/static/js/offline-cache.js',
    '/static/js/sw-register.js',
    '/static/js/pages/servico-autocomplete.js',
    '/static/js/pages/offline.js',
    '/static/css/offline.css',
    '/static/img/marca/favicon.png',
    '/static/img/marca/icone.png',
    '/static/vendor/fullcalendar/index.global.min.js',
];

self.addEventListener('install', event => {
    event.waitUntil((async () => {
        const cache = await caches.open(SHELL_CACHE);
        await cache.addAll(SHELL_ASSETS);
    })());
    self.skipWaiting();
});

self.addEventListener('activate', event => {
    event.waitUntil((async () => {
        const keys = await caches.keys();
        await Promise.all(
            keys
                .filter(k => k !== SHELL_CACHE && k !== PAGES_CACHE)
                .map(k => caches.delete(k))
        );
        await self.clients.claim();
        // Força reload de clientes presos na página offline (race condition de startup)
        const clients = await self.clients.matchAll({ type: 'window' });
        for (const client of clients) {
            const pathname = new URL(client.url).pathname;
            if (pathname === '/' || pathname === '/offline') {
                client.navigate(client.url);
            }
        }
    })());
});

self.addEventListener('fetch', event => {
    const req = event.request;
    if (req.method !== 'GET') return;

    const url = new URL(req.url);

    if (url.origin !== location.origin) return;

    // Endpoints JSON da API: network-only (alimentam o IndexedDB via offline-cache.js)
    if (url.pathname.startsWith('/api/')) return;

    // Rotas de autenticação: sempre da rede, nunca cacheadas
    if (url.pathname.startsWith('/identity/')) return;

    // Contador de não lidas do WhatsApp: sempre da rede (número velho ou aviso offline no menu confundem)
    if (url.pathname === '/mensageria/chat/nao-lidas') return;
    // Áudio e vídeo vêm em pedaços (Range/206, que o cache recusa) e mídia de paciente não fica no navegador
    if (url.pathname.startsWith('/mensageria/chat/midia/')) return;
    // Anexos de paciente e de atendimento: vídeo vem em pedaços (Range/206) e arquivo clínico não fica no navegador
    if (/^\/(pacientes|atendimento)\/\d+\/anexos\/\d+\/(preview|baixar)$/.test(url.pathname)) return;

    // Estáticos, páginas e parciais HTMX: network-first; o cache guarda só páginas inteiras e estáticos
    event.respondWith(networkFirstWithFallback(req));
});

async function networkFirstWithFallback(req) {
    const isHtmx = req.headers.get('HX-Request') === 'true';
    const estatico = new URL(req.url).pathname.startsWith('/static/');
    try {
        const ctrl = new AbortController();
        // Página de dados lenta não é sinal de offline: só assets estáticos têm limite de tempo
        const tid = estatico ? setTimeout(() => ctrl.abort(), LIMITE_ESTATICO_MS) : null;
        // Opções no fetch trocam o modo navigate por same-origin, e o servidor responderia o erro em JSON
        const response = estatico ? await fetch(req, { signal: ctrl.signal }) : await fetch(req);
        clearTimeout(tid);
        // Só página inteira e estático ficam no navegador: parcial, JSON e PDF trazem dado de paciente (3.39, 24.111)
        if (response.ok && !isHtmx && (estatico || ehPaginaHtml(response))) {
            (await caches.open(PAGES_CACHE)).put(req, response.clone());
        }
        return response;
    } catch {
        // Parcial nunca lê o cache: ele só tem páginas inteiras, que não cabem no alvo da parcial
        const cached = isHtmx ? undefined : await caches.match(req);
        if (cached) return estatico ? cached : marcarCopiaGuardada(cached);

        if (isHtmx) {
            return new Response(
                '<div style="padding:.75rem 1rem;background:#fef3c7;color:#92400e;border-radius:4px;font-size:.85rem">'
                + 'Sem conexão — esta seção não está disponível offline.</div>',
                { headers: { 'Content-Type': 'text/html; charset=utf-8' } }
            );
        }
        const offlineShell = await caches.match('/offline');
        if (offlineShell) return offlineShell;

        // Último recurso: /offline não está em cache (ex.: primeira execução
        // antes de o install concluir). Garante um Response válido em vez de
        // permitir que o navegador exiba seu próprio ERR_FAILED.
        return new Response(
            '<!DOCTYPE html><html lang="pt-BR"><head><meta charset="UTF-8">'
            + '<title>Sem conexão</title></head><body style="font-family:sans-serif;'
            + 'padding:2rem;text-align:center;color:#374151">'
            + '<h1>O sistema está iniciando ou está offline</h1>'
            + '<p>Aguarde alguns segundos e recarregue a página.</p>'
            + '</body></html>',
            { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } }
        );
    }
}

function ehPaginaHtml(response) {
    return (response.headers.get('Content-Type') || '').startsWith('text/html');
}

async function marcarCopiaGuardada(cached) {
    const quando = new Date(cached.headers.get('Date') || '');
    const origem = isNaN(quando)
        ? 'de uma visita anterior'
        : `de ${quando.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })}`;
    const texto = `Sem resposta do servidor. Esta é uma cópia guardada ${origem} e pode estar desatualizada.`
        + ' Recarregue a página para tentar de novo.';
    const headers = new Headers(cached.headers);
    headers.delete('Content-Length');
    let corpo = await cached.text();
    const aviso = `<div class="alert alert-warning" role="status">${texto}</div>`;
    const ancora = /<main\b[^>]*>/i.test(corpo) ? /<main\b[^>]*>/i : /<body\b[^>]*>/i;
    corpo = ancora.test(corpo) ? corpo.replace(ancora, m => m + aviso) : aviso + corpo;
    return new Response(corpo, { status: cached.status, statusText: cached.statusText, headers });
}
