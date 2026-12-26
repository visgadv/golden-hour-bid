"""Automated security, workspace-isolation, audit-chain, watermark, and AppTest smoke suite for Golden Hour Bid."""

from __future__ import annotations

import concurrent.futures
import io
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import requests
from PIL import Image
from pypdf import PdfReader

GHB_ROOT = Path(__file__).resolve().parent.parent
if str(GHB_ROOT) not in sys.path:
    sys.path.insert(0, str(GHB_ROOT))


def _make_png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="PNG")
    return buf.getvalue()


class GoldenHourBidSecurityAndSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="ghb_test_")
        self.tmp_path = Path(self._tmp.name)
        self.db_path = self.tmp_path / "test_ghb.db"
        self.assets_dir = self.tmp_path / "assets"
        self._orig_cwd = os.getcwd()
        self._orig_env = os.environ.copy()

        os.environ["GHB_DB_PATH"] = str(self.db_path)
        os.environ["GHB_ASSETS_DIR"] = str(self.assets_dir)
        os.environ["GHB_ALLOW_DEMO_MODE"] = "true"
        for k in ("GHB_WORKSPACE_KEYS", "GHB_ACCESS_KEY", "GHB_ENV", "RAILWAY_ENVIRONMENT", "RAILWAY_PROJECT_ID"):
            os.environ.pop(k, None)
        os.chdir(GHB_ROOT)

        from core import auth, db

        auth.reset_auth_rate_limits()
        db.init_db("default")

    def tearDown(self) -> None:
        os.chdir(self._orig_cwd)
        os.environ.clear()
        os.environ.update(self._orig_env)
        self._tmp.cleanup()

    # -----------------------------------------------------------------------
    # 1. Multi-Tenant SQLite Isolation (IDOR Prevention)
    # -----------------------------------------------------------------------
    def test_multi_tenant_idor_blocked_on_all_child_tables(self) -> None:
        from core import db

        db.seed_workspace_sample_bids("ws_alpha", reset_existing=True)
        db.seed_workspace_sample_bids("ws_beta", reset_existing=True)

        alpha_opps = db.load_opportunities_df("ws_alpha")
        beta_opps = db.load_opportunities_df("ws_beta")
        alpha_partners = db.load_teaming_partners_df("ws_alpha")
        beta_partners = db.load_teaming_partners_df("ws_beta")

        alpha_opp_id = int(alpha_opps.iloc[0]["id"])
        beta_opp_id = int(beta_opps.iloc[0]["id"])
        alpha_partner_id = int(alpha_partners.iloc[0]["id"])
        beta_partner_id = int(beta_partners.iloc[0]["id"])

        # Seed child records inside ws_alpha
        db.save_bid_scorecard(
            alpha_opp_id,
            {
                "customer_intimacy": 5,
                "technical_fit": 4,
                "past_performance": 4,
                "incumbent_vulnerability": 4,
                "set_aside_advantage": 5,
                "price_competitiveness": 4,
                "teaming_readiness": 4,
                "proposal_bandwidth": 4,
                "pwin_score": 81.2,
                "recommendation": "Strong Go",
                "rationale": "Alpha internal rationale",
            },
            workspace_id="ws_alpha",
        )
        db.save_pricing_lines(
            alpha_opp_id,
            pd.DataFrame([{"lcat": "Alpha Architect", "fte": 2.0, "annual_hours": 1920, "base_hourly_rate": 110.0, "role_owner": "Prime"}]),
            workspace_id="ws_alpha",
        )
        db.replace_compliance_items(
            alpha_opp_id,
            pd.DataFrame([{"req_id": "C-1", "section": "Section C / PWS", "requirement_text": "Alpha secret req"}]),
            workspace_id="ws_alpha",
        )
        db.upsert_teaming_deal(
            alpha_opp_id, alpha_partner_id, "Subcontractor", 25.0, "Executed", "Executed", "Alpha deal", workspace_id="ws_alpha"
        )
        alpha_deals = db.load_teaming_deals_df(alpha_opp_id, workspace_id="ws_alpha")
        alpha_deal_id = int(alpha_deals.iloc[0]["id"])

        db.save_proposal_draft(
            alpha_opp_id, "Exec Summary", ["Theme A"], "Confidential alpha narrative", "Final Ready", workspace_id="ws_alpha"
        )

        # Cross-workspace READS from ws_beta must return None / empty
        self.assertIsNone(db.get_opportunity_by_id(alpha_opp_id, workspace_id="ws_beta"))
        self.assertIsNone(db.get_bid_scorecard(alpha_opp_id, workspace_id="ws_beta"))
        self.assertTrue(db.load_pricing_lines_df(alpha_opp_id, workspace_id="ws_beta").empty)
        self.assertTrue(db.load_compliance_df(alpha_opp_id, workspace_id="ws_beta").empty)
        self.assertTrue(db.load_teaming_deals_df(alpha_opp_id, workspace_id="ws_beta").empty)
        self.assertEqual(db.load_proposal_drafts(alpha_opp_id, workspace_id="ws_beta"), [])
        self.assertIsNone(db.get_saved_proposal_draft(alpha_opp_id, "Exec Summary", workspace_id="ws_beta"))

        # Cross-workspace WRITES from ws_beta must raise PermissionError
        with self.assertRaises(PermissionError):
            db.update_opportunity_capture_status(alpha_opp_id, "No-Bid", "Hijacked", workspace_id="ws_beta")
        with self.assertRaises(PermissionError):
            db.save_bid_scorecard(
                alpha_opp_id,
                {
                    "customer_intimacy": 1,
                    "technical_fit": 1,
                    "past_performance": 1,
                    "incumbent_vulnerability": 1,
                    "set_aside_advantage": 1,
                    "price_competitiveness": 1,
                    "teaming_readiness": 1,
                    "proposal_bandwidth": 1,
                    "pwin_score": 10.0,
                    "recommendation": "No-Bid",
                },
                workspace_id="ws_beta",
            )
        with self.assertRaises(PermissionError):
            db.save_pricing_lines(alpha_opp_id, pd.DataFrame(), workspace_id="ws_beta")
        with self.assertRaises(PermissionError):
            db.replace_compliance_items(alpha_opp_id, pd.DataFrame(), workspace_id="ws_beta")
        with self.assertRaises(PermissionError):
            db.upsert_teaming_deal(alpha_opp_id, beta_partner_id, "Sub", 10.0, "Sent", "Drafted", "", workspace_id="ws_beta")
        with self.assertRaises(PermissionError):
            db.upsert_teaming_deal(beta_opp_id, alpha_partner_id, "Sub", 10.0, "Sent", "Drafted", "", workspace_id="ws_beta")
        with self.assertRaises(PermissionError):
            db.delete_teaming_deal(alpha_deal_id, workspace_id="ws_beta")
        with self.assertRaises(PermissionError):
            db.save_proposal_draft(alpha_opp_id, "Exec Summary", [], "Tampered", "Final Ready", workspace_id="ws_beta")

        # Confirm ws_alpha data stayed completely intact
        self.assertEqual(db.get_bid_scorecard(alpha_opp_id, workspace_id="ws_alpha")["pwin_score"], 81.2)
        self.assertEqual(len(db.load_teaming_deals_df(alpha_opp_id, workspace_id="ws_alpha")), 1)
        self.assertEqual(
            db.get_saved_proposal_draft(alpha_opp_id, "Exec Summary", workspace_id="ws_alpha")["draft_markdown"],
            "Confidential alpha narrative",
        )

    # -----------------------------------------------------------------------
    # 2. Deterministic Hash-Chained Audit Log & WAL Concurrency
    # -----------------------------------------------------------------------
    def test_deterministic_audit_hash_chain_and_tamper_detection(self) -> None:
        from core import db

        diag = db.get_db_diagnostics()
        self.assertEqual(diag["journal_mode"], "WAL")

        r1 = db.log_audit_event("ws_audit", "export_pdf", "proposal_draft", "1:Exec", artifact_bytes=b"pdf-bytes-1")
        r2 = db.log_audit_event("ws_audit", "export_ics", "opportunity", "1", artifact_bytes=b"ics-bytes-2")
        db.log_audit_event("ws_other", "export_csv", "compliance_matrix", "2", artifact_bytes=b"csv-bytes")

        self.assertEqual(r1["prev_hash"], "GENESIS")
        self.assertEqual(r2["prev_hash"], r1["event_hash"])
        self.assertEqual(len(r1["artifact_sha256"]), 64)

        df_audit = db.load_audit_logs_df("ws_audit")
        df_other = db.load_audit_logs_df("ws_other")
        self.assertEqual(len(df_audit), 2)
        self.assertEqual(len(df_other), 1)

        ok, count, _ = db.verify_audit_chain("ws_audit")
        self.assertTrue(ok)
        self.assertEqual(count, 2)

        # Concurrent appends under WAL mode must preserve an unbroken hash chain
        def _write(i: int):
            return db.log_audit_event("ws_concurrent", "export_pdf", "proposal", str(i), artifact_bytes=f"doc-{i}".encode())

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(_write, range(12)))

        ok_c, count_c, _ = db.verify_audit_chain("ws_concurrent")
        self.assertTrue(ok_c)
        self.assertEqual(count_c, 12)

        # Tampering a stored row must break deterministic verification
        conn = sqlite3.connect(str(self.db_path))
        conn.execute(
            "UPDATE audit_logs SET action = 'tampered_action' WHERE workspace_id = 'ws_audit' AND id = ?",
            (int(df_audit["id"].min()),),
        )
        conn.commit()
        conn.close()

        ok_after, _, msg = db.verify_audit_chain("ws_audit")
        self.assertFalse(ok_after)
        self.assertIn("Hash mismatch", msg)

    # -----------------------------------------------------------------------
    # 3. Per-Workspace Visk Avatar Isolation
    # -----------------------------------------------------------------------
    def test_visk_avatar_per_workspace_isolation(self) -> None:
        from core import visk_assets

        ref_a, err_a = visk_assets.save_validated_visk_avatar(_make_png_bytes((255, 0, 0)), "red.png", "acme-1")
        ref_b, err_b = visk_assets.save_validated_visk_avatar(_make_png_bytes((0, 0, 255)), "blue.png", "acme_1")
        self.assertIsNone(err_a)
        self.assertIsNone(err_b)
        self.assertNotEqual(ref_a, ref_b)

        path_a = visk_assets.resolve_visk_avatar_file(ref_a, workspace_id="acme-1")
        path_b = visk_assets.resolve_visk_avatar_file(ref_b, workspace_id="acme_1")
        self.assertNotEqual(path_a, path_b)
        self.assertNotEqual(path_a.read_bytes(), path_b.read_bytes())

        fallback = visk_assets.resolve_visk_avatar_file(ref_a, workspace_id="intruder_ws")
        self.assertEqual(fallback.name, "visk_default.png")

    # -----------------------------------------------------------------------
    # 4. Watermarking Gating, SHA-256 Digest & .ics Exports
    # -----------------------------------------------------------------------
    def test_pdf_and_markdown_watermark_require_server_verified_approval(self) -> None:
        from core import db, ics_export, proposal_engine

        opp = db.load_opportunities_df("default").iloc[0].to_dict()
        company = db.get_company_profile("default")
        pp = db.load_past_performance_df("default")

        # Client dropdown saying Final Ready without approved_verified=True MUST keep DRAFT watermark
        unverified_pdf = proposal_engine.build_capability_pdf_bytes(
            company,
            opp,
            pp,
            "# Narrative\nDraft body",
            workspace_id="default",
            draft_status="Final Ready",
            approved_verified=False,
            audit_id="GHB-000001",
        )
        unverified_text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(unverified_pdf)).pages)
        self.assertIn("DRAFT — UNAPPROVED", unverified_text)
        self.assertIn("SHA256:", unverified_text)
        self.assertIn("GHB-000001", unverified_text)

        # Only when approved_verified=True AND Final Ready is the diagonal DRAFT watermark omitted
        verified_pdf = proposal_engine.build_capability_pdf_bytes(
            company,
            opp,
            pp,
            "# Narrative\nFinal body",
            workspace_id="default",
            draft_status="Final Ready",
            approved_verified=True,
            audit_id="GHB-000002",
        )
        verified_text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(verified_pdf)).pages)
        self.assertNotIn("DRAFT —", verified_text)
        self.assertIn("APPROVED / FINAL", verified_text)
        self.assertIn("GHB-000002", verified_text)

        md_draft = proposal_engine.build_watermarked_markdown(
            "Hello proposal",
            workspace_id="default",
            solicitation_id=opp["notice_id"],
            draft_status="Final Ready",
            approved_verified=False,
        ).decode("utf-8")
        self.assertIn("DRAFT — UNAPPROVED", md_draft)
        self.assertIn("Content-SHA256:", md_draft)

        ics_bytes = ics_export.build_opportunity_ics([opp], workspace_id="default")
        self.assertIn(b"TRIGGER:-PT48H", ics_bytes)
        self.assertIn(b"TRIGGER:-PT24H", ics_bytes)

    # -----------------------------------------------------------------------
    # 5. SAM.gov API Key Redaction & Estimated Value Parsing
    # -----------------------------------------------------------------------
    def test_sam_api_key_redacted_and_award_amount_parsed(self) -> None:
        from core import govcon_apis

        secret = "SAM_SUPER_SECRET_TOKEN_98765"
        with patch("core.govcon_apis.requests.get") as mock_get:
            mock_get.side_effect = requests.ConnectionError(
                f"HTTPSConnectionPool: Failed for https://api.sam.gov/opportunities/v2/search?api_key={secret}&ncode=541512"
            )
            rows, err = govcon_apis.fetch_sam_opportunities(secret, "541512")
            self.assertEqual(rows, [])
            self.assertIsNotNone(err)
            self.assertNotIn(secret, err or "")
            self.assertIn("[REDACTED]", err or "")

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "opportunitiesData": [
                {
                    "solicitationNumber": "VA-99",
                    "title": "Test Award",
                    "fullParentPathName": "VA.OIT",
                    "type": "r",
                    "award": {"amount": "4250000"},
                }
            ]
        }
        with patch("core.govcon_apis.requests.get", return_value=mock_resp):
            rows, err = govcon_apis.fetch_sam_opportunities(secret, "541512")
            self.assertIsNone(err)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["estimated_value"], 4250000.0)

    # -----------------------------------------------------------------------
    # 6. Auth Fail-Closed in Production & Auth Unlock Audit Trail
    # -----------------------------------------------------------------------
    def test_apptest_prod_fail_closed_when_keys_missing(self) -> None:
        from streamlit.testing.v1 import AppTest

        os.environ["GHB_ENV"] = "production"
        os.environ["GHB_ALLOW_DEMO_MODE"] = "false"
        at = AppTest.from_file(str(GHB_ROOT / "streamlit_app.py"), default_timeout=20).run()
        self.assertFalse(at.exception, str(at.exception))
        self.assertEqual(len(at.error), 1)
        self.assertIn("GHB_WORKSPACE_KEYS", at.error[0].value)

    def test_apptest_auth_gate_unlock_and_deny_logged(self) -> None:
        from core import db
        from streamlit.testing.v1 import AppTest

        os.environ["GHB_WORKSPACE_KEYS"] = "ws_alpha:alpha-secret,ws_beta:beta-secret"
        at = AppTest.from_file(str(GHB_ROOT / "streamlit_app.py"), default_timeout=20).run()
        self.assertFalse(at.exception, str(at.exception))

        at.text_input(key="gate_ws_id").set_value("ws_alpha")
        at.text_input(key="gate_ws_key").set_value("wrong-key")
        next(b for b in at.button if b.label == "Unlock workspace").click().run()
        self.assertFalse(at.exception, str(at.exception))
        self.assertTrue(any("Invalid Workspace ID" in e.value for e in at.error))

        at.text_input(key="gate_ws_id").set_value("ws_alpha")
        at.text_input(key="gate_ws_key").set_value("alpha-secret")
        next(b for b in at.button if b.label == "Unlock workspace").click().run()
        self.assertFalse(at.exception, str(at.exception))
        self.assertEqual(at.session_state["workspace_id"], "ws_alpha")

        audit_df = db.load_audit_logs_df("ws_alpha")
        actions = set(audit_df["action"].tolist())
        self.assertIn("workspace_unlock_denied", actions)
        self.assertIn("workspace_unlocked", actions)

    # -----------------------------------------------------------------------
    # 7. Opportunity Edit / Delete & Workspace-Isolated JSON Backup
    # -----------------------------------------------------------------------
    def test_opportunity_edit_delete_and_isolated_json_backup(self) -> None:
        import json
        from core import db

        db.seed_workspace_sample_bids("ws_alpha", reset_existing=True)
        db.seed_workspace_sample_bids("ws_beta", reset_existing=True)

        alpha_opp = db.load_opportunities_df("ws_alpha").iloc[0].to_dict()
        alpha_id = int(alpha_opp["id"])

        # Cross-workspace edit/delete blocked
        with self.assertRaises(PermissionError):
            db.update_opportunity_details(
                alpha_id,
                {**alpha_opp, "title": "Hijacked Title"},
                workspace_id="ws_beta",
            )
        with self.assertRaises(PermissionError):
            db.delete_opportunity(alpha_id, workspace_id="ws_beta")

        # Owner edit succeeds & logs audit
        db.update_opportunity_details(
            alpha_id,
            {**alpha_opp, "title": "Updated Alpha Title", "capture_status": "Active Capture"},
            workspace_id="ws_alpha",
        )
        refreshed = db.get_opportunity_by_id(alpha_id, workspace_id="ws_alpha")
        self.assertIsNotNone(refreshed)
        self.assertEqual(refreshed["title"], "Updated Alpha Title")

        # Isolated JSON backup includes ONLY ws_alpha
        raw_backup = db.export_workspace_backup_json("ws_alpha")
        snap = json.loads(raw_backup.decode("utf-8"))
        self.assertEqual(snap["workspace_id"], "ws_alpha")
        self.assertTrue(snap["audit_chain_status"]["verified"])
        self.assertTrue(all(o["workspace_id"] == "ws_alpha" for o in snap["opportunities"]))
        self.assertTrue(all(p["workspace_id"] == "ws_alpha" for p in snap["teaming_partners"]))
        self.assertTrue(all(a["workspace_id"] == "ws_alpha" for a in snap["audit_logs"]))

        # Owner delete succeeds & cascades cleanly
        self.assertTrue(db.delete_opportunity(alpha_id, workspace_id="ws_alpha"))
        self.assertIsNone(db.get_opportunity_by_id(alpha_id, workspace_id="ws_alpha"))

    # -----------------------------------------------------------------------
    # 8. Gemini AI Engine (Help, Scanned-PDF OCR, Proposal Enhance) & Redaction
    # -----------------------------------------------------------------------
    def test_gemini_ai_helpers_and_key_redaction(self) -> None:
        from core import ai_engine, db

        os.environ.pop("GEMINI_API_KEY", None)
        self.assertIsNone(ai_engine.get_gemini_config())
        ans, err = ai_engine.ask_visk_help("How do I export a PDF?")
        self.assertIsNone(ans)
        self.assertIn("GEMINI_API_KEY", err or "")

        secret = "AIza_TEST_SECRET_KEY_77777"
        cfg = {"api_key": secret, "model": "gemini-3.8-flash"}

        # Error path must never leak GEMINI_API_KEY
        with patch("core.ai_engine.requests.post") as mock_post:
            mock_post.side_effect = requests.ConnectionError(f"Connection failed key={secret}")
            _, err_msg = ai_engine.ask_visk_help("How does PTW work?", gemini_cfg=cfg)
            self.assertIsNotNone(err_msg)
            self.assertNotIn(secret, err_msg or "")

        # Success paths for Help, Scanned-PDF OCR, and Proposal Draft Enhance
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "--- PAGE 1 ---\nThe contractor shall provide Zero-Trust support."}]}}]
        }
        with patch("core.ai_engine.requests.post", return_value=mock_resp) as mock_post:
            help_ans, help_err = ai_engine.ask_visk_help("How does FAR 52.219-14 work?", gemini_cfg=cfg)
            self.assertIsNone(help_err)
            self.assertIn("Zero-Trust", help_ans or "")
            # Confirm key passed strictly in header, never query string
            call_kwargs = mock_post.call_args.kwargs
            self.assertEqual(call_kwargs["headers"]["x-goog-api-key"], secret)
            self.assertNotIn(secret, mock_post.call_args.args[0])

            ocr_text, ocr_err = ai_engine.ocr_scanned_pdf_with_gemini(b"%PDF-1.4 fake", "scan.pdf", gemini_cfg=cfg)
            self.assertIsNone(ocr_err)
            self.assertIn("--- PAGE 1 ---", ocr_text or "")

            opp = db.load_opportunities_df("default").iloc[0].to_dict()
            company = db.get_company_profile("default")
            pp = db.load_past_performance_df("default")
            comp = db.load_compliance_df(int(opp["id"]), workspace_id="default")
            draft_md, draft_err = ai_engine.enhance_proposal_draft_with_gemini(
                "Exec Summary", company, opp, pp, comp, ["Theme 1"], "Base draft", gemini_cfg=cfg
            )
            self.assertIsNone(draft_err)
            self.assertTrue(bool(draft_md))

    # -----------------------------------------------------------------------
    # 9. Enterprise Exports (.docx Proposal, NDA/TA, Gate Brief PDF), Red-Team & Alerts
    # -----------------------------------------------------------------------
    def test_docx_exports_red_team_gate_brief_and_alerts(self) -> None:
        import xml.etree.ElementTree as ET
        import zipfile
        from core import ai_engine, alerts, db, docx_export, proposal_engine

        opp = db.load_opportunities_df("default").iloc[0].to_dict()
        company = db.get_company_profile("default")
        pp = db.load_past_performance_df("default")
        comp = db.load_compliance_df(int(opp["id"]), workspace_id="default")
        partner = db.load_teaming_partners_df("default").iloc[0].to_dict()

        # 1. Proposal .docx (unverified Final Ready MUST stay DRAFT watermarked)
        docx_draft = docx_export.build_proposal_docx_bytes(
            company,
            opp,
            pp,
            comp,
            ["Theme 1"],
            "## Technical Approach\nOur world-class team delivers 99.9% uptime.",
            section_name="Vol I — Technical",
            workspace_id="default",
            draft_status="Final Ready",
            approved_verified=False,
            audit_id="GHB-000010",
        )
        with zipfile.ZipFile(io.BytesIO(docx_draft)) as zf:
            doc_xml = zf.read("word/document.xml").decode("utf-8")
            hdr_xml = zf.read("word/header1.xml").decode("utf-8")
            ftr_xml = zf.read("word/footer1.xml").decode("utf-8")
            # Confirm valid XML parsing
            ET.fromstring(doc_xml)
            ET.fromstring(hdr_xml)
            ET.fromstring(ftr_xml)
            self.assertIn("DRAFT — UNAPPROVED", hdr_xml)
            self.assertIn("GHB-000010", ftr_xml)

        # 2. Mutual NDA & FAR 52.219-14 Teaming Agreement .docx
        for kind, expected_phrase in [("nda", "Mutual Non-Disclosure"), ("ta", "Teaming Agreement Term Sheet")]:
            tdoc = docx_export.build_teaming_doc_docx_bytes(
                kind,
                company,
                partner,
                opp,
                user_role="Prime",
                workshare_pct=30.0,
                far_summary="Compliant with FAR 52.219-14: 70.0% >= 50%",
                workspace_id="default",
                audit_id="GHB-000011",
            )
            with zipfile.ZipFile(io.BytesIO(tdoc)) as zf:
                body = zf.read("word/document.xml").decode("utf-8")
                ET.fromstring(body)
                self.assertIn(expected_phrase, body)
                self.assertIn(partner["company_name"], body)

        # 3. Shipley Deterministic Red-Team Grader + Mocked Gemini Critique
        rt = ai_engine.evaluate_draft_red_team_deterministic(
            "We deliver world-class synergy with 99.9% SLA.", comp, pp
        )
        self.assertIn("world-class", rt["buzzword_hits"])
        self.assertGreaterEqual(rt["readiness_score"], 0.0)
        self.assertIn(rt["adjectival_rating"], {"Outstanding", "Good", "Acceptable", "Marginal", "Unacceptable"})

        mock_rt_resp = MagicMock()
        mock_rt_resp.status_code = 200
        mock_rt_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "## Verdict: Acceptable\nAdd CPARS citations."}]}}]
        }
        with patch("core.ai_engine.requests.post", return_value=mock_rt_resp):
            rt_md, rt_err = ai_engine.run_ai_red_team_review(
                "Vol I", opp, comp, "Draft body", rt, gemini_cfg={"api_key": "AIza_TEST", "model": "gemini-3.8-flash"}
            )
            self.assertIsNone(rt_err)
            self.assertIn("Acceptable", rt_md or "")

        # 4. Executive Capture Gate Brief PDF
        gate_pdf = proposal_engine.build_executive_gate_brief_pdf(
            company,
            opp,
            {"customer_intimacy": 5, "technical_fit": 4, "past_performance": 4, "incumbent_vulnerability": 4},
            78.5,
            "Strong Go",
            "Strong VA OIT alignment.",
            {"wrap_multiplier": 2.15, "multi_year_total": 18500000.0, "prime_share_pct": 72.0},
            workspace_id="default",
            audit_id="GHB-000012",
        )
        gate_text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(gate_pdf)).pages)
        self.assertIn("Strong Go", gate_text)
        self.assertIn("78.5%", gate_text)
        self.assertIn("GHB-000012", gate_text)

        # 5. Workspace-Isolated Capture Alert Digest + .eml + Mocked Slack Delivery
        digest = alerts.build_workspace_alert_digest("default")
        self.assertIn("GOLDEN HOUR BID", digest["text_body"])
        eml_bytes = alerts.build_alert_eml_bytes(digest, "bd@company.com")
        self.assertIn(b"To: bd@company.com", eml_bytes)

        mock_slack = MagicMock()
        mock_slack.status_code = 200
        with patch("core.alerts.requests.post", return_value=mock_slack) as mock_post:
            ok_s, _ = alerts.send_slack_alert(digest, "default", webhook_url="https://hooks.slack.com/services/T/B/X")
            self.assertTrue(ok_s)
            self.assertFalse(mock_post.call_args.kwargs.get("allow_redirects", True))
        audit_actions = set(db.load_audit_logs_df("default")["action"].tolist())
        self.assertIn("alert_digest_sent", audit_actions)

    # -----------------------------------------------------------------------
    # 10. Tightening Pass: Live Days Left, Slack SSRF, Auth Lockout, CRUD & Backup Restore
    # -----------------------------------------------------------------------
    def test_tightening_live_countdown_ssrf_lockout_crud_and_restore(self) -> None:
        from datetime import date, timedelta
        from core import alerts, auth, db

        # 1. Dynamic live golden_hour_days_left (never stale!)
        due_in_3 = (date.today() + timedelta(days=3)).isoformat()
        overdue_2 = (date.today() - timedelta(days=2)).isoformat()
        oid_soon = db.upsert_opportunity(
            {
                "notice_id": "LIVE-SOON-01",
                "title": "Soon Due",
                "agency": "VA",
                "notice_type": "Sources Sought",
                "response_deadline": due_in_3,
                "golden_hour_days_left": 99,  # stale DB value should be ignored on read
            },
            workspace_id="ws_tight",
        )
        oid_over = db.upsert_opportunity(
            {
                "notice_id": "LIVE-OVER-02",
                "title": "Overdue Bid",
                "agency": "DHS",
                "notice_type": "RFP / Solicitation",
                "response_deadline": overdue_2,
                "golden_hour_days_left": 45,
            },
            workspace_id="ws_tight",
        )
        self.assertEqual(db.get_opportunity_by_id(oid_soon, workspace_id="ws_tight")["golden_hour_days_left"], 3)
        self.assertEqual(db.get_opportunity_by_id(oid_over, workspace_id="ws_tight")["golden_hour_days_left"], -2)
        tight_df = db.load_opportunities_df("ws_tight")
        self.assertEqual(int(tight_df.loc[tight_df["id"] == oid_soon, "golden_hour_days_left"].iloc[0]), 3)
        self.assertEqual(int(tight_df.loc[tight_df["id"] == oid_over, "golden_hour_days_left"].iloc[0]), -2)

        # 2. Slack SSRF strict allowlist
        for bad_url in [
            "https://169.254.169.254/latest/meta-data/",
            "https://evil.example.com/services/T/B/X",
            "http://hooks.slack.com/services/T/B/X",
            "https://hooks.slack.com/not-services/abc",
            "https://user:pass@hooks.slack.com/services/T/B/X",
        ]:
            ok_u, _ = alerts.validate_slack_webhook_url(bad_url)
            self.assertFalse(ok_u, f"Expected SSRF rejection for {bad_url}")
        self.assertTrue(alerts.validate_slack_webhook_url("https://hooks.slack.com/services/T00/B00/XXX")[0])
        self.assertTrue(alerts.validate_slack_webhook_url("https://hooks.gov-slack.com/services/T00/B00/XXX")[0])

        # 3. Auth gate brute-force lockout
        os.environ["GHB_WORKSPACE_KEYS"] = "ws_lock:real-secret"
        auth.reset_auth_rate_limits()
        for _ in range(auth.MAX_FAILED_BEFORE_LOCKOUT):
            self.assertFalse(auth.verify_and_authorize_workspace("ws_lock", "bad-guess"))
        self.assertGreater(auth.get_lockout_remaining_seconds("ws_lock"), 0)
        # Even the real key is rejected while locked out
        self.assertFalse(auth.verify_and_authorize_workspace("ws_lock", "real-secret"))
        lock_actions = set(db.load_audit_logs_df("ws_lock")["action"].tolist())
        self.assertIn("workspace_unlock_throttled", lock_actions)
        auth.reset_auth_rate_limits()
        os.environ.pop("GHB_WORKSPACE_KEYS", None)

        # 4. Past Performance & Teaming Partner Edit/Delete + IDOR guard
        db.seed_workspace_sample_bids("ws_crud_a", reset_existing=True)
        db.seed_workspace_sample_bids("ws_crud_b", reset_existing=True)
        pp_row = db.load_past_performance_df("ws_crud_a").iloc[0].to_dict()
        partner_row = db.load_teaming_partners_df("ws_crud_a").iloc[0].to_dict()

        with self.assertRaises(PermissionError):
            db.update_past_performance(int(pp_row["id"]), {**pp_row, "project_title": "Hijack"}, workspace_id="ws_crud_b")
        with self.assertRaises(PermissionError):
            db.delete_past_performance(int(pp_row["id"]), workspace_id="ws_crud_b")
        with self.assertRaises(PermissionError):
            db.update_teaming_partner(int(partner_row["id"]), {**partner_row, "company_name": "Hijack"}, workspace_id="ws_crud_b")
        with self.assertRaises(PermissionError):
            db.delete_teaming_partner(int(partner_row["id"]), workspace_id="ws_crud_b")

        db.update_past_performance(int(pp_row["id"]), {**pp_row, "project_title": "Updated CPARS"}, workspace_id="ws_crud_a")
        db.update_teaming_partner(int(partner_row["id"]), {**partner_row, "company_name": "Updated Partner LLC"}, workspace_id="ws_crud_a")
        self.assertIn("Updated CPARS", db.load_past_performance_df("ws_crud_a")["project_title"].tolist())
        self.assertIn("Updated Partner LLC", db.load_teaming_partners_df("ws_crud_a")["company_name"].tolist())

        # 5. Full JSON Backup -> Wipe -> Restore round-trip (isolating ws_crud_b)
        backup_bytes = db.export_workspace_backup_json("ws_crud_a")
        b_count_before = len(db.load_opportunities_df("ws_crud_b"))
        restored = db.restore_workspace_backup_json(backup_bytes, workspace_id="ws_crud_a")
        self.assertGreater(restored["opportunities"], 0)
        self.assertGreater(restored["partners"], 0)
        self.assertGreater(restored["past_performance"], 0)
        self.assertEqual(len(db.load_opportunities_df("ws_crud_b")), b_count_before)
        ok_chain, _, _ = db.verify_audit_chain("ws_crud_a")
        self.assertTrue(ok_chain)

        # Owner deletes succeed
        pp_id_after = int(db.load_past_performance_df("ws_crud_a").iloc[0]["id"])
        partner_id_after = int(db.load_teaming_partners_df("ws_crud_a").iloc[0]["id"])
        self.assertTrue(db.delete_past_performance(pp_id_after, workspace_id="ws_crud_a"))
        self.assertTrue(db.delete_teaming_partner(partner_id_after, workspace_id="ws_crud_a"))

    # -----------------------------------------------------------------------
    # 11. SaaS Layer: Self-Serve Signup, RBAC, Seat Enforcement, Stripe Webhooks, PG & Purge
    # -----------------------------------------------------------------------
    def test_saas_signup_rbac_stripe_webhooks_postgres_and_purge(self) -> None:
        import hashlib
        import hmac
        import json
        import time
        from core import billing, compliance_legal, db, pg_adapter

        # 1. Self-serve signup creates isolated workspace + Admin user + 3-seat Trial + Terms log
        admin_u = db.self_serve_signup_workspace(
            "apex-gov",
            "Apex GovCon LLC",
            "ceo@apexgov.com",
            "Jordan Rivera",
            "StrongPass#2026!",
            seed_starter=True,
        )
        self.assertEqual(admin_u["workspace_id"], "apex-gov")
        self.assertEqual(admin_u["role"], "admin")
        self.assertIsNotNone(db.authenticate_user_by_email("ceo@apexgov.com", "StrongPass#2026!"))
        self.assertIsNone(db.authenticate_user_by_email("ceo@apexgov.com", "WrongPass#2026!"))

        # Add 2 more seats up to Trial seat_limit=3
        u2 = db.create_workspace_user("apex-gov", "writer@apexgov.com", "Alex Writer", "WriterPass#2026!", role="proposal_writer")
        db.create_workspace_user("apex-gov", "rev@apexgov.com", "Sam Reviewer", "ReviewPass#2026!", role="reviewer")
        # 4th seat must be blocked automatically by Trial 3-seat cap
        with self.assertRaises(ValueError):
            db.create_workspace_user("apex-gov", "fourth@apexgov.com", "Extra Seat", "FourthPass#2026!", role="proposal_writer")

        # Last-admin demotion protection & cross-workspace user IDOR protection
        with self.assertRaises(ValueError):
            db.update_workspace_user_role_or_status(int(admin_u["id"]), workspace_id="apex-gov", role="reviewer")
        with self.assertRaises(PermissionError):
            db.update_workspace_user_role_or_status(int(u2["id"]), workspace_id="default", is_active=False)

        # 2. Stripe Webhook HMAC verification + replay check + automatic seat expansion to 5 seats
        wh_secret = "whsec_test_signing_secret_999"
        event_payload = {
            "id": "evt_test_1",
            "type": "checkout.session.completed",
            "data": {
                "object": {
                    "customer": "cus_apex123",
                    "subscription": "sub_apex456",
                    "client_reference_id": "apex-gov",
                    "metadata": {"workspace_id": "apex-gov", "plan_tier": "growth"},
                }
            },
        }
        raw_evt = json.dumps(event_payload).encode("utf-8")
        ts_now = int(time.time())
        good_sig = hmac.new(wh_secret.encode("utf-8"), f"{ts_now}.".encode("utf-8") + raw_evt, hashlib.sha256).hexdigest()
        self.assertTrue(billing.verify_stripe_webhook_signature(raw_evt, f"t={ts_now},v1={good_sig}", wh_secret))
        self.assertFalse(billing.verify_stripe_webhook_signature(raw_evt, f"t={ts_now},v1=forged", wh_secret))
        old_ts = ts_now - 600
        old_sig = hmac.new(wh_secret.encode("utf-8"), f"{old_ts}.".encode("utf-8") + raw_evt, hashlib.sha256).hexdigest()
        self.assertFalse(billing.verify_stripe_webhook_signature(raw_evt, f"t={old_ts},v1={old_sig}", wh_secret))

        ok_ev, _ = billing.process_stripe_event(event_payload)
        self.assertTrue(ok_ev)
        sub_after = db.get_workspace_subscription("apex-gov")
        self.assertEqual(sub_after["plan_tier"], "growth")
        self.assertEqual(sub_after["status"], "active")
        self.assertEqual(int(sub_after["seat_limit"]), 5)

        # Now 4th seat succeeds automatically under Growth plan!
        u4 = db.create_workspace_user("apex-gov", "fourth@apexgov.com", "Extra Seat", "FourthPass#2026!", role="capture_manager")
        self.assertEqual(u4["role"], "capture_manager")

        # Cancel webhook blocks adding further seats
        billing.process_stripe_event(
            {"type": "customer.subscription.deleted", "data": {"object": {"id": "sub_apex456", "customer": "cus_apex123"}}}
        )
        with self.assertRaises(ValueError):
            db.create_workspace_user("apex-gov", "fifth@apexgov.com", "Blocked Seat", "FifthPass#2026!", role="reviewer")

        # 3. PostgreSQL scaling schema & adapter check
        pg_sql = (GHB_ROOT / "migrations" / "postgres_schema.sql").read_text(encoding="utf-8")
        for tbl in ("company_profile", "opportunities", "audit_logs", "workspace_users", "workspace_subscriptions"):
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {tbl}", pg_sql)
        self.assertEqual(pg_adapter.get_storage_backend_info()["backend"], "sqlite_wal")
        os.environ["GHB_DATABASE_URL"] = "postgresql://user:pass@host:5432/ghb"
        self.assertEqual(pg_adapter.get_storage_backend_info()["backend"], "postgresql")
        os.environ.pop("GHB_DATABASE_URL", None)

        # 4. GovCon Trust Brief, Retention Policy & Right-to-Delete Workspace Purge (isolated!)
        trust_md = compliance_legal.build_trust_and_dpa_markdown("apex-gov", "Apex GovCon LLC", 180).decode("utf-8")
        self.assertIn("Zero-Training AI", trust_md)
        self.assertIn("Data Ownership", trust_md)
        db.update_workspace_retention_and_terms("apex-gov", data_retention_days=180)
        self.assertEqual(int(db.get_workspace_subscription("apex-gov")["data_retention_days"]), 180)

        default_before = len(db.load_opportunities_df("default"))
        purged = db.purge_workspace_data("apex-gov")
        self.assertGreater(purged["opportunities_purged"], 0)
        self.assertTrue(db.load_opportunities_df("apex-gov").empty)
        self.assertEqual(len(db.load_opportunities_df("default")), default_before)
        ok_chain, _, _ = db.verify_audit_chain("apex-gov")
        self.assertTrue(ok_chain)
        self.assertIn("workspace_data_purged", set(db.load_audit_logs_df("apex-gov")["action"].tolist()))

    # -----------------------------------------------------------------------
    # 12. All 6 App Routes + Dark/Light Mode + Ask Visk Help AppTest Smoke Check
    # -----------------------------------------------------------------------
    def test_apptest_all_routes_render_cleanly(self) -> None:
        from streamlit.testing.v1 import AppTest

        routes = [
            None,
            "app_pages/golden_hour_radar.py",
            "app_pages/bid_intelligence.py",
            "app_pages/rfp_shredder.py",
            "app_pages/teaming_hub.py",
            "app_pages/proposal_studio.py",
            "app_pages/company_profile.py",
        ]
        for page_path in routes:
            with self.subTest(page=page_path or "home"):
                at = AppTest.from_file(str(GHB_ROOT / "streamlit_app.py"), default_timeout=20).run()
                if page_path is not None:
                    at.switch_page(page_path).run()
                self.assertFalse(at.exception, f"{page_path}: {at.exception}")

        # Verify Light mode toggle & Ask Visk Help with mocked GEMINI_API_KEY
        os.environ["GEMINI_API_KEY"] = "AIza_MOCK_KEY_FOR_APPTEST"
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Use Bid / No-Bid to compute PWin."}]}}]
        }
        with patch("core.ai_engine.requests.post", return_value=mock_resp):
            at = AppTest.from_file(str(GHB_ROOT / "streamlit_app.py"), default_timeout=20).run()
            self.assertFalse(at.exception, str(at.exception))
            at.toggle(key="ghb_light_mode_toggle").set_value(True).run()
            self.assertFalse(at.exception, str(at.exception))
            self.assertEqual(at.session_state["ghb_theme_mode"], "light")

    # -----------------------------------------------------------------------
    # 13. Checkout Return Sync, Trial Countdown & Single-Container Gateway
    # -----------------------------------------------------------------------
    def test_checkout_return_sync_trial_status_and_gateway_webhook(self) -> None:
        import asyncio
        import hashlib
        import hmac
        import json
        import time
        from datetime import date, timedelta

        import ghb_server
        from core import billing, db

        # 1. Trial status helper
        tomorrow = (date.today() + timedelta(days=5)).isoformat()
        yesterday = (date.today() - timedelta(days=2)).isoformat()
        t_active = billing.get_trial_status({"plan_tier": "trial", "status": "trialing", "current_period_end": tomorrow})
        self.assertTrue(t_active["is_trial"])
        self.assertFalse(t_active["is_expired"])
        self.assertGreaterEqual(t_active["days_remaining"], 4)

        t_exp = billing.get_trial_status({"plan_tier": "trial", "status": "trialing", "current_period_end": yesterday})
        self.assertTrue(t_exp["is_expired"])
        self.assertEqual(t_exp["days_remaining"], 0)

        t_paid = billing.get_trial_status({"plan_tier": "growth", "status": "active", "current_period_end": tomorrow})
        self.assertTrue(t_paid["is_paid_active"])
        self.assertFalse(t_paid["is_trial"])

        # 2. Checkout return verification (strict tenant ownership check!)
        db.get_workspace_subscription("launch-ws")
        os.environ["STRIPE_SECRET_KEY"] = "sk_test_mock_123"
        mock_sess = MagicMock()
        mock_sess.raise_for_status.return_value = None
        mock_sess.json.return_value = {
            "id": "cs_test_999",
            "status": "complete",
            "payment_status": "paid",
            "customer": "cus_launch999",
            "subscription": "sub_launch999",
            "metadata": {"workspace_id": "launch-ws", "plan_tier": "growth"},
        }
        with patch("core.billing.requests.get", return_value=mock_sess):
            # Cross-tenant hijack must fail
            ok_hijack, msg_hijack = billing.verify_and_sync_checkout_session("cs_test_999", "other-ws")
            self.assertFalse(ok_hijack)
            self.assertIn("does not belong", msg_hijack)

            # Matching workspace succeeds and upgrades plan immediately
            ok_sync, _ = billing.verify_and_sync_checkout_session("cs_test_999", "launch-ws")
            self.assertTrue(ok_sync)
            sub_now = db.get_workspace_subscription("launch-ws")
            self.assertEqual(sub_now["plan_tier"], "growth")
            self.assertEqual(sub_now["status"], "active")
            self.assertEqual(int(sub_now["seat_limit"]), 5)

        # 3. Single-container gateway /health & /webhooks/stripe
        health_resp = asyncio.run(ghb_server.health_endpoint(MagicMock()))
        health_body = json.loads(health_resp.body.decode("utf-8"))
        self.assertEqual(health_resp.status_code, 200)
        self.assertEqual(health_body["status"], "ok")
        self.assertEqual(health_body["db_journal_mode"], "WAL")

        wh_secret = "whsec_gateway_secret_2026"
        os.environ["STRIPE_WEBHOOK_SECRET"] = wh_secret
        payload_bytes = json.dumps(
            {
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "customer": "cus_ent777",
                        "subscription": "sub_ent777",
                        "metadata": {"workspace_id": "launch-ws", "plan_tier": "enterprise"},
                    }
                },
            }
        ).encode("utf-8")
        ts_now = int(time.time())
        good_sig = hmac.new(wh_secret.encode("utf-8"), f"{ts_now}.".encode("utf-8") + payload_bytes, hashlib.sha256).hexdigest()

        async def _fake_body() -> bytes:
            return payload_bytes

        bad_req = MagicMock()
        bad_req.body = _fake_body
        bad_req.headers = {"stripe-signature": f"t={ts_now},v1=deadbeef"}
        bad_resp = asyncio.run(ghb_server.stripe_webhook_endpoint(bad_req))
        self.assertEqual(bad_resp.status_code, 400)

        good_req = MagicMock()
        good_req.body = _fake_body
        good_req.headers = {"stripe-signature": f"t={ts_now},v1={good_sig}"}
        good_resp = asyncio.run(ghb_server.stripe_webhook_endpoint(good_req))
        self.assertEqual(good_resp.status_code, 200)
        sub_ent = db.get_workspace_subscription("launch-ws")
        self.assertEqual(sub_ent["plan_tier"], "enterprise")
        self.assertEqual(int(sub_ent["seat_limit"]), 25)

    # -----------------------------------------------------------------------
    # 14. Public Executive Landing Page & Conversion Gate Smoke Check
    # -----------------------------------------------------------------------
    def test_public_landing_page_renders_cleanly_when_gated(self) -> None:
        from streamlit.testing.v1 import AppTest

        os.environ["GHB_WORKSPACE_KEYS"] = "default:StrongProdSecret#2026"
        os.environ["GHB_ALLOW_DEMO_MODE"] = "true"
        at = AppTest.from_file(str(GHB_ROOT / "streamlit_app.py"), default_timeout=20).run()
        self.assertFalse(at.exception, str(at.exception))
        # Verify landing light-mode toggle works without error
        at.toggle(key="ghb_landing_light_toggle").set_value(True).run()
        self.assertFalse(at.exception, str(at.exception))
        self.assertEqual(at.session_state["ghb_theme_mode"], "light")

    # -----------------------------------------------------------------------
    # 15. GSA CALC+ Benchmarks, Multi-Year BOE, DOCX Shred, CO Q&A, Diff & 1-Page CapStmt
    # -----------------------------------------------------------------------
    def test_calc_benchmarks_multiyear_docx_shred_qa_diff_and_capability_statement(self) -> None:
        import zipfile
        from core import db, docx_export, govcon_apis, proposal_engine, rfp_shredder, scoring

        # 1. GSA CALC+ API parser (mocked OpenSearch hits envelope)
        mock_calc = MagicMock()
        mock_calc.raise_for_status.return_value = None
        mock_calc.json.return_value = {
            "hits": {
                "hits": [
                    {"_source": {"labor_category": "Senior Cloud Architect", "vendor_name": "Alpha", "current_price": 150.0, "min_years_experience": 8, "education_level": "BA", "business_size": "s"}},
                    {"_source": {"labor_category": "Senior Cloud Architect", "vendor_name": "Beta", "current_price": 180.0, "min_years_experience": 10, "education_level": "MA", "business_size": "s"}},
                    {"_source": {"labor_category": "Senior Cloud Architect", "vendor_name": "Gamma", "current_price": 210.0, "min_years_experience": 12, "education_level": "MA", "business_size": "o"}},
                ]
            }
        }
        with patch("core.govcon_apis.requests.get", return_value=mock_calc):
            csum, crows, cerr = govcon_apis.fetch_gsa_calc_labor_rates("Senior Cloud Architect", min_experience=5, business_size="Small Business")
        self.assertIsNone(cerr)
        self.assertEqual(csum["min_rate"], 150.0)
        self.assertEqual(csum["median_rate"], 180.0)
        self.assertEqual(csum["max_rate"], 210.0)
        self.assertEqual(len(crows), 3)

        # 2. Multi-Year Base + Option Schedule with ODCs/Travel
        sched_df, sched_tot = scoring.build_multiyear_pricing_schedule(
            1_000_000.0, period_years=5, escalation_rate=0.03, annual_odc_travel=50_000.0
        )
        self.assertEqual(len(sched_df), 5)
        self.assertEqual(sched_df.iloc[0]["period"], "Base Year")
        self.assertEqual(sched_df.iloc[4]["period"], "Option Year 4")
        self.assertGreater(sched_tot["grand_total"], 5_250_000.0)

        # 3. Native .docx RFP extraction + CO Q&A generation + .docx Q&A export + Amendment Diff
        company = db.get_company_profile("default")
        opp = db.load_opportunities_df("default").iloc[0].to_dict()
        pp_df = db.load_past_performance_df("default")
        sample_base_text = (
            "SECTION C — PWS\n"
            "C.1 The contractor shall maintain FedRAMP Moderate authorization and 99.9% uptime.\n"
            "C.2 All key personnel must hold an active Secret clearance by Day 1.\n"
            "SECTION L — INSTRUCTIONS\n"
            "L.1 Proposals shall not exceed 25 pages in 12-point Times New Roman.\n"
            "FAR 52.219-14 applies to this solicitation. Due 2026-06-01.\n"
        )
        sample_amend_text = (
            "SECTION C — PWS\n"
            "C.1 The contractor shall maintain FedRAMP Moderate authorization and 99.9% uptime.\n"
            "C.3 The contractor shall provide 24x7x365 SOC triage within 15 minutes.\n"
            "SECTION L — INSTRUCTIONS\n"
            "L.1 Proposals shall not exceed 30 pages in 12-point Times New Roman.\n"
            "FAR 52.219-14 and DFARS 252.204-7012 apply. Extended due date 2026-06-15.\n"
        )
        # Wrap sample_base_text inside a valid .docx using our OOXML builder and extract it back!
        sample_docx = docx_export.build_proposal_docx_bytes(
            company, opp, pp_df, pd.DataFrame(), [], sample_base_text, section_name="PWS", workspace_id="default"
        )
        parsed = rfp_shredder.extract_text_from_upload(sample_docx, "Solicitation_PWS.docx")
        self.assertIsNone(parsed["error"])
        self.assertIn("FedRAMP Moderate", parsed["text"])

        shred = rfp_shredder.shred_rfp_text(parsed["text"])
        qa_df = rfp_shredder.generate_co_questions_from_requirements(shred["matrix_df"], opp["title"], opp["notice_id"])
        self.assertGreaterEqual(len(qa_df), 2)
        qa_docx = docx_export.build_co_questions_docx_bytes(company, opp, qa_df, workspace_id="default", audit_id="AUD-QA1")
        with zipfile.ZipFile(io.BytesIO(qa_docx)) as zf:
            xml_str = zf.read("word/document.xml").decode("utf-8")
            self.assertIn("Solicitation Questions", xml_str)

        diff = rfp_shredder.diff_solicitation_amendments(sample_base_text, sample_amend_text)
        self.assertGreaterEqual(len(diff["added_reqs_df"]), 1)
        self.assertTrue(any("252.204-7012" in c for c in diff["added_clauses"]))
        self.assertIn("2026-06-15", diff["added_dates"])

        # 4. 1-Page Tailored Capability Statement PDF + Sources Sought Market Research Section
        cap_pdf = proposal_engine.build_one_page_capability_statement_pdf(
            company, opp, pp_df, workspace_id="default", audit_id="AUD-CAP1"
        )
        cap_reader = PdfReader(io.BytesIO(cap_pdf))
        self.assertEqual(len(cap_reader.pages), 1)
        cap_text = cap_reader.pages[0].extract_text() or ""
        self.assertIn("CAPABILITY STATEMENT", cap_text)
        self.assertIn("CORPORATE SNAPSHOT", cap_text)

        rfi_md = proposal_engine.generate_section_draft(
            "Sources Sought / RFI Capability Response", company, opp, pp_df, shred["matrix_df"], ["Theme 1"]
        )
        self.assertIn("Market Research Questionnaire Responses", rfi_md)

    # -----------------------------------------------------------------------
    # 16. Hard Paywall, 7-Day Stripe Auto-Trial, AI Daily Cap, PW Reset & Owner Console
    # -----------------------------------------------------------------------
    def test_paywall_seven_day_trial_ai_quota_password_reset_and_owner_leads(self) -> None:
        from datetime import date, timedelta
        from core import billing, db

        # 1. Hard paywall logic
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        tomorrow = (date.today() + timedelta(days=5)).isoformat()
        self.assertFalse(billing.is_workspace_access_locked({"plan_tier": "trial", "status": "trialing", "current_period_end": yesterday}, "default")[0])
        self.assertFalse(billing.is_workspace_access_locked({"plan_tier": "trial", "status": "trialing", "current_period_end": yesterday}, "demo")[0])
        self.assertFalse(billing.is_workspace_access_locked({"plan_tier": "trial", "status": "trialing", "current_period_end": tomorrow}, "acme-gov")[0])
        self.assertTrue(billing.is_workspace_access_locked({"plan_tier": "trial", "status": "trialing", "current_period_end": yesterday}, "acme-gov")[0])
        self.assertTrue(billing.is_workspace_access_locked({"plan_tier": "growth", "status": "canceled", "current_period_end": tomorrow}, "acme-gov")[0])
        self.assertTrue(billing.is_workspace_access_locked({"plan_tier": "growth", "status": "past_due", "current_period_end": tomorrow}, "acme-gov")[0])

        # 2. Stripe Checkout includes trial_period_days=7 and payment_method_collection=always on first-time checkout
        os.environ["STRIPE_SECRET_KEY"] = "sk_test_7day"
        os.environ["STRIPE_PRICE_GROWTH"] = "price_growth_1495"
        os.environ["GHB_TRIAL_DAYS"] = "7"
        mock_co = MagicMock()
        mock_co.raise_for_status.return_value = None
        mock_co.json.return_value = {"id": "cs_7day_01", "url": "https://checkout.stripe.com/c/pay/cs_7day_01"}
        with patch("core.billing.requests.post", return_value=mock_co) as post_mock:
            url, err = billing.create_checkout_session("trial-ws", "growth", "ceo@trial.gov", include_trial=True)
        self.assertIsNone(err)
        self.assertTrue(url and url.startswith("https://checkout.stripe.com/"))
        sent_form = post_mock.call_args.kwargs["data"]
        self.assertEqual(sent_form["subscription_data[trial_period_days]"], "7")
        self.assertEqual(sent_form["payment_method_collection"], "always")

        # 3. Daily AI usage quota enforced per customer workspace
        ok1, u1, cap1 = db.check_and_record_ai_usage("quota-ws", "red_team", daily_limit=2)
        ok2, u2, _ = db.check_and_record_ai_usage("quota-ws", "draft", daily_limit=2)
        ok3, u3, _ = db.check_and_record_ai_usage("quota-ws", "ocr", daily_limit=2)
        self.assertTrue(ok1 and ok2)
        self.assertFalse(ok3)
        self.assertEqual((u1, u2, u3, cap1), (1, 2, 2, 2))

        # 4. Self-serve Password Reset token lifecycle (single-use)
        db.self_serve_signup_workspace("reset-ws", "Reset Gov LLC", "lead@resetgov.com", "Alex Reset", "InitialPass#2026!", seed_starter=False)
        code, r_ws, _ = db.create_password_reset_code("lead@resetgov.com")
        self.assertEqual(r_ws, "reset-ws")
        self.assertEqual(len(code or ""), 8)
        ok_bad, _ = db.consume_password_reset_code("lead@resetgov.com", "WRONGCOD", "NewStrongPass#2026!")
        self.assertFalse(ok_bad)
        ok_good, _ = db.consume_password_reset_code("lead@resetgov.com", code or "", "NewStrongPass#2026!")
        self.assertTrue(ok_good)
        # Replay must fail
        ok_replay, _ = db.consume_password_reset_code("lead@resetgov.com", code or "", "AnotherPass#2026!")
        self.assertFalse(ok_replay)
        # New password works for login!
        authed = db.authenticate_user_by_email("lead@resetgov.com", "NewStrongPass#2026!")
        self.assertIsNotNone(authed)

        # 5. Founder console aggregates demo leads & customer tenants
        db.log_audit_event("default", "demo_booking_requested", "lead", "buyer@prime.com", metadata={"name": "Sam Buyer", "company": "Prime LLC", "naics": "541512"})
        owner_view = db.list_owner_leads_and_tenants()
        self.assertTrue(any(r["Email"] == "buyer@prime.com" for r in owner_view["demo_leads"]))
        self.assertTrue(any(t["workspace_id"] == "reset-ws" for t in owner_view["tenants"]))


if __name__ == "__main__":
    unittest.main()
