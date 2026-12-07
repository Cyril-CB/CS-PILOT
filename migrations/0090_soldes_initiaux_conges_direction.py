"""Soldes d'ouverture de congés pour la direction au forfait jours."""

NOM = 'Soldes initiaux de congés de la direction'
DESCRIPTION = 'Conserve les soldes de départ de CP et CC pour une année civile, sans modifier les comptes existants.'


def upgrade(conn):
    colonnes = {ligne[1] for ligne in conn.execute('PRAGMA table_info(users)')}
    if 'forfait_conges_annee' not in colonnes:
        conn.execute('ALTER TABLE users ADD COLUMN forfait_conges_annee INTEGER')
    if 'forfait_cp_initial' not in colonnes:
        conn.execute('ALTER TABLE users ADD COLUMN forfait_cp_initial REAL')
    if 'forfait_cc_initial' not in colonnes:
        conn.execute('ALTER TABLE users ADD COLUMN forfait_cc_initial REAL')


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour conserver les soldes saisis.')
