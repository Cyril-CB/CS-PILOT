# CS-PILOT

![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)
![Database : SQLite](https://img.shields.io/badge/sqlite-%2307405e.svg)
![Langage : Python](https://img.shields.io/badge/python-3670A0.svg)
[![Site web](https://img.shields.io/badge/site-cs--pilot.fr-brightgreen)](https://cs-pilot.fr/)

## Description

Application web de gestion RH, comptable et operationnelle, conçue pour les structures de type associatif ou collectivite. Elle couvre l'ensemble du cycle RH (planning, heures, paie), la comptabilite analytique, la tresorerie, la gestion des factures et des subventions, ainsi que des outils metier specifiques au secteur (ALSH, contrats, reservations de salles…).

## Fonctionnalites

### Gestion des temps
- Planning theorique par salarie (periodes scolaires / vacances)
- Saisie des heures reelles et heures supplementaires
- Calcul automatique du solde de recuperation
- Calendrier des jours feries et vacances scolaires
- [Journée de solidarité annuelle](docs/journee-solidarite.md) : férié désigné pour un congé payé ou conventionnel, sans récupération
- Vue calendrier mensuelle

### Circuit de validation
- Demandes de recuperation avec workflow hierarchique (responsable puis direction)
- Validation mensuelle par responsable et directeur
- Historique complet des demandes et modifications
- Suivi des anomalies

### Interface sans menu (accueil en flux)

Pour la direction, la comptabilite, les responsables et les salaries porteurs
d'une delegation, le menu lateral est remplace par :

- un **accueil en fil d'actions** : uniquement ce qui attend une decision, avec
  validation / refus / approbation en un clic ;
- une zone **« A l'horizon »** : les echeances a venir mais pas immediates
  (fins de contrat, retours d'absence, etapes de subventions, taches
  planifiees), separees en une ligne RH et une ligne Echeances ;
- une **barre intelligente** qui se remplit des la premiere touche frappee,
  n'importe ou dans la page (ou Ctrl/Cmd + K), classe ensemble pages et
  enregistrements metier, tolere accents, pluriels et fautes proches, et garde
  toujours « Voir tout l'espace » comme solution de repli ;
- une **vue d'ensemble** (touche Echap, ou le bouton de la barre du bas) :
  l'application representee par zones, les themes au centre et les acces
  directs a l'exterieur ;
- **Mon espace** (le nom en haut a droite) : soldes de conges et de
  recuperations, depot d'une demande, suivi de ses demandes.

Le nom est accompagne de la **fonction** du salarie, renseignee avec les
informations de contrat (liste deroulante completable : Directeur, EJE,
Auxiliaire Puer., Agent d'accueil, Gardien...).

Les autres pages perdent leur menu et gagnent, en haut, les boutons des pages
voisines de leur zone, ainsi qu'un flux d'information quand la page s'y prete
(factures non validees, ecritures a generer, etapes en retard).

Les autres salaries conservent l'interface habituelle. L'option
d'administration **« Activer l'interface sans menu »** desactive la nouveaute
pour tout le centre, et chaque utilisateur concerne peut revenir au menu
classique depuis « Mon espace ».

### Multi-profils (5 profils)
- **Salarie** : saisie de ses heures, consultation de son solde, demandes de recup
- **Responsable** : validation equipe, vue "Mon equipe" hebdomadaire par secteur
- **Comptable** : acces aux exports et a la preparation de paie
- **Directeur** : administration complete, validation finale
- **Prestataire paie** : acces dedie a la preparation de paie

### Preparation de la paie
- Module de preparation de paie avec statut par salarie
- Le statut « traité » référence les données vérifiées : contrats, absences, justificatifs liés et variables affichés. Une modification pertinente impose une nouvelle vérification ; les anciennes pages sont refusées.
- Variables de paie configurables
- Informations complementaires salaries
- Generation de contrats de travail a partir de modeles DOCX
- Export Excel (openpyxl)

### Gestion des absences
- Suivi des absences par type et par salarie
- Conflits refusés, origine des reports conservée et récupérations appliquées atomiquement
- [Fonctionnement, migration et limites du lot B7/B8/B9](docs/coherence-rh.md)

### Forfait jours
- Calendrier forfait jour (jours ouvres pre-remplis en "travaille", hors feries)
- Saisie previsionnelle des absences (conges, RTT...), y compris sur dates futures
- Tableau de bord dedie

### Comptabilite & Finances
- Plan comptable general avec import TXT
- Plan comptable analytique avec affectation des comptes aux secteurs et actions
- Saisie et gestion des ecritures comptables avec circuit de validation (Brouillon → Validee → Exportee)
- Generation automatique d'ecritures via IA a partir des factures
- Export des ecritures comptables au format TXT
- Lots d’export conservant le fichier exact et ses lignes ; pièces complètes et équilibrées, protection après export, archivage et signalement des corrections. [Parcours, décisions métier et migration 0069](docs/exports-comptables.md).
- Import et analyse des bilans comptables par secteur (compte de resultat detaille, export PDF)
- Regles comptables pour la generation automatique d'ecritures (par type de depense ou fournisseur)
- Trésorerie : import FEC, projection de solde multi-mois, gestion des comptes avec budget N ajustable

### Gestion budgetaire
- Budgets prévisionnels initial et actualisé par compte et par secteur
- Gel de l’initial annuel et suivi en direct des écarts par secteur ou en consolidation
- Arrêtés mensuels BI, subventions rattachées, projections des factures et de la PSU, ajustements justifiés

### Gestion des factures et fournisseurs
- Gestion des factures avec import PDF et extraction IA des informations
- Circuit de validation des factures (responsable / direction)
- Annuaire des fournisseurs avec aliases IA et codes comptables
- Approbation des factures par les responsables

### Subventions et benevoles
- Gestion des dossiers de subventions organises par type de financeur (SUBV. GLOBAL, CAF PS, CAF, VILLE, METROPOLE, ETAT, AUTRES — types personnalisables : creation / suppression)
- Statut d'avancement editable par dossier (nouveau projet / en cours / accepte / refuse), conserve pour les tableaux de bord
- Répertoire des bénévoles avec activité, compétences, disponibilités et suivi des heures.
- Accès automatique pour les responsables à leurs bénévoles rattachés, via le menu **Bénévoles** ou la zone **Vie associative**.
- La direction et la comptabilité peuvent accorder à plusieurs salariés ou responsables l'accès au répertoire complet et au suivi des heures depuis **Délégations → Gestion des bénévoles**.
- Le bouton **Exporter en Excel** télécharge les fiches visibles dans le répertoire et leur total d'heures pour l'année affichée. Le fichier est modifiable dans Excel.

### Formations

- [Demandes individuelles et collectives, décisions, courriers PDF et suivi OPCO](docs/formations.md).
- Tableau annuel, délégation, plafond horaire Uniformation et relances des pièces manquantes.

### Stagiaires
- Fiche des stagiaires accueillis (etudes, lieu d'etudes, tuteur dans la structure, periode)
- Emploi du temps par demi-journee : le secteur qui accueille le stagiaire chaque matin et chaque apres-midi
- Annonce la veille (le vendredi pour le lundi) dans le fil d'actions du responsable du secteur d'accueil, avec bouton personnel « J’ai lu »
- Anonymisation automatique six mois apres la fin du stage (« Stagiaire-numero »)
- [Droits, regles et limites](docs/stagiaires.md)

### CSE (Comite Social et Economique)
- Accessible depuis le menu **RH & Paie**
- Designation des membres du CSE par la direction et la comptabilite (liste deroulante des salaries, ajout / suppression)
- Espace reserve aux membres du CSE :
  - Message a l'attention des salaries avec date de validite (un seul message affiche a la fois ; archivage automatique a l'expiration)
  - Budget simplifie : soldes de depart banque / caisse (avec date), entrees et sorties (date, montant, commentaire)
  - Bilan annuel imprimable reprenant l'ensemble des mouvements de l'annee selectionnee
- Bandeau "Message du CSE a lire" en haut du tableau de bord (ouverture dans une fenetre, compatible mobile) ; le bandeau ne disparaît que si le salarié confirme « J'ai lu et ne souhaite plus voir le message », et ce choix est individuel
- Tant que cette fenêtre est ouverte, le focus reste dans le dialogue, même si un script tente de le déplacer ; la navigation habituelle reprend à sa fermeture.

### Messages de la direction

- Direction et comptabilité : **RH & Paie → Messages de la direction**.
- Notes de service avec titre facultatif, auteur connecté et date limite incluse.
- Un seul message direction actif ; remplacement, expiration et retrait conservent les archives.
- Bandeau sur les accueils du personnel interne, distinct du CSE ; confirmation de lecture personnelle et persistante.
- Notification e-mail optionnelle respectant les préférences de chaque salarié.
- Barre intelligente : `message`, `messages`, `info salarié`, `infos salariés`,
  `note de service`, `communication interne`, `note interne`, etc.
- [Droits, fonctionnement, migration 0080 et vérifications](docs/messages-direction.md).

### Tableau de bord direction
- Vue d'ensemble effectifs, absences, validations et anomalies
- Demandes de recuperation en attente et top conges cumules
- Barre de recherche intelligente (direction / comptabilite / responsables, ces derniers dans le perimetre de leur equipe et de leur secteur) : detecte l'intention et redirige vers la bonne page ou le bon enregistrement (facture par numero, fiche fournisseur, budget d'une action ou d'un secteur, tresorerie, subventions, bilan/CR, absences ou fiche temps d'un salarie, contrats du mois...). Reconnait les periodes, les synonymes, le singulier/pluriel, les formulations naturelles et les fautes proches ; propose un choix en cas d'ambiguite

### Reservations de salles
- Gestion des reservations de salles avec recurrences
- Exclusion automatique des vacances et jours feries
- Calendrier visuel des reservations

### Planificateur de taches (Time Blocking)
- Gestionnaire de taches personnel inspire de FlowSavvy (epure), accessible depuis le menu **Mon espace** par tous les salaries internes (salarie, responsable, comptable, direction)
- Planning strictement prive : chaque utilisateur ne voit que ses propres taches (meme la direction n'a acces qu'a son propre planning, et personne ne voit celui d'un autre)
- Ajout de taches (duree estimee, echeance optionnelle, priorite, preference matin / apres-midi, possibilite de decoupage) et d'evenements fixes (rendez-vous, reunions)
- Organisation automatique du planning par optimisation sous contraintes (moteur integre) : equilibrage de la charge par jour, repartition des taches substantielles (max 3 taches d'au moins 1 h par jour, seuil qui monte a 4, 5... quand tous les jours possibles sont pleins, sauf contrainte d'echeance ou d'evenement fixe) pour bien etaler plutot que regrouper, micro-pauses sur les journees chargees, respect des horaires de travail, blocage prioritaire des evenements fixes, repartition des longues missions sur plusieurs jours, sans planifier dans le passe (les taches du jour deja ecoule partent au lendemain)
- Bouton **Replanifier** et replanification automatique a chaque ajout
- Glisser-deposer un bloc sur le calendrier pour le repositionner : il est alors verrouille (la replanification ne le deplace plus) ; deverrouillage possible pour le rendre a l'optimiseur
- Taches recurrentes (quotidien / hebdomadaire / mensuel) placees la ou il reste de la place
- Suivi depuis le calendrier : marquer effectuee, reporter, planifier la fin d'une tache, modifier, supprimer
- Code couleur selon la proximite de l'echeance ; vues jour / semaine / mois avec navigation simple
- Horaires de travail repris automatiquement du planning theorique du salarie (menu « Mon planning ») : aucune ressaisie. A defaut de planning, horaires par defaut lundi-vendredi 09:00-12:30 / 13:30-17:30 (et 09:00-12:30 / 14:00-18:00 pour la direction au forfait jours)

### Notifications par email
- Envoi de notifications via Gmail (SMTP)
- Notifications automatiques sur les demandes de recuperation (creation, validation, refus)
- Relance manuelle de l’acteur attendu : salarié, responsable puis direction
- Configuration via l'interface d'administration (identifiants chiffres en base)

### Proposer une amélioration

- Depuis la recherche ou l’accès permanent, décrire un besoin en langage naturel,
  reprendre le contexte et joindre un outil ou un exemple (Excel, PDF, etc.).
- Retrouver ses propositions et réessayer un mail en échec ; direction et
  comptabilité peuvent aider à transmettre les demandes du centre.
- Envoi à `support@cs-pilot.com` via la messagerie configurée du centre, avec une
  référence unique et une fiche JSON structurée jointe au mail.
- [Parcours, pièces jointes et contrat du mail](docs/propositions-amelioration.md).

### Outils specifiques
- Produits d’entretien : catalogue, besoins par lieu, regroupement des commandes et notification interne à la réception ; récupération organisée hors application.
- Sites physiques : files de fournitures et responsables distincts par site, séparés des produits d’entretien. [Configuration, droits et migration](docs/sites-approvisionnement.md).
- ALSH : pilotage des Accueils de Loisirs sans Hebergement (tableau de bord croisant donnees comptables et pedagogiques). Le responsable du secteur **Enfance** accède à la consultation et à la saisie NOÉ, sans modification analytique ; la configuration reste réservée aux gestionnaires direction/comptabilité. [Droits et vérifications](docs/analyse-alsh-acces.md).
- Pesee ALISFA (avec integration IA)
- Assistant RH (avec integration IA)
- Planning enfance

### Administration
- Gestion des utilisateurs (creation, modification, secteurs, responsables hierarchiques)
- Gestion des secteurs
- Gestion des cles API
- Parametres personnels (email, preferences de notifications)
- Systeme de migration de base de donnees avec suivi des versions
- Copies ponctuelles SQLite/documents et export applicatif complet chiffré, restauration vierge vérifiée, reprise atomique des migrations. [Procédure de résilience](docs/resilience.md).
- Page d'administration systeme

### Securite
- Authentification par login/mot de passe
- Journal des acces consultable par la direction et la comptabilite (Administration > Securite) : connexions reussies, echecs de connexion, demandes de reinitialisation et changements de mot de passe (consultation directe ou export CSV)
- Migration automatique des anciens hash SHA256 vers werkzeug (bcrypt)
- Cle secrete chargee depuis variable d'environnement (generee automatiquement au premier demarrage)
- Récupération par lien signé à usage unique valable 30 minutes, sans révoquer les sessions avant confirmation.
- En-têtes HTTP défensifs et interdiction de cache des téléchargements de sauvegarde. [Vérifications côté Nginx](docs/durcissement-http.md).
- Protection contre le path traversal sur les sauvegardes
- Validation stricte des noms de fichiers

## Documentation

- **[Budget initial et actualisé](docs/budget-actualise.md)** — arrêté explicite, référence annuelle complète, modes par compte 63/64 et simulateur sans modification des fiches salariés.
- **[Budget figé et suivi en direct](docs/budget-suivi.md)** — subventions, arrêtés et comptes suivis, crèches et PDF.
- **[Fiches mensuelles : signatures et réouverture](docs/fiches-mensuelles.md)** — contenu approuvé, corrections après signature, circuit ordonné, confirmation historique et migrations 0065/0067.
- **[Guide de démarrage rapide](docs/quick-start.md)** — installation, premier lancement, configuration initiale, création des salariés et de leur fiche RH.
- **[Interface sans menu](docs/interface-sans-menu.md)** — l'accueil en fil d'actions, la barre intelligente, la vue d'ensemble par zones, et comment revenir au menu classique.

## Installation

### Option 1 : Executable Windows (recommande)

Telechargez le dernier executable `.exe` depuis les releases GitHub. Aucune installation requise : Python, les dependances et les fichiers de l'application sont integres. La base de donnees et les documents sont stockes dans `%LOCALAPPDATA%\cspilot`.

Double-cliquer sur l'executable pour lancer l'application.

### Option 2 : Depuis les sources

#### Prerequis

- Python 3.8 ou superieur
- pip (gestionnaire de paquets Python)

#### Mise en place

1. Placer le dossier du projet ou vous le souhaitez (ex: `C:\Apps\CS-PILOT`)

2. Installer les dependances :
   ```
   pip install -r requirements.txt
   ```

#### Lancement

**Sous Windows** : double-cliquer sur `LANCER.bat`

**En ligne de commande** :
```
python app.py
```

> **Note** : le fichier `.env` (contenant la cle secrete Flask) est genere automatiquement au premier demarrage si absent. Aucune configuration manuelle n'est necessaire.

L'application est accessible sur `http://localhost:5000`.

### Acces depuis le reseau local

Sur le PC serveur, relever l'adresse IP (`ipconfig` sous Windows). Depuis les autres postes, acceder a `http://<adresse-ip>:5000`.

## Premiere connexion

Lors du premier acces a l'application (aucun compte existant), un assistant de configuration vous guidera pour creer le compte administrateur initial.

Ce compte sera automatiquement de profil **Directeur** (acces complet). Le mot de passe doit respecter les regles de securite : 8 caracteres minimum, au moins une majuscule, une minuscule et un caractere special.

## Structure du projet

```
CS-PILOT/
├── app.py                     # Point d'entree Flask
├── database.py                # Gestion de la base SQLite
├── backup_db.py               # Copies ponctuelles SQLite / documents
├── resilience_cli.py          # Export complet chiffré, restauration vierge, diagnostic
├── resilience.py              # Vérification des données et des archives
├── migration_manager.py       # Systeme de migrations
├── utils.py                   # Utilitaires (decorateurs, chiffrement)
├── navigation.py              # Carte des zones et pages (interface sans menu)
├── interface_flux.py          # Activation et contexte de l'interface sans menu
├── flux_accueil.py            # Zone « A l'horizon » de l'accueil
├── flux_infos.py              # Flux d'information par page
├── requirements.txt           # Dependances Python
├── LANCER.bat                 # Script de lancement Windows
│
├── blueprints/                # Modules fonctionnels Flask
│   ├── auth.py                # Authentification
│   ├── accueil.py             # Accueil sans menu et « Mon espace »
│   ├── dashboard.py           # Tableau de bord salarie
│   ├── dashboard_direction.py # Tableau de bord direction
│   ├── saisie.py              # Saisie des heures
│   ├── planning.py            # Planning theorique
│   ├── validation.py          # Validation mensuelle
│   ├── recup.py               # Demandes de recuperation
│   ├── suivi.py               # Suivi et anomalies
│   ├── exports.py             # Exports Excel/PDF
│   ├── exportation.py         # Export ecritures comptables (TXT)
│   ├── admin.py               # Gestion des utilisateurs
│   ├── administration.py      # Administration systeme
│   ├── securite.py            # Journal des acces (securite)
│   ├── backup.py              # Sauvegardes
│   ├── absences.py            # Gestion des absences
│   ├── variables_paie.py      # Variables de paie
│   ├── infos_salaries.py      # Informations salaries
│   ├── prepa_paie.py          # Preparation de la paie
│   ├── generation_contrats.py # Generation de contrats (DOCX)
│   ├── forfait.py             # Forfait jours
│   ├── mon_equipe.py          # Vue equipe hebdomadaire
│   ├── planning_enfance.py    # Planning enfance
│   ├── alsh.py                # Pilotage ALSH
│   ├── pesee_alisfa.py        # Pesee ALISFA (IA)
│   ├── assistant_rh.py        # Assistant RH (IA)
│   ├── tresorerie.py          # Tresorerie (import FEC, projection)
│   ├── comptabilite_analytique.py # Plan comptable analytique
│   ├── plan_comptable_general.py  # Plan comptable general
│   ├── ecritures.py           # Ecritures comptables (IA + validation)
│   ├── regles_comptables.py   # Regles comptables pour l'IA
│   ├── bilan_secteurs.py      # Bilans comptables par secteur
│   ├── budget.py              # Budgets previsionnels par secteur
│   ├── factures.py            # Gestion des factures (import PDF, IA)
│   ├── fournisseurs.py        # Annuaire des fournisseurs
│   ├── subventions.py         # Gestion des subventions (kanban)
│   ├── benevoles.py           # Gestion des benevoles
│   ├── salles.py              # Reservations de salles
│   ├── cse.py                 # CSE (membres, messages, budget, bilan)
│   ├── planificateur.py       # Planificateur de taches (Time Blocking)
│   ├── parametres.py          # Parametres personnels
│   ├── api_keys.py            # Gestion des cles API
│   └── notifications.py       # Notifications email
│
├── planificateur_engine.py    # Moteur d'optimisation du planificateur (pur)
├── migrations/                # Fichiers de migration SQL
├── templates/                 # Templates HTML (Jinja2)
├── static/                    # CSS, JS, images
└── tests/                     # Tests pytest
```

## Configuration

Le fichier `.env` est genere automatiquement au premier demarrage dans le meme dossier que la base de donnees. Vous pouvez l'editer manuellement si besoin.

| Variable | Description | Defaut |
|---|---|---|
| `SECRET_KEY` | Cle secrete Flask pour les sessions (generee automatiquement) | — |
| `BEHIND_PROXY` | Mettre `true` si l'application est derriere un proxy/tunnel (ngrok, Cloudflare…) | `false` |
| `MAX_UPLOAD_MO` | Taille maximale d'un envoi de fichier, **en megaoctets** (justificatifs d'absence, contrats, modeles DOCX, imports comptables, lots de factures). Au-dela, la requete est refusee avec un message « Envoi trop volumineux ». Une valeur absente, non numerique ou inferieure ou egale a 0 est ignoree : l'application journalise l'anomalie et reprend la valeur par defaut. | `256` |

## Configuration des notifications email (Gmail)

L'application peut envoyer des notifications par email via un compte Gmail. Aucune dependance supplementaire n'est requise (utilisation de la bibliotheque standard Python `smtplib`).

### Etape 1 : Preparer le compte Gmail

1. Connectez-vous au compte Google qui servira d'expediteur
2. Allez sur **myaccount.google.com** > **Securite**
3. Activez la **Verification en 2 etapes** si ce n'est pas deja fait
4. Retournez dans **Securite** > **Mots de passe des applications**
   - Si vous ne voyez pas cette option, cherchez "Mots de passe des applications" dans la barre de recherche du compte Google
5. Creez un nouveau mot de passe d'application :
   - Nom : `CS-PILOT`
   - Copiez le code a 16 caracteres genere (format `xxxx xxxx xxxx xxxx`)

> **Important** : le mot de passe habituel du compte Gmail ne fonctionnera pas. Il faut obligatoirement un mot de passe d'application.

### Etape 2 : Configurer dans CS-PILOT

1. Connectez-vous en tant que **directeur** ou **comptable**
2. Menu **Administration** > **Notifications email**
3. Remplissez les champs :
   - **Adresse email** : l'adresse Gmail (ex: `notifications@gmail.com`)
   - **Mot de passe d'application** : le code a 16 caracteres (sans espaces)
   - **Serveur SMTP** : `smtp.gmail.com` (pre-rempli)
   - **Port** : `587` (pre-rempli)
4. Cliquez sur **Enregistrer la configuration**
5. Cliquez sur **Envoyer un email de test** pour verifier

Les identifiants sont chiffres avant d'etre stockes en base de donnees (meme mecanisme que les cles API).

### Etape 3 : Renseigner les adresses email des utilisateurs

Pour que les notifications fonctionnent, chaque utilisateur concerne doit avoir une adresse email configuree :
- Menu **RH & Paie** > **Infos Salaries** > selectionner un salarie > modifier l'email

### Notifications disponibles

| Notification | Declencheur | Destinataire |
|---|---|---|
| Nouvelle demande de recup | Salarie cree une demande | Responsable du secteur |
| Demande validee par responsable | Responsable valide | Direction |
| Demande validee definitivement | Direction valide | Salarie |
| Demande refusee | Responsable ou direction refuse | Salarie |
| Relance validation fiches | Directeur clique sur "Relancer" | Acteur(s) de l’étape courante |

Les 4 premieres notifications sont envoyees automatiquement lors de l'action correspondante. La relance est declenchee manuellement via un bouton sur la page "Vue ensemble validation".

## Depannage

### L'application ne demarre pas
- Verifier Python : `python --version`
- Reinstaller les dependances : `pip install -r requirements.txt --force-reinstall`

### Impossible de se connecter
- Verifier que l'application tourne (messages visibles dans la console)
- Utiliser `http://localhost:5000` (pas https)

### Erreur de base de donnees
- Utiliser la page Administration pour verifier l'etat des migrations
- Arrêter les accès, diagnostiquer puis restaurer dans un emplacement vierge selon [la procédure de reprise](docs/resilience.md). La restauration à chaud depuis le navigateur est désactivée.

## Versionnement

Le numero de version suit le format `1.1.XXXX`, où `XXXX` correspond a la derniere migration de base de donnees appliquee. La version est calculee automatiquement et affichee sur la page Administration et dans le pied de page.

---

**Developpe avec** : Python, Flask, SQLite

## Mises à jour depuis l’application

Les directeurs et comptables peuvent vérifier puis installer les nouveautés depuis
**Mise à jour**. Le lancement supervisé prend en charge sauvegarde complète,
dépendances, migrations, redémarrage et contrôle de disponibilité. Voir le
[parcours de mise à jour et son activation](docs/mises-a-jour.md).

### Fournisseurs IA

Le catalogue des modèles et les paramètres d’appel sont documentés dans
[Configuration des modèles IA](docs/modeles-ia.md). L’assistant flottant de
questions sur les pages est retiré ; l’assistant RH et la pesée ALISFA restent
accessibles dans leurs modules.

### Veille du centre

La [veille du centre](docs/veille.md) suit des sources publiques chaque nuit,
propose une sélection par secteur et commune et peut classer les PDF de
confiance dans la bibliothèque. La direction et la comptabilité activent la
collecte et, séparément, les résumés IA.

### Assistant personnel — première version

Une première version du [nouvel espace de travail](docs/espace-vivant.md) est
disponible pour les essais locaux, désactivée par défaut dans les options.
Elle ajoute un accueil à briques pour les profils de gestion et Pilotage sur
ordinateur, une bibliothèque Markdown commune et des projets privés à
participants choisis. Les téléphones et les autres salariés gardent le menu
classique. Bibliothèque et projets sont également accessibles séparément.

La page directe `/assistant` propose un dialogue avec les modèles configurés,
des consultations de CSPILOT et une petite mémoire personnelle. Elle est ouverte
à la direction, la comptabilité, aux responsables et aux salariés du secteur
Pilotage, dans leurs périmètres actuels. Des accès dédiés sont proposés dans les menus autorisés.
Le lot 4 ajoute une boîte de réception de PDF numériques originaux : commentaire
facultatif, résumé, précisions et créations dans les circuits existants selon
les droits du compte. Les annexes scannées sont conservées et signalées comme
non analysées ; les scans seuls restent exclus. Un dépôt personnel peut être
supprimé sans toucher aux dossiers et pièces créés. Les informations déjà présentes
sont conservées. Le nouvel accueil optionnel permet aussi le dépôt, avec poursuite sur la page assistant.
[Accès, mémoire, limites et fonctionnement](docs/assistant-personnel.md).
Le lot 5 permet de préparer un rendez-vous ou une tâche dans la conversation,
de relire/modifier la proposition puis de confirmer sa création personnelle.
Le comparatif de priorité du planificateur est conservé, avec zéro, une ou deux
tâches de référence. Aucun élément n’est créé sur la seule réponse du modèle.
