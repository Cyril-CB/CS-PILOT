document.querySelectorAll('[data-budget-ajustement]').forEach((form) => {
    const initial = form.querySelector('[data-initial]');
    const montant = form.querySelector('[data-montant-fige]');

    function afficherMontant() {
        const option = initial.selectedOptions[0];
        montant.textContent = option.value ? `Montant figé de la ligne choisie · ${option.dataset.montant} €` : '';
    }

    initial.addEventListener('change', () => {
        const option = initial.selectedOptions[0];
        if (option.value) {
            form.elements.compte.value = option.dataset.compte;
            form.elements.secteur_id.value = option.dataset.secteur;
            form.elements.nature.value = option.dataset.compte.startsWith('6') ? 'charge' : 'recette';
        }
        afficherMontant();
    });
    afficherMontant();
});

document.querySelectorAll('[data-subvention-suivi]').forEach((form) => {
    const initial = form.elements.initial_id;
    const nouvelleRecette = form.querySelector('[data-nouvelle-recette]');
    const part = form.querySelector('[data-part-initiale]');

    function afficherRecette() {
        const nouveau = initial.value === 'nouveau';
        const partApplicable = initial.selectedOptions[0].dataset.part === 'oui';
        nouvelleRecette.hidden = !nouveau;
        form.elements.secteur_id.disabled = !nouveau;
        form.elements.compte.disabled = !nouveau;
        form.elements.secteur_id.required = nouveau;
        form.elements.compte.required = nouveau;
        part.hidden = !partApplicable;
        form.elements.part_initiale.disabled = !partApplicable;
    }

    initial.addEventListener('change', afficherRecette);
    afficherRecette();
});
