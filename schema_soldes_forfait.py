"""Schéma des soldes de congés corrigés pour les comptes au forfait jours."""


def creer_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS forfait_conges_corrections (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            annee INTEGER NOT NULL,
            base_cp REAL,
            base_cc REAL,
            PRIMARY KEY (user_id, annee),
            CHECK (base_cp IS NOT NULL OR base_cc IS NOT NULL)
        )
    """)
