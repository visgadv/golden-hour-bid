"""Golden Hour Studio — Orbital & Civil Command custom visual theme and Visk watch chip."""

from __future__ import annotations

import html

import streamlit as st


def apply_golden_hour_bid_theme(
    visk_avatar_url: str | None = None,
    *,
    visk_note: str = "Overlook quiet • Deadlines synced",
) -> None:
    """Apply the Golden Hour twilight gradient, hero banner, and Visk on Watch sidebar chip."""
    safe_note = html.escape(visk_note)
    if visk_avatar_url:
        safe_url = html.escape(visk_avatar_url, quote=True)
        visk_media = (
            f'<img src="{safe_url}" alt="Visk" '
            'style="width:34px;height:34px;border-radius:999px;object-fit:cover;'
            'border:1.5px solid rgba(251,191,36,0.7);" />'
        )
    else:
        visk_media = (
            '<div aria-hidden="true" style="width:34px;height:34px;border-radius:999px;display:grid;'
            'place-items:center;background:rgba(251,191,36,0.18);'
            'border:1.5px solid rgba(251,191,36,0.65);font-size:16px;">🐾</div>'
        )

    st.html(
        """
        <style>
          .stApp {
            background:
              radial-gradient(circle at 78% 12%, rgba(251, 146, 60, 0.26), transparent 36%),
              radial-gradient(circle at 65% 8%, rgba(251, 191, 36, 0.22), transparent 22%),
              linear-gradient(180deg, #0b1220 0%, #111b30 55%, #0c1424 100%);
            color: #f8fafc;
          }
          .ghb-hero {
            position: relative;
            overflow: hidden;
            border-radius: 18px;
            padding: 22px 26px;
            border: 1px solid rgba(251, 191, 36, 0.28);
            background: linear-gradient(125deg, rgba(17, 27, 48, 0.92), rgba(30, 41, 69, 0.72));
            margin-bottom: 18px;
          }
          .ghb-sun {
            position: absolute;
            right: 6%;
            bottom: -46px;
            width: 150px;
            height: 150px;
            border-radius: 999px;
            background: radial-gradient(circle, #fde68a 0%, #f59e0b 58%, rgba(234, 88, 12, 0.0) 74%);
            box-shadow: 0 0 60px rgba(245, 158, 11, 0.45);
            pointer-events: none;
          }
          .ghb-horizon-grid {
            position: absolute;
            inset: auto 0 0 0;
            height: 44px;
            background:
              repeating-linear-gradient(90deg, rgba(148, 163, 184, 0.14) 0 1px, transparent 1px 44px),
              linear-gradient(180deg, transparent, rgba(251, 191, 36, 0.08));
            pointer-events: none;
          }
          .ghb-kicker {
            font-size: 11px;
            letter-spacing: 0.14em;
            text-transform: uppercase;
            color: #fbbf24;
            font-weight: 700;
            position: relative;
            z-index: 1;
          }
          .ghb-title {
            font-size: 30px;
            font-weight: 700;
            line-height: 1.15;
            margin: 4px 0 6px 0;
            color: #f8fafc;
            position: relative;
            z-index: 1;
          }
          .ghb-sub {
            font-size: 14px;
            color: #cbd5e1;
            max-width: 62ch;
            position: relative;
            z-index: 1;
          }
          .visk-chip {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 8px 10px;
            border-radius: 12px;
            background: rgba(15, 23, 42, 0.75);
            border: 1px solid rgba(251, 191, 36, 0.22);
          }
          .visk-name { font-size: 12px; font-weight: 600; color: #fde68a; line-height: 1.1; }
          .visk-note { font-size: 11px; color: #94a3b8; line-height: 1.2; }
          [data-testid="stMetricValue"] { font-variant-numeric: tabular-nums; }
          @media print { .visk-chip, .ghb-sun { display: none !important; } }
        </style>
        """
    )

    st.html(
        """
        <div class="ghb-hero">
          <div class="ghb-sun"></div>
          <div class="ghb-horizon-grid"></div>
          <div class="ghb-kicker">Golden Hour Studio • Orbital &amp; Civil Command</div>
          <div class="ghb-title">Golden Hour Bid</div>
          <div class="ghb-sub">
            Futuristic contract readiness from early recompete radar to zero-miss compliance matrices.
          </div>
        </div>
        """
    )

    with st.sidebar:
        st.html(
            f"""
            <div class="visk-chip">
              {visk_media}
              <div>
                <div class="visk-name">Visk on Watch</div>
                <div class="visk-note">{safe_note}</div>
              </div>
            </div>
            """
        )
