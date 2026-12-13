"""Demandes individuelles et collectives, justificatifs et suivi OPCO."""
from schema_formations import creer_schema

NOM = 'Demandes et suivi des formations'
DESCRIPTION = 'Ajoute les formations, participants, pièces PDF et plafonds horaires annuels.'


def upgrade(conn):
    creer_schema(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour préserver les dossiers de formation.')
