"""Radar des financements et périmètre territorial de la veille."""
from schema_radar import creer_schema

NOM = 'Radar des financements'
DESCRIPTION = 'Ajoute les territoires, les sources locales et les appels suivis par le centre.'


def upgrade(conn):
    creer_schema(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour conserver les liens avec les dossiers.')
