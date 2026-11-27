# Déploiement

Le backend (FastAPI, conteneur Docker) est déployé sur **Render**, le frontend (Next.js) sur **Vercel**. Le navigateur appelle directement l'API Render. Il faut donc indiquer au frontend l'URL du backend, et au backend l'URL du frontend (CORS).

```mermaid
flowchart LR
    B([Navigateur]) -->|pages| V[Vercel<br/>Next.js]
    B -->|"fetch NEXT_PUBLIC_API_URL"| R[Render<br/>FastAPI · Docker]
    R --> A[(API Anthropic)]
```

**Ordre recommandé :** backend d'abord (pour obtenir son URL), puis frontend, puis mise à jour du CORS du backend avec l'URL Vercel.

Prérequis : le dépôt est poussé sur GitHub, et vous avez une clé API Anthropic.

---

## 1. Backend sur Render

### Choisir l'offre (RAM)

Mesuré dans le conteneur, le backend occupe environ **630 Mo au repos et 690 Mo après une analyse** (PyTorch CPU, modèle d'embeddings, spaCy).

| Offre Render | RAM | Verdict |
|---|---|---|
| Free | 512 Mo | Insuffisante : le service est arrêté pour manque de mémoire (OOM). |
| Starter | 512 Mo | Insuffisante, pour la même raison. |
| **Standard** | 2 Go | **Nécessaire**, avec de la marge. |

Le `render.yaml` utilise donc `standard`. Pour héberger le backend sur une offre à 512 Mo, il faudrait l'alléger, par exemple en exportant le modèle en ONNX pour se passer de PyTorch (voir les pistes d'amélioration du README).

### Option A : Blueprint (recommandé)

Le fichier [`render.yaml`](../render.yaml) à la racine décrit le service.

1. Sur [dashboard.render.com](https://dashboard.render.com) : **New → Blueprint**.
2. Sélectionnez le dépôt GitHub. Render détecte `render.yaml`.
3. Renseignez les variables marquées `sync: false` :
   - `ANTHROPIC_API_KEY` : votre clé API Anthropic ;
   - `CORS_ORIGINS` : laissez temporairement `http://localhost:3000`, vous mettrez l'URL Vercel à l'étape 3.
4. **Apply**. Le premier build prend plusieurs minutes, le temps d'installer PyTorch et de télécharger le modèle dans l'image.

### Option B : création manuelle

**New → Web Service**, puis :

| Champ | Valeur |
|---|---|
| Language / Runtime | `Docker` |
| Root Directory | `backend` |
| Dockerfile Path | `./Dockerfile` |
| Region | Frankfurt (au plus près des utilisateurs européens) |
| Instance type | Standard (voir ci-dessus) |
| Health Check Path | `/health` (dans *Advanced*) |

Variables d'environnement (*Environment*) :

| Variable | Valeur |
|---|---|
| `ANTHROPIC_API_KEY` | votre clé (secret) |
| `CORS_ORIGINS` | `https://<votre-app>.vercel.app` (voir étape 3) |
| `FORWARDED_ALLOW_IPS` | `*` |
| `ANALYZE_RATE_LIMIT` | `10/minute` (optionnel) |
| `LOG_LEVEL` | `INFO` (optionnel) |

Vous n'avez pas à définir `PORT` : Render le fournit et le conteneur l'utilise.

### Pourquoi `FORWARDED_ALLOW_IPS=*`

Render place un proxy devant le conteneur. Sans cette variable, uvicorn voit toutes les requêtes venir de l'IP du proxy, et la limite de 10 requêtes par minute devient **globale** au lieu d'être par utilisateur. Avec `*`, uvicorn utilise l'IP client de l'en-tête `X-Forwarded-For`. N'utilisez cette valeur que derrière un proxy de confiance.

### Vérifier

```bash
curl https://<votre-api>.onrender.com/health
# {"status":"ok","version":"0.1.0"}
```

La documentation interactive est disponible sur `https://<votre-api>.onrender.com/docs`.

---

## 2. Frontend sur Vercel

1. Sur [vercel.com/new](https://vercel.com/new) : importez le dépôt GitHub.
2. **Root Directory** : `frontend`. Vercel détecte Next.js automatiquement ; gardez les commandes de build par défaut.
3. **Environment Variables** :

   | Variable | Valeur | Environnements |
   |---|---|---|
   | `NEXT_PUBLIC_API_URL` | `https://<votre-api>.onrender.com` (sans `/` final) | Production, Preview |

4. **Deploy**.

> `NEXT_PUBLIC_API_URL` est **intégrée au moment du build**. Si vous la modifiez, relancez un déploiement (**Deployments → … → Redeploy**).

L'option `output: "standalone"` de `next.config.mjs` sert à l'image Docker. Elle n'a aucun effet gênant sur Vercel.

---

## 3. Relier les deux (CORS)

Sur Render, dans **Environment**, mettez à jour la variable :

```
CORS_ORIGINS=https://<votre-app>.vercel.app
```

Plusieurs origines se séparent par des virgules, par exemple pour ajouter un domaine personnalisé :

```
CORS_ORIGINS=https://<votre-app>.vercel.app,https://cv.mon-domaine.fr
```

Render redéploie le service. Ouvrez ensuite l'application Vercel : l'indicateur en haut de page doit afficher **« API connectée »**.

> Les **déploiements Preview** de Vercel ont des URL différentes à chaque branche (`<app>-git-<branche>-<compte>.vercel.app`). Ces URL ne sont pas autorisées par défaut. Ajoutez celles dont vous avez besoin à `CORS_ORIGINS`.

---

## Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| « API injoignable » dans l'interface, erreur CORS dans la console du navigateur | `CORS_ORIGINS` ne contient pas l'URL exacte du frontend | Vérifier le schéma (`https://`), l'absence de `/` final, puis redéployer |
| Le frontend appelle `localhost:8000` en production | `NEXT_PUBLIC_API_URL` absente au moment du build | La définir sur Vercel puis **Redeploy** |
| Le service Render redémarre en boucle, avec `Out of memory` dans les logs | Instance avec trop peu de RAM | Passer à l'offre Standard |
| Les recommandations et les questions sont absentes, avec le message « L'analyse IA n'est pas disponible sur ce serveur. » | `ANTHROPIC_API_KEY` absente ou invalide | Vérifier la variable sur Render |
| Erreur 429 rapidement, pour tous les utilisateurs | `FORWARDED_ALLOW_IPS` non défini | Ajouter `FORWARDED_ALLOW_IPS=*` |

---

## Tester l'image de production en local

```bash
docker compose up --build
# ou, backend seul, sur le port fourni comme le ferait Render :
docker build -t cv-api backend
docker run --rm -p 10000:10000 -e PORT=10000 --env-file backend/.env cv-api
```
