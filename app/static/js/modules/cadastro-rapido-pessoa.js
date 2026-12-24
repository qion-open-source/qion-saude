(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    // Mesmos textos de ROTULOS_MOTIVO (app/services/pessoas_duplicidade.py); guarda em tests/test_rotulos_motivo_duplicidade.py.
    const MOTIVOS = {
        cpf: 'mesmo CPF',
        email: 'mesmo e-mail',
        nome_nascimento: 'mesmo nome e data de nascimento',
        nome: 'mesmo nome',
        telefone_nome: 'mesmo telefone e primeiro nome',
        telefone: 'mesmo telefone',
    };

    // Abre o modal de cadastro rápido de pessoa (#modal-nova-pessoa), limpando
    // o erro e o formulário da execução anterior. Usado por Documentos (editor
    // de documento avulso) e por Mensageria (fila de envio) — ambos incluem
    // partials/modal_nova_pessoa.html.
    function init() {
        const btnNovaPessoa = document.getElementById('btn-nova-pessoa');
        if (!btnNovaPessoa) return;
        btnNovaPessoa.addEventListener('click', () => {
            document.getElementById('modal-np-erro').classList.add('d-none');
            document.getElementById('form-nova-pessoa').reset();
            abrirModal('modal-nova-pessoa');
        });
    }

    function _descrever(c) {
        const partes = [c.nome_completo];
        if (c.data_nascimento) partes.push(c.data_nascimento.slice(0, 10).split('-').reverse().join('/'));
        if (c.paciente_id) partes.push('paciente');
        if (c.usuario_papel) partes.push(`usuário — ${c.usuario_papel}`);
        if (c.responsavel) partes.push('responsável');
        partes.push(c.motivos.map((m) => MOTIVOS[m]).join(', '));
        return partes.join(' · ');
    }

    function _botao(texto, aoClicar) {
        const botao = document.createElement('button');
        botao.type = 'button';
        botao.className = 'btn btn-ghost btn-sm';
        botao.textContent = texto;
        botao.addEventListener('click', aoClicar);
        return botao;
    }

    // Resposta 409 (item 3.2): as candidatas ocupam o lugar da mensagem de erro do modal.
    function _mostrarDuplicadas(erroEl, json, aoConfirmar, aoUsar) {
        erroEl.textContent = json.erro;
        json.possiveis_duplicadas.forEach((c) => {
            const item = document.createElement('div');
            item.className = 'mt-2';
            item.textContent = _descrever(c);
            if (aoUsar && c.paciente_id) item.append(' ', _botao('Usar este paciente', () => aoUsar(c)));
            erroEl.append(item);
        });
        if (json.pode_confirmar) {
            const acao = document.createElement('div');
            acao.className = 'mt-2';
            acao.append(_botao('É outra pessoa — cadastrar mesmo assim', aoConfirmar));
            erroEl.append(acao);
        }
    }

    // Envio dos cadastros rápidos: opcoes = { url, erroId, msgErro, aoSucesso(json), aoUsar(candidata) }.
    function ligarEnvio(form, opcoes) {
        const erroEl = document.getElementById(opcoes.erroId);
        const btnSubmit = form.querySelector('button[type="submit"]');

        function mostrar() {
            erroEl.classList.remove('d-none');
            erroEl.style.display = 'block';
        }

        async function enviar(dados) {
            erroEl.classList.add('d-none');
            erroEl.style.display = '';
            btnSubmit.disabled = true;
            try {
                const resp = await fetch(opcoes.url, { method: 'POST', body: dados });
                const json = await resp.json();
                if (resp.status === 409) {
                    _mostrarDuplicadas(erroEl, json, () => {
                        dados.set('confirmar_nova', '1');
                        enviar(dados);
                    }, opcoes.aoUsar);
                    mostrar();
                    return;
                }
                if (!resp.ok) {
                    erroEl.textContent = json.erro || opcoes.msgErro;
                    mostrar();
                    return;
                }
                opcoes.aoSucesso(json);
            } finally {
                btnSubmit.disabled = false;
            }
        }

        form.addEventListener('submit', (e) => {
            e.preventDefault();
            enviar(new FormData(form));
        });
    }

    QiON.CadastroRapidoPessoa = { init, ligarEnvio };
}());
