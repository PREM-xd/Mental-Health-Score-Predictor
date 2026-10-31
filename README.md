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

## 🧰 Tech Stack

| Category | Technologies |
| --- | --- |
| Frontend | HTML, CSS, vanilla JavaScript |
| Backend | Python, FastAPI, Uvicorn |
| Validation | Pydantic |
| Data processing | pandas |
| Machine learning | scikit-learn `RandomForestRegressor` pipeline |
| Model persistence | joblib |
| Dataset | `Student Social Media And Mental Health Impact.csv` |
| Training workflow | Jupyter Notebook (`ML_Project.ipynb`) |
| External UI assets | Google Fonts |

## 🏗️ Architecture

The frontend is served as static files and sends a JSON payload to the local FastAPI service. The API validates the payload, prepares the model features with pandas, applies the saved preprocessing and regression pipeline, and returns a rounded prediction.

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
├── index.html
├── style.css
├── script.js
├── main.py
├── Mental_Health_Model.pkl
├── Student Social Media And Mental Health Impact.csv
├── ML_Project.ipynb
└── requirements.txt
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
pip install -r requirements.txt
```

### 4. Start the FastAPI backend

Run this command from the project root so the API can load `Mental_Health_Model.pkl`:

```bash
uvicorn main:app --reload
```

The API will be available at `http://127.0.0.1:8000`.

- `GET /` — health-style welcome response
- `POST /predict` — validates student data and returns `predicted_mental_health_score`

### 5. Serve the frontend

In a second terminal, from the same project root:

```bash
python3 -m http.server 5500
```

Open [http://127.0.0.1:5500](http://127.0.0.1:5500) in your browser. The frontend is configured to call the API at `http://127.0.0.1:8000`.

> **Note:** The API currently enables permissive CORS for local frontend access. The prediction model and CSV file are already included in the repository; model training is documented in `ML_Project.ipynb`.

## 🖼️ Preview

> Screenshot placeholder — add a product screenshot or short demo GIF here when one is available.

## 🔭 Future Improvements

- Add automated tests for API validation, prediction responses, and frontend interactions.
- Move the frontend API URL into environment-based configuration instead of a hard-coded local URL.
- Add a reproducible training script and model evaluation report.
- Add model versioning and a documented data/model refresh workflow.
- Improve accessibility with stronger keyboard navigation, semantic form feedback, and screen-reader testing.
- Add deployment configuration for serving the frontend and API together.

## ⚠️ Disclaimer

This project provides an informational machine-learning prediction based on submitted inputs. It is not a medical or clinical assessment.
=======
# Mental Health Score Predictor

A machine learning web application that predicts a student's **Mental Health Score** based on lifestyle, academic, social media, and behavioral factors.
<img width="2880" height="1564" alt="image" src="https://github.com/user-attachments/assets/8b12a4de-724d-4937-bcc2-552f8a3c81e4" />
<img width="2880" height="1574" alt="image" src="https://github.com/user-attachments/assets/be045da3-e6c3-4187-94df-d94e10439ce7" />
<img width="2880" height="1482" alt="image" src="https://github.com/user-attachments/assets/17412a97-6a83-4ccb-8bed-c7a3cfff679c" />
<img width="2880" height="1574" alt="image" src="https://github.com/user-attachments/assets/0ddc42f8-faa3-40e3-953c-74e5ca701bce" />
<img width="2880" height="1572" alt="image" src="https://github.com/user-attachments/assets/4059c5ad-b95a-46c6-b3be-df437f6b1682" />
<img width="2880" height="1570" alt="image" src="https://github.com/user-attachments/assets/9f45a1b4-64e8-4bac-9512-c15e1cbbad27" />
<img width="2880" height="1572" alt="image" src="https://github.com/user-attachments/assets/6e623482-f3de-4e52-85ac-b4d08738a711" />

## Features

- Mental Health Score prediction
- Data preprocessing with Scikit-learn pipelines
- Random Forest Regression
- FastAPI backend
- Pydantic input validation
- HTML, CSS & JavaScript frontend

## Tech Stack

- Python
- Pandas
- NumPy
- Scikit-learn
- FastAPI
- Pydantic
- HTML
- CSS
- JavaScript
- Joblib

## How to Run

### Backend

```bash
pip install -r requirements.txt
uvicorn main:app --reload
Frontend
Open index.html using VS Code Live Server.
Project Flow
User Input → FastAPI → Preprocessing → ML Model → Prediction
Disclaimer
This project is for educational purposes. The prediction is not a medical diagnosis or clinical assessment.
Author
Prem Sharma
>>>>>>> d898a83739cc6464f31916ab0304bc6f74411b24
