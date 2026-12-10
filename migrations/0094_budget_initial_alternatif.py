"""Permet une copie de travail de l'initial par exercice."""
from schema_budget_alternatif import migrer

NOM = 'Budget initial alternatif'
DESCRIPTION = 'Ajoute un périmètre alternatif aux saisies et à la construction du budget initial.'


def upgrade(conn):
    migrer(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour conserver les budgets alternatifs enregistrés.')
