"""Bibliothèque, projets privés et accueil vivant (optionnel)."""
NOM = 'Espaces de travail : bibliothèque, projets et accueil vivant'
DESCRIPTION = 'Contenus chiffrés, participants explicites, préférences et fréquences personnelles sur 30 jours.'


def upgrade(conn):
    from schema_espaces import creer_schema
    creer_schema(conn)


def downgrade(conn):
    raise RuntimeError('Restaurez la sauvegarde préalable pour conserver les documents et les projets.')
