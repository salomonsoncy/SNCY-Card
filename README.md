# SNCY Cards

Jeu de cartes web en français, construit avec Django et Django Channels. Les règles et l'IA sont exécutées côté serveur ; les messages WebSocket ne contiennent que la main du destinataire.

## Lancer en local

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py runserver
```

Ouvrir http://127.0.0.1:8000. La salle de jeu en ligne fonctionne entre navigateurs connectés au même serveur.

## Vérification

```powershell
python manage.py check
python manage.py test cards.tests
```

## Déploiement sur Render

Le dépôt contient un Blueprint Render (`render.yaml`). Pour tester ces changements avant leur intégration, créez le Blueprint depuis la branche `deploiement-render` ; une fois cette configuration intégrée, le service de production peut suivre `main`. Render installe les dépendances, collecte les fichiers statiques et démarre Daphne. Le service utilise une instance, le contrôle de santé `/` et une clé `DJANGO_SECRET_KEY` générée par Render. `RENDER_EXTERNAL_HOSTNAME` est ajouté automatiquement aux hôtes autorisés et aux origines CSRF HTTPS. WhiteNoise sert les fichiers collectés par Django. Les WebSockets utilisent `wss://` quand le site est servi en HTTPS derrière le proxy Render.

Pour le développement local, copiez `.env.example` vers `.env` et définissez les variables nécessaires. En production, `DJANGO_SECRET_KEY` est obligatoire et `DJANGO_DEBUG` doit rester à `false`.

Les salles et le channel layer Channels sont conservés en mémoire. Le service est volontairement limité à une instance : les redémarrages effacent les parties, et SQLite ainsi que ses données locales ne sont pas un stockage persistant sur Render. Une configuration multi-instance ou des parties persistantes nécessiteraient un stockage partagé (par exemple Redis), hors du périmètre actuel.
