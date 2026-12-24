(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    // ── Autocomplete pessoa / responsável ─────────────────────────────────────

    function selecionarResponsavel(btn) {
        const form    = btn.closest('form');
        // Item 25.6: a busca do profissional traz sem CPF quem ele não atende; aí o campo mostra só o nome.
        const cpf = QiON.Format.fmtCpf(btn.dataset.cpf);
        const display = cpf ? `${btn.dataset.nome}  —  ${cpf}` : btn.dataset.nome;

        // Contexto: form de responsáveis (campo [name="pessoa_id"])
        // Form com #pessoa-existente-id (paciente, convite) segue o ramo de baixo, mesmo com name="pessoa_id".
        const idField = form && !form.querySelector('#pessoa-existente-id') && form.querySelector('[name="pessoa_id"]');
        if (idField) {
            idField.value = btn.dataset.id;
            const sf   = form.querySelector('[data-resp-search]');
            if (sf) sf.value = display;
            const rd   = document.getElementById('resp-resultados');
            if (rd) rd.innerHTML = '';
            const hint = form.querySelector('[data-resp-hint]');
            if (hint) hint.style.display = 'none';
            return;
        }

        // Contexto: form de paciente (campo pessoa_id_existente)
        const pessoaId = document.getElementById('pessoa-existente-id');
        if (pessoaId) pessoaId.value = btn.dataset.id;
        const sf2  = document.querySelector('[data-pessoa-search]');
        if (sf2) sf2.value = display;
        const rd2  = document.getElementById('pessoa-resultados');
        if (rd2) rd2.innerHTML = '';
        const secao = document.getElementById('secao-nova-pessoa');
        if (secao) {
            secao.style.display = 'none';
            secao.querySelectorAll('[required]').forEach((campo) => {
                campo.required = false;
                campo.dataset.eraObrigatorio = '1';
            });
        }
    }

    // Item 3.7: o botão de limpar (data-clear) dispara o 'input' no campo oculto do id, não na busca.
    document.addEventListener('input', (e) => {
        const { id, value, form } = e.target;
        if (id !== 'pessoa-existente-busca' && !(id === 'pessoa-existente-id' && !value)) return;
        const idField = form && form.querySelector('#pessoa-existente-id');
        if (!idField) return;
        idField.value = '';
        const secao = form.querySelector('#secao-nova-pessoa');
        if (!secao) return;
        secao.classList.remove('hidden');
        secao.style.display = '';
        secao.querySelectorAll('#nome_completo, #data_nascimento, #sexo, [data-era-obrigatorio]')
            .forEach((campo) => { campo.required = true; });
    });

    // Item 3.13: só a digitação dispara 'input' na busca; o JS que escreve o texto escolhido não dispara.
    document.addEventListener('input', (e) => {
        const seletor = e.target.dataset && e.target.dataset.escolhaId;
        const idField = seletor && document.querySelector(seletor);
        if (!idField || !idField.value) return;
        idField.value = '';
        if (idField.hasAttribute('hx-get')) htmx.trigger(idField, 'change');
    });

    // ── Autocomplete profissional responsável (documentos/mensageria) ──────────

    function selecionarProfissionalResponsavel(btn) {
        const form    = btn.closest('form');
        const display = btn.dataset.identidade ? `${btn.dataset.nome} — ${btn.dataset.identidade}` : btn.dataset.nome;

        const idField = form && form.querySelector('[name="usuario_id_responsavel"]');
        if (idField) idField.value = btn.dataset.id;
        const sf = form && form.querySelector('#profissional-busca');
        if (sf) sf.value = display;
        const rd = document.getElementById('profissional-resultados');
        if (rd) rd.innerHTML = '';
    }

    // ── Autocomplete filtro de auditoria ────────────────────────────────────────

    function selecionarUsuarioMapeamento(btn) {
        const idx = btn.dataset.idx;
        const idField = document.getElementById(`mapeamento-usuario-id-${idx}`);
        const buscaField = document.getElementById(`mapeamento-busca-${idx}`);
        const resultados = document.getElementById(`mapeamento-resultados-${idx}`);
        if (idField) idField.value = btn.dataset.id;
        if (buscaField) buscaField.value = btn.dataset.nome;
        if (resultados) resultados.innerHTML = '';
    }

    function selecionarUsuarioFiltroAuditoria(btn) {
        const idField = document.getElementById('filtro-usuario-id');
        const buscaField = document.getElementById('filtro-usuario-busca');
        if (!idField || !buscaField) return;
        idField.value = btn.dataset.id;
        buscaField.value = btn.dataset.nome;
        const rd = document.getElementById('filtro-usuario-resultados');
        if (rd) rd.innerHTML = '';
        htmx.trigger(idField, 'change');
    }

    function selecionarCategoriaFiltroPops(btn) {
        const idField = document.getElementById('filtro-categoria-id');
        const buscaField = document.getElementById('filtro-categoria-busca');
        if (!idField || !buscaField) return;
        idField.value = btn.dataset.id;
        buscaField.value = btn.dataset.nome;
        const rd = document.getElementById('filtro-categoria-resultados');
        if (rd) rd.innerHTML = '';
        htmx.trigger(idField, 'change');
    }

    function selecionarOrgaoFiltroPops(btn) {
        const idField = document.getElementById('filtro-orgao-id');
        const buscaField = document.getElementById('filtro-orgao-busca');
        if (!idField || !buscaField) return;
        idField.value = btn.dataset.valor;
        buscaField.value = btn.dataset.valor;
        const rd = document.getElementById('filtro-orgao-resultados');
        if (rd) rd.innerHTML = '';
        htmx.trigger(idField, 'change');
    }

    function selecionarOperadoraLote(btn) {
        const idField = document.getElementById('operadora_id');
        const buscaField = document.getElementById('operadora-busca');
        if (!idField || !buscaField) return;
        idField.value = btn.dataset.id;
        buscaField.value = btn.dataset.nome;
        const rd = document.getElementById('operadora-resultados');
        if (rd) rd.innerHTML = '';
        htmx.trigger(idField, 'change');
    }

    function selecionarCategoriaTransacao(btn) {
        const idField = document.getElementById('categoria_id');
        const buscaField = document.getElementById('categoria_id-busca');
        if (!idField || !buscaField) return;
        idField.value = btn.dataset.id;
        buscaField.value = btn.dataset.nome;
        const rd = document.getElementById('categoria_id-resultados');
        if (rd) rd.innerHTML = '';
        if (idField.hasAttribute('hx-get')) {
            htmx.trigger(idField, 'change');
        }
    }

    // ── CEP / ViaCEP ──────────────────────────────────────────────────────────

    function _setField(form, name, val) {
        if (!form || !val) return;
        const el = form.querySelector(`[name="${name}"]`);
        if (el) el.value = el.hasAttribute('data-uppercase') ? val.toUpperCase() : val;
    }

    function _setEstadoSelect(form, uf) {
        if (!form || !uf) return;
        const sel = form.querySelector('[name="estado"]');
        if (sel) sel.value = uf;
    }

    function _initCEP() {
        document.querySelectorAll('[data-cep]').forEach((el) => {
            let cepController = null;
            el.addEventListener('change', () => {
                const cep = el.value.replace(/\D/g, '');
                if (cep.length !== 8) return;
                if (cepController) cepController.abort();
                cepController = new AbortController();
                fetch(`https://viacep.com.br/ws/${cep}/json/`, { signal: cepController.signal })
                    .then((r) => {
                        if (!r.ok) throw new Error('cep-indisponivel');
                        return r.json();
                    })
                    .then((d) => {
                        if (d.erro) return;
                        const form = el.closest('form');
                        _setField(form, 'logradouro', d.logradouro);
                        _setField(form, 'bairro', d.bairro);
                        _setField(form, 'cidade', d.localidade);
                        _setEstadoSelect(form, d.uf);
                    })
                    .catch(() => {});  // noqa: J15 — o CEP pelo ViaCEP é só ajuda; sem resposta, digita-se o endereço
            });
        });
    }

    // ── Campos uppercase ──────────────────────────────────────────────────────

    function _initUppercaseFields() {
        document.querySelectorAll('[data-uppercase]').forEach((el) => {
            el.addEventListener('input', () => {
                const pos = el.selectionStart;
                el.value  = el.value.toUpperCase();
                el.setSelectionRange(pos, pos);
            });
        });
    }

    // ── Máscaras de input ─────────────────────────────────────────────────────

    function _initMasks() {
        document.querySelectorAll('[data-mask-cnpj]').forEach((el) => {
            const d0 = el.value.replace(/\D/g, '');
            if (d0.length === 14) el.value = QiON.Format.fmtCnpj(d0);
            el.addEventListener('input', () => { el.value = QiON.Format.fmtCnpj(el.value); });
        });

        document.querySelectorAll('[data-validate="cpf"]').forEach((el) => {
            const d0 = el.value.replace(/\D/g, '').slice(0, 11);
            if (d0.length === 11) {
                el.value = `${d0.slice(0, 3)}.${d0.slice(3, 6)}.${d0.slice(6, 9)}-${d0.slice(9)}`;
            }
            QiON.Validation.mascaraCPF(el);
        });

        document.querySelectorAll('[data-format-phone]').forEach((el) => {
            QiON.Validation.mascaraTelefone(el);
        });

        document.querySelectorAll('[data-cep]').forEach((el) => {
            el.addEventListener('input', () => {
                const d = el.value.replace(/\D/g, '').slice(0, 8);
                el.value = d.length > 5 ? `${d.slice(0, 5)}-${d.slice(5)}` : d;
            });
        });
    }

    // ── Formatação de telefone ao carregar ────────────────────────────────────

    function _formatarTelefones() {
        document.querySelectorAll('[data-format-phone]').forEach((el) => {
            el.value = QiON.Format.fmtTelefone(el.value);
        });
    }

    // ── Dropzone de arquivo único (data-dropzone-single) ─────────────────────

    function _algumArquivo(form) {
        return !!form && [...form.querySelectorAll('input[type="file"]')].some((i) => i.files.length > 0);
    }

    function _initDropzoneSingle() {
        document.querySelectorAll('[data-dropzone-single]').forEach((dropzone) => {
            const inputId   = dropzone.getAttribute('for');
            const fileInput = document.getElementById(inputId);
            const nomeId    = dropzone.getAttribute('data-dropzone-nome');
            const nomeEl    = nomeId ? document.getElementById(nomeId) : null;
            const btnId     = dropzone.getAttribute('data-dropzone-btn');
            const btnEnviar = btnId ? document.getElementById(btnId) : null;
            const maxBytes  = Number(dropzone.getAttribute('data-dropzone-max-bytes')) || 0;
            if (!fileInput) return;
            let aviso = null;

            // Item 24.106: o limite é o do servidor (data-dropzone-max-bytes); o arquivo maior nem chega a ser enviado.
            function avisar(texto) {
                if (!aviso && !texto) return;
                if (!aviso) {
                    aviso = document.createElement('div');
                    aviso.setAttribute('role', 'alert');
                    fileInput.insertAdjacentElement('afterend', aviso);
                }
                aviso.className = texto ? 'alert alert-error mt-2' : 'd-none';
                aviso.textContent = texto;
            }

            function setArquivo(file) {
                if (maxBytes && file.size > maxBytes) {
                    fileInput.value = '';
                    if (nomeEl) { nomeEl.textContent = ''; nomeEl.classList.add('d-none'); }
                    if (btnEnviar) btnEnviar.disabled = !_algumArquivo(fileInput.form);
                    avisar(`"${file.name}" tem ${QiON.Format.fmtMbParaCima(file.size)} e passa do limite de `
                        + `${QiON.Format.fmtMbParaBaixo(maxBytes)}. Escolha um arquivo menor. Nada foi enviado.`);
                    return;
                }
                avisar('');
                if (nomeEl) { nomeEl.textContent = file.name; nomeEl.classList.remove('d-none'); }
                if (btnEnviar) btnEnviar.disabled = false;
            }

            dropzone.addEventListener('dragover', (e) => { e.preventDefault(); dropzone.classList.add('drag-over'); });
            dropzone.addEventListener('dragleave', () => { dropzone.classList.remove('drag-over'); });
            dropzone.addEventListener('drop', (e) => {
                e.preventDefault();
                dropzone.classList.remove('drag-over');
                const file = e.dataTransfer.files[0];
                if (file) { const dt = new DataTransfer(); dt.items.add(file); fileInput.files = dt.files; setArquivo(file); }
            });
            dropzone.addEventListener('click', (e) => { if (!e.target.closest('label')) fileInput.click(); });
            fileInput.addEventListener('change', () => { if (fileInput.files[0]) setArquivo(fileInput.files[0]); });
        });
    }

    // ── Limpar campo(s) de busca/filtro (hook canônico data-clear) ───────────
    // Substitui onclick inline nas listas; reutilizável em qualquer lista.
    // data-clear aceita múltiplos seletores separados por vírgula -- todos são
    // limpos, e o HTMX é redisparado a partir do último campo cujo hx-trigger
    // NÃO contenha "changed" (varrendo de trás para frente); se todos tiverem
    // "changed", cai no último campo. Isso evita que a guarda interna do HTMX
    // (compara valor atual x anterior do campo) descarte o disparo quando o
    // último campo da lista já estava vazio antes do clique. Disparamos os 2
    // eventos (input/change): cada campo só reage ao que o seu próprio
    // hx-trigger escuta, o outro é ignorado sem efeito colateral.
    // data-clear-chips (opcional) aponta para o form de QiON.FiltroChips.

    document.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-clear]');
        if (!btn) return;
        const seletores = btn.dataset.clear.split(',').map((s) => s.trim()).filter(Boolean);
        const campos = seletores.map((sel) => document.querySelector(sel)).filter(Boolean);
        if (!campos.length) return;
        campos.forEach((campo) => { campo.value = ''; });
        if (btn.dataset.clearChips) QiON.FiltroChips.limpar(btn.dataset.clearChips);
        const semChangedGuard = campos.slice().reverse().find((c) => {
            const trig = c.getAttribute('hx-trigger') || '';
            return !/\bchanged\b/.test(trig);
        });
        const gatilho = semChangedGuard || campos[campos.length - 1];
        gatilho.focus();
        htmx.trigger(gatilho, 'input');
        htmx.trigger(gatilho, 'change');
    });

    // ── Bootstrap ─────────────────────────────────────────────────────────────

    document.addEventListener('DOMContentLoaded', () => {
        _initCEP();
        _formatarTelefones();
        _initMasks();
        _initUppercaseFields();
        _initDropzoneSingle();
    });

    // ── Namespace público ─────────────────────────────────────────────────────

    QiON.Forms = {
        selecionarResponsavel,
        selecionarProfissionalResponsavel,
        selecionarUsuarioFiltroAuditoria,
        selecionarUsuarioMapeamento,
        selecionarOperadoraLote,
        selecionarCategoriaTransacao,
        selecionarCategoriaFiltroPops,
        selecionarOrgaoFiltroPops,
    };

    // Aliases globais — preservam chamadas em templates
    window.selecionarResponsavel = selecionarResponsavel;
    window.selecionarProfissionalResponsavel = selecionarProfissionalResponsavel;
    window.selecionarUsuarioFiltroAuditoria = selecionarUsuarioFiltroAuditoria;
    window.selecionarUsuarioMapeamento = selecionarUsuarioMapeamento;
    window.selecionarOperadoraLote = selecionarOperadoraLote;
    window.selecionarCategoriaTransacao = selecionarCategoriaTransacao;
    window.selecionarCategoriaFiltroPops = selecionarCategoriaFiltroPops;
    window.selecionarOrgaoFiltroPops = selecionarOrgaoFiltroPops;
}());
