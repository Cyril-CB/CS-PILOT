# Assistant personnel — lots 1 à 5 et espaces de travail

Ouvrir directement **`/assistant`** après installation de la mise à jour et des
migrations 0084 à 0086. La bibliothèque et les projets (migration 0092) ajoutent
des sources sélectionnées explicitement dans la conversation. L’assistant et la
bibliothèque sont maintenant accessibles dans les menus et la barre intelligente
des comptes autorisés. Le [nouvel accueil optionnel](espace-vivant.md) propose
aussi un dépôt PDF et un mini-dialogue via les mêmes API et droits.

Sur **Mon assistant**, les chapitres sélectionnés et le PDF éventuellement
associé servent à la question en cours. Après une réponse réussie, ils sont
désélectionnés ; le projet sélectionné et les échanges restent affichés.
**Retirer les documents** vide la sélection de chapitres avant l’envoi.
En cas d’erreur, la sélection est conservée pour réessayer.

## Accès et fournisseurs

Direction, comptabilité et responsables ont accès à la page. Les salariés
rattachés à un secteur nommé **Pilotage** y ont également accès : comparaison
sans distinction de casse, en ignorant les espaces de début et de fin. Les
prestataires externes restent exclus. Le secteur Pilotage n’accorde pas de
nouveaux droits aux données métier : un salarié conserve son propre planning,
ses accès personnels et ses éventuelles délégations.

Le dialogue utilise les clés API déjà configurées dans l’installation. La
direction et la comptabilité peuvent définir dans **Clés API** un modèle qui
s’applique à tous les profils pour le dialogue et l’analyse des PDF. En
sélection automatique, le serveur utilise le premier modèle disponible dans
l’ordre du catalogue. Si la clé du modèle imposé devient indisponible, les
utilisateurs peuvent continuer à déposer leurs PDF pour analyse ultérieure et
utiliser leur mémoire. Les clés restent côté serveur.
Seules les informations utiles à la demande et les souvenirs retenus sont
envoyés au fournisseur utilisé. Sans clé, l’écran de mémoire reste utilisable.
Il n’y a pas de bascule automatique vers un autre fournisseur.

## Consultations proposées

- **Rechercher** une page ou un dossier : même moteur et mêmes filtres que la
  recherche actuelle. Pour les salariés de Pilotage, recherche dans la carte de
  navigation autorisée uniquement ; aucune extension de la recherche métier.
- **Priorités** : cartes du fil d’actions du profil et éléments de l’horizon.
- **Planificateur** : douze blocs personnels maximum, d’aujourd’hui à J+14 inclus.
  Les rendez-vous remontent par leurs blocs datés et conservent leurs horaires.
  Une liste distincte contient huit tâches à faire maximum, sans échéance ou
  avec une échéance jusqu’à cette borne, y compris les tâches en retard.
- **Document sélectionné** : trois pages pertinentes du PDF personnel, avec des
  liens de source vers les pages consultées. Choisir « Poser une question sur ce
  PDF » dans la boîte de réception. Le document n’est pas partagé avec les autres
  utilisateurs, y compris la direction.

Les résultats sont bornés et datés. Un résultat vide ne prouve pas l’absence
d’un dossier. Les liens de source proviennent du serveur. Le texte et le résumé
produits par le modèle ne constituent pas une validation métier.

La convention collective n’est pas chargée automatiquement. Le dialogue consulte
les données et peut préparer un rendez-vous ou une tâche ; la création attend
le bouton de confirmation. Les créations documentaires ci-dessous gardent leur
traitement distinct à liste fermée.

## Actions préparées — lot 5

Dans la conversation, demander par exemple « Prépare un rendez-vous lundi de
14 h à 15 h pour le point CAF » ou « Prépare une tâche de 60 minutes pour le bilan ».
Une carte apparaît dans **Actions préparées**. La réponse du modèle ne crée rien
dans le planificateur : il faut relire la carte puis **Confirmer la création**.
Une date relative est résolue avec la date locale au moment de la demande et
affichée en date complète ; elle n’est pas réinterprétée au prochain accès.
Une date ou durée inconnue reste à compléter. Les rendez-vous passés, fins avant
le début et échéances de tâches passées sont refusés à la confirmation.

Le propriétaire peut modifier titre, description/lieu, dates, horaires, durée,
préférence de placement et fractionnement. **Enregistrer les modifications**
actualise la carte et sa révision ; les comparaisons doivent être relues.
**Abandonner** ferme une proposition sans supprimer de tâche ni de rendez-vous.
La conversation, les souvenirs, les PDF et les propositions sont indépendants.

Les propositions sont personnelles : direction, comptabilité, responsables et
salariés Pilotage travaillent uniquement dans leur propre planificateur. Le
modèle ne fournit ni propriétaire, ni ID métier, ni priorité numérique.

### Priorité et placement

Le service de création est commun au planificateur et à l’assistant. Le même
choix de références et le même calcul de priorité relative sont réutilisés :

- Aucune tâche en cours : première priorité à zéro, sans comparaison.
- Une tâche : une comparaison.
- Deux tâches ou plus : deux références distinctes, la plus et la moins urgentes
  de la fenêtre J+3 ; repli sur l’ensemble des tâches en cours si nécessaire.

Les titres sont présentés dans un ordre aléatoire, sans rang ni priorité visible.
L’utilisateur choisit « moins prioritaire », « au même niveau » ou « plus prioritaire ».
Toutes les réponses sont obligatoires et liées aux références affichées. Si les
réponses exigeraient de réévaluer une ancienne tâche, l’assistant demande de les
revoir. Le comportement de comparaison dans le planificateur reste inchangé.

Le moteur habituel place la nouvelle tâche autour de tous les blocs existants,
en respectant horaires de travail, absences, jours fériés, fractionnement et
horizon de 60 jours. Il ne déplace aucun bloc existant. Un rendez-vous crée son
propre bloc fixe ; les chevauchements connus sont signalés avant confirmation.
Si une tâche ne peut pas être entièrement placée, elle reste créée avec un message
et le lien vers le planificateur. **Replanifier**, dans ce module, reste l’action
distincte pour réorganiser globalement les créneaux selon les priorités.

### Exécution unique et conservation

Chaque proposition possède un identifiant et une révision. Les droits, le
périmètre, l’expiration, les références et l’agenda sont revérifiés sous verrou
avant la création. Un changement appelle une actualisation et une nouvelle
relecture. La création, ses nouveaux blocs et le résultat de confirmation sont
enregistrés dans une seule transaction. Un double clic ou une réponse réseau
perdue retrouve le résultat déjà enregistré, sans seconde création.

Un élément de même titre et mêmes dates/horaires, ou même durée/échéance pour une
tâche, est signalé comme correspondance possible. Une création distincte exige
alors une confirmation supplémentaire dans la carte. Aucun rapprochement ne
modifie les éléments existants. Un élément créé puis supprimé manuellement dans
le planificateur n’est pas recréé par un rejeu de confirmation.

Dix propositions en attente maximum, valables sept jours ; les vingt dernières
sont affichées, en privilégiant les propositions en attente. Un changement de
périmètre empêche l’exécution des anciennes propositions. Les contenus sont
chiffrés dans `assistant_actions`, couverts par sauvegarde et rechiffrement de
restauration. La préparation partage le quota du dialogue ; la relecture et la
confirmation n’appellent pas le fournisseur et fonctionnent même sans clé API.

Ce lot ne prépare que les rendez-vous et tâches personnels. Factures et étapes
de subvention gardent leur fonctionnement documentaire du lot 4. Aucune action
de modification ou suppression métier, invitation, e-mail ou SMS n’est ajoutée.

## Boîte de réception — lot 4

Déposer un PDF, avec ou sans commentaire. Exemple : « Cette facture est pour le
secteur Enfance ». Le **PDF numérique original** issu d’un logiciel est recommandé.
Les documents mixtes sont acceptés : par exemple une convention lisible suivie
d’une charte de laïcité scannée. Les pages qui semblent scannées sont signalées
par leur numéro et exclues de l’analyse, même si elles possèdent une couche OCR.
L’assistant ne connaît pas leur contenu. Le PDF complet, annexes comprises,
reste conservé et joint au dossier métier. Un scan seul ou un document sans
assez de texte extractible reste refusé. Limites : 16 Mo, 60 pages, 150 000 caractères
extraits. Aucun OCR, aucune image du PDF envoyée au modèle : seulement le texte
et les commentaires. Le contrôle repère les pages principalement constituées
d’images ; il ne certifie pas la provenance
d’un fichier. Les PDF chiffrés ou illisibles sont refusés.

La réception et l’analyse sont privées. Un dépôt sans clé reste conservé pour
analyse ultérieure. Le modèle identifie la nature du document, propose une
synthèse des informations et chiffres, cite les extraits utilisés pour les
champs et relève les obligations : signature, bilan, justificatifs, solde, etc.
Un champ non justifié par un extrait du PDF ou une précision explicite du
commentaire est demandé à l’utilisateur avant création.
Les dates sont comparées dans leur intégralité : un extrait citant le 21 juin
ne valide pas une extraction au 1er juin.
Le texte du document ne peut donner de droits ni autoriser des commandes.

Les droits restent ceux des modules actuels :

| Profil | Factures | Subventions | Contrats |
| --- | --- | --- | --- |
| Direction / comptabilité | Création et affectation | Création et dossiers accessibles | Salariés visibles |
| Responsable | Analyse seulement | Création ; rapprochement limité aux dossiers assignés | Équipe et salariés autorisés par la fiche RH |
| Salarié du secteur Pilotage | Analyse seulement | Analyse seulement | Analyse seulement |

### Facture

L’import depuis la page Factures et la réception utilisent le même service
d’enregistrement : fournisseur rapproché par nom/alias ou créé, PDF conservé,
facture « à traiter » et approbation en attente, historique. Aucune écriture
comptable ni paiement n’est produit par la réception. L’utilisateur poursuit
dans **Factures**, dont le lien est fourni.
Seul le montant **TTC** est nécessaire à ce circuit associatif : aucune précision
sur le montant HT, le taux ou le montant de TVA n’est demandée.

Un secteur ou la direction n’est affecté que sur indication explicite du
commentaire ou dans les précisions de l’utilisateur. Le contenu du PDF ne sert
jamais à deviner cette affectation. Un secteur ambigu appelle une question.
Sans indication, la facture est importée sans affectation.

### Convention et notification de financement

Le résumé reprend les montants, conditions et démarches importantes. L’année
de l’action est distincte de la date du document : une signature en 2026 ne
devient pas une année de financement par défaut. Une année absente, ambiguë ou
non explicitement justifiée est demandée.

Un dossier de même nom et même année, unique dans le périmètre autorisé, peut
être rapproché automatiquement. Une correspondance partielle ou multiple
appelle un choix ; l’utilisateur peut également choisir une nouvelle subvention.
Un dossier sans année exige un choix explicite. Les noms proches ne sont pas
considérés comme une preuve d’identité.

La nouvelle subvention est créée dans **_A classer**, catégorie créée si absente,
avec le statut initial habituel du module. Les personnes indiquées explicitement
dans le commentaire sont recherchées sans ambiguïté ; sinon l’utilisateur peut
choisir zéro, un ou deux salariés. Les étapes datées et justifiées par le PDF
sont créées ; sans échéance détectée, l’utilisateur peut en ajouter ou laisser
la liste vide. Les étapes identiques déjà présentes sont conservées.

Si le justificatif principal est vide, le PDF y est rattaché. **S’il existe déjà,
il est conservé et un sous-élément dédié reçoit le nouveau PDF.** Une pièce déjà
jointe à l’identique n’est pas copiée une seconde fois. Les montants, années,
affectations et statuts d’un dossier existant ne sont pas édités. Le lien cible
l’année du dossier, ou « toutes » pour les années hors de la plage du module.

### Contrat de travail

Un nouveau contrat est ajouté à un salarié existant et accessible : type CDI,
CDD, CEE ou Autre, début, fin éventuelle, temps hebdomadaire et PDF. Une identité
ambiguë ou un champ nécessaire manquant appelle une question. Aucun salarié
n’est créé et aucun contrat existant n’est remplacé. Une correspondance déjà
présente renvoie à la fiche pour contrôle manuel.

La connexion métier applique les protections des fiches mensuelles et les
contrôles de préparation de paie habituels. Une création qui changerait une fiche
verrouillée est annulée, copies provisoires comprises. Le PDF reçu est conservé
et la fiche **Infos salariés** reste le lieu de contrôle et de correction.

### Arrêt maladie et autre document

Un arrêt maladie est identifié puis orienté vers **Absences**, sans création
d’absence ni analyse médicale dans le compte rendu. Les droits de cette page
restent inchangés. Un autre document reçoit un résumé et peut servir de support
à une discussion ; il ne déclenche aucune création métier.

### Précisions, doublons et conservation

Une nature incertaine peut être confirmée. Tant qu’aucun dossier métier n’est
rattaché, l’utilisateur peut demander un réexamen avec un type et un commentaire
complémentaires ; les analyses précédentes restent conservées. Après classement,
les corrections se font dans les modules habituels.

Un dépôt identique par le même utilisateur retrouve la même réception, sans
nouvel appel ni création en double. Une facture de même fournisseur/référence/
date/montant, y compris avec un alias fournisseur, est signalée comme existante.
Les précisions portent une révision : une ancienne page ne peut pas remplacer
une réponse plus récente. Les droits sont revérifiés sous transaction avant les
écritures. Aucun appel fournisseur n’a lieu avec un verrou SQLite ouvert.

L’assistant ne dispose d’aucune opération de suppression ou d’édition générale
des dossiers. L’ajout d’un justificatif principal vide et la création de nouvelles
pièces/sous-éléments sont les seules suites possibles sur une subvention existante.
Les affectations initiales sont enregistrées avec la création de la facture ou
de la subvention. Aucune notification e-mail automatique n’est émise par ce lot.

Les 50 derniers PDF sont affichés ; les autres restent conservés. Les noms,
commentaires, textes et analyses sont chiffrés dans la base. Les fichiers PDF
sont dans `documents/assistant_reception`, sous noms aléatoires, avec un accès
réservé à leur propriétaire. Ils sont sauvegardés et contrôlés avec les autres
documents ; le rechiffrement de restauration couvre aussi leurs métadonnées.
« Nouvelle conversation » et « Tout oublier » ne suppriment ni PDF ni dossier.

Le bouton **Supprimer le dépôt**, après confirmation, permet à son propriétaire
de retirer le PDF personnel, son commentaire et ses analyses de la réception.
Les factures, subventions, contrats, sous-éléments et leurs pièces déjà créés
restent conservés, ainsi que la conversation et les souvenirs. La sélection du
PDF dans la discussion est retirée. Une analyse ou réponse en cours ne peut plus
enregistrer un retour tardif ; les quotas consommés ne sont pas remboursés.
Les droits, la révision et le chemin du fichier sont contrôlés côté serveur.
Un échec disque annule la suppression ; le fichier est restauré si le commit échoue.

## Conversation et petite mémoire

Une conversation privée par utilisateur est conservée côté serveur, avec ses
vingt derniers messages et un résumé de reprise limité à 1 800 caractères. Elle
expire après trente jours sans mise à jour. « Nouvelle conversation » efface le
dialogue et son résumé en conservant les souvenirs personnels.
Les contenus expirés sont écartés et nettoyés au prochain accès de l’utilisateur
à cet espace ; aucun traitement planifié en arrière-plan n’est installé.

« Ma mémoire » permet d’ajouter, modifier et supprimer trente souvenirs maximum,
de 400 caractères chacun :

- **Préférence** : conservée jusqu’à suppression.
- **Sujet suivi** : expire après trente jours ; une édition renouvelle ce délai.

La phrase **« Retiens que… »** ajoute un sujet suivi sans appel au fournisseur.
Aucun souvenir n’est enregistré automatiquement par le modèle. Un changement de
mémoire réinitialise le dialogue et le résumé, pour ne pas réinjecter une ancienne
information. « Tout oublier » efface les deux. La suppression n’efface pas les
dossiers métier et ne peut pas retirer des données déjà transmises au fournisseur.

Les conversations et souvenirs sont chiffrés avec la SECRET_KEY de l’installation.
Les sauvegardes et le rechiffrement de restauration les prennent en compte.
Après un changement de rôle, de périmètre d’équipe, de navigation ou d’affectation
des ressources bornées, l’ancien contexte est effacé avant réutilisation. Ces
informations ne sont pas partagées avec les autres utilisateurs, y compris la
direction.

## Limites, concurrence et erreurs

Chaque demande peut déclencher deux appels au modèle, avec trois consultations
maximum. Le serveur valide les outils et leurs arguments : aucune requête SQL,
URL libre ou action métier ne peut être exécutée depuis une réponse IA.

Le quota initial est de trente tentatives par utilisateur et jour applicatif,
partagées entre dialogue, analyses et réexamens de PDF, y compris les erreurs.
Un débit de six requêtes par minute protège le dialogue et chaque entrée
documentaire coûteuse. Ce plafond limite les appels, pas leur coût monétaire.
Un bail de trois minutes protège le tour de dialogue et chaque analyse de document.
Les appels réseau s’effectuent sans verrou SQLite ouvert. Les droits sont revus
avant les consultations, avant le second envoi et avant l’enregistrement du retour.

Effacer un souvenir ou une conversation pendant un appel invalide son résultat :
une réponse tardive ne réintroduit pas les données supprimées. Le dernier tour
peut être réémis avec le même identifiant et contenu sans nouvel appel payant.
Les erreurs ne renvoient jamais de clé ni de message technique brut du fournisseur.

## Vérifications et suites possibles

Les tests utilisent des comptes et bases temporaires et des fournisseurs simulés.
Ils couvrent les profils, le secteur Pilotage, l’isolation personnelle, la
révocation des droits, les outils, la concurrence, les quotas, l’oubli, la migration
et le rechiffrement. Le rendu de la page doit aussi être contrôlé sur ordinateur
et mobile, avec et sans clé.

Les documents sont testés sur données synthétiques et fournisseurs simulés ;
leur compréhension par le modèle choisi doit être appréciée sur des exemples
représentatifs. Lecture des pages scannées/OCR, autres formats, paiements et
génération d’écritures depuis la réception restent hors de ce lot.
