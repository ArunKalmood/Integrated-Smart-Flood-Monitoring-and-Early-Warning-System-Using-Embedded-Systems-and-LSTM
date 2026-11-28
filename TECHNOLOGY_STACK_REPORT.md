# 🌊 Smart Flood Monitoring & Early Warning System
## Comprehensive Technology Stack & Architecture Report

> **Document Type:** System Architecture & Technology Audit  
> **Project:** Smart Flood Monitoring & Early Warning System  
> **Status:** Production / Active  
> **Date:** November 28, 2026  

---

## 📋 Table of Contents
1. [Executive Summary](#1-executive-summary)
2. [End-to-End System Architecture](#2-end-to-end-system-architecture)
3. [Frontend Architecture & Libraries](#3-frontend-architecture--libraries)
4. [Backend Architecture & Frameworks](#4-backend-architecture--frameworks)
5. [Artificial Intelligence & Machine Learning](#5-artificial-intelligence--machine-learning)
6. [IoT, Hardware & Sensor Integration](#6-iot-hardware--sensor-integration)
7. [Emergency Telecommunications & External APIs](#7-emergency-telecommunications--external-apis)
8. [Database, Storage & Data Models](#8-database-storage--data-models)
9. [Security, Authentication & RBAC](#9-security-authentication--rbac)
10. [Testing, Tooling & DevOps](#10-testing-tooling--devops)

---

## 1. Executive Summary

The **Smart Flood Monitoring & Early Warning System** is an intelligent, multi-tiered disaster response and hydrological tracking platform. It integrates embedded IoT hardware (Arduino/ESP32), deep learning predictive models (LSTM neural networks), generative AI conversational agents (Google Gemini), high-throughput asynchronous web services (FastAPI), modern responsive web visualization (React 18 & Leaflet), and multi-channel telecommunications (SMS, Email, Push).

---

## 2. End-to-End System Architecture

```
+-----------------------------------------------------------------------------------+
|                              IoT & EMBEDDED LAYER                                 |
|   Ultrasonic Depth Sensors  |  Rain Gauges  |  Microcontrollers (Arduino/ESP32)   |
+-----------------------------------------------------------------------------------+
          | (USB / Serial)                                  | (USB / Web Serial)
          v                                                 v
+-----------------------+                         +---------------------------------+
| Python Serial Bridge  |                         | Web Serial API (Direct Browser) |
| (pyserial 3.5 Daemon) |                         +---------------------------------+
+-----------------------+                                          |
          | (HTTP POST /api/sensors/data)                          |
          v                                                        |
+-------------------------------------------------------------+    |
|                  FASTAPI BACKEND SERVICE                    |<---+ (REST API + JWT)
|   - Uvicorn ASGI Server                                     |
|   - Token-bucket Rate Limiter (SlowAPI)                     |
|   - Role-Based Access Control (RBAC)                        |
|   - Hydrological Buffer Engine (60-min Dam Window)          |
+-------------------------------------------------------------+
    |                 |                      |                  |
    v                 v                      v                  v
+-----------+  +---------------+  +------------------+  +-------------------+
| Database  |  | Deep Learning |  | Generative AI    |  | Emergency Gateway |
| SQLAlchemy|  | TensorFlow    |  | Google Gemini    |  | Exotel SMS API    |
| SQLite /  |  | Keras 3 LSTM  |  | 3.8 / 2.5 Flash  |  | OpenWeatherMap    |
| Postgres  |  | Scikit-learn  |  | 10-Language i18n |  | SMTP / FCM Push   |
+-----------+  +---------------+  +------------------+  +-------------------+
    ^
    |
+-----------------------------------------------------------------------------------+
|                        FRONTEND WEB APPLICATION (REACT 18)                        |
|   - Tailwind CSS Glassmorphism Design System                                      |
|   - Leaflet & OpenStreetMap Interactive Evacuation Routing                        |
|   - Recharts Time-Series & Multi-Factor Radar Graphs                              |
|   - Role-Based Portals: Super Admin, District, Government, Volunteer, Citizen     |
+-----------------------------------------------------------------------------------+
```

---

## 3. Frontend Architecture & Libraries

The client application is built with **React 18** as a single-page application (SPA), featuring a modern Glassmorphism aesthetic and live sensor stream updates.

### 3.1 Core Framework & Tooling
* **React (`v18.2.0`) & React DOM (`v18.2.0`)**: Component-based UI leveraging Hooks, custom Contexts, and memoized rendering.
* **React Scripts (`v5.0.1`)**: Production-ready bundling, Webpack orchestration, and Babel transpilation.
* **React Router DOM (`v6.22.3`)**: Declarative client-side routing with nested layouts (`AuthLayout`, `DashboardLayout`, `PublicLayout`) and role-guarded route trees.

### 3.2 Styling, Design System & Icons
* **Tailwind CSS (`v3.4.3`)**: Utility-first CSS framework configured with custom glassmorphism effects, light/dark themes, and responsive design.
* **`@tailwindcss/forms` (`v0.5.7`)**: Normalization and cross-browser consistency for input elements.
* **PostCSS (`v8.4.38`) & Autoprefixer (`v10.4.19`)**: Modern CSS compilation and browser prefixing.
* **Lucide React (`v0.358.0`)**: Lightweight, scalable SVG vector icons.
* **Framer Motion (`v11.0.20`)**: Micro-interactions, animated card reveals, status pulses, and page transitions.

### 3.3 Data Visualization & Mapping
* **Recharts (`v2.12.2`)**: Composable SVG charting library rendering real-time water level trends, rate-of-rise metrics, historical comparisons, and radar feature graphs.
* **Leaflet (`v1.9.4`) & React-Leaflet (`v4.2.1`)**: High-performance interactive maps using OpenStreetMap tiles. Renders:
  * Sensor locations with live danger halos (green, yellow, red).
  * Emergency SOS distress markers with GPS accuracy.
  * Verified evacuation shelters with live capacity status.
  * Dynamically routed safe evacuation pathways avoiding flooded road sectors.

### 3.4 State, Forms & Utilities
* **React Hook Form (`v7.51.1`)**: Efficient form management with minimal re-renders for SOS submission, volunteer registration, and admin controls.
* **React Hot Toast (`v2.4.1`)**: Animated non-intrusive alert toasts.
* **Axios (`v1.6.8`)**: HTTP client equipped with automated bearer token injection, refresh handlers, and error interception.
* **Date-fns (`v3.6.0`)**: Lightweight date parsing, formatting, and internationalized relative time calculation.

### 3.5 Direct Browser Hardware Access
* **Web Serial API (`useWebSerial.js` / `SerialContext.js`)**: Direct browser-to-microcontroller serial communication via USB at 115200 baud, enabling zero-install live sensor reading in field deployments.

### 3.6 Multilingual Localization (i18n)
Native localization module supporting **10 languages**:
1. English (`en`)
2. Hindi (`hi`)
3. Kannada (`kn`)
4. Tamil (`ta`)
5. Telugu (`te`)
6. Bengali (`bn`)
7. Malayalam (`ml`)
8. Marathi (`mr`)
9. Nepali (`ne`)
10. Urdu (`ur`)

---

## 4. Backend Architecture & Frameworks

The backend is built with Python using **FastAPI** on ASGI, optimized for high concurrency, low latency, and graceful fallback handling.

### 4.1 Server & Web Framework
* **Python**: 3.10+ runtime.
* **FastAPI (`v0.115.14`)**: Asynchronous REST framework utilizing OpenAPI / Swagger automatic documentation (`/docs`, `/redoc`).
* **Uvicorn Standard (`v0.29.0`)**: Lightning-fast ASGI web server running with uvloop and httptools.
* **Pydantic v2 (`v2.14.3`) & Pydantic-Settings (`v2.9.1`)**: Strict runtime type validation, request schema parsing, and environment variable sanitation.

### 4.2 Traffic Management & Resilience
* **SlowAPI (`v0.1.9`)**: Token-bucket rate limiting based on client IP addresses:
  * Public endpoints: 60 requests/min
  * Form / SOS submission: 10 requests/min
  * Authentication: 5 requests/min
* **CORS Middleware**: Granular cross-origin resource sharing configured for trusted frontend origins.

### 4.3 Async I/O & Document Processing
* **aiofiles (`v23.2.1`) & python-multipart (`v0.0.9`)**: Asynchronous disk operations for incident photo proof and SOS attachments.
* **ReportLab (`v4.1.0`) & Pillow (`v10.3.0`)**: Generation of formal PDF disaster summary reports and sensor audit sheets.
* **Pandas (`v2.2.1`) & NumPy (`v1.26.4`)**: Data manipulation, array math, and sliding time-series windows.

---

## 5. Artificial Intelligence & Machine Learning

The application pairs deep learning for numerical hydrological predictions with generative AI for natural-language advisory.

### 5.1 Deep Learning Hydrological Models (LSTM)
* **Libraries**: `TensorFlow 2.16.1`, `Keras 3.15.1`, `scikit-learn 1.4.1.post1`.
* **Architecture**: Long Short-Term Memory (LSTM) recurrent neural network designed for sequential time-series forecasting.
* **Artifacts in Deployment**:
  * `lstm-stage3-20261014.1719.keras`
  * `lstm-stage3-v2-var1-20261014.1812.keras` (Ensemble variants 1 through 4)
  * `scaler_stage3_v2.pkl` (MinMax / Standard normalization pipeline)
* **Live Inflow/Outflow Buffer (`live_buffer.py`)**:
  * Rolling 60-minute in-memory window tracking upstream reservoir inflow, gate discharges, rainfall rate, and surface level.
  * Predicts downstream flooding risk 30–60 minutes prior to physical arrival.

### 5.2 Generative AI & Natural Language Assistance
* **SDK**: `google-genai (>= 2.30.1)`
* **Models**: `gemini-3.8-flash` (Primary) & `gemini-2.5-flash` (Fallback)
* **Capabilities**:
  * **Intelligent Flood Response Assistant**: Multi-turn contextual advisory chatbot grounded in verified shelter capacity, live sensor metrics, and NDM guidelines.
  * **Automated Emergency SMS Synthesis**: Drafts actionable evacuation SMS alerts strictly under character limits with regional dialect translations.
  * **Reverse Geocoding & Contextual Awareness**: Converts GPS lat/lng to human localities before advising evacuation routes.
  * **Deterministic Fallback Engine**: If Gemini API is unreachable or keys are unconfigured, hardcoded hydrological threshold algorithms safely generate disaster warnings.

---

## 6. IoT, Hardware & Sensor Integration

The system supports physical embedded hardware field stations.

| Component | Specification | Function |
| :--- | :--- | :--- |
| **Microcontroller** | Arduino Uno / Mega / ESP32 | On-site data capture and analog-to-digital conversion |
| **Water Level Sensor** | Ultrasonic Transducer (HC-SR04 / JSN-SR04T) | Measures water surface distance in centimeters (inverted to water depth) |
| **Rainfall Sensor** | Tipping bucket or digital rain sensor | Detects active precipitation events and volume |
| **GPS Module** | NEO-6M / NMEA GPS receiver | Broadcasts sensor coordinates |
| **Serial Driver** | `pyserial (v3.5)` | Local bridge service (`serial_bridge.py`) forwarding serial streams to API endpoints |
| **Browser Web Serial**| Web Serial API (W3C standard) | Plug-and-play USB connection directly inside Chrome/Edge |
| **Device Security** | Hashed Token Device Keys | Each station is authenticated via `X-Device-Key` header hashed in the database |

---

## 7. Emergency Telecommunications & External APIs

### 7.1 Telecommunications & Notification Gateways
* **Exotel Cloud Telephony API**:
  * High-volume priority SMS gateway configured for disaster zones.
  * Includes automated retry logic (`SMS_MAX_RETRIES=3`), queue cooldowns (`15 min`), and a safe `mock` simulation mode for drills.
* **Firebase Cloud Messaging (FCM)**: Push notification engine for real-time mobile app and web broadcasts.
* **SMTP Gateway**: Standardized TLS email transmission for official administration alerts and single-use registration invites.

### 7.2 Third-Party Meteorological & Geospatial APIs
* **OpenWeatherMap API**: Live atmospheric pressure, humidity, cloud cover, and predictive rainfall precipitation radar.
* **Nominatim / OpenStreetMap Reverse Geocoding**: Translates raw GPS telemetry from citizens into recognized street and neighborhood locations.
* **Google Identity Services (OAuth 2.0)**: `google-auth (v2.62.2)` for one-click verified citizen identity verification.

---

## 8. Database, Storage & Data Models

### 8.1 Database Layer
* **ORM Engine**: SQLAlchemy `v2.0.28` with declarative base models and connection pooling.
* **Migration Framework**: Alembic `v1.13.1`.
* **Primary Engines**:
  * **SQLite (`floodmonitor.db`)**: Pre-configured zero-configuration database with multi-thread connection handling for development and edge installations.
  * **PostgreSQL (`psycopg2-binary v2.9.9`)**: Production enterprise target with connection pool management (`pool_size=10`, `max_overflow=20`).

### 8.2 Database Entities
1. `User`: Role-based citizen, volunteer, and administrative user credentials.
2. `Admin`: Administrative metadata and permission tiers.
3. `AdminInvite`: Cryptographically secure single-use invitation tokens with 72-hour TTL.
4. `Sensor`: IoT registry, geographic coordinates, hardware types, and device key hashes.
5. `FloodData`: High-frequency sensor telemetry (water level, rainfall, battery status, flow speed).
6. `Prediction`: Recorded machine learning inference scores and confidence metrics.
7. `SOS`: Citizen distress calls with GPS coordinates, severity, status, and photo proof.
8. `EvacuationCenter`: Shelter capacity, operational status, food/medical supplies, and geolocations.
9. `Volunteer`: Volunteer skillsets, availability status, blood group, and assigned relief tasks.
10. `Notification`: System alerts, delivery statuses, and read states.
11. `Feedback`: Citizen incident reports and sentiment tracking.
12. `EmergencySMS`: Audited log of all outbound disaster SMS broadcasts, approvals, and dispatch counts.
13. `AIAnalysisHistory`: Cached Gemini evaluations with cache expiry TTL.
14. `AuditLog`: Immutable audit trail of administrative actions.

---

## 9. Security, Authentication & RBAC

* **Password Security**: Salted Bcrypt hashing via `passlib[bcrypt]`.
* **Token Standard**: JSON Web Tokens (JWT) signed with HMAC-SHA256 (`HS256`) via `python-jose[cryptography]`.
* **Token Lifecycle**:
  * Access Token: 60-minute expiration.
  * Refresh Token: 30-day expiration with secure rotation.
* **Role-Based Access Control (RBAC)**:
  * `super_admin`: System governance, SMS broadcasting, user promotion, audit log inspection.
  * `district_admin`: Shelter coordination, resource tracking, sensor registration.
  * `government`: Strategic situation room view, verified updates.
  * `volunteer`: Rescue task execution, relief item distributions.
  * `citizen`: Public alerts, emergency SOS dispatch, localized AI flood assistance.
* **Hardware Authentication**: Hashed device keys (`issue_device_key.py`) preventing unauthorized IoT ingestion.

---

## 10. Testing, Tooling & DevOps

* **Backend Testing**: `pytest (v8.3.3)` with async fixtures and simulated test runs.
* **Python Code Quality**: `ruff` configuration for fast linting, import sorting, and static analysis.
* **Frontend Testing**: Jest with `@testing-library/react` (`v14.3.1`) and `@testing-library/jest-dom` (`v6.4.8`).
* **Startup Scripts**:
  * Linux / macOS: `start.sh`
  * Windows CMD: `start.bat`
  * Windows PowerShell: `start.ps1`
