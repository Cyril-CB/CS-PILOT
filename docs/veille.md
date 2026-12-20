# Veille du centre

Chaque installation collecte ses propres informations. La migration 0096 ajoute
la commune et les tables de veille. Les réglages initiaux laissent la veille et
les deux options IA désactivées. Aucune nouvelle dépendance n’est nécessaire.

## Première collecte

1. Dans **Identité du centre**, renseigner la commune si l’on veut une sélection
   locale. La veille nationale fonctionne aussi avec une commune vide.
2. Chercher **Veille du centre** dans la barre intelligente ou ouvrir
   **Assistant et projets → Veille du centre**. En interface classique, le lien
   figure près de la bibliothèque.
3. Depuis **Gérer les sources**, vérifier les cinq adresses proposées pour la
   Fédération des centres sociaux, les Caf, Jeunes.gouv.fr, le ministère des
   Solidarités et la Fondation de France. Les PDF sont autorisés pour ces
   sources initiales. Bloquer les PDF ou retirer les sources qui ne conviennent
   pas avant la première collecte.
4. Ajouter si besoin la page d’actualités de la Caf locale, de la mairie,
   du département ou un flux RSS ou Atom. Utiliser une adresse HTTPS publique
   sans jeton ni donnée privée. Pour suivre une source indépendamment de la
   commune, laisser le champ de la source vide.
5. Cocher **Activer la veille du centre** puis **Enregistrer les réglages**.
   Le serveur prend la demande en compte à son prochain contrôle, normalement
   dans la minute. Recharger la page pour lire le bilan par site. Enregistrer
   à nouveau avec la veille active lance une nouvelle collecte.

La direction et la comptabilité gèrent les sources et les options. Les lecteurs
de la bibliothèque (direction, comptabilité, responsables et salariés du
secteur Pilotage) peuvent consulter tous les thèmes et télécharger les PDF.
Le filtre par secteur sert à choisir ce qui apparaît sur l’accueil.

## Lire la sélection

L’accueil classique, le flux et les briques du nouvel espace présentent jusqu’à
trois titres. Pour un responsable, les mots du nom de secteur déterminent les
thèmes suggérés, avec les centres sociaux et les financements en complément.
Un secteur non reconnu et les autres profils autorisés voient tous les thèmes.
Le filtre **Tous les thèmes** permet d’élargir la vue.

La commune de la source, lorsqu’elle est renseignée, doit correspondre à celle
du centre. La comparaison ignore la casse, les accents et la ponctuation. Le
filtre local retient aussi les publications qui citent la commune dans leur
titre ou leur extrait. À jour de collecte égal, elles sont prioritaires.
Les homonymes restent possibles. Le filtre des actualités ne déduit ni département,
ni région, ni Caf de rattachement.

La date « Repéré le » indique la première collecte du lien. Une publication
ancienne peut ressortir à la première analyse. Toujours vérifier l’actualité,
les critères d’éligibilité et les échéances sur le site d’origine.

### Retirer une publication en double

La direction et la comptabilité peuvent choisir **Retirer de la veille** sur
la carte à enlever. Le retrait s’applique à la liste et à l’accueil pour tout
le centre. L’adresse retirée reste mémorisée après les collectes suivantes.
Un PDF déjà importé reste disponible dans la bibliothèque. Vérifier la carte
à conserver avant de confirmer, car l’interface ne propose pas de rétablissement.
Les liens génériques « Voir la fiche de contact » sont écartés automatiquement,
y compris ceux collectés avant la mise à jour.

### WikiVilleurbanne

Les offres d’emploi, de stage, de bénévolat et de service civique repérées
dans le titre sont filtrées à la collecte et à l’affichage des cartes déjà
collectées. Le filtre vise les annonces liées à WikiVilleurbanne. Il conserve
les guides, les formations et les appels à projets. Les dons de mobilier ou
de matériel repérés dans le titre sont classés dans **Centres sociaux**.

## Radar des financements

Ouvrir **Radar des financements** depuis **Veille du centre** ou **Subventions**.
La migration 0097 ajoute les tables du radar et les champs territoriaux facultatifs
de la [fiche du centre](identite-centre.md). Elle conserve les réglages de veille.

### Activer l’analyse hebdomadaire des appels

La lecture des pages, la comparaison avec les subventions N et N−1 et le calcul
des échéances fonctionnent chaque nuit sans crédit IA. Pour demander aussi
une synthèse, la direction ou la comptabilité peut ouvrir **Veille du centre →
Gérer les sources**, cocher **Analyser les appels à projets avec l’assistant**
et enregistrer les réglages avec la veille active. Cette option est désactivée
par défaut, y compris si les résumés des autres actualités sont déjà activés.

- La première collecte avec des annonces à analyser peut déclencher une requête.
  Pour tout le centre, une seule requête facturable est possible sur sept jours
  glissants. Relancer la collecte, redémarrer le serveur ou décocher puis
  recocher l’option ne réinitialise pas le délai. Une tentative infructueuse
  compte aussi. Les réglages indiquent la dernière tentative et le délai restant.
- Une requête regroupe au plus dix appels non clôturés, relus pendant la collecte
  et disposant d’un extrait. Les échéances les plus proches passent en premier.
  Le reste est réexaminé aux passages suivants. Une annonce déjà analysée est
  écartée tant que son titre, son extrait et ses dates restent identiques.
  Les doublons sont regroupés. Sans annonce à traiter, aucune requête ne part.
- Le modèle configuré dans **Clés API** reçoit les titres publics, les extraits
  (2 400 caractères maximum par annonce) et les dates repérées. Les dossiers
  internes, pièces jointes et paramètres du centre restent dans CS-PILOT.
  Le coût dépend du fournisseur et de la taille des textes.
- La carte du radar présente une analyse datée des objectifs, des bénéficiaires
  et des conditions. Elle doit être vérifiée auprès du financeur. Une modification
  remplace immédiatement l’ancienne synthèse par l’extrait public en attendant
  une nouvelle analyse. Une panne laisse les annonces accessibles. Désactiver
  l’option arrête les futures demandes et conserve les synthèses déjà reçues.

### Couverture locale

La prochaine collecte active ajoute les pages publiques correspondant au territoire,
dans la limite des places disponibles parmi les 15 sources. La commune **Villeurbanne**
suffit pour les six pages suivantes.

- Villeurbanne · [Appels à projets et candidatures](https://www.villeurbanne.fr/mon-quotidien/mon-emploi-mon-entreprise/appel-a-projets-a-candidature),
  [Cité éducative](https://www.villeurbanne.fr/je-participe/villeurbanne-cite-educative/appel-a-projet-cite-educative)
  et [subventions aux associations](https://www.villeurbanne.fr/demarches/associations/demander-une-subvention-pour-une-association).
- Métropole de Lyon · [Appels à projets](https://www.grandlyon.com/mes-services-au-quotidien/etre-aide-en-tant-quassociation-ou-acteur-public/les-appels-a-projets-et-avis-de-publicite)
  et [subventions](https://www.grandlyon.com/mes-services-au-quotidien/etre-aide-en-tant-quassociation-ou-acteur-public/faire-une-demande-de-subvention).
- Préfecture du Rhône · [Appels à projets](https://www.rhone.gouv.fr/Actualites/Appel-a-projets).

Pour les autres communes, indiquer **Métropole de Lyon** dans l’intercommunalité
pour les pages métropolitaines et préfectorale, ou **Rhône** ou **69** dans le
département pour la préfecture seule. Les autres territoires peuvent renseigner
leurs propres pages. Les quartiers séparés par des virgules permettent de repérer
les annonces qui les citent. Le marquage territorial du radar est distinct du
filtre communal des actualités.

Les ajouts automatiques commencent sans import PDF. Une source retirée ne revient
pas automatiquement. Son retrait efface les cartes associées du radar et leurs
liens aux dossiers, en conservant les dossiers, les articles et les PDF.
Les deux portails de dépôt locaux, les chemins de connexion reconnus et les pages
avec champ de mot de passe sont écartés. Remplacer les anciennes adresses de
connexion dans **Gérer les sources** par des pages d’information publiques.

### Repérer les renouvellements

La recherche fonctionne à chaque collecte, normalement chaque nuit. Elle compare
les intitulés des dossiers de l’année d’action en cours et de l’année précédente
aux titres et extraits des pages et flux configurés. Les montants, documents,
notes et contacts ne servent pas à cette comparaison. Aucun intitulé interne
n’est transmis au site du financeur ni au fournisseur d’IA. Les résultats
dépendent du vocabulaire des annonces. Les acronymes et changements de nom
peuvent empêcher un rapprochement.

Le radar peut distinguer plusieurs rubriques à la même adresse et réévalue
leurs dates. Il examine jusqu’à 100 en-têtes et 30 liens candidats par source,
en privilégiant les correspondances. Au plus 20 pages de détail au total sont
relues par passage sur le même hôte, hors adresses avec paramètres. Les dates
contenues uniquement dans les documents joints ne sont pas analysées.

Deux échéances au maximum apparaissent dans la brique de veille de l’accueil.
Le radar rappelle les délais à 30 jours et signale en priorité les 7 derniers
jours. Une ouverture future, un calendrier incomplet, une annonce sans contrôle
depuis plus de sept jours ou un appel clos sont signalés. Confirmer les dates,
l’heure limite et l’éligibilité sur la page du financeur.

Le filtre **Liés à mes dossiers** inclut les ressemblances et, pour les
gestionnaires, les liens confirmés. Un responsable voit uniquement les
rapprochements concernant ses dossiers ou étapes. Les salariés du secteur
Pilotage voient les annonces publiques seules. La direction et la comptabilité
peuvent relier un dossier suggéré ou en créer un en choisissant l’année de
l’action et éventuellement le financeur. Le dossier débute au statut
**Nouveau projet** avec les quatre étapes habituelles. Il n’y a aucun dépôt
automatique sur un site externe.

## Fonctionnement et limites

- Le serveur lancé par CS-PILOT contrôle chaque minute si une collecte est due,
  à partir de 3 h dans le fuseau applicatif (Europe/Paris par défaut). Un
  démarrage plus tard dans la journée rattrape le passage du jour. Une
  collecte interrompue peut reprendre après deux heures. Aucun navigateur
  ouvert n’est nécessaire. Un serveur éteint ne collecte rien.
- Jusqu’à 15 sources, 2 Mio et environ 300 liens par page ou flux, 20 nouvelles
  publications par source et par passage. Le classement repose sur les mots
  du titre et de l’extrait. La page affiche les 500 dernières publications,
  par groupes de 20. Les 5 000 dernières entrées restent en base pour
  dédoublonner les liens. Seul le radar suit les changements à URL identique.
- La veille lit les liens présents dans la page ou le flux configuré. Elle
  n’exécute pas de JavaScript. Le radar seul consulte les pages de détail. Les pages
  nécessitant une connexion ou une redirection vers un autre hôte ne sont
  pas prises en charge. En cas d’échec, vérifier l’adresse finale ou choisir
  un flux. Chaque source est traitée indépendamment.
- Avec **Résumer les autres actualités avec l’assistant**, les titres et extraits
  publics hors financements et hors annonces du radar sont envoyés
  au modèle de l’assistant configuré dans **Clés API**. Au plus quatre appels
  facturables par collecte, jusqu’à dix nouveautés par appel pour une source.
  Les données internes du centre et les fichiers PDF ne sont pas joints.
  Si l’IA est indisponible, les liens et extraits restent consultables.
- Chaque source ajoutée commence en mode **Liens uniquement**. Choisir
  **Autoriser les PDF** après vérification de l’éditeur et des droits de
  conservation. Seuls les liens pertinents en .pdf sur le même hôte HTTPS
  sont téléchargés. Toutes les sources partagent dix essais par passage.
  Les PDF jamais essayés passent en premier, puis les échecs les plus anciens.
  Chaque URL est essayée une seule fois par passage. Limite de 5 Mio par fichier et
  de 100 PDF ou 100 Mio pour la bibliothèque de veille. Une fois la
  limite atteinte, les nouveaux documents restent accessibles par leur lien.
- Les contrôles portent sur le type MIME, des marqueurs de structure et
  certains contenus actifs. Ils ne remplacent pas un antivirus. Les PDF sont
  dédoublonnés par empreinte SHA-256, vérifiés au téléchargement et servis en
  pièce jointe. Ils figurent dans **Bibliothèque → PDF de la veille**, en
  dehors des textes Markdown utilisables pour les questions IA.
- Suspendre la veille ou retirer une source conserve les publications et les
  PDF. Cette version ne propose pas de suppression individuelle des PDF
  ni d’historique de leurs versions. Les informations publiques et les PDF sont enregistrés
  dans SQLite et couverts par la sauvegarde de la base.
