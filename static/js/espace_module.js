/* Pont de présentation pour un module natif, sans changement des formulaires. */
(function () {
    'use strict';
    if (window.parent === window) return;
    if (typeof window.parent.cspilotEspaceOuvrir === 'function' && typeof window.parent.basculerInterface === 'function') {
        // La préférence concerne toute l'ossature, pas seulement le document du cadre.
        window.basculerInterface = actif => window.parent.basculerInterface(actif);
    }
    window.addEventListener('keydown', e => {
        const cible = e.target;
        const raccourci=e.key.toLowerCase() === 'k' && (e.ctrlKey || e.metaKey);
        if (!cible.closest || cible.closest('[role="dialog"],.modal') || document.querySelector('.modal-overlay[style*="flex"]')) return;
        if (!raccourci && cible.closest('input,textarea,select,[contenteditable="true"],[role="dialog"],.modal')) return;
        if (raccourci || (e.key.length === 1 && /\S/.test(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey)) {
            e.preventDefault();
            window.parent.document.dispatchEvent(new KeyboardEvent('keydown', {key:e.key, ctrlKey:e.ctrlKey, metaKey:e.metaKey, bubbles:true}));
        }
    });
    // Ouvrir les liens externes hors du cadre, sans récupérer leur contenu.
    document.addEventListener('click', e => {
        const a = e.target.closest('a[href]');
        if (!a) return;
        const url = new URL(a.href, location.href);
        if (url.origin !== location.origin) { a.target='_blank'; a.rel='noopener noreferrer'; }
    });
})();
