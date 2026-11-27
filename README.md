# AI CV Analyzer

> Analysez votre CV face à une offre d'emploi : compétences trouvées et manquantes, score de compatibilité, recommandations concrètes et questions d'entretien probables.

![CI](https://github.com/<github-user>/<repo>/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-14-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white)

**Démo :** [ai-cv-analyzer.vercel.app](https://<votre-app>.vercel.app) · **API :** [documentation OpenAPI](https://<votre-api>.onrender.com/docs)

<!-- Remplacer par une vraie capture : docs/screenshot.png -->
![Capture d'écran de l'application](https://placehold.co/1200x700/f4f4f5/71717a?text=Capture+d%27%C3%A9cran+%C3%A0+venir)

---

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Architecture](#architecture)
- [Le score hybride](#le-score-hybride)
- [L'analyse par LLM](#lanalyse-par-llm)
- [Stack technique](#stack-technique)
- [Installation locale](#installation-locale)
- [Tests et qualité](#tests-et-qualité)
- [Déploiement](#déploiement)
- [Choix techniques](#choix-techniques)
- [Limites connues](#limites-connues)
- [Pistes d'amélioration](#pistes-damélioration)

## Fonctionnalités

L'utilisateur dépose son CV (PDF ou DOCX) et colle le texte d'une offre. En une requête, il obtient :

| Résultat | Produit par |
|---|---|
| **Compétences trouvées** dans le CV parmi celles de l'offre | Extraction par taxonomie (spaCy) |
| **Compétences manquantes** exigées par l'offre | Extraction par taxonomie (spaCy) |
| **Score de compatibilité** de 0 à 100, avec le détail de ses trois composantes | Score hybride (taxonomie + embeddings) |
| **Couverture par catégorie** (langages, cloud, soft skills…) en graphique radar | Frontend |
| **Synthèse et points forts** du profil pour ce poste | Claude |
| **Recommandations** priorisées, section par section du CV | Claude |
| **8 questions d'entretien** (techniques, comportementales, sur les points faibles) avec conseils de réponse | Claude |

Autres points notables :

- **Dégradation gracieuse** : si l'API Anthropic est indisponible, le score et les compétences sont tout de même renvoyés, avec un message d'erreur explicite pour la partie LLM.
- **Confidentialité** : le CV est traité en mémoire et n'est jamais écrit sur disque.
- **Interface en français**, thème clair et sombre, indicateur d'état de l'API.

## Architecture

```mermaid
flowchart LR
    U([Utilisateur]) -->|CV + offre| FE

    subgraph Vercel
        FE["Frontend<br/>Next.js 14 · TypeScript<br/>Tailwind · shadcn/ui"]
    end

    FE -->|"POST /api/analyze<br/>(multipart)"| API

    subgraph Render["Render (conteneur Docker)"]
        API[FastAPI] --> P[Parsing<br/>pdfplumber · python-docx]
        P --> S[Extraction des compétences<br/>spaCy PhraseMatcher<br/>taxonomie de 364 compétences]
        S --> M[Score hybride<br/>sentence-transformers<br/>all-MiniLM-L6-v2]
        M --> L[Analyse qualitative<br/>Anthropic SDK]
    end

    L <-->|"sortie structurée<br/>(JSON → Pydantic)"| C[(API Claude)]
    API -->|"JSON : compétences, score,<br/>recommandations, questions"| FE
```

Le backend suit une architecture en couches : des routes FastAPI fines, des **services** indépendants (`document_parser`, `skill_extractor`, `matcher`, `llm_analyzer`) orchestrés par un `analysis_pipeline`, et des **schémas Pydantic v2** qui définissent le contrat de l'API. Les types TypeScript du frontend reflètent ces schémas.

Les modèles (spaCy, sentence-transformers) sont chargés **une seule fois au démarrage**. Les étapes gourmandes en CPU tournent dans un thread séparé pour ne pas bloquer la boucle d'événements.

## Le score hybride

Le score combine une mesure **lexicale exacte** et deux mesures **sémantiques** :

$$
\text{score} = 0{,}5 \times \text{couverture} + 0{,}3 \times \text{similarité globale} + 0{,}2 \times \text{similarité des sections}
$$

| Composante | Poids | Calcul | Ce qu'elle capte |
|---|---|---|---|
| **Couverture des compétences** | 50 % | Part des compétences de l'offre présentes dans le CV | Les exigences explicites (« Kubernetes », « PostgreSQL ») |
| **Similarité globale** | 30 % | Cosinus entre les embeddings du CV entier et de l'offre entière | La proximité de domaine et de vocabulaire, même sans mot-clé commun |
| **Similarité des sections** | 20 % | Cosinus entre la section *Expérience* du CV et la section *Missions* de l'offre | Si ce que le candidat **a fait** ressemble à ce qu'il **devra faire** |

Quelques détails de mise en œuvre :

- **Extraction des compétences** : une taxonomie de 364 compétences en 16 catégories, avec alias (« JS » → JavaScript, « k8s » → Kubernetes) et formes sensibles à la casse pour les noms ambigus (« Go », « R », « Swift »). La correspondance ignore la casse et les accents, et garde la plus longue occurrence (« React Native » n'est pas compté comme « React »).
- **Découpage en morceaux** : `all-MiniLM-L6-v2` tronque son entrée à 256 tokens. Les textes longs sont donc découpés en morceaux d'environ 120 mots, encodés séparément puis moyennés, pour que la fin d'un CV compte autant que le début.
- **Détection des sections** : par reconnaissance d'intitulés français et anglais (« Expérience professionnelle », « Vos missions », « Responsibilities »…). Si une section n'est pas trouvée, le document entier la remplace.
- **Redistribution des poids** : si l'offre ne contient aucune compétence connue, la couverture n'est pas définie et son poids est réparti entre les deux autres composantes.
- **Transparence** : l'API renvoie le détail de chaque composante et de son poids effectif, affiché dans l'interface.

### Évaluation

Un jeu de 5 paires CV/offre annotées (`backend/eval/`) vérifie que le score classe correctement les profils. Chaque bon match doit dépasser chaque profil moyen, qui doit lui-même dépasser chaque mauvais match. Ce contrôle tourne dans la CI.

```text
Case                            | Tier   | Score | Coverage | Semantic | Sections | Skills
--------------------------------+--------+-------+----------+----------+----------+-------
good_frontend_react             | good   |    88 |      100 |       77 |       76 |  19/19
good_backend_python             | good   |    86 |       90 |       89 |       71 |  26/29
medium_data_analyst_to_engineer | medium |    54 |       43 |       73 |       52 |   9/21
poor_embedded_vs_frontend       | poor   |    21 |        5 |       51 |       18 |   1/21
poor_marketing_vs_ml_engineer   | poor   |    16 |        9 |       36 |        2 |   2/22

Margin good > medium: +32 points
Margin medium > poor: +33 points
```

On voit l'intérêt de l'hybride sur `poor_embedded_vs_frontend`. La similarité sémantique reste à 51, puisqu'il s'agit de deux métiers du développement logiciel. La couverture (5) et la similarité des sections (18) révèlent pourtant que les compétences et les missions n'ont presque rien en commun.

## L'analyse par LLM

Claude reçoit le CV, l'offre **et les résultats du score**, puis renvoie une synthèse, des points forts, des recommandations et 8 questions d'entretien.

- **Sortie structurée** : la réponse est contrainte par un schéma JSON (*structured outputs*) puis validée par un modèle Pydantic. Le texte libre n'est jamais analysé. Certaines règles ne s'expriment pas dans le schéma, par exemple « exactement 8 questions, dont au moins une par catégorie ». Elles sont vérifiées côté serveur, avec une nouvelle tentative en cas d'échec.
- **Véracité** : le prompt système (`backend/app/prompts/analysis.md`) interdit d'inventer une expérience, un chiffre ou une compétence. Une donnée manquante est proposée comme emplacement à compléter, par exemple « [nombre d'utilisateurs] ».
- **Robustesse** : délai d'attente configurable, codes d'erreur stables (`llm_timeout`, `llm_unavailable`…) traduits en messages français dans l'interface.
- **Sécurité** : le CV et l'offre sont traités comme des données, jamais comme des instructions, pour limiter l'injection de prompt.

## Stack technique

| Couche | Technologies |
|---|---|
| **Backend** | Python 3.11, FastAPI, Pydantic v2, pydantic-settings, slowapi |
| **Parsing** | pdfplumber, python-docx |
| **NLP** | spaCy (tokenisation + `PhraseMatcher`), sentence-transformers (`all-MiniLM-L6-v2`), PyTorch CPU |
| **LLM** | Anthropic SDK (Claude), sorties structurées |
| **Frontend** | Next.js 14 (App Router), TypeScript strict, Tailwind CSS, shadcn/ui, Recharts, next-themes |
| **Qualité** | pytest, ruff, mypy `--strict`, ESLint, Prettier |
| **Infra** | Docker (multi-stage), docker-compose, GitHub Actions, Render, Vercel |

## Installation locale

### Prérequis

- Une clé API Anthropic ([console.anthropic.com](https://console.anthropic.com/)). Sans elle, l'application fonctionne mais sans la partie LLM.
- **Docker**, ou bien **Python 3.11** et **Node.js 20**

### Avec Docker (recommandé)

```bash
git clone https://github.com/<github-user>/<repo>.git
cd <repo>
cp backend/.env.example backend/.env      # puis renseigner ANTHROPIC_API_KEY
docker compose up --build
```

- Frontend : http://localhost:3000
- API et documentation interactive : http://localhost:8000/docs

### Sans Docker

**Backend**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate                 # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                      # puis renseigner ANTHROPIC_API_KEY
uvicorn app.main:app --reload --port 8000
```

Le modèle d'embeddings (environ 90 Mo) est téléchargé au premier démarrage.

**Frontend**

```bash
cd frontend
npm install
cp .env.example .env.local                # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev
```

### Variables d'environnement

| Variable | Service | Rôle | Défaut |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | backend | Authentification à l'API Anthropic | (aucun) |
| `CORS_ORIGINS` | backend | Origines autorisées, séparées par des virgules | `http://localhost:3000` |
| `ANALYZE_RATE_LIMIT` | backend | Limite de requêtes par IP sur `/api/analyze` | `10/minute` |
| `LOG_LEVEL` | backend | Niveau des logs JSON | `INFO` |
| `NEXT_PUBLIC_API_URL` | frontend | URL publique du backend (intégrée au build) | `http://localhost:8000` |

## Tests et qualité

```bash
cd backend
pytest                    # tests unitaires et d'API (Anthropic mocké, aucun appel réseau)
pytest --cov=app          # avec couverture
python -m eval.eval       # évaluation du score sur les paires annotées
ruff check . && ruff format --check .
mypy --strict app

cd ../frontend
npm run lint
npx tsc --noEmit
npm run build
```

La CI GitHub Actions (`.github/workflows/ci.yml`) lance ruff, pytest et l'évaluation du score côté backend, et le build Next.js (qui inclut ESLint et le contrôle de types) côté frontend.

## Déploiement

- **Backend → Render**, en service web Docker. Un blueprint `render.yaml` est fourni.
- **Frontend → Vercel**, avec `frontend` comme dossier racine.

Le guide pas à pas se trouve dans [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Choix techniques

**Une taxonomie plutôt qu'un modèle de NER.** Les modèles de NER génériques ne connaissent pas les compétences techniques. Une taxonomie avec alias est déterministe, explicable (on sait pourquoi une compétence est détectée), rapide et testable. Elle couvre aussi le français et l'anglais sans modèle supplémentaire.

**Un score hybride plutôt qu'un score entièrement LLM.** Un score produit par un LLM varie d'un appel à l'autre, coûte cher et ne s'explique pas. Le score hybride est reproductible, calculé localement en quelques centaines de millisecondes et décomposable. Le LLM intervient là où il apporte le plus : le conseil rédigé.

**`all-MiniLM-L6-v2`.** C'est un modèle compact (environ 90 Mo, 384 dimensions) qui tourne sur CPU. Il permet un hébergement sans GPU, avec une latence d'encodage faible.

**Le modèle intégré à l'image Docker.** Il est téléchargé pendant le build : le conteneur démarre sans accès réseau à Hugging Face, et chaque déploiement utilise exactement le même modèle.

**Le LLM alimenté par le score.** Claude reçoit les compétences trouvées et manquantes. Ses recommandations restent cohérentes avec le score affiché, tout en lui permettant de corriger les oublis de la taxonomie.

**Un typage strict de bout en bout.** `mypy --strict` côté Python et TypeScript `strict` côté frontend, avec des types d'API qui reflètent les schémas Pydantic. Une modification du contrat d'API casse le build plutôt que la production.

## Limites connues

- **Modèle d'embeddings entraîné surtout sur l'anglais.** `all-MiniLM-L6-v2` reste utilisable sur du français, mais ses similarités y sont moins fines. La part de 50 % accordée à la couverture des compétences compense en partie.
- **La taxonomie a un vocabulaire fermé.** Une compétence absente de la liste n'est ni trouvée ni signalée comme manquante. Claude peut la mentionner, mais elle ne pèse pas dans le score.
- **Les sections sont détectées par heuristique.** Un CV aux intitulés inhabituels ou mal extraits d'un PDF à plusieurs colonnes retombe sur le document entier.
- **Pas d'OCR.** Un CV scanné (PDF image) est refusé comme illisible.
- **Les poids sont fixés à la main.** Les poids 50/30/20 ont été choisis empiriquement et ne sont pas appris sur des données annotées. Le jeu d'évaluation (5 paires) vérifie l'ordre des scores, pas leur calibration.
- **Le rate limiting est stocké en mémoire.** Il est propre à chaque processus : il ne tient plus avec plusieurs instances. Derrière un proxy, il dépend aussi de l'en-tête `X-Forwarded-For`, qu'un client peut falsifier.
- **Le service est lent et gourmand en mémoire.** L'analyse par Claude prend plusieurs secondes. Le backend occupe environ 700 Mo de RAM, à cause de PyTorch : il ne tient pas sur les offres d'hébergement gratuites à 512 Mo.

## Pistes d'amélioration

- **Embeddings multilingues** (`paraphrase-multilingual-MiniLM-L12-v2`, `multilingual-e5-small`) pour mieux traiter les CV en français.
- **Calibrer les poids** sur un jeu plus large de paires annotées par des recruteurs, avec des métriques de classement (Spearman, NDCG).
- **Extraction hybride des compétences** : la taxonomie, plus une passe LLM pour proposer des compétences inconnues à ajouter au référentiel.
- **Pondérer les compétences** de l'offre (« indispensable » ou « un plus ») dans la couverture.
- **Alléger le backend** : exporter le modèle en ONNX (`onnxruntime`) pour se passer de PyTorch, ce qui diviserait l'image et la RAM par deux ou plus.
- **OCR** (Tesseract) pour les CV scannés.
- **Streaming de la progression** (SSE) : afficher le score dès qu'il est calculé, sans attendre la partie LLM.
- **Rate limiting partagé** via Redis, et cache des analyses identiques.
- **Export PDF** du rapport et historique des analyses (avec consentement explicite).
- **Tests end-to-end** du frontend (Playwright).
