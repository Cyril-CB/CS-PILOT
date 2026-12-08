/* Vérifie les liens et la navigation de l'accueil avec Chromium et des données synthétiques. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

const origine = 'http://cspilot.test';
const moduleInterne = '/projets?annee=2027#planning';
const externe = 'https://exemple.invalid/projets';
const balises = [
    'evErreur', 'evFavoris', 'evFavorisVide', 'evBriques', 'evFiger', 'evActualiser',
    'evEntrer', 'evIntro', 'evFichier',
    'evZoneDepot', 'evDepot', 'evChat', 'evAccueil', 'evMessages', 'evModule',
    'evModuleTitre', 'evModuleChargement',
];

const carteNavigation = {
    zones: [{ id: 'suivi', nom: 'Suivi et projets', icone: '◇', description: 'Suivi du centre', pages: [
        { endpoint: 'interne', label: 'Projets du centre', lien: moduleInterne },
        { endpoint: 'autre', label: 'Autre module', lien: '/temps/4' },
    ] }],
    directs: [{ id: 'rapide', nom: 'Accès direct', icone: '⊕', pages: [
        { endpoint: 'interne', label: 'Projets', lien: moduleInterne },
    ] }],
};


const donnees = {
    preferences: { favoris: [], briques: [], fige: false },
    menu: {
        favoris: [],
        suggestions: [{ lien: '/temps/4' }],
        groupes: [
            {
                id: 'temps', nom: 'Temps et plannings',
                pages: [1, 2, 3, 4].map(n => ({ endpoint: 'temps.' + n, label: 'Module ' + n, lien: '/temps/' + n })),
            },
            {
                id: 'planificateur', nom: 'Planificateur',
                pages: [{ endpoint: 'planificateur', label: 'Planificateur', lien: '/planificateur' }],
            },
        ],
        fixes: [
            { endpoint: 'interne', label: 'Menu interne', lien: moduleInterne },
            { endpoint: 'externe', label: 'Menu externe', lien: externe },
        ],
    },
    briques: [
        {
            id: 'interne', titre: 'Brique interne', action: 'Ouvrir en interne', lien: moduleInterne,
            lignes: [
                { titre: 'Ligne interne', lien: moduleInterne },
                { titre: 'Ligne API', lien: '/api/espace/etat' },
            ],
        },
        {
            id: 'externe', titre: 'Brique externe', action: 'Ouvrir en externe', lien: externe,
            lignes: [{ titre: 'Ligne sans lien' }],
        },
    ],
};

async function verifierLisibilite(page) {
    await page.setContent(`
        <body class="espace-vivant">
            <div class="ev-intro">
                <section id="evEquipeMatin">
                    <div class="ev-equipe-personne"><strong>Camille</strong><small>08:30–12:00</small></div>
                    <div class="ev-equipe-personne ev-absent"><small>Absence signalée</small></div>
                </section>
            </div>
        </body>`);
    await page.addStyleTag({ path: path.join(__dirname, '../static/css/espace_vivant.css') });
    const mesures = await page.evaluate(() => {
        function luminance(couleur) {
            const canaux = couleur.match(/\d+/g).map(valeur => Number(valeur) / 255);
            return canaux.reduce((total, valeur, i) => {
                const lineaire = valeur <= 0.04045 ? valeur / 12.92 : ((valeur + 0.055) / 1.055) ** 2.4;
                return total + lineaire * [0.2126, 0.7152, 0.0722][i];
            }, 0);
        }
        return ['light', 'dark'].flatMap(theme => {
            document.documentElement.dataset.theme = theme;
            return Array.from(document.querySelectorAll('.ev-equipe-personne :is(strong, small)'), el => {
                const style = getComputedStyle(el);
                const texte = luminance(style.color);
                const fond = luminance(getComputedStyle(el.parentElement).backgroundColor);
                return { theme, libelle: el.textContent, taille: parseFloat(style.fontSize),
                    contraste: (Math.max(texte, fond) + 0.05) / (Math.min(texte, fond) + 0.05) };
            });
        });
    });
    for (const { theme, libelle, taille, contraste } of mesures) {
        const contexte = `${theme} · ${libelle}`;
        assert.ok(taille >= (libelle === 'Camille' ? 18 : 16), contexte);
        assert.ok(contraste >= 4.5, contexte);
    }
}

async function verifierLiens() {
    const browser = await chromium.launch({
        executablePath: process.env.CSPILOT_CHROMIUM || undefined,
    });
    try {
        const page = await browser.newPage();
        await page.clock.install();
        const erreurs = [];
        page.on('pageerror', erreur => erreurs.push(erreur.message));
        await page.context().route('**/*', route => {
            const url = new URL(route.request().url());
            if (url.origin !== origine) return route.abort();
            if (url.pathname === '/projets') {
                return route.fulfill({ contentType: 'text/html', body: '<title>Projets — CS-PILOT</title>' });
            }
            if (url.pathname === '/module-hors-cadre') {
                return route.fulfill({ headers: { 'X-Frame-Options': 'DENY' }, body: 'Module hors cadre' });
            }
            if (url.pathname !== '/espace') {
                return route.fulfill({ json: { messages: [] } });
            }
            return route.fulfill({
                contentType: 'text/html; charset=utf-8',
                body: `
                    <div id="flxSocle" data-carte='${JSON.stringify(carteNavigation)}'></div>
                    <script id="evDonnees" type="application/json">${JSON.stringify(donnees)}</script>
                    <body class="espace-vivant">
                    <main id="espaceVivant" data-accueil="/espace" data-assistant-etat="/assistant/etat">
                        ${balises.map(id => `<div id="${id}"></div>`).join('')}
                        <aside class="ev-gauche">Menu de l’espace</aside>
                        <form id="flxBarre"><input id="flxChamp" type="search" aria-label="Recherche"></form>
                        <button id="evPleinEcran" aria-label="Passer en plein écran">⛶</button>
                        <details id="evMenuQuotidien"><summary>Au quotidien</summary><nav id="evQuotidien"></nav></details>
                        <section id="evModules">
                            <div id="evModulesCommandes">
                                <select id="evChoisirGroupe"></select>
                                <button id="evGroupePrecedent">Précédent</button><button id="evGroupeSuivant">Suivant</button>
                            </div>
                            <h2 id="evGroupeTitre"></h2>
                            <nav id="evGroupeLiens"></nav>
                            <details id="evGroupeAutres"><summary>Autres liens</summary><nav id="evGroupeAutresLiens"></nav></details>
                        </section>
                        <button id="evModuleFermer">Mon espace</button>
                        <a id="evModuleIndependant" target="_blank" rel="noopener">Ouvrir à part</a>
                        <a id="evModuleClassique" target="_blank" rel="noopener" hidden>Ouvrir en vue classique</a>
                        <iframe id="evModuleCadre"></iframe>
                    </main></body>`,
            });
        });
        await page.goto(origine + '/espace');
        await page.addScriptTag({ path: path.join(__dirname, '../static/js/espace_vivant.js') });

        const entete = page.locator('.ev-brique-entete').first();
        assert.equal(await entete.locator('h2').textContent(), 'Brique interne');
        assert.equal(await entete.locator('.ev-brique-icone').getAttribute('aria-hidden'), 'true');

        const quotidien = page.locator('#evMenuQuotidien');
        const modules = page.locator('#evGroupeLiens a');
        assert.equal(await quotidien.evaluate(el => el.open), false);
        assert.deepEqual(await modules.allTextContents(), ['Module 4', 'Module 1', 'Module 2']);
        await page.locator('#evGroupeAutres summary').press('Enter');
        assert.ok(await page.getByRole('link', { name: 'Module 3' }).isVisible());
        await quotidien.locator('summary').focus();
        await page.clock.fastForward(120001);
        assert.equal(await page.locator('#evGroupeTitre').textContent(), 'Temps et plannings');

        await page.locator('#evGroupeSuivant').click();
        assert.equal(await page.locator('#evGroupeTitre').isVisible(), false);
        assert.deepEqual(await modules.allTextContents(), ['Planificateur']);
        assert.equal(await page.locator('#evGroupeAutres').isVisible(), false);
        await page.locator('#evChoisirGroupe').selectOption('temps');
        await quotidien.locator('summary').focus();
        await page.mouse.move(900, 600);
        await page.clock.fastForward(120001);
        assert.deepEqual(await modules.allTextContents(), ['Planificateur']);

        await page.getByRole('button', { name: 'Passer en plein écran' }).click();
        const sortie = page.getByRole('button', { name: 'Quitter le plein écran' });
        await sortie.waitFor();
        assert.equal(await sortie.count(), 1);
        await sortie.click();
        await page.getByRole('button', { name: 'Passer en plein écran' }).waitFor();

        await quotidien.locator('summary').press('Enter');
        for (const nom of ['Menu interne', 'Ligne interne', 'Ouvrir en interne']) {
            const lien = page.getByRole('link', { name: nom, exact: true });
            assert.equal(await lien.evaluate(a => a.href), origine + moduleInterne);
        }
        for (const nom of ['Menu externe', 'Ligne API', 'Ouvrir en externe', 'Ligne sans lien']) {
            const texte = page.getByText(nom, { exact: true });
            assert.ok(await texte.isVisible(), nom);
            assert.equal(await texte.evaluate(el => el.closest('a[href]') !== null), false, nom);
        }
        await page.getByRole('link', { name: 'Menu interne', exact: true }).click();
        await page.waitForFunction(
            url => document.getElementById('evModuleCadre').contentWindow.location.href === url,
            origine + moduleInterne,
        );
        const [onglet] = await Promise.all([
            page.waitForEvent('popup'),
            page.getByRole('link', { name: 'Ouvrir à part' }).click(),
        ]);
        await onglet.waitForURL(url => url.pathname === '/espace' && url.searchParams.get('vue') === 'module');
        assert.equal(new URL(onglet.url()).searchParams.get('module'), moduleInterne);
        await onglet.addStyleTag({ path: path.join(__dirname, '../static/css/espace_vivant.css') });
        await onglet.addScriptTag({ path: path.join(__dirname, '../static/js/espace_vivant.js') });
        await onglet.waitForFunction(
            url => document.getElementById('evModuleCadre').contentWindow.location.href === url,
            origine + moduleInterne,
        );
        assert.ok(await onglet.locator('#espaceVivant.ev-module-seul').isVisible());
        assert.equal(await onglet.locator('.ev-gauche').isVisible(), false);
        assert.equal(await onglet.getByRole('link', { name: 'Ouvrir à part' }).count(), 0);
        assert.equal(await onglet.evaluate(() => document.fullscreenElement), null);
        await onglet.getByRole('button', { name: 'Mon espace' }).click();
        await onglet.waitForURL(origine + '/espace');
        assert.ok(await onglet.locator('.ev-gauche').isVisible());
        await onglet.close();

        await page.locator('#evModuleFermer').click();
        await page.addScriptTag({ path: path.join(__dirname, '../static/js/flux.js') });
        const ouvrirVueEnsemble = async () => {
            await page.keyboard.press('Control+k');
            await page.getByRole('button', { name: /Voir tout l'espace/ }).evaluate(bouton => bouton.click());
            // Entrer dans la zone au clavier pour éviter que le survol ne la redessine.
            await page.locator('.flx-noeud').filter({ hasText: 'Suivi et projets' }).press('Enter');
            return page.locator('.flx-satellite').filter({ hasText: 'Projets du centre' });
        };
        for (const clavier of [false, true]) {
            const pageGroupe = await ouvrirVueEnsemble();
            assert.equal(await pageGroupe.getAttribute('href'), moduleInterne);
            if (clavier) await pageGroupe.press('Enter');
            else await pageGroupe.dispatchEvent('click', { button: 0 });
            await page.waitForURL(u => u.pathname === '/espace' && u.searchParams.get('module') === moduleInterne,
                { timeout: 5000 });
            await page.waitForFunction(
                url => document.getElementById('evModuleCadre').contentWindow.location.href === url,
                origine + moduleInterne,
            );
            assert.equal(await page.locator('.flx-ensemble').count(), 0);
            await page.locator('#evModuleFermer').click();
        }
        const lienNouvelOnglet = await ouvrirVueEnsemble();
        const intercepte = await lienNouvelOnglet.evaluate(lien => {
            const clics = [{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { altKey: true }, { button: 1 }];
            return clics.map(options => {
                let bloque;
                lien.addEventListener('click', event => {
                    bloque = event.defaultPrevented;
                    event.preventDefault(); // Ne pas ouvrir un onglet depuis cet événement synthétique.
                }, { once: true });
                lien.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, ...options }));
                return bloque;
            });
        });
        assert.deepEqual(intercepte, [false, false, false, false, false]);
        assert.equal(page.url(), origine + '/espace');
        await page.keyboard.press('Escape');
        await page.keyboard.press('Escape');

        await page.evaluate(() => window.cspilotEspaceOuvrir('/module-hors-cadre'));
        const repli = page.getByRole('link', { name: 'Ouvrir en vue classique' });
        await repli.waitFor();
        assert.equal(await repli.evaluate(a => a.href), origine + '/module-hors-cadre');
        assert.deepEqual(erreurs, []);
        await verifierLisibilite(page);
        console.log('Liens, rotation des groupes, plein écran et lisibilité de l’équipe : OK');
    } finally {
        await browser.close();
    }
}

verifierLiens().catch(erreur => {
    console.error(erreur);
    process.exitCode = 1;
});
