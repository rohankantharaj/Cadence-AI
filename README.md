<div align="center">

<br />

<a href="https://cadence-ai.streamlit.app/">
  <img src="assests/CadenceAIlogo.jpg" alt="Cadence AI Logo" width="380" />
</a>

<h3>Autonomous Interview Intelligence & Coaching on IBM watsonx Orchestrate</h3>

<p align="center">
  <a href="https://cadence-ai.streamlit.app/">
    <img src="https://img.shields.io/badge/🚀_Launch_Live_App-cadence--ai.streamlit.app-0f62fe?style=for-the-badge&logo=streamlit&logoColor=white" alt="Launch Cadence AI Live App" />
  </a>
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-0f62fe?style=flat-square&logo=python&logoColor=white" alt="Python" /></a>
  <a href="https://streamlit.io/"><img src="https://img.shields.io/badge/Streamlit-1.35%2B-FF4B4B?style=flat-square&logo=streamlit&logoColor=white" alt="Streamlit" /></a>
  <a href="https://www.ibm.com/products/watsonx-orchestrate"><img src="https://img.shields.io/badge/IBM-watsonx%20Orchestrate-161616?style=flat-square&logo=ibm&logoColor=white" alt="IBM watsonx Orchestrate" /></a>
  <a href="https://carbondesignsystem.com/"><img src="https://img.shields.io/badge/UI-IBM%20Carbon%20Design-24a148?style=flat-square" alt="IBM Carbon Design System" /></a>
</p>

<p align="center">
  <strong>Practice smarter, speak confidently, and track your readiness.</strong><br />
  Generate role-calibrated study roadmaps, rehearse with real-time neural voice and local webcam presentation coaching, and export executive PDF scorecards styled after the <strong>IBM Carbon Design System</strong>.
</p>

<p align="center">
  <a href="https://cadence-ai.streamlit.app/"><strong>Try Live Demo</strong></a> •
  <a href="#-product-showcase">Product Showcase</a> •
  <a href="#-key-features">Features</a> •
  <a href="#-system-architecture">Architecture</a> •
  <a href="#-quick-start">Run Locally</a> •
  <a href="#-project-structure">Project Structure</a>
</p>

</div>

---

> [!IMPORTANT]
> **Experience Cadence AI Live — No Setup Required:** Launch the interactive web app directly at **[cadence-ai.streamlit.app](https://cadence-ai.streamlit.app/)** to test 1-click sample personas, generate 14-day prep roadmaps, and run mock interviews right in your browser.

---

## 📸 Product Showcase

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="https://cadence-ai.streamlit.app/">
        <img src="assests/CadenceHomepage.jpg" alt="Cadence AI Telemetry & Hero Dashboard" width="100%" />
      </a>
      <br />
      <strong>Autonomous Interview Intelligence Dashboard</strong>
      <br />
      <sub>Live watsonx Orchestrate status, sample telemetry scorecard, and core engine modules.</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="https://cadence-ai.streamlit.app/">
        <img src="assests/homepage.jpg" alt="Cadence AI Training Studio Mode Selector" width="100%" />
      </a>
      <br />
      <strong>Dual-Mode Training Studio</strong>
      <br />
      <sub>Switch seamlessly between guided <em>Prep Plan</em> roadmaps and proctored <em>Live Mock Interviews</em>.</sub>
    </td>
  </tr>
</table>

---

## ✨ Key Features

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🗺️ Personalised Prep & Coaching</h3>
      <ul>
        <li><strong>14-Day Study Roadmaps:</strong> Tailored technical concepts, 10 model answers, and STAR behavioural guides generated from your profile & target JD.</li>
        <li><strong>Interactive Follow-Up Coach:</strong> Multi-turn coaching chat beneath your roadmap to drill deeper into weak areas or generate extra scenarios.</li>
        <li><strong>1-Click Sample Personas:</strong> Instant test profiles for <em>Backend/Cloud</em>, <em>ML/AI</em>, and <em>Product</em> roles.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🎙️ Live Multimodal Mock Interviews</h3>
      <ul>
        <li><strong>Configurable Difficulty:</strong> Choose Technical, Behavioural, or Mixed tracks (3–7 questions) calibrated from Standard to Staff-level bars.</li>
        <li><strong>3-Way Answer Input:</strong> Respond via live Web Speech API dictation, cross-browser <code>st.audio_input</code> transcription, or structured text.</li>
        <li><strong>Spoken AI Questions (TTS):</strong> Markdown-cleaned question playback via <code>gTTS</code> with mute and replay controls.</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>📊 Scorecards & Proctoring</h3>
      <ul>
        <li><strong>Client-Side Gaze Tracking:</strong> Real-time attention monitoring via MediaPipe FaceMesh inside <code>st.components.v2</code>.</li>
        <li><strong>Dual-Format Export:</strong> Download Carbon-styled evaluation reports with KPI summaries, proctoring logs, and full Q&A transcripts in <strong>PDF & Markdown (<code>.md</code>)</strong>.</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>♿ Enterprise UI & Accessibility</h3>
      <ul>
        <li><strong>IBM Carbon Design System:</strong> Crisp, high-legibility layout with real-time <strong>Dark Mode</strong>, <strong>High Contrast</strong> mode, and 4 font scales.</li>
        <li><strong>10 Languages + RTL:</strong> Full UI and agent localization including right-to-left (RTL) layout support for Arabic and Urdu.</li>
      </ul>
    </td>
  </tr>
</table>

> [!TIP]
> **Privacy-First Edge Proctoring:** Optional webcam gaze and posture monitoring runs client-side in browser memory using MediaPipe FaceMesh—video frames remain local to your browser.

---

## 🏗️ System Architecture

```mermaid
flowchart TD
    subgraph Browser["🌐 Client Browser (Streamlit + IBM Carbon UI)"]
        UI["Multi-Screen Router<br/>(Home · Setup · Camera Gate · Live Interview · Prep · Report)"]
        COMP["Bidirectional st.components.v2<br/>(Web Speech STT · MediaPipe FaceMesh · DOM A11y)"]
        UI <--> COMP
    end

    subgraph Backend["⚙️ Python Application Layer"]
        CLIENT["src/orchestrate_client.py<br/>(Cached IAM Token + Auto-Refresh 401 Retry)"]
        VOICE["src/voice.py<br/>(gTTS & SpeechRecognition)"]
        REPORT["src/pdf_report.py<br/>(PDF & Markdown Generator)"]
    end

    subgraph IBM["☁️ IBM Cloud"]
        IAM["IAM Identity Service<br/>POST /identity/token"]
        WX["IBM watsonx Orchestrate Agent<br/>POST /v1/orchestrate/{AGENT_ID}/chat/completions"]
    end

    UI --> CLIENT
    UI --> VOICE
    UI --> REPORT
    CLIENT -- "1. Fetch / Cache Token" --> IAM
    CLIENT -- "2. Stream / Fetch Completions" --> WX

    style Browser fill:#f4f4f4,stroke:#0f62fe,stroke-width:2px,color:#161616
    style Backend fill:#edf5ff,stroke:#0043ce,stroke-width:2px,color:#161616
    style IBM fill:#161616,stroke:#0f62fe,stroke-width:2px,color:#ffffff
```

---

## 🚀 Quick Start (Run Locally)

### 1. Clone & Set Up Virtual Environment

```bash
git clone [https://github.com/rohan-kantharaj/interview-trainer-agent.git](https://github.com/rohan-kantharaj/interview-trainer-agent.git)
cd interview-trainer-agent

python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure IBM Cloud Credentials

Duplicate `.env.example` to `.env` and populate your IBM Cloud & watsonx Orchestrate keys:

```bash
cp .env.example .env
```

```dotenv
IBM_CLOUD_API_KEY=your_ibm_cloud_api_key_here
WATSONX_ORCHESTRATE_URL=https://<region>.ml.cloud.ibm.com
AGENT_ID=your_agent_id_here
```

> [!NOTE]
> Once the app launches, click **Verify watsonx Connection** on the Home screen to test your IAM token handshake before starting an interview.

### 4. Launch the App

```bash
streamlit run app.py
```

Navigate to `http://localhost:8501` in your browser.

---

## 📂 Project Structure

<details>
<summary><strong>Click to expand repository tree</strong></summary>

```text
interview-trainer-agent/
├── assests/                   # Brand logo & UI screenshots
│   ├── CadenceAIlogo.jpg
│   ├── CadenceHomepage.jpg
│   └── homepage.jpg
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
│   └── test_core.py           # Unit test suite
├── .bob/rules/standards.md    # IBM Bob workspace coding standards
├── AGENTS.md                  # IBM Bob project instructions
├── .streamlit/config.toml     # Streamlit server & Carbon theme config
├── .env.example               # Environment variable template
├── requirements.txt
└── README.md
```

</details>

---

## 🧪 Testing

Run the unit test suite with verbose output:

```bash
python -m unittest discover -s tests -v
```

---

<div align="center">
  <sub><strong>Cadence AI</strong> • Live at <a href="https://cadence-ai.streamlit.app/">cadence-ai.streamlit.app</a> • Built with Python, Streamlit, and IBM watsonx Orchestrate</sub>
</div>
