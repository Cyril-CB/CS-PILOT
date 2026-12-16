"""Recette Chromium : pytest tests/browser_search_palette.py (Playwright et Chromium installés)."""
import os
from urllib.parse import urlsplit

import pytest

from app_options import set_option_bool
from utils import aujourd_hui


@pytest.fixture(scope="module")
def navigateur():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_BIN"))
        yield browser
        browser.close()


@pytest.mark.parametrize("largeur", [1366, 390])
@pytest.mark.parametrize("vue", ["flux", "espace", "espace-fondu", "module-seul"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_saisie_et_suggestions_au_premier_plan(app, admin_client, navigateur, largeur, vue, theme):
    espace = vue != "flux"
    with app.app_context():
        set_option_bool("espace_vivant_actif", espace)
        set_option_bool("interface_sans_menu_active", True)
    page = navigateur.new_page(viewport={"width": largeur, "height": 820})

    def repondre(route):
        url = urlsplit(route.request.url)
        if url.netloc != "localhost":
            route.abort()
            return
        response = admin_client.open(
            url.path + ("?" + url.query if url.query else ""),
            method=route.request.method,
            data=route.request.post_data,
            content_type=route.request.headers.get("content-type"),
            headers={
                "User-Agent": route.request.headers.get("user-agent", ""),
                "Sec-Fetch-Dest": "iframe" if route.request.frame.parent_frame else "document",
            },
        )
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.data)

    try:
        page.route("**/*", repondre)
        # Première visite simulée avant le chargement pour éviter l'introduction.
        if espace:
            assert admin_client.get("/espace").status_code == 200
            assert admin_client.post("/api/espace/equipe-vue", json={"jour": aujourd_hui().isoformat()}).status_code == 200
        adresse = {
            "flux": "/accueil", "espace": "/espace", "espace-fondu": "/espace",
            "module-seul": "/espace?vue=module&module=%2Fprojets",
        }[vue]
        page.goto("http://localhost" + adresse)
        page.evaluate("(theme) => document.documentElement.dataset.theme = theme", theme)
        if vue in ("espace-fondu", "module-seul"):
            # Fige le contexte d’empilement créé par le fondu d’entrée, sans
            # dépendre des millisecondes qui séparent le chargement du premier clic.
            page.add_style_tag(content=".espace-vivant .main-content > .container { animation: none; opacity: .99; }")
        champ = page.locator("#flxChamp")
        if vue == "module-seul":
            assert not champ.is_visible()
            cadre = page.frame_locator("#evModuleCadre")
            cadre.locator("body.espace-module").press("Control+k")
        else:
            champ.click()
        champ.press_sequentially("congés")
        assert champ.input_value() == "congés"
        liste = page.locator(".flx-palette")
        liste.locator(".flx-res").first.wait_for()
        assert champ.evaluate("""el => {
            const r = el.getBoundingClientRect();
            const top = document.elementFromPoint(r.x + 5, r.y + r.height / 2);
            return top === el;
        }"""), "Le voile ou la palette recouvre le champ de saisie"
        assert champ.evaluate("el => getComputedStyle(el.form).backdropFilter") == "none"
        assert page.locator(".flx-voile").evaluate("el => getComputedStyle(el).backdropFilter") == "none"
        assert liste.bounding_box()["y"] >= champ.bounding_box()["y"] + champ.bounding_box()["height"]
        liste.locator(".flx-res").first.click(trial=True)
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Escape")
        liste.wait_for(state="detached")
        if vue == "module-seul":
            assert not champ.is_visible()
    finally:
        page.close()
