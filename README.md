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

## Déploiement

La première version garde les salles en mémoire et utilise le canal mémoire de Channels : un redémarrage efface les parties et plusieurs processus ne partagent pas leurs salles. Avant un déploiement public ou multi-instance, remplacer le stockage des salles par un stockage partagé avec expiration et configurer un channel layer Redis. Définir aussi `SECRET_KEY`, `DEBUG=False` et `ALLOWED_HOSTS` pour l'environnement de déploiement.
