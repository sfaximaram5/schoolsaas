# SchoolSaaS — Application SaaS de gestion scolaire avec module BI

Projet pratique *Cloud et Big Data* (ISG Sousse) — plateforme multi-école, multi-utilisateur,
déployable dans le cloud, avec 10 tableaux de bord décisionnels.

## Fonctionnalités

| Domaine | Détail |
|---|---|
| Multi-école (SaaS) | Chaque établissement est isolé (`school_id` sur toutes les tables, vérifié à chaque requête). Un super administrateur crée de nouvelles écoles. |
| Multi-utilisateur | 6 profils + super admin : administrateur, directeur, enseignant, comptable, parent, élève. Droits contrôlés côté serveur (403 sinon). |
| Gestion | Élèves, classes, enseignants, comptes ; emplois du temps modifiables (détection des conflits classe/enseignant/salle) ; notes et bulletin imprimable (rang, moyenne de classe, appréciations) ; absences/retards ; absences et remplacements d'enseignants ; paiements ; messagerie et réclamations. Modification et suppression des élèves, classes et factures ; changement de mot de passe. |
| Business Intelligence | 10 tableaux de bord : général, financier, pédagogique, absences, enseignants, emplois du temps/salles, inscriptions, communication, risques (Early Warning System), stratégique (prévisions, scénarios, recommandations). |
| Sécurité | Mots de passe hachés, protection CSRF, sessions signées, en-têtes de sécurité, isolation multi-tenant testée. |

## Architecture

- **Backend** : Python 3 · Flask · SQLAlchemy
- **Base de données** : SQLite par défaut ; PostgreSQL en production via `DATABASE_URL`
- **BI** : calculs dans `bi.py` (agrégations, taux, corrélation de Pearson, régression linéaire pour les prévisions, score de risque), affichage Chart.js
- **Données de démonstration** : générées automatiquement au premier démarrage (`seed.py`) — 2 écoles fictives, ~290 élèves, 4 années d'historique

## Lancer en local

```bash
python -m venv venv && source venv/bin/activate     # Windows : venv\Scripts\activate
pip install -r requirements.txt
python app.py                                       # http://localhost:5000
```

## Déployer dans le cloud (Render, offre gratuite)

1. Créer un dépôt GitHub et y pousser ce dossier (`git init && git add . && git commit -m "SchoolSaaS" && git push`).
2. Sur https://render.com : **New → Blueprint** (ou *Web Service*) → choisir le dépôt. Le fichier `render.yaml` configure tout.
3. Attendre la fin du déploiement : l'URL `https://schoolsaas-xxxx.onrender.com` est le lien à remettre.
4. Les données de démonstration se créent seules au premier accès (la première requête après une mise en veille peut prendre ~50 s sur l'offre gratuite).

> Sans base PostgreSQL, SQLite est recréé à chaque redémarrage du service : les données de démo sont alors régénérées à l'identique (comptes inchangés).
> Pour conserver les modifications, créer une base PostgreSQL (Render ou Neon, gratuit) et ajouter sa chaîne dans la variable d'environnement `DATABASE_URL`.

Alternatives : Railway, Fly.io, PythonAnywhere (`Procfile` fourni).

## Comptes de démonstration

Voir le fichier Word `Comptes_de_demonstration.docx` (identifiants temporaires, aucune donnée personnelle réelle).
Le compte `superadmin` permet de créer des écoles supplémentaires.

## Structure

```
app.py        routes, authentification, droits, CSRF
models.py     modèle de données (SQLAlchemy)
bi.py         module Business Intelligence (10 tableaux de bord)
seed.py       jeu de données de démonstration (2 écoles)
templates/    pages HTML (Jinja2)
```
