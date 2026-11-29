"""
Module de gestion de la base de données SQLite.
Contient l'initialisation du schéma et la connexion.
"""
import os
import sys
import sqlite3

# En mode exécutable (.exe / frozen PyInstaller), stocker les données dans un
# répertoire utilisateur inscriptible pour qu'elles survivent entre les exécutions :
#   - Windows : %LOCALAPPDATA%\cspilot
#   - Linux/Mac : ~/.local/share/cspilot
# En mode script normal, utiliser le dossier du projet (comportement d'origine).
if os.environ.get('CSPILOT_DATA_DIR'):
    DATA_DIR = os.path.abspath(os.environ['CSPILOT_DATA_DIR'])
elif getattr(sys, 'frozen', False):
    if os.name == 'nt':
        DATA_DIR = os.path.join(
            os.environ.get('LOCALAPPDATA', os.path.join(os.path.expanduser('~'), 'AppData', 'Local')),
            'cspilot'
        )
    else:
        DATA_DIR = os.path.join(os.path.expanduser('~'), '.local', 'share', 'cspilot')
else:
    DATA_DIR = os.path.dirname(os.path.abspath(__file__))

os.makedirs(DATA_DIR, exist_ok=True)
DATABASE = os.path.join(DATA_DIR, 'cspilot.db')


def get_db():
    """Connexion à la base de données"""
    from fiches_db import ConnexionFiches
    conn = sqlite3.connect(DATABASE, factory=ConnexionFiches)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


# Liste de toutes les versions de migration connues.
# Quand init_db() cree une base neuve, il les marque toutes comme appliquees
# pour eviter que le migration_manager ne tente de les re-executer.
ALL_MIGRATION_VERSIONS = [
    ('0001', 'Schema initial'),
    ('0003', 'Ajout table absences'),
    ('0004', 'Ajout tables variables paie'),
    ('0005', 'Ajout infos salaries'),
    ('0006', 'Ajout prepa paie'),
    ('0007', 'Ajout conges salaries'),
    ('0008', 'Ajout cloture conges'),
    ('0009', 'Ajout postes ALISFA'),
    ('0010', 'Ajout heures reelles supps'),
    ('0011', 'Ajout consentement email'),
    ('0012', 'Ajout systeme budgetaire'),
    ('0013', 'Ajout budget reel'),
    ('0014', 'Ajout frequentation creche'),
    ('0015', 'Ajout responsable terrain creche'),
    ('0016', 'Ajout subventions'),
    ('0017', 'Ajout benevoles'),
    ('0018', 'Ajout gestion des salles'),
    ('0019', 'Ajout module tresorerie'),
    ('0020', 'Solde initial global tresorerie'),
    ('0021', 'Ajout epargne tresorerie'),
    ('0022', 'Module comptable factures'),
    ('0023', 'Archivage exportations ecritures'),
    ('0024', 'Ajout module generation contrats'),
    ('0025', 'Correctif colonnes contrats generes'),
    ('0026', 'Module comptabilite analytique'),
    ('0027', 'Ajout gestion types secteur'),
    ('0028', 'Ajout module analyse ALSH'),
    ('0029', 'Ajout module budget previsionnel'),
    ('0030', 'Ameliorations subventions'),
    ('0031', 'Ajout demandes conges'),
    ('0032', 'Ajout force_password_change'),
    ('0033', 'Ajout commandes salaries et delegations'),
    ('0034', 'Prevention sante au travail'),
    ('0035', 'Recuperation partielle'),
    ('0036', 'Horaires forfait jour'),
    ('0037', 'Journal des acces'),
    ('0038', 'Correctif types variables paie'),
    ('0039', 'Journal des actions metier'),
    ('0040', 'Module CSE'),
    ('0041', 'MAJ modèles IA (chatbot_model)'),
    ('0042', 'Ajout simulateur PS CAF'),
    ('0043', 'Compat simulateur PS EAJE prév/réel'),
    ('0044', 'Types PS ALSH (perisco / extrasco)'),
    ('0045', 'Ajout simulateur de paie'),
    ('0046', 'Ajout maintien de salaire'),
    ('0047', 'Ajout module bilan action'),
    ('0048', 'Délégation récurrences de salle'),
    ('0049', 'Module Planificateur de taches'),
    ('0050', 'Ajout quantité aux commandes salariés'),
    ('0051', 'Ajout action budget aux subventions'),
    ('0052', 'Types de subvention'),
    ('0053', 'Synonymes de secteurs'),
    ('0054', 'Journal des recherches (barre intelligente)'),
    ('0055', 'Créneau soir optionnel (entretien / vacances)'),
    ('0056', 'Fiches de travail budget actualisé'),
    ('0057', 'Heures supp payées déduites du compteur de récup'),
    ('0058', 'Profil du valideur direction/comptable des demandes'),
    ('0059', 'Pause méridienne rémunérée (saisie des heures)'),
    ('0060', 'Priorité numérique relative du planificateur'),
    ('0061', 'Type de benevolat, date de fin et suivi des heures'),
    ('0062', 'Charte du benevolat signee'),
    ('0063', 'Delegation de la gestion des benevoles'),
    ('0064', 'Fonction du salarie'),
    ('0065', 'Versions et integrite des fiches mensuelles'),
    ('0066', 'Revocation des sessions'),
    ('0067', 'Circuit ordonne des fiches mensuelles'),
    ('0068', 'Coherence absences recuperations et preparation paie'),
    ('0069', 'Preuves des exports comptables'),
    ('0070', 'Référence annuelle et modes des comptes du budget'),
    ('0071', 'Résilience et convergence du schéma'),
    ('0072', 'Propositions d’amélioration'),
    ('0073', 'Fiche d’identité du centre'),
    ('0074', 'Lectures individuelles des messages du CSE'),
    ('0075', 'Suivi des stagiaires'),
    ('0076', 'Lectures individuelles des annonces de stagiaires'),
    ('0077', 'Budget initial annuel détaillé'),
    ('0078', 'Gel annuel et suivi des écarts'),
    ('0079', 'Sites physiques et produits d’entretien'),
    ('0080', 'Messages de la direction aux salariés'),
    ('0081', 'Journée de solidarité annuelle'),
    ('0082', 'Annulations datées des récupérations validées'),
    ('0083', 'Lieux d intervention dans Mon equipe'),
    ('0084', 'Assistant personnel : conversation et mémoire'),
    ('0085', 'Assistant : boîte de réception documentaire'),
    ('0086', 'Assistant : rendez-vous et tâches préparés'),
    ('0087', 'Activité et disponibilités des bénévoles'),
]

# Types de subvention par defaut (migration 0052)
# (nom, couleur, ordre) — types manageables (creation / suppression) servant a
# regrouper les subventions par organisme financeur sur la page subventions.
_TYPES_SUBVENTION_DEFAUT = [
    ('SUBV. GLOBAL', '#579bfc', 0),
    ('CAF PS', '#00c875', 1),
    ('CAF', '#a25ddc', 2),
    ('VILLE', '#fdab3d', 3),
    ('METROPOLE', '#e2445c', 4),
    ('ETAT', '#037f4c', 5),
    ('AUTRES', '#808080', 6),
]

# Postes de depense par defaut (migration 0012)
_POSTES_DEPENSE_DEFAUT = [
    ('Alimentation', ['creche', 'accueil_loisirs', 'famille', 'emploi_formation', 'administratif', 'entretien']),
    ("Fournitures d'activites", ['creche', 'accueil_loisirs', 'famille', 'emploi_formation', 'administratif']),
    ('Petit equipement', ['creche', 'accueil_loisirs', 'famille', 'emploi_formation', 'administratif', 'entretien']),
    ("Petit equipement d'activite", ['creche', 'accueil_loisirs', 'famille', 'emploi_formation', 'administratif']),
    ('Honoraires', ['creche', 'accueil_loisirs', 'famille', 'emploi_formation', 'administratif', 'entretien']),
    ('Mission/reception', ['creche', 'accueil_loisirs', 'famille', 'emploi_formation', 'administratif']),
    ('Restauration', ['creche', 'accueil_loisirs']),
    ('Couches', ['creche']),
    ('Reparation', ['creche', 'entretien']),
    ('Transport', ['famille', 'accueil_loisirs']),
    ('Sorties', ['famille', 'accueil_loisirs']),
    ('Fournitures de bureau', ['administratif']),
    ("Produit d'entretien", ['administratif', 'entretien']),
]


def _affinite_colonne(cursor, table, colonne):
    """Retourne le type declare d'une colonne (PRAGMA table_info), ou None."""
    for row in cursor.execute(f'PRAGMA table_info({table})'):  # noqa: S608 - nom de table en dur
        if row[1] == colonne:
            return (row[2] or '').strip().upper()
    return None


def _corriger_types_variables_paie(cursor):
    """Corrige l'affinite des colonnes numeriques de variables_paie et
    variables_paie_defauts creees en TEXT par d'anciennes versions du schema.

    SQLite stockait alors 0/1 sous forme de texte ('0'), valeur consideree
    comme vraie cote Python/Jinja : toutes les cases mutuelle apparaissaient
    cochees apres enregistrement. Reconstruit les tables avec les types
    INTEGER/REAL (schema des migrations 0004 et 0010) et convertit les
    donnees existantes. Idempotent : ne fait rien si les types sont corrects.
    """
    def _reconstruire(table, schema_corrige, cibles, conversions):
        anciennes = {row[1] for row in cursor.execute(f'PRAGMA table_info({table})')}  # noqa: S608
        cursor.execute(f'DROP TABLE IF EXISTS {table}_corrige')  # noqa: S608
        cursor.execute(schema_corrige)
        cols = [c for c in cibles if c in anciennes]
        exprs = [conversions.get(c, c) for c in cols]
        # Noms de colonnes et expressions definis en dur ci-dessous, jamais
        # issus de donnees utilisateur.
        cursor.execute(  # noqa: S608
            f"INSERT INTO {table}_corrige ({', '.join(cols)}) "
            f"SELECT {', '.join(exprs)} FROM {table}"
        )
        cursor.execute(f'DROP TABLE {table}')  # noqa: S608
        cursor.execute(f'ALTER TABLE {table}_corrige RENAME TO {table}')  # noqa: S608

    if _affinite_colonne(cursor, 'variables_paie', 'mutuelle') not in (None, 'INTEGER'):
        _reconstruire(
            'variables_paie',
            '''CREATE TABLE variables_paie_corrige (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                mois INTEGER NOT NULL,
                annee INTEGER NOT NULL,
                mutuelle INTEGER NOT NULL DEFAULT 0,
                nb_enfants INTEGER NOT NULL DEFAULT 0,
                transport REAL NOT NULL DEFAULT 0,
                acompte REAL NOT NULL DEFAULT 0,
                saisie_salaire REAL NOT NULL DEFAULT 0,
                pret_avance REAL NOT NULL DEFAULT 0,
                autres_regularisation REAL NOT NULL DEFAULT 0,
                commentaire TEXT,
                heures_reelles REAL,
                heures_supps REAL,
                saisi_par INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (saisi_par) REFERENCES users(id),
                UNIQUE(user_id, mois, annee)
            )''',
            ['id', 'user_id', 'mois', 'annee', 'mutuelle', 'nb_enfants',
             'transport', 'acompte', 'saisie_salaire', 'pret_avance',
             'autres_regularisation', 'commentaire', 'heures_reelles',
             'heures_supps', 'saisi_par', 'created_at', 'updated_at'],
            {
                'mutuelle': 'CASE WHEN CAST(mutuelle AS INTEGER) <> 0 THEN 1 ELSE 0 END',
                'nb_enfants': 'COALESCE(CAST(nb_enfants AS INTEGER), 0)',
                'transport': 'COALESCE(CAST(transport AS REAL), 0)',
                'acompte': 'COALESCE(CAST(acompte AS REAL), 0)',
                'saisie_salaire': 'COALESCE(CAST(saisie_salaire AS REAL), 0)',
                'pret_avance': 'COALESCE(CAST(pret_avance AS REAL), 0)',
                'autres_regularisation': 'COALESCE(CAST(autres_regularisation AS REAL), 0)',
            },
        )

    if _affinite_colonne(cursor, 'variables_paie_defauts', 'mutuelle') not in (None, 'INTEGER'):
        _reconstruire(
            'variables_paie_defauts',
            '''CREATE TABLE variables_paie_defauts_corrige (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE,
                mutuelle INTEGER NOT NULL DEFAULT 0,
                nb_enfants INTEGER NOT NULL DEFAULT 0,
                saisie_salaire REAL NOT NULL DEFAULT 0,
                pret_avance REAL NOT NULL DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )''',
            ['id', 'user_id', 'mutuelle', 'nb_enfants', 'saisie_salaire', 'pret_avance'],
            {
                'mutuelle': 'CASE WHEN CAST(mutuelle AS INTEGER) <> 0 THEN 1 ELSE 0 END',
                'nb_enfants': 'COALESCE(CAST(nb_enfants AS INTEGER), 0)',
                'saisie_salaire': 'COALESCE(CAST(saisie_salaire AS REAL), 0)',
                'pret_avance': 'COALESCE(CAST(pret_avance AS REAL), 0)',
            },
        )


def init_db():
    """Initialisation de la base de données avec le schema complet."""
    from contextlib import closing
    with closing(get_db()) as conn, conn.migration_atomique():
        neuve = not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
        _initialiser_schema(conn, neuve)


def _initialiser_schema(conn, neuve):
    cursor = conn.cursor()

    # ===== Table des utilisateurs =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            prenom TEXT NOT NULL,
            login TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            profil TEXT NOT NULL,
            secteur_id INTEGER,
            responsable_id INTEGER,
            actif INTEGER DEFAULT 1,
            solde_initial REAL DEFAULT 0,
            cp_acquis REAL DEFAULT 0,
            cp_a_prendre REAL DEFAULT 0,
            cp_pris REAL DEFAULT 0,
            cc_solde REAL DEFAULT 0,
            date_entree TEXT,
            pesee INTEGER,
            competence INTEGER,
            maintien REAL DEFAULT 0,
            email TEXT,
            email_notifications_enabled INTEGER DEFAULT 0,
            force_password_change INTEGER DEFAULT 0,
            adresse TEXT,
            date_naissance TEXT,
            numero_secu TEXT,
            fonction TEXT,
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id),
            FOREIGN KEY (responsable_id) REFERENCES users(id)
        )
    ''')

    # ===== Liste des fonctions proposees (migration 0064) =====
    # Renseignee avec les informations de contrat, completable par la direction.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS fonctions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            libelle TEXT NOT NULL UNIQUE,
            ordre INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    from migrations import FONCTIONS_INITIALES
    for ordre, libelle in enumerate(FONCTIONS_INITIALES):
        cursor.execute(
            'INSERT OR IGNORE INTO fonctions (libelle, ordre) VALUES (?, ?)',
            (libelle, ordre)
        )

    # ===== Table des secteurs =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS secteurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL UNIQUE,
            description TEXT,
            type_secteur TEXT DEFAULT NULL,
            synonymes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # ===== Table des plannings theoriques =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS planning_theorique (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type_periode TEXT NOT NULL,
            date_debut_validite TEXT NOT NULL DEFAULT '2000-01-01',
            type_alternance TEXT DEFAULT 'fixe',
            lundi_matin_debut TEXT,
            lundi_matin_fin TEXT,
            lundi_aprem_debut TEXT,
            lundi_aprem_fin TEXT,
            lundi_soir_debut TEXT,
            lundi_soir_fin TEXT,
            mardi_matin_debut TEXT,
            mardi_matin_fin TEXT,
            mardi_aprem_debut TEXT,
            mardi_aprem_fin TEXT,
            mardi_soir_debut TEXT,
            mardi_soir_fin TEXT,
            mercredi_matin_debut TEXT,
            mercredi_matin_fin TEXT,
            mercredi_aprem_debut TEXT,
            mercredi_aprem_fin TEXT,
            mercredi_soir_debut TEXT,
            mercredi_soir_fin TEXT,
            jeudi_matin_debut TEXT,
            jeudi_matin_fin TEXT,
            jeudi_aprem_debut TEXT,
            jeudi_aprem_fin TEXT,
            jeudi_soir_debut TEXT,
            jeudi_soir_fin TEXT,
            vendredi_matin_debut TEXT,
            vendredi_matin_fin TEXT,
            vendredi_aprem_debut TEXT,
            vendredi_aprem_fin TEXT,
            vendredi_soir_debut TEXT,
            vendredi_soir_fin TEXT,
            total_hebdo REAL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')

    # ===== Table alternance reference =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS alternance_reference (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date_reference TEXT NOT NULL,
            date_debut_validite TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')

    # ===== Table des anomalies =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS anomalies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date_modification TEXT NOT NULL,
            date_concernee TEXT NOT NULL,
            type_anomalie TEXT NOT NULL,
            gravite TEXT NOT NULL,
            description TEXT,
            ancienne_valeur TEXT,
            nouvelle_valeur TEXT,
            traitee INTEGER DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')

    # ===== Table des heures reelles =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS heures_reelles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            heure_debut_matin TEXT,
            heure_fin_matin TEXT,
            heure_debut_aprem TEXT,
            heure_fin_aprem TEXT,
            heure_debut_soir TEXT,
            heure_fin_soir TEXT,
            commentaire TEXT,
            type_saisie TEXT DEFAULT 'heures_sup',
            declaration_conforme INTEGER DEFAULT 0,
            pause_remuneree INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            UNIQUE(user_id, date)
        )
    ''')

    # ===== Table des accusés réception prévention santé =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS prevention_dismissals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            message_key TEXT NOT NULL,
            dismissed_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, message_key),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')

    # ===== Table des validations mensuelles =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS validations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            mois INTEGER NOT NULL,
            annee INTEGER NOT NULL,
            validation_salarie TEXT,
            validation_responsable TEXT,
            validation_directeur TEXT,
            date_salarie TEXT,
            date_responsable TEXT,
            date_directeur TEXT,
            bloque INTEGER DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id),
            UNIQUE(user_id, mois, annee)
        )
    ''')

    # ===== Table des periodes de vacances scolaires =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS periodes_vacances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            date_debut TEXT NOT NULL,
            date_fin TEXT NOT NULL,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    ''')

    # ===== Table d'historique des modifications =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS historique_modifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id_modifie INTEGER NOT NULL,
            date_concernee TEXT NOT NULL,
            modifie_par INTEGER NOT NULL,
            date_modification TEXT DEFAULT CURRENT_TIMESTAMP,
            action TEXT NOT NULL,
            anciennes_valeurs TEXT,
            nouvelles_valeurs TEXT,
            FOREIGN KEY (user_id_modifie) REFERENCES users(id),
            FOREIGN KEY (modifie_par) REFERENCES users(id)
        )
    ''')

    # ===== Journal des acces (securite, migration 0037) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS journal_acces (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date_heure TEXT DEFAULT CURRENT_TIMESTAMP,
            login_saisi TEXT,
            user_id INTEGER,
            evenement TEXT NOT NULL,
            adresse_ip TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_journal_acces_date ON journal_acces(date_heure)"
    )

    # ===== Journal des actions metier (audit, migration 0039) =====
    # Trace les actions qui modifient l'etat (cloture conges, variables paie,
    # documents salaries, generation de contrats...). Complementaire de
    # journal_acces qui ne couvre que les connexions.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS journal_actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date_heure TEXT DEFAULT CURRENT_TIMESTAMP,
            user_id INTEGER,
            action TEXT NOT NULL,
            cible_type TEXT,
            cible_id INTEGER,
            details TEXT,
            adresse_ip TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_journal_actions_date ON journal_actions(date_heure)"
    )

    # ===== Journal des recherches (barre intelligente, migration 0054) =====
    # Trace les termes saisis dans la barre de recherche intelligente et le fait
    # que la recherche ait abouti (redirection / choix) ou non. Permet a la
    # direction de voir les termes reellement utilises (et d'ajouter des
    # synonymes). Aucune donnee sensible : uniquement le terme saisi.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS recherche_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date_heure TEXT DEFAULT CURRENT_TIMESTAMP,
            user_id INTEGER,
            terme TEXT NOT NULL,
            type_resultat TEXT,
            a_resultat INTEGER DEFAULT 0,
            libelle TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_recherche_log_date ON recherche_log(date_heure)"
    )

    # ===== Table des demandes de recuperation =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS demandes_recup (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date_demande TEXT DEFAULT CURRENT_TIMESTAMP,
            date_debut TEXT NOT NULL,
            date_fin TEXT NOT NULL,
            nb_jours REAL NOT NULL,
            nb_heures REAL NOT NULL,
            type_demande TEXT DEFAULT 'journee',
            heure_debut TEXT,
            heure_fin TEXT,
            motif_demande TEXT,
            statut TEXT DEFAULT 'en_attente_responsable',
            validation_responsable TEXT,
            date_validation_responsable TEXT,
            validation_direction TEXT,
            date_validation_direction TEXT,
            profil_validation_direction TEXT,
            motif_refus TEXT,
            refuse_par INTEGER,
            date_refus TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (refuse_par) REFERENCES users(id)
        )
    ''')

    # ===== Table des demandes de conges =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS demandes_conges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type_conge TEXT NOT NULL,
            date_demande TEXT DEFAULT CURRENT_TIMESTAMP,
            date_debut TEXT NOT NULL,
            date_fin TEXT NOT NULL,
            nb_jours REAL NOT NULL,
            motif_demande TEXT,
            statut TEXT DEFAULT 'en_attente_responsable',
            validation_responsable TEXT,
            date_validation_responsable TEXT,
            validation_direction TEXT,
            date_validation_direction TEXT,
            profil_validation_direction TEXT,
            motif_refus TEXT,
            refuse_par INTEGER,
            date_refus TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (refuse_par) REFERENCES users(id)
        )
    ''')

    # ===== Table des jours feries =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS jours_feries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            annee INTEGER NOT NULL,
            date TEXT NOT NULL,
            libelle TEXT NOT NULL,
            UNIQUE(date)
        )
    ''')

    # ===== Table planning enfance =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS planning_enfance_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            annee INTEGER NOT NULL,
            config_json TEXT NOT NULL,
            created_by INTEGER,
            updated_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (created_by) REFERENCES users(id),
            FOREIGN KEY (updated_by) REFERENCES users(id),
            UNIQUE(user_id, annee)
        )
    ''')

    # ===== Table des absences (migration 0003) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS absences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            motif TEXT NOT NULL,
            date_debut TEXT NOT NULL,
            date_fin TEXT NOT NULL,
            date_reprise TEXT,
            commentaire TEXT,
            jours_ouvres REAL NOT NULL,
            justificatif_path TEXT,
            justificatif_nom TEXT,
            saisi_par INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (saisi_par) REFERENCES users(id)
        )
    ''')

    # ===== Table parametres applicatifs =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS app_settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT NOT NULL UNIQUE,
            value TEXT NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # ===== Table forfait jour =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS presence_forfait_jour (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            type_journee TEXT NOT NULL,
            commentaire TEXT,
            matin_debut TEXT,
            matin_fin TEXT,
            aprem_debut TEXT,
            aprem_fin TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            UNIQUE(user_id, date)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS validation_forfait_jour (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            mois INTEGER NOT NULL,
            annee INTEGER NOT NULL,
            date_validation TEXT DEFAULT CURRENT_TIMESTAMP,
            valide_par INTEGER NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (valide_par) REFERENCES users(id),
            UNIQUE(user_id, mois, annee)
        )
    ''')

    # ===== Table variables paie defauts (migration 0004) =====
    # Types numeriques obligatoires : une affinite TEXT stockerait 0/1 sous
    # forme de chaine ('0'), valeur consideree comme vraie cote Python/Jinja
    # (cases mutuelle toutes cochees a l'affichage).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS variables_paie_defauts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            mutuelle INTEGER NOT NULL DEFAULT 0,
            nb_enfants INTEGER NOT NULL DEFAULT 0,
            saisie_salaire REAL NOT NULL DEFAULT 0,
            pret_avance REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')

    # ===== Table variables paie mensuelles (migration 0004 + 0010) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS variables_paie (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            mois INTEGER NOT NULL,
            annee INTEGER NOT NULL,
            mutuelle INTEGER NOT NULL DEFAULT 0,
            nb_enfants INTEGER NOT NULL DEFAULT 0,
            transport REAL NOT NULL DEFAULT 0,
            acompte REAL NOT NULL DEFAULT 0,
            saisie_salaire REAL NOT NULL DEFAULT 0,
            pret_avance REAL NOT NULL DEFAULT 0,
            autres_regularisation REAL NOT NULL DEFAULT 0,
            commentaire TEXT,
            heures_reelles REAL,
            heures_supps REAL,
            hs_deduites_compteur INTEGER,
            saisi_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (saisi_par) REFERENCES users(id),
            UNIQUE(user_id, mois, annee)
        )
    ''')

    # ===== Table contrats (migration 0005 + 0006) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS contrats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type_contrat TEXT NOT NULL,
            date_debut TEXT NOT NULL,
            date_fin TEXT,
            forfait TEXT,
            nbr_jours REAL,
            temps_hebdo REAL,
            fichier_path TEXT,
            fichier_nom TEXT,
            saisi_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (saisi_par) REFERENCES users(id)
        )
    ''')

    # ===== Table documents salaries (migration 0005) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS documents_salaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type_document TEXT NOT NULL,
            description TEXT,
            fichier_path TEXT NOT NULL,
            fichier_nom TEXT NOT NULL,
            saisi_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (saisi_par) REFERENCES users(id)
        )
    ''')

    # ===== Table statut preparation paie (migration 0006) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS prepa_paie_statut (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            mois INTEGER NOT NULL,
            annee INTEGER NOT NULL,
            traite INTEGER NOT NULL DEFAULT 0,
            traite_par INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (traite_par) REFERENCES users(id),
            UNIQUE(user_id, mois, annee)
        )
    ''')

    # ===== Table cloture conges mensuelle (migration 0008) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS conges_cloture_mensuelle (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mois INTEGER NOT NULL,
            annee INTEGER NOT NULL,
            cloture_le TEXT DEFAULT CURRENT_TIMESTAMP,
            cloture_par INTEGER NOT NULL,
            nb_salaries_traites INTEGER DEFAULT 0,
            detail TEXT,
            UNIQUE(mois, annee),
            FOREIGN KEY (cloture_par) REFERENCES users(id)
        )
    ''')

    # ===== Table postes ALISFA (migration 0009) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS postes_alisfa (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            intitule TEXT NOT NULL,
            famille_metier TEXT NOT NULL,
            emploi_repere TEXT,
            formation_niveau INTEGER DEFAULT 1,
            complexite_niveau INTEGER DEFAULT 1,
            autonomie_niveau INTEGER DEFAULT 1,
            relationnel_niveau INTEGER DEFAULT 1,
            finances_niveau INTEGER DEFAULT 1,
            rh_niveau INTEGER DEFAULT 1,
            securite_niveau INTEGER DEFAULT 1,
            projet_niveau INTEGER DEFAULT 1,
            total_points INTEGER DEFAULT 0,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    ''')

    # ===== Tables budget (migration 0012) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS postes_depense (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL UNIQUE,
            actif INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS postes_depense_secteur_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            poste_depense_id INTEGER NOT NULL,
            type_secteur TEXT NOT NULL,
            FOREIGN KEY (poste_depense_id) REFERENCES postes_depense(id) ON DELETE CASCADE,
            UNIQUE(poste_depense_id, type_secteur)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            secteur_id INTEGER NOT NULL,
            annee INTEGER NOT NULL,
            montant_global REAL NOT NULL DEFAULT 0,
            cree_par INTEGER,
            modifie_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id) ON DELETE CASCADE,
            FOREIGN KEY (cree_par) REFERENCES users(id),
            FOREIGN KEY (modifie_par) REFERENCES users(id),
            UNIQUE(secteur_id, annee)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_lignes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            budget_id INTEGER NOT NULL,
            poste_depense_id INTEGER NOT NULL,
            periode TEXT NOT NULL DEFAULT 'annuel',
            montant REAL NOT NULL DEFAULT 0,
            modifie_par INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (budget_id) REFERENCES budgets(id) ON DELETE CASCADE,
            FOREIGN KEY (poste_depense_id) REFERENCES postes_depense(id) ON DELETE CASCADE,
            FOREIGN KEY (modifie_par) REFERENCES users(id),
            UNIQUE(budget_id, poste_depense_id, periode)
        )
    ''')

    # ===== Table budget reel (migration 0013) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_reel_lignes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            budget_id INTEGER NOT NULL,
            poste_depense_id INTEGER NOT NULL,
            periode TEXT NOT NULL DEFAULT 'annuel',
            montant REAL NOT NULL DEFAULT 0,
            commentaire TEXT,
            modifie_par INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (budget_id) REFERENCES budgets(id) ON DELETE CASCADE,
            FOREIGN KEY (poste_depense_id) REFERENCES postes_depense(id) ON DELETE CASCADE,
            FOREIGN KEY (modifie_par) REFERENCES users(id),
            UNIQUE(budget_id, poste_depense_id, periode)
        )
    ''')

    # ===== Table frequentation creche (migration 0014 + 0015) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS frequentation_creche (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            secteur_id INTEGER NOT NULL,
            tranche TEXT NOT NULL,
            nb_enfants REAL DEFAULT 0,
            responsable_terrain INTEGER DEFAULT 0,
            updated_by INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id),
            FOREIGN KEY (updated_by) REFERENCES users(id),
            UNIQUE(secteur_id, tranche)
        )
    ''')

    # ===== Lieux d'intervention habituels (migration 0083) =====
    from schema_equipe_lieux import creer_schema as creer_schema_equipe_lieux
    creer_schema_equipe_lieux(conn)

    # ===== Tables subventions (migration 0016) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS subventions_analytiques (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL UNIQUE,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Types de subvention (categories manageables : SUBV. GLOBAL, CAF, VILLE...).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS subventions_types (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL UNIQUE,
            couleur TEXT DEFAULT '#579bfc',
            ordre INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    cursor.execute("SELECT COUNT(*) FROM subventions_types")
    if cursor.fetchone()[0] == 0:
        for nom_type, couleur_type, ordre_type in _TYPES_SUBVENTION_DEFAUT:
            cursor.execute(
                'INSERT INTO subventions_types (nom, couleur, ordre) VALUES (?, ?, ?)',
                (nom_type, couleur_type, ordre_type)
            )

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS subventions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            groupe TEXT NOT NULL DEFAULT 'nouveau_projet',
            type_id INTEGER,
            assignee_1_id INTEGER,
            assignee_2_id INTEGER,
            date_echeance TEXT,
            montant_demande REAL DEFAULT 0,
            montant_accorde REAL DEFAULT 0,
            date_notification TEXT,
            justificatif_path TEXT,
            justificatif_nom TEXT,
            analytique_id INTEGER,
            contact_email TEXT,
            compte_comptable TEXT,
            annee_action TEXT,
            compte_comptable_1_id INTEGER,
            compte_comptable_2_id INTEGER,
            benevoles_ids TEXT DEFAULT '[]',
            action_budget_id INTEGER,
            ordre INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (assignee_1_id) REFERENCES users(id),
            FOREIGN KEY (assignee_2_id) REFERENCES users(id),
            FOREIGN KEY (analytique_id) REFERENCES subventions_analytiques(id),
            FOREIGN KEY (compte_comptable_1_id) REFERENCES comptabilite_comptes(id),
            FOREIGN KEY (compte_comptable_2_id) REFERENCES comptabilite_comptes(id),
            FOREIGN KEY (action_budget_id) REFERENCES comptabilite_actions(id),
            FOREIGN KEY (type_id) REFERENCES subventions_types(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS subventions_sous_elements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subvention_id INTEGER NOT NULL,
            nom TEXT NOT NULL,
            assignee_id INTEGER,
            statut TEXT NOT NULL DEFAULT 'non_commence',
            date_echeance TEXT,
            document_path TEXT,
            document_nom TEXT,
            ordre INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (subvention_id) REFERENCES subventions(id) ON DELETE CASCADE,
            FOREIGN KEY (assignee_id) REFERENCES users(id)
        )
    ''')

    # ===== Table benevoles (migration 0017, colonnes 0061 et 0062) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS benevoles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            groupe TEXT NOT NULL DEFAULT 'nouveau',
            responsable_id INTEGER,
            date_debut TEXT,
            date_fin TEXT,
            email TEXT,
            telephone TEXT,
            adresse TEXT,
            competences TEXT,
            type_benevolat TEXT,
            charte_signee INTEGER DEFAULT 0,
            heures_semaine TEXT DEFAULT '',
            ordre INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (responsable_id) REFERENCES users(id)
        )
    ''')

    # ===== Suivi des heures de benevolat (migration 0061) =====
    # Une activite est definie pour une annee : le volume et le calendrier
    # changent d'un exercice a l'autre. Deux modes, ceux du classeur tenu
    # jusqu'ici : « seance » (on liste les dates, ex. les jours de CA, et on
    # coche les presents) et « forfait » (volume annuel, ex. cafe senior
    # « sur 80 h a l'annee », dont on retranche les absences au prorata).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS benevoles_activites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            annee INTEGER NOT NULL,
            mode TEXT NOT NULL DEFAULT 'seance',
            heures_seance REAL DEFAULT 0,
            volume_annuel REAL DEFAULT 0,
            nb_seances INTEGER DEFAULT 0,
            ordre INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS benevoles_seances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            activite_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            heures REAL NOT NULL DEFAULT 0,
            FOREIGN KEY (activite_id) REFERENCES benevoles_activites(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS benevoles_participations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            activite_id INTEGER NOT NULL,
            benevole_id INTEGER NOT NULL,
            absences INTEGER NOT NULL DEFAULT 0,
            UNIQUE (activite_id, benevole_id),
            FOREIGN KEY (activite_id) REFERENCES benevoles_activites(id),
            FOREIGN KEY (benevole_id) REFERENCES benevoles(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS benevoles_presences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            seance_id INTEGER NOT NULL,
            benevole_id INTEGER NOT NULL,
            present INTEGER NOT NULL DEFAULT 0,
            UNIQUE (seance_id, benevole_id),
            FOREIGN KEY (seance_id) REFERENCES benevoles_seances(id),
            FOREIGN KEY (benevole_id) REFERENCES benevoles(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS benevoles_heures_autres (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            benevole_id INTEGER NOT NULL,
            annee INTEGER NOT NULL,
            date TEXT,
            libelle TEXT,
            heures REAL NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (benevole_id) REFERENCES benevoles(id)
        )
    ''')

    # ===== Commandes salaries et delegations (migration 0033) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS commandes_salaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date_demande TEXT NOT NULL,
            description TEXT NOT NULL,
            reference TEXT,
            quantite INTEGER NOT NULL DEFAULT 1,
            prix REAL,
            urgence TEXT NOT NULL DEFAULT 'normal',
            groupe TEXT NOT NULL DEFAULT 'en_cours',
            traite_par INTEGER,
            date_traitement TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (traite_par) REFERENCES users(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS delegations_missions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mission_key TEXT NOT NULL UNIQUE,
            delegated_user_id INTEGER NOT NULL,
            delegated_by_user_id INTEGER NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (delegated_user_id) REFERENCES users(id),
            FOREIGN KEY (delegated_by_user_id) REFERENCES users(id)
        )
    ''')

    # Délégation : salariés autorisés à créer des réservations de salle
    # récurrentes (par défaut réservé aux responsables / direction).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS delegations_salles_recurrence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            granted_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (granted_by) REFERENCES users(id)
        )
    ''')

    # Délégation : salariés à qui la gestion complète de la page bénévoles
    # (répertoire et suivi des heures) est confiée (migration 0063).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS delegations_benevoles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            granted_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (granted_by) REFERENCES users(id)
        )
    ''')

    # ===== Module CSE (migration 0040) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS cse_membres (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            ajoute_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (ajoute_par) REFERENCES users(id)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS cse_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titre TEXT,
            contenu TEXT NOT NULL,
            date_validite TEXT NOT NULL,
            statut TEXT NOT NULL DEFAULT 'actif',
            cree_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            archive_le TEXT,
            FOREIGN KEY (cree_par) REFERENCES users(id)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS cse_soldes_initiaux (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte TEXT NOT NULL UNIQUE,
            date_solde TEXT NOT NULL,
            montant REAL NOT NULL DEFAULT 0,
            updated_par INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (updated_par) REFERENCES users(id)
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS cse_mouvements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte TEXT NOT NULL DEFAULT 'banque',
            type TEXT NOT NULL,
            date_mouvement TEXT NOT NULL,
            montant REAL NOT NULL,
            commentaire TEXT,
            cree_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (cree_par) REFERENCES users(id)
        )
    ''')
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_cse_mouvements_date ON cse_mouvements(date_mouvement)"
    )

    # ===== Tables salles (migration 0018) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS salles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            capacite INTEGER,
            description TEXT DEFAULT '',
            couleur TEXT DEFAULT '#2563eb',
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS recurrences_salles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            salle_id INTEGER NOT NULL,
            titre TEXT NOT NULL,
            description TEXT DEFAULT '',
            jour_semaine INTEGER NOT NULL,
            heure_debut TEXT NOT NULL,
            heure_fin TEXT NOT NULL,
            date_debut TEXT NOT NULL,
            date_fin TEXT NOT NULL,
            exclure_vacances INTEGER DEFAULT 1,
            exclure_feries INTEGER DEFAULT 1,
            active INTEGER DEFAULT 1,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (salle_id) REFERENCES salles(id),
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reservations_salles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            salle_id INTEGER NOT NULL,
            titre TEXT NOT NULL,
            description TEXT DEFAULT '',
            date TEXT NOT NULL,
            heure_debut TEXT NOT NULL,
            heure_fin TEXT NOT NULL,
            recurrence_id INTEGER,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (salle_id) REFERENCES salles(id),
            FOREIGN KEY (recurrence_id) REFERENCES recurrences_salles(id) ON DELETE CASCADE,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    ''')

    # ===== Tables tresorerie (migration 0019) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tresorerie_imports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type_import TEXT NOT NULL,
            fichier_nom TEXT NOT NULL,
            annee INTEGER,
            mois_debut INTEGER,
            mois_fin INTEGER,
            nb_ecritures INTEGER DEFAULT 0,
            nb_comptes INTEGER DEFAULT 0,
            importe_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (importe_par) REFERENCES users(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tresorerie_comptes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte_num TEXT NOT NULL UNIQUE,
            libelle_original TEXT,
            libelle_affiche TEXT,
            type_compte TEXT NOT NULL DEFAULT 'charge',
            actif INTEGER DEFAULT 1,
            ordre_affichage INTEGER DEFAULT 999,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tresorerie_donnees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte_num TEXT NOT NULL,
            annee INTEGER NOT NULL,
            mois INTEGER NOT NULL,
            montant REAL NOT NULL DEFAULT 0,
            import_id INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (import_id) REFERENCES tresorerie_imports(id),
            UNIQUE(compte_num, annee, mois)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tresorerie_solde_initial (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            annee INTEGER NOT NULL,
            mois INTEGER NOT NULL,
            montant REAL NOT NULL DEFAULT 0,
            annee_ref INTEGER,
            mois_ref INTEGER,
            saisi_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (saisi_par) REFERENCES users(id),
            UNIQUE(annee, mois)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tresorerie_budget_n (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte_num TEXT NOT NULL,
            annee INTEGER NOT NULL,
            mois INTEGER NOT NULL,
            montant REAL NOT NULL DEFAULT 0,
            saisi_par INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (saisi_par) REFERENCES users(id),
            UNIQUE(compte_num, annee, mois)
        )
    ''')

    # ===== Tables epargne tresorerie (migration 0021) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tresorerie_epargne_solde (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            montant REAL NOT NULL DEFAULT 0,
            saisi_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (saisi_par) REFERENCES users(id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tresorerie_epargne_mouvements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type_mouvement TEXT NOT NULL,
            annee INTEGER NOT NULL,
            mois INTEGER NOT NULL,
            montant REAL NOT NULL,
            commentaire TEXT,
            saisi_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (saisi_par) REFERENCES users(id)
        )
    ''')

    # ===== Table fournisseurs (migration 0022) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS fournisseurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            alias1 TEXT,
            alias2 TEXT,
            code_comptable TEXT,
            email_contact TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # ===== Table factures (migration 0022) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS factures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fournisseur_id INTEGER,
            numero_facture TEXT,
            date_facture TEXT,
            date_echeance TEXT,
            montant_ttc REAL,
            description TEXT,
            fichier_path TEXT,
            fichier_nom TEXT,
            fichier_original TEXT,
            secteur_id INTEGER,
            assigned_direction INTEGER DEFAULT 0,
            statut TEXT DEFAULT 'a_traiter',
            approbation TEXT DEFAULT 'en_attente',
            approuve_par INTEGER,
            date_approbation TEXT,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (fournisseur_id) REFERENCES fournisseurs(id),
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id),
            FOREIGN KEY (created_by) REFERENCES users(id),
            FOREIGN KEY (approuve_par) REFERENCES users(id)
        )
    ''')

    # ===== Table historique factures (migration 0022) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS facture_historique (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            facture_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            details TEXT,
            user_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (facture_id) REFERENCES factures(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')

    # ===== Table commentaires factures (migration 0022) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS facture_commentaires (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            facture_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            commentaire TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (facture_id) REFERENCES factures(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')

    # ===== Table regles comptables (migration 0022) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS regles_comptables (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            type_regle TEXT NOT NULL,
            cible TEXT NOT NULL,
            compte_comptable TEXT NOT NULL,
            code_analytique_1 TEXT,
            code_analytique_2 TEXT,
            pourcentage_analytique_1 REAL DEFAULT 100,
            pourcentage_analytique_2 REAL DEFAULT 0,
            modele_libelle TEXT DEFAULT '{supplier} {invoice_number} {date} {period}',
            statut TEXT DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # ===== Table ecritures comptables (migration 0022) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ecritures_comptables (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            facture_id INTEGER NOT NULL,
            date_ecriture TEXT NOT NULL,
            compte TEXT NOT NULL,
            libelle TEXT NOT NULL,
            numero_facture TEXT,
            debit REAL DEFAULT 0,
            credit REAL DEFAULT 0,
            code_analytique TEXT,
            echeance TEXT,
            statut TEXT DEFAULT 'brouillon',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (facture_id) REFERENCES factures(id) ON DELETE CASCADE
        )
    ''')

    # ===== Table archives export (migration 0023) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS archives_export (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom_fichier TEXT NOT NULL,
            fichier_path TEXT NOT NULL,
            nb_ecritures INTEGER DEFAULT 0,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    ''')

    # ===== Table des modeles de contrats (DOCX) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS modeles_contrats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            fichier_path TEXT NOT NULL,
            fichier_nom TEXT NOT NULL,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    ''')

    # ===== Table des lieux de travail =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS lieux_travail (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            adresse TEXT NOT NULL,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    ''')

    # ===== Table des forfaits CEE =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS forfaits_cee (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            montant REAL NOT NULL,
            condition TEXT,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    ''')

    # ===== Table des contrats generes (dernier contrat par salarie) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS contrats_generes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            fichier_path TEXT NOT NULL,
            fichier_nom TEXT NOT NULL,
            type_contrat TEXT,
            created_by INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (created_by) REFERENCES users(id)
        )
    ''')

    # ===== Tables comptabilite analytique (migration 0026) =====

    # Actions analytiques (liste libre, ajoutables par l'utilisateur)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS comptabilite_actions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL UNIQUE,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Plan comptable general (comptes saisis ou importes)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS plan_comptable_general (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte_num TEXT NOT NULL UNIQUE,
            libelle TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Plan comptable analytique (comptes saisis ou importes)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS comptabilite_comptes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte_num TEXT NOT NULL UNIQUE,
            libelle TEXT NOT NULL,
            secteur_id INTEGER,
            action_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id),
            FOREIGN KEY (action_id) REFERENCES comptabilite_actions(id)
        )
    ''')

    # Imports FEC pour le bilan secteurs/actions
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS bilan_fec_imports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fichier_nom TEXT NOT NULL,
            annee INTEGER NOT NULL,
            nb_ecritures INTEGER DEFAULT 0,
            importe_par INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (importe_par) REFERENCES users(id)
        )
    ''')

    # Donnees FEC pour le bilan (charges 6x, produits 7x avec code analytique)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS bilan_fec_donnees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte_num TEXT NOT NULL,
            libelle TEXT,
            code_analytique TEXT,
            annee INTEGER NOT NULL,
            mois INTEGER NOT NULL,
            montant REAL NOT NULL DEFAULT 0,
            import_id INTEGER,
            FOREIGN KEY (import_id) REFERENCES bilan_fec_imports(id) ON DELETE CASCADE
        )
    ''')

    # Taux de logistique par annee
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS bilan_taux_logistique (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            annee INTEGER NOT NULL UNIQUE,
            taux_site1 REAL DEFAULT 0,
            taux_site2 REAL DEFAULT 0,
            taux_global REAL DEFAULT 0,
            taux_selectionne TEXT DEFAULT 'global',
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Bilan action : budget previsionnel et realise d'une action analytique
    # (un enregistrement par action / annee / onglet ; etat complet en JSON)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS bilan_action_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action_id INTEGER NOT NULL,
            annee INTEGER NOT NULL,
            onglet TEXT NOT NULL DEFAULT 'previsionnel'
                CHECK(onglet IN ('previsionnel', 'realise')),
            donnees TEXT,
            total_charges REAL DEFAULT 0,
            total_produits REAL DEFAULT 0,
            updated_by INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(action_id, annee, onglet),
            FOREIGN KEY (action_id) REFERENCES comptabilite_actions(id) ON DELETE CASCADE,
            FOREIGN KEY (updated_by) REFERENCES users(id)
        )
    ''')

    # ===== Table types de secteur (migration 0027) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS types_secteur (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            libelle TEXT NOT NULL,
            ordre INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # ===== Tables module Analyse ALSH (migration 0028) =====

    # Tranches d'âge ALSH (3-5 ans, 6-11 ans, ...)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS alsh_tranches_age (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            libelle TEXT NOT NULL,
            ordre INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Périodes ALSH (Mercredis, Vacances d'hiver, ...)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS alsh_periodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            type TEXT NOT NULL DEFAULT 'custom',
            ordre INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Mapping codes analytiques (par année + période + tranche d'âge)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS alsh_config_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            annee INTEGER NOT NULL,
            periode_id INTEGER NOT NULL,
            tranche_age_id INTEGER NOT NULL,
            code1 TEXT,
            code2 TEXT,
            code3 TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (periode_id) REFERENCES alsh_periodes(id) ON DELETE CASCADE,
            FOREIGN KEY (tranche_age_id) REFERENCES alsh_tranches_age(id) ON DELETE CASCADE,
            UNIQUE(annee, periode_id, tranche_age_id)
        )
    ''')

    # Saisie données NOÉ (par année + période + tranche d'âge)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS alsh_saisie_noe (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            annee INTEGER NOT NULL,
            periode_id INTEGER NOT NULL,
            tranche_age_id INTEGER NOT NULL,
            heures_presence REAL DEFAULT 0,
            nb_enfants INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (periode_id) REFERENCES alsh_periodes(id) ON DELETE CASCADE,
            FOREIGN KEY (tranche_age_id) REFERENCES alsh_tranches_age(id) ON DELETE CASCADE,
            UNIQUE(annee, periode_id, tranche_age_id)
        )
    ''')

    # ===== Tables module Budget Prévisionnel (migration 0029) =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_prev_config_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code_analytique TEXT NOT NULL UNIQUE,
            secteur_id INTEGER NOT NULL,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id) ON DELETE CASCADE
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_prev_saisies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type_budget TEXT NOT NULL CHECK(type_budget IN ('initial', 'actualise')),
            annee INTEGER NOT NULL,
            secteur_id INTEGER NOT NULL,
            compte_num TEXT NOT NULL,
            valeur_temp REAL,
            valeur_def REAL DEFAULT 0,
            commentaire TEXT,
            updated_by INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id) ON DELETE CASCADE,
            FOREIGN KEY (updated_by) REFERENCES users(id),
            UNIQUE(type_budget, annee, secteur_id, compte_num)
        )
    ''')

    # ===== Tables simulateur Prestation de Service CAF (migration 0042) =====
    # Comptes de produits (70x) marqués comme relevant d'une PS CAF, avec le
    # type de simulateur associé (EAJE = crèche, ALSH = accueil de loisirs).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_ps_comptes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte_num TEXT NOT NULL UNIQUE,
            type_ps TEXT NOT NULL CHECK(type_ps IN ('eaje', 'alsh_perisco', 'alsh_extrasco')),
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Saisies du simulateur de PS, attachées au compte, à l'année, au secteur
    # et au type de budget. Le secteur fait partie de la clé : un même compte
    # produit peut être utilisé par deux secteurs (ex. deux crèches). Les
    # données détaillées (paramètres + saisie mensuelle) sont stockées en
    # JSON ; total = montant à reporter sur le compte produit.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_ps_simulations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte_num TEXT NOT NULL,
            annee INTEGER NOT NULL,
            secteur_id INTEGER NOT NULL,
            type_budget TEXT NOT NULL CHECK(type_budget IN ('initial', 'actualise')),
            type_ps TEXT NOT NULL,
            donnees TEXT,
            total REAL DEFAULT 0,
            updated_by INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id) ON DELETE CASCADE,
            FOREIGN KEY (updated_by) REFERENCES users(id),
            UNIQUE(compte_num, annee, secteur_id, type_budget)
        )
    ''')

    # Saisies du simulateur de paie (masse salariale), attachées à l'année, au
    # secteur et au type de budget. Les données détaillées (paramètres, saisie
    # par salarié, CEE, ajouts) sont stockées en JSON ; total = brut annuel à
    # reporter sur le premier compte 641.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_paie_simulations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            annee INTEGER NOT NULL,
            secteur_id INTEGER NOT NULL,
            type_budget TEXT NOT NULL CHECK(type_budget IN ('initial', 'actualise')),
            compte_num TEXT,
            donnees TEXT,
            total REAL DEFAULT 0,
            updated_by INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id) ON DELETE CASCADE,
            FOREIGN KEY (updated_by) REFERENCES users(id),
            UNIQUE(annee, secteur_id, type_budget)
        )
    ''')

    from budget_calculs import creer_schema as creer_schema_budget
    creer_schema_budget(conn)

    # Fiches de travail du budget actualisé (comptes non paramétrés PS / paie,
    # migration 0056) : construction du définitif = réel à date + projection
    # (méthode au choix) + ajustements. Détail stocké en JSON ; total = montant
    # reporté sur la valeur définitive du compte.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS budget_fiches_travail (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            compte_num TEXT NOT NULL,
            annee INTEGER NOT NULL,
            secteur_id INTEGER NOT NULL,
            type_budget TEXT NOT NULL CHECK(type_budget IN ('initial', 'actualise')),
            donnees TEXT,
            total REAL DEFAULT 0,
            updated_by INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (secteur_id) REFERENCES secteurs(id) ON DELETE CASCADE,
            FOREIGN KEY (updated_by) REFERENCES users(id),
            UNIQUE(compte_num, annee, secteur_id, type_budget)
        )
    ''')

    # ===== Tables module Planificateur de taches / Time Blocking (migration 0049) =====

    # Definitions des taches recurrentes (generent des occurrences de taches).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS planif_recurrences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            titre TEXT NOT NULL,
            description TEXT DEFAULT '',
            duree_min INTEGER DEFAULT 30,
            priorite TEXT DEFAULT 'normale',
            priorite_num INTEGER,
            preference TEXT DEFAULT 'aucune',
            secable INTEGER DEFAULT 0,
            duree_min_bloc INTEGER DEFAULT 30,
            frequence TEXT NOT NULL DEFAULT 'hebdomadaire',
            jour_semaine INTEGER,
            jour_mois INTEGER,
            date_debut TEXT NOT NULL,
            date_fin TEXT,
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    ''')

    # Taches et evenements fixes (rendez-vous, reunions) a planifier.
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS planif_taches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type TEXT NOT NULL DEFAULT 'tache',
            titre TEXT NOT NULL,
            description TEXT DEFAULT '',
            couleur TEXT DEFAULT '',
            duree_min INTEGER DEFAULT 60,
            deadline TEXT,
            date_min TEXT,
            priorite TEXT DEFAULT 'normale',
            priorite_num INTEGER,
            preference TEXT DEFAULT 'aucune',
            secable INTEGER DEFAULT 1,
            duree_min_bloc INTEGER DEFAULT 30,
            date_fixe TEXT,
            heure_debut TEXT,
            heure_fin TEXT,
            statut TEXT DEFAULT 'a_faire',
            recurrence_id INTEGER,
            occurrence_jour TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (recurrence_id) REFERENCES planif_recurrences(id) ON DELETE CASCADE
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_planif_taches_user ON planif_taches(user_id, statut)')

    # Blocs de temps calcules par le moteur (le planning concret).
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS planif_blocs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tache_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            heure_debut TEXT NOT NULL,
            heure_fin TEXT NOT NULL,
            duree_min INTEGER NOT NULL,
            statut TEXT DEFAULT 'planifie',
            verrouille INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (tache_id) REFERENCES planif_taches(id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    ''')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_planif_blocs_user_date ON planif_blocs(user_id, date)')

    # ===== Table de suivi des migrations de schema =====
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS schema_migrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            version TEXT NOT NULL UNIQUE,
            nom TEXT NOT NULL,
            description TEXT,
            appliquee_le TEXT DEFAULT CURRENT_TIMESTAMP,
            appliquee_par TEXT,
            duree_ms INTEGER,
            statut TEXT DEFAULT 'ok'
        )
    ''')

    # --- Donnees initiales ---

    # Marquer toutes les migrations comme appliquees pour les nouvelles installations
    cursor.execute("SELECT COUNT(*) as nb FROM schema_migrations")
    if cursor.fetchone()[0] == 0 and neuve:
        for version, nom in ALL_MIGRATION_VERSIONS:
            cursor.execute(
                "INSERT INTO schema_migrations (version, nom, description, appliquee_par, duree_ms, statut) "
                "VALUES (?, ?, 'Inclus dans le schema initial', 'systeme', 0, 'ok')",
                (version, nom)
            )

    # Inserer les postes de depense par defaut (migration 0012) si la table est vide
    existing_postes = cursor.execute('SELECT COUNT(*) FROM postes_depense').fetchone()[0]
    if existing_postes == 0:
        for nom_poste, types in _POSTES_DEPENSE_DEFAUT:
            cursor.execute('INSERT INTO postes_depense (nom) VALUES (?)', (nom_poste,))
            poste_id = cursor.lastrowid
            for type_s in types:
                cursor.execute(
                    'INSERT OR IGNORE INTO postes_depense_secteur_types (poste_depense_id, type_secteur) VALUES (?, ?)',
                    (poste_id, type_s)
                )

    # Inserer les types de secteur par defaut (migration 0027) si la table est vide
    existing_types = cursor.execute('SELECT COUNT(*) FROM types_secteur').fetchone()[0]
    if existing_types == 0:
        types_defaut = [
            ('creche', 'Crèche', 1),
            ('accueil_loisirs', 'Accueil de loisirs', 2),
            ('famille', 'Secteur famille', 3),
            ('emploi_formation', 'Emploi/formation', 4),
            ('administratif', 'Administratif', 5),
            ('entretien', 'Entretien', 6),
        ]
        for code, libelle, ordre in types_defaut:
            cursor.execute(
                'INSERT OR IGNORE INTO types_secteur (code, libelle, ordre) VALUES (?, ?, ?)',
                (code, libelle, ordre)
            )

    # Inserer les tranches d'age ALSH par defaut (migration 0028) si la table est vide
    existing_tranches = cursor.execute('SELECT COUNT(*) FROM alsh_tranches_age').fetchone()[0]
    if existing_tranches == 0:
        for libelle, ordre in [('3-5 ans', 1), ('6-11 ans', 2)]:
            cursor.execute(
                'INSERT OR IGNORE INTO alsh_tranches_age (libelle, ordre) VALUES (?, ?)',
                (libelle, ordre)
            )

    # Inserer les periodes ALSH par defaut (migration 0028) si la table est vide
    existing_periodes = cursor.execute('SELECT COUNT(*) FROM alsh_periodes').fetchone()[0]
    if existing_periodes == 0:
        periodes_defaut = [
            ('Mercredis', 'mercredi', 1),
            ("Vacances d'hiver", 'vacances', 2),
            ('Vacances de printemps', 'vacances', 3),
            ("Vacances d'été", 'vacances', 4),
            ('Vacances de Toussaint', 'vacances', 5),
            ('Vacances de Noël', 'vacances', 6),
        ]
        for nom, type_p, ordre in periodes_defaut:
            cursor.execute(
                'INSERT OR IGNORE INTO alsh_periodes (nom, type, ordre) VALUES (?, ?, ?)',
                (nom, type_p, ordre)
            )

    # --- Migrations incrementales pour bases existantes ---
    # Ces blocs ne s'executent que si les colonnes manquent (anciennes installations).

    # Migration : ajouter solde_initial si n'existe pas
    try:
        cursor.execute("SELECT solde_initial FROM users LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE users ADD COLUMN solde_initial REAL DEFAULT 0")

    # Migration : ajouter colonnes conges si n'existent pas
    for col, col_type in [('cp_acquis', 'REAL DEFAULT 0'), ('cp_a_prendre', 'REAL DEFAULT 0'),
                          ('cp_pris', 'REAL DEFAULT 0'), ('cc_solde', 'REAL DEFAULT 0'),
                          ('date_entree', 'TEXT')]:
        try:
            cursor.execute(f"SELECT {col} FROM users LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col} {col_type}")

    # Migration : ajouter date_debut_validite si n'existe pas
    try:
        cursor.execute("SELECT date_debut_validite FROM planning_theorique LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE planning_theorique ADD COLUMN date_debut_validite TEXT NOT NULL DEFAULT '2000-01-01'")

    # Migration : ajouter type_alternance si n'existe pas
    try:
        cursor.execute("SELECT type_alternance FROM planning_theorique LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE planning_theorique ADD COLUMN type_alternance TEXT DEFAULT 'fixe'")

    # Migration : ajouter pesee si n'existe pas
    try:
        cursor.execute("SELECT pesee FROM users LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE users ADD COLUMN pesee INTEGER")

    # Migration : ajouter competence si n'existe pas (simulateur de paie)
    try:
        cursor.execute("SELECT competence FROM users LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE users ADD COLUMN competence INTEGER")

    # Migration : ajouter maintien si n'existe pas (maintien de salaire)
    try:
        cursor.execute("SELECT maintien FROM users LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE users ADD COLUMN maintien REAL DEFAULT 0")

    # Migration : ajouter email si n'existe pas
    try:
        cursor.execute("SELECT email FROM users LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE users ADD COLUMN email TEXT")

    # Migration : ajouter email_notifications_enabled si n'existe pas
    try:
        cursor.execute("SELECT email_notifications_enabled FROM users LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE users ADD COLUMN email_notifications_enabled INTEGER DEFAULT 0")

    # Migration : ajouter force_password_change si n'existe pas
    try:
        cursor.execute("SELECT force_password_change FROM users LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE users ADD COLUMN force_password_change INTEGER DEFAULT 0")

    # Migration : ajouter type_secteur si n'existe pas
    try:
        cursor.execute("SELECT type_secteur FROM secteurs LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE secteurs ADD COLUMN type_secteur TEXT DEFAULT NULL")

    # Migration 0053 : synonymes de secteurs (barre de recherche intelligente)
    try:
        cursor.execute("SELECT synonymes FROM secteurs LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE secteurs ADD COLUMN synonymes TEXT")

    # Migration 0055 : 3e creneau optionnel « soir » (personnel d'entretien en
    # periode de vacances). Colonnes nullables : les plannings/saisies existants
    # restent inchanges (soir vide = 0 heure).
    for col in ('heure_debut_soir', 'heure_fin_soir'):
        try:
            cursor.execute(f"SELECT {col} FROM heures_reelles LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute(f"ALTER TABLE heures_reelles ADD COLUMN {col} TEXT")
    for _jour in ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi'):
        for _suffixe in ('soir_debut', 'soir_fin'):
            col = f"{_jour}_{_suffixe}"
            try:
                cursor.execute(f"SELECT {col} FROM planning_theorique LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute(f"ALTER TABLE planning_theorique ADD COLUMN {col} TEXT")

    # Migration 0058 : profil du valideur « direction » (directeur ou comptable)
    # pour afficher le bon libellé à côté du nom. NULL sur l'existant.
    for _table in ('demandes_conges', 'demandes_recup'):
        try:
            cursor.execute(f"SELECT profil_validation_direction FROM {_table} LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute(f"ALTER TABLE {_table} ADD COLUMN profil_validation_direction TEXT")

    # Migration 0059 : pause méridienne rémunérée (salarié resté à disposition,
    # ex. accueil de loisirs) comptée dans les heures travaillées.
    try:
        cursor.execute("SELECT pause_remuneree FROM heures_reelles LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE heures_reelles ADD COLUMN pause_remuneree INTEGER DEFAULT 0")

    # Migration 0060 : priorité numérique relative du planificateur (par
    # comparaisons). NULL sur l'existant : le moteur retombe sur le texte.
    for _table in ('planif_taches', 'planif_recurrences'):
        try:
            cursor.execute(f"SELECT priorite_num FROM {_table} LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute(f"ALTER TABLE {_table} ADD COLUMN priorite_num INTEGER")

    # Migration : ajouter temps_hebdo si n'existe pas dans contrats
    try:
        cursor.execute("SELECT temps_hebdo FROM contrats LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE contrats ADD COLUMN temps_hebdo REAL")

    # Migration 0035 : colonnes de recuperation partielle si elles n'existent pas
    # (fallback indispensable : sur une base ancienne ayant deja demandes_recup
    # mais un schema_migrations vide, 0035 est marquee appliquee sans etre executee)
    try:
        cursor.execute("SELECT type_demande FROM demandes_recup LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE demandes_recup ADD COLUMN type_demande TEXT DEFAULT 'journee'")
    try:
        cursor.execute("SELECT heure_debut FROM demandes_recup LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE demandes_recup ADD COLUMN heure_debut TEXT")
    try:
        cursor.execute("SELECT heure_fin FROM demandes_recup LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE demandes_recup ADD COLUMN heure_fin TEXT")

    # Migration 0036 : colonnes d'horaires forfait jour si elles n'existent pas
    # (suivi facultatif des heures matin / apres-midi par la direction)
    for col in ('matin_debut', 'matin_fin', 'aprem_debut', 'aprem_fin'):
        try:
            cursor.execute(f"SELECT {col} FROM presence_forfait_jour LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute(f"ALTER TABLE presence_forfait_jour ADD COLUMN {col} TEXT")

    # Migration 0052 : colonne type_id sur subventions si elle n'existe pas.
    # Fallback indispensable : la table subventions_types (et ses types par
    # defaut) est creee au demarrage par init_db, mais la colonne type_id d'une
    # base preexistante n'est ajoutee que par la migration 0052. Sans ce
    # fallback, la page afficherait les types tout en faisant echouer la
    # creation d'une subvention tant que la migration n'est pas appliquee.
    try:
        cursor.execute("SELECT type_id FROM subventions LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE subventions ADD COLUMN type_id INTEGER REFERENCES subventions_types(id)")

    # Migration 0038 : corriger les colonnes numeriques creees en TEXT dans
    # variables_paie / variables_paie_defauts (cases mutuelle toutes cochees).
    # Fallback indispensable : les bases creees par d'anciennes versions
    # d'init_db ont le schema TEXT alors que 0004 y est marquee appliquee.
    _corriger_types_variables_paie(cursor)

    # Migration 0057 : heures supp payees deduites du compteur de recup.
    # Nullable : NULL sur les lignes existantes = aucune deduction retroactive.
    # Place APRES _corriger_types_variables_paie : la reconstruction eventuelle
    # de la table (affinite TEXT) ne connait pas cette colonne, on la (re)cree
    # donc systematiquement ensuite.
    try:
        cursor.execute("SELECT hs_deduites_compteur FROM variables_paie LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE variables_paie ADD COLUMN hs_deduites_compteur INTEGER")

    # Migration 0061 : type de benevolat et date de fin sur les fiches
    # benevoles. Les tables du suivi des heures, elles, sont creees plus haut
    # par CREATE TABLE IF NOT EXISTS : seules les colonnes ont besoin d'un
    # rattrapage sur une base preexistante.
    for colonne in ('type_benevolat', 'date_fin'):
        try:
            cursor.execute(f"SELECT {colonne} FROM benevoles LIMIT 1")
        except sqlite3.OperationalError:
            cursor.execute(f"ALTER TABLE benevoles ADD COLUMN {colonne} TEXT")

    # Migration 0062 : charte du benevolat signee (0/1).
    try:
        cursor.execute("SELECT charte_signee FROM benevoles LIMIT 1")
    except sqlite3.OperationalError:
        cursor.execute("ALTER TABLE benevoles ADD COLUMN charte_signee INTEGER DEFAULT 0")

    from schema_benevoles import ajouter_colonnes_repertoire
    ajouter_colonnes_repertoire(conn)

    # Même schéma de sessions que la migration 0066.
    from sessions_securite import creer_schema as creer_schema_sessions
    creer_schema_sessions(conn)

    # Même schéma et même reprise que la migration 0065.
    from fiches_versions import creer_schema
    creer_schema(conn)
    from fiches_circuit import creer_schema as creer_schema_circuit
    creer_schema_circuit(conn)
    from absences_coherence import creer_schema as creer_schema_absences
    from prepa_paie_donnees import creer_schema as creer_schema_paie
    creer_schema_absences(conn)
    from recuperations_annulation import creer_schema as creer_schema_annulations
    creer_schema_annulations(conn)
    creer_schema_paie(conn)
    from exports_comptables import creer_schema as creer_schema_exports
    creer_schema_exports(conn)

    from schema_resilience import creer_schema as creer_schema_resilience
    creer_schema_resilience(conn)
    from schema_propositions import creer_schema as creer_schema_propositions
    creer_schema_propositions(conn)
    from schema_identite_centre import creer_schema as creer_schema_identite_centre
    creer_schema_identite_centre(conn)
    from schema_cse_lectures import creer_schema as creer_schema_cse_lectures
    creer_schema_cse_lectures(conn)
    from schema_stagiaires import creer_schema as creer_schema_stagiaires
    creer_schema_stagiaires(conn)
    from schema_stagiaires_lectures import creer_schema as creer_schema_stagiaires_lectures
    creer_schema_stagiaires_lectures(conn)
    from schema_budget_initial import creer_schema as creer_schema_budget_initial
    creer_schema_budget_initial(conn)
    from schema_budget_suivi import creer_schema as creer_schema_budget_suivi
    creer_schema_budget_suivi(conn)
    from schema_sites_approvisionnement import creer_schema as creer_schema_sites_approvisionnement
    creer_schema_sites_approvisionnement(conn)
    from schema_messages_direction import creer_schema as creer_schema_messages_direction
    creer_schema_messages_direction(conn)
    from schema_solidarite import creer_schema as creer_schema_solidarite
    creer_schema_solidarite(conn)
    from schema_assistant import creer_schema as creer_schema_assistant
    creer_schema_assistant(conn)
    from schema_assistant_reception import creer_schema as creer_schema_reception
    creer_schema_reception(conn)
    from schema_assistant_actions import creer_schema as creer_schema_actions
    creer_schema_actions(conn)


def preparer_demarrage():
    """Ne pas auto-réparer silencieusement une base existante au redémarrage."""
    from contextlib import closing
    with closing(get_db()) as conn:
        vide = not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()
    if vide:
        init_db()
    from migration_manager import get_statut_complet
    if not get_statut_complet()['a_jour']:
        raise RuntimeError('Migrations en attente, en erreur ou inconnues de ce code. '
                           'Application arrêtée : voir docs/resilience.md.')
