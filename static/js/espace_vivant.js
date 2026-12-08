(function () {
    'use strict';
    const root = document.getElementById('espaceVivant');
    // Un retour à l'accueil depuis un module est repris par le cadre parent.
    if (!root || window.parent !== window) return;
    const $ = id => document.getElementById(id);
    let data = JSON.parse($('evDonnees').textContent);
    let prefs = data.preferences, visibles = [], indexRotation = 0;
    let groupeActif;
    let moduleActif = false, chargement = false, intro = false, messageEnCours = false;
    let filePrefs = Promise.resolve();
    const storageKey = 'cspilot_espace_' + root.dataset.user;
    const carte = JSON.parse($('flxSocle').dataset.carte);
    const pages = carte.zones.concat(carte.directs).flatMap(g => g.pages);
    const frame = $('evModuleCadre');
    const statutModule = $('evModuleChargement');
    const lienClassique = $('evModuleClassique');
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    function element(tag, cls, text) {
        const el = document.createElement(tag); if (cls) el.className = cls;
        if (text !== undefined) el.textContent = text; return el;
    }
    function erreur(text) { $('evErreur').textContent=text || ''; $('evErreur').hidden=!text; }
    async function api(url, method='GET', body) {
        const headers = {'Accept':'application/json'};
        if (method !== 'GET') headers['X-CSRFToken'] = document.querySelector('meta[name=csrf-token]').content;
        if (body !== undefined && !(body instanceof FormData)) headers['Content-Type']='application/json';
        const r = await fetch(url, {method, credentials:'same-origin', headers,
            body:body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body)});
        if (r.redirected) throw new Error('Votre session a changé. Rechargez la page pour vous reconnecter.');
        let value;
        try { value = await r.json(); } catch (_) { throw new Error('Réponse indisponible. Réessayez ou actualisez la page.'); }
        if (!r.ok) throw new Error(value.error || 'Cette action n’a pas abouti.');
        return value;
    }
    function sauvegarder() {
        const snapshot = JSON.parse(JSON.stringify(prefs));
        filePrefs = filePrefs.then(() => api(root.dataset.preferences,'POST',snapshot)).catch(e => erreur(e.message));
        try { localStorage.setItem(storageKey+'_disposition', JSON.stringify(visibles)); } catch (_) {}
    }
    function favori(page) {
        return data.menu.favoris.some(p => p.endpoint === page.endpoint) || prefs.favoris.includes(page.endpoint);
    }
    function epinglerPage(page) {
        if (favori(page)) {
            prefs.favoris = prefs.favoris.filter(e => e !== page.endpoint);
            prefs.masques = [...new Set([...(prefs.masques || []), page.endpoint])].slice(-30);
            data.menu.favoris = data.menu.favoris.filter(p => p.endpoint !== page.endpoint);
        } else {
            if (prefs.favoris.length >= 8) { erreur('Huit favoris maximum. Retirez-en un pour continuer.'); return; }
            prefs.favoris.push(page.endpoint);
            prefs.masques = (prefs.masques || []).filter(e => e !== page.endpoint);
            data.menu.favoris.push(page);
        }
        afficherMenu(); sauvegarder();
    }
    function ligneMenu(page) {
        const row = element('div','ev-nav-ligne');
        const a = element('a','',page.label);
        definirLienInterne(a, page.lien);
        const pin = element('button','', favori(page) ? '★' : '☆'); pin.type='button';
        pin.title=(favori(page) ? 'Retirer des favoris : ' : 'Ajouter aux favoris : ')+page.label;
        pin.setAttribute('aria-pressed',String(favori(page)));
        pin.addEventListener('click',()=>epinglerPage(page)); row.append(a,pin); return row;
    }
    function afficherMenu() {
        const appris=data.menu.favoris.filter(p=>p.appris && !(prefs.masques || []).includes(p.endpoint));
        data.menu.favoris=prefs.favoris.map(e=>pages.find(p=>p.endpoint===e)).filter(Boolean);
        for(const p of appris) if(data.menu.favoris.length<5 && !data.menu.favoris.some(f=>f.endpoint===p.endpoint)) data.menu.favoris.push(p);
        $('evFavoris').replaceChildren(...data.menu.favoris.map(p => ligneMenu(p)));
        $('evFavorisVide').hidden=data.menu.favoris.length>0;
        $('evQuotidien').replaceChildren(...data.menu.fixes.map(p => ligneMenu(p)));
        const groupes = data.menu.groupes;
        const choix = $('evChoisirGroupe');
        choix.replaceChildren(new Option('Tous les modules', ''), ...groupes.map(groupe =>
            new Option(groupe.pages.length === 1 ? groupe.pages[0].label : groupe.nom, groupe.id)));
        $('evModules').hidden = !groupes.length;
        $('evModulesCommandes').hidden = groupes.length < 2;
        const recommande = data.menu.suggestions.find(p => !favori(p));
        const groupeRecommande = groupes.find(groupe => groupe.pages.some(p => p.lien === recommande?.lien));
        const id = groupes.some(groupe => groupe.id === groupeActif) ? groupeActif : (groupeRecommande || groupes[0])?.id;
        afficherGroupe(id);
    }
    function afficherGroupe(id) {
        const groupe = data.menu.groupes.find(g => g.id === id);
        if (!groupe) return;
        const autres = $('evGroupeAutres');
        if (id !== groupeActif) autres.open = false;
        groupeActif = id;
        const titre = $('evGroupeTitre');
        titre.hidden = groupe.pages.length === 1;
        titre.textContent = titre.hidden ? '' : groupe.nom;
        const rangs = new Map(data.menu.suggestions.map((page, index) => [page.lien, index]));
        const rang = page => rangs.get(page.lien) ?? rangs.size;
        const liens = [...groupe.pages].sort((a, b) => rang(a) - rang(b));
        $('evGroupeLiens').replaceChildren(...liens.slice(0, 3).map(p => ligneMenu(p)));
        $('evGroupeAutresLiens').replaceChildren(...liens.slice(3).map(p => ligneMenu(p)));
        autres.hidden = liens.length <= 3;
    }
    function changerGroupe(pas) {
        const groupes = data.menu.groupes;
        if (groupes.length < 2) return;
        const index = groupes.findIndex(groupe => groupe.id === groupeActif);
        afficherGroupe(groupes[(index + pas + groupes.length) % groupes.length].id);
    }
    function personne(personne, classe='ev-equipe-mini') {
        const row = element('div', classe+(personne.absent?' ev-absent':''));
        const text = element('div'); text.append(element('strong','',personne.nom),
            element('small','', personne.absent ? personne.statut : personne.horaires || personne.statut));
        if (classe === 'ev-equipe-personne' && personne.horaires) text.append(element('small','',personne.statut));
        row.append(element('b','',personne.initiales),text); return row;
    }
    function brique(b) {
        const article = element('article','ev-brique'+(b.stable?' ev-urgente':'')); article.dataset.brique=b.id;
        const header = element('div','ev-brique-entete');
        const pin = element('button','ev-brique-epingle',prefs.briques.includes(b.id)?'●':'○'); pin.type='button';
        pin.title=(prefs.briques.includes(b.id)?'Libérer la brique : ':'Épingler la brique : ')+b.titre;
        pin.setAttribute('aria-pressed',String(prefs.briques.includes(b.id)));
        pin.addEventListener('click',()=>{
            prefs.briques = prefs.briques.includes(b.id) ? prefs.briques.filter(id=>id!==b.id) : [...prefs.briques,b.id];
            pin.setAttribute('aria-pressed',String(prefs.briques.includes(b.id))); pin.textContent=prefs.briques.includes(b.id)?'●':'○';
            pin.title=(prefs.briques.includes(b.id)?'Libérer la brique : ':'Épingler la brique : ')+b.titre;
            sauvegarder();
        });
        const icone = element('span', 'ev-brique-icone', b.icone);
        icone.setAttribute('aria-hidden', 'true');
        header.append(icone, element('h2', '', b.titre), pin);
        article.append(header, element('p', 'ev-brique-raison', b.raison));
        const lignes=element('div','ev-brique-lignes');
        if (b.equipe) {
            b.equipe.personnes.slice(0,3).forEach(p=>{ const r=element('div','ev-ligne'); r.append(personne(p)); lignes.append(r); });
            if (!b.equipe.personnes.length) lignes.append(element('p','ev-aide',b.equipe.message || 'Aucun horaire d’équipe disponible aujourd’hui.'));
            else if (b.equipe.personnes.length>3) lignes.append(element('small','ev-aide','Et '+(b.equipe.personnes.length-3)+' autre(s) collègue(s).'));
        } else {
            b.lignes.forEach(l=>{
                const r=element(l.lien?'a':'div','ev-ligne');
                if(l.lien) definirLienInterne(r, l.lien);
                r.append(element('strong','',l.titre)); if(l.detail) r.append(element('small','',l.detail)); lignes.append(r);
            });
            if (!b.lignes.length) lignes.append(element('p','ev-aide','Rien de prévu dans les prochains jours.'));
        }
        const a=element('a','ev-brique-ouvrir',b.action);
        definirLienInterne(a, b.lien);
        article.append(lignes,a); return article;
    }
    function choisirBriques(conserver=false) {
        const ids=data.briques.map(b=>b.id);
        if (conserver) visibles=visibles.filter(id=>ids.includes(id));
        else {
            visibles=[];
            if (prefs.fige) {
                try { visibles=JSON.parse(localStorage.getItem(storageKey+'_disposition')||'[]').filter(id=>ids.includes(id)).slice(0,4); } catch (_) {}
            }
            if (!visibles.length) visibles=prefs.briques.filter(id=>ids.includes(id)).slice(0,4);
        }
        for(const b of data.briques) if(visibles.length<4 && !visibles.includes(b.id)) visibles.push(b.id);
        afficherBriques();
    }
    function afficherBriques() {
        $('evBriques').replaceChildren(...visibles.map(id=>brique(data.briques.find(b=>b.id===id))).filter(Boolean));
        $('evFiger').setAttribute('aria-pressed',String(prefs.fige));
        $('evFiger').textContent=prefs.fige?'◆ Espace figé':'◇ Figer l’espace';
    }
    function interaction() {
        return intro || moduleActif || document.hidden || !window.getSelection().isCollapsed ||
            !!document.activeElement.closest('input,textarea,select,[contenteditable=true]');
    }
    function tournerBrique() {
        if(prefs.fige || reduced || interaction() || $('evBriques').matches(':hover')) return;
        const remplaçables=visibles.filter(id=>!prefs.briques.includes(id) && !data.briques.find(b=>b.id===id).stable);
        const autres=data.briques.filter(b=>!visibles.includes(b.id));
        if(!remplaçables.length || !autres.length) return;
        const id=remplaçables[indexRotation%remplaçables.length], prochaine=autres[indexRotation%autres.length]; indexRotation++;
        const cible=Array.from($('evBriques').children).find(n=>n.dataset.brique===id);
        cible.classList.add('ev-change');
        setTimeout(()=>{
            // Une interaction commencée pendant le fondu annule le remplacement.
            if(prefs.fige || interaction() || cible.matches(':hover')) {cible.classList.remove('ev-change');return;}
            visibles[visibles.indexOf(id)]=prochaine.id; cible.replaceWith(brique(prochaine));
        },400);
    }
    function urlInterne(value) {
        if(typeof value!=='string' || /[\\\u0000-\u0020]/.test(value)) return null;
        let u;
        try {u=new URL(value,location.origin);} catch (_) {return null;}
        if(u.origin!==location.origin || !u.pathname.startsWith('/') || u.pathname.startsWith('//') ||
            /^\/(api|static)(\/|$)/.test(u.pathname)) return null;
        return u;
    }
    function definirLienInterne(lien, valeur) {
        const url = urlInterne(valeur);
        if (!url) return;
        const destination = new URL(location.origin);
        destination.pathname = url.pathname;
        destination.search = url.search;
        destination.hash = url.hash;
        lien.href = destination.href;
    }
    function chargerCadre(path) {
        const url=new URL(path,location.origin).href;
        try {
            if(frame.contentWindow.location.href===url) return false;
            frame.contentWindow.location.replace(url);
        } catch (_) {frame.src=url;}
        return true;
    }
    function historique(url, replace=false) {
        const u=new URL(location.href);
        if (url) u.searchParams.set('module', url);
        else {
            u.searchParams.delete('module');
            u.searchParams.delete('vue');
        }
        if(!replace && u.href===location.href) return;
        if(replace) history.replaceState({},'',u); else history.pushState({},'',u);
    }
    function definirLiensModule(path) {
        const onglet = new URL(root.dataset.accueil, location.origin);
        onglet.searchParams.set('module', path);
        onglet.searchParams.set('vue', 'module');
        $('evModuleIndependant').href = onglet.href;
        definirLienInterne(lienClassique, path);
    }
    function moduleIndisponible() {
        frame.hidden = true;
        statutModule.textContent = 'Le module ne peut pas être affiché dans cette vue.';
        statutModule.hidden = false;
        $('evModuleIndependant').hidden = true;
        lienClassique.hidden = false;
    }
    function ouvrir(value, push=true) {
        const url=urlInterne(value); if(!url) return;
        if(url.pathname==='/espace' || url.pathname==='/accueil') { fermerModule(push); return; }
        if(/^\/(login|logout|setup|changer_mot_de_passe)(\/|$)/.test(url.pathname)) {location.href=url.href;return;}
        const path=url.pathname+url.search+url.hash;
        const seul = new URLSearchParams(location.search).get('vue') === 'module';
        $('evAccueil').hidden=true; $('evModule').hidden=false; root.classList.add('ev-en-module'); moduleActif=true;
        root.classList.toggle('ev-module-seul', seul);
        $('evModuleTitre').textContent=pages.find(p=>p.lien===path)?.label || 'Module CSPILOT';
        definirLiensModule(path);
        lienClassique.hidden = true;
        $('evModuleIndependant').hidden = seul;
        frame.hidden = false;
        statutModule.textContent = 'Chargement du module…';
        statutModule.hidden = false;
        if(push) historique(path);
        if(!chargerCadre(path)) statutModule.hidden=true;
    }
    window.cspilotEspaceOuvrir=ouvrir;
    function fermerModule(push=true) {
        moduleActif=false; $('evModule').hidden=true; $('evAccueil').hidden=false; root.classList.remove('ev-en-module', 'ev-module-seul');
        chargerCadre('about:blank'); document.title='Mon espace — CS-PILOT'; if(push) historique(null);
        $('evAccueil').tabIndex=-1; $('evAccueil').focus({preventScroll:true});
    }
    root.addEventListener('click',e=>{
        const a=e.target.closest('a[href]');
        if(!a || a.target==='_blank' || a.hasAttribute('download') || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button!==0) return;
        const u=urlInterne(a.href); if(!u) return;
        if(u.pathname==='/logout') return;
        e.preventDefault(); ouvrir(u.href);
    });
    $('evModuleFermer').addEventListener('click',()=>fermerModule());
    frame.addEventListener('load',()=>{
        if(!moduleActif) return;
        try {
            const u=new URL(frame.contentWindow.location.href);
            if(u.href==='about:blank') return;
            if(u.pathname==='/espace' || u.pathname==='/accueil') {fermerModule();return;}
            if(['/login','/setup'].includes(u.pathname)) {location.href=u.href;return;}
            if(!urlInterne(u.href)) {chargerCadre('about:blank');moduleIndisponible();return;}
            statutModule.hidden=true;
            const doc=frame.contentDocument;
            if(doc.getElementById('sidebar') || doc.body.classList.contains('flx')) {location.href=u.href;return;}
            if(doc.body.dataset.user && doc.body.dataset.user!==root.dataset.user) {location.reload();return;}
            synchroniserTheme();
            $('evModuleTitre').textContent=doc.title.replace(/\s*[—–-]\s*CS[- ]?PILOT.*$/i,'') || 'Module CSPILOT';
            const path = u.pathname + u.search + u.hash;
            definirLiensModule(path);
            document.title=doc.title; historique(path,true);
            const endpoint=doc.body.dataset.endpoint;
            if(pages.some(p=>p.endpoint===endpoint)) api(root.dataset.visite,'POST',{endpoint}).catch(()=>{});
        } catch (_) {moduleIndisponible();}
    });
    function synchroniserTheme() {
        if(!moduleActif || !frame.contentDocument) return;
        const theme=document.documentElement.getAttribute('data-theme');
        if(theme) frame.contentDocument.documentElement.setAttribute('data-theme',theme);
        else frame.contentDocument.documentElement.removeAttribute('data-theme');
    }
    new MutationObserver(synchroniserTheme).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
    window.addEventListener('popstate',()=>{const module=new URLSearchParams(location.search).get('module');if(module) ouvrir(module,false);else fermerModule(false);});
    $('evFiger').addEventListener('click',()=>{prefs.fige=!prefs.fige;afficherBriques();sauvegarder();});
    $('evActualiser').addEventListener('click',async()=>{
        if(chargement) return; chargement=true; $('evActualiser').disabled=true;erreur('');
        try {data=await api(root.dataset.etat);prefs=data.preferences;afficherMenu();choisirBriques(true);$('evContexte').textContent=data.temporalite.titre;$('evSaison').textContent=data.temporalite.saison;}
        catch(e){erreur(e.message);}finally{chargement=false;$('evActualiser').disabled=false;}
    });
    async function pleinEcran() {
        try {if(!document.fullscreenElement && document.documentElement.requestFullscreen) await document.documentElement.requestFullscreen();}
        catch(_){/* Le parcours reste utilisable quand le navigateur le refuse. */}
    }
    const boutonPleinEcran = $('evPleinEcran');
    boutonPleinEcran.addEventListener('click', () => {
        if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
        else pleinEcran();
    });
    document.addEventListener('fullscreenchange', () => {
        const plein = Boolean(document.fullscreenElement);
        const libelle = plein ? 'Quitter le plein écran' : 'Passer en plein écran';
        boutonPleinEcran.title = libelle;
        boutonPleinEcran.setAttribute('aria-label', libelle);
        boutonPleinEcran.textContent = plein ? '⊟' : '⛶';
    });
    function terminerIntro() {
        intro=false;$('evIntro').hidden=true;root.inert=false;
        $('evAccueil').tabIndex=-1;$('evAccueil').focus({preventScroll:true});
        const module=new URLSearchParams(location.search).get('module');if(module) ouvrir(module,false);
    }
    function equipeMatin() {
        if(!data.equipe_a_voir) {terminerIntro();return;}
        $('evBonjour').hidden=true;$('evEquipeMatin').hidden=false;
        $('evEquipeSecteur').textContent=data.equipe.secteur+' · '+root.dataset.dateTexte;
        $('evEquipeListe').replaceChildren(...data.equipe.personnes.map(p=>personne(p,'ev-equipe-personne')));
        if(!data.equipe.personnes.length) $('evEquipeListe').append(element('p','ev-aide',data.equipe.message || 'Aucun horaire d’équipe disponible aujourd’hui.'));
        $('evEntrer').focus();
    }
    $('evEntrer').addEventListener('click',()=>{
        pleinEcran(); // Le clic fournit le geste requis par les navigateurs.
        api(root.dataset.equipeVue,'POST',{jour:data.date}).catch(e=>erreur(e.message)); terminerIntro();
    });
    $('evIntro').addEventListener('keydown',e=>{
        if(e.key==='Tab') {e.preventDefault();if(!$('evEquipeMatin').hidden)$('evEntrer').focus();else $('evIntro').focus();}
        e.stopImmediatePropagation();
    });
    document.querySelectorAll('.container>.cse-banner,.container>.alert').forEach(n=>{
        if(n.classList.contains('alert-success') && n.textContent.trim().startsWith('Bienvenue ')) n.remove();
        else $('evAnnonces').append(n);
    });
    const model=$('evModele');
    if (!model.disabled && model.dataset.defaut !== '1') {
        try {const saved=localStorage.getItem(storageKey+'_model');if(Array.from(model.options).some(o=>o.value===saved))model.value=saved;}catch(_){}
    }
    model.addEventListener('change',()=>{try{localStorage.setItem(storageKey+'_model',model.value);}catch(_){}});
    $('evFichier').addEventListener('change',()=>{
        const fichier=$('evFichier').files[0];
        $('evZoneDepot').querySelector('strong').textContent=fichier?fichier.name:'Un document à traiter ?';
    });
    ['dragenter','dragover'].forEach(event=>$('evZoneDepot').addEventListener(event,e=>{e.preventDefault();$('evZoneDepot').classList.add('ev-survol');}));
    ['dragleave','drop'].forEach(event=>$('evZoneDepot').addEventListener(event,e=>{e.preventDefault();$('evZoneDepot').classList.remove('ev-survol');}));
    $('evZoneDepot').addEventListener('drop',e=>{
        if(e.dataTransfer.files.length!==1){$('evDepotStatut').textContent='Déposez un seul PDF.';return;}
        $('evFichier').files=e.dataTransfer.files;$('evFichier').dispatchEvent(new Event('change'));
    });
    $('evDepot').addEventListener('submit',async e=>{
        e.preventDefault();if($('evDeposer').disabled)return;
        const form=new FormData($('evDepot'));form.set('model',model.value);
        $('evDeposer').disabled=true;$('evFichier').disabled=true;$('evDepotStatut').textContent='Dépôt et analyse en cours…';
        $('evDepotResultat').replaceChildren();
        try {
            const d=await api(root.dataset.document,'POST',form);
            $('evDepotStatut').textContent=d.statut==='traite'?'Document traité dans son circuit habituel. Ouvrez l’assistant pour le résultat.':'Document reçu. Ouvrez l’assistant pour lire l’analyse et compléter les précisions.';
            if(d.analyse) {
                const apercu=element('div','ev-resultat-pdf');
                apercu.append(element('strong','',d.analyse.titre),element('p','ev-aide',d.analyse.resume.slice(0,500)));
                const lien=element('a','',d.resultat?.lien?'Ouvrir le module pour la suite':'Voir les précisions dans l’assistant');
                lien.href=urlInterne(d.resultat?.lien || root.dataset.assistant)?.href || root.dataset.assistant;
                apercu.append(lien);$('evDepotResultat').append(apercu);
            }
            $('evDepot').reset();$('evZoneDepot').querySelector('strong').textContent='Un document à traiter ?';
        }catch(e){$('evDepotStatut').textContent=e.message;}
        finally{$('evDeposer').disabled=false;$('evFichier').disabled=false;}
    });
    function afficherMessages(state) {
        if(!state.messages.length)return;
        $('evMessages').replaceChildren(...state.messages.slice(-2).map(m=>{
            const p=element('div','ev-mini-message');p.append(element('strong','',m.role==='user'?'Vous':'Assistant'),document.createTextNode(m.texte));return p;
        }));$('evMessages').scrollTop=$('evMessages').scrollHeight;
    }
    function uuid() {
        if(crypto.randomUUID)return crypto.randomUUID();
        const bytes=crypto.getRandomValues(new Uint8Array(16));bytes[6]=(bytes[6]&15)|64;bytes[8]=(bytes[8]&63)|128;
        const s=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');return s.slice(0,8)+'-'+s.slice(8,12)+'-'+s.slice(12,16)+'-'+s.slice(16,20)+'-'+s.slice(20);
    }
    $('evChat').addEventListener('submit',async e=>{
        e.preventDefault();const question=$('evQuestion').value.trim();if(messageEnCours||!question||!model.value)return;
        messageEnCours=true;$('evEnvoyer').disabled=true;$('evQuestion').disabled=true;erreur('');
        try {afficherMessages(await api(root.dataset.message,'POST',{message:question,model:model.value,request_id:uuid()}));$('evQuestion').value='';}
        catch(e){erreur(e.message);}finally{messageEnCours=false;$('evEnvoyer').disabled=false;$('evQuestion').disabled=false;}
    });
    api(root.dataset.assistantEtat).then(afficherMessages).catch(()=>{});
    $('evMenuQuotidien').open = false;
    $('evGroupePrecedent').addEventListener('click', () => changerGroupe(-1));
    $('evGroupeSuivant').addEventListener('click', () => changerGroupe(1));
    $('evChoisirGroupe').addEventListener('change', event => {
        afficherGroupe(event.target.value);
        event.target.value = '';
    });
    afficherMenu();choisirBriques();
    setInterval(tournerBrique,90000);
    setInterval(() => {
        if (!prefs.fige && !reduced && !interaction()
            && !$('evModules').matches(':hover, :focus-within') && !$('evGroupeAutres').open) {
            changerGroupe(1);
        }
    }, 120000);
    const parametres = new URLSearchParams(location.search);
    if (parametres.get('vue') === 'module' && urlInterne(parametres.get('module'))) {
        terminerIntro();
    } else if(root.dataset.bonjour==='1'||data.equipe_a_voir){
        intro=true;root.inert=true;$('evIntro').hidden=false;$('evIntro').focus();
        if(root.dataset.bonjour==='1'){$('evBonjour').hidden=false;$('evEquipeMatin').hidden=true;}
        if(root.dataset.bonjour==='1'){
            document.querySelector('.ev-chargement').classList.add('ev-anime');
            setTimeout(equipeMatin,5000);
        }else equipeMatin();
    }else terminerIntro();
})();
