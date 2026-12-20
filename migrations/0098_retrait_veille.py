"""Mémoriser les retraits de publications entre les collectes."""
from schema_veille import ajouter_retrait_article

NOM = 'Retrait de publications de veille'
DESCRIPTION = 'Permet de retirer durablement une carte de la veille en conservant les PDF.'


def upgrade(conn):
    ajouter_retrait_article(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour préserver les retraits.')
