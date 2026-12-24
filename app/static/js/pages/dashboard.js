QiON.Dashboard = (function () {
    'use strict';

    function switchDashTab(name, btn) {
        document.querySelectorAll('[id^="tab-"]').forEach(p => p.hidden = true);
        document.querySelectorAll('.dash-tab-btn').forEach(b => b.classList.remove('active'));
        document.getElementById('tab-' + name).hidden = false;
        btn.classList.add('active');
    }

    return { switchDashTab };
}());

window.switchDashTab = QiON.Dashboard.switchDashTab;
