/* ===================================================
   Cierre de alertas
=================================================== */
document.addEventListener('DOMContentLoaded', function() {

    document.querySelectorAll('.alert .btn-close').forEach(function(button) {
        button.addEventListener('click', function() {
            let alert = this.closest('.alert');
            if (!alert) return;
            alert.classList.add('fade');
            alert.classList.remove('show');
            setTimeout(() => alert.remove(), 150);
        });
    });

});

/* ===================================================
   CAMBIADOR DE TEMA
=================================================== */

const themes = ["theme-dark", "theme-light", "theme-premium"];
let themeIndex = localStorage.getItem("themeIndex") || 0;

document.body.classList.add(themes[themeIndex]);

const btnToggle = document.getElementById("themeToggle");

if (btnToggle) {
    btnToggle.addEventListener("click", () => {

        document.body.classList.remove(themes[themeIndex]);

        themeIndex = (parseInt(themeIndex) + 1) % themes.length;

        document.body.classList.add(themes[themeIndex]);

        localStorage.setItem("themeIndex", themeIndex);
    });
}

