"""Reprise des dossiers de formation déjà accordés."""
from schema_formations import ajouter_reprise

NOM = 'Reprise de dossiers de formation'
DESCRIPTION = 'Conserve l’auteur de la reprise et les deux choix de justificatifs à demander.'


def upgrade(conn):
    ajouter_reprise(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour préserver les choix de justificatifs.')
