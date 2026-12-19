# CivicLens – AI-Powered Smart City Complaint & Resolution Analytics

CivicLens is an AI-powered civic complaint management and analytics platform designed to improve how citizens report public infrastructure problems and how authorities prioritize and resolve them.

The platform combines artificial intelligence, semantic duplicate detection, GPS-based location tracking, priority scoring, secure email OTP verification, and interactive analytics dashboards.

## 🚀 Key Features

- **AI-Based Image Analysis:** Identifies civic issues from uploaded photographs using CLIP.
- **Smart Priority Scoring:** Assigns complaint priority based on issue category and severity.
- **Semantic Duplicate Detection:** Identifies similar complaints using Sentence Transformers and cosine similarity.
- **GPS-Based Location Tracking:** Captures complaint locations for geographical analysis.
- **Secure Email OTP Verification:** Protects citizen complaint tracking using Gmail OTP authentication.
- **Citizen Complaint Portal:** Allows citizens to submit and track complaints.
- **Admin Dashboard:** Enables administrators to manage complaints, update statuses, and monitor departments.
- **Indian Civic Analytics:** Provides charts, KPIs, location insights, and complaint trends.

## 🛠️ Technology Stack

## 🏗️ System Architecture

```mermaid
flowchart TD
    A[Citizens] --> B[Citizen Portal - Streamlit]
    C[Administrators] --> D[Admin Dashboard]

    B --> E[Complaint Processing]
    E --> F[AI Image Analysis - CLIP]
    E --> G[Semantic Duplicate Detection]
    E --> H[Priority Scoring Engine]
    E --> I[GPS Location Capture]

    B --> J[Email OTP Verification]
    J --> K[Gmail SMTP]

    F --> L[(MySQL Database)]
    G --> L
    H --> L
    I --> L
    E --> L

    D --> L
    L --> M[Complaint Management]
    L --> N[Indian Civic Analytics]
    N --> O[Charts and Geographic Insights]
```

The architecture illustrates citizen reporting, AI-powered analysis, complaint prioritization, secure tracking, database storage, and administrative analytics.

| Component | Technology |
|---|---|
| Programming Language | Python |
| Frontend | Streamlit |
| Database | MySQL |
| AI Image Classification | CLIP |
| Semantic Duplicate Detection | Sentence Transformers |
| Machine Learning | Scikit-learn |
| Data Processing | Pandas |
| Database Connectivity | SQLAlchemy |
| Email Authentication | Gmail SMTP |

## 🧩 Core Modules

| Module | Description |
|---|---|
| Citizen Portal | Submit civic complaints with descriptions, images and GPS locations. |
| AI Image Analyzer | Classify civic issues using CLIP-based image analysis. |
| Priority Engine | Calculate complaint priority based on issue category and severity. |
| Duplicate Detection | Identify semantically similar complaints using Sentence Transformers. |
| Complaint Tracking | Track complaint progress using secure email OTP verification. |
| Admin Management | Manage complaints, departments, statuses and feedback. |
| Indian Civic Analytics | Visualize complaint trends, categories, priorities and geographical patterns. |

## ⭐ Key Highlights

- AI-assisted civic issue identification.
- Intelligent complaint prioritization.
- Semantic duplicate complaint detection.
- Secure email-based citizen verification.
- GPS-enabled complaint reporting.
- Data-driven civic administration.
- Interactive analytics dashboards.

## 📁 Project Structure

```text
CivicLens/
│
├── dashboard/
│   ├── admin_management.py
│   ├── ai_analyzer.py
│   ├── citizen_portal.py
│   ├── priority_engine.py
│   └── pages/
│       └── Indian_Civic_Analytics.py
│
├── data/
├── datasets/
├── src/
│   ├── clean_data.py
│   ├── download_data.py
│   └── load_to_mysql.py
│
├── semantic_duplicate_detector.py
├── .env.example
├── .gitignore
└── README.md
```

## ⚙️ Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/reddytharuni300-jpg/CivicLens.git
cd CivicLens
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it on Windows:

```powershell
.venv\Scripts\activate
```

### 3. Install dependencies

Install the required Python packages used by the project.

```bash
pip install streamlit pandas sqlalchemy pymysql python-dotenv scikit-learn sentence-transformers transformers torch pillow
```

Install any additional packages required by your project modules.

### 4. Configure environment variables

Create a `.env` file using `.env.example` as a template.

Configure your MySQL credentials, administrator credentials, and Gmail App Password.

**Never upload your actual `.env` file or credentials to GitHub.**

### 5. Configure MySQL

Create a MySQL database named:

```sql
CREATE DATABASE civiclens;
```

Run the application and allow its database initialization or migrations to create the required tables.

### 6. Run the application

```bash
python -m streamlit run dashboard/citizen_portal.py
```

## 🔐 Security Features

- Email-based OTP authentication.
- Five-minute OTP expiration.
- Maximum five verification attempts.
- Secure OTP hashing and comparison.
- Environment-based credential management.
- Git-based exclusion of sensitive configuration files.

## 🎯 Project Objective

CivicLens aims to bridge the gap between citizens and civic authorities through AI-assisted complaint classification, intelligent prioritization, duplicate identification, and data-driven decision-making.

## 👩‍💻 Author

Developed as an AI-powered smart city civic analytics project.

## 📜 License

No license has been specified yet.
