# Interview Trainer Agent — IBM watsonx Orchestrate

An AI-powered interview preparation and live mock interview platform built with Python, Streamlit, and an [IBM watsonx Orchestrate](https://www.ibm.com/products/watsonx-orchestrate) deployed agent, styled after the **IBM Carbon Design System**.

---

## Features

| Feature | Description |
|---|---|
| **Personalised Prep Roadmaps** | Generates a 14-day study plan, core technical concepts, 10 model answers, and STAR behavioural guides tailored to your profile and optional job description. |
| **Interactive Follow-Up Coach** | Multi-turn coaching chat directly beneath your Prep Plan to drill deeper into specific topics or request extra scenarios. |
| **Quick-Start Sample Personas** | One-click sample profiles for Backend/Cloud, ML/AI, and Product roles. |
| **Live Mock Interview** | Configurable Technical, Behavioral, or Mixed interviews (3–7 questions, Standard to Staff-level bar) with per-question feedback. |
| **3-Way Answer Input** | Answer via live Web Speech API dictation, cross-browser `st.audio_input` transcription (`SpeechRecognition`), or structured text input. |
| **Spoken AI Questions (TTS)** | Markdown-cleaned question playback via `gTTS` with mute and replay controls. |
| **Client-Side Gaze Proctoring** | Optional webcam monitoring using MediaPipe FaceMesh inside `st.components.v2`; all video frames remain locally in browser memory. |
| **Scorecard & Dual Export** | Structured evaluation report with KPI summary, timestamped proctoring log, full Q&A transcript, and **PDF + Markdown (`.md`)** downloads. |
| **Display & Accessibility** | Real-time Dark Mode, High Contrast mode, 4 font sizes, and 10 UI/agent languages including RTL support for Arabic and Urdu. |

---

## Architecture

```text
┌─────────────────────────────────────────────────────────────────┐
│                Streamlit Frontend (IBM Carbon UI)               │
│   Home · Setup · Camera Gate · Live Interview · Prep · Report   │
│   Bidirectional st.components.v2 (Speech, FaceMesh, DOM A11y)   │
└───────────────────────────────┬─────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│                   src/orchestrate_client.py                     │
│  1. POST https://iam.cloud.ibm.com/identity/token (cached IAM)  │
│  2. POST {WATSONX_ORCHESTRATE_URL}/v1/orchestrate/{AGENT_ID}/   │
│     chat/completions (auto-refresh retry on 401)                │
└───────────────────────────────┬─────────────────────────────────┘
                                │
                                ▼
┌─────────────────────────────────────────────────────────────────┐
│                  IBM watsonx Orchestrate Agent                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## Project Structure

```text
interview-trainer-agent/
├── app.py                     # Streamlit entry point & multi-screen router
├── src/
│   ├── config.py              # Environment / st.secrets loader, presets & constants
│   ├── orchestrate_client.py  # IBM Cloud IAM token cache & watsonx Orchestrate API
│   ├── i18n.py                # 10-language UI dictionary & RTL metadata
│   ├── voice.py               # Markdown-safe gTTS & SpeechRecognition STT
│   ├── pdf_report.py          # Carbon-styled PDF & Markdown report generator
│   ├── ui_styles.py           # IBM Carbon Design System CSS tokens
│   └── components.py          # Bidirectional st.components.v2 browser widgets
├── tests/
│   └── test_core.py           # Unit tests
├── .bob/rules/standards.md    # IBM Bob workspace coding standards
├── AGENTS.md                  # IBM Bob project instructions
├── .streamlit/config.toml     # Streamlit server & Carbon theme config
├── .env.example               # Environment variable template
├── requirements.txt
└── README.md
```

---

## Local Setup

### 1. Create and activate a virtual environment

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Copy `.env.example` to `.env` and fill in your IBM Cloud & watsonx Orchestrate credentials:

```dotenv
IBM_CLOUD_API_KEY=your_ibm_cloud_api_key_here
WATSONX_ORCHESTRATE_URL=https://<region>.ml.cloud.ibm.com
AGENT_ID=your_agent_id_here
```

### 4. Run the application

```bash
streamlit run app.py
```

Open `http://localhost:8501` in your browser. Use **Verify watsonx Connection** on the Home screen to validate your IBM Cloud IAM handshake.

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```
