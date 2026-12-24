(function () {
    'use strict';

    function toggleCamposHorario(checkbox) {
        const row = checkbox.closest('tr');
        const campos = row.querySelectorAll('input[type=time], input[type=number]');
        campos.forEach((el) => { el.disabled = !checkbox.checked; });
    }

    window.toggleCamposHorario = toggleCamposHorario;
}());
