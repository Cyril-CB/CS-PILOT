"""Retire les tables du module historique de saisie par poste de dépense."""

NOM = 'Retrait des enveloppes budgétaires manuelles'
DESCRIPTION = (
    'Supprime les anciennes enveloppes, leurs répartitions, dépenses saisies '
    'et postes de dépense. Le prévisionnel par compte et le suivi en direct '
    'utilisent leurs propres tables.'
)


def upgrade(conn):
    conn.execute('DROP TABLE IF EXISTS budget_reel_lignes')
    conn.execute('DROP TABLE IF EXISTS budget_lignes')
    conn.execute('DROP TABLE IF EXISTS postes_depense_secteur_types')
    conn.execute('DROP TABLE IF EXISTS postes_depense')
    conn.execute('DROP TABLE IF EXISTS budgets')


def downgrade(conn):
    raise RuntimeError('Restaurez une sauvegarde antérieure à la migration 0088.')
