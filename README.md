# 🧠 Mental Health Score Predictor

Mental Health Score Predictor is an interactive student-wellness experience that estimates a mental health score from social-media habits, academic context, lifestyle routines, and reported stress level.

The project combines a polished static frontend with a FastAPI service that serves predictions from a persisted scikit-learn model.
<img width="2880" height="1564" alt="image" src="https://github.com/user-attachments/assets/7dcce4f1-73fe-4834-94de-295ab1281d5c" />
<img width="2880" height="1574" alt="image" src="https://github.com/user-attachments/assets/2b18f30d-b259-4a8f-be03-0389b6d6feac" />
<img width="2880" height="1482" alt="image" src="https://github.com/user-attachments/assets/225312ea-1d71-4ddd-a113-2eed99b75263" />
<img width="2880" height="1574" alt="image" src="https://github.com/user-attachments/assets/219d8f91-b227-4dac-9ee0-50ff4a72d1fd" />
<img width="2880" height="1572" alt="image" src="https://github.com/user-attachments/assets/026d8b8c-ba84-497a-bce2-48d4a0459af3" />
<img width="2880" height="1570" alt="image" src="https://github.com/user-attachments/assets/f8aa900e-2c8a-4aa2-9fbd-72098ab1992e" />
<img width="2880" height="1572" alt="image" src="https://github.com/user-attachments/assets/2ef674b4-5904-4e64-979b-a0167f6348f4" />

## ✨ Features

- Collects student profile, academic, social-media, lifestyle, and stress inputs.
- Validates input values in both the browser and the FastAPI request model.
- Predicts a mental health score on a `0–10` style display.
- Groups less common countries into an `Other` category for model input.
- Presents result bands as **strained**, **balanced**, or **strong**.
- Provides loading, validation-error, server-error, and retry states.
- Includes a responsive, swipeable multi-step calculator interface.
- Clearly labels results as informational and not a clinical assessment.
- Includes **Unfiltered**, a public-read community with private accounts for anonymous posts, comments, votes, saved posts, and cross-device activity.

## 🧰 Tech Stack

| Category | Technologies |
| --- | --- |
| Frontend | HTML, CSS, vanilla JavaScript |
| Backend | Python, FastAPI, Uvicorn, PyMongo |
| Validation | Pydantic |
| Data processing | pandas |
| Machine learning | scikit-learn `RandomForestRegressor` pipeline |
| Model persistence | joblib |
| Community storage | MongoDB Atlas, PyMongo |
| Authentication | Argon2 password hashing, HTTP-only sessions, CSRF protection |
| Dataset | `Student Social Media And Mental Health Impact.csv` |
| Training workflow | Jupyter Notebook (`ML_Project.ipynb`) |
| External UI assets | Google Fonts |

## 🏗️ Architecture

The static frontend sends prediction requests to FastAPI, which validates the payload, prepares the model features with pandas, applies the saved preprocessing and regression pipeline, and returns a rounded prediction. Unfiltered uses that same FastAPI app. MongoDB stores account hashes and sessions privately, while public posts and comments always serialize their authors as `Anonymous`.

```mermaid
flowchart LR
    U[Student] --> F[Static frontend<br/>index.html, style.css, script.js]
    F -->|POST /predict| A[FastAPI service<br/>main.py]
    A --> V[Pydantic validation]
    V --> P[Feature preparation<br/>pandas + country grouping]
    P --> M[Saved scikit-learn model<br/>Mental_Health_Model.pkl]
    M --> R[Predicted mental health score]
    R --> F
```

### Project Structure

```text
.
├── backend/
│   ├── main.py
│   ├── auth.py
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
│   ├── style.css
│   ├── auth.css
│   ├── unfiltered.css
│   ├── auth-client.js
│   ├── auth.js
│   ├── activity.js
│   ├── script.js
│   └── unfiltered.js
├── .gitignore
└── README.md
```

## 🚀 Getting Started

### Prerequisites

- Python 3
- A modern web browser
- `pip`

### 1. Clone the repository

```bash
git clone https://github.com/PREM-xd/Mental-Health-Score-Predictor.git
cd Mental-Health-Score-Predictor
```

### 2. Create and activate a virtual environment

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 3. Install Python dependencies

```bash
pip install -r backend/requirements.txt
```

### 4. Configure MongoDB and authentication

The predictor can run without MongoDB. Unfiltered requires MongoDB Atlas for accounts, sessions, posts, comments, votes, saved posts, and reports.

1. Copy the sample configuration:

   ```bash
   cp backend/.env.example backend/.env
   ```

2. Set `MONGODB_URI` locally to the Atlas connection string for the existing `MentalWell` database. Percent-encode special characters in the password as required by MongoDB. Never paste the URI into frontend code or commit it.
3. Generate `AUTH_CSRF_SECRET` with `python -c 'import secrets; print(secrets.token_urlsafe(48))'` and set it in `backend/.env`. Keep it private and stable across backend workers.
4. Generate `UNFILTERED_MODERATION_TOKEN` with `python -c 'import secrets; print(secrets.token_urlsafe(32))'`. Keep it private; it is for trusted moderation API use only.
5. For local HTTP development, use `AUTH_COOKIE_SECURE=false`. Set `AUTH_COOKIE_SECURE=true` when serving the API over HTTPS. Keep `CORS_ORIGINS` restricted to exact frontend origins.
6. In Atlas, allow network access from the machine or server running the backend and confirm the database user has read/write access. The API creates required collections and indexes when storage is reachable.

Never commit `backend/.env` or paste credentials into source code. The local `.env` file is ignored by Git. Visitors can read discussions without an account; posting, commenting, voting, saving, and managing activity require login. Public contributions always display as Anonymous, but are internally linked to the account that created them so activity can be managed across devices. Account email is never included in public responses. Existing posts/comments created before accounts were added remain public and anonymous; because they have no account owner, they cannot be assigned to a new account. Hosting infrastructure may retain technical logs, so complete anonymity is not promised.

The community is peer support, is not monitored continuously, and is not a substitute for professional care. For immediate danger, contact local emergency services; people in the U.S. and its territories can call or text 988, and others can find a local crisis line at [findahelpline.com](https://findahelpline.com/).

No email verification or password-reset service is configured. The current rate limiter is process-local; use shared rate limiting and monitoring before running multiple production workers.

### 5. Start the FastAPI backend

From the project root, start the backend with:

```bash
cd backend && uvicorn main:app --reload
```

The API will be available at `http://127.0.0.1:8000`.

- `GET /` — health-style welcome response
- `POST /predict` — validates student data and returns `predicted_mental_health_score`
- `/api/auth/register`, `/login`, `/logout`, `/me` — account and session actions
- `GET /api/unfiltered/posts` — public feed, searchable and sortable without login
- `/api/unfiltered/posts`, `/comments`, `/votes`, `/saved` — account-protected community actions
- `/api/unfiltered/activity` — authenticated account's posts, comments, votes, and saved posts
- `/api/unfiltered/reports` and `/moderation/*` — reporting and restricted moderation

### 6. Serve the frontend

In a second terminal, from the project root, serve the frontend with:

```bash
cd frontend && python3 -m http.server 5500
```

Open [http://127.0.0.1:5500](http://127.0.0.1:5500) for the predictor or [http://127.0.0.1:5500/unfiltered.html](http://127.0.0.1:5500/unfiltered.html) for Unfiltered. Registration/login are at [http://127.0.0.1:5500/auth.html](http://127.0.0.1:5500/auth.html), and authenticated activity is at [http://127.0.0.1:5500/activity.html](http://127.0.0.1:5500/activity.html). The frontend calls the API at `http://127.0.0.1:8000`.

To use a different API origin, define `window.MENTALWELL_API_BASE` before loading `auth-client.js`.

> **Note:** The prediction model and CSV file are already included in the repository; model training is documented in `backend/ML_Project.ipynb`.

Optional API tests (from the repository root):

```bash
pip install pytest httpx
python -m pytest backend/test_unfiltered.py -q
```


## 🔭 Future Improvements

- Add browser-driven end-to-end tests for registration, popup sign-in, and protected community actions.
- Configure the API origin through deployment-provided frontend settings or a same-origin reverse proxy.
- Add email verification and password reset after configuring a transactional email service.
- Replace process-local rate limits with a shared production rate limiter.
- Add a reproducible training script and model evaluation report.
- Add model versioning and a documented data/model refresh workflow.
- Improve accessibility with stronger keyboard navigation, semantic form feedback, and screen-reader testing.
- Add deployment configuration for serving the frontend and API together.

## ⚠️ Disclaimer

This project provides an informational machine-learning prediction based on submitted inputs. It is not a medical or clinical assessment.
