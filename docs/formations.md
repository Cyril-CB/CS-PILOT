# Demandes et suivi des formations

Ouvrir **Formations** dans le menu ou dans la zone **Mon espace** de l’interface en flux. Le bouton **Mes formations** permet de retrouver ses demandes individuelles et les sessions collectives auxquelles on participe ou que l’on organise, toutes années confondues.

## Préparer le suivi

1. La direction ouvre **Formations → Délégations → Suivi des formations accordées et des dossiers OPCO**. Elle peut choisir un salarié ou un responsable actif et retirer la mission à tout moment. La modification prend effet dès la requête suivante.
2. Dans le tableau du centre, elle choisit l’année de début des formations puis **Régler le plafond**. Aucun montant n’est prérempli. Sans plafond, le coût horaire reste visible et aucune alerte n’est émise.
3. Vérifier le nom du centre dans **Identité du centre**, les coordonnées postales des salariés et la configuration des notifications par e-mail.

Le tableau annuel de la direction et de la comptabilité comporte une ligne par demande. Il inclut aussi les comptes actifs hors prestataires sans demande et les anciens salariés ayant un contrat sur l’année. Les dossiers existants restent visibles si le compte a été désactivé. L’historique individuel regroupe les formations réalisées ou remboursées enregistrées dans le module.

## Demander une formation

Indiquer l’intitulé, l’organisme, les objectifs, le lieu, les dates de début et de fin, la durée en heures décimales, le coût global, le nombre de repas et le besoin d’hébergement. Le nombre de nuits est requis en cas d’hébergement. Le commentaire et l’adresse e-mail sont facultatifs. L’adresse proposée vient du compte et sa modification ne concerne que cette demande.

Une formation collective a une décision, un coût et un suivi OPCO communs. La direction et la comptabilité peuvent la créer à l’initiative de la direction ou d’un secteur. Un responsable peut la créer pour son propre secteur et y inscrire ses membres actifs. L’organisateur coche son nom seulement s’il participe. Vérifier les participants avant l’envoi, car leur liste est fixée lors de la création.

Le coût horaire par personne est le coût global divisé par la durée puis par le nombre de participants. Exemple pour 700 € sur 14 heures avec deux participants, le tarif est de 25 €/h par personne. L’alerte porte sur un dépassement strict avant l’arrondi d’affichage au centime le plus proche, demi-centime vers le haut. Les frais annexes ne sont pas ajoutés automatiquement.

## Décider et inscrire

La direction seule rend la décision. Une demande ajournée peut être réexaminée. L’accord et le refus sont définitifs dans le module. La comptabilité et la direction peuvent corriger les champs de la demande à tout stade et générer un courrier PDF par participant après décision. Une correction conserve la décision et actualise les informations des prochains courriers. Vérifier le courrier avant sa remise, notamment si l’adresse postale manque. L’envoi par publipostage ou courrier papier se fait hors application.

Après accord, le salarié peut s’inscrire et déposer le devis au nom du centre, le programme détaillé et la convention. La case de confirmation du devis est obligatoire. Le gestionnaire vérifie le destinataire dans le PDF. La signature par la direction et le renvoi à l’organisme se font hors de CS PILOT.

## Suivre le financement

Le délégataire ouvre **Suivi OPCO**. Il voit uniquement les accords du centre, peut corriger la saisie et suit les mêmes étapes que la direction et la comptabilité. Ses propres demandes restent accessibles dans **Mes formations**. Aucun de ces accès n’est ouvert au prestataire paie.

- Utiliser **Relancer** pour afficher les pièces manquantes dans l’espace de la personne concernée et envoyer un e-mail si possible.
- Déposer la demande de financement auprès de l’OPCO en dehors de CS PILOT. Utiliser **Prise en charge demandée** pour dater l’étape et prévenir la direction par un bandeau.
- Après la date de fin, chaque participant dépose son certificat de réalisation et/ou ses feuilles d’émargement. La facture peut être déposée ou remise directement à la comptabilité, puis cette remise confirmée dans le dossier. En collectif, l’organisateur gère les pièces communes et la facture. Les participants ne voient pas les pièces individuelles de leurs collègues.
- Après transmission externe des dernières pièces, enregistrer **Pièces de remboursement envoyées**. Actualiser l’état **En cours**, **Réalisée** ou **Remboursée**. Les dossiers remboursés restent consultables et ne génèrent plus de rappels.

## Rappels et exploitation

Dès le lendemain selon le fuseau de CS PILOT, un bandeau indique les justificatifs de fin encore attendus. Il disparaît lorsque les pièces sont fournies ou que la remise directe de la facture est confirmée et la présence justifiée. L’adresse individuelle ou, pour une formation collective, celle du compte est utilisée en respectant les préférences de notification. Un échec SMTP n’efface pas le bandeau.

Le serveur lancé par `python app.py` vérifie les rappels au démarrage puis toutes les 6 heures, soit quatre contrôles par jour en fonctionnement continu. Les relances manuelles et le bandeau restent immédiats. La réservation SQLite limite les envois concurrents. Après un échec SMTP, le prochain contrôle peut réessayer l’envoi au bout de 6 heures. Si un serveur WSGI externe importe uniquement l’application, il doit planifier `formations_suivi.rappels_automatiques(utils.maintenant())` dans un contexte Flask pour les e-mails automatiques.

La migration 0095 est additive. Les fichiers PDF de 5 Mio maximum sont contrôlés par nom, taille, en-tête et fin de fichier. Ce contrôle ne lit pas le contenu métier et ne remplace pas un antivirus. Les fichiers sont stockés sous `DATA_DIR/documents/formations`, avec des noms aléatoires et une empreinte SHA-256 vérifiée au téléchargement. Chaque dépôt est conservé. Le stockage est inclus dans la sauvegarde et la restauration des documents. Aucun import des formations antérieures n’est effectué.
