"""Correction annuelle des soldes de congés de la direction."""
from schema_soldes_forfait import creer_schema

NOM = 'Correction des soldes de congés de la direction'
DESCRIPTION = 'Ajoute les bases corrigées par compte et année, sans toucher aux congés déjà saisis.'


def upgrade(conn):
    creer_schema(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour conserver les corrections de soldes.')
