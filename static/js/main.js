document.addEventListener('DOMContentLoaded', function() {
    // Inicializa todos los botones de cierre de alertas de Bootstrap
    var alertButtons = document.querySelectorAll('.alert .btn-close');
    alertButtons.forEach(function(button) {
        button.addEventListener('click', function() {
            var alert = this.closest('.alert');
            if (alert) {
                // Añade la clase 'fade' y luego 'hide' (o 'd-none') para ocultarla
                // Bootstrap 5 maneja esto con data-bs-dismiss="alert" directamente,
                // pero si necesitas un control manual, así se haría.
                alert.classList.add('fade');
                alert.classList.remove('show');
                // Opcional: remover el elemento del DOM después de la transición
                setTimeout(function() {
                    alert.remove();
                }, 150); // Ajusta el tiempo con la duración de tu transición CSS
            }
        });
    });

    // Puedes añadir otras funcionalidades JavaScript aquí según tus necesidades.
    // Por ejemplo, validaciones de formularios más complejas, efectos visuales, etc.
});