#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Selector de tema de Prisma: claro, oscuro o automático.

Módulo puro (sin dependencias): solo constantes con el HTML/JS que
las páginas generadas insertan tal cual.

- ``SCRIPT_TEMA_HEAD`` va en el <head>, antes de la hoja de estilos,
  para aplicar la elección guardada antes de pintar (sin parpadeo).
  Sin elección guardada, o con «auto», el atributo queda en
  ``data-tema="auto"`` y manda ``prefers-color-scheme`` en el CSS.
- ``HTML_SELECTOR_TEMA`` es el selector discreto de la cabecera:
  tres botones ☀️ claro, 🌙 oscuro y ⚙️ automático. El mismo script
  del head los conecta al cargar el DOM y guarda la elección en
  localStorage (clave ``prisma-tema``), compartida por todas las
  páginas del sitio.
"""

CLAVE_TEMA = "prisma-tema"
MODOS_TEMA = ("claro", "oscuro", "auto")

SCRIPT_TEMA_HEAD = """<script>
    (function () {
        var tema = 'auto';
        try {
            var guardado = localStorage.getItem('prisma-tema');
            if (guardado === 'claro' || guardado === 'oscuro' || guardado === 'auto') {
                tema = guardado;
            }
        } catch (e) { /* sin localStorage: automático */ }
        document.documentElement.setAttribute('data-tema', tema);
        document.addEventListener('DOMContentLoaded', function () {
            var botones = document.querySelectorAll('[data-tema-opcion]');
            function marcar(actual) {
                botones.forEach(function (b) {
                    b.setAttribute('aria-pressed',
                        b.getAttribute('data-tema-opcion') === actual ? 'true' : 'false');
                });
            }
            marcar(tema);
            botones.forEach(function (b) {
                b.addEventListener('click', function () {
                    tema = b.getAttribute('data-tema-opcion');
                    document.documentElement.setAttribute('data-tema', tema);
                    try { localStorage.setItem('prisma-tema', tema); } catch (e) {}
                    marcar(tema);
                });
            });
        });
    })();
    </script>"""

HTML_SELECTOR_TEMA = """<div class="tema-selector" role="group" aria-label="Tema de la página">
                <button type="button" data-tema-opcion="claro" aria-pressed="false" title="Modo claro" aria-label="Modo claro">☀️</button>
                <button type="button" data-tema-opcion="oscuro" aria-pressed="false" title="Modo oscuro" aria-label="Modo oscuro">🌙</button>
                <button type="button" data-tema-opcion="auto" aria-pressed="false" title="Automático: sigue tu dispositivo" aria-label="Automático: sigue tu dispositivo">⚙️</button>
            </div>"""
