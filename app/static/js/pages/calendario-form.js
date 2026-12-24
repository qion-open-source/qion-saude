(function () {
    'use strict';

    function cal_atualizarCampos() {
        const tipo        = document.getElementById('tipo').value;
        const groupData   = document.getElementById('cal-group-data');
        const groupPadrao = document.getElementById('cal-group-padrao');
        const inputData   = document.getElementById('data_programada');
        const inputPadrao = document.getElementById('padrao');
        const label       = document.getElementById('cal-padrao-label');
        const hint        = document.getElementById('cal-padrao-hint');

        if (tipo === 'PONTUAL') {
            groupData.classList.remove('hidden');
            groupPadrao.classList.add('hidden');
            inputData.required        = true;
            inputPadrao.required      = false;
        } else {
            groupData.classList.add('hidden');
            groupPadrao.classList.remove('hidden');
            inputData.required        = false;
            inputPadrao.required      = true;
            if (tipo === 'FIXO') {
                label.textContent       = 'Mês e dia (MM-DD)';
                hint.textContent        = 'Exemplo: 12-25 para 25 de dezembro';
                inputPadrao.placeholder = '12-25';
            } else {
                label.textContent       = 'Fórmula';
                hint.textContent        = 'Exemplos: PASCOA-47 (Terça-feira de Carnaval), PASCOA-2 (Sexta-feira Santa), PASCOA+60 (Corpus Christi)';
                inputPadrao.placeholder = 'PASCOA-47';
            }
        }
    }

    document.addEventListener('DOMContentLoaded', cal_atualizarCampos);
    window.cal_atualizarCampos = cal_atualizarCampos;
}());
