"""Golden Hour Bid — Golden Hour City visual theme (exact match to Golden Hour Intel) and Visk on Watch chip."""

from __future__ import annotations

import html
from pathlib import Path

import streamlit as st

APP_DIR = Path(__file__).resolve().parent.parent
THEME_DIR = APP_DIR / "static" / "golden-hour-intel-theme"
THEME_STATIC_URL = "/app/static/golden-hour-intel-theme"


def get_active_theme_mode() -> str:
    """Return active theme mode ('dark' default, or 'light')."""
    mode = st.session_state.get("ghb_theme_mode", "dark")
    return "light" if mode == "light" else "dark"


def apply_golden_hour_bid_theme(
    visk_avatar_url: str | None = None,
    *,
    visk_note: str = "Overlook quiet • Deadlines synced",
    mode: str | None = None,
    opp_count: int = 0,
    urgent_count: int = 0,
    workspace_id: str = "default",
    show_hero: bool = True,
) -> None:
    """Inject the exact Golden Hour Intel (Golden Hour City) CSS, hero banner, and Visk on Watch sidebar chip."""
    active_mode = mode or get_active_theme_mode()
    is_light = active_mode == "light"

    css_file = THEME_DIR / "theme.css"
    base_theme_css = ""
    if css_file.exists():
        raw_css = css_file.read_text(encoding="utf-8", errors="replace")
        base_theme_css = (
            raw_css.replace('url("./fonts/', f'url("{THEME_STATIC_URL}/fonts/')
            .replace('url("./art/', f'url("{THEME_STATIC_URL}/art/')
        )

    bg_art_file = "golden-hour-bid-promenade.jpeg"
    pattern_file = "golden-hour-intel-pattern-tile-light.svg" if is_light else "golden-hour-intel-pattern-tile.svg"

    mode_root_overrides = (
        f"""
        :root {{
            color-scheme: light;
            --ghi-bg:            #FBF6EA;
            --ghi-bg-elevated:   #FFFDF7;
            --ghi-surface:       #FFFFFF;
            --ghi-surface-2:     #F3EAD6;
            --ghi-surface-glass: rgba(255, 253, 247, 0.88);
            --ghi-border:        rgba(122, 84, 16, 0.24);
            --ghi-border-strong: rgba(122, 84, 16, 0.48);
            --ghi-text:          #1C1830;
            --ghi-muted:         #5E5670;
            --ghi-primary:       #7A5410;
            --ghi-primary-hover: #5F400A;
            --ghi-on-primary:    #FFF9EC;
            --ghi-on-gold:       #1A1206;
            --ghi-accent:        #5B3FB0;
            --ghi-accent-hover:  #4A3196;
            --ghi-on-accent:     #FFFFFF;
            --ghi-success:       #0B6E5E;
            --ghi-warning:       #8A4B00;
            --ghi-danger:        #B4232A;
            --ghi-focus:         #5B3FB0;
            --ghi-link:          #7A5410;
            --ghi-gradient-gold: linear-gradient(135deg, #F6D98A 0%, #E2B450 45%, #B8862A 75%, #E2B450 100%);
            --ghi-gradient-gold-text: linear-gradient(180deg, #9A6E1C 0%, #7A5410 55%, #5F400A 100%);
            --ghi-gradient-hero-overlay: linear-gradient(90deg, rgba(251,246,234,0.96) 0%, rgba(251,246,234,0.84) 44%, rgba(251,246,234,0.28) 76%, rgba(251,246,234,0.44) 100%);
            --ghi-shadow-sm: 0 1px 2px rgba(60,40,10,0.10);
            --ghi-shadow-md: 0 8px 24px rgba(60,40,10,0.12);
            --ghi-shadow-lg: 0 24px 60px rgba(60,40,10,0.16);
            --ghi-glow-gold: 0 0 0 1px rgba(184,134,42,0.40), 0 6px 22px rgba(184,134,42,0.22);
            --ghi-app-bg-image: url("{THEME_STATIC_URL}/art/{bg_art_file}");
            --ghi-app-bg-opacity: 0.34;
            --ghi-app-scrim: linear-gradient(180deg, rgba(251,246,234,0.78) 0%, rgba(251,246,234,0.70) 48%, rgba(251,246,234,0.82) 100%);
            --ghi-pattern-image: url("{THEME_STATIC_URL}/art/{pattern_file}");
        }}
        """
        if is_light
        else f"""
        :root {{
            color-scheme: dark;
            --ghi-app-bg-image: url("{THEME_STATIC_URL}/art/{bg_art_file}");
            --ghi-app-bg-opacity: 0.42;
            --ghi-app-scrim: linear-gradient(180deg, rgba(11,10,26,0.74) 0%, rgba(11,10,26,0.66) 50%, rgba(11,10,26,0.80) 100%);
            --ghi-pattern-image: url("{THEME_STATIC_URL}/art/{pattern_file}");
        }}
        """
    )

    streamlit_bridge_css = """
    /* ---------- Golden Hour City x Streamlit Bridge (Exact GHI Match) ---------- */
    html, body, [data-testid="stAppViewContainer"], .stApp {
        font-family: var(--ghi-font-ui) !important;
        color: var(--ghi-text) !important;
        background-color: var(--ghi-bg) !important;
    }

    [data-testid="stAppViewContainer"] {
        position: relative;
        isolation: isolate;
    }
    [data-testid="stAppViewContainer"]::before {
        content: "";
        position: fixed;
        inset: 0;
        z-index: 0;
        background-image: var(--ghi-app-bg-image);
        background-size: cover;
        background-position: center 65%;
        background-attachment: fixed;
        opacity: var(--ghi-app-bg-opacity);
        pointer-events: none;
    }
    [data-testid="stAppViewContainer"]::after {
        content: "";
        position: fixed;
        inset: 0;
        z-index: 0;
        background:
            radial-gradient(60% 45% at 85% -5%, rgba(242,193,78,0.14), transparent 70%),
            radial-gradient(50% 40% at 0% 100%, rgba(139,108,255,0.12), transparent 70%),
            var(--ghi-app-scrim);
        pointer-events: none;
    }
    [data-testid="stAppViewContainer"] > .main,
    [data-testid="stAppViewContainer"] .block-container {
        position: relative;
        z-index: 1;
    }

    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2.75rem;
    }

    /* Top header bar */
    [data-testid="stHeader"] {
        background: var(--ghi-surface-glass) !important;
        backdrop-filter: blur(16px) saturate(1.2);
        -webkit-backdrop-filter: blur(16px) saturate(1.2);
        border-bottom: 1px solid var(--ghi-border);
    }

    /* Sidebar */
    [data-testid="stSidebar"] {
        background: var(--ghi-surface) !important;
        border-right: 1px solid var(--ghi-border) !important;
    }
    section[data-testid="stSidebar"] > div:first-child,
    section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
        overflow-y: auto !important;
        overflow-x: hidden !important;
        max-height: 100vh !important;
        height: 100vh !important;
        padding-bottom: 2.5rem !important;
    }
    [data-testid="stSidebar"] * {
        color: var(--ghi-text);
    }
    [data-testid="stSidebar"] .stCaption,
    [data-testid="stSidebar"] small {
        color: var(--ghi-muted) !important;
    }
    [data-testid="stSidebarNavLink"][aria-current="page"] {
        background: color-mix(in srgb, var(--ghi-primary) 14%, transparent) !important;
        border: 1px solid var(--ghi-border-strong) !important;
        border-radius: var(--ghi-radius-sm) !important;
    }
    [data-testid="stSidebarNavLink"][aria-current="page"] span {
        color: var(--ghi-primary) !important;
        font-weight: 600 !important;
    }

    /* Headings & typography */
    h1, h2, h3 {
        font-family: var(--ghi-font-display) !important;
        letter-spacing: var(--ghi-tracking-display) !important;
        color: var(--ghi-text) !important;
    }
    h4, h5 {
        font-family: var(--ghi-font-display) !important;
        letter-spacing: 0.05em !important;
        color: var(--ghi-primary) !important;
    }
    code, pre {
        font-family: var(--ghi-font-mono) !important;
    }
    a {
        color: var(--ghi-link) !important;
    }
    .stCaption, [data-testid="stCaptionContainer"] {
        color: var(--ghi-muted) !important;
    }

    /* Bordered cards / containers (frosted legibility over promenade scrim) */
    [data-testid="stVerticalBlockBorderWrapper"] {
        background: color-mix(in srgb, var(--ghi-surface) 94%, transparent) !important;
        backdrop-filter: blur(8px) saturate(1.1);
        -webkit-backdrop-filter: blur(8px) saturate(1.1);
        border-color: var(--ghi-border) !important;
        border-radius: var(--ghi-radius-lg) !important;
        box-shadow: var(--ghi-shadow-md) !important;
    }

    /* Metric cards */
    [data-testid="stMetric"] {
        position: relative;
        background: var(--ghi-surface) !important;
        border: 1px solid var(--ghi-border) !important;
        border-radius: var(--ghi-radius-lg) !important;
        padding: 1rem 1.15rem !important;
        box-shadow: var(--ghi-shadow-md) !important;
        overflow: hidden;
    }
    [data-testid="stMetric"]::before {
        content: "";
        position: absolute;
        left: 16px;
        right: 16px;
        top: 0;
        height: 2px;
        background: linear-gradient(90deg, transparent, var(--ghi-primary), transparent);
    }
    [data-testid="stMetricLabel"] {
        font-family: var(--ghi-font-ui) !important;
        font-size: 0.72rem !important;
        letter-spacing: 0.14em !important;
        text-transform: uppercase !important;
        color: var(--ghi-muted) !important;
        font-weight: 600 !important;
    }
    [data-testid="stMetricValue"] {
        font-family: var(--ghi-font-display) !important;
        font-size: 1.75rem !important;
        font-weight: 700 !important;
        color: var(--ghi-text) !important;
        letter-spacing: 0.02em !important;
        font-variant-numeric: tabular-nums;
    }
    [data-testid="stMetricDelta"] {
        font-family: var(--ghi-font-mono) !important;
        font-size: 0.76rem !important;
        color: var(--ghi-success) !important;
    }

    /* Buttons */
    .stButton > button,
    .stDownloadButton > button,
    .stFormSubmitButton > button {
        font-family: var(--ghi-font-ui) !important;
        font-weight: 600 !important;
        border-radius: var(--ghi-radius-sm) !important;
        border: 1px solid var(--ghi-border) !important;
        background: var(--ghi-surface-2) !important;
        color: var(--ghi-text) !important;
        transition: transform 180ms ease, box-shadow 180ms ease, border-color 180ms ease !important;
    }
    .stButton > button:hover,
    .stDownloadButton > button:hover,
    .stFormSubmitButton > button:hover {
        transform: translateY(-1px);
        border-color: var(--ghi-border-strong) !important;
        box-shadow: var(--ghi-shadow-md) !important;
    }
    .stButton > button[kind="primary"],
    .stFormSubmitButton > button[kind="primary"],
    .stButton > button[data-testid="stBaseButton-primary"],
    .stFormSubmitButton > button[data-testid="stBaseButton-primaryFormSubmit"] {
        background-image: var(--ghi-gradient-gold) !important;
        background-color: var(--ghi-primary) !important;
        color: var(--ghi-on-gold) !important;
        border: 1px solid transparent !important;
        box-shadow: var(--ghi-glow-gold) !important;
    }
    .stButton > button[kind="primary"] *,
    .stFormSubmitButton > button[kind="primary"] *,
    .stButton > button[data-testid="stBaseButton-primary"] *,
    .stFormSubmitButton > button[data-testid="stBaseButton-primaryFormSubmit"] * {
        color: var(--ghi-on-gold) !important;
    }

    /* Inputs, forms, expanders, segmented controls */
    [data-testid="stForm"] {
        background: var(--ghi-surface) !important;
        border: 1px solid var(--ghi-border) !important;
        border-radius: var(--ghi-radius-lg) !important;
        padding: 1.25rem !important;
        box-shadow: var(--ghi-shadow-md) !important;
    }
    [data-testid="stExpander"] {
        background: var(--ghi-surface) !important;
        border: 1px solid var(--ghi-border) !important;
        border-radius: var(--ghi-radius-md) !important;
    }
    .stTextInput input,
    .stTextArea textarea,
    .stNumberInput input,
    [data-baseweb="select"] > div {
        background-color: var(--ghi-bg-elevated) !important;
        color: var(--ghi-text) !important;
        border-color: var(--ghi-border) !important;
        border-radius: var(--ghi-radius-sm) !important;
    }
    .stTextInput label,
    .stTextArea label,
    .stSelectbox label,
    .stMultiSelect label,
    .stSlider label,
    .stNumberInput label,
    .stRadio label,
    .stCheckbox label {
        color: var(--ghi-text) !important;
        font-weight: 500 !important;
    }

    /* DataFrames */
    [data-testid="stDataFrame"] {
        border: 1px solid var(--ghi-border) !important;
        border-radius: var(--ghi-radius-md) !important;
        overflow: hidden;
        box-shadow: var(--ghi-shadow-sm);
    }

    /* Hero banner (exact GHI Golden Hour City banner with Visk on terrace) */
    .ghi-hero-banner {
        position: relative;
        overflow: hidden;
        border-radius: var(--ghi-radius-xl);
        border: 1px solid var(--ghi-border-strong);
        min-height: 225px;
        display: flex;
        align-items: center;
        margin-bottom: 1.15rem;
        box-shadow: var(--ghi-shadow-lg);
        isolation: isolate;
        background: var(--ghi-surface);
    }
    .ghi-hero-banner .ghi-hero-bg {
        position: absolute;
        inset: 0;
        z-index: -2;
        width: 100%;
        height: 100%;
        object-fit: cover;
        object-position: center 68%;
    }
    .ghi-hero-banner::before {
        content: "";
        position: absolute;
        inset: 0;
        z-index: -1;
        background: var(--ghi-gradient-hero-overlay);
    }
    .ghi-hero-banner::after {
        content: "";
        position: absolute;
        inset: 0;
        z-index: -1;
        background: linear-gradient(180deg, transparent 58%, color-mix(in srgb, var(--ghi-bg) 78%, transparent));
    }
    .ghi-hero-inner {
        padding: 1.65rem 2.2rem;
        max-width: 720px;
    }
    .ghi-hero-eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 0.45rem;
        font-family: var(--ghi-font-ui);
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.2em;
        text-transform: uppercase;
        color: var(--ghi-primary);
        margin-bottom: 0.45rem;
    }
    .ghi-hero-title {
        font-family: var(--ghi-font-display) !important;
        font-size: clamp(1.9rem, 3.2vw, 2.8rem) !important;
        font-weight: 700 !important;
        letter-spacing: 0.08em !important;
        line-height: 1.08 !important;
        margin: 0 0 0.55rem 0 !important;
        text-transform: uppercase;
        background: var(--ghi-gradient-gold-text);
        -webkit-background-clip: text;
        background-clip: text;
        color: transparent !important;
    }
    .ghi-hero-sub {
        margin: 0 0 0.95rem 0;
        font-size: 0.95rem;
        color: var(--ghi-text);
        opacity: 0.92;
        line-height: 1.5;
    }
    .ghi-hero-pills {
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem;
    }

    /* Visk on Watch sidebar chip (GHI surface + metallic gold portrait ring) */
    .visk-chip {
        display: flex;
        align-items: center;
        gap: 11px;
        padding: 10px 12px;
        border-radius: var(--ghi-radius-md);
        background: var(--ghi-surface-2);
        border: 1px solid var(--ghi-border-strong);
        box-shadow: var(--ghi-shadow-sm);
        margin-bottom: 0.45rem;
    }
    .visk-avatar-img {
        width: 44px;
        height: 44px;
        border-radius: 999px;
        object-fit: cover;
        object-position: center 20%;
        border: 2px solid var(--ghi-primary);
        box-shadow: 0 0 14px color-mix(in srgb, var(--ghi-primary) 42%, transparent);
        flex-shrink: 0;
    }
    .visk-name {
        font-family: var(--ghi-font-display);
        font-size: 0.84rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        color: var(--ghi-primary);
        line-height: 1.15;
    }
    .visk-note {
        font-family: var(--ghi-font-ui);
        font-size: 0.74rem;
        color: var(--ghi-muted);
        line-height: 1.25;
        margin-top: 2px;
    }
    @media print { .visk-chip { display: none !important; } }
    """

    st.markdown(
        f"<style>{base_theme_css}\n{mode_root_overrides}\n{streamlit_bridge_css}</style>",
        unsafe_allow_html=True,
    )

    if show_hero:
        safe_ws = html.escape(workspace_id)
        opp_badge = f"{opp_count} Tracked Notices" if opp_count else "Live Capture Radar"
        urgent_badge = f"{urgent_count} Closing &lt;14d" if urgent_count else "Deadlines Synced"
        st.markdown(
            f"""
            <div class="ghi-hero-banner">
                <img class="ghi-hero-bg" src="{THEME_STATIC_URL}/art/{bg_art_file}" alt="Golden Hour City" />
                <div class="ghi-hero-inner">
                    <div class="ghi-hero-eyebrow">
                        <span class="ghi-leaf ghi-leaf-sm" aria-hidden="true"></span>
                        CAPTURE RADAR &middot; RFP SHREDDING &middot; TEAMING COMPLIANCE &middot; PROPOSAL STUDIO
                    </div>
                    <h1 class="ghi-hero-title">Golden Hour Bid</h1>
                    <p class="ghi-hero-sub">
                        Federal GovCon capture intelligence, weighted Bid/No-Bid &amp; wrap-rate PTW modeling, deterministic RFP shredding, FAR 52.219-14 teaming verification, and watermarked proposal briefs.
                    </p>
                    <div class="ghi-hero-pills">
                        <span class="ghi-badge ghi-badge-gold">{opp_badge}</span>
                        <span class="ghi-badge ghi-badge-purple">{urgent_badge}</span>
                        <span class="ghi-badge ghi-badge-success">FAR 52.219-14 &amp; CPARS Engine</span>
                        <span class="ghi-badge ghi-badge-gold">Workspace: {safe_ws}</span>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    safe_note = html.escape(visk_note)
    if visk_avatar_url:
        safe_url = html.escape(visk_avatar_url, quote=True)
        visk_media = f'<img src="{safe_url}" alt="Visk" class="visk-avatar-img" />'
    else:
        visk_media = (
            f'<img src="{THEME_STATIC_URL}/art/visk_default.png" alt="Visk" class="visk-avatar-img" />'
        )

    with st.sidebar:
        st.markdown(
            f"""
            <div class="visk-chip">
                {visk_media}
                <div>
                    <div class="visk-name">Visk on Watch</div>
                    <div class="visk-note">{safe_note}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
