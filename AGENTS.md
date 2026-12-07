# AGENTS.md — Interview Trainer Agent

Workspace instructions and architecture guide for **IBM Bob**.

## Overview

**Interview Trainer Agent** is a modular Python Streamlit application powered by an **IBM watsonx Orchestrate** deployed agent. It provides personalised interview preparation roadmaps, interactive follow-up coaching, live proctored mock interviews (voice + webcam gaze monitoring), and downloadable PDF/Markdown assessment reports.

## Tech Stack

- **UI Framework:** Streamlit (`>=1.39.0`, tested on `1.57.0`) with `st.components.v2` bidirectional browser components
- **AI Backend:** IBM Cloud IAM token authentication + IBM watsonx Orchestrate (`/v1/orchestrate/{AGENT_ID}/chat/completions`)
- **Voice:** Browser Web Speech API (`SpeechRecognition`), `st.audio_input` + `SpeechRecognition` fallback, and `gTTS` neural-style spoken questions
- **Proctoring:** Client-side MediaPipe FaceMesh via `st.components.v2` (no video leaves the browser)
- **Reporting:** `fpdf2` Carbon-styled PDF generator + Markdown transcript export
- **Design System:** IBM Carbon Design System (IBM Plex Sans/Mono, `#0F62FE` Blue 60, `#007D79` Teal 60, Gray 10/100 themes)

## Project Structure

```text
interview-trainer-agent/
├── app.py                     # Streamlit entry point and screen router
├── src/
│   ├── config.py              # Env/secrets loader, constants, sample personas
│   ├── orchestrate_client.py  # IAM token cache + watsonx Orchestrate API client
│   ├── i18n.py                # Multi-language strings (10 languages + RTL)
│   ├── voice.py               # Markdown-safe gTTS + SpeechRecognition STT
│   ├── pdf_report.py          # Carbon-themed PDF & Markdown report builder
│   ├── ui_styles.py           # IBM Carbon CSS variables (light, dark, high-contrast)
│   └── components.py          # Bidirectional st.components.v2 widgets
├── tests/
│   └── test_core.py           # Unit tests (unittest / pytest)
├── .bob/rules/standards.md    # Coding standards enforced in this workspace
├── .streamlit/config.toml     # Streamlit server & Carbon theme config
├── requirements.txt
└── README.md
```

## Non-Negotiable Constraints

1. **Credentials & Endpoints:** Never hardcode, log, or alter `IBM_CLOUD_API_KEY`, `WATSONX_ORCHESTRATE_URL`, or `AGENT_ID` in `.env`. Always read via `src/config.py`.
2. **watsonx Orchestrate Contract:** Preserve IAM token exchange against `https://iam.cloud.ibm.com/identity/token` and chat completions against `{WATSONX_ORCHESTRATE_URL}/v1/orchestrate/{AGENT_ID}/chat/completions`.
3. **Verification:** Run `python -m unittest discover -s tests -v` after every change.
