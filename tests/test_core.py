"""Unit tests for core backend, voice, i18n, and PDF/Markdown reporting modules."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.analytics import build_candidate_analytics, is_non_answer
from src.auth import authenticate_user, get_user_history, record_user_session, register_user
from src.config import OrchestrateConfig, _read_setting
from src.i18n import LANGUAGES, UI_STRINGS, agent_language_instruction, t
from src.orchestrate_client import (
    build_first_question_prompt,
    build_next_question_prompt,
    build_prep_plan_prompt,
    build_scorecard_prompt,
    call_agent,
    get_iam_token,
    parse_feedback_and_question,
)
from src.pdf_report import build_markdown_report, build_pdf_report
from src.ui_styles import CARBON_CSS, STYLE_CSS_PATH, load_carbon_css
from src.voice import clean_text_for_speech


class TestConfigAndClient(unittest.TestCase):
    def test_orchestrate_config_endpoint(self) -> None:
        cfg = OrchestrateConfig(
            api_key="test-key",
            service_url="https://us-south.ml.cloud.ibm.com",
            agent_id="agent-123",
        )
        self.assertTrue(cfg.is_configured)
        self.assertEqual(
            cfg.chat_endpoint,
            "https://us-south.ml.cloud.ibm.com/v1/orchestrate/agent-123/chat/completions",
        )

    def test_read_setting_from_streamlit_secrets(self) -> None:
        import streamlit as st

        fake_secrets = {
            "IBM_CLOUD_API_KEY": "secret-api-key",
            "watsonx": {
                "WATSONX_ORCHESTRATE_URL": "https://api.au-syd.watson-orchestrate.cloud.ibm.com/",
                "AGENT_ID": "agent-nested",
            },
        }
        with patch.dict(
            "os.environ",
            {
                "IBM_CLOUD_API_KEY": "",
                "WATSONX_ORCHESTRATE_URL": "",
                "AGENT_ID": "",
            },
        ), patch.object(st, "secrets", fake_secrets):
            self.assertEqual(_read_setting("IBM_CLOUD_API_KEY"), "secret-api-key")
            self.assertEqual(
                _read_setting("WATSONX_ORCHESTRATE_URL"),
                "https://api.au-syd.watson-orchestrate.cloud.ibm.com",
            )
            self.assertEqual(_read_setting("AGENT_ID"), "agent-nested")

    @patch("src.orchestrate_client.requests.post")
    def test_iam_token_caching_and_refresh(self, mock_post: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"access_token": "tok-1", "expires_in": 3600}
        mock_resp.raise_for_status.return_value = None
        mock_post.return_value = mock_resp

        cfg = OrchestrateConfig("k", "https://example.ibm.com", "a1")
        state: dict[str, object] = {}

        t1 = get_iam_token(config=cfg, session_state=state)
        t2 = get_iam_token(config=cfg, session_state=state)
        self.assertEqual(t1, "tok-1")
        self.assertEqual(t2, "tok-1")
        self.assertEqual(mock_post.call_count, 1)

        mock_resp.json.return_value = {"access_token": "tok-2", "expires_in": 3600}
        t3 = get_iam_token(config=cfg, session_state=state, force_refresh=True)
        self.assertEqual(t3, "tok-2")
        self.assertEqual(mock_post.call_count, 2)

    @patch("src.orchestrate_client.requests.post")
    def test_call_agent_retries_on_401(self, mock_post: MagicMock) -> None:
        unauth_resp = MagicMock(status_code=401)
        iam_resp = MagicMock(status_code=200)
        iam_resp.json.return_value = {"access_token": "fresh-tok", "expires_in": 3600}
        iam_resp.raise_for_status.return_value = None

        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {"choices": [{"message": {"content": "Question 1"}}]}
        ok_resp.raise_for_status.return_value = None

        mock_post.side_effect = [unauth_resp, iam_resp, ok_resp]

        cfg = OrchestrateConfig("k", "https://example.ibm.com", "a1")
        state = {"iam_token": "stale-tok", "iam_token_expiry": 9999999999.0}

        reply = call_agent("Hello", [], config=cfg, session_state=state)
        self.assertEqual(reply, "Question 1")
        self.assertEqual(mock_post.call_count, 3)

    def test_parse_feedback_and_question(self) -> None:
        raw = "**Feedback:** Good explanation of indexing.\n**Question 2 of 5:** How do you handle deadlocks?"
        fb, q = parse_feedback_and_question(raw)
        self.assertEqual(fb, "Good explanation of indexing.")
        self.assertIn("How do you handle deadlocks?", q)

        plain = "Tell me about a challenging outage you resolved."
        fb2, q2 = parse_feedback_and_question(plain)
        self.assertEqual(fb2, "")
        self.assertEqual(q2, plain)

    def test_prompt_builders_include_context(self) -> None:
        pp = build_prep_plan_prompt("Alex", "Backend", "Mid", "Python", "Focus APIs", "JD text", "fr")
        self.assertIn("Alex", pp)
        self.assertIn("JD text", pp)
        self.assertIn("French", pp)

        q1 = build_first_question_prompt("Alex", "Backend", "Mid", "Python", "Technical", 5, "Challenging")
        self.assertIn("Question 1 of 5", q1)
        self.assertIn("Challenging", q1)
        self.assertIn("introduce themselves", q1.lower())

        nq1 = build_next_question_prompt("Alex", 1, 5, "Hi, I'm Alex...")
        self.assertIn("Question 2 of 5", nq1)
        self.assertIn("introduction", nq1.lower())

        nq = build_next_question_prompt("Alex", 2, 5, "My answer")
        self.assertIn("Question 3 of 5", nq)

        sc = build_scorecard_prompt(
            "Alex",
            "Backend",
            "Mid",
            1,
            5,
            [{"question": "Q1", "answer": "A1"}],
            warnings_count=2,
            proctor_events=[{"time": "10:00:00", "reason": "gaze_away"}],
            video_metrics={
                "eye_contact": 88,
                "posture": 91,
                "engagement": 84,
                "presence": 98,
                "samples": 20,
                "counts": {"hand_near_face": 2, "unusual_expression": 1},
            },
        )
        self.assertIn("2 gaze/presence alert(s)", sc)
        self.assertIn("Eye Contact 88%", sc)
        self.assertIn("hand near face (2x)", sc)

        sc_tab = build_scorecard_prompt(
            "Alex",
            "Backend",
            "Mid",
            1,
            5,
            [{"question": "Q1", "answer": "A1"}],
            warnings_count=0,
            tab_warnings=4,
            termination_reason="Switched tabs 4 times (exceeded 3-warning limit).",
        )
        self.assertIn("TERMINATED early", sc_tab)
        self.assertIn("Switched tabs 4 times", sc_tab)
        self.assertIn("Tab-Switch Proctoring Termination", sc_tab)


class TestVoiceAndI18n(unittest.TestCase):
    def test_clean_text_for_speech_strips_markdown(self) -> None:
        md = "## Question 1\nExplain **CAP theorem** and `asyncio` [docs](https://example.com)\n```python\nprint(1)\n```"
        spoken = clean_text_for_speech(md)
        self.assertNotIn("##", spoken)
        self.assertNotIn("**", spoken)
        self.assertNotIn("https://", spoken)
        self.assertIn("CAP theorem", spoken)
        self.assertIn("code snippet omitted", spoken)

    def test_i18n_keys_complete_for_all_languages(self) -> None:
        expected_keys = set(UI_STRINGS["en"].keys())
        for lang_code in LANGUAGES.values():
            self.assertIn(lang_code, UI_STRINGS)
            self.assertEqual(set(UI_STRINGS[lang_code].keys()), expected_keys)
            self.assertTrue(t("choose_mode", lang_code))
            self.assertTrue(agent_language_instruction(lang_code))


class TestReports(unittest.TestCase):
    def test_pdf_and_markdown_generation(self) -> None:
        sample_md = (
            "## Overall Score (/10)\n8.5/10\n\n"
            "## Key Strengths\n- Clear architecture\n- Strong trade-offs\n\n"
            "| Topic | Status |\n|---|---|\n| Caching | Strong |\n\n"
            "```python\ndef ping():\n    return 'ok'\n```\n\n"
            + "VeryLongUnbrokenIdentifier" * 10
        )
        qa_log = [
            {"question": "Explain caching.", "answer": "Use Redis with TTL.", "feedback": "Concise."}
        ]
        events = [{"time": "12:01:02", "reason": "gaze_away", "label": "Looking away"}]

        pdf_bytes = build_pdf_report(
            name="Alex Rivera",
            role="Backend Engineer",
            exp="Mid-level (3-5 yrs)",
            skills="Python, Redis, Docker",
            mode="Live Interview",
            content=sample_md,
            qa_log=qa_log,
            proctor_warnings=1,
            proctor_events=events,
        )
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 1500)

        md_out = build_markdown_report(
            name="Alex Rivera",
            role="Backend Engineer",
            exp="Mid-level (3-5 yrs)",
            skills="Python, Redis, Docker",
            mode="Live Interview",
            content=sample_md,
            qa_log=qa_log,
            proctor_warnings=1,
            proctor_events=events,
        )
        self.assertIn("Alex Rivera", md_out)
        self.assertIn("Proctoring Alerts:** 1", md_out)
        self.assertIn("Full Q&A Transcript", md_out)

    def test_prep_plan_pdf_cleans_br_and_numbered_headings(self) -> None:
        prep_md = (
            "1. ## Priority Technical Concepts & Architecture Topics\n\n"
            "Category | Core Topics to Master | Why It Matters in Interviews\n"
            "---|---|---\n"
            "Data Structures & Algorithms | * Arrays, Linked Lists<br>* Trees (BST, AVL)<br>* Graphs (BFS/DFS) | Most coding rounds focus on problem solving.\n"
            "System Design | * Scalable API design<br>* Caching (Redis, CDN) | Shows ability to scale.\n\n"
            "2. ## Top 10 Likely Interview Questions & Model Answers\n"
            "1. Explain URL shortener architecture.\n"
        )
        pdf_bytes = build_pdf_report(
            name="Rohan",
            role="Software Engineer",
            exp="Mid-level (3-5 yrs)",
            skills="Python, Java, TypeScript, SQL, React, Node.js, AWS, Docker",
            mode="Prep Plan",
            content=prep_md,
            followups=[
                {"role": "user", "content": "How should I prepare for Redis caching?"},
                {"role": "assistant", "content": "Focus on eviction policies and cache-aside patterns."},
            ],
        )
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 4000)


class TestAuthAndAnalytics(unittest.TestCase):
    def test_auth_demo_register_and_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = Path(tmpdir) / "users.json"

            ok, user, _ = authenticate_user("demo@cadence.ai", "Cadence2026!", store_path=store)
            self.assertTrue(ok)
            assert user is not None
            self.assertEqual(user["name"], "Alex Rivera")

            ok_user, user2, _ = authenticate_user("rohan", "Interview!26", store_path=store)
            self.assertTrue(ok_user)
            assert user2 is not None
            self.assertEqual(user2["email"], "rohan@cadence.ai")

            bad_ok, _, _ = authenticate_user("demo@cadence.ai", "wrong", store_path=store)
            self.assertFalse(bad_ok)

            reg_ok, reg_user, _ = register_user(
                name="Samira Khan",
                email="samira@example.com",
                password="secret123",
                role="Cloud Architect",
                exp="Senior (6-9 yrs)",
                skills="IBM Cloud, Kubernetes, Terraform",
                store_path=store,
            )
            self.assertTrue(reg_ok)
            assert reg_user is not None
            self.assertEqual(reg_user["role"], "Cloud Architect")

            dup_ok, _, _ = register_user(
                name="Samira Khan",
                email="samira@example.com",
                password="secret123",
                store_path=store,
            )
            self.assertFalse(dup_ok)

            record_user_session(
                email="samira@example.com",
                mode="Live Interview",
                role="Cloud Architect",
                score=8.7,
                summary="Strong Hire (8.7/10)",
                store_path=store,
            )
            hist = get_user_history("samira@example.com", store_path=store)
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["score"], 8.7)

    def test_analytics_live_and_prep(self) -> None:
        sc_md = (
            "## Overall Score (/10)\n8.6/10\n"
            "## Competency Breakdown\n"
            "| Dimension | Score | Notes |\n|---|---|---|\n"
            "| Technical Depth | 9.0/10 | Deep knowledge |\n"
            "| Problem Solving | 8.5/10 | Structured |\n"
            "| System & Design | 8.2/10 | Good scaling |\n"
            "| Communication | 8.8/10 | Clear |\n"
        )
        qa = [
            {"question": "Q1", "answer": "Detailed answer with trade-offs and metrics.", "feedback": "Strong and clear."},
            {"question": "Q2", "answer": "Solid caching and database sharding design.", "feedback": "Good."},
        ]
        live = build_candidate_analytics(
            role="Backend Engineer",
            exp="Mid-level (3-5 yrs)",
            skills="Python, FastAPI, Redis",
            mode="Live Interview",
            content=sc_md,
            qa_log=qa,
            proctor_warnings=0,
        )
        self.assertEqual(live.overall_score, 8.6)
        self.assertEqual(live.tier_label, "Strong Hire")
        self.assertEqual(len(live.question_scores), 2)
        self.assertEqual(live.integrity_pct, 100.0)

        prep = build_candidate_analytics(
            role="Software Engineer",
            exp="Mid-level (3-5 yrs)",
            skills="Python, React, Docker, AWS, System Design",
            mode="Prep Plan",
            content="## 14-Day Plan",
        )
        self.assertEqual(len(prep.competencies), 5)
        self.assertAlmostEqual(sum(p for _, p in prep.study_allocation), 100.0, delta=0.5)

    def test_non_answers_and_gibberish_dimension_prevention(self) -> None:
        self.assertTrue(is_non_answer("no"))
        self.assertTrue(is_non_answer("idontknow"))
        self.assertTrue(is_non_answer("ihavenoidea"))
        self.assertTrue(is_non_answer("I don't know"))
        self.assertFalse(is_non_answer("Redis is an in-memory key-value store."))

        # Simulate inflated LLM output + question-level headings with long titles
        inflated_sc = (
            "## Overall Score (/10)\n6.3/10 — Developing\n"
            "## Question-by-Question Feedback\n"
            "Q1 (Intro & background): 8.0/10 — Decent intro.\n"
            "Q2: Technical project using production Redis - 3.0/10 — Weak.\n"
            "Q3: Learning a new programming language - 2.0/10 — No answer.\n"
            "Q4: Performance bottleneck resolution - 2.0/10 — No answer.\n"
            "Q5: Scalable caching strategy - 1.0/10 — No answer.\n"
        )
        bad_qa = [
            {"question": "Intro", "answer": "Hi I am a developer.", "feedback": "Okay."},
            {"question": "Project", "answer": "no", "feedback": "No answer."},
            {"question": "Learning", "answer": "idontknow", "feedback": "Missing."},
            {"question": "Bottleneck", "answer": "ihavenoidea", "feedback": "Missing."},
            {"question": "Caching", "answer": "no", "feedback": "Missing."},
        ]
        res = build_candidate_analytics(
            role="Backend Engineer",
            exp="Mid-level (3-5 yrs)",
            skills="Python, Redis",
            mode="Live Interview",
            content=inflated_sc,
            qa_log=bad_qa,
            proctor_warnings=0,
            proctoring_active=False,
        )
        self.assertLessEqual(res.overall_score, 2.5)
        self.assertEqual(res.tier_label, "No Hire")
        self.assertTrue(res.score_adjusted)
        self.assertFalse(res.proctoring_active)
        self.assertEqual(res.integrity_pct, 0.0)

        dim_labels = [c.label for c in res.competencies]
        self.assertEqual(
            dim_labels,
            ["Technical Depth", "Problem Solving", "System & Design", "Communication", "Role Readiness"],
        )
        for c in res.competencies:
            self.assertFalse(c.label.startswith("chnical"))
            self.assertNotIn("project using", c.label)

        # Prompt audit and camera-off flag
        sc_prompt = build_scorecard_prompt(
            "Rohan",
            "Software Engineer",
            "Mid",
            5,
            5,
            bad_qa,
            warnings_count=0,
            proctoring_active=False,
        )
        self.assertIn("Objective Transcript Audit", sc_prompt)
        self.assertIn("NEVER recommend advancing to a 2nd round", sc_prompt)
        self.assertIn("NOT proctored", sc_prompt)

        # PDF & Markdown with camera off
        md_off = build_markdown_report(
            name="Rohan",
            role="Software Engineer",
            exp="Mid",
            skills="Python",
            mode="Live Interview",
            content=inflated_sc,
            qa_log=bad_qa,
            proctoring_active=False,
        )
        self.assertIn("Camera Off (Not Proctored)", md_off)
        self.assertNotIn("Proctoring Alerts:** 0", md_off)

        pdf_off = build_pdf_report(
            name="Rohan",
            role="Software Engineer",
            exp="Mid",
            skills="Python",
            mode="Live Interview",
            content=inflated_sc,
            qa_log=bad_qa,
            proctoring_active=False,
        )
        self.assertTrue(pdf_off.startswith(b"%PDF"))

        # Tab-switch penalty & termination analytics + reports
        tab_warn_res = build_candidate_analytics(
            role="Backend Engineer",
            exp="Mid-level (3-5 yrs)",
            skills="Python, Redis",
            mode="Live Interview",
            content="## Overall Score (/10)\n8.0/10\n",
            qa_log=[{"question": "Q1", "answer": "Redis uses in-memory structures for sub-ms reads."}],
            proctor_warnings=0,
            proctoring_active=True,
            tab_warnings=2,
        )
        self.assertEqual(tab_warn_res.overall_score, 7.0)
        self.assertEqual(tab_warn_res.tab_penalty, 1.0)
        self.assertEqual(tab_warn_res.integrity_pct, 70.0)
        self.assertTrue(tab_warn_res.score_adjusted)

        term_reason = "Switched tabs 4 times (exceeded 3-warning limit)."
        tab_term_res = build_candidate_analytics(
            role="Backend Engineer",
            exp="Mid-level (3-5 yrs)",
            skills="Python, Redis",
            mode="Live Interview",
            content="## Overall Score (/10)\n8.0/10\n",
            qa_log=[{"question": "Q1", "answer": "Redis uses in-memory structures for sub-ms reads."}],
            proctor_warnings=0,
            proctoring_active=True,
            tab_warnings=4,
            termination_reason=term_reason,
        )
        self.assertLessEqual(tab_term_res.overall_score, 3.5)
        self.assertEqual(tab_term_res.integrity_pct, 0.0)
        self.assertEqual(tab_term_res.termination_reason, term_reason)

        md_term = build_markdown_report(
            name="Alex",
            role="Backend",
            exp="Mid",
            skills="Python",
            mode="Live Interview",
            content="## Overall Score (/10)\n3.5/10",
            qa_log=[{"question": "Q1", "answer": "Answer"}],
            tab_warnings=4,
            termination_reason=term_reason,
        )
        self.assertIn("Tab-Switch Warnings:** 4", md_term)
        self.assertIn(term_reason, md_term)

        pdf_term = build_pdf_report(
            name="Alex",
            role="Backend",
            exp="Mid",
            skills="Python",
            mode="Live Interview",
            content="## Overall Score (/10)\n3.5/10",
            qa_log=[{"question": "Q1", "answer": "Answer"}],
            tab_warnings=4,
            termination_reason=term_reason,
        )
        self.assertTrue(pdf_term.startswith(b"%PDF"))


class TestStreamlitScreenFlows(unittest.TestCase):
    @patch("src.orchestrate_client.call_agent")
    @patch("src.voice.synthesize_speech", return_value=None)
    def test_prep_and_interview_screen_flows(
        self, _mock_tts: MagicMock, mock_call_agent: MagicMock
    ) -> None:
        from streamlit.testing.v1 import AppTest

        mock_call_agent.side_effect = [
            "## Priority Technical Concepts\n- Python async\n- PostgreSQL indexing",
            "Question 1 of 3: Explain Python GIL.",
            "**Feedback:** Clear answer.\n**Question 2 of 3:** Explain indexing.",
            "## Overall Score (/10)\n8/10\n## Key Strengths\n- Concise",
        ]

        at = AppTest.from_file("app.py", default_timeout=15)
        at.run()
        self.assertFalse(at.exception)

        # Navigate Home -> Setup (Prep mode)
        at.button(key="home_continue").click().run()
        self.assertFalse(at.exception)

        # Load sample persona #0 and generate Prep Plan
        at.button(key="preset_0").click().run()
        self.assertFalse(at.exception)
        at.button(key="setup_go").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["screen"], "prep")
        self.assertIn("Priority Technical Concepts", at.session_state["pp_result"])

        # Switch to Mock Interview -> disable camera -> Q1
        at.button(key="pp_to_iv").click().run()
        self.assertFalse(at.exception)
        at.toggle(key="inp_use_cam").set_value(False).run()
        at.button(key="setup_go").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["screen"], "interview")

        # Answer Q1 via text area form -> Q2 -> then End Interview -> Scorecard
        typed_area = next(ta for ta in at.text_area if ta.label == "Type your answer")
        typed_area.set_value("The GIL serialises bytecode execution per process.")
        submit_form_btn = next(
            b for b in at.button if b.label == "Submit Typed Answer"
        )
        submit_form_btn.click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["iv_current_q"], 2)
        self.assertEqual(at.session_state["iv_audio_turn_id"], 2)

        at.button(key="iv_end_early").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["screen"], "report")
        self.assertIn("Overall Score", at.session_state["iv_scorecard"])

    def test_demo_login_syncs_candidate_profile(self) -> None:
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file("app.py", default_timeout=15)
        at.run()
        self.assertFalse(at.exception)

        at.button(key="demo_login_0").click().run()
        self.assertFalse(at.exception)
        self.assertIsNotNone(at.session_state["auth_user"])
        self.assertEqual(at.session_state["c_name"], "Alex Rivera")
        self.assertEqual(at.session_state["c_role"], "Backend Engineer")

    def test_setup_presets_and_dummy_button_populate_inputs(self) -> None:
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file("app.py", default_timeout=15)
        at.run()
        at.button(key="home_continue").click().run()
        self.assertFalse(at.exception)

        # Click preset_0 after Setup widgets are already rendered -> inp_* must update
        at.button(key="preset_0").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["inp_name"], "Alex Rivera")
        self.assertEqual(at.session_state["inp_role_sel"], "Backend Engineer")
        self.assertIn("FastAPI", at.session_state["inp_skills"])

        # Click Fill Demo Profile button -> inp_* updates to a non-empty dummy profile
        at.button(key="preset_dummy").click().run()
        self.assertFalse(at.exception)
        self.assertTrue(bool(at.session_state["inp_name"].strip()))
        self.assertTrue(bool(at.session_state["inp_skills"].strip()))
        self.assertNotEqual(at.session_state["inp_name"], "Alex Rivera")

    @patch("src.orchestrate_client.call_agent")
    @patch("src.voice.synthesize_speech", return_value=None)
    def test_completing_all_questions_shows_popup_and_transitions_to_report(
        self, _mock_tts: MagicMock, mock_call_agent: MagicMock
    ) -> None:
        from streamlit.testing.v1 import AppTest

        mock_call_agent.side_effect = [
            "Hi Alex! Introduce yourself.",
            "**Feedback:** Nice intro.\n**Question 2 of 3:** Explain Redis.",
            "**Feedback:** Clear.\n**Question 3 of 3:** Explain Docker.",
            "## Overall Score (/10)\n8.5/10\n## Key Strengths\n- Clear",
        ]

        at = AppTest.from_file("app.py", default_timeout=20)
        at.run()
        at.button(key="btn_mode_iv").click().run()
        at.button(key="home_continue").click().run()
        at.button(key="preset_0").click().run()
        at.toggle(key="inp_use_cam").set_value(False).run()
        at.slider(key="inp_qcount").set_value(3).run()
        at.button(key="setup_go").click().run()
        self.assertEqual(at.session_state["screen"], "interview")

        for ans in ("My intro.", "Redis is in-memory.", "Docker packages apps."):
            typed_area = next(ta for ta in at.text_area if ta.label == "Type your answer")
            typed_area.set_value(ans)
            submit_btn = next(b for b in at.button if b.label == "Submit Typed Answer")
            submit_btn.click().run()

        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["screen"], "report")
        self.assertFalse(at.session_state["iv_completing"])
        self.assertIn("Overall Score", at.session_state["iv_scorecard"])

    @patch("src.orchestrate_client.call_agent")
    @patch("src.voice.synthesize_speech", return_value=None)
    def test_pending_and_stranded_answer_recovery(
        self, _mock_tts: MagicMock, mock_call_agent: MagicMock
    ) -> None:
        from streamlit.testing.v1 import AppTest

        mock_call_agent.side_effect = [
            "Hi Alex! Introduce yourself.",
            "**Feedback:** Clear intro.\n**Question 2 of 3:** Explain FastAPI dependencies.",
            "**Feedback:** Good answer.\n**Question 3 of 3:** Explain PostgreSQL locks.",
        ]

        at = AppTest.from_file("app.py", default_timeout=20)
        at.run()
        at.button(key="btn_mode_iv").click().run()
        at.button(key="home_continue").click().run()
        at.button(key="preset_0").click().run()
        at.toggle(key="inp_use_cam").set_value(False).run()
        at.slider(key="inp_qcount").set_value(3).run()
        at.button(key="setup_go").click().run()

        # Simulate a pending answer interrupted mid-flight before call_agent finished
        at.session_state["iv_pending_answer"] = "I am Alex, a backend engineer."
        at.session_state["iv_pending_q"] = 1
        at.run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["iv_current_q"], 2)
        self.assertEqual(len(at.session_state["iv_qa_log"]), 2)
        self.assertEqual(at.session_state["iv_pending_answer"], "")

        # Simulate a stranded answer in qa_log without advancing iv_current_q
        at.session_state["iv_qa_log"][-1]["answer"] = "Depends injects reusable callables."
        at.run()
        self.assertFalse(at.exception)
        at.button(key="iv_recover_next").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["iv_current_q"], 3)
        self.assertEqual(len(at.session_state["iv_qa_log"]), 3)

    @patch("src.orchestrate_client.call_agent")
    @patch("src.voice.synthesize_speech", return_value=None)
    def test_non_answers_and_camera_off_report_rendering(
        self, _mock_tts: MagicMock, mock_call_agent: MagicMock
    ) -> None:
        from streamlit.testing.v1 import AppTest

        mock_call_agent.side_effect = [
            "Hi! Tell me about yourself.",
            "**Feedback:** No answer given.\n**Question 2 of 3:** Explain caching.",
            "**Feedback:** Missing.\n**Question 3 of 3:** Explain indexing.",
            "## Overall Score (/10)\n6.3/10\n## Question-by-Question Feedback\nQ1: 2/10\nQ2: 1/10\nQ3: 1/10",
        ]

        at = AppTest.from_file("app.py", default_timeout=20)
        at.run()
        at.button(key="btn_mode_iv").click().run()
        at.button(key="home_continue").click().run()
        at.button(key="preset_0").click().run()
        at.toggle(key="inp_use_cam").set_value(False).run()
        at.slider(key="inp_qcount").set_value(3).run()
        at.button(key="setup_go").click().run()

        for ans in ("no", "idontknow", "ihavenoidea"):
            typed_area = next(ta for ta in at.text_area if ta.label == "Type your answer")
            typed_area.set_value(ans)
            submit_btn = next(b for b in at.button if b.label == "Submit Typed Answer")
            submit_btn.click().run()

        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["screen"], "report")
        rendered_html = "\n".join(m.value for m in at.markdown)
        self.assertIn("No Hire", rendered_html)
        self.assertIn("Not Proctored", rendered_html)
        self.assertNotIn("Clean (0 Alerts)", rendered_html)
        self.assertNotIn(">100%<", rendered_html)

    def test_style_css_loaded_from_external_file(self) -> None:
        self.assertTrue(STYLE_CSS_PATH.is_file())
        loaded = load_carbon_css()
        self.assertTrue(loaded.startswith("<style>\n"))
        self.assertTrue(loaded.endswith("\n</style>"))
        self.assertEqual(loaded, CARBON_CSS)
        self.assertIn("--ibm-blue: #0F62FE;", loaded)
        self.assertIn("stAlertContentSuccess", loaded)
        self.assertIn('[data-baseweb="base-input"]', loaded)
        self.assertIn('[data-baseweb="select"] > div', loaded)

    @patch("src.orchestrate_client.call_agent")
    @patch("src.voice.synthesize_speech", return_value=None)
    def test_tab_switch_termination_ends_interview_with_reason(
        self, _mock_tts: MagicMock, mock_call_agent: MagicMock
    ) -> None:
        from streamlit.testing.v1 import AppTest

        mock_call_agent.side_effect = [
            "Question 1 of 3: Introduce yourself.",
            "## Overall Score (/10)\n3.0/10\n## Communication & Delivery Notes\nTerminated due to tab switching.",
        ]

        at = AppTest.from_file("app.py", default_timeout=20)
        at.run()
        at.button(key="btn_mode_iv").click().run()
        at.button(key="home_continue").click().run()
        at.button(key="preset_0").click().run()
        at.toggle(key="inp_use_cam").set_value(False).run()
        at.slider(key="inp_qcount").set_value(3).run()
        at.button(key="setup_go").click().run()
        self.assertEqual(at.session_state["screen"], "interview")
        self.assertTrue(bool(at.session_state["iv_session_id"]))

        reason = "Interview ended automatically: switched tabs 4 times (exceeded the 3-warning limit)."
        at.session_state["iv_tab_warnings"] = 4
        at.session_state["iv_terminated_reason"] = reason
        at.session_state["pending_action"] = "end_iv_tab_violation"
        at.run()

        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["screen"], "report")
        self.assertFalse(at.session_state["iv_active"])
        self.assertEqual(at.session_state["iv_terminated_reason"], reason)
        err_msgs = "\n".join(e.value for e in at.error)
        self.assertIn(reason, err_msgs)

    def test_cam_gate_shows_rules_and_regulations_panel(self) -> None:
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file("app.py", default_timeout=20)
        at.run()
        at.button(key="btn_mode_iv").click().run()
        at.button(key="home_continue").click().run()
        at.button(key="preset_0").click().run()
        at.toggle(key="inp_use_cam").set_value(True).run()
        at.button(key="setup_go").click().run()

        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["screen"], "cam_gate")
        rendered_html = "\n".join(m.value for m in at.markdown)
        self.assertIn("Interview Rules &amp; Regulations", rendered_html)
        self.assertIn("3-Warning Limit", rendered_html)
        self.assertIn("Forced Fullscreen Mode", rendered_html)

        # Clicking the top navbar CADENCE AI logo returns to Home
        at.button(key="nav_brand_home_btn").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["screen"], "home")


if __name__ == "__main__":
    unittest.main()
