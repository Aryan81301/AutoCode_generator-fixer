"""
src/ui/app.py
─────────────────────────────────────────────────────────────────────────────
Loopwright Streamlit Control Panel & Flight Recorder (Phase 2 UI).

Tabs & Views:
1. ⚡ Run Agent (Live Flight Recorder Execution & Streaming)
2. 📜 History & Inspection (SQLite DB Browser & CSV/JSON Exporters)
3. ℹ️ Design System & Specs (System Metadata & Architecture Overview)
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st

from src.config import settings
from src.db.models import Attempt, Run
from src.db.session import create_tables, get_session
from src.graph.build_graph import build_graph
from src.graph.state import initial_state
from src.logging.run_logger import (
    create_run,
    explain_run_with_llm,
    finalize_run,
    get_run_with_attempts,
    log_attempt,
)
from src.ui.styles import apply_custom_styles

# ── Page Config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Loopwright — Self-Correcting Agent",
    page_icon="🔄",
    layout="wide",
    initial_sidebar_state="expanded",
)

apply_custom_styles()
create_tables()

# ── Session State Initialization ─────────────────────────────────────────────
if "current_run_id" not in st.session_state:
    st.session_state.current_run_id = None
if "attempts_history" not in st.session_state:
    st.session_state.attempts_history = []
if "is_running" not in st.session_state:
    st.session_state.is_running = False
if "final_state" not in st.session_state:
    st.session_state.final_state = None


# ── Sidebar Controls ──────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### 🔄 Loopwright Panel")
    st.caption("Self-Correcting Code Generation Agent")
    st.divider()

    st.markdown("#### ⚙️ Execution Controls (LW-015)")
    max_retries_override = st.slider(
        "Max Retries Ceiling",
        min_value=1,
        max_value=10,
        value=settings.MAX_RETRIES,
        help="Hard ceiling on generator attempts.",
    )

    feedback_window_override = st.slider(
        "Feedback Window Size",
        min_value=1,
        max_value=5,
        value=settings.FEEDBACK_WINDOW,
        help="Number of previous feedback items sent to generator.",
    )

    target_language = st.selectbox(
        "Target Language (LW-016)",
        options=["python", "json", "javascript"],
        index=0,
        help="Language for deterministic syntax validation.",
    )

    st.divider()

    st.markdown("#### 📡 System Status")
    st.markdown(f"**Provider:** `{settings.LLM_PROVIDER.value}`")
    st.markdown(f"**Generator:** `{settings.GENERATOR_MODEL}`")
    st.markdown(f"**Evaluator:** `{settings.EVALUATOR_MODEL}`")
    st.markdown(f"**Database:** `SQLite (WAL mode)`")

    st.divider()
    st.caption("Loopwright v1.0.0 · LangGraph 1.2.10")


# ── Header ───────────────────────────────────────────────────────────────────
st.markdown(
    """
    <div class="header-container">
        <div>
            <div class="header-title">🔄 Loopwright — Flight Recorder</div>
            <div class="header-subtitle">Stateful Agentic Code Generation & Self-Correction Inspector</div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)


# ── Main Tabs ─────────────────────────────────────────────────────────────────
tab_run, tab_history, tab_about = st.tabs(["⚡ Run Agent", "📜 History & Inspector", "ℹ️ System Info"])


# ─────────────────────────────────────────────────────────────────────────────
# TAB 1: RUN AGENT (LIVE FLIGHT RECORDER)
# ─────────────────────────────────────────────────────────────────────────────
with tab_run:
    st.markdown("### 📝 Enter Prompt")
    default_prompt = "Write a Python function called `flatten(lst)` that flattens arbitrarily nested lists."
    prompt_input = st.text_area(
        "Describe the script to generate and self-correct:",
        value=default_prompt,
        height=100,
        placeholder="e.g. Write a thread-safe RingBuffer class with type hints and edge case assertions...",
    )

    col_btn, col_info = st.columns([1, 4])
    with col_btn:
        start_button = st.button("⚡ GENERATE & SELF-CORRECT", disabled=st.session_state.is_running)

    if start_button:
        if not prompt_input.strip():
            st.error("Prompt cannot be empty!")
        else:
            st.session_state.is_running = True
            st.session_state.attempts_history = []
            st.session_state.final_state = None

            # Temporarily apply overrides
            original_max = settings.MAX_RETRIES
            original_window = settings.FEEDBACK_WINDOW
            settings.MAX_RETRIES = max_retries_override
            settings.FEEDBACK_WINDOW = feedback_window_override

            run_id = create_run(prompt_input)
            st.session_state.current_run_id = run_id

            graph = build_graph()
            state = initial_state(prompt_input, target_language=target_language)

            live_container = st.container()

            # Stream execution
            attempt_num = 0
            partial_state = dict(state)
            current_attempt_data = {}

            with live_container:
                st.info("🔄 Running self-correction graph...")
                progress_placeholder = st.empty()

                for chunk in graph.stream(state, stream_mode="updates"):
                    for node_name, node_output in chunk.items():
                        # Update partial state
                        for k, v in node_output.items():
                            if k == "feedback_history" and isinstance(v, list):
                                existing = partial_state.get("feedback_history", [])
                                partial_state["feedback_history"] = existing + v
                            else:
                                partial_state[k] = v

                        if node_name == "generator":
                            attempt_num += 1
                            current_attempt_data = {
                                "attempt_number": attempt_num,
                                "generated_code": node_output.get("current_output", ""),
                                "feedback_window": node_output.get("_feedback_window_sent", []),
                                "tokens": node_output.get("generator_tokens_sent", 0),
                                "syntax_valid": None,
                                "syntax_error": None,
                                "evaluator_ran": False,
                                "evaluator_status": None,
                                "evaluator_feedback": None,
                            }

                        elif node_name == "syntax_checker":
                            current_attempt_data["syntax_valid"] = node_output.get("syntax_valid")
                            current_attempt_data["syntax_error"] = node_output.get("syntax_error")
                            current_attempt_data["evaluator_ran"] = False

                            # If syntax invalid, log attempt to DB & history UI
                            if current_attempt_data["syntax_valid"] is False:
                                att_id = log_attempt(
                                    run_id=run_id,
                                    attempt_number=attempt_num,
                                    feedback_window_sent=current_attempt_data.get("feedback_window", []),
                                    generated_code=current_attempt_data.get("generated_code"),
                                    syntax_valid=False,
                                    syntax_error=current_attempt_data.get("syntax_error"),
                                    evaluator_ran=False,
                                    evaluator_status=None,
                                    evaluator_feedback=None,
                                    generator_tokens_sent=current_attempt_data.get("tokens"),
                                )
                                current_attempt_data["id"] = att_id
                                st.session_state.attempts_history.append(dict(current_attempt_data))

                        elif node_name == "evaluator":
                            current_attempt_data["evaluator_ran"] = True
                            current_attempt_data["evaluator_status"] = node_output.get("evaluator_status")
                            current_attempt_data["evaluator_feedback"] = node_output.get("evaluator_feedback")

                            att_id = log_attempt(
                                run_id=run_id,
                                attempt_number=attempt_num,
                                feedback_window_sent=current_attempt_data.get("feedback_window", []),
                                generated_code=current_attempt_data.get("generated_code"),
                                syntax_valid=current_attempt_data.get("syntax_valid"),
                                syntax_error=current_attempt_data.get("syntax_error"),
                                evaluator_ran=True,
                                evaluator_status=current_attempt_data.get("evaluator_status"),
                                evaluator_feedback=current_attempt_data.get("evaluator_feedback"),
                                generator_tokens_sent=current_attempt_data.get("tokens"),
                            )
                            current_attempt_data["id"] = att_id
                            st.session_state.attempts_history.append(dict(current_attempt_data))

            # Finalize run
            st.session_state.final_state = partial_state
            final_status = partial_state.get("final_status", "BEST_EFFORT")
            final_code = partial_state.get("current_output", "")

            finalize_run(
                run_id=run_id,
                final_status=final_status,
                total_attempts=attempt_num,
                final_code=final_code,
            )

            # Restore settings
            settings.MAX_RETRIES = original_max
            settings.FEEDBACK_WINDOW = original_window
            st.session_state.is_running = False
            st.rerun()

    # Render Execution Results & Flight Recorder Rail
    if st.session_state.attempts_history:
        st.divider()

        # Render Final Status Banner
        final_status = st.session_state.final_state.get("final_status", "BEST_EFFORT") if st.session_state.final_state else "PASS"
        if final_status == "PASS":
            st.markdown(
                """
                <div class="verdict-banner-pass">
                    ✅ PASSED EVALUATION — Generated code successfully passed syntax check & LLM judge review.
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f"""
                <div class="verdict-banner-best-effort">
                    ⚠️ BEST EFFORT — Did not pass evaluation after {len(st.session_state.attempts_history)} attempts. Result is labeled BEST_EFFORT, not PASS.
                </div>
                """,
                unsafe_allow_html=True,
            )

        # 2-Column Instrument Layout (Ledger Rail + Attempt Detail)
        col_rail, col_detail = st.columns([1, 2])

        with col_rail:
            st.markdown("#### 📜 Attempt Ledger")
            selected_attempt_idx = st.radio(
                "Select attempt to inspect:",
                options=range(len(st.session_state.attempts_history)),
                format_func=lambda i: f"ATTEMPT {st.session_state.attempts_history[i]['attempt_number']:02d} · "
                                     f"{st.session_state.attempts_history[i]['evaluator_status'] or ('SYNTAX FAIL' if st.session_state.attempts_history[i]['syntax_valid'] is False else 'RUNNING')} · "
                                     f"{st.session_state.attempts_history[i].get('tokens', 0):,} tokens",
                index=len(st.session_state.attempts_history) - 1,
            )

        with col_detail:
            selected_att = st.session_state.attempts_history[selected_attempt_idx]
            st.markdown(f"#### 🔍 Attempt {selected_att['attempt_number']:02d} Detail")

            # Metadata Row (LW-014 Token Accounting)
            tokens_val = selected_att.get("tokens") or 0
            syntax_str = "VALID" if selected_att.get("syntax_valid") else "INVALID"
            eval_str = selected_att.get("evaluator_status") or "SKIPPED"

            st.markdown(
                f"""
                <div class="attempt-meta">
                    <span>ATTEMPT: {selected_att['attempt_number']:02d}</span>
                    <span>TOKENS BILLED: <strong>{tokens_val:,}</strong></span>
                    <span>SYNTAX: <strong>{syntax_str}</strong></span>
                    <span>EVALUATOR: <span class="status-pill-{'pass' if eval_str=='PASS' else 'fail'}">{eval_str}</span></span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Code Output Block
            st.markdown("**Generated Code:**")
            st.code(selected_att.get("generated_code", ""), language=target_language)

            # Syntax & Evaluator Feedback
            if selected_att.get("syntax_valid") is False:
                st.error(f"Syntax Error: {selected_att.get('syntax_error')}")

            if selected_att.get("evaluator_feedback"):
                if selected_att.get("evaluator_status") == "PASS":
                    st.success(f"Evaluator Verdict: PASS\n\n{selected_att.get('evaluator_feedback')}")
                else:
                    st.warning(f"Evaluator Verdict: FAIL\n\n{selected_att.get('evaluator_feedback')}")

        st.divider()

        # LW-017 Post-Run "Explain the Run" Follow-up
        st.markdown("#### 💬 Post-Run Follow-Up (LW-017)")
        st.caption("Ask questions about this run grounded in the stored DB history.")

        question_input = st.text_input("Ask why an attempt failed or how the code was modified:")
        if st.button("Ask Follow-Up") and question_input:
            with st.spinner("Analyzing stored run history with LLM..."):
                run_id = st.session_state.current_run_id
                explanation = explain_run_with_llm(run_id, question_input)
                st.markdown("##### 🤖 Agent Explanation:")
                st.info(explanation)


# ─────────────────────────────────────────────────────────────────────────────
# TAB 2: HISTORY & INSPECTOR
# ─────────────────────────────────────────────────────────────────────────────
with tab_history:
    st.markdown("### 📜 Run History & Database Inspector (LW-016)")

    with get_session() as session:
        runs = session.query(Run).order_by(Run.id.desc()).all()
        runs_data = [
            {
                "Run ID": r.id,
                "Prompt": r.prompt[:60] + "..." if len(r.prompt) > 60 else r.prompt,
                "Status": r.final_status,
                "Attempts": r.total_attempts,
                "Generator": r.generator_model,
                "Created At": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "",
            }
            for r in runs
        ]

    if not runs_data:
        st.info("No runs found in database yet. Run the agent in Tab 1 to record history!")
    else:
        df_runs = pd.DataFrame(runs_data)
        st.dataframe(df_runs, width="stretch")

        selected_run_id = st.selectbox(
            "Select Run ID to Inspect:",
            options=[r["Run ID"] for r in runs_data],
        )

        if selected_run_id:
            run_details = get_run_with_attempts(selected_run_id)
            if run_details:
                st.markdown(f"#### 🔍 Inspection for Run #{selected_run_id}")
                st.markdown(f"**Prompt:** {run_details['prompt']}")
                st.markdown(f"**Final Status:** `{run_details['final_status']}` | **Total Attempts:** `{run_details['total_attempts']}`")

                st.markdown("##### Attempts Breakdown")
                df_att = pd.DataFrame(run_details["attempts"])
                if not df_att.empty:
                    cols_to_show = ["attempt_number", "syntax_valid", "evaluator_ran", "evaluator_status", "generator_tokens_sent", "evaluator_feedback"]
                    st.dataframe(df_att[cols_to_show], width="stretch")


                col_exp1, col_exp2 = st.columns(2)
                with col_exp1:
                    st.download_button(
                        label="📥 Export Run Data (JSON)",
                        data=json.dumps(run_details, indent=2),
                        file_name=f"loopwright_run_{selected_run_id}.json",
                        mime="application/json",
                    )
                with col_exp2:
                    if not df_att.empty:
                        csv_data = df_att.to_csv(index=False)
                        st.download_button(
                            label="📥 Export Attempts (CSV)",
                            data=csv_data,
                            file_name=f"loopwright_attempts_{selected_run_id}.csv",
                            mime="text/csv",
                        )


# ─────────────────────────────────────────────────────────────────────────────
# TAB 3: SYSTEM INFO
# ─────────────────────────────────────────────────────────────────────────────
with tab_about:
    st.markdown("### ℹ️ Architecture & Design System")
    st.markdown(
        """
        - **Core Topology:** Generator → Syntax Checker (`ast.parse`) → Evaluator (`LLM judge`)
        - **State Machine:** LangGraph 1.2.10 with custom append-only `_append_feedback` reducer
        - **Cost Efficiency:** `[-FEEDBACK_WINDOW:]` slice filtering maintains flat token growth across retries
        - **Database:** Local SQLite database with SQLAlchemy ORM (`runs` & `attempts` tables)
        - **Fail-Fast Config:** Pydantic-settings environment validation
        """
    )
    st.divider()
    st.markdown("#### Multi-Language Support (LW-016)")
    st.markdown("Supported syntax checking dispatchers: `python`, `json`, `javascript`.")
