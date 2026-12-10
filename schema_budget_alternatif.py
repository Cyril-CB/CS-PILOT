"""Schéma du budget alternatif et évolution des tables budgétaires existantes."""
from schema_budget_initial import creer_schema_versions


TABLES_PREVISIONNELLES = {
    'budget_prev_saisies': 'annee, secteur_id, compte_num, valeur_temp, valeur_def, commentaire, updated_by, updated_at',
    'budget_parametres': 'annee, secteur_id, mois_arrete, annee_reference, reference_empreinte, updated_by, updated_at',
    'budget_modes_comptes': 'annee, secteur_id, compte_num, mode',
    'budget_ps_simulations': 'annee, secteur_id, compte_num, type_ps, donnees, total, updated_by, updated_at',
    'budget_paie_simulations': 'annee, secteur_id, compte_num, donnees, total, updated_by, updated_at',
    'budget_fiches_travail': 'annee, secteur_id, compte_num, donnees, total, updated_by, updated_at',
}
TABLES_CONSTRUCTION = {
    'budget_initial_hypotheses': 'annee, revision, donnees, updated_by, updated_at',
    'budget_initial_lignes': 'annee, id, donnees, lien_type, lien_id, updated_by, updated_at',
    'budget_initial_reports': 'annee, secteur_id, compte_num, montant, updated_by, updated_at',
}
TYPES_BUDGET = ('initial', 'actualise', 'alternatif')
TYPES_INITIAUX = ('initial', 'alternatif')
CONTRAINTE_TYPE = "CHECK(type_budget IN ('initial', 'actualise', 'alternatif'))"


def creer_schema(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS budget_alternatifs (
        annee INTEGER PRIMARY KEY CHECK(annee BETWEEN 1900 AND 2200)
    )''')
    creer_schema_versions(conn)


def migrer(conn):
    """Conserve les lignes et leurs clés en élargissant le périmètre des budgets."""
    for table in TABLES_PREVISIONNELLES:
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                           (table,)).fetchone()[0]
        if CONTRAINTE_TYPE in sql:
            continue
        ancienne_contrainte = "CHECK(type_budget IN ('initial', 'actualise'))"
        if ancienne_contrainte not in sql:
            raise RuntimeError(f'Contrainte de type inattendue pour {table}.')
        # Reprendre la définition de la version installée conserve ses autres
        # contraintes, ainsi que l'ordre et les valeurs de toutes ses colonnes.
        ancienne = f'{table}_avant_0094'
        sequence = conn.execute('SELECT seq FROM sqlite_sequence WHERE name=?', (table,)).fetchone()
        objets = conn.execute('SELECT sql FROM sqlite_master WHERE tbl_name=? AND type IN '
                             "('index', 'trigger') AND sql IS NOT NULL", (table,)).fetchall()
        conn.execute(f'ALTER TABLE {table} RENAME TO {ancienne}')
        conn.execute(sql.replace(ancienne_contrainte, CONTRAINTE_TYPE))
        conn.execute(f'INSERT INTO {table} SELECT * FROM {ancienne}')
        conn.execute(f'DROP TABLE {ancienne}')
        if sequence:
            conn.execute('DELETE FROM sqlite_sequence WHERE name=?', (table,))
            conn.execute('INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)', (table, sequence[0]))
        for objet in objets:
            conn.execute(objet[0])

    colonnes_hypotheses = {r[1] for r in conn.execute('PRAGMA table_info(budget_initial_hypotheses)')}
    if 'type_budget' in colonnes_hypotheses:
        creer_schema(conn)
        return
    for table in TABLES_CONSTRUCTION:
        conn.execute(f'ALTER TABLE {table} RENAME TO {table}_avant_0094')
    creer_schema(conn)
    for table, colonnes in TABLES_CONSTRUCTION.items():
        conn.execute(f'INSERT INTO {table} ({colonnes}) SELECT {colonnes} FROM {table}_avant_0094')
    for table in reversed(TABLES_CONSTRUCTION):
        conn.execute(f'DROP TABLE {table}_avant_0094')
