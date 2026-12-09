(function () {
    'use strict';
    const root = document.getElementById('assistantPage');
    if (!root || !root.dataset.contextes) return;
    const docs = document.getElementById('assistantContexteDocuments');
    const projet = document.getElementById('assistantContexteProjet');
    const aide = document.getElementById('assistantContexteAide');
    const nombre = document.getElementById('assistantContexteNombre');
    const retirer = document.getElementById('assistantContexteRetirerDocuments');
    function retirerDocuments() {
        Array.from(docs.selectedOptions).forEach(o => { o.selected = false; });
        choisir();
    }
    function choisir() {
        const selected = Array.from(docs.selectedOptions);
        if (selected.length > 3) {
            selected.slice(3).forEach(o => { o.selected = false; });
            aide.textContent = 'Trois documents maximum. Les chapitres courts donnent un contexte plus précis.';
        } else {
            aide.textContent = selected.map(o => o.dataset.resume).filter(Boolean).join(' · ') || 'Aucun document de bibliothèque sélectionné.';
        }
        const selection = {};
        const ids = Array.from(docs.selectedOptions).map(o => o.value);
        retirer.hidden = !ids.length;
        if (ids.length) selection.documents = ids;
        if (projet.value) selection.projet = projet.value;
        nombre.textContent = ids.length || projet.value ? '· ' + (ids.length + (projet.value ? 1 : 0)) + ' source(s)' : '';
        root.dispatchEvent(new CustomEvent('assistant:contextes', {detail: selection}));
    }
    retirer.addEventListener('click', () => {
        retirerDocuments();
        docs.focus();
    });
    root.addEventListener('assistant:documents-utilises', e => {
        // Une autre sélection faite pendant la réponse reste valable pour le prochain tour.
        const selection = Array.from(docs.selectedOptions);
        if (selection.length === e.detail.length && selection.every((o, i) => o.value === e.detail[i])) {
            retirerDocuments();
        }
    });
    docs.addEventListener('change', choisir);
    projet.addEventListener('change', choisir);
    fetch(root.dataset.contextes, {headers: {'Accept': 'application/json'}}).then(async r => {
        if (!r.ok || r.redirected) throw new Error('Les sources ne peuvent pas être chargées. Actualisez la page.');
        return r.json();
    }).then(data => {
        const params = new URLSearchParams(location.search);
        let last = null, group;
        data.documents.forEach(d => {
            if (last !== d.categorie) {
                group = document.createElement('optgroup'); group.label = d.categorie; docs.append(group); last = d.categorie;
            }
            const option = new Option(d.titre + (d.version ? ' · ' + d.version : ''), d.id);
            option.dataset.resume = d.resume; option.selected = params.get('bibliotheque') === d.id;
            group.append(option);
        });
        data.projets.forEach(p => {
            const option = new Option(p.titre, p.id); option.selected = params.get('projet') === p.id; projet.append(option);
        });
        choisir();
        if (docs.selectedOptions.length || projet.value) document.getElementById('assistantContextes').open = true;
    }).catch(e => { aide.textContent = e.message; });
})();
