# NOKI

Jeu de cartes web NOKI en français, construit avec Django et Django Channels. Les règles et l'IA sont exécutées côté serveur ; chaque joueur ne reçoit que sa propre main. L'interface s'adapte aux téléphones et aux ordinateurs.

## Lancer en local

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Ouvrir http://127.0.0.1:8000. SQLite est utilisé localement lorsque `DATABASE_URL` n'est pas défini. Pour configurer les variables locales, copiez `.env.example` vers `.env` ; n'inscrivez aucune valeur secrète dans Git.

## Comptes et amis

Créez un compte avec un pseudo et un mot de passe ; l'adresse e-mail est facultative. Django hache les mots de passe et applique ses validateurs. Après cinq échecs de connexion pour un pseudo et une adresse IP, une pause de 15 minutes est appliquée. La case « Rester connecté » prolonge la session jusqu'à 30 jours.

La partie contre l'IA reste accessible sans compte. Les salles en ligne et les fonctions d'amis nécessitent une connexion. Les amis voient le statut « en ligne », « en partie » ou « hors ligne » ; les demandes reçues sont signalées en direct.

## Parties directes et administration

Depuis la page des amis, sélectionnez un ou plusieurs amis en ligne pour leur envoyer une invitation directe, valable 60 secondes. Le premier ami qui accepte démarre une partie privée à deux joueurs sans saisir de code de salle. Les salles avec code restent disponibles.

Le premier superutilisateur créé avec `python manage.py createsuperuser` devient propriétaire du panneau `/gestion/`. Les administrateurs ajoutés par le propriétaire peuvent consulter les comptes, le journal et l’état des parties. L’observation d’une partie est en lecture seule, mais révèle les mains ; cette possibilité est également indiquée dans les conditions d’utilisation. Les rôles d’administration sont persistés en base.

## Déploiement sur Render

Le Blueprint `render.yaml` configure un service web Daphne et une base PostgreSQL, tous deux dans la région de Francfort. Le service web utilise une seule instance. Au build, Render installe les dépendances, collecte les fichiers statiques avec `collectstatic` et applique les migrations. `DATABASE_URL` est fourni par Render ; la clé `DJANGO_SECRET_KEY` est générée automatiquement. En production, `DJANGO_DEBUG` reste à `false`.

WhiteNoise sert les fichiers statiques depuis `STATIC_ROOT`. `RENDER_EXTERNAL_HOSTNAME` est ajouté à `ALLOWED_HOSTS` et à `CSRF_TRUSTED_ORIGINS`, et la configuration du proxy permet à Django de reconnaître HTTPS. Les WebSockets utilisent `wss://` lorsque le site est servi en HTTPS.

Les comptes, demandes d'ami et blocages sont conservés dans PostgreSQL. Les salles, la présence et le channel layer Channels restent en mémoire : un redémarrage efface les parties et plusieurs instances ne partagent pas leur état. SQLite n'est pas un stockage persistant sur Render ; le service reste limité à une instance jusqu'à l'ajout d'un stockage partagé.

## Vérification

```powershell
python manage.py check
python manage.py test
python manage.py collectstatic --noinput
```
