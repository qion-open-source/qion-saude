(function () {
    'use strict';

    const QiON = window.QiON || (window.QiON = {});

    // Constantes compartilhadas entre 2+ módulos/páginas — fonte única (J14).
    // Carrega logo após qion.js, antes dos demais módulos (ver base.html e
    // docs/js_architecture.md § 2).
    QiON.constants = {
        // Rotas / URLs
        URL_ATENDIMENTO: '/atendimento',
        URL_PESSOAS: '/pessoas/',
        URL_PESSOA_NOVA_INLINE: '/pessoas/novo-inline',
        URL_OPTIN_WIDGET_SUFIXO: '/optin-widget?inline=true',
        URL_ATENDIMENTO_PACIENTES_BUSCAR: '/atendimento/pacientes/buscar',
        URL_REABRIR_SUFIXO: '/reabrir',
        URL_REMOVER_SUFIXO: '/remover',
        URL_STATUS_SUFIXO: '/status',

        // Nome de erro nativo (fetch abortado)
        ERRO_ABORT: 'AbortError',

        // Ids de container de mensagem de erro
        ID_ERRO_CONTEUDO: 'erro-conteudo',
        ID_ERRO_PESSOA: 'erro-pessoa',

        // Mensagens ao usuário
        MSG_ERRO_CONEXAO: 'Erro de conexão. Tente novamente.',
        MSG_ERRO_REDE: 'Erro de rede. Tente novamente.',
        MSG_ERRO_FINALIZAR_ATENDIMENTO: 'Não foi possível finalizar o atendimento.',
        MSG_ERRO_CADASTRAR_PESSOA: 'Erro ao cadastrar pessoa.',
        MSG_ERRO_COPIAR: 'Não foi possível copiar. Copie manualmente.',
        MSG_CONTEUDO_OBRIGATORIO: 'O conteúdo é obrigatório.',
    };
}());
