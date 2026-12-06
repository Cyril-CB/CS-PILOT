"""Rattachements des subventions et justificatifs du suivi budgétaire."""
from schema_budget_suivi import creer_schema_sources


NOM = 'Raccordements et justificatifs du suivi budgétaire'
DESCRIPTION = 'Ajoute les liens des subventions et les PDF justificatifs du suivi annuel.'


def upgrade(conn):
    creer_schema_sources(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez une sauvegarde antérieure à la migration 0089.')
