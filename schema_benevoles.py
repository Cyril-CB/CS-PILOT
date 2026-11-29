"""Colonnes de suivi des bénévoles partagées par l'installation et la migration."""


def ajouter_colonnes_repertoire(conn):
    colonnes = {colonne[1] for colonne in conn.execute('PRAGMA table_info(benevoles)')}
    for nom in ('activite', 'disponibilites'):
        if nom not in colonnes:
            conn.execute(f'ALTER TABLE benevoles ADD COLUMN {nom} TEXT')
