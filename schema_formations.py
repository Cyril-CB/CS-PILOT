"""Schéma partagé entre installation neuve et migrations 0095 et 0099."""


def creer_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS formations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        demandeur_id INTEGER NOT NULL REFERENCES users(id),
        collective INTEGER NOT NULL CHECK(collective IN (0,1)),
        secteur_id INTEGER REFERENCES secteurs(id),
        intitule TEXT NOT NULL, organisme TEXT NOT NULL, objectifs TEXT NOT NULL,
        lieu TEXT NOT NULL, debut TEXT NOT NULL, fin TEXT NOT NULL CHECK(fin>=debut),
        centiemes INTEGER NOT NULL CHECK(centiemes>0),
        centimes INTEGER NOT NULL CHECK(centimes>=0),
        repas INTEGER NOT NULL CHECK(repas>=0), nuits INTEGER NOT NULL CHECK(nuits>=0),
        commentaire TEXT NOT NULL, email TEXT,
        decision TEXT NOT NULL DEFAULT 'demandee'
            CHECK(decision IN ('demandee','accord','ajournement','refus')),
        decision_le TEXT, decision_par INTEGER REFERENCES users(id),
        prise_en_charge_le TEXT, direction_informee INTEGER DEFAULT 0, remboursement_le TEXT,
        etat TEXT CHECK(etat IN ('en_cours','realisee','remboursee')),
        facture_compta INTEGER NOT NULL DEFAULT 0,
        revision INTEGER NOT NULL DEFAULT 0, cree_le TEXT DEFAULT CURRENT_TIMESTAMP
    )""")
    conn.execute('CREATE INDEX IF NOT EXISTS formations_dates ON formations(debut,fin)')
    # Le demandeur collectif peut organiser la session sans y participer.
    conn.execute("""CREATE TABLE IF NOT EXISTS formation_contacts (
        formation_id INTEGER NOT NULL REFERENCES formations(id),
        user_id INTEGER NOT NULL REFERENCES users(id),
        participant INTEGER NOT NULL CHECK(participant IN (0,1)),
        relance_le TEXT, rappel_fin TEXT, tentative_le TEXT,
        PRIMARY KEY(formation_id,user_id)
    )""")
    conn.execute('CREATE INDEX IF NOT EXISTS formation_salarie ON formation_contacts(user_id,formation_id)')
    conn.execute("""CREATE TABLE IF NOT EXISTS formation_pieces (
        id TEXT PRIMARY KEY, formation_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
        nature TEXT NOT NULL, nom TEXT NOT NULL, fichier_path TEXT NOT NULL UNIQUE,
        sha256 TEXT NOT NULL, taille INTEGER NOT NULL, ajoute_par INTEGER NOT NULL REFERENCES users(id),
        cree_le TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(formation_id,user_id) REFERENCES formation_contacts(formation_id,user_id)
    )""")
    conn.execute('CREATE INDEX IF NOT EXISTS formation_dossier ON formation_pieces(formation_id,user_id)')
    conn.execute("""CREATE TABLE IF NOT EXISTS formation_plafonds (
        annee INTEGER PRIMARY KEY, centimes INTEGER NOT NULL CHECK(centimes>0)
    )""")


def ajouter_reprise(conn):
    """Les demandes du circuit ordinaire conservent leurs deux lots obligatoires."""
    colonnes = {ligne[1] for ligne in conn.execute('PRAGMA table_info(formations)')}
    if 'reprise_par' not in colonnes:
        conn.execute('ALTER TABLE formations ADD COLUMN reprise_par INTEGER REFERENCES users(id)')
    if 'demander_inscription' not in colonnes:
        conn.execute("""ALTER TABLE formations ADD COLUMN demander_inscription
                        INTEGER NOT NULL DEFAULT 1 CHECK(demander_inscription IN (0,1))""")
    if 'demander_fin' not in colonnes:
        conn.execute("""ALTER TABLE formations ADD COLUMN demander_fin
                        INTEGER NOT NULL DEFAULT 1 CHECK(demander_fin IN (0,1))""")
