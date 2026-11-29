#!/bin/bash
set -e
echo "============================================================"
echo "   GESTION DU TEMPS DE TRAVAIL - DEMARRAGE"
echo "============================================================"
echo ""
echo "Verification de l'installation..."
echo ""

# Se placer dans le repertoire du script
cd "$(dirname "$0")"

# Verifier si Python est installe
if ! command -v python3 &> /dev/null; then
    echo "[ERREUR] Python3 n'est pas installe"
    echo ""
    echo "  Installer avec : sudo apt install python3 python3-pip python3-venv"
    echo ""
    exit 1
fi

echo "[OK] Python detecte ($(python3 --version))"
echo ""

# Creer un environnement virtuel si absent
if [ ! -d "venv" ]; then
    echo "[INFO] Creation de l'environnement virtuel..."
    python3 -m venv venv
fi

# Activer l'environnement virtuel
source venv/bin/activate

# Verifier les dependances
if ! python3 -c "import flask, waitress, requests, dotenv; from importlib.util import find_spec; raise SystemExit(find_spec('openpyxl') is None)" &> /dev/null; then
    echo "[INFO] Installation des dependances..."
    python3 -m pip install -r requirements.txt
    echo ""
fi

echo "[OK] Dependances installees"
echo ""

# app.py charge la configuration avec python-dotenv (DATA_DIR/.env).
# Ne jamais exécuter le contenu d'un fichier .env comme du code shell.

echo "============================================================"
echo "   LANCEMENT DE L'APPLICATION"
echo "============================================================"
echo ""
echo "Pour arreter l'application : Ctrl+C"
echo ""

exec python3 superviseur.py
