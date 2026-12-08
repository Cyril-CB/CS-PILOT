"""Régularisations datées du solde de récupération, sans heures travaillées fictives."""
from decimal import Decimal, InvalidOperation


def lire_centiemes(texte):
    """Lit un ajustement signé et non nul, en heures décimales."""
    try:
        valeur = Decimal(texte.strip().replace(',', '.'))
        if not valeur.is_finite() or not -9999 <= valeur <= 9999:
            raise ValueError
        centiemes = valeur * 100
        if not centiemes or centiemes != centiemes.to_integral_value():
            raise ValueError
    except (InvalidOperation, ValueError):
        raise ValueError("Saisissez un nombre d’heures non nul entre −9 999 et +9 999, avec deux décimales au maximum.") from None
    return int(centiemes)


def creer_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS heures_regularisations (
            id INTEGER PRIMARY KEY,
            operation_id TEXT NOT NULL UNIQUE,
            user_id INTEGER NOT NULL REFERENCES users(id),
            annee INTEGER NOT NULL,
            mois INTEGER NOT NULL CHECK (mois BETWEEN 1 AND 12),
            centiemes INTEGER NOT NULL CHECK (centiemes <> 0),
            commentaire TEXT NOT NULL,
            auteur_id INTEGER NOT NULL REFERENCES users(id),
            cree_le TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_heures_regularisations_periode
        ON heures_regularisations (user_id, annee, mois, id)
    """)
    for operation, lignes in (('insert', ('NEW',)), ('update', ('OLD', 'NEW')), ('delete', ('OLD',))):
        actions = ' '.join(
            f'INSERT OR IGNORE INTO fiches_a_recalculer VALUES ({ligne}.user_id);' for ligne in lignes
        )
        conn.execute(f"""
            CREATE TRIGGER IF NOT EXISTS fiche_source_heures_regularisations_{operation}
            AFTER {operation} ON heures_regularisations BEGIN {actions} END
        """)


def lire_regularisations(conn, user_id, annee=None, mois=None):
    """Retourne les écritures jusqu'au mois demandé, ou toutes sans période.

    Les migrations historiques recalculent des fiches avant la création
    de cette table ; une ancienne base n'a alors aucune régularisation.
    """
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='heures_regularisations'"
    ).fetchone() is None:
        return []
    if annee is None:
        return conn.execute(
            "SELECT centiemes FROM heures_regularisations WHERE user_id = ?", (user_id,)
        ).fetchall()
    return conn.execute("""
        SELECT id, annee, mois, centiemes, commentaire FROM heures_regularisations
        WHERE user_id = ? AND (annee, mois) <= (?, ?)
        ORDER BY annee, mois, id
    """, (user_id, annee, mois)).fetchall()
