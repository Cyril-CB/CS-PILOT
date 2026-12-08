/* Lancer contraste_temps_browser_server.py, puis ce script avec Playwright. */
const assert = require('node:assert/strict');
const { chromium } = require('@playwright/test');

const base = process.env.CSPILOT_TEST_URL || 'http://127.0.0.1:5057';
const mois = 'mois=5&annee=2026';
let mesures = 0;

async function verifierContraste(page, selecteur) {
    const element = page.locator(selecteur).first();
    await element.waitFor({ state: 'visible' });
    const ratio = await element.evaluate(el => {
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = 1;
        const ctx = canvas.getContext('2d', { willReadFrequently: true });
        function couleur(css) {
            ctx.clearRect(0, 0, 1, 1);
            ctx.fillStyle = css;
            ctx.fillRect(0, 0, 1, 1);
            return Array.from(ctx.getImageData(0, 0, 1, 1).data, canal => canal / 255);
        }
        function superposer(dessus, dessous) {
            return dessous.map((canal, i) => canal * (1 - dessus[3]) + dessus[i] * dessus[3]);
        }
        function luminance(rgb) {
            return rgb.map(canal => canal <= 0.04045 ? canal / 12.92 : ((canal + 0.055) / 1.055) ** 2.4)
                .reduce((total, canal, i) => total + canal * [0.2126, 0.7152, 0.0722][i], 0);
        }
        const fonds = [];
        for (let parent = el; parent; parent = parent.parentElement) {
            const fond = couleur(getComputedStyle(parent).backgroundColor);
            fonds.push(fond);
            if (fond[3] === 1) break;
        }
        const fond = fonds.reduceRight((dessous, dessus) => superposer(dessus, dessous), [1, 1, 1]);
        const valeurs = [luminance(fond), luminance(superposer(couleur(getComputedStyle(el).color), fond))];
        return (Math.max(...valeurs) + 0.05) / (Math.min(...valeurs) + 0.05);
    });
    assert.ok(ratio >= 4.5, `${selecteur} : contraste ${ratio.toFixed(2)} < 4,5`);
    mesures++;
}

async function connexion(page, login) {
    await page.context().route('**/*', route =>
        route.request().url().startsWith(`${base}/`) ? route.continue() : route.abort());
    await page.goto(base + '/login');
    await page.locator('[name=login]').fill(login);
    await page.locator('[name=password]').fill('Fictif-2026!');
    await Promise.all([
        page.waitForURL(url => !url.pathname.endsWith('/login')),
        page.locator('button[type=submit]').click(),
    ]);
}

async function verifierTableau(page, mobile) {
    for (const selecteur of mobile ? [
        '.month-mobile-alert.fiche-alerte-non-declare strong',
        '.month-mobile-alert.fiche-alerte-non-declare span',
        '.month-mobile-day-badges .fiche-badge-non-declare',
        '.month-mobile-stat-label',
        '.month-mobile-day-number',
        '.month-mobile-metric span',
        '.month-mobile-comment',
        '.month-mobile-day-card-saisi .badge-success',
    ] : [
        '.month-table .jour-non-declare td',
        '.month-table .jour-samedi td',
        '.month-table .jour-saisi td',
        '.month-table tfoot td',
        '.month-table tbody .hour-balance-positive',
        '.month-table tbody .hour-balance-negative',
        '.month-desktop-layout .stat-value',
        '.month-desktop-layout .fiche-alerte-non-declare h4',
        '.month-desktop-layout .fiche-alerte-non-declare li',
        '.month-table .fiche-badge-non-declare',
    ]) await verifierContraste(page, selecteur);

    if (!mobile) {
        const ligne = page.locator('.month-table .jour-non-declare').first();
        const couleur = await ligne.evaluate(el => getComputedStyle(el).backgroundColor);
        await ligne.hover();
        await verifierContraste(page, '.month-table .jour-non-declare td');
        assert.equal(await ligne.evaluate(el => getComputedStyle(el).backgroundColor), couleur);
    }
}

async function verifierCalendrier(page, mobile) {
    for (const selecteur of mobile ? [
        '.calendar-mobile-kicker',
        '.calendar-mobile-alert.fiche-alerte-non-declare strong',
        '.calendar-mobile-cell-saisi .calendar-mobile-cell-day',
        '.calendar-mobile-cell-note-pos',
        '.calendar-mobile-cell-note-neg',
        '.calendar-mobile-cell-non-declare .calendar-mobile-cell-day',
        '.calendar-mobile-stat-label',
        '.calendar-mobile-legend-item',
    ] : [
        '.cal-cell.cal-cell-non-declare .cal-cell-numero',
        '.cal-cell.cal-cell-saisi .cal-cell-heures',
        '.cal-cell-weekend .cal-cell-numero',
        '.calendar-desktop-layout .stat-value',
        '.calendar-desktop-layout .fiche-alerte-non-declare h4',
    ]) await verifierContraste(page, selecteur);

    if (mobile) {
        const note = page.locator('.calendar-mobile-cell-note-pos').first();
        assert.ok(await note.evaluate(el => el.previousElementSibling.getBoundingClientRect().bottom
            <= el.getBoundingClientRect().top));
    } else {
        const cellule = page.locator('.cal-cell.cal-cell-non-declare').first();
        assert.equal(await cellule.evaluate(el => getComputedStyle(el).animationName), 'none');
    }
}

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
    try {
        for (const mobile of [false, true]) {
            const viewport = mobile ? { width: 390, height: 844 } : { width: 1440, height: 1000 };
            const page = await browser.newPage({ viewport, locale: 'fr-FR' });
            await connexion(page, 'camille');
            for (const theme of ['dark', 'light']) {
                await page.evaluate(theme => localStorage.setItem('theme', theme), theme);
                await page.goto(`${base}/vue_mensuelle?${mois}`);
                await verifierTableau(page, mobile);
                const lien = page.locator(mobile ? '.month-mobile-toggle a' : '.month-view-toggle a');
                await lien.click();
                await page.waitForURL('**/vue_calendrier?**');
                await verifierCalendrier(page, mobile);
                await page.goto(`${base}/saisie_heures?date=2026-05-04&next=mensuelle`);
                await verifierContraste(page, 'label:has(#declaration_conforme) strong');
                await page.locator('#date').focus();
                assert.equal(await page.locator('#date').evaluate(el => getComputedStyle(el).outlineStyle), 'solid');
                await page.goto(base + '/planning_theorique');
                await verifierContraste(page, '.planning-history-card h3');
                await verifierContraste(page, '.planning-history-card tbody td');
                await page.getByRole('button', { name: 'Supprimer', exact: true }).first().click();
                await verifierContraste(page, '#modal-suppression h3');
                await verifierContraste(page, '#modal-suppression .alert p');
                await page.locator('#modal-suppression').getByRole('button', { name: 'Annuler' }).click();
                assert.ok(await page.evaluate(() => document.documentElement.scrollWidth) <= viewport.width + 1);
            }
            await page.close();
        }

        const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, colorScheme: 'dark' });
        await connexion(page, 'direction');
        await page.goto(`${base}/espace?vue=module&module=${encodeURIComponent('/vue_mensuelle?user_id=2&' + mois)}`);
        const cadre = page.frameLocator('#evModule iframe');
        await cadre.locator('body.espace-module').waitFor();
        assert.equal(await page.evaluate(() => localStorage.getItem('theme')), null);
        assert.equal(await page.locator('html').getAttribute('data-theme'), null, 'Thème clair par défaut dans l’espace');
        assert.equal(await cadre.locator('html').getAttribute('data-theme'), null, 'Thème clair par défaut dans le module');
        await verifierTableau(cadre, false);

        await page.evaluate(() => window.toggleTheme());
        await cadre.locator('html[data-theme="dark"]').waitFor();
        await page.reload();
        await cadre.locator('html[data-theme="dark"] body.espace-module').waitFor();
        assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
        await verifierTableau(cadre, false);
        await page.evaluate(() => window.toggleTheme());
        await cadre.locator('html:not([data-theme])').waitFor();
        await page.reload();
        await cadre.locator('html:not([data-theme]) body.espace-module').waitFor();
        assert.equal(await page.evaluate(() => localStorage.getItem('theme')), 'light');

        await page.goto(`${base}/vue_mensuelle?user_id=3&${mois}`);
        await page.evaluate(() => localStorage.setItem('theme', 'dark'));
        await page.reload();
        await verifierContraste(page, '.alert-warning h4');
        await verifierContraste(page, '.month-table .badge');
        await page.goto(`${base}/vue_mensuelle?user_id=2`);
        await verifierContraste(page, '.month-desktop-layout .fiche-regularisations summary');
        console.log(`${mesures} vérifications de contraste réussies (ordinateur, mobile et espace de travail).`);
    } finally {
        await browser.close();
    }
})().catch(err => {
    console.error(err);
    process.exitCode = 1;
});
