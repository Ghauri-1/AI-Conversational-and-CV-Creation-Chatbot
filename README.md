# CV Builder - Flask AI App

A conversational AI web application for building CVs from chat. The app stores structured CV data per user and per conversation, renders a polished HTML preview, and exports a PDF via WeasyPrint.

---

## Features

- AI chat assistant for CV drafting and updates
- Conversation-scoped CV state (each chat can represent a different CV)
- Full CV sections: profile, experience, education, projects, activities, certifications, achievements, languages, references
- CV Preview and PDF Download with print-tuned styling
- Render quality modes for CV output: `fast` and `high`
- Dynamic download filename derived from the rendered CV name
- ATS Analyzer with CV input from file, text, or saved chat CV
- Authentication: email/password, Google OAuth, and optional HTTP Basic for API testing
- Swagger UI API docs at `/api/docs`

---

## Project Structure

```text
cv_builder_flask_app/
|- run.py
|- requirements.txt
|- BACKEND_SUMMARY.md
|
|- app/
|  |- __init__.py
|  |- config.py
|  |- extensions.py
|  |
|  |- models/
|  |  |- abstract.py
|  |  |- models.py
|  |
|  |- blueprints/
|  |  |- auth.py
|  |  |- chat.py
|  |  |- cv.py
|  |
|  |- agent/
|  |  |- runner.py
|  |  |- tools.py
|  |
|  |- services/
|     |- ats_service.py
|     |- cv_builder.py
|     |- cv_profile_rules.py
|
|- templates/
|  |- _app_base.html
|  |- _sidebar.html
|  |- ats_analyzer.html
|  |- chat.html
|  |- cv_template.html
|  |- dashboard.html
|  |- index.html
|  |- login.html
|  |- privacy_policy.html
|  |- register.html
|  |- terms_conditions.html
|  |- partials/
|     |- _sidebar_scripts.html
|     |- modals/
|        |- _cv_preview.html
|        |- _delete_chat.html
|        |- _profile_edit.html
|
|- static/
|  |- cv_template.css
|  |- ats_analyzer.css
|  |- auth.css
|  |- base.css
|  |- chat.css
|  |- dashboard.css
|  |- landing.css
|  |- modals.css
|  |- responsive.css
|  |- sidebar.css
|  |- style.css
|  |- swagger.json
|  |- js/
|     |- app.js
|
|- migrations/
|  |- alembic.ini
|  |- env.py
|  |- versions/
|
|- instance/
```

---

## Setup

### 1. Clone and create a virtual environment

```bash
git clone <repo-url>
cd cv_builder_flask_app
python -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

```bash
cp .env.example .env
```

Common variables:

- `SECRET_KEY`
- `SQLALCHEMY_DATABASE_URI`
- `NVIDIA_API_KEY`
- `NVIDIA_MODEL`
- `GOOGLE_CLIENT_ID` (optional)
- `GOOGLE_CLIENT_SECRET` (optional)

### 4. Apply migrations

```bash
flask db upgrade
```

### 5. Run the app

```bash
export FLASK_APP=run.py
export FLASK_ENV=development
export FLASK_DEBUG=1
flask run
```

Or:

```bash
python run.py
```

---

## Main Routes

### Public pages

- `GET /`
- `GET /privacy-policy`
- `GET /terms-and-conditions`
- `GET|POST /register`
- `GET|POST /login`
- `GET /login/google`
- `GET /auth/callbacks`

### Authenticated pages

- `GET /dashboard`
- `GET /dashboard/ats`
- `GET /dashboard/chat`
- `GET /dashboard/chat/<conv_id>`
- `GET /logout`

### ATS API

- `GET /dashboard/ats/saved-cvs`
- `POST /dashboard/ats/analyze`

### Profile API

- `POST /profile/update`

### Chat API

- `POST /dashboard/chat/new`
- `POST /dashboard/chat/send`
- `POST /dashboard/chat/send_stream` (SSE)
- `GET /dashboard/chat/status/<request_id>`
- `GET /dashboard/chat/history`
- `GET /dashboard/chat/<conv_id>/meta`
- `PATCH /dashboard/chat/<conv_id>/rename`
- `DELETE /dashboard/chat/<conv_id>/delete`
- `GET /dashboard/chat/has_cv`

### CV routes

- `GET /cv/preview`
  - Query params: `conv_id`, `perf`, optional `format=pdf`
- `GET /cv/download`
  - Query params: `conv_id`, `perf`

### Docs

- `GET /api/docs`

---

## Data Model Overview

### Core entities

- `Users`
- `Conversations`
- `Messages`

### CV section entities

- `CvProfile` (conversation-scoped or user-global personal profile)
- `Experience`
- `Education`
- `Projects`
- `ActivitiesAndInterests` (category-based)
- `Certifications`
- `Achievements`
- `Languages`
- `References`

All primary domain records are user-owned and most section tables also support optional `conv_id` for conversation-scoped CVs.

---

## CV Rendering Notes

- CV HTML template: `templates/cv_template.html`
- CV stylesheet: `static/cv_template.css`
- Preview endpoint returns HTML, while download endpoint renders PDF through WeasyPrint.
- WeasyPrint rendering uses template-base resolution and a relative CSS link (`../static/cv_template.css`) for parity between preview and PDF.
- Download filename is derived from the rendered CV name (`<title>` / `<h1>` fallback), sanitized, then suffixed with `_CV.pdf`.

---

## Authentication and Session Behavior

- Protected HTML pages redirect to login when unauthenticated.
- SPA/XHR/API requests receive JSON `401` (`{"error": "Login required"}`) so the frontend can handle session expiry gracefully.

---

## Tech Stack

- Flask (Blueprint + app factory)
- Flask-Login, Flask-Bcrypt, Authlib
- Flask-SQLAlchemy + Alembic migrations
- OpenAI SDK against NVIDIA-compatible API
- WeasyPrint for HTML-to-PDF
- pdfplumber and python-docx for ATS file parsing
- Flask-Swagger-UI for API docs
