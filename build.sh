#!/usr/bin/env bash
# Exit on error
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate

# Popula dados iniciais de demonstração apenas no primeiro deploy (quando ainda não existem usuários)
if ! python manage.py shell -c "import sys; from django.contrib.auth import get_user_model; sys.exit(0 if get_user_model().objects.exists() else 1)"; then
    python manage.py popular_dados
fi
