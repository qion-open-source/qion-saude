(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    function escapeHtml(s) {
        return String(s || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function fmtCpf(cpf) {
        const d = (cpf || '').replace(/\D/g, '');
        return d.length === 11
            ? `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6, 9)}-${d.slice(9)}`
            : cpf || '';
    }

    function fmtCnpj(v) {
        const d = v.replace(/\D/g, '').slice(0, 14);
        if (d.length > 12) return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`;
        if (d.length > 8)  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8)}`;
        if (d.length > 5)  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5)}`;
        if (d.length > 2)  return `${d.slice(0, 2)}.${d.slice(2)}`;
        return d;
    }

    function fmtTelefone(tel) {
        if (!tel) return '';
        if (tel.startsWith('+') && !tel.startsWith('+55')) return tel;
        let d = tel.replace(/\D/g, '');
        if (d.slice(0, 2) === '55' && d.length > 11) d = d.slice(2);
        if (d.length === 11) return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
        if (d.length === 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
        return tel;
    }

    // Item 24.147: com uma casa, 1 byte acima do limite saía como "tem 20 MB" contra "limite de 20 MB". Na
    // segunda casa o tamanho sobe e o limite desce, e os dois nunca saem iguais; MB é potência de 2, então a
    // conta em centésimos é exata.
    const _BYTES_MB = 1024 * 1024;

    function _mbEmCentesimos(bytes, arredondar) {
        return arredondar((bytes * 100) / _BYTES_MB) / 100;
    }

    function fmtMbParaCima(bytes) {
        return _mbEmCentesimos(bytes, Math.ceil).toLocaleString('pt-BR', { maximumFractionDigits: 2 }) + ' MB';
    }

    function fmtMbParaBaixo(bytes) {
        return _mbEmCentesimos(bytes, Math.floor).toLocaleString('pt-BR', { maximumFractionDigits: 2 }) + ' MB';
    }

    QiON.Format = { escapeHtml, fmtCpf, fmtCnpj, fmtTelefone, fmtMbParaCima, fmtMbParaBaixo };

    // Aliases globais — preservam chamadas diretas em templates inline
    window.escapeHtml = escapeHtml;
    window.fmtCpf     = fmtCpf;
}());
