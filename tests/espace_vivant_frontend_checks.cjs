/* Vérifie les liens de l'accueil avec Chromium et des données synthétiques. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

const origine = 'http://cspilot.test';
const moduleInterne = '/projets?annee=2027#planning';
const externe = 'https://exemple.invalid/projets';
const balises = [
    'evErreur', 'evFavoris', 'evFavorisVide', 'evQuotidien', 'evTousModules',
    'evSuggestions', 'evBriques', 'evFiger', 'evModuleFermer', 'evActualiser',
    'evPleinEcran', 'evQuitterPleinEcran', 'evEntrer', 'evIntro', 'evFichier',
    'evZoneDepot', 'evDepot', 'evChat', 'evAccueil', 'evMessages', 'evModule',
    'evModuleTitre', 'evModuleChargement',
];

const donnees = {
    preferences: { favoris: [], briques: [], fige: true },
    menu: {
        favoris: [], groupes: [], suggestions: [],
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

async function verifierLiens() {
    const browser = await chromium.launch({
        executablePath: process.env.CSPILOT_CHROMIUM || undefined,
    });
    try {
        const page = await browser.newPage();
        const erreurs = [];
        page.on('pageerror', erreur => erreurs.push(erreur.message));
        await page.route('**/*', route => {
            const url = new URL(route.request().url());
            if (url.origin !== origine) return route.abort();
            if (url.pathname === '/projets') {
                return route.fulfill({ contentType: 'text/html', body: '<title>Projets — CS-PILOT</title>' });
            }
            if (url.pathname !== '/espace') {
                return route.fulfill({ json: { messages: [] } });
            }
            return route.fulfill({
                contentType: 'text/html',
                body: `
                    <div id="flxSocle" data-carte='{"zones":[],"directs":[]}'></div>
                    <script id="evDonnees" type="application/json">${JSON.stringify(donnees)}</script>
                    <main id="espaceVivant" data-assistant-etat="/assistant/etat">
                        ${balises.map(id => `<div id="${id}"></div>`).join('')}
                        <select id="evModele"></select>
                        <a id="evModuleIndependant"></a>
                        <iframe id="evModuleCadre"></iframe>
                    </main>`,
            });
        });
        await page.goto(origine + '/espace');
        await page.addScriptTag({ path: path.join(__dirname, '../static/js/espace_vivant.js') });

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
        assert.deepEqual(erreurs, []);
        console.log('Liens de l’espace vivant : OK');
    } finally {
        await browser.close();
    }
}

verifierLiens().catch(erreur => {
    console.error(erreur);
    process.exitCode = 1;
});
