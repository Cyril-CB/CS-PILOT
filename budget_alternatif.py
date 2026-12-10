"""Copie de travail annuelle du budget initial."""
from schema_budget_alternatif import TABLES_CONSTRUCTION, TABLES_PREVISIONNELLES


def alternatif_existe(conn, annee):
    return conn.execute('SELECT 1 FROM budget_alternatifs WHERE annee=?', (annee,)).fetchone() is not None


def copier_alternatif(conn, annee):
    """Copie les données enregistrées sous le verrou d'écriture de l'appelant."""
    creation = conn.execute('''INSERT INTO budget_alternatifs (annee) VALUES (?)
        ON CONFLICT(annee) DO NOTHING''', (annee,))
    if creation.rowcount == 0:
        return False
    for table, colonnes in (TABLES_PREVISIONNELLES | TABLES_CONSTRUCTION).items():
        conn.execute(f'''INSERT INTO {table} (type_budget, {colonnes})
            SELECT 'alternatif', {colonnes} FROM {table}
            WHERE type_budget='initial' AND annee=?''', (annee,))
    return True
