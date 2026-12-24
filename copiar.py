# -*- coding: utf-8 -*-
"""Copiar al portapapeles en Prisma: enlace y cita.

navigator.clipboard puede no existir o fallar (permisos, navegador,
contexto), y antes eso dejaba «copiar enlace» sin hacer nada visible.
Aquí hay fallback con textarea temporal + execCommand('copy'), y la
confirmación («¡copiado!» en el enlace y toast «✅ Enlace copiado»)
solo se muestra si la copia realmente funcionó. Si todo falla,
«copiar enlace» sigue el enlace y la cita abre su texto manual.
"""

SCRIPT_COPIAR_PRISMA = """<script>
function copiarTextoPrisma(texto) {
    return new Promise(function(resolve) {
        function fallback() {
            var ta = document.createElement('textarea');
            try {
                ta.value = texto;
                ta.setAttribute('readonly', '');
                ta.style.position = 'fixed';
                ta.style.top = '-1000px';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.focus();
                ta.select();
                ta.setSelectionRange(0, ta.value.length);
                resolve(!!document.execCommand('copy'));
            } catch (e) {
                resolve(false);
            } finally {
                if (ta.parentNode) { ta.parentNode.removeChild(ta); }
            }
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(texto).then(
                function() { resolve(true); }, fallback);
        } else {
            fallback();
        }
    });
}
function toastPrisma(mensaje) {
    var anterior = document.querySelector('.toast-prisma');
    if (anterior) { anterior.remove(); }
    var toast = document.createElement('div');
    toast.className = 'toast-prisma';
    toast.textContent = mensaje;
    toast.style.cssText = 'position: fixed; bottom: 100px; left: 50%;' +
        'transform: translateX(-50%); background: rgba(0,0,0,0.9);' +
        'color: white; padding: 12px 24px; border-radius: 50px;' +
        'font-size: 14px; z-index: 10000;';
    document.body.appendChild(toast);
    setTimeout(function() { toast.remove(); }, 2000);
}
function confirmarCopiaPrisma(enlace, textoEnlace, textoToast) {
    var original = enlace.textContent;
    enlace.textContent = textoEnlace;
    setTimeout(function() { enlace.textContent = original; }, 2000);
    toastPrisma(textoToast);
}
function copiarPortapapeles(texto) {
    copiarTextoPrisma(texto).then(function(ok) {
        if (ok) { toastPrisma('✅ Enlace copiado'); }
    });
}
function copiarEnlacePrisma(enlace, url) {
    copiarTextoPrisma(url).then(function(ok) {
        if (ok) {
            confirmarCopiaPrisma(enlace, '¡copiado!', '✅ Enlace copiado');
        } else {
            window.location.href = url;
        }
    });
    return false;
}
function copiarCitaPrisma(enlace) {
    copiarTextoPrisma(enlace.dataset.cita).then(function(ok) {
        if (ok) {
            confirmarCopiaPrisma(enlace, '¡cita copiada!',
                                 '✅ Cita copiada');
        } else {
            var tarjeta = enlace.closest('.card');
            var manual = tarjeta && tarjeta.querySelector('.cita-manual');
            if (manual) { manual.open = true; }
        }
    });
    return false;
}
</script>"""
