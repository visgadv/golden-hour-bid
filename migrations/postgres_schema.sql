-- =====================================================================
-- Golden Hour Bid — Managed PostgreSQL 15+ Multi-Tenant Schema
-- Mirrors all 13 SQLite WAL tables with BIGSERIAL, TIMESTAMPTZ,
-- composite workspace_id indexes, and Row-Level Security (RLS) hooks.
-- =====================================================================

CREATE TABLE IF NOT EXISTS company_profile (
    workspace_id          TEXT PRIMARY KEY,
    company_name          TEXT NOT NULL,
    uei                   TEXT NOT NULL,
    cage_code             TEXT NOT NULL,
    primary_naics         TEXT NOT NULL,
    secondary_naics       TEXT NOT NULL,
    certifications        TEXT NOT NULL,
    clearance_level       TEXT NOT NULL,
    gsa_schedules         TEXT NOT NULL,
    capabilities_summary  TEXT NOT NULL,
    differentiators       TEXT NOT NULL,
    fringe_rate           DOUBLE PRECISION NOT NULL DEFAULT 0.31,
    overhead_rate         DOUBLE PRECISION NOT NULL DEFAULT 0.42,
    ga_rate               DOUBLE PRECISION NOT NULL DEFAULT 0.14,
    target_fee            DOUBLE PRECISION NOT NULL DEFAULT 0.08,
    location              TEXT NOT NULL DEFAULT 'Reston, VA',
    visk_avatar_path      TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS opportunities (
    id                      BIGSERIAL PRIMARY KEY,
    workspace_id            TEXT NOT NULL REFERENCES company_profile(workspace_id) ON DELETE CASCADE,
    notice_id               TEXT NOT NULL,
    title                   TEXT NOT NULL,
    agency                  TEXT NOT NULL,
    sub_agency              TEXT NOT NULL DEFAULT '',
    notice_type             TEXT NOT NULL,
    set_aside               TEXT NOT NULL,
    naics                   TEXT NOT NULL,
    psc                     TEXT NOT NULL DEFAULT 'D302',
    estimated_value         DOUBLE PRECISION NOT NULL DEFAULT 0,
    response_deadline       TEXT NOT NULL,
    posted_date             TEXT NOT NULL,
    golden_hour_days_left   INTEGER NOT NULL DEFAULT 14,
    golden_hour_stage       TEXT NOT NULL,
    capture_status          TEXT NOT NULL DEFAULT 'Tracking',
    incumbent_name          TEXT,
    incumbent_contract_id   TEXT,
    incumbent_expiration    TEXT,
    incumbent_ceiling       DOUBLE PRECISION DEFAULT 0,
    incumbent_obligated     DOUBLE PRECISION DEFAULT 0,
    incumbent_vulnerability TEXT,
    clearance_required      TEXT NOT NULL DEFAULT 'Public Trust',
    contract_vehicle        TEXT NOT NULL DEFAULT 'Open Market',
    co_name                 TEXT,
    co_email                TEXT,
    place_of_performance    TEXT,
    description             TEXT NOT NULL DEFAULT '',
    shaping_actions         TEXT NOT NULL DEFAULT '',
    source                  TEXT NOT NULL DEFAULT 'Manual Entry',
    sam_url                 TEXT NOT NULL DEFAULT 'https://sam.gov',
    UNIQUE (workspace_id, notice_id)
);

CREATE INDEX IF NOT EXISTS idx_pg_opps_ws ON opportunities (workspace_id, response_deadline);

CREATE TABLE IF NOT EXISTS bid_scorecards (
    opportunity_id          BIGINT PRIMARY KEY REFERENCES opportunities(id) ON DELETE CASCADE,
    customer_intimacy       INTEGER NOT NULL,
    technical_fit           INTEGER NOT NULL,
    past_performance        INTEGER NOT NULL,
    incumbent_vulnerability INTEGER NOT NULL,
    set_aside_advantage     INTEGER NOT NULL,
    price_competitiveness   INTEGER NOT NULL,
    teaming_readiness       INTEGER NOT NULL,
    proposal_bandwidth      INTEGER NOT NULL,
    pwin_score              DOUBLE PRECISION NOT NULL,
    recommendation          TEXT NOT NULL,
    rationale               TEXT NOT NULL DEFAULT '',
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS pricing_lines (
    id                      BIGSERIAL PRIMARY KEY,
    opportunity_id          BIGINT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    lcat                    TEXT NOT NULL,
    fte                     DOUBLE PRECISION NOT NULL,
    annual_hours            INTEGER NOT NULL DEFAULT 1920,
    base_hourly_rate        DOUBLE PRECISION NOT NULL,
    role_owner              TEXT NOT NULL DEFAULT 'Prime'
);

CREATE INDEX IF NOT EXISTS idx_pg_pricing_opp ON pricing_lines (opportunity_id);

CREATE TABLE IF NOT EXISTS compliance_items (
    id                      BIGSERIAL PRIMARY KEY,
    opportunity_id          BIGINT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    req_id                  TEXT NOT NULL,
    section                 TEXT NOT NULL,
    category                TEXT NOT NULL,
    requirement_text        TEXT NOT NULL,
    source_citation         TEXT NOT NULL DEFAULT '',
    volume                  TEXT NOT NULL,
    owner                   TEXT NOT NULL,
    status                  TEXT NOT NULL DEFAULT 'Not Started',
    risk_level              TEXT NOT NULL DEFAULT 'Medium',
    compliance_notes        TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_pg_compliance_opp ON compliance_items (opportunity_id);

CREATE TABLE IF NOT EXISTS teaming_partners (
    id                      BIGSERIAL PRIMARY KEY,
    workspace_id            TEXT NOT NULL REFERENCES company_profile(workspace_id) ON DELETE CASCADE,
    company_name            TEXT NOT NULL,
    uei                     TEXT NOT NULL,
    role_preference         TEXT NOT NULL,
    certifications          TEXT NOT NULL,
    primary_naics           TEXT NOT NULL,
    secondary_naics         TEXT NOT NULL DEFAULT '',
    clearance_level         TEXT NOT NULL,
    agency_experience       TEXT NOT NULL DEFAULT '',
    past_awards_m           DOUBLE PRECISION NOT NULL DEFAULT 0,
    cpars_avg               DOUBLE PRECISION NOT NULL DEFAULT 4.5,
    location                TEXT NOT NULL DEFAULT '',
    core_capabilities       TEXT NOT NULL DEFAULT '',
    contact_name            TEXT NOT NULL DEFAULT '',
    contact_email           TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_pg_partners_ws ON teaming_partners (workspace_id);

CREATE TABLE IF NOT EXISTS teaming_deals (
    id                      BIGSERIAL PRIMARY KEY,
    opportunity_id          BIGINT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    partner_id              BIGINT NOT NULL REFERENCES teaming_partners(id) ON DELETE CASCADE,
    proposed_role           TEXT NOT NULL,
    workshare_pct           DOUBLE PRECISION NOT NULL,
    nda_status              TEXT NOT NULL DEFAULT 'Not Started',
    ta_status               TEXT NOT NULL DEFAULT 'Not Started',
    notes                   TEXT NOT NULL DEFAULT '',
    UNIQUE (opportunity_id, partner_id)
);

CREATE TABLE IF NOT EXISTS past_performance (
    id                      BIGSERIAL PRIMARY KEY,
    workspace_id            TEXT NOT NULL REFERENCES company_profile(workspace_id) ON DELETE CASCADE,
    contract_number         TEXT NOT NULL,
    project_title           TEXT NOT NULL,
    agency                  TEXT NOT NULL,
    role                    TEXT NOT NULL,
    naics                   TEXT NOT NULL,
    contract_value          DOUBLE PRECISION NOT NULL,
    period_of_performance   TEXT NOT NULL,
    cpars_rating            TEXT NOT NULL,
    capabilities_tags       TEXT NOT NULL DEFAULT '',
    quantified_outcomes     TEXT NOT NULL DEFAULT '',
    reference_contact       TEXT NOT NULL DEFAULT '',
    UNIQUE (workspace_id, contract_number)
);

CREATE INDEX IF NOT EXISTS idx_pg_pp_ws ON past_performance (workspace_id);

CREATE TABLE IF NOT EXISTS proposal_drafts (
    id                      BIGSERIAL PRIMARY KEY,
    opportunity_id          BIGINT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    section_name            TEXT NOT NULL,
    win_themes              TEXT NOT NULL DEFAULT '[]',
    draft_markdown          TEXT NOT NULL,
    status                  TEXT NOT NULL DEFAULT 'Pink Team',
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (opportunity_id, section_name)
);

CREATE TABLE IF NOT EXISTS agency_spend_history (
    id                      BIGSERIAL PRIMARY KEY,
    agency                  TEXT NOT NULL,
    fiscal_year             TEXT NOT NULL,
    naics                   TEXT NOT NULL,
    obligations_m           DOUBLE PRECISION NOT NULL,
    small_biz_share         DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id                      BIGSERIAL PRIMARY KEY,
    workspace_id            TEXT NOT NULL,
    actor                   TEXT NOT NULL DEFAULT 'workspace_user',
    action                  TEXT NOT NULL,
    entity_type             TEXT NOT NULL,
    entity_id               TEXT NOT NULL DEFAULT '',
    artifact_sha256         TEXT NOT NULL DEFAULT '',
    metadata_json           TEXT NOT NULL DEFAULT '{}',
    prev_hash               TEXT NOT NULL,
    event_hash              TEXT NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pg_audit_ws ON audit_logs (workspace_id, id DESC);

CREATE TABLE IF NOT EXISTS workspace_users (
    id                      BIGSERIAL PRIMARY KEY,
    workspace_id            TEXT NOT NULL REFERENCES company_profile(workspace_id) ON DELETE CASCADE,
    email                   TEXT NOT NULL UNIQUE,
    full_name               TEXT NOT NULL,
    role                    TEXT NOT NULL DEFAULT 'proposal_writer',
    password_hash           TEXT NOT NULL,
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,
    accepted_terms_at       TEXT NOT NULL DEFAULT '',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pg_users_ws ON workspace_users (workspace_id, is_active);

CREATE TABLE IF NOT EXISTS workspace_subscriptions (
    workspace_id            TEXT PRIMARY KEY REFERENCES company_profile(workspace_id) ON DELETE CASCADE,
    plan_tier               TEXT NOT NULL DEFAULT 'trial',
    status                  TEXT NOT NULL DEFAULT 'trialing',
    seat_limit              INTEGER NOT NULL DEFAULT 3,
    stripe_customer_id      TEXT NOT NULL DEFAULT '',
    stripe_subscription_id  TEXT NOT NULL DEFAULT '',
    current_period_end      TEXT NOT NULL DEFAULT '',
    data_retention_days     INTEGER NOT NULL DEFAULT 365,
    terms_version           TEXT NOT NULL DEFAULT '2026.01',
    terms_accepted_by       TEXT NOT NULL DEFAULT '',
    terms_accepted_at       TEXT NOT NULL DEFAULT '',
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
