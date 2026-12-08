"""Régularisations de solde d'heures rattachées à la fiche du mois."""
from regularisations_heures import creer_schema

NOM = 'Régularisations de solde d’heures'
DESCRIPTION = 'Ajoute des écritures de régularisation datées, sans modifier les saisies historiques.'


def upgrade(conn):
    creer_schema(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour conserver les régularisations enregistrées.')
