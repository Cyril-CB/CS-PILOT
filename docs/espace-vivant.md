# Espace de travail — première version à tester localement

## Activer le parcours

Sur une installation locale à jour, se connecter en direction ou comptabilité,
ouvrir **Administration → Options** et cocher **Essayer le nouvel espace de
travail**. Revenir à l’accueil ou se reconnecter pour essayer l’introduction.
L’option `espace_vivant_actif` est **désactivée par défaut**. La migration ne
change pas la présentation. Aucune clé IA n’est nécessaire pour la navigation,
les briques, la bibliothèque ou les projets.

La migration **0092** crée cinq tables sans transformer les données métier.
Suivre la procédure habituelle de [mise à jour](mises-a-jour.md) sur une copie
locale, sans exécuter une migration dans un worker actif. L’installation neuve
utilise le même schéma idempotent. Aucune dépendance supplémentaire.

Pour récupérer ce lot avant fusion, sélectionner la branche `feat/espace-vivant`
dans la copie locale du code. Pour une copie de base existante, arrêter
l’application puis appliquer les migrations avec le chemin de cette copie :

```bash
python resilience_cli.py migrer --data-dir CHEMIN_COPIE_LOCALE --application-arretee
python app.py
```

Conserver la configuration locale habituelle du dossier de données au lancement.
Pour une installation neuve isolée, `python app.py` crée le schéma directement.

| Compte / appareil | Présentation quand l’option est active |
| --- | --- |
| Direction, comptabilité, responsable sur ordinateur | Nouvel espace |
| Salarié du secteur Pilotage, casse et espaces extérieurs ignorés | Nouvel espace |
| Autre salarié, avec ou sans délégation | Menu classique, missions conservées |
| Prestataire paie | Parcours classique dédié |
| Téléphone, y compris pour un profil de gestion | Menu classique |

**Revenir au menu classique** garde le choix personnel déjà utilisé par Flux.
**Essayer la nouvelle interface** permet de revenir. Désactiver la nouvelle
option restaure la présentation précédente du centre, en tenant compte de
l’option historique `interface_sans_menu_active`.

## Connexion et premier regard de la journée

Après une connexion réussie : logo, bonjour personnel et barre de progression
pendant cinq secondes. C’est une introduction volontaire, pas une mesure du
travail du serveur. Le rechargement de l’accueil ne la rejoue pas.

Au premier accès de la journée applicative, **Votre secteur aujourd’hui**
présente l’équipe personnelle : secteur, rattachés et responsables associés
selon le périmètre de Mon équipe, sous contrat à cette date. La direction voit
également cette synthèse de son propre périmètre ; cela ne modifie pas les droits
de la page hebdomadaire. Les motifs et commentaires d’absence sont toujours
masqués dans cette synthèse. Un planning prévisionnel ne prouve pas une présence.
Si le planning applicable ne prévoit aucun créneau ce jour-là, la synthèse
affiche **Ne travaille pas aujourd’hui**. Sans planning applicable ou créneau
complet, sans confirmation d’un jour non travaillé, elle affiche **Sans
horaire renseigné**.
La grille native est limitée au lundi–vendredi ; le week-end, un message invite
à consulter les plannings, sans inventer des horaires.

**Accéder à CS-PILOT** acquitte la vue pour ce compte et cette date, puis demande
le plein écran. Le navigateur exige un geste humain : une page ne peut pas
simuler F11 dès la connexion. En cas de refus, l’application reste utilisable.
Échap ou le bouton de plein écran dans l’en-tête permettent de sortir.
L’acquittement de l’équipe est indépendant de l’activation du plein écran.

## Accueil, temporalité et stabilité

Quatre briques occupent deux colonnes : actions en attente dans les droits du
compte, équipe du jour, agenda personnel, projets et découverte de la
bibliothèque, du budget, de la préparation de paie ou de la réception PDF.
Les briques donnent un aperçu et des liens. Les formulaires, validations,
filtres et pièces restent dans leurs **modules complets**.

Les urgences et décisions réelles passent avant les suggestions de calendrier.
Elles restent stables. Les autres briques peuvent tourner une par une toutes les
90 secondes ; le groupe de modules affiché change toutes les deux minutes. Une
interaction, le survol, la sélection de texte, un module actif, un onglet masqué
ou le réglage système de réduction des animations suspendent cette rotation.
Les données sont actualisées avec **Actualiser** ; cette première version ne
rafraîchit pas les données métier automatiquement en arrière-plan.

**Figer l’espace** stabilise la disposition ; une épingle stabilise une brique
individuelle. Actualiser conserve les places encore disponibles. Les quatre
identifiants de disposition sont mémorisés localement par compte. Les épingles
et préférences sont conservées, chiffrées, côté serveur.

Ces suggestions initiales ne constituent pas un calendrier de paie imposé :

| Période | Accent proposé |
| --- | --- |
| 1–8 | Fiches, validations et clôture du mois précédent |
| 9–16 | Dossiers, finances, vie associative |
| 17–24 | RH, préparation de paie, plannings |
| 25–fin du mois | Travail restant et préparation du mois suivant |

Un repère saisonnier rappelle bilans/budgets en janvier–février, subventions et
bilans en mars–avril, été en mai–août, rentrée/budget en septembre–octobre et fin
d’année en novembre–décembre. Le budget est davantage proposé à partir de
septembre. Les règles sont déterministes et sans appel IA ; un calendrier
personnalisable par centre et des briques propres à chaque module restent à
construire au fil des essais.

**Au quotidien** regroupe les raccourcis autorisés et démarre replié à chaque
connexion. Les favoris restent visibles en liste. Le menu présente un groupe de
modules à la fois, avec jusqu’à trois liens visibles et le reste dans **Autres
liens du groupe**. Un groupe à un seul lien affiche directement ce lien.
Les flèches et la liste **Tous les modules** permettent de choisir un groupe
sans attendre la rotation. Le survol du menu, le focus clavier ou l’ouverture
des autres liens suspendent la rotation des groupes. La barre intelligente
permet toujours d’ouvrir directement une page. Les pages vues au
moins trois fois sur **30 jours inclusifs** remontent parmi les favoris ; un
rechargement dans les dix minutes ne recompte pas la visite. Une page récemment
utilisée reste proposée et le budget peut faire remonter subventions et bilans.
On peut épingler huit favoris et retirer une suggestion apprise. Les comptes
sont isolés : seuls endpoint, jour et fréquence sont stockés, jamais recherche,
salarié, document ou numéro de dossier. Les anciennes visites du compte sont
purgées à la visite suivante.

La page d’accueil reste l’ossature et charge les pages natives dans un cadre de
même origine. Leurs scripts et formulaires gardent leurs contrôles de droits et
CSRF. Les pages ouvertes depuis un groupe de la **Vue d’ensemble** restent
dans le même cadre, comme les raccourcis directs. Les gestes du navigateur
pour ouvrir un lien dans un autre onglet restent disponibles. L’URL extérieure
conserve le module pour les retours précédent/suivant.
**Ouvrir à part** affiche le module seul dans un nouvel onglet. Le module
conserve son habillage, ses formulaires et son thème. **Mon espace** retourne
à l’accueil du nouvel espace. Si le module ne peut pas s’afficher dans le cadre,
le lien **Ouvrir en vue classique** donne accès à sa page habituelle.
Les téléchargements et liens externes gardent leur fonctionnement habituel.
Sur petit ordinateur, on peut revenir au menu classique.

L’espace et ses modules s’affichent en thème clair par défaut. Le bouton de
thème dans l’en-tête change leur apparence et mémorise le choix dans le
navigateur.

## Bibliothèque commune

La [veille du centre](veille.md) peut aussi enrichir une section PDF distincte
et proposer trois titres dans une brique de l’accueil.

Direction et comptabilité ajoutent et modifient les documents ; les utilisateurs
de l’assistant les lisent. Catégories libres sur quatre niveaux maximum, titre,
résumé, référence de la source et version/date. Import `.md` UTF-8 de 60 Ko
maximum ou saisie du texte (60 000 caractères). L’édition vérifie la révision
pour éviter d’écraser une autre modification. Le Markdown peut être téléchargé.
Le texte est affiché échappé, sans HTML actif et sans récupération d’URL.

Dans l’assistant, choisir au maximum **trois documents et un projet**. Les textes
choisis sont réellement envoyés au fournisseur avec la question et peuvent être
cités C1, C2… Les outils existants conservent leurs sources S1, S2… Chaque
chapitre peut aller par défaut jusqu’à la limite de la bibliothèque (60 000
caractères). La sélection est limitée par défaut à 160 000 caractères après
mise en forme (JSON, métadonnées comprises). La direction et la comptabilité
peuvent régler ou rétablir les deux plafonds dans **Clés API → Contexte
documentaire de l’assistant**. Le maximum est de 60 000 par chapitre et 240 000
pour la sélection ; le total doit être au moins égal au plafond par chapitre.
En cas de dépassement, l’assistant ne coupe pas les chapitres et ne les envoie
pas. Le fournisseur peut appliquer sa propre limite.
L’assistant ne consulte pas automatiquement toute la bibliothèque.

Aucun chapitre de convention collective n’est prérempli ni certifié à jour.
Le gestionnaire renseigne source et version. Cette première version conserve
au maximum 500 documents et ne propose pas encore d’historique éditorial, de
suppression, d’indexation vectorielle ou d’OCR.

## Projets privés à participants choisis

Les utilisateurs de l’assistant peuvent créer un projet et inviter du personnel
interne actif, jusqu’à 50 participants créateur compris. Les salariés invités
hors Pilotage l’ouvrent avec leur menu classique ; cela ne leur ouvre ni la
bibliothèque commune ni l’assistant. Un projet n’apparaît jamais à un directeur
non invité. Le créateur gère paramètres et participants ; tous les participants
contribuent aux étapes et références. Les comptes désactivés perdent l’accès.

Premières briques : présentation/objectifs, statut, début/fin, planning d’étapes
avec jour/heure et référent, suivi fait/à faire, documents Markdown partagés,
liens HTTPS, références à la bibliothèque, à une ou plusieurs subventions et à
des bénévoles. Chaque contribution vérifie les droits et la révision. Archiver
suspend les contributions et le créateur peut rouvrir. Limites : 50 étapes,
50 références et 100 projets affichés par participant. Le créateur reste
participant ; s’il est désactivé, le transfert de gestion reste à développer.

Une référence métier est proposée et résolue **selon les droits du lecteur** :
être participant ne révèle ni dossier financier ni bénévole hors périmètre.
Ces droits sont revérifiés pour le contexte IA. Les références de bibliothèque
ne chargent pas automatiquement le texte : le choisir dans l’assistant si utile.
Les liens externes ne sont jamais téléchargés par le serveur. Les notes ajoutées
au projet sont explicitement partagées avec tous ses participants.

Le planning partagé ne modifie aucun agenda personnel. Les idées de l’IA restent
dans la conversation privée : aucune publication dans le projet, invitation,
création d’étape ou notification automatique. Le retrait d’un participant
invalide son contexte d’assistant, y compris les échanges et souvenirs pouvant
reprendre l’ancien projet. Une source modifiée pendant un appel fait refuser
la réponse devenue périmée. Les éditions détaillées, échanges de projet et
intégrations d’agenda pourront suivre les premiers essais.

L’ajout de ces entrées dans le menu préserve la mémoire personnelle existante.
Les changements réels de périmètre, notamment les participations aux projets,
conservent la remise à zéro protectrice de l’assistant.

## Réception PDF et assistant à droite

Le dépôt avec commentaire facultatif et le mini-dialogue utilisent exactement
les API de l’[assistant personnel](assistant-personnel.md). Le modèle choisi
persiste et la conversation reste personnelle. La réception peut créer dans les
circuits déjà autorisés ; les précisions et le résultat détaillé s’ouvrent dans
la page assistant. Les quotas restent ceux de l’assistant. Aucun nouveau
fournisseur, outil distant, entraînement ou collecte n’est activé par ce lot.

## Données et vérifications locales

Documents, projets et préférences sont chiffrés en SQLite avec le mécanisme de
l’installation. Participants et fréquences servent au filtrage et ne contiennent
pas les textes. Les cinq tables sont couvertes par le diagnostic et la copie
SQLite ; les contenus chiffrés sont vérifiés et rechiffrés lors d’une restauration
avec changement de clé. Aucun répertoire de fichiers métier n’est ajouté.

Pour essayer : vérifier les quatre profils concernés, un salarié hors Pilotage
avec délégation, un invité classique et un prestataire ; tester un téléphone,
une reconnexion dans la journée, le jour suivant, les droits de référence et un
retrait de participant. La qualité IA reste à apprécier avec les documents du
centre, après les tests locaux des circuits et autorisations.
