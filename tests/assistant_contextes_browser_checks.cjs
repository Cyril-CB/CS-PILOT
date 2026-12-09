/* Lancer assistant_contextes_browser_server.py ; Playwright déjà installé. */
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

(async () => {
    const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH, args: ['--no-sandbox']});
    const base = 'http://127.0.0.1:5059';
    try {
        for (const [width, login] of [[1440, 'directeur'], [390, 'salarie']]) {
            const page = await browser.newPage({viewport: {width, height: 900}});
            page.setDefaultTimeout(5000);
            const errors = [];
            page.on('pageerror', error => errors.push(error.message));
            const loc = selector => page.locator(selector);
            const docs = loc('#assistantContexteDocuments');
            const projet = loc('#assistantContexteProjet');
            const retirer = loc('#assistantContexteRetirerDocuments');
            const pdfSelection = loc('#assistantDocumentSelection');
            const question = loc('#assistantQuestion');
            const envoyer = loc('#assistantEnvoyer');
            await page.goto(base + '/login');
            await loc('[name=login]').fill(login);
            await loc('[name=password]').fill('Fictif-2026!');
            await Promise.all([page.waitForURL(url => url.pathname !== '/login'), loc('button[type=submit]').click()]);
            await page.goto(base + '/assistant');
            await loc('#assistantContextes summary').click();
            await loc('#assistantContexteDocuments option').last().waitFor({state: 'attached'});
            const [a, b, c] = await docs.locator('option').evaluateAll(options => options.map(o => o.value));
            const projetId = await projet.locator('option').last().getAttribute('value');
            const selection = () => docs.evaluate(el => Array.from(el.selectedOptions, o => o.value));
            const envoyerQuestion = async (texte, pendant = async () => {}) => {
                await question.fill(texte);
                const attendre = page.waitForResponse(r => r.url().endsWith('/api/assistant/message') && r.request().method() === 'POST');
                await envoyer.click();
                await pendant();
                const reponse = await attendre;
                await envoyer.waitFor({state: 'visible'});
                await page.waitForFunction(() => !document.getElementById('assistantEnvoyer').disabled);
                return {statut: reponse.status(), ...reponse.request().postDataJSON()};
            };

            assert.deepEqual(await selection(), []);
            await projet.selectOption(projetId);
            await docs.selectOption([a, b]);
            await loc('#assistantDocumentFichier').setInputFiles(process.env.CSPILOT_TEST_PDF);
            await loc('#assistantDocumentEnvoyer').click();
            const depot = loc('#assistantDocuments details');
            await depot.waitFor();
            if ((await depot.getAttribute('open')) === null) await depot.locator('summary').click();
            await page.getByRole('button', {name: 'Poser une question sur ce PDF'}).click();
            await pdfSelection.waitFor();
            const premier = await envoyerQuestion('Lire les chapitres et le PDF');
            assert.equal(premier.statut, 200);
            assert.deepEqual(premier.contextes, {documents: [a, b], projet: projetId});
            assert.ok(premier.document_id);
            assert.deepEqual(await selection(), [], 'Les chapitres doivent être retirés après la réponse');
            assert.equal(await pdfSelection.isVisible(), false);
            assert.equal(await loc('#assistantContexteNombre').textContent(), '· 1 source(s)');
            assert.equal(await loc('#assistantMessages .assistant-message').count(), 2);

            const suivant = await envoyerQuestion('Changer de sujet');
            assert.equal(suivant.statut, 200);
            assert.deepEqual(suivant.contextes, {projet: projetId});
            assert.equal(suivant.document_id, undefined);

            await docs.selectOption([b]);
            await retirer.click();
            assert.deepEqual(await selection(), []);
            assert.equal(await retirer.isVisible(), false);
            assert.equal(await docs.evaluate(el => el === document.activeElement), true);
            await projet.selectOption('');
            assert.equal(await loc('#assistantContexteNombre').textContent(), '');
            const sansSource = await envoyerQuestion('Question sans aucune source');
            assert.equal(sansSource.statut, 200);
            assert.equal(sansSource.contextes, undefined);

            await docs.selectOption([a]);
            const erreur = await envoyerQuestion('Erreur de test');
            assert.equal(erreur.statut, 503);
            assert.deepEqual(await selection(), [a]);
            assert.equal(await question.inputValue(), 'Erreur de test');
            assert.equal(await loc('#assistantErreur').textContent(), 'Erreur simulée');

            const lente = await envoyerQuestion('Question lente', () => docs.selectOption([c]));
            assert.equal(lente.statut, 200);
            assert.deepEqual(lente.contextes, {documents: [a]});
            assert.deepEqual(await selection(), [c]);
            assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= width + 1);
            assert.deepEqual(errors, []);
            await page.close();
            console.log(width + ' px : remise à zéro, envoi suivant, retrait manuel, erreur et sélection pendant la réponse OK');
        }
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
