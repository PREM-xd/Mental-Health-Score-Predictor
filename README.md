# Mental Signal — Student Wellness Predictor

Mental Signal is an experimental student-wellness web app. Its guided assessment uses self-reported demographic, academic, social-media, lifestyle, and stress information to request a prediction from a saved machine-learning model.

The project also includes **Unfiltered**, an anonymous, peer-support discussion space. The frontend is static HTML, CSS, and JavaScript; a FastAPI backend serves predictions and community/account APIs.

> **Important:** A model score is informational only. It is not a diagnosis, clinical assessment, or substitute for professional care.

## Project Screenshots

### Homepage
<img width="1417" height="658" alt="Screenshot 2026-12-31 at 1 30 24 PM" src="https://github.com/user-attachments/assets/bf6e948c-3ee7-4a93-aaae-f5339e132d4e" />

### Assessment Page
<img width="1419" height="639" alt="Screenshot 2026-12-31 at 1 28 49 PM" src="https://github.com/user-attachments/assets/0a485d29-70e1-4bcf-a5da-b6cff2bfc4af" />

### Unfiltered Community
<img width="1418" height="659" alt="Screenshot 2026-12-31 at 1 29 14 PM" src="https://github.com/user-attachments/assets/2a57de4d-5542-4fba-8202-c162359109e8" />


### Student assessment

- Guided, multi-step assessment with browser-side input checks and clear loading, error, retry, and result states.
- Collects age, gender, country, academic level, social platform and purpose, daily usage/unlocks, study, activity, sleep, and reported stress.
- Sends validated input to a FastAPI endpoint backed by a persisted scikit-learn pipeline.
- Displays the predicted score on a 0–10 scale, with **strained**, **balanced**, and **strong** presentation bands.
- Groups countries not represented in the model's common-country list into `Other`.

### Unfiltered community

- Public feed that can be read without an account; search posts and sort by latest, popular, or most discussed.
- Private accounts allow members to post and comment anonymously, upvote or downvote, save posts, share post links, and manage their activity across devices.
- Posts and comments show `Anonymous`; account email is not included in public responses.
- Users can delete their own posts and comments and report posts or comments. Moderation endpoints are restricted by a server-side token.
- Includes safety and privacy notices. Public content and hosting logs mean complete anonymity is not promised.

## Technology

| Area | Technologies |
| --- | --- |
| Frontend | HTML, CSS, vanilla JavaScript |
| API | Python, FastAPI, Uvicorn, Pydantic |
| Persistence | MongoDB Atlas, PyMongo |
| Authentication | Argon2 password hashing, HTTP-only session cookies, CSRF protection |
| Prediction | pandas, scikit-learn `RandomForestRegressor` pipeline, joblib |
| Model data and training | CSV dataset and Jupyter notebook |

## Architecture

```mermaid
flowchart LR
    Browser[Static frontend]
    API[FastAPI application]
    Prediction[Prediction endpoint]
    Model[Persisted scikit-learn pipeline]
    Community[Account and Unfiltered APIs]
    Mongo[(MongoDB MentalWell database)]

    Browser -->|POST /predict| Prediction
    Prediction --> Model
    Model --> Prediction
    Prediction --> Browser
    Browser -->|Account and community requests| Community
    Community --> Mongo
```
Mental Signal uses a static frontend and a Python FastAPI backend. When someone completes the assessment, the frontend sends their answers to the /predict API. FastAPI validates the input, prepares the model features, and passes them to a previously trained scikit-learn pipeline saved in the project. The API returns the predicted score to the browser for display.

The same FastAPI application also provides account and Unfiltered community APIs. Those use MongoDB to store community and account-related data. Public posts appear anonymously, while private accounts let users manage their own posts, comments, votes, and saved posts. The prediction feature can run without MongoDB, but the account and community features need it.

The browser never connects directly to the model or database; FastAPI is the server-side layer that handles requests, validation, and data access. The score is informational and is not a clinical diagnosis.

The predictor can run without MongoDB. Community and account features need a configured MongoDB database. The API initializes the required collections and indexes when storage is reachable.

## Repository layout

```text
.
├── backend/
│   ├── auth.py
│   ├── main.py
│   ├── unfiltered.py
│   ├── Mental_Health_Model.pkl
│   ├── Student Social Media And Mental Health Impact.csv
│   ├── ML_Project.ipynb
│   ├── requirements.txt
│   ├── test_unfiltered.py
│   └── .env.example
├── frontend/
│   ├── index.html
│   ├── auth.html
│   ├── activity.html
│   ├── unfiltered.html
│   ├── script.js
│   ├── auth-client.js
│   ├── auth.js
│   ├── activity.js
│   ├── unfiltered.js
│   ├── navigation.js
│   ├── style.css
│   ├── auth.css
│   ├── unfiltered.css
│   └── hidden-pattern-hero.svg
├── .gitignore
└── README.md
```

## Run locally

### Prerequisites

- Python 3
- `pip`
- A modern browser
- MongoDB Atlas (only for account and Unfiltered features)

### 1. Clone the repository and create a virtual environment

```bash
git clone https://github.com/PREM-xd/Mental-Health-Score-Predictor.git
cd Mental-Health-Score-Predictor
python3 -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell, create and activate the environment with:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 2. Install backend dependencies

From the repository root:

```bash
pip install -r backend/requirements.txt
```

### 3. Configure community storage (optional)

The prediction endpoint does not require MongoDB. To enable registration, login, and Unfiltered:

1. Copy `backend/.env.example` to `backend/.env`.
2. Set `MONGODB_URI` to your MongoDB Atlas connection string. The application uses the `MentalWell` database. Ensure the database user has read/write access and the backend host is allowed by your Atlas network settings.
3. Generate and set a private `AUTH_CSRF_SECRET`, for example:

   ```bash
   python -c 'import secrets; print(secrets.token_urlsafe(48))'
   ```

4. Generate and set a private `UNFILTERED_MODERATION_TOKEN`:

   ```bash
   python -c 'import secrets; print(secrets.token_urlsafe(32))'
   ```

5. For local HTTP, keep `AUTH_COOKIE_SECURE=false`. Set it to `true` when serving the API over HTTPS. Restrict `CORS_ORIGINS` to the exact frontend origins you use.

Do not commit `backend/.env` or expose its values in frontend code. Keep the CSRF secret stable across backend workers. Moderation uses the token in the `X-Moderation-Token` header and is intended for trusted server-side use.

### 4. Start the API

In one terminal, from the repository root:

```bash
cd backend
uvicorn main:app --reload
```

The API is available at `http://127.0.0.1:8000`. Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

### 5. Serve the frontend

In another terminal, from the repository root:

```bash
cd frontend
python3 -m http.server 5500
```

Visit:

- Predictor: <http://127.0.0.1:5500/>
- Unfiltered: <http://127.0.0.1:5500/unfiltered.html>
- Login and registration: <http://127.0.0.1:5500/auth.html>
- Signed-in activity: <http://127.0.0.1:5500/activity.html>

The prediction page currently sends requests to `http://127.0.0.1:8000`. Account and community requests use the same host as the frontend on port `8000` by default; they can be pointed to another API origin by setting `window.MENTALWELL_API_BASE` before loading `auth-client.js`.

## API overview

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Basic API welcome response |
| `POST` | `/predict` | Validate assessment input and return `predicted_mental_health_score` |
| `GET` | `/api/auth/csrf` | Issue a CSRF token |
| `POST` | `/api/auth/register` | Create an account and session |
| `POST` | `/api/auth/login` | Sign in |
| `POST` | `/api/auth/logout` | End the current session |
| `GET` | `/api/auth/me` | Check authentication state |
| `GET` | `/api/unfiltered/posts` | Public feed; supports search and sorting |
| `GET` | `/api/unfiltered/posts/{post_id}` | Retrieve a visible post |
| `POST` | `/api/unfiltered/posts` | Create a post (login required) |
| `POST` | `/api/unfiltered/posts/{post_id}/comments` | Add a comment (login required) |
| `PUT` / `DELETE` | `/api/unfiltered/posts/{post_id}/votes/{vote_type}` | Add or remove a vote (login required) |
| `PUT` / `DELETE` | `/api/unfiltered/posts/{post_id}/saved` | Save or unsave a post (login required) |
| `GET` | `/api/unfiltered/activity` | View your posts, comments, votes, and saved posts |
| `POST` | `/api/unfiltered/reports` | Report a post or comment |
| `GET`, `PATCH` | `/api/unfiltered/moderation/*` | Restricted moderation actions |

All state-changing account and community requests require CSRF protection. Community write actions and account activity require login; reading visible posts does not.

## Tests

The community API tests use pytest and httpx. Install the test dependencies if needed, then run from the repository root:

```bash
pip install pytest httpx
python -m pytest backend/test_unfiltered.py -q
```

The included model, source dataset, and model-training notebook are in `backend/`; model training is documented in `backend/ML_Project.ipynb`.

## Privacy, safety, and limitations

- Contributions display publicly as `Anonymous`, but are associated with a private account so the user can manage them. Account email is not returned with public posts or comments.
- Public content can be read without logging in. Avoid sharing names or other identifying details. Hosting infrastructure may retain technical logs.
- Account email verification and password reset are not configured.
- Rate limiting is process-local; a multi-worker production deployment should use shared rate limiting and appropriate monitoring.
- Unfiltered is a peer-support space, is not continuously monitored, and is not a substitute for professional care. If there is immediate danger, contact local emergency services. In the U.S. and its territories, call or text [988](https://988lifeline.org/); elsewhere, find a local crisis line at [findahelpline.com](https://findahelpline.com/).
- Mental Signal's predicted score is based on submitted inputs and the included model. It must not be used to diagnose or make clinical decisions.
