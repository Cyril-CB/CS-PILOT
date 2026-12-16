/* Interface sans menu : clavier, barre intelligente et vue d'ensemble.
 *
 * Trois comportements, tous pilotés par le clavier :
 * - une touche imprimable, n'importe où, ouvre la barre et s'y inscrit ;
 * - Ctrl/⌘ + K ouvre la barre vide ;
 * - Échap ouvre la vue d'ensemble (et la referme).
 *
 * La recherche interroge un seul endpoint : pages et enregistrements métier
 * arrivent déjà classés. Une zone ouvre sa constellation ; elle ne redirige
 * jamais arbitrairement vers sa première page.
 */
(function () {
    'use strict';

    var socle = document.getElementById('flxSocle');
    if (!socle) return;

    var CARTE = {zones: [], directs: []};
    try {
        CARTE = JSON.parse(socle.getAttribute('data-carte') || '{}') || {};
    } catch (e) { /* carte illisible : la vue d'ensemble restera vide */ }
    CARTE.zones = CARTE.zones || [];
    CARTE.directs = CARTE.directs || [];

    var INITIALES = socle.getAttribute('data-initiales') || '?';
    /* La recherche métier n'est ouverte qu'aux profils que /api/search accepte.
       Pour les autres, la barre reste un moyen d'aller à une page — proposer
       « Rechercher » leur renverrait un « Accès non autorisé ». */
    var RECHERCHE_GLOBALE = socle.getAttribute('data-recherche-globale') === '1';
    var URL_RECHERCHE = socle.getAttribute('data-recherche-url') || '/api/search/suggestions';
    var URL_ACCUEIL = socle.getAttribute('data-accueil') || '/accueil';
    var URL_PROPOSITION = socle.getAttribute('data-proposition-url');
    var origineProposition = 'insatisfait';

    var champ = document.getElementById('flxChamp');
    var barre = document.getElementById('flxBarre');
    var ancragePalette = barre && barre.closest('.ev-recherche');
    var espace = ancragePalette && ancragePalette.closest('#espaceVivant');
    var palette = null;      // élément DOM de la palette ouverte
    var ensemble = null;     // élément DOM de la vue d'ensemble ouverte
    var selection = 0;
    var resultats = [];
    var temporisateurRecherche = null;
    var controleurRecherche = null;
    var numeroRecherche = 0;
    var rechercheVaine = '';    // saisie affichée sans aucun résultat précis
    var rechercheTracee = '';   // dernière saisie déjà signalée au journal

    /* ── Utilitaires ──────────────────────────────────────────────────── */

    function ech(s) {
        var d = document.createElement('div');
        d.appendChild(document.createTextNode(s == null ? '' : String(s)));
        return d.innerHTML;
    }

    /* Comparaison insensible aux accents et à la casse : « échéance » doit se
       trouver en tapant « echeance ». */
    function pliable(s) {
        return String(s == null ? '' : s)
            .toLowerCase()
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '');
    }

    function toast(message) {
        var t = document.createElement('div');
        t.className = 'flx-toast';
        t.textContent = message;
        document.body.appendChild(t);
        setTimeout(function () { t.remove(); }, 2600);
    }

    /* Lieux fréquentés : alimente la barre du bas, sans rien demander. */
    function usage() {
        try { return JSON.parse(localStorage.getItem('flx_usage') || '{}') || {}; }
        catch (e) { return {}; }
    }
    function noterUsage(id) {
        try {
            var u = usage();
            u[id] = (u[id] || 0) + 1;
            localStorage.setItem('flx_usage', JSON.stringify(u));
        } catch (e) { /* stockage indisponible : le sillage restera vide */ }
    }

    function groupes() { return CARTE.zones.concat(CARTE.directs); }

    /* ── Palette : construction des propositions ──────────────────────── */

    function propositionsVides() {
        var liste = [];
        var u = usage();
        var frequents = groupes()
            .filter(function (g) { return (u[g.id] || 0) > 0; })
            .sort(function (a, b) { return (u[b.id] || 0) - (u[a.id] || 0); })
            .slice(0, 3);
        if (frequents.length) {
            frequents.forEach(function (g, i) {
                liste.push({
                    entete: i === 0 ? 'Vos lieux' : null,
                    icone: g.icone, titre: g.nom,
                    sous: g.pages.length + ' page(s)',
                    action: 'explorer', zone: g.id
                });
            });
        }
        groupes().slice(0, 6).forEach(function (g, i) {
            liste.push({
                entete: i === 0 ? 'Zones' : null,
                icone: g.icone, titre: g.nom, sous: g.description,
                action: 'explorer', zone: g.id
            });
        });
        liste.push({
            entete: 'Explorer', icone: '⊕', titre: "Voir tout l'espace",
            sous: inventaire(),
            action: 'ensemble'
        });
        return liste;
    }

    function nbPages() {
        return groupes().reduce(function (n, g) { return n + g.pages.length; }, 0);
    }

    /* « 8 zones · 3 accès directs · 58 pages » : le décompte dit ce que la
       carte montre, les deux cercles ayant des rôles différents. */
    function inventaire() {
        var t = [CARTE.zones.length + ' zone' + (CARTE.zones.length > 1 ? 's' : '')];
        if (CARTE.directs.length) {
            t.push(CARTE.directs.length + ' accès direct' + (CARTE.directs.length > 1 ? 's' : ''));
        }
        t.push(nbPages() + ' pages');
        return t.join(' · ');
    }

    /* ── Palette : rendu ──────────────────────────────────────────────── */

    function ouvrirPalette(valeurInitiale) {
        if (!palette) {
            var voile = document.createElement('div');
            voile.className = 'flx-voile';
            voile.addEventListener('click', fermerPalette);

            palette = document.createElement('div');
            palette.className = 'flx-palette';
            palette.innerHTML =
                '<div class="flx-palette-corps" id="flxPaletteCorps"></div>' +
                '<div class="proposition-recherche-aide" id="flxPaletteProposer" hidden>' +
                '<p>Vous ne trouvez pas ce que vous vouliez ?</p>' +
                '<a class="btn btn-secondary" data-proposer-amelioration href="' + ech(URL_PROPOSITION || '') +
                '">Proposer une amélioration</a></div>' +
                '<div class="flx-palette-pied"><span>↑↓ parcourir · ↵ ouvrir</span>' +
                "<span>Échap : vue d'ensemble</span></div>";
            palette._voile = voile;
            // Même contexte d’empilement que le champ, y compris pendant
            // le fondu d’entrée du conteneur de l’espace.
            (espace || document.body).appendChild(voile);
            (ancragePalette || document.body).appendChild(palette);
            if (espace) espace.classList.add('flx-recherche-active');
            if (barre) barre.classList.add('flx-ouverte');
        }
        if (typeof valeurInitiale === 'string' && champ) champ.value = valeurInitiale;
        selection = 0;
        mettreAJourSuggestions();
        if (champ) champ.focus();
    }

    /* Le journal de recherche sert à repérer le vocabulaire qui manque au
       moteur : ce sont les recherches restées vaines qui l'intéressent. Rien
       n'est envoyé à la frappe — on ne signale qu'une fois, quand la barre se
       referme sur une saisie qui n'a rien donné. `keepalive` laisse la requête
       partir même si la fermeture est suivie d'une navigation. */
    function signalerRechercheVaine() {
        var q = rechercheVaine;
        rechercheVaine = '';
        if (q.length < 3 || q === rechercheTracee) return;
        rechercheTracee = q;
        fetch(URL_RECHERCHE, {
            method: 'POST', keepalive: true,
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({query: q, journal: true})
        }).catch(function () { /* le journal n'est jamais bloquant */ });
    }

    function fermerPalette() {
        if (!palette) return;
        signalerRechercheVaine();
        if (palette._voile) palette._voile.remove();
        palette.remove();
        palette = null;
        clearTimeout(temporisateurRecherche);
        if (controleurRecherche) controleurRecherche.abort();
        if (espace) espace.classList.remove('flx-recherche-active');
        if (barre) barre.classList.remove('flx-ouverte');
        if (champ) { champ.value = ''; champ.blur(); }
    }

    function rendrePalette(nouveaux) {
        if (!palette) return;
        if (nouveaux) resultats = nouveaux;
        if (selection >= resultats.length) selection = Math.max(0, resultats.length - 1);
        var corps = palette.querySelector('#flxPaletteCorps');
        var proposition = palette.querySelector('#flxPaletteProposer');
        var q = champ ? champ.value.trim() : '';
        proposition.hidden = !q || !resultats.length || !URL_PROPOSITION;
        if (!proposition.hidden) {
            var lien = proposition.querySelector('a');
            lien.dataset.recherche = q;
            lien.dataset.origine = origineProposition;
            proposition.querySelector('p').textContent = origineProposition === 'sans_resultat' ?
                'Aucun résultat ne répond à cette recherche.' : 'Vous ne trouvez pas ce que vous vouliez ?';
            if (window.CSPilotPropositions) window.CSPilotPropositions.memoriser(q, origineProposition);
        }
        if (!resultats.length) {
            corps.innerHTML = '<div class="flx-palette-vide">Recherche…</div>';
            return;
        }
        corps.innerHTML = resultats.map(function (r, i) {
            var types = {page: 'Page', metier: 'Donnée', explorer: 'Zone', ensemble: 'Carte'};
            return (r.entete ? '<div class="flx-palette-groupe">' + ech(r.entete) + '</div>' : '') +
                '<button type="button" class="flx-res' + (i === selection ? ' flx-res-actif' : '') +
                '" data-i="' + i + '">' +
                '<span class="flx-res-icone">' + ech(r.icone) + '</span>' +
                '<span class="flx-res-corps">' +
                '<span class="flx-res-titre">' + ech(r.titre) + '</span>' +
                '<span class="flx-res-sous">' + ech(r.sous) + '</span></span>' +
                '<span class="flx-res-type">' + ech(types[r.action] || '') + '</span>' +
                '<span class="flx-res-fleche">↵</span></button>';
        }).join('');
        corps.querySelectorAll('.flx-res').forEach(function (b) {
            b.addEventListener('click', function () { executer(resultats[+b.dataset.i]); });
            b.addEventListener('mouseenter', function () {
                selection = +b.dataset.i;
                corps.querySelectorAll('.flx-res').forEach(function (x) {
                    x.classList.toggle('flx-res-actif', +x.dataset.i === selection);
                });
            });
        });
        var actif = corps.querySelector('.flx-res-actif');
        if (actif && actif.scrollIntoView) actif.scrollIntoView({block: 'nearest'});
    }

    function executer(r) {
        if (!r) return;
        if (r.action === 'ensemble') { fermerPalette(); ouvrirEnsemble(); return; }
        if (r.action === 'explorer') { fermerPalette(); ouvrirEnsemble(r.zone); return; }
        if (r.zone) noterUsage(r.zone);
        if (r.action === 'metier') {
            /* La prévisualisation n'est pas journalisée à chaque frappe. Seul
               le résultat effectivement choisi l'est via l'API historique. */
            var q = champ ? champ.value.trim() : '';
            fetch('/api/search', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({query: q})
            }).catch(function () {}).then(function () { naviguer(r.url); });
            return;
        }
        naviguer(r.url);
    }

    function naviguer(url) {
        fermerPalette(); fermerEnsemble();
        if (typeof window.cspilotEspaceOuvrir === 'function') window.cspilotEspaceOuvrir(url);
        else window.location = url;
    }

    function chargerSuggestions(q, numero) {
        controleurRecherche = typeof AbortController === 'undefined' ? null : new AbortController();
        fetch(URL_RECHERCHE, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({query: q}),
            signal: controleurRecherche ? controleurRecherche.signal : undefined
        }).then(function (r) {
            if (!r.ok) throw new Error('Recherche indisponible');
            return r.json();
        }).then(function (data) {
            if (numero !== numeroRecherche || !palette) return;
            var liste = data.suggestions || [];
            /* Seule la vue d'ensemble répond : la saisie n'a rien trouvé. */
            rechercheVaine = liste.some(function (s) {
                return s.action !== 'ensemble';
            }) ? '' : q;
            origineProposition = rechercheVaine ? 'sans_resultat' : 'insatisfait';
            selection = 0;
            rendrePalette(liste);
        }).catch(function (erreur) {
            if (erreur && erreur.name === 'AbortError') return;
            if (numero !== numeroRecherche || !palette) return;
            /* Une recherche indisponible n'est pas une recherche sans résultat. */
            rechercheVaine = '';
            origineProposition = 'recherche_indisponible';
            rendrePalette([{
                entete: 'Recherche indisponible', icone: '⊕',
                titre: "Voir tout l'espace", sous: 'Toutes les pages accessibles',
                action: 'ensemble'
            }]);
        });
    }

    function mettreAJourSuggestions() {
        var q = champ ? champ.value.trim() : '';
        clearTimeout(temporisateurRecherche);
        /* Invalider la réponse précédente dès la frappe, pas au terme du délai
           de 140 ms : elle ne doit jamais pouvoir repeupler la palette entre
           deux requêtes. */
        var numero = ++numeroRecherche;
        if (controleurRecherche) controleurRecherche.abort();
        controleurRecherche = null;
        /* La saisie a changé : on ne journalise que ce dont on a vu la réponse. */
        rechercheVaine = '';
        if (!q) {
            selection = 0;
            rendrePalette(propositionsVides());
            return;
        }
        var corps = palette && palette.querySelector('#flxPaletteCorps');
        if (corps) corps.innerHTML = '<div class="flx-palette-vide">Recherche…</div>';
        var proposer = palette && palette.querySelector('#flxPaletteProposer');
        if (proposer) proposer.hidden = true;
        resultats = [];
        temporisateurRecherche = setTimeout(function () {
            chargerSuggestions(q, numero);
        }, 140);
    }

    /* ── Vue d'ensemble : géométrie ───────────────────────────────────── */

    var latch = null;        // zone dépliée
    var tEntree = null, tSortie = null, cible = null, cam = null;

    function ouvrirEnsemble(zoneInitiale) {
        if (ensemble) return;
        fermerPalette();
        ensemble = document.createElement('div');
        ensemble.className = 'flx-ensemble';
        ensemble.innerHTML =
            '<div class="flx-ensemble-fond" id="flxEnsFond"></div>' +
            '<div class="flx-ensemble-entete">' +
            '<div class="flx-ensemble-sur">Vue d\'ensemble</div>' +
            '<div class="flx-ensemble-titre" id="flxEnsTitre"></div>' +
            '<div class="flx-ensemble-sous" id="flxEnsSous"></div></div>' +
            '<div class="flx-anneau-carte" id="flxAnneauCarte"></div>' +
            '<div class="flx-ensemble-pied" id="flxEnsPied"></div>';
        document.body.appendChild(ensemble);
        ensemble.querySelector('#flxEnsFond').addEventListener('click', function () {
            if (latch) { latch = null; dessinerEnsemble(); } else { fermerEnsemble(); }
        });
        ensemble.addEventListener('mousemove', survolerEspace);
        ensemble.addEventListener('mouseleave', function () {
            annulerEntree(); maintenir();
            if (latch) { latch = null; dessinerEnsemble(); }
        });
        window.addEventListener('resize', dessinerEnsemble);
        latch = zoneInitiale || null;
        dessinerEnsemble(true);
        /* L'entrée en cascade ne joue qu'à l'ouverture : la classe est retirée
           une fois posée, pour que déplier une zone reste instantané. */
        setTimeout(function () {
            if (ensemble) ensemble.classList.remove('flx-ensemble-anime');
        }, 1100);
    }

    function fermerEnsemble() {
        if (!ensemble) return;
        window.removeEventListener('resize', dessinerEnsemble);
        ensemble.remove();
        ensemble = null;
        latch = null;
        cam = null;
    }

    function maintenir() { clearTimeout(tSortie); tSortie = null; }
    function annulerEntree() { clearTimeout(tEntree); tEntree = null; cible = null; }

    /* Acquisition au survol : il faut s'attarder sur une zone pour la déplier,
       la traverser ne déclenche rien. Une fois dépliée, elle le reste tant
       qu'aucune autre zone n'est franchement plus proche. */
    function survolerEspace(ev) {
        if (!cam) return;
        var cx = ev.clientX, cy = ev.clientY;

        if (latch) {
            var a = cam.actif;
            if (!a) return;
            var d = Math.hypot(cx - a.ex, cy - a.ey);
            if (d < a.halo) { maintenir(); return; }
            var dAutre = Infinity;
            cam.noeuds.forEach(function (n) {
                if (n.id === latch) return;
                dAutre = Math.min(dAutre, Math.hypot(cx - n.ex, cy - n.ey));
            });
            if (dAutre > d * 0.92) { maintenir(); return; }
            if (!tSortie) {
                tSortie = setTimeout(function () {
                    tSortie = null; latch = null; dessinerEnsemble();
                }, 420);
            }
            return;
        }

        var plus = null, dMin = Infinity;
        cam.noeuds.forEach(function (n) {
            var d = Math.hypot(cx - n.ex, cy - n.ey);
            if (d < dMin) { dMin = d; plus = n; }
        });
        if (!plus || dMin > (plus.r + 40) * cam.k) { annulerEntree(); return; }
        if (cible === plus.id) return;
        annulerEntree();
        cible = plus.id;
        tEntree = setTimeout(function () {
            tEntree = null; cible = null; maintenir();
            latch = plus.id;
            dessinerEnsemble();
        }, 280);
    }

    function dessinerEnsemble(entree) {
        if (!ensemble) return;
        /* `entree === true` et non `entree` : cette fonction sert aussi de
           gestionnaire de `resize`, qui lui passe un UIEvent — toujours vrai.
           Sans ce test strict, un redimensionnement après l'ouverture
           réarmerait l'animation d'entrée sans que rien ne la retire, et
           déplier une zone rejouerait la cascade au lieu d'être instantané.
           Le gestionnaire garde volontairement cette référence, pour que
           `removeEventListener` puisse le retirer à la fermeture. */
        if (entree === true) ensemble.classList.add('flx-ensemble-anime');
        var W = window.innerWidth, H = window.innerHeight;
        var HAUT = H < 640 ? 116 : 162, BAS = H < 640 ? 56 : 84;
        var dGrand = 68, dPetit = 56;
        var RO = 332, RI = 178, RS = 150;

        var ajuste = function (dec) {
            return Math.max(0.45, Math.min(1, (H - HAUT - BAS) / (2 * (RO + dec)),
                                           (W - 56) / (2 * (RO + 78))));
        };
        var k = ajuste((dGrand + 10 + 34) / 2);
        k = ajuste((dGrand + 10 + 38 / k) / 2);
        var decNoeud = (dGrand + 10 + 38 / k) / 2;
        var centreY = (HAUT + (H - BAS)) / 2 - H / 2;
        var etire = Math.max(1, Math.min(1.55, ((W - 96) / 2) / ((RO + 84) * k)));

        function pos(rayon, i, n, depart) {
            var ang = ((i + depart) / n) * Math.PI * 2 - Math.PI / 2;
            var x = Math.cos(ang) * rayon * etire, y = Math.sin(ang) * rayon;
            return {x: x, y: y, deg: Math.atan2(y, x) * 180 / Math.PI,
                    dist: Math.hypot(x, y), corde: (2 * Math.PI * rayon) / n};
        }

        /* Cercle intérieur : les zones thématiques. Cercle extérieur : les
           pages qu'on ouvre en accès direct. */
        var places = [];
        var zones = CARTE.zones, directs = CARTE.directs;
        if (!zones.length || !directs.length) {
            var tous = zones.concat(directs);
            tous.forEach(function (g, i) {
                places.push(Object.assign({g: g, interieur: true}, pos(RO, i, tous.length, 0)));
            });
        } else {
            zones.forEach(function (g, i) {
                places.push(Object.assign({g: g, interieur: true}, pos(RI, i, zones.length, 0)));
            });
            directs.forEach(function (g, i) {
                places.push(Object.assign({g: g, interieur: false}, pos(RO, i, directs.length, 0.5)));
            });
        }

        var actif = places.filter(function (p) { return p.g.id === latch; })[0] || null;
        var S = k * (actif ? 1.13 : 1);
        var derive = actif ? 0.3 : 0;
        var TX = -derive * S * (actif ? actif.x : 0);
        var TY = centreY - derive * S * (actif ? actif.y : 0);

        cam = {
            k: k,
            noeuds: places.map(function (p) {
                return {id: p.g.id, r: (p.interieur ? dGrand : dPetit) / 2,
                        ex: W / 2 + k * p.x, ey: H / 2 + centreY + k * p.y};
            }),
            actif: actif ? {
                ex: W / 2 + TX + S * actif.x, ey: H / 2 + TY + S * actif.y,
                halo: (dGrand / 2 + Math.max(RS, 138 / S) + 84) * S
            } : null
        };

        var T = function (px) { return (px / S) + 'px'; };
        var carte = ensemble.querySelector('#flxAnneauCarte');
        carte.style.transform = 'translate(' + TX + 'px, ' + TY + 'px) scale(' + S + ')';
        carte.innerHTML = '';

        places.forEach(function (p) {
            var r = document.createElement('div');
            r.className = 'flx-rayon';
            r.style.animationDelay = (90 + places.indexOf(p) * 45) + 'ms';
            r.style.width = Math.max(16, p.dist - (p.interieur ? dGrand : dPetit) / 2 - 10) + 'px';
            r.style.transform = 'rotate(' + p.deg + 'deg)';
            r.style.opacity = (actif && actif.g.id !== p.g.id) ? '0.15' : '1';
            carte.appendChild(r);
        });

        var centre = document.createElement('div');
        centre.className = 'flx-centre';
        centre.innerHTML = '<div class="flx-centre-disque">' + ech(INITIALES) + '</div>';
        centre.querySelector('.flx-centre-disque').style.opacity = actif ? '0.3' : '1';
        carte.appendChild(centre);

        places.forEach(function (p) {
            var ici = actif && actif.g.id === p.g.id;
            var taille = p.interieur ? dGrand : dPetit;
            var larg = Math.max(76, Math.min(p.corde - 12, 150 / S));

            var n = document.createElement('button');
            n.type = 'button';
            n.className = 'flx-noeud' + (p.interieur ? ' flx-noeud-chaud' : '') +
                          (ici ? ' flx-noeud-ouvert' : '');
            n.style.left = (p.x - larg / 2) + 'px';
            n.style.top = (p.y - decNoeud) + 'px';
            n.style.width = larg + 'px';
            n.style.opacity = actif ? (ici ? '1' : '0.32') : '1';
            n.style.pointerEvents = (actif && !ici) ? 'none' : 'auto';
            n.style.animationDelay = (120 + places.indexOf(p) * 45) + 'ms';
            n.innerHTML =
                '<span class="flx-noeud-disque" style="width:' + taille + 'px;height:' + taille + 'px">' +
                ech(p.g.icone) +
                (p.g.pages.length > 1 ? '<span class="flx-pastille-compte" style="top:' + T(-6) +
                    ';right:' + T(-6) + ';min-width:' + T(19) + ';height:' + T(19) +
                    ';padding:0 ' + T(5) + ';font-size:' + T(10.5) + '">' + p.g.pages.length + '</span>' : '') +
                '</span>' +
                '<span class="flx-noeud-nom" style="font-size:' + T(13.5) +
                ';opacity:' + (actif ? 0 : 1) + '">' + ech(p.g.nom) + '</span>';
            n.addEventListener('click', function (ev) {
                ev.stopPropagation();
                annulerEntree();
                if (p.g.pages.length === 1 || latch === p.g.id) {
                    noterUsage(p.g.id);
                    naviguer(p.g.pages[0].lien);
                } else {
                    latch = p.g.id;
                    dessinerEnsemble();
                }
            });
            n.addEventListener('mousemove', function (ev) {
                if (ici) { ev.stopPropagation(); maintenir(); }
            });
            carte.appendChild(n);

            if (!ici) return;

            /* Les pages de la zone dépliée, en couronne autour d'elle. */
            var rs = Math.max(RS, 138 / S);
            var nb = p.g.pages.length;
            var largeSat = Math.max(80, Math.min((2 * Math.PI * rs) / nb - 10, 138 / S));
            p.g.pages.forEach(function (page, j) {
                var ang = (j / nb) * Math.PI * 2 - Math.PI / 2 + 0.42;
                var sx = p.x + Math.cos(ang) * rs, sy = p.y + Math.sin(ang) * rs;
                var s = document.createElement('a');
                s.className = 'flx-satellite';
                s.href = page.lien;
                s.style.left = (sx - largeSat / 2) + 'px';
                s.style.top = (sy - 40) + 'px';
                s.style.width = largeSat + 'px';
                s.innerHTML =
                    '<span class="flx-satellite-disque" style="font-size:' + T(11) + '">' +
                    ech(p.g.icone) + '</span>' +
                    '<span class="flx-satellite-nom" style="font-size:' + T(12.5) + '">' +
                    ech(page.label) + '</span>';
                s.addEventListener('click', function (ev) {
                    noterUsage(p.g.id);
                    // La carte est ajoutée au body, hors du menu de l’espace :
                    // un lien natif y remplacerait la page et son cadre.
                    if (typeof window.cspilotEspaceOuvrir !== 'function' || ev.defaultPrevented ||
                        ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
                    ev.preventDefault();
                    naviguer(page.lien);
                });
                s.addEventListener('mousemove', function (ev) { ev.stopPropagation(); maintenir(); });
                carte.appendChild(s);
            });
        });

        ensemble.querySelector('#flxEnsTitre').textContent =
            actif ? actif.g.nom : "Tout l'espace, en un geste — puis il disparaît.";
        ensemble.querySelector('#flxEnsSous').textContent =
            actif ? actif.g.description
                  : inventaire() + " · approchez-vous d'une zone, son contenu apparaît";
        ensemble.querySelector('#flxEnsPied').textContent =
            actif ? 'Cliquez une page pour y entrer · éloignez-vous pour revenir à la carte'
                  : 'Échap ou clic dans le vide pour refermer';
    }

    /* ── Clavier ──────────────────────────────────────────────────────── */

    function dansUnChamp(el) {
        if (!el) return false;
        var t = (el.tagName || '').toUpperCase();
        return t === 'INPUT' || t === 'TEXTAREA' || t === 'SELECT' || el.isContentEditable;
    }

    document.addEventListener('keydown', function (e) {
        if ((e.metaKey || e.ctrlKey) && (e.key === 'k' || e.key === 'K')) {
            e.preventDefault();
            ouvrirPalette('');
            return;
        }

        if (e.key === 'Escape') {
            if (palette) { e.preventDefault(); fermerPalette(); return; }
            if (ensemble) {
                e.preventDefault();
                if (latch) { latch = null; dessinerEnsemble(); } else { fermerEnsemble(); }
                return;
            }
            // Sur une page où Échap sert déjà (fenêtre modale ouverte), on ne
            // vole pas la touche : les modales du reste de l'application posent
            // leur propre écouteur et sont visibles à ce moment-là.
            if (document.querySelector('.modal-overlay[style*="flex"]')) return;
            // Le nouvel espace possède son menu permanent. Échap reste libre
            // pour la sortie native du plein écran ; la palette se ferme plus haut.
            if (typeof window.cspilotEspaceOuvrir === 'function') return;
            e.preventDefault();
            ouvrirEnsemble();
            return;
        }

        if (palette) {
            // Laisser Entrée et Espace activer le lien atteint avec Tab.
            if (e.target.closest && e.target.closest('#flxPaletteProposer')) return;
            if (e.key === 'ArrowDown') {
                e.preventDefault();
                selection = (selection + 1) % Math.max(resultats.length, 1);
                rendrePalette(resultats);
                return;
            }
            if (e.key === 'ArrowUp') {
                e.preventDefault();
                selection = (selection - 1 + resultats.length) % Math.max(resultats.length, 1);
                rendrePalette(resultats);
                return;
            }
            if (e.key === 'Enter') {
                e.preventDefault();
                executer(resultats[selection]);
                return;
            }
            return;
        }

        // Le cœur du dispositif : taper, n'importe où, remplit la barre.
        if (!dansUnChamp(e.target) && !e.metaKey && !e.ctrlKey && !e.altKey &&
            e.key.length === 1 && /\S/.test(e.key)) {
            e.preventDefault();
            ouvrirPalette(e.key);
        }
    });

    if (champ) {
        champ.addEventListener('input', function () {
            if (!palette) { ouvrirPalette(champ.value); return; }
            selection = 0;
            mettreAJourSuggestions();
        });
        champ.addEventListener('focus', function () { if (!palette) ouvrirPalette(champ.value); });
    }
    if (barre) {
        barre.addEventListener('click', function () { if (champ) champ.focus(); });
    }

    document.querySelectorAll('[data-flx-ensemble]').forEach(function (b) {
        b.addEventListener('click', function (e) { e.preventDefault(); ouvrirEnsemble(); });
    });

    /* Mémorise la zone visitée, pour alimenter la barre du bas. */
    var zoneCourante = socle.getAttribute('data-zone');
    if (zoneCourante) noterUsage(zoneCourante);

    /* Sillage : les trois zones les plus ouvertes, plus celle où l'on se trouve
       si elle n'y figure pas encore. Le raccourci se forme par l'usage, sans
       rien demander à personne. */
    (function () {
        var hote = document.getElementById('flxSillage');
        if (!hote) return;
        var u = usage();
        var frequents = groupes()
            .filter(function (g) { return (u[g.id] || 0) > 0; })
            .sort(function (a, b) { return (u[b.id] || 0) - (u[a.id] || 0); })
            .slice(0, 3);
        if (zoneCourante && !frequents.some(function (g) { return g.id === zoneCourante; })) {
            groupes().forEach(function (g) { if (g.id === zoneCourante) frequents.push(g); });
        }
        hote.innerHTML = frequents.map(function (g) {
            var actif = g.id === zoneCourante ? ' flx-actif' : '';
            return '<a class="flx-pied-lien' + actif + '" href="' + ech(g.pages[0].lien) +
                '" title="Ouvert ' + (u[g.id] || 0) + ' fois">' + ech(g.nom) + '</a>';
        }).join('');
    })();

    window.flxToast = toast;
})();
