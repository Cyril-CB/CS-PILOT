"""Schéma du radar et précisions territoriales de la fiche du centre."""


def creer_schema(conn):
    colonnes = {r[1] for r in conn.execute('PRAGMA table_info(identite_centre)')}
    for nom in ('departement', 'intercommunalite', 'quartiers'):
        if nom not in colonnes:
            conn.execute(f"ALTER TABLE identite_centre ADD COLUMN {nom} TEXT NOT NULL DEFAULT ''")
    conn.execute('''CREATE TABLE IF NOT EXISTS radar_sources (
        url TEXT PRIMARY KEY, source_id INTEGER NOT NULL)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS radar_appels (
        id INTEGER PRIMARY KEY AUTOINCREMENT, source_id INTEGER NOT NULL,
        cle TEXT NOT NULL, url TEXT NOT NULL, titre TEXT NOT NULL, extrait TEXT NOT NULL,
        ouverture TEXT, cloture TEXT, ferme INTEGER NOT NULL, cible INTEGER NOT NULL,
        verifie TEXT NOT NULL, modification TEXT NOT NULL, subvention_id INTEGER,
        UNIQUE(source_id, cle))''')
