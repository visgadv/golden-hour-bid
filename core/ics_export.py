"""RFC 5545 .ics calendar exporter with 48-hour and 24-hour VALARM submission reminders."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Any


def _ics_escape(text: str) -> str:
    """Escape RFC 5545 text fields."""
    cleaned = (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return cleaned.replace("\r\n", "\\n").replace("\n", "\\n")


def _parse_deadline_utc(deadline_str: str) -> datetime:
    """Convert YYYY-MM-DD response deadline to 2:00 PM ET (19:00 UTC) federal default submission cutoff."""
    try:
        d = date.fromisoformat(str(deadline_str)[:10])
    except ValueError:
        d = date.today()
    return datetime.combine(d, time(19, 0, 0), tzinfo=timezone.utc)


def build_opportunity_ics(
    opportunities: list[dict[str, Any]],
    workspace_id: str = "default",
) -> bytes:
    """Build an RFC 5545 .ics calendar containing deadline VEVENTs with 48h and 24h VALARM reminders."""
    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Golden Hour Studio//Golden Hour Bid//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:Golden Hour Bid Deadlines ({_ics_escape(workspace_id)})",
    ]

    for opp in opportunities:
        notice_id = str(opp.get("notice_id") or "OPP")
        title = str(opp.get("title") or "Federal Solicitation")
        agency = str(opp.get("agency") or "Federal Agency")
        stage = str(opp.get("notice_type") or "Submission")
        set_aside = str(opp.get("set_aside") or "Unrestricted")
        shaping = str(opp.get("shaping_actions") or "Confirm final compliance matrix and SAM.gov upload.")

        dt_start = _parse_deadline_utc(str(opp.get("response_deadline") or ""))
        dt_end = dt_start.replace(hour=min(23, dt_start.hour + 1))

        uid = f"ghb-{workspace_id}-{notice_id}@goldenhourbid.local".replace(" ", "_")
        summary = f"[{stage}] {notice_id}: {title}"
        description = (
            f"Workspace: {workspace_id}\n"
            f"Solicitation ID: {notice_id}\n"
            f"Agency: {agency}\n"
            f"Set-Aside: {set_aside}\n"
            f"Action Plan: {shaping}"
        )

        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{_ics_escape(uid)}",
                f"DTSTAMP:{now_stamp}",
                f"DTSTART:{dt_start.strftime('%Y%m%dT%H%M%SZ')}",
                f"DTEND:{dt_end.strftime('%Y%m%dT%H%M%SZ')}",
                f"SUMMARY:{_ics_escape(summary)}",
                f"DESCRIPTION:{_ics_escape(description)}",
                f"CATEGORIES:GovCon,{_ics_escape(stage)}",
                "STATUS:CONFIRMED",
                # 48-hour pre-upload reminder
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                "TRIGGER:-PT48H",
                f"DESCRIPTION:48h Golden Hour Alert — Final Red Team & upload prep for {_ics_escape(notice_id)}",
                "END:VALARM",
                # 24-hour pre-upload reminder
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                "TRIGGER:-PT24H",
                f"DESCRIPTION:24h Final Upload Lock — Submit {_ics_escape(notice_id)} ahead of SAM.gov cutoff",
                "END:VALARM",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")
