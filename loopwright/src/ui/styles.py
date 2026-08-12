"""
src/ui/styles.py
─────────────────────────────────────────────────────────────────────────────
CSS & Design System injection for Loopwright's "Flight Recorder" UI.

Follows Frontend Specification §1:
- Color Tokens: #14171C (base), #1C2028 (surface), #232833 (surface raised),
  #E8A33D (amber signal), #4FAE6D (pass green), #D96C6C (fail red).
- Typography: JetBrains Mono for code/data, sans-serif for UI chrome.
- Layout: Instrument panel with ledger cards, status stripes, monospace badges.
─────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import streamlit as st

CUSTOM_CSS = """
<style>
/* Import Google Fonts: JetBrains Mono & Inter */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap');

/* Color Variables */
:root {
    --bg-base: #14171C;
    --bg-surface: #1C2028;
    --bg-surface-raised: #232833;
    --border-default: #2A2F3A;
    --border-focus: #E8A33D;
    --text-primary: #E7E9EE;
    --text-secondary: #8B92A3;
    --text-tertiary: #5B6272;
    --signal-amber: #E8A33D;
    --status-pass: #4FAE6D;
    --status-fail: #D96C6C;
    --status-pending: #5B6272;
}

/* Global App Container Override */
.stApp {
    background-color: var(--bg-base);
    color: var(--text-primary);
    font-family: 'Inter', system-ui, -apple-system, sans-serif;
}

/* Main Headers */
h1, h2, h3, h4, h5, h6 {
    font-family: 'Inter', sans-serif !important;
    color: var(--text-primary) !important;
    font-weight: 600 !important;
}

.mono-font {
    font-family: 'JetBrains Mono', monospace !important;
}

/* Flight Recorder Header Banner */
.header-container {
    background-color: var(--bg-surface);
    border: 1px solid var(--border-default);
    border-radius: 8px;
    padding: 16px 24px;
    margin-bottom: 24px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.header-title {
    font-size: 24px;
    font-weight: 700;
    color: var(--text-primary);
    margin: 0;
    display: flex;
    align-items: center;
    gap: 12px;
}

.header-subtitle {
    font-family: 'JetBrains Mono', monospace;
    font-size: 12px;
    color: var(--text-secondary);
    margin-top: 4px;
}

/* Attempt Ledger Card */
.attempt-card {
    background-color: var(--bg-surface);
    border: 1px solid var(--border-default);
    border-radius: 6px;
    padding: 16px;
    margin-bottom: 16px;
    position: relative;
}

.attempt-card-pass {
    border-left: 5px solid var(--status-pass) !important;
}

.attempt-card-fail {
    border-left: 5px solid var(--status-fail) !important;
}

.attempt-card-pending {
    border-left: 5px solid var(--status-pending) !important;
}

/* Metadata Row */
.attempt-meta {
    font-family: 'JetBrains Mono', monospace;
    font-size: 12px;
    color: var(--text-secondary);
    display: flex;
    gap: 16px;
    align-items: center;
    margin-bottom: 12px;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--border-default);
}

.status-pill-pass {
    background-color: rgba(79, 174, 109, 0.15);
    color: var(--status-pass);
    padding: 2px 8px;
    border-radius: 4px;
    font-weight: 600;
}

.status-pill-fail {
    background-color: rgba(217, 108, 108, 0.15);
    color: var(--status-fail);
    padding: 2px 8px;
    border-radius: 4px;
    font-weight: 600;
}

/* Verdict Banners */
.verdict-banner-pass {
    background-color: rgba(79, 174, 109, 0.12);
    border: 1px solid var(--status-pass);
    color: #8ce4a7;
    border-radius: 6px;
    padding: 16px 20px;
    margin: 20px 0;
    font-size: 16px;
    font-weight: 600;
}

.verdict-banner-best-effort {
    background-color: rgba(232, 163, 61, 0.12);
    border: 1px solid var(--signal-amber);
    color: #f7ce8f;
    border-radius: 6px;
    padding: 16px 20px;
    margin: 20px 0;
    font-size: 16px;
    font-weight: 600;
}

/* Streamlit Inputs Customization */
.stTextArea textarea {
    background-color: var(--bg-surface) !important;
    border: 1px solid var(--border-default) !important;
    color: var(--text-primary) !important;
    font-family: 'Inter', sans-serif !important;
    border-radius: 6px !important;
}

.stTextArea textarea:focus {
    border-color: var(--border-focus) !important;
    box-shadow: 0 0 0 1px var(--border-focus) !important;
}

.stButton > button {
    background-color: var(--signal-amber) !important;
    color: #14171C !important;
    font-family: 'Inter', sans-serif !important;
    font-weight: 700 !important;
    font-size: 13px !important;
    letter-spacing: 0.04em !important;
    text-transform: uppercase !important;
    border: none !important;
    border-radius: 6px !important;
    padding: 10px 24px !important;
    transition: all 0.15s ease-in-out !important;
}

.stButton > button:hover {
    background-color: #f0b152 !important;
    box-shadow: 0 0 12px rgba(232, 163, 61, 0.3) !important;
}

/* Code Blocks */
.stCode {
    background-color: #0F1217 !important;
    border: 1px solid var(--border-default) !important;
    border-radius: 6px !important;
}

/* Streamlit Sidebar */
section[data-testid="stSidebar"] {
    background-color: var(--bg-surface) !important;
    border-right: 1px solid var(--border-default) !important;
}
</style>
"""


def apply_custom_styles() -> None:
    """Inject custom CSS rules into Streamlit app."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
