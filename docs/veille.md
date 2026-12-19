# Veille du centre

Chaque installation collecte ses propres informations. La migration 0096 ajoute
la commune et les tables de veille. Les réglages initiaux laissent la veille et
les résumés IA désactivés. Aucune nouvelle dépendance n’est nécessaire.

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
Les homonymes restent possibles. Aucune déduction automatique du département,
de la région ou de la Caf de rattachement.

La date « Repéré le » indique la première collecte du lien. Une publication
ancienne peut ressortir à la première analyse. Toujours vérifier l’actualité,
les critères d’éligibilité et les échéances sur le site d’origine.

## Fonctionnement et limites de la V1

- Le serveur lancé par CS-PILOT contrôle chaque minute si une collecte est due,
  à partir de 3 h dans le fuseau applicatif (Europe/Paris par défaut). Un
  démarrage plus tard dans la journée rattrape le passage du jour. Une
  collecte interrompue peut reprendre après deux heures. Aucun navigateur
  ouvert n’est nécessaire. Un serveur éteint ne collecte rien.
- Jusqu’à 15 sources, 2 Mio et environ 300 liens par page ou flux, 20 nouvelles
  publications par source et par passage. Le classement repose sur les mots
  du titre et de l’extrait. La page affiche les 500 dernières publications,
  par groupes de 20. Les 5 000 dernières entrées restent en base pour
  dédoublonner les liens. Une mise à jour à URL identique n’est pas détectée.
- La veille lit les liens présents dans la page ou le flux configuré. Elle ne
  parcourt pas les sous-pages et n’exécute pas de JavaScript. Les pages
  nécessitant une connexion ou une redirection vers un autre hôte ne sont
  pas prises en charge. En cas d’échec, vérifier l’adresse finale ou choisir
  un flux. Chaque source est traitée indépendamment.
- Avec **Résumer les nouveautés**, les titres et extraits publics sont envoyés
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
  PDF. Cette version ne propose pas de suppression individuelle ni d’historique
  des versions PDF. Les informations publiques et les PDF sont enregistrés
  dans SQLite et couverts par la sauvegarde de la base.
