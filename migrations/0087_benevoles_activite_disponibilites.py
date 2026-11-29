"""Champs facultatifs du répertoire des bénévoles."""
from schema_benevoles import ajouter_colonnes_repertoire


NOM = 'Activité et disponibilités des bénévoles'
DESCRIPTION = 'Ajoute les champs activité et disponibilités aux fiches des bénévoles.'


def upgrade(conn):
    ajouter_colonnes_repertoire(conn)


def downgrade(conn):
    # Conserver les champs saisis si le code est ramené à la version précédente.
    pass
