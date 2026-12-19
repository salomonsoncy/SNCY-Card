# SNCY Cards

Jeu de cartes web en français, construit avec Django et Django Channels. Les règles et l'IA sont exécutées côté serveur ; les messages WebSocket ne contiennent que la main du destinataire.

## Lancer en local

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Ouvrir http://127.0.0.1:8000. La salle de jeu en ligne fonctionne entre navigateurs connectés au même serveur.

## Vérification

```powershell
python manage.py check
python manage.py test cards.tests
```

## Comptes et amis

Créez un compte avec un pseudo et un mot de passe ; l'adresse e-mail est facultative. Les mots de passe sont hachés par l'authentification Django et validés par les validateurs configurés. Après cinq échecs de connexion pour un pseudo et une adresse IP, une pause de 15 minutes est appliquée. Les sessions peuvent rester ouvertes 30 jours sur le même appareil avec la case correspondante.

La partie contre l'IA reste accessible sans compte. Les salles en ligne, la liste d'amis et le statut de présence nécessitent une connexion. Une présence reste active tant qu'un WebSocket authentifié est ouvert ; les amis voient « en ligne », « en partie » ou « hors ligne ». Les demandes d'ami reçues sont signalées en direct.

## Base de données et déploiement Render

En local, SQLite est utilisé si `DATABASE_URL` n'est pas défini. Copiez `.env.example` vers `.env` et définissez une clé Django secrète pour la production. N'inscrivez aucune valeur secrète dans Git.

Le Blueprint `render.yaml` crée un PostgreSQL et un service web Render à une instance. `DATABASE_URL` est fourni directement par Render, les migrations Django et la collecte des fichiers statiques sont exécutées au build, puis Daphne sert HTTP et WebSockets. `DJANGO_SECRET_KEY` est générée par Render ; `RENDER_EXTERNAL_HOSTNAME` est autorisé automatiquement pour les hôtes et les origines CSRF. WhiteNoise sert les ressources statiques.

Les comptes, demandes d'ami et blocages sont conservés dans PostgreSQL. Les salles et la présence restent en mémoire avec un channel layer Channels en mémoire : un redémarrage efface les parties et plusieurs instances ne partagent pas leur état. Le service reste limité à une instance jusqu'à l'ajout d'un stockage partagé.
