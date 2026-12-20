"""Veille propre à l’installation, sans collecte avant activation."""


def creer_schema(conn):
    if 'commune' not in {r[1] for r in conn.execute('PRAGMA table_info(identite_centre)')}:
        conn.execute("ALTER TABLE identite_centre ADD COLUMN commune TEXT NOT NULL DEFAULT ''")
    conn.execute('''CREATE TABLE IF NOT EXISTS veille_etat (
        id INTEGER PRIMARY KEY CHECK(id=1), active INTEGER DEFAULT 0, ia INTEGER DEFAULT 0,
        demande INTEGER DEFAULT 0, jour TEXT, debut TEXT, fin TEXT, bilan TEXT)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS veille_sources (
        id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT NOT NULL, url TEXT UNIQUE NOT NULL,
        commune TEXT NOT NULL DEFAULT '', confiance INTEGER DEFAULT 0, bilan TEXT)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS veille_articles (
        id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT NOT NULL UNIQUE,
        source TEXT NOT NULL, titre TEXT NOT NULL, extrait TEXT NOT NULL,
        resume TEXT, empreinte TEXT, tentative_pdf TEXT, themes TEXT NOT NULL, commune TEXT NOT NULL, collecte TEXT NOT NULL)''')
    ajouter_retrait_article(conn)
    conn.execute('''CREATE TABLE IF NOT EXISTS veille_pdf (
        empreinte TEXT PRIMARY KEY, url TEXT UNIQUE NOT NULL, titre TEXT NOT NULL,
        source TEXT NOT NULL, importe TEXT NOT NULL, contenu BLOB NOT NULL)''')
    if conn.execute('INSERT OR IGNORE INTO veille_etat(id) VALUES (1)').rowcount:
        conn.executemany('INSERT INTO veille_sources(nom,url,confiance) VALUES (?,?,1)', [
            ('Fédération des centres sociaux', 'https://www.centres-sociaux.fr/feed/'),
            ('Jeunes.gouv.fr', 'https://www.jeunes.gouv.fr/'),
            ('Caf – Partenaires', 'https://www.caf.fr/partenaires'),
            ('Ministère des Solidarités', 'https://solidarites.gouv.fr/'),
            ('Fondation de France', 'https://www.fondationdefrance.org/fr/appels-a-projets'),
        ])


def ajouter_retrait_article(conn):
    if 'retire' not in {r[1] for r in conn.execute('PRAGMA table_info(veille_articles)')}:
        conn.execute("ALTER TABLE veille_articles ADD COLUMN retire INTEGER NOT NULL DEFAULT 0")
