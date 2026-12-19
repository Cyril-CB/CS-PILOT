"""Veille et commune du centre."""
from schema_veille import creer_schema

NOM = 'Veille du centre'
DESCRIPTION = 'Ajoute la commune facultative, les sources, les publications et les PDF de veille.'


def upgrade(conn):
    creer_schema(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour préserver la veille du centre.')
