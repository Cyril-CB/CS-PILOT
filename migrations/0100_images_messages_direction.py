"""Photos facultatives des messages de la direction."""
from schema_messages_direction import creer_schema_images

NOM = 'Images des messages de la direction'
DESCRIPTION = 'Conserve une image par message, y compris dans les archives.'


def upgrade(conn):
    creer_schema_images(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour préserver les images.')
