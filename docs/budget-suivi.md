# Initial figé et suivi en direct

## Parcours

Depuis le menu **Financier**, ouvrir **Suivi budgétaire en direct**. Le
raccourci **Mon budget** du tableau de bord responsable ouvre ce suivi sur
son secteur.

Depuis l’initial détaillé ou le budget prévisionnel, ouvrir **Vérifier et figer
l’initial**, choisir l’exercice et contrôler tous les secteurs et comptes.
Le gel reprend **les définitifs enregistrés de l’initial officiel**, une fois,
sans report ni recalcul implicite. L’écran montre proposition, retenu, divergences
et manuels conservés.
Les montants manquants, calculs à actualiser et lignes de construction à revoir
bloquent le gel. Un secteur vide doit recevoir ses comptes vérifiés, avec des
zéros explicites si nécessaire. Un compte non pertinent peut être retiré dans
le parcours initial avant vérification ; le gel ne devine pas son inutilité.

Après confirmation de l’exercice complet et saisie d’un motif, une version
indépendante conserve les montants, les libellés, secteurs, UUID de construction,
hypothèses, taux, ventilations mensuelles, calculs expliqués, méthodes,
simulations et fiches de travail disponibles. La date et l’identifiant de
l’auteur sont conservés. Les données RH ou paramètres ultérieurs n’interviennent
plus dans son calcul. L’ancien budget de travail reste modifiable.

Un nouveau gel constitue une **correction versionnée**. Il ne change jamais
la référence d’un suivi existant. Dans le suivi, **Changer explicitement la
référence** exige une autre version du même exercice et un motif. Cette action
conserve les événements, recalcule les écarts liés à l’initial choisi et inscrit
l’ancienne et la nouvelle référence dans l’historique. Une référence qui ne
couvre plus un élément lié actif est refusée : annuler ou revoir cet élément
explicitement d’abord. Les instantanés antérieurs restent identiques.

## Ajustements et calcul

Direction et comptabilité saisissent libellé, charge/recette, compte général,
secteur, période dans l’exercice, montant annuel, état estimé/confirmé/à compléter.
Un commentaire de justification, une référence textuelle et un justificatif PDF
de 5 Mo maximum peuvent accompagner la saisie. Choisir une ligne prévue affiche
son montant figé. Pour un élément nouveau, saisir un montant positif et choisir
charge ou recette. Un total de remplacement lié à l’initial peut être signé (par exemple
un remboursement déjà prévu sur un compte de charges). Le calcul utilise Decimal, arrondi au centime à la saisie, HALF_UP.

- Élément non prévu : charge de 300 € → impact −300 € ; recette → +300 €.
- Élément prévu de 1 200 €, nouveau total annuel 1 500 € : charge → −300 €.
  Le montant saisi est le nouveau total de l’élément choisi, pas son écart.
- La période décrit l’événement, sans prorata automatique ni multiplication.
- Une révision remplace l’impact de l’UUID existant. Elle ne s’additionne pas aux
  anciennes versions. Une annulation ramène son impact à zéro, en conservant
  toutes les versions. Modifier un annulé le réactive explicitement.
- Vide reste inconnu : état forcé « à compléter », impact indéterminé et alerte.
  Le courant affiche initial + impacts connus, explicitement **provisoire**.
  Un état « à compléter » avec montant connu conserve également l’avertissement.

Les liens possibles portent sur un compte initial entier ou un élément détaillé
(UUID de ligne, secteur, compte). Une base détaillée n’est proposée que si la
somme des propositions détaillées correspond au définitif retenu du compte.
En cas de manuel divergent, seule la base du compte entier est certaine ;
aucune ventilation du montant retenu n’est inventée. Les éléments d’une même
ligne sur un même compte/secteur sont regroupés. On ne peut suivre simultanément
le compte entier et l’un de ses détails, ni deux fois le même élément.

Un changement de secteur ou de compte d’un événement exige annulation puis
nouvel événement, afin que le périmètre de tout son historique reste stable.
Les nouveaux comptes doivent appartenir au plan général (classe 6/7). Les
comptes déjà figés restent utilisables s’ils ont été retirés du plan courant.

## Droits et exports

Direction/comptabilité : lecture consolidée et filtrée, création des gels,
ajustements, changements de référence et instantanés. Responsable : lecture de
son secteur courant, déterminé côté serveur ; pas d’écriture ni de choix d’un
autre secteur. Ce nouveau suivi est accessible aux responsables indépendamment
de l’option de l’ancien budget prévisionnel. Les profils salarié et prestataire
n’y accèdent pas.

Pour les responsables, aucun détail initial nominatif, auteur, texte libre,
référence de justificatif ou identifiant de source métier n’est transmis. Les
libellés d’ajustement sont remplacés par le compte ; l’historique ne contient
que montant, état, annulation, type d’origine et date/révision. Les synthèses
sectorielles salariales restent visibles, sans détail individuel.

Le suivi indique version/date de référence, date de dernière variation,
initial/courant/écart, synthèse par rubrique et détail prévu/courant/impact/
origine/historique. Les sources **non connectées** sont distinctes d’aucune
variation manuelle. Les filtres portent sur exercice et secteur.

**Créer un instantané daté et ses PDF** archive le contenu sélectionné et les
octets exacts des PDF synthèse/détail, dans une transaction. Pour un même
exercice, gel, secteur (ou consolidation) et révision, les répétitions et doubles
clics réutilisent l’archive existante sans régénérer les PDF, la date ou l’auteur.
Le verrou d’écriture couvre la recherche et la création, y compris entre deux
requêtes concurrentes. Une nouvelle révision ou un autre périmètre peut être
archivé séparément ; une demande périmée reste refusée. Les téléchargements
ultérieurs utilisent ces octets ; ni nouveau calcul ni données courantes ne
modifient le document. Les PDF indiquent les incomplets et sources non connectées.
La direction et la comptabilité peuvent télécharger les archives et les PDF
justificatifs depuis l’ajustement ou sa révision. Un PDF remplacé reste
accessible dans l’historique. L’instantané reprend l’état mensuel disponible
au moment de sa création.

## Subventions

Dans **Subventions**, ouvrir **Rattacher au suivi** sur le dossier. Pour un
exercice figé, sélectionner un financement détaillé ou un compte de produits
et saisir, si nécessaire, la part prévue pour ce dossier. Les parts cumulées
d’un compte restent dans le montant figé. Pour une subvention imprévue,
choisir son secteur et son compte général de produits.

Un dossier en attente conserve le montant figé comme estimation. Une
subvention acceptée reprend le montant accordé et signale une décision
incomplète si ce montant manque. Un refus ramène la projection à zéro.
L’écart est calculé par rapport au montant figé de ce dossier. La notification
met à jour sa recette projetée. Le réalisé à date provient de l’arrêté BI.

La direction et la comptabilité gèrent les rattachements. La modification
d’un dossier par un responsable déjà autorisé actualise aussi son lien.
Une seule imputation active est possible par dossier. Détacher annule
l’impact courant et conserve les révisions. Détacher avant de supprimer
un dossier ou de le rattacher à un autre périmètre.

## État mensuel et factures

Dans **Suivi en direct → État mensuel et factures**, sélectionner les comptes de
charges à suivre. Ils doivent avoir douze montants dans la construction, dont
la somme correspond au définitif figé. Préparer l’arrêté de tous les secteurs
au dernier mois couvert par le BI AIGA, puis **confirmer** après contrôle.
L’empreinte porte sur les écritures et les correspondances analytiques.
Un import modifié entre la préparation et la confirmation demande une nouvelle
préparation. La confirmation conserve l’état du mois et ses révisions.

Le tableau donne, par compte et secteur, l’initial figé, le réalisé BI,
le reste prévu, la projection annuelle et l’effet sur le résultat. Il
signale les écritures sans secteur ou ambiguës, les secteurs sans codes et les
comptes réalisés sans projection. Si un ajustement actif a un montant inconnu,
la projection, le reste prévu et l’écart affichent « À vérifier » pour le compte
et les totaux concernés, y compris dans le PDF. L’état courant intègre les
ajustements postérieurs. Le sélecteur d’arrêtés restitue l’état à chaque
confirmation.

Pour les comptes de factures suivis, la projection annuelle reprend le réalisé
arrêté et les mois futurs de la ventilation figée. Sur 1 200 € annuels, si
200 € étaient prévus en janvier et que 180 € sont constatés, la projection
devient 1 180 €. Un nouveau reste prévu peut être saisi à l’arrêté, avec son
hypothèse. L’écart est réparti sur les mois restants au prorata de leur
ventilation figée en valeur absolue, à parts égales si elle est entièrement
nulle. Les mois futurs révisés sont repris au prochain arrêté. La reprise
explicite de l’initial rétablit leur ventilation figée.

Les écritures locales validées ou exportées après l’arrêté sont visibles
comme montants à rapprocher. Seul le BI confirmé alimente le réalisé, même
si une pièce est aussi connue dans Factures. Pour réviser un compte suivi,
modifier son reste prévu à l’arrêté. Le suivi refuse un ajustement manuel
concurrent sur ce compte. Retirer un compte du suivi annule sa projection
issue des factures et conserve son historique.

## Crèches, PSU et bonus

Ouvrir **Crèches, PSU et bonus** depuis le suivi. L’exercice doit comporter
une simulation EAJE figée sur douze mois, dont le total rapproche le compte
définitif. Cocher les mois vérifiés et saisir les heures facturées, les heures
réalisées et les participations familiales. Une valeur nulle doit être saisie
explicitement. Les autres mois reprennent les hypothèses figées.

Le moteur PSU du prévisionnel calcule la projection et ses composantes, dont
les bonus de mixité et d’attractivité. Chaque enregistrement révise le même
écart par compte. Décocher tous les mois vérifiés rétablit l’initial pour ce
compte. Le gel conserve l’initial et ses simulations. Un nouveau gel doit
comporter des simulations rapprochées pour les comptes déjà suivis. Après
changement de référence, vérifier les relevés puis recalculer la projection.

## Contrats et IJSS

Les sources Contrats et IJ restent à raccorder. La construction détaillée
des postes et rémunérations fournit la base figée. Pour le centre, le
cadrage distingue le versement au salarié avant quatre mois d’ancienneté et
le versement à l’employeur à partir de quatre mois, avec maintien du salaire
et subrogation. Le rapprochement des IJSS portera sur les montants réellement
reçus par le centre.

## Migration 0078, concurrence et retour arrière

Migration additive/idempotente et schéma commun aux installations neuves :
`budget_gels`, `budget_suivis`, `budget_evenements`, `budget_instantanes` et index.
Aucune conversion de l’actualisé 2026 ni d’un autre exercice. Les calculs,
simulations, commentaires et exports existants gardent leur parcours.

Les transactions `BEGIN IMMEDIATE` revérifient session et révision avant écriture.
Le gel compare également l’empreinte complète du contrôle. Un double gel
identique est refusé ; deux modifications concurrentes ne peuvent valider la
même révision. Les triggers SQLite refusent UPDATE/DELETE sur gels, événements
et instantanés. Les archives copient les libellés et identifiants, sans dépendre
d’une suppression ou d’un renommage futur des référentiels.

Les tables sont déclarées à la résilience et incluses dans la sauvegarde SQLite.
Pas de fichiers métier nouveaux. Le downgrade refuse la destruction des
archives : restaurer une sauvegarde cohérente pour revenir en arrière. Tester
la migration sur copie synthétique ; ne jamais l’exécuter sur des données réelles
dans la recette agent. Aucun outil ni dépendance ajouté.

## Retrait des anciennes enveloppes

La migration 0088 retire les enveloppes annuelles saisies par secteur, leur
répartition, leurs dépenses saisies et le référentiel de postes associé.
Leurs alertes et indicateurs disparaissent des tableaux de bord et du fil
d’actions. Les budgets prévisionnels par compte, les versions figées et les
données du suivi en direct utilisent leurs propres tables. Pour retrouver les
anciennes enveloppes, restaurer une sauvegarde antérieure à la migration
avec la version correspondante de l’application.

## Migration 0089

La migration crée les tables des liens de subvention et des justificatifs
PDF. Les liens, les écritures d’écart et leur historique sont transactionnels.
Les PDF justificatifs sont conservés dans SQLite avec les révisions et
restaurés avec la sauvegarde. Les gels, instantanés et ajustements existants
restent consultables. L’ouverture des raccordements est explicite.

## Recette reproductible

```bash
CSPILOT_DATA_DIR=$(mktemp -d) python -m pytest tests/test_budget_suivi.py tests/test_budget_suivi_sources.py
PYTHON=/chemin/venv/bin/python node tests/budget_suivi_live_checks.cjs
CSPILOT_DATA_DIR=$(mktemp -d) python -m pytest
python scripts/validate_feature_catalogue.py
python -m compileall -q app.py budget_suivi.py schema_budget_suivi.py blueprints migrations tests
git diff --check
```

Le harnais navigateur exige les outils déjà disponibles Playwright/Chromium,
crée une base temporaire, garde CSRF et sessions actifs et bloque les requêtes
externes. Il couvre ordinateur/mobile, flux/classique, vide/incomplet/complet,
gel, ajustement/révision, erreur de validation avec conservation de saisie et PDF.
Les captures restent dans `/tmp`. Les tests couvrent aussi négatifs d’accès,
révocation, concurrence par connexions distinctes, échecs atomiques, éléments
prévus uniques, remplacement futur de source, migration répétée et PDF immuables.
