"""Socle documentaire, projets privés et préférences de l'espace vivant."""


def creer_schema(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS bibliotheque_documents (
        id TEXT PRIMARY KEY,
        contenu TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1,
        auteur_id INTEGER REFERENCES users(id),
        actualise_le INTEGER NOT NULL
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS projets (
        id TEXT PRIMARY KEY,
        proprietaire_id INTEGER NOT NULL REFERENCES users(id),
        contenu TEXT NOT NULL,
        revision INTEGER NOT NULL DEFAULT 1,
        actualise_le INTEGER NOT NULL
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS projet_membres (
        projet_id TEXT NOT NULL REFERENCES projets(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        PRIMARY KEY(projet_id, user_id)
    )''')
    conn.execute('CREATE INDEX IF NOT EXISTS projet_membres_utilisateur ON projet_membres(user_id, projet_id)')
    conn.execute('''CREATE TABLE IF NOT EXISTS espace_preferences (
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        contenu TEXT NOT NULL,
        jour_equipe TEXT
    )''')
    conn.execute('''CREATE TABLE IF NOT EXISTS espace_visites (
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        jour TEXT NOT NULL,
        endpoint TEXT NOT NULL,
        nombre INTEGER NOT NULL DEFAULT 1,
        derniere INTEGER NOT NULL,
        PRIMARY KEY(user_id, jour, endpoint)
    )''')
