"""SQLite persistence layer with WAL mode, env-configured DB_PATH, workspace isolation, and demo seeding."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import pandas as pd


def resolve_db_path() -> Path:
    """Resolve persistent SQLite path from GHB_DB_PATH, Railway /data volume, or local folder."""
    env_path = os.environ.get("GHB_DB_PATH", "").strip()
    if env_path:
        path = Path(env_path).expanduser()
    elif Path("/data").is_dir() and os.access("/data", os.W_OK):
        path = Path("/data/golden_hour_bid.db")
    else:
        path = Path(__file__).resolve().parent.parent / "golden_hour_bid.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def resolve_assets_dir() -> Path:
    """Resolve persistent directory for uploaded workspace assets (e.g., Visk avatar)."""
    env_assets = os.environ.get("GHB_ASSETS_DIR", "").strip()
    if env_assets:
        path = Path(env_assets).expanduser()
    elif Path("/data").is_dir() and os.access("/data", os.W_OK):
        path = Path("/data/ghb_assets")
    else:
        path = Path(__file__).resolve().parent.parent / "assets"
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_demo_mode_allowed() -> bool:
    """Demo seed/reset is off by default in production unless GHB_ALLOW_DEMO_MODE=true."""
    explicit = os.environ.get("GHB_ALLOW_DEMO_MODE", "").strip().lower()
    if explicit in {"1", "true", "yes", "on"}:
        return True
    if explicit in {"0", "false", "no", "off"}:
        return False
    # Off by default when deployed to Railway or production; enabled locally for dev/preview
    is_prod = bool(
        os.environ.get("RAILWAY_ENVIRONMENT")
        or os.environ.get("RAILWAY_PROJECT_ID")
        or os.environ.get("GHB_ENV", "").lower() == "production"
    )
    return not is_prod


def get_connection() -> sqlite3.Connection:
    """Open a SQLite connection with busy timeout and foreign keys enabled (WAL set once in init_db)."""
    db_file = resolve_db_path()
    conn = sqlite3.connect(str(db_file), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=15000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_conn(*, commit: bool = False) -> Iterator[sqlite3.Connection]:
    """Safe SQLite connection context manager ensuring commit/rollback and leak-free close."""
    conn = get_connection()
    try:
        yield conn
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_db_diagnostics() -> dict[str, Any]:
    """Return active DB path, journal mode, and workspace summary for diagnostics."""
    with db_conn() as conn:
        journal_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        workspaces = [r[0] for r in conn.execute("SELECT DISTINCT workspace_id FROM company_profile").fetchall()]
        audit_total = conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
    return {
        "db_path": str(resolve_db_path()),
        "journal_mode": str(journal_mode).upper(),
        "workspaces": workspaces,
        "demo_allowed": is_demo_mode_allowed(),
        "audit_events_total": int(audit_total),
    }


def init_db(default_workspace: str = "default") -> None:
    """Create multi-workspace schema with WAL mode (configured once) and seed initial data if empty."""
    with db_conn(commit=True) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        cur = conn.cursor()

        cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS company_profile (
            workspace_id TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            uei TEXT NOT NULL,
            cage_code TEXT NOT NULL,
            primary_naics TEXT NOT NULL,
            secondary_naics TEXT NOT NULL,
            certifications TEXT NOT NULL,
            clearance_level TEXT NOT NULL,
            gsa_schedules TEXT NOT NULL,
            capabilities_summary TEXT NOT NULL,
            differentiators TEXT NOT NULL,
            fringe_rate REAL NOT NULL DEFAULT 0.31,
            overhead_rate REAL NOT NULL DEFAULT 0.42,
            ga_rate REAL NOT NULL DEFAULT 0.14,
            target_fee REAL NOT NULL DEFAULT 0.08,
            location TEXT NOT NULL DEFAULT 'Reston, VA',
            visk_avatar_path TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS opportunities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL DEFAULT 'default',
            notice_id TEXT NOT NULL,
            title TEXT NOT NULL,
            agency TEXT NOT NULL,
            sub_agency TEXT NOT NULL,
            notice_type TEXT NOT NULL,
            set_aside TEXT NOT NULL,
            naics TEXT NOT NULL,
            psc TEXT NOT NULL,
            estimated_value REAL NOT NULL,
            response_deadline TEXT NOT NULL,
            posted_date TEXT NOT NULL,
            golden_hour_days_left INTEGER NOT NULL,
            golden_hour_stage TEXT NOT NULL,
            capture_status TEXT NOT NULL DEFAULT 'Tracking',
            incumbent_name TEXT,
            incumbent_contract_id TEXT,
            incumbent_expiration TEXT,
            incumbent_ceiling REAL DEFAULT 0,
            incumbent_obligated REAL DEFAULT 0,
            incumbent_vulnerability TEXT,
            clearance_required TEXT NOT NULL DEFAULT 'Public Trust',
            contract_vehicle TEXT NOT NULL DEFAULT 'Open Market',
            co_name TEXT,
            co_email TEXT,
            place_of_performance TEXT,
            description TEXT NOT NULL,
            shaping_actions TEXT,
            source TEXT NOT NULL DEFAULT 'Seeded Intel',
            sam_url TEXT,
            UNIQUE(workspace_id, notice_id)
        );

        CREATE TABLE IF NOT EXISTS bid_scorecards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            opportunity_id INTEGER UNIQUE NOT NULL,
            customer_intimacy INTEGER NOT NULL DEFAULT 3,
            technical_fit INTEGER NOT NULL DEFAULT 4,
            past_performance INTEGER NOT NULL DEFAULT 3,
            incumbent_vulnerability INTEGER NOT NULL DEFAULT 3,
            set_aside_advantage INTEGER NOT NULL DEFAULT 4,
            price_competitiveness INTEGER NOT NULL DEFAULT 3,
            teaming_readiness INTEGER NOT NULL DEFAULT 3,
            proposal_bandwidth INTEGER NOT NULL DEFAULT 4,
            pwin_score REAL NOT NULL DEFAULT 55.0,
            recommendation TEXT NOT NULL DEFAULT 'Conditional Go',
            rationale TEXT,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS pricing_lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            opportunity_id INTEGER NOT NULL,
            lcat TEXT NOT NULL,
            fte REAL NOT NULL,
            annual_hours INTEGER NOT NULL DEFAULT 1920,
            base_hourly_rate REAL NOT NULL,
            role_owner TEXT NOT NULL DEFAULT 'Prime',
            FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS compliance_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            opportunity_id INTEGER NOT NULL,
            req_id TEXT NOT NULL,
            section TEXT NOT NULL,
            category TEXT NOT NULL,
            requirement_text TEXT NOT NULL,
            source_citation TEXT NOT NULL DEFAULT '',
            volume TEXT NOT NULL,
            owner TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Not Started',
            risk_level TEXT NOT NULL DEFAULT 'Medium',
            compliance_notes TEXT DEFAULT '',
            FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS teaming_partners (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL DEFAULT 'default',
            company_name TEXT NOT NULL,
            uei TEXT NOT NULL,
            role_preference TEXT NOT NULL,
            certifications TEXT NOT NULL,
            primary_naics TEXT NOT NULL,
            secondary_naics TEXT NOT NULL,
            clearance_level TEXT NOT NULL,
            agency_experience TEXT NOT NULL,
            past_awards_m REAL NOT NULL,
            cpars_avg REAL NOT NULL,
            location TEXT NOT NULL,
            core_capabilities TEXT NOT NULL,
            contact_name TEXT NOT NULL,
            contact_email TEXT NOT NULL,
            UNIQUE(workspace_id, company_name)
        );

        CREATE TABLE IF NOT EXISTS teaming_deals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            opportunity_id INTEGER NOT NULL,
            partner_id INTEGER NOT NULL,
            proposed_role TEXT NOT NULL,
            workshare_pct REAL NOT NULL,
            nda_status TEXT NOT NULL DEFAULT 'Drafted',
            ta_status TEXT NOT NULL DEFAULT 'Not Started',
            notes TEXT DEFAULT '',
            FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE,
            FOREIGN KEY (partner_id) REFERENCES teaming_partners(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS past_performance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL DEFAULT 'default',
            contract_number TEXT NOT NULL,
            project_title TEXT NOT NULL,
            agency TEXT NOT NULL,
            role TEXT NOT NULL,
            naics TEXT NOT NULL,
            contract_value REAL NOT NULL,
            period_of_performance TEXT NOT NULL,
            cpars_rating TEXT NOT NULL,
            capabilities_tags TEXT NOT NULL,
            quantified_outcomes TEXT NOT NULL,
            reference_contact TEXT NOT NULL,
            UNIQUE(workspace_id, contract_number)
        );

        CREATE TABLE IF NOT EXISTS proposal_drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            opportunity_id INTEGER NOT NULL,
            section_name TEXT NOT NULL,
            win_themes TEXT NOT NULL,
            draft_markdown TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pink Team',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS agency_spend_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agency TEXT NOT NULL,
            fiscal_year TEXT NOT NULL,
            naics TEXT NOT NULL,
            obligations_m REAL NOT NULL,
            small_biz_share REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL,
            actor TEXT NOT NULL DEFAULT 'workspace_user',
            action TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL DEFAULT '',
            artifact_sha256 TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            prev_hash TEXT NOT NULL,
            event_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workspace_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'proposal_writer',
            password_hash TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            accepted_terms_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workspace_subscriptions (
            workspace_id TEXT PRIMARY KEY,
            plan_tier TEXT NOT NULL DEFAULT 'trial',
            status TEXT NOT NULL DEFAULT 'trialing',
            seat_limit INTEGER NOT NULL DEFAULT 3,
            stripe_customer_id TEXT NOT NULL DEFAULT '',
            stripe_subscription_id TEXT NOT NULL DEFAULT '',
            current_period_end TEXT NOT NULL DEFAULT '',
            data_retention_days INTEGER NOT NULL DEFAULT 365,
            terms_version TEXT NOT NULL DEFAULT '2026.01',
            terms_accepted_by TEXT NOT NULL DEFAULT '',
            terms_accepted_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL,
            email TEXT NOT NULL,
            token_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_opps_ws ON opportunities(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_partners_ws ON teaming_partners(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_pp_ws ON past_performance(workspace_id);
        CREATE INDEX IF NOT EXISTS idx_audit_ws ON audit_logs(workspace_id, id DESC);
        CREATE INDEX IF NOT EXISTS idx_users_ws ON workspace_users(workspace_id, is_active);
        CREATE INDEX IF NOT EXISTS idx_pwreset_email ON password_reset_tokens(email, used);
        """
        )

        # Seed agency spend history once globally
        spend_count = cur.execute("SELECT COUNT(*) FROM agency_spend_history").fetchone()[0]
        if spend_count == 0:
            _seed_agency_spend(conn)

        # Ensure default workspace exists; seed sample data for local/demo startup when empty
        ensure_workspace_profile(conn, default_workspace)
        opp_count = cur.execute(
            "SELECT COUNT(*) FROM opportunities WHERE workspace_id = ?", (default_workspace,)
        ).fetchone()[0]
        if opp_count == 0 and is_demo_mode_allowed():
            seed_workspace_sample_bids(default_workspace, reset_existing=False, _conn=conn)


def ensure_workspace_profile(conn: sqlite3.Connection, workspace_id: str) -> None:
    """Create a starter company profile for a workspace if it does not yet exist."""
    exists = conn.execute(
        "SELECT 1 FROM company_profile WHERE workspace_id = ?", (workspace_id,)
    ).fetchone()
    if exists:
        return
    is_demo = workspace_id == "demo"
    conn.execute(
        """
        INSERT INTO company_profile (
            workspace_id, company_name, uei, cage_code, primary_naics, secondary_naics,
            certifications, clearance_level, gsa_schedules, capabilities_summary,
            differentiators, fringe_rate, overhead_rate, ga_rate, target_fee, location, visk_avatar_path
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            workspace_id,
            "Aegis Horizon Solutions LLC (Demo)" if is_demo else "Aegis Horizon Solutions LLC",
            "G7K9M2P4Q8R1",
            "8GH42",
            "541512",
            "541511, 541519, 541611, 541715",
            "SDVOSB, Small Business (SDB)",
            "Secret",
            "GSA MAS (54151S, HACS), OASIS+ Small Business",
            (
                "Zero-Trust cybersecurity engineering, cloud modernization (FedRAMP High / IL5), "
                "DevSecOps automation, and AI-enabled mission analytics for federal civilian and defense agencies."
            ),
            (
                "1) Automated ATO accelerator cutting FedRAMP/RMF authorization timelines by 44%; "
                "2) 98.4% cleared staff retention across VA and DHS missions; "
                "3) ISO 27001, CMMI Level 3 DEV/SVC, and CMMC Level 2 ready enclave."
            ),
            0.31,
            0.40,
            0.13,
            0.08,
            "Reston, VA",
            "",
        ),
    )


def _seed_agency_spend(conn: sqlite3.Connection) -> None:
    spend_rows = [
        ("Department of Veterans Affairs", "FY22", "541512", 4120.0, 0.34),
        ("Department of Veterans Affairs", "FY23", "541512", 4580.0, 0.36),
        ("Department of Veterans Affairs", "FY24", "541512", 5140.0, 0.38),
        ("Department of Veterans Affairs", "FY25", "541512", 5490.0, 0.41),
        ("Department of Veterans Affairs", "FY26", "541512", 5920.0, 0.43),
        ("Department of Homeland Security", "FY22", "541519", 2890.0, 0.31),
        ("Department of Homeland Security", "FY23", "541519", 3310.0, 0.33),
        ("Department of Homeland Security", "FY24", "541519", 3740.0, 0.35),
        ("Department of Homeland Security", "FY25", "541519", 4110.0, 0.36),
        ("Department of Homeland Security", "FY26", "541519", 4480.0, 0.38),
        ("Department of Defense", "FY22", "541512", 14200.0, 0.24),
        ("Department of Defense", "FY23", "541512", 15600.0, 0.25),
        ("Department of Defense", "FY24", "541512", 16800.0, 0.26),
        ("Department of Defense", "FY25", "541512", 17950.0, 0.27),
        ("Department of Defense", "FY26", "541512", 19100.0, 0.28),
        ("General Services Administration", "FY22", "541611", 1840.0, 0.39),
        ("General Services Administration", "FY23", "541611", 2050.0, 0.41),
        ("General Services Administration", "FY24", "541611", 2290.0, 0.42),
        ("General Services Administration", "FY25", "541611", 2410.0, 0.44),
        ("General Services Administration", "FY26", "541611", 2680.0, 0.46),
        ("Department of Health and Human Services", "FY22", "541512", 3420.0, 0.28),
        ("Department of Health and Human Services", "FY23", "541512", 3690.0, 0.29),
        ("Department of Health and Human Services", "FY24", "541512", 3980.0, 0.31),
        ("Department of Health and Human Services", "FY25", "541512", 4250.0, 0.32),
        ("Department of Health and Human Services", "FY26", "541512", 4510.0, 0.34),
    ]
    conn.executemany(
        """
        INSERT INTO agency_spend_history (agency, fiscal_year, naics, obligations_m, small_biz_share)
        VALUES (?, ?, ?, ?, ?)
        """,
        spend_rows,
    )


def seed_workspace_sample_bids(
    workspace_id: str,
    *,
    reset_existing: bool = True,
    _conn: sqlite3.Connection | None = None,
) -> dict[str, int]:
    """Populate realistic GovCon sample opportunities, partners, BOE, and CPARS for a single workspace."""
    owns_conn = _conn is None
    conn = _conn if _conn is not None else get_connection()
    try:
        return _seed_workspace_sample_bids_impl(conn, workspace_id, reset_existing=reset_existing, owns_conn=owns_conn)
    except Exception:
        if owns_conn:
            conn.rollback()
        raise
    finally:
        if owns_conn:
            conn.close()


def _seed_workspace_sample_bids_impl(
    conn: sqlite3.Connection,
    workspace_id: str,
    *,
    reset_existing: bool = True,
    owns_conn: bool = True,
) -> dict[str, int]:
    cur = conn.cursor()
    today = date.today()

    ensure_workspace_profile(conn, workspace_id)

    if reset_existing:
        cur.execute("DELETE FROM opportunities WHERE workspace_id = ?", (workspace_id,))
        cur.execute("DELETE FROM teaming_partners WHERE workspace_id = ?", (workspace_id,))
        cur.execute("DELETE FROM past_performance WHERE workspace_id = ?", (workspace_id,))

    opps = [
        (
            workspace_id,
            "VA-26-SS-0194",
            "Enterprise Zero-Trust Identity & Cloud Modernization (Sources Sought)",
            "Department of Veterans Affairs",
            "Office of Information and Technology (OIT)",
            "Sources Sought",
            "SDVOSB",
            "541512",
            "D310",
            28500000.0,
            (today + timedelta(days=11)).isoformat(),
            (today - timedelta(days=4)).isoformat(),
            11,
            "Prime Golden Hour",
            "Active Capture",
            "Apex Federal Systems Corp",
            "36C10B21F0412",
            (today + timedelta(days=165)).isoformat(),
            24200000.0,
            22900000.0,
            "High — Incumbent had 2 cure notices on ATO delivery delays and 31% key personnel turnover.",
            "Public Trust",
            "T4NG2 / VA VetCert SDVOSB",
            "Marcus Vance",
            "marcus.vance@va.gov",
            "Austin, TX / Remote",
            (
                "VA OIT seeks SDVOSB capability statements to inform acquisition strategy for migrating "
                "38 legacy veteran benefits microservices to a Zero-Trust cloud architecture with continuous ATO (cATO). "
                "Responses will determine whether the upcoming RFP is set aside exclusively under Veterans First (Rule of Two)."
            ),
            "Submit 5-page capability brief citing VA RMF metrics; request 1:1 industry day slot; verify Rule of Two SDVOSB peers.",
            "SAM.gov Intel",
            "https://sam.gov",
        ),
        (
            workspace_id,
            "DHS-CISA-26-RFI-088",
            "Continuous Threat Hunting & Automated SOC Telemetry Platform",
            "Department of Homeland Security",
            "Cybersecurity and Infrastructure Security Agency (CISA)",
            "RFI",
            "Total Small Business",
            "541519",
            "DJ01",
            42000000.0,
            (today + timedelta(days=16)).isoformat(),
            (today - timedelta(days=6)).isoformat(),
            16,
            "Prime Golden Hour",
            "Active Capture",
            "Sentinel Vanguard Defense",
            "70RCSA21C00000019",
            (today + timedelta(days=210)).isoformat(),
            39500000.0,
            34100000.0,
            "Medium — Large business incumbent graduating out of small business size standard; forced recompete.",
            "Top Secret / SCI",
            "GSA MAS HACS",
            "Elena Rostova",
            "elena.rostova@cisa.dhs.gov",
            "Arlington, VA",
            (
                "CISA seeks industry feedback on AI-assisted threat hunting pipelines, SIEM/SOAR integration, "
                "and 24x7x365 federal civilian executive branch (FCEB) incident response surge staffing. "
                "Top Secret facility clearance required at award."
            ),
            "Lock in TS/SCI cleared teaming partner before RFI submission; propose modular pricing CLINs to shape RFP.",
            "SAM.gov Intel",
            "https://sam.gov",
        ),
        (
            workspace_id,
            "USAF-AFLCMC-26-PRE-402",
            "Tactical Edge Predictive Maintenance AI & DevSecOps Factory",
            "Department of Defense",
            "U.S. Air Force (AFLCMC)",
            "Pre-Solicitation",
            "8(a)",
            "541511",
            "DA01",
            34000000.0,
            (today + timedelta(days=24)).isoformat(),
            (today - timedelta(days=3)).isoformat(),
            24,
            "Shaping Window",
            "Qualifying",
            "Northstar Aero Digital",
            "FA8770-21-F-0118",
            (today + timedelta(days=145)).isoformat(),
            31000000.0,
            29800000.0,
            "High — Ceiling nearly exhausted (96% obligated) 5 months early; bridge contract likely.",
            "Secret",
            "8(a) Competitive",
            "Maj. Devon Brooks",
            "devon.brooks@us.af.mil",
            "Wright-Patterson AFB, OH",
            (
                "Pre-solicitation notice for Platform One compatible DevSecOps pipelines and edge ML anomaly detection "
                "for F-16 and C-130 avionics logs. Draft PWS available for industry Q&A."
            ),
            "Partner with an 8(a) prime as 49% technical sub or form SBA Mentor-Protégé JV; submit 6 clarifying PWS questions.",
            "SAM.gov Intel",
            "https://sam.gov",
        ),
        (
            workspace_id,
            "HHS-CMS-26-REC-711",
            "Medicare Claims Fraud Analytics & Cloud Data Mesh Recompete",
            "Department of Health and Human Services",
            "Centers for Medicare & Medicaid Services (CMS)",
            "Recompete Radar",
            "WOSB",
            "541512",
            "D302",
            56000000.0,
            (today + timedelta(days=48)).isoformat(),
            (today - timedelta(days=10)).isoformat(),
            48,
            "Early Capture",
            "Tracking",
            "Meridian Health Analytics",
            "75FCMC21F0084",
            (today + timedelta(days=260)).isoformat(),
            51800000.0,
            45200000.0,
            "Medium — CMS explicitly signaled preference for modern lakehouse architecture and WOSB set-aside.",
            "Public Trust",
            "CMS SPARC / GSA MAS",
            "Priya Subramanian",
            "priya.subramanian@cms.hhs.gov",
            "Woodlawn, MD / Remote",
            (
                "Expiring 5-year Medicare improper payment analytics contract tracked via USASpending recompete radar. "
                "Sources Sought expected within 45 days."
            ),
            "Schedule OSDBU capability briefing with CMS Small Business Office; line up WOSB prime partner.",
            "USASpending Recompete",
            "https://www.usaspending.gov",
        ),
        (
            workspace_id,
            "GSA-FAS-26-RFP-305",
            "Federal Cloud FinOps & Multi-Cloud Governance Support Services",
            "General Services Administration",
            "Federal Acquisition Service (FAS)",
            "RFP / Solicitation",
            "Total Small Business",
            "541611",
            "R408",
            18750000.0,
            (today + timedelta(days=19)).isoformat(),
            (today - timedelta(days=9)).isoformat(),
            19,
            "Active RFP",
            "Proposal In Progress",
            "CloudBridge Advisory Group",
            "47QTCA21F0092",
            (today + timedelta(days=95)).isoformat(),
            16500000.0,
            15900000.0,
            "High — Incumbent acquired by large PE-backed firm; ineligible to recertify as small business.",
            "Public Trust",
            "GSA MAS",
            "Sandra Holloway",
            "sandra.holloway@gsa.gov",
            "Washington, DC / Hybrid",
            (
                "Live solicitation for enterprise FinOps cost optimization, AWS/Azure/GCP tagging governance, "
                "and TBM executive dashboards across 14 GSA client agencies. Best Value Tradeoff evaluation."
            ),
            "Complete Section L/M shred; finalize PTW labor rates 4% below incumbent GSA schedule ceiling.",
            "SAM.gov Intel",
            "https://sam.gov",
        ),
        (
            workspace_id,
            "NASA-SEWP-26-SS-118",
            "Earth Science Petabyte Data Pipeline & Autonomous QA Services",
            "National Aeronautics and Space Administration",
            "Goddard Space Flight Center",
            "Sources Sought",
            "HUBZone",
            "541715",
            "AJ12",
            22400000.0,
            (today + timedelta(days=9)).isoformat(),
            (today - timedelta(days=5)).isoformat(),
            9,
            "Prime Golden Hour",
            "Qualifying",
            "Orbital Compute Partners",
            "80GSFC21C0044",
            (today + timedelta(days=190)).isoformat(),
            20800000.0,
            18400000.0,
            "Low — Strong incumbent CPARS, but NASA needs HUBZone goal attainment in FY27.",
            "Public Trust",
            "Open Market",
            "Dr. Kenneth Wu",
            "kenneth.wu@nasa.gov",
            "Greenbelt, MD",
            (
                "Market research notice evaluating HUBZone small businesses capable of operating cloud-native "
                "satellite telemetry ingestion and automated anomaly flagging."
            ),
            "Evaluate HUBZone JV partner in Maryland corridor; respond before 9-day deadline to lock HUBZone set-aside.",
            "SAM.gov Intel",
            "https://sam.gov",
        ),
        (
            workspace_id,
            "DOD-DISA-26-RFI-509",
            "Zero-Trust Thunderdome Endpoint Telemetry & SASE Integration",
            "Department of Defense",
            "Defense Information Systems Agency (DISA)",
            "RFI",
            "SDVOSB",
            "541512",
            "D310",
            64000000.0,
            (today + timedelta(days=14)).isoformat(),
            (today - timedelta(days=2)).isoformat(),
            14,
            "Prime Golden Hour",
            "Active Capture",
            "Aegis Cyber Corp (Large)",
            "HC102821F0209",
            (today + timedelta(days=240)).isoformat(),
            59000000.0,
            51500000.0,
            "Medium — DISA breaking monolithic task order into an SDVOSB regional implementation tranche.",
            "Secret",
            "OASIS+ / ENCORE III",
            "Carla Jimenez",
            "carla.jimenez.civ@mail.mil",
            "Fort Meade, MD",
            (
                "DISA seeks white papers from SDVOSB firms on accelerating Zero-Trust Pillar 1-4 compliance "
                "across 45,000 NIPRNet/SIPRNet endpoints ahead of the FY27 DoD Zero Trust mandate."
            ),
            "Submit white paper highlighting our cATO accelerator; showcase Secret clearance & OASIS+ SB vehicle.",
            "SAM.gov Intel",
            "https://sam.gov",
        ),
        (
            workspace_id,
            "USDA-OCIO-26-SS-224",
            "Wildfire Geospatial Telemetry & Rural Broadband GIS Portal",
            "Department of Agriculture",
            "Office of the Chief Information Officer",
            "Sources Sought",
            "Total Small Business",
            "541511",
            "DA10",
            14500000.0,
            (today + timedelta(days=7)).isoformat(),
            (today - timedelta(days=8)).isoformat(),
            7,
            "Prime Golden Hour",
            "Tracking",
            "TerraMap Federal Inc",
            "12314421F0319",
            (today + timedelta(days=175)).isoformat(),
            13200000.0,
            12700000.0,
            "High — Incumbent struggling with mobile offline sync requirements and peak fire-season scaling.",
            "Public Trust",
            "GSA MAS",
            "Rachel Greenwald",
            "rachel.greenwald@usda.gov",
            "Kansas City, MO / Remote",
            (
                "USDA Forest Service and OCIO request capability responses for modernizing real-time wildfire "
                "perimeter telemetry, Esri/open-source GIS integration, and mobile incident dashboards."
            ),
            "Fast-track 3-page capability statement by deadline; highlight AWS GovCloud autoscaling.",
            "SAM.gov Intel",
            "https://sam.gov",
        ),
        (
            workspace_id,
            "DOJ-FBI-26-REC-614",
            "Digital Forensics Evidence Chain-of-Custody Case Portal Recompete",
            "Department of Justice",
            "Federal Bureau of Investigation (CJIS)",
            "Recompete Radar",
            "Unrestricted",
            "541512",
            "D307",
            78000000.0,
            (today + timedelta(days=62)).isoformat(),
            (today - timedelta(days=12)).isoformat(),
            62,
            "Early Capture",
            "Tracking",
            "IronClad Federal Technologies",
            "15F06721C0001822",
            (today + timedelta(days=295)).isoformat(),
            72000000.0,
            66100000.0,
            "Low — Deeply entrenched incumbent; best played as a specialized SDVOSB subcontractor (15-20% share).",
            "Top Secret / SCI",
            "ITSSS-2",
            "Gregory Holt",
            "gholt@fbi.gov",
            "Clarksburg, WV",
            (
                "Upcoming recompete of CJIS evidence ingestion and audit trail portal. Requires 23% small business "
                "subcontracting plan including 5% SDVOSB goal."
            ),
            "Approach Tier-1 Primes on ITSSS-2 to lock in exclusive SDVOSB DevSecOps subcontracting slot.",
            "USASpending Recompete",
            "https://www.usaspending.gov",
        ),
        (
            workspace_id,
            "VA-VBA-26-RFP-882",
            "Automated Benefits Intake OCR & Claims Triage Accelerator",
            "Department of Veterans Affairs",
            "Veterans Benefits Administration (VBA)",
            "RFP / Solicitation",
            "SDVOSB",
            "541511",
            "DA01",
            19500000.0,
            (today + timedelta(days=26)).isoformat(),
            (today - timedelta(days=5)).isoformat(),
            26,
            "Active RFP",
            "Active Capture",
            "BlueRidge Systems LLC",
            "36C10B22F0190",
            (today + timedelta(days=110)).isoformat(),
            17900000.0,
            17100000.0,
            "High — VBA mandated 40% faster claims triage accuracy; incumbent legacy OCR engine cannot meet SLA.",
            "Public Trust",
            "VA VetCert SDVOSB",
            "Terrence Morales",
            "terrence.morales@va.gov",
            "Washington, DC / Remote",
            (
                "Formal RFP for human-in-the-loop document AI, structured medical evidence extraction, "
                "and Section 508 compliant adjudicator workflows. Technical Approach + Past Performance weighted 2x Price."
            ),
            "Shred RFP Sections L & M immediately; highlight VA OIT past performance and 99.2% OCR extraction demo.",
            "SAM.gov Intel",
            "https://sam.gov",
        ),
    ]

    opp_id_by_notice: dict[str, int] = {}
    for row in opps:
        cur.execute(
            """
            INSERT OR IGNORE INTO opportunities (
                workspace_id, notice_id, title, agency, sub_agency, notice_type, set_aside, naics, psc,
                estimated_value, response_deadline, posted_date, golden_hour_days_left,
                golden_hour_stage, capture_status, incumbent_name, incumbent_contract_id,
                incumbent_expiration, incumbent_ceiling, incumbent_obligated,
                incumbent_vulnerability, clearance_required, contract_vehicle,
                co_name, co_email, place_of_performance, description, shaping_actions, source, sam_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            row,
        )
        fetched = cur.execute(
            "SELECT id FROM opportunities WHERE workspace_id = ? AND notice_id = ?",
            (workspace_id, row[1]),
        ).fetchone()
        if fetched:
            opp_id_by_notice[row[1]] = int(fetched["id"])

    # Seed bid scorecards by notice_id
    scorecard_specs = [
        ("VA-26-SS-0194", 5, 5, 5, 5, 5, 4, 4, 4, 84.5, "Strong Go", "Exact SDVOSB fit, VA past performance, vulnerable incumbent."),
        ("DHS-CISA-26-RFI-088", 3, 5, 4, 4, 4, 4, 3, 4, 67.5, "Go (With Teaming)", "Need TS/SCI facility clearance partner before RFP release."),
        ("USAF-AFLCMC-26-PRE-402", 3, 4, 3, 5, 2, 4, 3, 4, 59.0, "Conditional Go", "8(a) set-aside requires 8(a) prime or JV partner."),
        ("GSA-FAS-26-RFP-305", 4, 5, 4, 5, 4, 4, 5, 4, 78.5, "Strong Go", "Incumbent aged out of small business; strong GSA MAS FinOps fit."),
        ("DOD-DISA-26-RFI-509", 4, 5, 4, 4, 5, 4, 4, 4, 76.0, "Strong Go", "SDVOSB set-aside + Secret clearance + OASIS+ vehicle match."),
        ("VA-VBA-26-RFP-882", 5, 5, 5, 5, 5, 4, 4, 3, 82.0, "Strong Go", "High priority VA SDVOSB RFP with clear technical discriminator."),
    ]
    for nid, *vals in scorecard_specs:
        oid = opp_id_by_notice.get(nid)
        if oid:
            cur.execute(
                """
                INSERT OR REPLACE INTO bid_scorecards (
                    opportunity_id, customer_intimacy, technical_fit, past_performance,
                    incumbent_vulnerability, set_aside_advantage, price_competitiveness,
                    teaming_readiness, proposal_bandwidth, pwin_score, recommendation, rationale
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (oid, *vals),
            )

    # Seed pricing lines
    pricing_specs = [
        ("VA-26-SS-0194", "Program Manager (Senior)", 1.0, 1920, 88.0, "Prime"),
        ("VA-26-SS-0194", "Zero-Trust Cloud Architect", 2.0, 1920, 96.0, "Prime"),
        ("VA-26-SS-0194", "DevSecOps Automation Engineer", 4.0, 1920, 76.0, "Prime"),
        ("VA-26-SS-0194", "ISSO / RMF Compliance Specialist", 2.0, 1920, 68.0, "Subcontractor"),
        ("VA-26-SS-0194", "Full-Stack Cloud Engineer", 4.0, 1920, 72.0, "Prime"),
        ("GSA-FAS-26-RFP-305", "FinOps Practice Lead", 1.0, 1920, 84.0, "Prime"),
        ("GSA-FAS-26-RFP-305", "Cloud Cost Optimization Analyst", 3.0, 1920, 64.0, "Prime"),
        ("GSA-FAS-26-RFP-305", "Data & TBM Visualization Engineer", 2.0, 1920, 71.0, "Subcontractor"),
        ("VA-VBA-26-RFP-882", "AI/ML Solutions Architect", 2.0, 1920, 94.0, "Prime"),
        ("VA-VBA-26-RFP-882", "Claims Integration Engineer", 4.0, 1920, 74.0, "Prime"),
        ("VA-VBA-26-RFP-882", "Section 508 UX & QA Lead", 2.0, 1920, 65.0, "Prime"),
    ]
    for nid, *vals in pricing_specs:
        oid = opp_id_by_notice.get(nid)
        if oid:
            cur.execute(
                "INSERT INTO pricing_lines (opportunity_id, lcat, fte, annual_hours, base_hourly_rate, role_owner) VALUES (?, ?, ?, ?, ?, ?)",
                (oid, *vals),
            )

    # Seed compliance items with deterministic source citations
    compliance_specs = [
        ("VA-VBA-26-RFP-882", "L.4.1", "Section L", "Formatting & Page Limit", "Technical Volume (Vol I) shall not exceed 25 pages in 11pt Calibri or Arial, 1-inch margins.", "Page 14 · Section L.4.1", "Vol I - Technical", "Proposal Manager", "Compliant", "High", "Template locked to 25 pages."),
        ("VA-VBA-26-RFP-882", "M.2.1", "Section M", "Evaluation Factor", "Factor 1 (Technical Approach) is significantly more important than Factor 2 (Past Performance); both combined are more important than Price.", "Page 19 · Section M.2.1", "Vol I - Technical", "Capture Lead", "Drafting", "High", "Lead with 99.2% live OCR accuracy benchmark."),
        ("VA-VBA-26-RFP-882", "C.3.1", "Section C / PWS", "Mandatory Requirement", "The Contractor shall achieve >= 98.5% structured field extraction accuracy on handwritten and scanned VA Form 21-526EZ packets.", "Page 4 · Section C.3.1", "Vol I - Technical", "AI Lead", "Pink Team", "High", "Benchmarked at 99.2% in sandbox."),
        ("VA-VBA-26-RFP-882", "C.3.4", "Section C / PWS", "Security & Compliance", "All data processing shall operate exclusively inside a FedRAMP High authorized VA Enterprise Cloud enclave.", "Page 5 · Section C.3.4", "Vol I - Technical", "Cloud Architect", "Compliant", "High", "AWS GovCloud FedRAMP High architecture verified."),
        ("VA-VBA-26-RFP-882", "C.4.2", "Section C / PWS", "Accessibility", "All adjudicator dashboards and human-in-the-loop review queues shall conform to Revised Section 508 (WCAG 2.1 AA).", "Page 7 · Section C.4.2", "Vol I - Technical", "UX Lead", "Drafting", "Medium", "Include VPAT and automated axe-core CI gate."),
        ("VA-VBA-26-RFP-882", "FAR 52.219-14", "FAR / DFARS Clause", "Subcontracting Limit", "Limitations on Subcontracting: SDVOSB prime and similarly situated entities shall perform at least 50% of service cost.", "Page 11 · Clause 52.219-14", "Vol III - Price/Admin", "Contracts Manager", "Compliant", "High", "Prime retaining 74% workshare."),
        ("GSA-FAS-26-RFP-305", "L.3.1", "Section L", "Formatting & Page Limit", "Technical & Management Volume shall not exceed 20 pages; Pricing Workbook submitted in unlocked Excel format.", "Page 12 · Section L.3.1", "Vol I - Technical", "Proposal Manager", "Compliant", "High", "Excel formulas verified."),
        ("GSA-FAS-26-RFP-305", "C.2.1", "Section C / PWS", "Mandatory Requirement", "The Contractor shall deliver monthly FinOps anomaly detection reports identifying >= 12% actionable cloud waste across AWS and Azure.", "Page 3 · Section C.2.1", "Vol I - Technical", "FinOps Lead", "Pink Team", "High", "Include GSA client ROI case study."),
    ]
    for nid, *vals in compliance_specs:
        oid = opp_id_by_notice.get(nid)
        if oid:
            cur.execute(
                """
                INSERT INTO compliance_items (
                    opportunity_id, req_id, section, category, requirement_text,
                    source_citation, volume, owner, status, risk_level, compliance_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (oid, *vals),
            )

    # Seed teaming partners
    partners = [
        (workspace_id, "Vanguard Crest Federal LLC", "J9M4K2L8P1Q3", "Prime or Sub", "8(a), SDB, WOSB", "541511", "541512, 541611", "Top Secret / SCI", "U.S. Air Force, DHS CISA, DoD DISA", 46.5, 4.8, "Dayton, OH", "Platform One DevSecOps, USAF AFLCMC software factory, TS/SCI facility clearance, 8(a) sole-source eligibility.", "Tanya Alvarez", "talvarez@vanguardcrestfed.com"),
        (workspace_id, "Cobalt Shield Cyber Inc", "K4N8R1T5W2Z9", "Subcontractor", "SDVOSB, HUBZone", "541519", "541512, 541715", "Top Secret / SCI", "DHS CISA, FBI CJIS, DoD Cyber Command", 31.2, 4.7, "Hanover, MD", "24x7x365 Tier-3 Threat Hunting, Splunk/Elastic SOAR engineering, active TS/SCI FCL and SCIF access.", "Derek Okafor", "dokafor@cobaltshieldcyber.io"),
        (workspace_id, "Solstice Health Analytics", "M2P7Q9V3X6Y1", "Prime", "WOSB, EDWOSB", "541512", "541611, 541690", "Public Trust", "HHS CMS, CDC, VA Health", 58.0, 4.9, "Baltimore, MD", "CMS SPARC prime holder, Medicare/Medicaid claims lakehouse, healthcare fraud ML models.", "Dr. Naomi Patel", "npatel@solsticehealthgov.com"),
        (workspace_id, "Chesapeake GeoWorks LLC", "N6R3T8W4B2D7", "Prime or Sub", "HUBZone, Small Business", "541715", "541511, 541370", "Secret", "NASA GSFC, USDA Forest Service, NOAA", 24.8, 4.6, "Greenbelt, MD", "Satellite telemetry pipelines, geospatial Esri/PostGIS cloud engineering, NASA Goddard past performance.", "Liam Gallagher", "lgallagher@chesapeakegeoworks.com"),
        (workspace_id, "Titan Apex Defense Systems", "P8S1V5X9C4F2", "Large Prime", "Large Business", "541512", "541511, 541519, 541330", "Top Secret / SCI", "DOJ FBI, DoD DISA, VA OIT, DHS", 890.0, 4.5, "McLean, VA", "ITSSS-2, T4NG2, Alliant 2/3 Prime. Actively seeking vetted SDVOSB DevSecOps & Zero-Trust subcontractors.", "Victoria Sterling", "vsterling@titanapexdefense.com"),
        (workspace_id, "Patriot Cloud Compliance Group", "Q1T6W3Y7E8H5", "Subcontractor", "SDVOSB", "541611", "541512, 541519", "Secret", "VA OIT, GSA FAS, DoD DISA", 19.4, 4.8, "San Antonio, TX", "RMF / FedRAMP High ISSO staffing, cATO automation, Section 508 accessibility audits, similarly situated SDVOSB.", "Carlos Mendez", "cmendez@patriotcloudcomp.com"),
        (workspace_id, "Redwood AI & Document Labs", "R5U9Z2A6G3K8", "Subcontractor", "8(a), Small Business", "541511", "541715", "Public Trust", "VA VBA, SSA, IRS", 15.6, 4.7, "Austin, TX", "Medical claims OCR, LLM/RAG evaluation harnesses, human-in-the-loop adjudication UX.", "Hannah Lin", "hlin@redwoodailabs.com"),
    ]
    partner_id_by_name: dict[str, int] = {}
    for p in partners:
        cur.execute(
            """
            INSERT OR IGNORE INTO teaming_partners (
                workspace_id, company_name, uei, role_preference, certifications, primary_naics,
                secondary_naics, clearance_level, agency_experience, past_awards_m,
                cpars_avg, location, core_capabilities, contact_name, contact_email
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            p,
        )
        fetched = cur.execute(
            "SELECT id FROM teaming_partners WHERE workspace_id = ? AND company_name = ?",
            (workspace_id, p[1]),
        ).fetchone()
        if fetched:
            partner_id_by_name[p[1]] = int(fetched["id"])

    deal_specs = [
        ("VA-26-SS-0194", "Patriot Cloud Compliance Group", "Subcontractor (Similarly Situated SDVOSB)", 24.0, "Executed", "In Negotiation", "Covers ISSO/RMF surge staffing while keeping 100% SSE compliance under FAR 52.219-14."),
        ("DHS-CISA-26-RFI-088", "Cobalt Shield Cyber Inc", "Subcontractor (TS/SCI FCL Partner)", 38.0, "Executed", "Executed", "Brings Top Secret/SCI FCL and 24x7 threat hunters."),
        ("USAF-AFLCMC-26-PRE-402", "Vanguard Crest Federal LLC", "8(a) Prime / JV Lead", 51.0, "Executed", "Drafted", "Aegis Horizon takes 49% DevSecOps workshare."),
        ("VA-VBA-26-RFP-882", "Redwood AI & Document Labs", "Subcontractor (AI/OCR Specialist)", 26.0, "Executed", "Executed", "Provides specialized VA Form 21-526EZ training dataset & evaluators."),
    ]
    for nid, pname, role, pct, nda, ta, notes in deal_specs:
        oid = opp_id_by_notice.get(nid)
        pid = partner_id_by_name.get(pname)
        if oid and pid:
            cur.execute(
                "INSERT INTO teaming_deals (opportunity_id, partner_id, proposed_role, workshare_pct, nda_status, ta_status, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (oid, pid, role, pct, nda, ta, notes),
            )

    past_perf = [
        (workspace_id, "36C10B22F0089", "VA Enterprise Zero-Trust Cloud Migration & cATO Factory", "Department of Veterans Affairs", "Prime", "541512", 16400000.0, "Oct 2022 – Sep 2026", "Exceptional", "Zero-Trust, FedRAMP High, VA OIT, cATO, DevSecOps, AWS GovCloud", "Migrated 29 mission-critical veteran applications with zero unplanned downtime; cut ATO approval cycle from 11 months to 6.1 months (-44%); 99.98% SLA attainment.", "Jameson Clark, COR (jameson.clark@va.gov)"),
        (workspace_id, "70RCSA23F00142", "DHS FCEB Automated Cyber Telemetry & Vulnerability Analytics", "Department of Homeland Security", "Prime", "541519", 11800000.0, "Mar 2023 – Feb 2027", "Very Good", "Cybersecurity, Threat Hunting, SIEM/SOAR, Cloud Security, Zero-Trust", "Automated triage across 1.4B daily security events; reduced mean time to detect (MTTD) from 4.2 hours to 19 minutes; 98.6% cleared analyst retention.", "Monica Delgado, Program Manager (monica.delgado@cisa.dhs.gov)"),
        (workspace_id, "47QTCA22F0211", "Multi-Cloud FinOps & Enterprise Cost Governance Modernization", "General Services Administration", "Prime", "541611", 8900000.0, "Jan 2022 – Dec 2025", "Exceptional", "FinOps, Cloud Governance, AWS, Azure, TBM Dashboards, Cost Optimization", "Identified $6.4M in annualized cloud savings (18.7% spend reduction) across 9 federal bureaus within first 180 days; achieved 99.4% resource tagging compliance.", "David Chen, Contracting Officer (david.chen@gsa.gov)"),
        (workspace_id, "FA8770-23-F-0401", "Air Force Logistics Edge Telemetry & Kubernetes Modernization", "Department of Defense", "Subcontractor", "541511", 7200000.0, "Jun 2023 – May 2026", "Very Good", "DoD, Platform One, DevSecOps, Edge AI, Secret Clearance, Kubernetes", "Deployed hardened Iron Bank containers across 14 flightline nodes; improved predictive fault detection recall by 31%; zero critical STIG findings across 8 consecutive releases.", "Lt. Col. Sarah Jenkins (sarah.jenkins@us.af.mil)"),
    ]
    cur.executemany(
        """
        INSERT OR IGNORE INTO past_performance (
            workspace_id, contract_number, project_title, agency, role, naics, contract_value,
            period_of_performance, cpars_rating, capabilities_tags,
            quantified_outcomes, reference_contact
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        past_perf,
    )

    draft_specs = [
        (
            "VA-26-SS-0194",
            "Sources Sought / RFI Capability Response",
            json.dumps(
                [
                    "Proven VA OIT Zero-Trust & cATO Accelerator (-44% ATO timeline)",
                    "Verified SDVOSB Prime with 100% Rule-of-Two eligibility under Veterans First",
                    "Zero-transition-risk architecture backed by 99.98% VA Cloud SLA attainment",
                ]
            ),
            (
                "## 1. Executive Capability Summary\n\n"
                "**Aegis Horizon Solutions LLC** (UEI: `G7K9M2P4Q8R1` | CAGE: `8GH42`) is an SBA-verified "
                "Service-Disabled Veteran-Owned Small Business (SDVOSB) with direct, recent prime past performance "
                "delivering Zero-Trust identity and FedRAMP High cloud modernization for VA OIT.\n\n"
                "## 2. Demonstrated Relevant Experience\n\n"
                "Under VA Contract `36C10B22F0089` ($16.4M, **Exceptional** CPARS), Aegis Horizon migrated 29 veteran "
                "microservices into VA Enterprise Cloud with zero unplanned outages and shortened RMF authorization "
                "timelines from 11 months to 6.1 months (-44%).\n\n"
                "## 3. Acquisition Strategy Recommendation\n\n"
                "Based on demonstrated SDVOSB capability across NAICS `541512`, Aegis Horizon respectfully recommends "
                "that VA OIT issue the forthcoming solicitation as a **100% SDVOSB set-aside** pursuant to 38 U.S.C. 8127 "
                "(Veterans First Contracting Program) and structure modular transition CLINs to mitigate incumbent handoff risk."
            ),
            "Red Team",
        ),
        (
            "VA-VBA-26-RFP-882",
            "Vol I — Technical Approach Executive Summary",
            json.dumps(
                [
                    "99.2% validated OCR extraction on VA Form 21-526EZ exceeds the 98.5% PWS threshold",
                    "FedRAMP High native enclave with continuous ATO cuts deployment risk by 44%",
                    "WCAG 2.1 AA / Section 508 human-in-the-loop adjudicator workflow built with VA users",
                ]
            ),
            (
                "## Executive Summary: Accelerating Accurate Veteran Benefits Adjudication\n\n"
                "Veterans wait too long when manual packet triage bottlenecks claims processing. "
                "**Aegis Horizon Solutions LLC**, teamed with **Redwood AI & Document Labs**, presents a "
                "low-risk, FedRAMP High native document intelligence platform engineered specifically for VBA's "
                "intake volume.\n\n"
                "### Key Discriminators Mapped to Section M\n"
                "- **Exceeds PWS C.3.1 Accuracy Threshold:** Our ensemble vision-language extraction pipeline "
                "achieves **99.2% field-level accuracy** on handwritten and faxed VA Form 21-526EZ packets.\n"
                "- **Rapid VA Cloud Authorization (PWS C.3.4):** Leverages our proven VA OIT cATO templates "
                "(`36C10B22F0089`, Exceptional CPARS) to deploy inside VAEC within 60 days of award.\n"
                "- **Full FAR 52.219-14 Compliance:** Aegis Horizon performs **74% of service labor** as SDVOSB Prime."
            ),
            "Pink Team",
        ),
    ]
    for nid, sec, themes, md, status in draft_specs:
        oid = opp_id_by_notice.get(nid)
        if oid:
            cur.execute(
                "INSERT INTO proposal_drafts (opportunity_id, section_name, win_themes, draft_markdown, status) VALUES (?, ?, ?, ?, ?)",
                (oid, sec, themes, md, status),
            )

    if owns_conn:
        conn.commit()
    return {"opportunities": len(opp_id_by_notice), "partners": len(partner_id_by_name), "past_performance": len(past_perf)}


# --- Deterministic Hash-Chained Audit Log Helpers ---


def _compute_audit_event_hash(
    *,
    prev_hash: str,
    workspace_id: str,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    artifact_sha256: str,
    metadata_json: str,
    created_at: str,
) -> str:
    payload = "|".join(
        [
            prev_hash,
            workspace_id,
            actor,
            action,
            entity_type,
            entity_id,
            artifact_sha256,
            metadata_json,
            created_at,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _resolve_default_actor() -> str:
    """Resolve the active authenticated user label from Streamlit session state if available."""
    try:
        import streamlit as st

        email = str(st.session_state.get("auth_user_email") or "").strip()
        role = str(st.session_state.get("auth_user_role") or "").strip()
        if email:
            return f"{email} ({role})" if role else email
        if role:
            return f"workspace_key ({role})"
    except Exception:
        pass
    return "workspace_user"


def log_audit_event(
    workspace_id: str,
    action: str,
    entity_type: str,
    entity_id: str = "",
    *,
    artifact_bytes: bytes | None = None,
    artifact_sha256: str = "",
    metadata: dict[str, Any] | None = None,
    actor: str | None = None,
    _conn: sqlite3.Connection | None = None,
) -> dict[str, str]:
    """Append a deterministic, per-workspace hash-chained audit record to audit_logs."""
    ws = (workspace_id or "default").strip() or "default"
    resolved_actor = (actor or "").strip() or _resolve_default_actor()
    digest = artifact_sha256 or (hashlib.sha256(artifact_bytes).hexdigest() if artifact_bytes is not None else "")
    meta_json = json.dumps(metadata or {}, sort_keys=True, separators=(",", ":"), default=str)
    created_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    def _insert(conn: sqlite3.Connection) -> dict[str, str]:
        prev_row = conn.execute(
            "SELECT event_hash FROM audit_logs WHERE workspace_id = ? ORDER BY id DESC LIMIT 1",
            (ws,),
        ).fetchone()
        prev_hash = str(prev_row["event_hash"]) if prev_row else "GENESIS"
        event_hash = _compute_audit_event_hash(
            prev_hash=prev_hash,
            workspace_id=ws,
            actor=resolved_actor,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            artifact_sha256=digest,
            metadata_json=meta_json,
            created_at=created_at,
        )
        cur = conn.execute(
            """
            INSERT INTO audit_logs (
                workspace_id, actor, action, entity_type, entity_id,
                artifact_sha256, metadata_json, prev_hash, event_hash, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ws, resolved_actor, action, entity_type, str(entity_id), digest, meta_json, prev_hash, event_hash, created_at),
        )
        row_id = int(cur.lastrowid)
        return {
            "audit_id": f"GHB-{row_id:06d}",
            "event_hash": event_hash,
            "prev_hash": prev_hash,
            "artifact_sha256": digest,
            "created_at": created_at,
        }

    if _conn is not None:
        return _insert(_conn)

    # Serialize chain tip writes with BEGIN IMMEDIATE so concurrent exports never fork the hash chain
    conn = get_connection()
    try:
        conn.isolation_level = None
        conn.execute("BEGIN IMMEDIATE")
        rec = _insert(conn)
        conn.execute("COMMIT")
        return rec
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def load_audit_logs_df(workspace_id: str, limit: int = 50) -> pd.DataFrame:
    """Load recent deterministic audit log entries scoped strictly to workspace_id."""
    with db_conn() as conn:
        return pd.read_sql_query(
            """
            SELECT id, created_at, actor, action, entity_type, entity_id,
                   artifact_sha256, event_hash, prev_hash, metadata_json
            FROM audit_logs
            WHERE workspace_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            conn,
            params=(workspace_id, int(limit)),
        )


def verify_audit_chain(workspace_id: str) -> tuple[bool, int, str]:
    """Deterministically verify the full SHA-256 hash chain for a single workspace."""
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, workspace_id, actor, action, entity_type, entity_id,
                   artifact_sha256, metadata_json, prev_hash, event_hash, created_at
            FROM audit_logs
            WHERE workspace_id = ?
            ORDER BY id ASC
            """,
            (workspace_id,),
        ).fetchall()

    expected_prev = "GENESIS"
    for r in rows:
        if str(r["prev_hash"]) != expected_prev:
            return False, len(rows), f"Broken prev_hash link at audit row id={r['id']}"
        recomputed = _compute_audit_event_hash(
            prev_hash=str(r["prev_hash"]),
            workspace_id=str(r["workspace_id"]),
            actor=str(r["actor"]),
            action=str(r["action"]),
            entity_type=str(r["entity_type"]),
            entity_id=str(r["entity_id"]),
            artifact_sha256=str(r["artifact_sha256"]),
            metadata_json=str(r["metadata_json"]),
            created_at=str(r["created_at"]),
        )
        if recomputed != str(r["event_hash"]):
            return False, len(rows), f"Hash mismatch at audit row id={r['id']}"
        expected_prev = str(r["event_hash"])
    return True, len(rows), f"Verified {len(rows)} hash-chained event(s)"


# --- Workspace Ownership Guard ---


def _assert_opportunity_owner(conn: sqlite3.Connection, opp_id: int, workspace_id: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM opportunities WHERE id = ? AND workspace_id = ?",
        (int(opp_id), workspace_id),
    ).fetchone()
    if row is None:
        raise PermissionError(f"Opportunity {opp_id} does not belong to workspace '{workspace_id}'.")


def _assert_partner_owner(conn: sqlite3.Connection, partner_id: int, workspace_id: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM teaming_partners WHERE id = ? AND workspace_id = ?",
        (int(partner_id), workspace_id),
    ).fetchone()
    if row is None:
        raise PermissionError(f"Teaming partner {partner_id} does not belong to workspace '{workspace_id}'.")


# --- Workspace-Scoped Query & Mutation Helpers ---


def get_company_profile(workspace_id: str = "default") -> dict[str, Any]:
    with db_conn(commit=True) as conn:
        ensure_workspace_profile(conn, workspace_id)
        row = conn.execute(
            "SELECT * FROM company_profile WHERE workspace_id = ?", (workspace_id,)
        ).fetchone()
        return dict(row) if row else {}


def update_company_profile(data: dict[str, Any], workspace_id: str = "default") -> None:
    with db_conn(commit=True) as conn:
        ensure_workspace_profile(conn, workspace_id)
        conn.execute(
            """
            UPDATE company_profile SET
                company_name = ?, uei = ?, cage_code = ?, primary_naics = ?,
                secondary_naics = ?, certifications = ?, clearance_level = ?,
                gsa_schedules = ?, capabilities_summary = ?, differentiators = ?,
                fringe_rate = ?, overhead_rate = ?, ga_rate = ?, target_fee = ?, location = ?
            WHERE workspace_id = ?
            """,
            (
                data["company_name"],
                data["uei"],
                data["cage_code"],
                data["primary_naics"],
                data["secondary_naics"],
                data["certifications"],
                data["clearance_level"],
                data["gsa_schedules"],
                data["capabilities_summary"],
                data["differentiators"],
                float(data["fringe_rate"]),
                float(data["overhead_rate"]),
                float(data["ga_rate"]),
                float(data["target_fee"]),
                data["location"],
                workspace_id,
            ),
        )
        log_audit_event(
            workspace_id,
            "company_profile_updated",
            "company_profile",
            workspace_id,
            metadata={"company_name": data["company_name"], "primary_naics": data["primary_naics"]},
            _conn=conn,
        )


def update_visk_avatar_path(avatar_path: str, workspace_id: str = "default") -> None:
    with db_conn(commit=True) as conn:
        ensure_workspace_profile(conn, workspace_id)
        conn.execute(
            "UPDATE company_profile SET visk_avatar_path = ? WHERE workspace_id = ?",
            (avatar_path, workspace_id),
        )
        log_audit_event(
            workspace_id,
            "visk_avatar_updated",
            "company_profile",
            workspace_id,
            metadata={"avatar_ref": avatar_path or "default_fallback"},
            _conn=conn,
        )


def _compute_live_days_left(response_deadline: Any, fallback: int = 14) -> int:
    """Compute live calendar days remaining from ISO response_deadline so countdowns never go stale."""
    raw = str(response_deadline or "").strip()[:10]
    if not raw:
        return int(fallback)
    try:
        return (date.fromisoformat(raw) - date.today()).days
    except ValueError:
        return int(fallback)


def load_opportunities_df(workspace_id: str = "default") -> pd.DataFrame:
    with db_conn() as conn:
        df = pd.read_sql_query(
            """
            SELECT o.*,
                   COALESCE(b.pwin_score, 50.0) AS pwin_score,
                   COALESCE(b.recommendation, 'Unscored') AS bid_recommendation
            FROM opportunities o
            LEFT JOIN bid_scorecards b ON o.id = b.opportunity_id
            WHERE o.workspace_id = ?
            """,
            conn,
            params=(workspace_id,),
        )
    if not df.empty:
        df["golden_hour_days_left"] = [
            _compute_live_days_left(dl, int(fb))
            for dl, fb in zip(df["response_deadline"], df["golden_hour_days_left"])
        ]
        df = df.sort_values(
            by=["golden_hour_days_left", "estimated_value"],
            ascending=[True, False],
        ).reset_index(drop=True)
    return df


def get_opportunity_by_id(opp_id: int, workspace_id: str) -> dict[str, Any] | None:
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM opportunities WHERE id = ? AND workspace_id = ?",
            (int(opp_id), workspace_id),
        ).fetchone()
        if not row:
            return None
        rec = dict(row)
        rec["golden_hour_days_left"] = _compute_live_days_left(
            rec.get("response_deadline"), int(rec.get("golden_hour_days_left") or 14)
        )
        return rec


def update_opportunity_capture_status(
    opp_id: int,
    status: str,
    shaping_actions: str | None = None,
    *,
    workspace_id: str,
) -> None:
    with db_conn(commit=True) as conn:
        _assert_opportunity_owner(conn, opp_id, workspace_id)
        if shaping_actions is not None:
            conn.execute(
                "UPDATE opportunities SET capture_status = ?, shaping_actions = ? WHERE id = ? AND workspace_id = ?",
                (status, shaping_actions, int(opp_id), workspace_id),
            )
        else:
            conn.execute(
                "UPDATE opportunities SET capture_status = ? WHERE id = ? AND workspace_id = ?",
                (status, int(opp_id), workspace_id),
            )
        log_audit_event(
            workspace_id,
            "capture_status_updated",
            "opportunity",
            str(opp_id),
            metadata={"capture_status": status},
            _conn=conn,
        )


def update_opportunity_details(
    opp_id: int,
    data: dict[str, Any],
    *,
    workspace_id: str,
) -> None:
    """Update editable fields on a single opportunity owned strictly by workspace_id."""
    with db_conn(commit=True) as conn:
        _assert_opportunity_owner(conn, opp_id, workspace_id)
        conn.execute(
            """
            UPDATE opportunities SET
                title = ?, agency = ?, sub_agency = ?, notice_type = ?, set_aside = ?,
                naics = ?, estimated_value = ?, response_deadline = ?, golden_hour_days_left = ?,
                clearance_required = ?, contract_vehicle = ?, incumbent_name = ?,
                co_name = ?, co_email = ?, description = ?, capture_status = ?, shaping_actions = ?
            WHERE id = ? AND workspace_id = ?
            """,
            (
                str(data["title"]).strip(),
                str(data["agency"]).strip(),
                str(data.get("sub_agency", "")).strip(),
                str(data["notice_type"]).strip(),
                str(data.get("set_aside", "Unrestricted")).strip(),
                str(data.get("naics", "541512")).strip(),
                float(data.get("estimated_value", 0.0)),
                str(data["response_deadline"]).strip(),
                int(data.get("golden_hour_days_left", 14)),
                str(data.get("clearance_required", "Public Trust")).strip(),
                str(data.get("contract_vehicle", "Open Market")).strip(),
                str(data.get("incumbent_name", "")).strip(),
                str(data.get("co_name", "")).strip(),
                str(data.get("co_email", "")).strip(),
                str(data.get("description", "")).strip(),
                str(data.get("capture_status", "Tracking")).strip(),
                str(data.get("shaping_actions", "")).strip(),
                int(opp_id),
                workspace_id,
            ),
        )
        log_audit_event(
            workspace_id,
            "opportunity_updated",
            "opportunity",
            str(opp_id),
            metadata={"title": str(data["title"]).strip(), "capture_status": str(data.get("capture_status", "Tracking"))},
            _conn=conn,
        )


def delete_opportunity(opp_id: int, *, workspace_id: str) -> bool:
    """Delete an opportunity (and cascaded child records) strictly within workspace_id."""
    with db_conn(commit=True) as conn:
        row = conn.execute(
            "SELECT notice_id, title FROM opportunities WHERE id = ? AND workspace_id = ?",
            (int(opp_id), workspace_id),
        ).fetchone()
        if row is None:
            raise PermissionError(f"Opportunity {opp_id} does not belong to workspace '{workspace_id}'.")
        conn.execute(
            "DELETE FROM opportunities WHERE id = ? AND workspace_id = ?",
            (int(opp_id), workspace_id),
        )
        log_audit_event(
            workspace_id,
            "opportunity_deleted",
            "opportunity",
            str(opp_id),
            metadata={"notice_id": str(row["notice_id"]), "title": str(row["title"])},
            _conn=conn,
        )
        return True


def upsert_opportunity(record: dict[str, Any], workspace_id: str = "default") -> int:
    with db_conn(commit=True) as conn:
        cur = conn.cursor()
        existing = cur.execute(
            "SELECT id FROM opportunities WHERE workspace_id = ? AND notice_id = ?",
            (workspace_id, record["notice_id"]),
        ).fetchone()
        if existing:
            opp_id = int(existing["id"])
            cur.execute(
                """
                UPDATE opportunities SET
                    title = ?, agency = ?, sub_agency = ?, notice_type = ?, set_aside = ?,
                    naics = ?, estimated_value = ?, response_deadline = ?, golden_hour_days_left = ?,
                    golden_hour_stage = ?, description = ?, source = ?, sam_url = ?
                WHERE id = ? AND workspace_id = ?
                """,
                (
                    record["title"],
                    record["agency"],
                    record.get("sub_agency", ""),
                    record["notice_type"],
                    record.get("set_aside", "Unrestricted"),
                    record.get("naics", "541512"),
                    float(record.get("estimated_value", 5000000.0)),
                    record["response_deadline"],
                    int(record.get("golden_hour_days_left", 21)),
                    record.get("golden_hour_stage", "Prime Golden Hour"),
                    record.get("description", ""),
                    record.get("source", "Manual / Live Sync"),
                    record.get("sam_url", "https://sam.gov"),
                    opp_id,
                    workspace_id,
                ),
            )
        else:
            cur.execute(
                """
                INSERT INTO opportunities (
                    workspace_id, notice_id, title, agency, sub_agency, notice_type, set_aside, naics, psc,
                    estimated_value, response_deadline, posted_date, golden_hour_days_left,
                    golden_hour_stage, capture_status, incumbent_name, incumbent_contract_id,
                    incumbent_expiration, incumbent_ceiling, incumbent_obligated,
                    incumbent_vulnerability, clearance_required, contract_vehicle,
                    co_name, co_email, place_of_performance, description, shaping_actions, source, sam_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    workspace_id,
                    record["notice_id"],
                    record["title"],
                    record["agency"],
                    record.get("sub_agency", ""),
                    record["notice_type"],
                    record.get("set_aside", "Total Small Business"),
                    record.get("naics", "541512"),
                    record.get("psc", "D302"),
                    float(record.get("estimated_value", 5000000.0)),
                    record["response_deadline"],
                    record.get("posted_date", date.today().isoformat()),
                    int(record.get("golden_hour_days_left", 21)),
                    record.get("golden_hour_stage", "Prime Golden Hour"),
                    record.get("capture_status", "Tracking"),
                    record.get("incumbent_name", "TBD / New Requirement"),
                    record.get("incumbent_contract_id", ""),
                    record.get("incumbent_expiration", ""),
                    float(record.get("incumbent_ceiling", 0.0)),
                    float(record.get("incumbent_obligated", 0.0)),
                    record.get("incumbent_vulnerability", "Needs capture qualification."),
                    record.get("clearance_required", "Public Trust"),
                    record.get("contract_vehicle", "Open Market"),
                    record.get("co_name", "Contracting Officer"),
                    record.get("co_email", ""),
                    record.get("place_of_performance", "Remote / DC Metro"),
                    record.get("description", ""),
                    record.get("shaping_actions", "Review notice and schedule capture call."),
                    record.get("source", "Manual Entry"),
                    record.get("sam_url", "https://sam.gov"),
                ),
            )
            opp_id = int(cur.lastrowid)
        log_audit_event(
            workspace_id,
            "opportunity_upserted",
            "opportunity",
            str(opp_id),
            metadata={"notice_id": record["notice_id"], "source": record.get("source", "Manual Entry")},
            _conn=conn,
        )
        return opp_id


def get_bid_scorecard(opp_id: int, workspace_id: str) -> dict[str, Any] | None:
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT b.*
            FROM bid_scorecards b
            JOIN opportunities o ON o.id = b.opportunity_id
            WHERE b.opportunity_id = ? AND o.workspace_id = ?
            """,
            (int(opp_id), workspace_id),
        ).fetchone()
        return dict(row) if row else None


def save_bid_scorecard(opp_id: int, scores: dict[str, Any], *, workspace_id: str) -> None:
    with db_conn(commit=True) as conn:
        _assert_opportunity_owner(conn, opp_id, workspace_id)
        conn.execute(
            """
            INSERT INTO bid_scorecards (
                opportunity_id, customer_intimacy, technical_fit, past_performance,
                incumbent_vulnerability, set_aside_advantage, price_competitiveness,
                teaming_readiness, proposal_bandwidth, pwin_score, recommendation, rationale, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(opportunity_id) DO UPDATE SET
                customer_intimacy = excluded.customer_intimacy,
                technical_fit = excluded.technical_fit,
                past_performance = excluded.past_performance,
                incumbent_vulnerability = excluded.incumbent_vulnerability,
                set_aside_advantage = excluded.set_aside_advantage,
                price_competitiveness = excluded.price_competitiveness,
                teaming_readiness = excluded.teaming_readiness,
                proposal_bandwidth = excluded.proposal_bandwidth,
                pwin_score = excluded.pwin_score,
                recommendation = excluded.recommendation,
                rationale = excluded.rationale,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                int(opp_id),
                int(scores["customer_intimacy"]),
                int(scores["technical_fit"]),
                int(scores["past_performance"]),
                int(scores["incumbent_vulnerability"]),
                int(scores["set_aside_advantage"]),
                int(scores["price_competitiveness"]),
                int(scores["teaming_readiness"]),
                int(scores["proposal_bandwidth"]),
                float(scores["pwin_score"]),
                scores["recommendation"],
                scores.get("rationale", ""),
            ),
        )
        log_audit_event(
            workspace_id,
            "bid_scorecard_saved",
            "bid_scorecard",
            str(opp_id),
            metadata={"pwin_score": float(scores["pwin_score"]), "recommendation": scores["recommendation"]},
            _conn=conn,
        )


def load_pricing_lines_df(opp_id: int, workspace_id: str) -> pd.DataFrame:
    with db_conn() as conn:
        owned = conn.execute(
            "SELECT 1 FROM opportunities WHERE id = ? AND workspace_id = ?",
            (int(opp_id), workspace_id),
        ).fetchone()
        if owned is None:
            return pd.DataFrame(columns=["lcat", "fte", "annual_hours", "base_hourly_rate", "role_owner"])
        df = pd.read_sql_query(
            "SELECT lcat, fte, annual_hours, base_hourly_rate, role_owner FROM pricing_lines WHERE opportunity_id = ?",
            conn,
            params=(int(opp_id),),
        )
    if df.empty:
        return pd.DataFrame(
            [
                {"lcat": "Program Manager", "fte": 1.0, "annual_hours": 1920, "base_hourly_rate": 85.0, "role_owner": "Prime"},
                {"lcat": "Senior Systems Architect", "fte": 2.0, "annual_hours": 1920, "base_hourly_rate": 92.0, "role_owner": "Prime"},
                {"lcat": "Cloud / Software Engineer", "fte": 3.0, "annual_hours": 1920, "base_hourly_rate": 72.0, "role_owner": "Prime"},
            ]
        )
    return df


def save_pricing_lines(opp_id: int, df: pd.DataFrame, *, workspace_id: str) -> None:
    with db_conn(commit=True) as conn:
        _assert_opportunity_owner(conn, opp_id, workspace_id)
        conn.execute("DELETE FROM pricing_lines WHERE opportunity_id = ?", (int(opp_id),))
        rows = []
        for _, r in df.iterrows():
            lcat = str(r.get("lcat", "")).strip()
            if not lcat:
                continue
            rows.append(
                (
                    int(opp_id),
                    lcat,
                    float(r.get("fte", 1.0) or 0.0),
                    int(r.get("annual_hours", 1920) or 1920),
                    float(r.get("base_hourly_rate", 70.0) or 0.0),
                    str(r.get("role_owner", "Prime") or "Prime"),
                )
            )
        if rows:
            conn.executemany(
                "INSERT INTO pricing_lines (opportunity_id, lcat, fte, annual_hours, base_hourly_rate, role_owner) VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )
        log_audit_event(
            workspace_id,
            "pricing_lines_saved",
            "pricing_lines",
            str(opp_id),
            metadata={"row_count": len(rows)},
            _conn=conn,
        )


def load_compliance_df(opp_id: int, workspace_id: str) -> pd.DataFrame:
    with db_conn() as conn:
        return pd.read_sql_query(
            """
            SELECT c.req_id, c.section, c.category, c.requirement_text, c.source_citation,
                   c.volume, c.owner, c.status, c.risk_level, c.compliance_notes
            FROM compliance_items c
            JOIN opportunities o ON o.id = c.opportunity_id
            WHERE c.opportunity_id = ? AND o.workspace_id = ?
            ORDER BY c.id ASC
            """,
            conn,
            params=(int(opp_id), workspace_id),
        )


def replace_compliance_items(opp_id: int, df: pd.DataFrame, *, workspace_id: str) -> None:
    with db_conn(commit=True) as conn:
        _assert_opportunity_owner(conn, opp_id, workspace_id)
        conn.execute("DELETE FROM compliance_items WHERE opportunity_id = ?", (int(opp_id),))
        rows = []
        for _, r in df.iterrows():
            req_text = str(r.get("requirement_text", "")).strip()
            if not req_text:
                continue
            rows.append(
                (
                    int(opp_id),
                    str(r.get("req_id", "REQ")),
                    str(r.get("section", "Section C / PWS")),
                    str(r.get("category", "Mandatory Requirement")),
                    req_text,
                    str(r.get("source_citation", "")),
                    str(r.get("volume", "Vol I - Technical")),
                    str(r.get("owner", "Capture Lead")),
                    str(r.get("status", "Not Started")),
                    str(r.get("risk_level", "Medium")),
                    str(r.get("compliance_notes", "")),
                )
            )
        if rows:
            conn.executemany(
                """
                INSERT INTO compliance_items (
                    opportunity_id, req_id, section, category, requirement_text,
                    source_citation, volume, owner, status, risk_level, compliance_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
        log_audit_event(
            workspace_id,
            "compliance_matrix_saved",
            "compliance_items",
            str(opp_id),
            metadata={"item_count": len(rows)},
            _conn=conn,
        )


def load_teaming_partners_df(workspace_id: str = "default") -> pd.DataFrame:
    with db_conn() as conn:
        return pd.read_sql_query(
            "SELECT * FROM teaming_partners WHERE workspace_id = ? ORDER BY cpars_avg DESC, past_awards_m DESC",
            conn,
            params=(workspace_id,),
        )


def add_teaming_partner(data: dict[str, Any], workspace_id: str = "default") -> None:
    with db_conn(commit=True) as conn:
        cur = conn.execute(
            """
            INSERT INTO teaming_partners (
                workspace_id, company_name, uei, role_preference, certifications, primary_naics,
                secondary_naics, clearance_level, agency_experience, past_awards_m,
                cpars_avg, location, core_capabilities, contact_name, contact_email
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                workspace_id,
                data["company_name"],
                data["uei"],
                data["role_preference"],
                data["certifications"],
                data["primary_naics"],
                data["secondary_naics"],
                data["clearance_level"],
                data["agency_experience"],
                float(data["past_awards_m"]),
                float(data["cpars_avg"]),
                data["location"],
                data["core_capabilities"],
                data["contact_name"],
                data["contact_email"],
            ),
        )
        log_audit_event(
            workspace_id,
            "teaming_partner_added",
            "teaming_partner",
            str(cur.lastrowid),
            metadata={"company_name": data["company_name"]},
            _conn=conn,
        )


def update_teaming_partner(partner_id: int, data: dict[str, Any], *, workspace_id: str) -> None:
    """Update a teaming partner owned strictly by workspace_id."""
    with db_conn(commit=True) as conn:
        _assert_partner_owner(conn, partner_id, workspace_id)
        conn.execute(
            """
            UPDATE teaming_partners SET
                company_name = ?, uei = ?, role_preference = ?, certifications = ?,
                primary_naics = ?, secondary_naics = ?, clearance_level = ?,
                agency_experience = ?, past_awards_m = ?, cpars_avg = ?,
                location = ?, core_capabilities = ?, contact_name = ?, contact_email = ?
            WHERE id = ? AND workspace_id = ?
            """,
            (
                str(data["company_name"]).strip(),
                str(data.get("uei", "")).strip(),
                str(data.get("role_preference", "Prime or Sub")).strip(),
                str(data.get("certifications", "")).strip(),
                str(data.get("primary_naics", "")).strip(),
                str(data.get("secondary_naics", "")).strip(),
                str(data.get("clearance_level", "Public Trust")).strip(),
                str(data.get("agency_experience", "")).strip(),
                float(data.get("past_awards_m", 0.0)),
                float(data.get("cpars_avg", 4.5)),
                str(data.get("location", "")).strip(),
                str(data.get("core_capabilities", "")).strip(),
                str(data.get("contact_name", "")).strip(),
                str(data.get("contact_email", "")).strip(),
                int(partner_id),
                workspace_id,
            ),
        )
        log_audit_event(
            workspace_id,
            "teaming_partner_updated",
            "teaming_partner",
            str(partner_id),
            metadata={"company_name": str(data["company_name"]).strip()},
            _conn=conn,
        )


def delete_teaming_partner(partner_id: int, *, workspace_id: str) -> bool:
    """Delete a teaming partner (and cascaded deals) owned strictly by workspace_id."""
    with db_conn(commit=True) as conn:
        row = conn.execute(
            "SELECT company_name FROM teaming_partners WHERE id = ? AND workspace_id = ?",
            (int(partner_id), workspace_id),
        ).fetchone()
        if row is None:
            raise PermissionError(f"Teaming partner {partner_id} does not belong to workspace '{workspace_id}'.")
        conn.execute(
            "DELETE FROM teaming_partners WHERE id = ? AND workspace_id = ?",
            (int(partner_id), workspace_id),
        )
        log_audit_event(
            workspace_id,
            "teaming_partner_deleted",
            "teaming_partner",
            str(partner_id),
            metadata={"company_name": str(row["company_name"])},
            _conn=conn,
        )
        return True


def load_teaming_deals_df(opp_id: int, workspace_id: str) -> pd.DataFrame:
    with db_conn() as conn:
        return pd.read_sql_query(
            """
            SELECT d.id, d.partner_id, p.company_name, p.certifications, p.clearance_level,
                   d.proposed_role, d.workshare_pct, d.nda_status, d.ta_status, d.notes
            FROM teaming_deals d
            JOIN opportunities o ON d.opportunity_id = o.id
            JOIN teaming_partners p ON d.partner_id = p.id
            WHERE d.opportunity_id = ? AND o.workspace_id = ? AND p.workspace_id = ?
            ORDER BY d.workshare_pct DESC
            """,
            conn,
            params=(int(opp_id), workspace_id, workspace_id),
        )


def upsert_teaming_deal(
    opp_id: int,
    partner_id: int,
    proposed_role: str,
    workshare_pct: float,
    nda_status: str,
    ta_status: str,
    notes: str,
    *,
    workspace_id: str,
) -> None:
    with db_conn(commit=True) as conn:
        _assert_opportunity_owner(conn, opp_id, workspace_id)
        _assert_partner_owner(conn, partner_id, workspace_id)
        existing = conn.execute(
            "SELECT id FROM teaming_deals WHERE opportunity_id = ? AND partner_id = ?",
            (int(opp_id), int(partner_id)),
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE teaming_deals
                SET proposed_role = ?, workshare_pct = ?, nda_status = ?, ta_status = ?, notes = ?
                WHERE id = ?
                """,
                (proposed_role, workshare_pct, nda_status, ta_status, notes, existing["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO teaming_deals (opportunity_id, partner_id, proposed_role, workshare_pct, nda_status, ta_status, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (int(opp_id), int(partner_id), proposed_role, workshare_pct, nda_status, ta_status, notes),
            )
        log_audit_event(
            workspace_id,
            "teaming_deal_upserted",
            "teaming_deal",
            f"{opp_id}:{partner_id}",
            metadata={"workshare_pct": float(workshare_pct), "nda_status": nda_status, "ta_status": ta_status},
            _conn=conn,
        )


def delete_teaming_deal(deal_id: int, *, workspace_id: str) -> bool:
    with db_conn(commit=True) as conn:
        cur = conn.execute(
            """
            DELETE FROM teaming_deals
            WHERE id = ?
              AND opportunity_id IN (SELECT id FROM opportunities WHERE workspace_id = ?)
            """,
            (int(deal_id), workspace_id),
        )
        deleted = cur.rowcount > 0
        if not deleted:
            raise PermissionError(f"Teaming deal {deal_id} does not belong to workspace '{workspace_id}'.")
        log_audit_event(
            workspace_id,
            "teaming_deal_deleted",
            "teaming_deal",
            str(deal_id),
            _conn=conn,
        )
        return True


def load_past_performance_df(workspace_id: str = "default") -> pd.DataFrame:
    with db_conn() as conn:
        return pd.read_sql_query(
            "SELECT * FROM past_performance WHERE workspace_id = ? ORDER BY contract_value DESC",
            conn,
            params=(workspace_id,),
        )


def add_past_performance(data: dict[str, Any], workspace_id: str = "default") -> None:
    with db_conn(commit=True) as conn:
        cur = conn.execute(
            """
            INSERT INTO past_performance (
                workspace_id, contract_number, project_title, agency, role, naics, contract_value,
                period_of_performance, cpars_rating, capabilities_tags,
                quantified_outcomes, reference_contact
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                workspace_id,
                data["contract_number"],
                data["project_title"],
                data["agency"],
                data["role"],
                data["naics"],
                float(data["contract_value"]),
                data["period_of_performance"],
                data["cpars_rating"],
                data["capabilities_tags"],
                data["quantified_outcomes"],
                data["reference_contact"],
            ),
        )
        log_audit_event(
            workspace_id,
            "past_performance_added",
            "past_performance",
            str(cur.lastrowid),
            metadata={"contract_number": data["contract_number"]},
            _conn=conn,
        )


def update_past_performance(pp_id: int, data: dict[str, Any], *, workspace_id: str) -> None:
    """Update a Past Performance citation owned strictly by workspace_id."""
    with db_conn(commit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM past_performance WHERE id = ? AND workspace_id = ?",
            (int(pp_id), workspace_id),
        ).fetchone()
        if exists is None:
            raise PermissionError(f"Past performance {pp_id} does not belong to workspace '{workspace_id}'.")
        conn.execute(
            """
            UPDATE past_performance SET
                contract_number = ?, project_title = ?, agency = ?, role = ?, naics = ?,
                contract_value = ?, period_of_performance = ?, cpars_rating = ?,
                capabilities_tags = ?, quantified_outcomes = ?, reference_contact = ?
            WHERE id = ? AND workspace_id = ?
            """,
            (
                str(data["contract_number"]).strip(),
                str(data["project_title"]).strip(),
                str(data.get("agency", "")).strip(),
                str(data.get("role", "Prime")).strip(),
                str(data.get("naics", "")).strip(),
                float(data.get("contract_value", 0.0)),
                str(data.get("period_of_performance", "")).strip(),
                str(data.get("cpars_rating", "Very Good")).strip(),
                str(data.get("capabilities_tags", "")).strip(),
                str(data.get("quantified_outcomes", "")).strip(),
                str(data.get("reference_contact", "")).strip(),
                int(pp_id),
                workspace_id,
            ),
        )
        log_audit_event(
            workspace_id,
            "past_performance_updated",
            "past_performance",
            str(pp_id),
            metadata={"contract_number": str(data["contract_number"]).strip()},
            _conn=conn,
        )


def delete_past_performance(pp_id: int, *, workspace_id: str) -> bool:
    """Delete a Past Performance citation owned strictly by workspace_id."""
    with db_conn(commit=True) as conn:
        row = conn.execute(
            "SELECT contract_number FROM past_performance WHERE id = ? AND workspace_id = ?",
            (int(pp_id), workspace_id),
        ).fetchone()
        if row is None:
            raise PermissionError(f"Past performance {pp_id} does not belong to workspace '{workspace_id}'.")
        conn.execute(
            "DELETE FROM past_performance WHERE id = ? AND workspace_id = ?",
            (int(pp_id), workspace_id),
        )
        log_audit_event(
            workspace_id,
            "past_performance_deleted",
            "past_performance",
            str(pp_id),
            metadata={"contract_number": str(row["contract_number"])},
            _conn=conn,
        )
        return True


def load_proposal_drafts(opp_id: int, workspace_id: str) -> list[dict[str, Any]]:
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT d.*
            FROM proposal_drafts d
            JOIN opportunities o ON o.id = d.opportunity_id
            WHERE d.opportunity_id = ? AND o.workspace_id = ?
            ORDER BY d.updated_at DESC
            """,
            (int(opp_id), workspace_id),
        ).fetchall()
        return [dict(r) for r in rows]


def get_saved_proposal_draft(opp_id: int, section_name: str, workspace_id: str) -> dict[str, Any] | None:
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT d.*
            FROM proposal_drafts d
            JOIN opportunities o ON o.id = d.opportunity_id
            WHERE d.opportunity_id = ? AND d.section_name = ? AND o.workspace_id = ?
            """,
            (int(opp_id), section_name, workspace_id),
        ).fetchone()
        return dict(row) if row else None


def save_proposal_draft(
    opp_id: int,
    section_name: str,
    win_themes: list[str],
    draft_markdown: str,
    status: str,
    *,
    workspace_id: str,
) -> dict[str, str]:
    with db_conn(commit=True) as conn:
        _assert_opportunity_owner(conn, opp_id, workspace_id)
        existing = conn.execute(
            "SELECT id FROM proposal_drafts WHERE opportunity_id = ? AND section_name = ?",
            (int(opp_id), section_name),
        ).fetchone()
        themes_json = json.dumps(win_themes)
        if existing:
            conn.execute(
                """
                UPDATE proposal_drafts
                SET win_themes = ?, draft_markdown = ?, status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (themes_json, draft_markdown, status, existing["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO proposal_drafts (opportunity_id, section_name, win_themes, draft_markdown, status)
                VALUES (?, ?, ?, ?, ?)
                """,
                (int(opp_id), section_name, themes_json, draft_markdown, status),
            )
        return log_audit_event(
            workspace_id,
            "proposal_draft_saved",
            "proposal_draft",
            f"{opp_id}:{section_name}",
            artifact_bytes=draft_markdown.encode("utf-8"),
            metadata={"section_name": section_name, "status": status},
            _conn=conn,
        )


def load_agency_spend_df(agency: str | None = None) -> pd.DataFrame:
    with db_conn() as conn:
        if agency:
            return pd.read_sql_query(
                "SELECT * FROM agency_spend_history WHERE agency = ? ORDER BY fiscal_year ASC",
                conn,
                params=(agency,),
            )
        return pd.read_sql_query(
            "SELECT * FROM agency_spend_history ORDER BY agency ASC, fiscal_year ASC",
            conn,
        )


def export_workspace_backup_json(workspace_id: str) -> bytes:
    """Export a strictly workspace-isolated JSON snapshot of all tenant data and audit logs."""
    ws = (workspace_id or "default").strip() or "default"
    chain_ok, chain_count, chain_msg = verify_audit_chain(ws)

    with db_conn() as conn:
        profile_row = conn.execute(
            "SELECT * FROM company_profile WHERE workspace_id = ?", (ws,)
        ).fetchone()
        opps = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM opportunities WHERE workspace_id = ? ORDER BY id ASC", (ws,)
            ).fetchall()
        ]
        opp_ids = [int(o["id"]) for o in opps]
        scorecards = [
            dict(r)
            for r in conn.execute(
                """
                SELECT b.* FROM bid_scorecards b
                JOIN opportunities o ON o.id = b.opportunity_id
                WHERE o.workspace_id = ?
                ORDER BY b.opportunity_id ASC
                """,
                (ws,),
            ).fetchall()
        ]
        pricing = [
            dict(r)
            for r in conn.execute(
                """
                SELECT p.* FROM pricing_lines p
                JOIN opportunities o ON o.id = p.opportunity_id
                WHERE o.workspace_id = ?
                ORDER BY p.id ASC
                """,
                (ws,),
            ).fetchall()
        ]
        compliance = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.* FROM compliance_items c
                JOIN opportunities o ON o.id = c.opportunity_id
                WHERE o.workspace_id = ?
                ORDER BY c.id ASC
                """,
                (ws,),
            ).fetchall()
        ]
        partners = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM teaming_partners WHERE workspace_id = ? ORDER BY id ASC", (ws,)
            ).fetchall()
        ]
        deals = [
            dict(r)
            for r in conn.execute(
                """
                SELECT d.* FROM teaming_deals d
                JOIN opportunities o ON o.id = d.opportunity_id
                JOIN teaming_partners p ON p.id = d.partner_id
                WHERE o.workspace_id = ? AND p.workspace_id = ?
                ORDER BY d.id ASC
                """,
                (ws, ws),
            ).fetchall()
        ]
        past_perf = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM past_performance WHERE workspace_id = ? ORDER BY id ASC", (ws,)
            ).fetchall()
        ]
        drafts = [
            dict(r)
            for r in conn.execute(
                """
                SELECT d.* FROM proposal_drafts d
                JOIN opportunities o ON o.id = d.opportunity_id
                WHERE o.workspace_id = ?
                ORDER BY d.id ASC
                """,
                (ws,),
            ).fetchall()
        ]
        audits = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM audit_logs WHERE workspace_id = ? ORDER BY id ASC", (ws,)
            ).fetchall()
        ]

    snapshot = {
        "schema_version": "ghb-backup-v1",
        "exported_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "workspace_id": ws,
        "audit_chain_status": {
            "verified": chain_ok,
            "event_count": chain_count,
            "message": chain_msg,
        },
        "counts": {
            "opportunities": len(opp_ids),
            "bid_scorecards": len(scorecards),
            "pricing_lines": len(pricing),
            "compliance_items": len(compliance),
            "teaming_partners": len(partners),
            "teaming_deals": len(deals),
            "past_performance": len(past_perf),
            "proposal_drafts": len(drafts),
            "audit_logs": len(audits),
        },
        "company_profile": dict(profile_row) if profile_row else None,
        "opportunities": opps,
        "bid_scorecards": scorecards,
        "pricing_lines": pricing,
        "compliance_items": compliance,
        "teaming_partners": partners,
        "teaming_deals": deals,
        "past_performance": past_perf,
        "proposal_drafts": drafts,
        "audit_logs": audits,
    }
    payload_bytes = json.dumps(snapshot, indent=2, sort_keys=True, default=str).encode("utf-8")
    log_audit_event(
        ws,
        "workspace_backup_exported",
        "workspace",
        ws,
        artifact_bytes=payload_bytes,
        metadata={"opportunity_count": len(opp_ids), "audit_count": len(audits)},
    )
    return payload_bytes


def restore_workspace_backup_json(raw_bytes: bytes, *, workspace_id: str) -> dict[str, int]:
    """Restore a workspace-isolated JSON snapshot strictly into workspace_id (never touches other workspaces or audit history)."""
    ws = (workspace_id or "default").strip() or "default"
    try:
        snap = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid backup JSON file: {exc}") from exc

    if not isinstance(snap, dict) or snap.get("schema_version") != "ghb-backup-v1":
        raise ValueError("Unsupported backup format. Expected schema_version='ghb-backup-v1'.")

    with db_conn(commit=True) as conn:
        cur = conn.cursor()
        ensure_workspace_profile(conn, ws)

        prof = snap.get("company_profile")
        if isinstance(prof, dict) and prof.get("company_name"):
            cur.execute(
                """
                UPDATE company_profile SET
                    company_name = ?, uei = ?, cage_code = ?, primary_naics = ?,
                    secondary_naics = ?, certifications = ?, clearance_level = ?,
                    gsa_schedules = ?, capabilities_summary = ?, differentiators = ?,
                    fringe_rate = ?, overhead_rate = ?, ga_rate = ?, target_fee = ?, location = ?
                WHERE workspace_id = ?
                """,
                (
                    str(prof.get("company_name", "Your Company")),
                    str(prof.get("uei", "")),
                    str(prof.get("cage_code", "")),
                    str(prof.get("primary_naics", "541512")),
                    str(prof.get("secondary_naics", "")),
                    str(prof.get("certifications", "")),
                    str(prof.get("clearance_level", "Public Trust")),
                    str(prof.get("gsa_schedules", "")),
                    str(prof.get("capabilities_summary", "")),
                    str(prof.get("differentiators", "")),
                    float(prof.get("fringe_rate", 0.31)),
                    float(prof.get("overhead_rate", 0.42)),
                    float(prof.get("ga_rate", 0.14)),
                    float(prof.get("target_fee", 0.08)),
                    str(prof.get("location", "")),
                    ws,
                ),
            )

        # Clear ONLY the target workspace's domain records (audit_logs stays append-only!)
        cur.execute("DELETE FROM opportunities WHERE workspace_id = ?", (ws,))
        cur.execute("DELETE FROM teaming_partners WHERE workspace_id = ?", (ws,))
        cur.execute("DELETE FROM past_performance WHERE workspace_id = ?", (ws,))

        opp_id_map: dict[int, int] = {}
        for o in snap.get("opportunities") or []:
            if not isinstance(o, dict) or not o.get("notice_id"):
                continue
            cur.execute(
                """
                INSERT INTO opportunities (
                    workspace_id, notice_id, title, agency, sub_agency, notice_type, set_aside, naics, psc,
                    estimated_value, response_deadline, posted_date, golden_hour_days_left,
                    golden_hour_stage, capture_status, incumbent_name, incumbent_contract_id,
                    incumbent_expiration, incumbent_ceiling, incumbent_obligated,
                    incumbent_vulnerability, clearance_required, contract_vehicle,
                    co_name, co_email, place_of_performance, description, shaping_actions, source, sam_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ws,
                    str(o["notice_id"]),
                    str(o.get("title", "Untitled")),
                    str(o.get("agency", "Federal Agency")),
                    str(o.get("sub_agency", "")),
                    str(o.get("notice_type", "Sources Sought")),
                    str(o.get("set_aside", "Unrestricted")),
                    str(o.get("naics", "541512")),
                    str(o.get("psc", "D302")),
                    float(o.get("estimated_value", 0.0)),
                    str(o.get("response_deadline", date.today().isoformat())),
                    str(o.get("posted_date", date.today().isoformat())),
                    int(o.get("golden_hour_days_left", 14)),
                    str(o.get("golden_hour_stage", "Prime Golden Hour")),
                    str(o.get("capture_status", "Tracking")),
                    o.get("incumbent_name"),
                    o.get("incumbent_contract_id"),
                    o.get("incumbent_expiration"),
                    float(o.get("incumbent_ceiling") or 0.0),
                    float(o.get("incumbent_obligated") or 0.0),
                    o.get("incumbent_vulnerability"),
                    str(o.get("clearance_required", "Public Trust")),
                    str(o.get("contract_vehicle", "Open Market")),
                    o.get("co_name"),
                    o.get("co_email"),
                    o.get("place_of_performance"),
                    str(o.get("description", "")),
                    str(o.get("shaping_actions", "")),
                    str(o.get("source", "Backup Restore")),
                    str(o.get("sam_url", "https://sam.gov")),
                ),
            )
            if o.get("id") is not None:
                opp_id_map[int(o["id"])] = int(cur.lastrowid)

        partner_id_map: dict[int, int] = {}
        for p in snap.get("teaming_partners") or []:
            if not isinstance(p, dict) or not p.get("company_name"):
                continue
            cur.execute(
                """
                INSERT INTO teaming_partners (
                    workspace_id, company_name, uei, role_preference, certifications, primary_naics,
                    secondary_naics, clearance_level, agency_experience, past_awards_m,
                    cpars_avg, location, core_capabilities, contact_name, contact_email
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ws,
                    str(p["company_name"]),
                    str(p.get("uei", "")),
                    str(p.get("role_preference", "Prime or Sub")),
                    str(p.get("certifications", "")),
                    str(p.get("primary_naics", "")),
                    str(p.get("secondary_naics", "")),
                    str(p.get("clearance_level", "Public Trust")),
                    str(p.get("agency_experience", "")),
                    float(p.get("past_awards_m", 0.0)),
                    float(p.get("cpars_avg", 4.5)),
                    str(p.get("location", "")),
                    str(p.get("core_capabilities", "")),
                    str(p.get("contact_name", "")),
                    str(p.get("contact_email", "")),
                ),
            )
            if p.get("id") is not None:
                partner_id_map[int(p["id"])] = int(cur.lastrowid)

        pp_count = 0
        for pp in snap.get("past_performance") or []:
            if not isinstance(pp, dict) or not pp.get("contract_number"):
                continue
            cur.execute(
                """
                INSERT OR IGNORE INTO past_performance (
                    workspace_id, contract_number, project_title, agency, role, naics, contract_value,
                    period_of_performance, cpars_rating, capabilities_tags,
                    quantified_outcomes, reference_contact
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ws,
                    str(pp["contract_number"]),
                    str(pp.get("project_title", "")),
                    str(pp.get("agency", "")),
                    str(pp.get("role", "Prime")),
                    str(pp.get("naics", "")),
                    float(pp.get("contract_value", 0.0)),
                    str(pp.get("period_of_performance", "")),
                    str(pp.get("cpars_rating", "Very Good")),
                    str(pp.get("capabilities_tags", "")),
                    str(pp.get("quantified_outcomes", "")),
                    str(pp.get("reference_contact", "")),
                ),
            )
            pp_count += 1

        for b in snap.get("bid_scorecards") or []:
            if not isinstance(b, dict) or b.get("opportunity_id") is None:
                continue
            new_oid = opp_id_map.get(int(b["opportunity_id"]))
            if not new_oid:
                continue
            cur.execute(
                """
                INSERT INTO bid_scorecards (
                    opportunity_id, customer_intimacy, technical_fit, past_performance,
                    incumbent_vulnerability, set_aside_advantage, price_competitiveness,
                    teaming_readiness, proposal_bandwidth, pwin_score, recommendation, rationale
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_oid,
                    int(b.get("customer_intimacy", 3)),
                    int(b.get("technical_fit", 3)),
                    int(b.get("past_performance", 3)),
                    int(b.get("incumbent_vulnerability", 3)),
                    int(b.get("set_aside_advantage", 3)),
                    int(b.get("price_competitiveness", 3)),
                    int(b.get("teaming_readiness", 3)),
                    int(b.get("proposal_bandwidth", 3)),
                    float(b.get("pwin_score", 50.0)),
                    str(b.get("recommendation", "Conditional Go")),
                    str(b.get("rationale", "")),
                ),
            )

        for pl in snap.get("pricing_lines") or []:
            if not isinstance(pl, dict) or pl.get("opportunity_id") is None:
                continue
            new_oid = opp_id_map.get(int(pl["opportunity_id"]))
            if not new_oid:
                continue
            cur.execute(
                "INSERT INTO pricing_lines (opportunity_id, lcat, fte, annual_hours, base_hourly_rate, role_owner) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    new_oid,
                    str(pl.get("lcat", "")),
                    float(pl.get("fte", 1.0)),
                    int(pl.get("annual_hours", 1920)),
                    float(pl.get("base_hourly_rate", 75.0)),
                    str(pl.get("role_owner", "Prime")),
                ),
            )

        for ci in snap.get("compliance_items") or []:
            if not isinstance(ci, dict) or ci.get("opportunity_id") is None:
                continue
            new_oid = opp_id_map.get(int(ci["opportunity_id"]))
            if not new_oid:
                continue
            cur.execute(
                """
                INSERT INTO compliance_items (
                    opportunity_id, req_id, section, category, requirement_text,
                    source_citation, volume, owner, status, risk_level, compliance_notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_oid,
                    str(ci.get("req_id", "REQ")),
                    str(ci.get("section", "Section C / PWS")),
                    str(ci.get("category", "Mandatory Requirement")),
                    str(ci.get("requirement_text", "")),
                    str(ci.get("source_citation", "")),
                    str(ci.get("volume", "Vol I - Technical")),
                    str(ci.get("owner", "Capture Lead")),
                    str(ci.get("status", "Not Started")),
                    str(ci.get("risk_level", "Medium")),
                    str(ci.get("compliance_notes", "")),
                ),
            )

        deal_count = 0
        for td in snap.get("teaming_deals") or []:
            if not isinstance(td, dict) or td.get("opportunity_id") is None or td.get("partner_id") is None:
                continue
            new_oid = opp_id_map.get(int(td["opportunity_id"]))
            new_pid = partner_id_map.get(int(td["partner_id"]))
            if not (new_oid and new_pid):
                continue
            cur.execute(
                """
                INSERT INTO teaming_deals (opportunity_id, partner_id, proposed_role, workshare_pct, nda_status, ta_status, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_oid,
                    new_pid,
                    str(td.get("proposed_role", "Subcontractor")),
                    float(td.get("workshare_pct", 25.0)),
                    str(td.get("nda_status", "Not Started")),
                    str(td.get("ta_status", "Not Started")),
                    str(td.get("notes", "")),
                ),
            )
            deal_count += 1

        draft_count = 0
        for dr in snap.get("proposal_drafts") or []:
            if not isinstance(dr, dict) or dr.get("opportunity_id") is None:
                continue
            new_oid = opp_id_map.get(int(dr["opportunity_id"]))
            if not new_oid:
                continue
            cur.execute(
                """
                INSERT INTO proposal_drafts (opportunity_id, section_name, win_themes, draft_markdown, status)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    new_oid,
                    str(dr.get("section_name", "Narrative")),
                    str(dr.get("win_themes", "[]")),
                    str(dr.get("draft_markdown", "")),
                    str(dr.get("status", "Pink Team")),
                ),
            )
            draft_count += 1

        counts = {
            "opportunities": len(opp_id_map),
            "partners": len(partner_id_map),
            "past_performance": pp_count,
            "teaming_deals": deal_count,
            "proposal_drafts": draft_count,
        }
        log_audit_event(
            ws,
            "workspace_backup_restored",
            "workspace",
            ws,
            artifact_bytes=raw_bytes,
            metadata={"source_workspace": str(snap.get("workspace_id", "")), **counts},
            _conn=conn,
        )
        return counts


# --- SaaS Layer: Subscriptions, Per-User Accounts (RBAC), Self-Serve Signup & Data Purge ---

VALID_USER_ROLES = ("admin", "capture_manager", "proposal_writer", "reviewer")


def hash_password(plain_password: str) -> str:
    """Hash password using PBKDF2-HMAC-SHA256 with random 16-byte salt (260,000 iterations)."""
    import secrets

    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, 260_000)
    return f"pbkdf2_sha256$260000${salt.hex()}${dk.hex()}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Constant-time PBKDF2-HMAC-SHA256 password verification."""
    import hmac

    try:
        scheme, iters_str, salt_hex, dk_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iters = int(iters_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
    except (ValueError, AttributeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, iters)
    return hmac.compare_digest(actual, expected)


def get_default_trial_days() -> int:
    try:
        return max(1, min(60, int(os.environ.get("GHB_TRIAL_DAYS", "7").strip() or "7")))
    except ValueError:
        return 7


def get_workspace_subscription(workspace_id: str) -> dict[str, Any]:
    """Return subscription, seat limit, and retention metadata for workspace_id (auto-provisions trial row)."""
    ws = (workspace_id or "default").strip() or "default"
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    trial_end = (date.today() + timedelta(days=get_default_trial_days())).isoformat()
    with db_conn(commit=True) as conn:
        row = conn.execute(
            "SELECT * FROM workspace_subscriptions WHERE workspace_id = ?", (ws,)
        ).fetchone()
        if row is None:
            conn.execute(
                """
                INSERT INTO workspace_subscriptions (
                    workspace_id, plan_tier, status, seat_limit, current_period_end, updated_at
                ) VALUES (?, 'trial', 'trialing', 3, ?, ?)
                """,
                (ws, trial_end, now),
            )
            row = conn.execute(
                "SELECT * FROM workspace_subscriptions WHERE workspace_id = ?", (ws,)
            ).fetchone()
        return dict(row)


def get_subscription_by_stripe_customer(stripe_customer_id: str) -> dict[str, Any] | None:
    if not stripe_customer_id.strip():
        return None
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM workspace_subscriptions WHERE stripe_customer_id = ?",
            (stripe_customer_id.strip(),),
        ).fetchone()
        return dict(row) if row else None


def upsert_workspace_subscription(
    workspace_id: str,
    *,
    plan_tier: str,
    status: str,
    seat_limit: int,
    stripe_customer_id: str = "",
    stripe_subscription_id: str = "",
    current_period_end: str = "",
    actor: str | None = None,
) -> None:
    ws = (workspace_id or "default").strip() or "default"
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with db_conn(commit=True) as conn:
        conn.execute(
            """
            INSERT INTO workspace_subscriptions (
                workspace_id, plan_tier, status, seat_limit,
                stripe_customer_id, stripe_subscription_id, current_period_end, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(workspace_id) DO UPDATE SET
                plan_tier = excluded.plan_tier,
                status = excluded.status,
                seat_limit = excluded.seat_limit,
                stripe_customer_id = CASE WHEN excluded.stripe_customer_id != '' THEN excluded.stripe_customer_id ELSE workspace_subscriptions.stripe_customer_id END,
                stripe_subscription_id = CASE WHEN excluded.stripe_subscription_id != '' THEN excluded.stripe_subscription_id ELSE workspace_subscriptions.stripe_subscription_id END,
                current_period_end = CASE WHEN excluded.current_period_end != '' THEN excluded.current_period_end ELSE workspace_subscriptions.current_period_end END,
                updated_at = excluded.updated_at
            """,
            (ws, plan_tier, status, int(seat_limit), stripe_customer_id, stripe_subscription_id, current_period_end, now),
        )
        log_audit_event(
            ws,
            "subscription_updated",
            "subscription",
            ws,
            metadata={"plan_tier": plan_tier, "status": status, "seat_limit": int(seat_limit)},
            actor=actor,
            _conn=conn,
        )


def update_workspace_retention_and_terms(
    workspace_id: str,
    *,
    data_retention_days: int | None = None,
    terms_version: str | None = None,
    accepted_by: str | None = None,
) -> None:
    ws = (workspace_id or "default").strip() or "default"
    get_workspace_subscription(ws)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with db_conn(commit=True) as conn:
        if data_retention_days is not None:
            conn.execute(
                "UPDATE workspace_subscriptions SET data_retention_days = ?, updated_at = ? WHERE workspace_id = ?",
                (int(data_retention_days), now, ws),
            )
            log_audit_event(
                ws,
                "retention_policy_updated",
                "compliance",
                ws,
                metadata={"data_retention_days": int(data_retention_days)},
                _conn=conn,
            )
        if terms_version is not None and accepted_by is not None:
            conn.execute(
                """
                UPDATE workspace_subscriptions
                SET terms_version = ?, terms_accepted_by = ?, terms_accepted_at = ?, updated_at = ?
                WHERE workspace_id = ?
                """,
                (terms_version, accepted_by, now, now, ws),
            )
            log_audit_event(
                ws,
                "terms_accepted",
                "compliance",
                ws,
                metadata={"terms_version": terms_version, "accepted_by": accepted_by},
                actor=accepted_by,
                _conn=conn,
            )


def list_workspace_users(workspace_id: str) -> list[dict[str, Any]]:
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, workspace_id, email, full_name, role, is_active, accepted_terms_at, created_at
            FROM workspace_users
            WHERE workspace_id = ?
            ORDER BY is_active DESC, id ASC
            """,
            (workspace_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def count_active_workspace_seats(workspace_id: str) -> int:
    with db_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM workspace_users WHERE workspace_id = ? AND is_active = 1",
            (workspace_id,),
        ).fetchone()
        return int(row[0]) if row else 0


def create_workspace_user(
    workspace_id: str,
    email: str,
    full_name: str,
    password: str,
    role: str = "proposal_writer",
    *,
    accepted_terms: bool = False,
    enforce_seat_limit: bool = True,
) -> dict[str, Any]:
    """Create a per-user workspace login with salted PBKDF2 hash and automatic seat-limit enforcement."""
    ws = (workspace_id or "default").strip()
    clean_email = email.strip().lower()
    clean_name = full_name.strip()
    clean_role = role.strip().lower()

    if not ws:
        raise ValueError("Workspace ID is required.")
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise ValueError("Enter a valid work email address.")
    if not clean_name:
        raise ValueError("Full name is required.")
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters.")
    if clean_role not in VALID_USER_ROLES:
        raise ValueError(f"Invalid role '{role}'. Must be one of {VALID_USER_ROLES}.")

    sub = get_workspace_subscription(ws)
    if enforce_seat_limit:
        if str(sub["status"]).lower() == "canceled":
            raise ValueError("Subscription is canceled. Reactivate billing before adding seats.")
        active_seats = count_active_workspace_seats(ws)
        if active_seats >= int(sub["seat_limit"]):
            raise ValueError(
                f"Seat limit reached ({active_seats}/{sub['seat_limit']} active seats on '{sub['plan_tier']}' plan). "
                "Upgrade your subscription in Company Profile to add more team members."
            )

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    pw_hash = hash_password(password)
    terms_ts = now if accepted_terms else ""

    with db_conn(commit=True) as conn:
        ensure_workspace_profile(conn, ws)
        exists = conn.execute("SELECT 1 FROM workspace_users WHERE email = ?", (clean_email,)).fetchone()
        if exists:
            raise ValueError(f"An account with email '{clean_email}' already exists.")
        cur = conn.execute(
            """
            INSERT INTO workspace_users (workspace_id, email, full_name, role, password_hash, is_active, accepted_terms_at, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (ws, clean_email, clean_name, clean_role, pw_hash, terms_ts, now),
        )
        uid = int(cur.lastrowid)
        log_audit_event(
            ws,
            "workspace_user_created",
            "workspace_user",
            str(uid),
            metadata={"email": clean_email, "role": clean_role},
            _conn=conn,
        )
        return {
            "id": uid,
            "workspace_id": ws,
            "email": clean_email,
            "full_name": clean_name,
            "role": clean_role,
            "is_active": 1,
        }


def authenticate_user_by_email(email: str, password: str) -> dict[str, Any] | None:
    """Verify email + password against workspace_users; returns safe user dict or None."""
    clean_email = email.strip().lower()
    if not clean_email or not password:
        return None
    with db_conn() as conn:
        row = conn.execute(
            "SELECT * FROM workspace_users WHERE email = ? AND is_active = 1",
            (clean_email,),
        ).fetchone()
    if not row:
        return None
    if not verify_password(password, str(row["password_hash"])):
        return None
    return {
        "id": int(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "email": str(row["email"]),
        "full_name": str(row["full_name"]),
        "role": str(row["role"]),
    }


def update_workspace_user_role_or_status(
    user_id: int,
    *,
    workspace_id: str,
    role: str | None = None,
    is_active: bool | None = None,
    new_password: str | None = None,
) -> None:
    """Strictly workspace-scoped user admin mutation (prevents cross-tenant access and last-admin lockout)."""
    with db_conn(commit=True) as conn:
        row = conn.execute(
            "SELECT * FROM workspace_users WHERE id = ? AND workspace_id = ?",
            (int(user_id), workspace_id),
        ).fetchone()
        if row is None:
            raise PermissionError(f"User {user_id} does not belong to workspace '{workspace_id}'.")

        target_role = role.strip().lower() if role is not None else str(row["role"])
        if target_role not in VALID_USER_ROLES:
            raise ValueError(f"Invalid role '{target_role}'.")
        target_active = int(bool(is_active)) if is_active is not None else int(row["is_active"])

        # Protect against deactivating/demoting the last active workspace admin
        if str(row["role"]) == "admin" and int(row["is_active"]) == 1 and (target_role != "admin" or target_active == 0):
            other_admins = conn.execute(
                "SELECT COUNT(*) FROM workspace_users WHERE workspace_id = ? AND role = 'admin' AND is_active = 1 AND id != ?",
                (workspace_id, int(user_id)),
            ).fetchone()[0]
            if int(other_admins) == 0:
                raise ValueError("Cannot demote or deactivate the last active workspace Admin.")

        if target_active == 1 and int(row["is_active"]) == 0:
            sub = conn.execute(
                "SELECT seat_limit, plan_tier FROM workspace_subscriptions WHERE workspace_id = ?", (workspace_id,)
            ).fetchone()
            limit = int(sub["seat_limit"]) if sub else 3
            active_now = conn.execute(
                "SELECT COUNT(*) FROM workspace_users WHERE workspace_id = ? AND is_active = 1", (workspace_id,)
            ).fetchone()[0]
            if int(active_now) >= limit:
                raise ValueError(f"Cannot reactivate user: seat limit reached ({active_now}/{limit}).")

        if new_password is not None:
            if len(new_password) < 10:
                raise ValueError("New password must be at least 10 characters.")
            pw_hash = hash_password(new_password)
            conn.execute(
                "UPDATE workspace_users SET role = ?, is_active = ?, password_hash = ? WHERE id = ? AND workspace_id = ?",
                (target_role, target_active, pw_hash, int(user_id), workspace_id),
            )
        else:
            conn.execute(
                "UPDATE workspace_users SET role = ?, is_active = ? WHERE id = ? AND workspace_id = ?",
                (target_role, target_active, int(user_id), workspace_id),
            )
        log_audit_event(
            workspace_id,
            "workspace_user_updated",
            "workspace_user",
            str(user_id),
            metadata={"email": str(row["email"]), "role": target_role, "is_active": target_active, "pw_reset": new_password is not None},
            _conn=conn,
        )


def self_serve_signup_workspace(
    workspace_slug: str,
    company_name: str,
    email: str,
    full_name: str,
    password: str,
    *,
    terms_version: str = "2026.01",
    seed_starter: bool = True,
) -> dict[str, Any]:
    """Self-serve tenant onboarding: creates isolated workspace, Admin user, 14-day Trial subscription, and terms record."""
    import re

    slug = re.sub(r"[^a-z0-9_-]", "", workspace_slug.strip().lower())
    if len(slug) < 3 or len(slug) > 32 or slug in {"default", "demo", "admin", "root"}:
        raise ValueError("Workspace ID must be 3–32 lowercase letters, numbers, hyphens, or underscores (not 'default'/'demo'/'admin').")
    if not company_name.strip():
        raise ValueError("Company name is required.")

    with db_conn() as conn:
        exists_ws = conn.execute("SELECT 1 FROM company_profile WHERE workspace_id = ?", (slug,)).fetchone()
        if exists_ws:
            raise ValueError(f"Workspace ID '{slug}' is already taken. Choose another slug.")

    user = create_workspace_user(
        slug,
        email,
        full_name,
        password,
        role="admin",
        accepted_terms=True,
        enforce_seat_limit=False,
    )
    with db_conn(commit=True) as conn:
        conn.execute(
            "UPDATE company_profile SET company_name = ? WHERE workspace_id = ?",
            (company_name.strip(), slug),
        )
    update_workspace_retention_and_terms(slug, terms_version=terms_version, accepted_by=user["email"])
    if seed_starter:
        seed_workspace_sample_bids(slug, reset_existing=False)
    log_audit_event(
        slug,
        "workspace_self_signup",
        "workspace",
        slug,
        metadata={"company_name": company_name.strip(), "admin_email": user["email"], "terms_version": terms_version},
        actor=f"{user['email']} (admin)",
    )
    return user


def create_password_reset_code(email: str) -> tuple[str | None, str | None, str | None]:
    """Generate a single-use 8-char password reset code (15-min TTL) for an active workspace user.

    Returns (reset_code, workspace_id, full_name) or (None, None, None) if email is unknown/inactive.
    """
    import secrets

    clean_email = (email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        return None, None, None

    with db_conn(commit=True) as conn:
        user = conn.execute(
            "SELECT id, workspace_id, full_name, is_active FROM workspace_users WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if user is None or not int(user["is_active"]):
            return None, None, None

        code = secrets.token_hex(4).upper()  # 8-char hex code
        token_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc).replace(microsecond=0)
        expires = (now + timedelta(minutes=15)).isoformat()
        # Invalidate any prior unused codes for this email
        conn.execute(
            "UPDATE password_reset_tokens SET used = 1 WHERE email = ? AND used = 0",
            (clean_email,),
        )
        conn.execute(
            """
            INSERT INTO password_reset_tokens (workspace_id, email, token_hash, expires_at, used, created_at)
            VALUES (?, ?, ?, ?, 0, ?)
            """,
            (str(user["workspace_id"]), clean_email, token_hash, expires, now.isoformat()),
        )
        log_audit_event(
            str(user["workspace_id"]),
            "password_reset_requested",
            "workspace_user",
            str(user["id"]),
            metadata={"email": clean_email},
            actor="self_serve_reset",
            _conn=conn,
        )
        return code, str(user["workspace_id"]), str(user["full_name"])


def consume_password_reset_code(email: str, code: str, new_password: str) -> tuple[bool, str]:
    """Verify a 15-min single-use reset code and update the user's PBKDF2 password hash."""
    clean_email = (email or "").strip().lower()
    clean_code = (code or "").strip().upper()
    if not clean_email or not clean_code:
        return False, "Work email and reset code are required."
    if len(new_password or "") < 10:
        return False, "New password must be at least 10 characters."

    token_hash = hashlib.sha256(clean_code.encode("utf-8")).hexdigest()
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    with db_conn(commit=True) as conn:
        tok = conn.execute(
            """
            SELECT id, workspace_id, expires_at, used
            FROM password_reset_tokens
            WHERE email = ? AND token_hash = ?
            ORDER BY id DESC LIMIT 1
            """,
            (clean_email, token_hash),
        ).fetchone()
        if tok is None or int(tok["used"]) != 0:
            return False, "Invalid or already-used reset code."
        if str(tok["expires_at"]) < now_iso:
            conn.execute("UPDATE password_reset_tokens SET used = 1 WHERE id = ?", (int(tok["id"]),))
            return False, "This reset code has expired. Request a new code."

        user = conn.execute(
            "SELECT id, workspace_id, is_active FROM workspace_users WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if user is None or not int(user["is_active"]):
            return False, "Account is not active."

        pw_hash = hash_password(new_password)
        conn.execute("UPDATE workspace_users SET password_hash = ? WHERE id = ?", (pw_hash, int(user["id"])))
        conn.execute("UPDATE password_reset_tokens SET used = 1 WHERE id = ?", (int(tok["id"]),))
        log_audit_event(
            str(user["workspace_id"]),
            "password_reset_completed",
            "workspace_user",
            str(user["id"]),
            metadata={"email": clean_email},
            actor=f"{clean_email} (reset)",
            _conn=conn,
        )
        return True, "Password updated. You can now sign in with your new password."


def get_ai_usage_today(workspace_id: str) -> int:
    """Count Gemini AI calls logged today (UTC) for workspace_id."""
    ws = (workspace_id or "default").strip() or "default"
    today_prefix = datetime.now(timezone.utc).date().isoformat()
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM audit_logs
            WHERE workspace_id = ?
              AND action LIKE 'ai_usage_%'
              AND created_at LIKE ?
            """,
            (ws, f"{today_prefix}%"),
        ).fetchone()
        return int(row["cnt"]) if row else 0


def check_and_record_ai_usage(
    workspace_id: str,
    feature_name: str,
    *,
    daily_limit: int,
) -> tuple[bool, int, int]:
    """Check daily per-workspace AI limit and atomically record 1 unit if within quota.

    Returns (allowed, used_after_or_current, daily_limit).
    """
    ws = (workspace_id or "default").strip() or "default"
    if ws == "default" or daily_limit <= 0:
        return True, 0, daily_limit
    used = get_ai_usage_today(ws)
    if used >= daily_limit:
        return False, used, daily_limit
    log_audit_event(
        ws,
        f"ai_usage_{feature_name}",
        "ai_quota",
        ws,
        metadata={"feature": feature_name, "daily_limit": daily_limit},
    )
    return True, used + 1, daily_limit


def list_owner_leads_and_tenants() -> dict[str, list[dict[str, Any]]]:
    """Founder-only (default workspace) overview of inbound demo requests and all customer tenants."""
    with db_conn() as conn:
        lead_rows = conn.execute(
            """
            SELECT id, entity_id AS email, metadata_json, created_at
            FROM audit_logs
            WHERE action = 'demo_booking_requested'
            ORDER BY id DESC
            LIMIT 100
            """
        ).fetchall()
        leads: list[dict[str, Any]] = []
        for r in lead_rows:
            try:
                meta = json.loads(str(r["metadata_json"] or "{}"))
            except json.JSONDecodeError:
                meta = {}
            leads.append(
                {
                    "Submitted": str(r["created_at"])[:16].replace("T", " "),
                    "Name": str(meta.get("name") or ""),
                    "Email": str(r["email"] or ""),
                    "Company": str(meta.get("company") or ""),
                    "NAICS": str(meta.get("naics") or ""),
                    "Notes": str(meta.get("note") or ""),
                }
            )

        sub_rows = conn.execute(
            """
            SELECT s.workspace_id,
                   COALESCE(c.company_name, s.workspace_id) AS company_name,
                   s.plan_tier,
                   s.status,
                   s.seat_limit,
                   s.current_period_end,
                   s.stripe_customer_id,
                   s.updated_at,
                   (SELECT COUNT(*) FROM workspace_users u WHERE u.workspace_id = s.workspace_id AND u.is_active = 1) AS active_seats
            FROM workspace_subscriptions s
            LEFT JOIN company_profile c ON c.workspace_id = s.workspace_id
            ORDER BY s.updated_at DESC
            """
        ).fetchall()
        tenants = [dict(r) for r in sub_rows]
    return {"demo_leads": leads, "tenants": tenants}


def purge_workspace_data(workspace_id: str) -> dict[str, int]:
    """Self-serve Right-to-Delete: permanently purge all domain data & custom avatar files for workspace_id only."""
    import shutil

    ws = (workspace_id or "").strip()
    if not ws:
        raise ValueError("Workspace ID is required.")

    with db_conn(commit=True) as conn:
        opp_del = conn.execute("DELETE FROM opportunities WHERE workspace_id = ?", (ws,)).rowcount
        partner_del = conn.execute("DELETE FROM teaming_partners WHERE workspace_id = ?", (ws,)).rowcount
        pp_del = conn.execute("DELETE FROM past_performance WHERE workspace_id = ?", (ws,)).rowcount
        conn.execute("UPDATE company_profile SET visk_avatar_path = '' WHERE workspace_id = ?", (ws,))
        counts = {
            "opportunities_purged": int(opp_del),
            "partners_purged": int(partner_del),
            "past_performance_purged": int(pp_del),
        }
        log_audit_event(
            ws,
            "workspace_data_purged",
            "compliance",
            ws,
            metadata=counts,
            _conn=conn,
        )

    # Remove per-workspace isolated avatar folder if present
    digest = hashlib.sha256(ws.encode("utf-8")).hexdigest()[:16]
    ws_asset_dir = resolve_assets_dir().resolve() / f"ws_{digest}"
    if ws_asset_dir.is_dir():
        shutil.rmtree(ws_asset_dir, ignore_errors=True)
    return counts
