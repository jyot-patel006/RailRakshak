"""Analytics, experimental anomaly detection and MIS report exports (PDF / Excel)."""
import io
import json
from collections import Counter, defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .common import audit, setting_int
from .db import get_db, iso, utcnow
from .security import require

router = APIRouter(prefix="/api")
TAMPER_TYPES = {"SEAL_CABLE_CUT", "UNAUTHORIZED_OPENING", "UNAUTHORIZED_OPENING_OUTSIDE_STATION", "FORCED_REMOVAL",
                "ENCLOSURE_TAMPER", "SEAL_REPLACED", "SEAL_AUTH_FAILURE", "SEAL_MISSING"}


def _mins(a, b):
    return (b - a).total_seconds() / 60 if a and b else None


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


@router.get("/analytics/summary")
def analytics(days: int = 90, db: Session = Depends(get_db), _u=Depends(require("view"))):
    since = utcnow() - timedelta(days=days)
    alerts = db.scalars(select(m.Alert).where(m.Alert.created_at >= since)).all()
    incidents = db.scalars(select(m.Incident).where(m.Incident.created_at >= since)).all()
    stations = {s.id: s for s in db.scalars(select(m.Station)).all()}
    routes = db.scalars(select(m.Route)).all()
    station_route = {}
    for r in routes:
        for s in r.stops:
            station_route[s.station_id] = r.name
    by_day = defaultdict(lambda: {"tamper": 0, "suspicious": 0, "other": 0})
    for a in alerts:
        d = a.created_at.strftime("%Y-%m-%d")
        k = "tamper" if a.alert_type in TAMPER_TYPES else "suspicious" if a.severity == "MEDIUM" else "other"
        by_day[d][k] += 1
    by_type = Counter(a.alert_type for a in alerts)
    by_station = Counter(a.nearest_station_id for a in alerts if a.alert_type in TAMPER_TYPES)
    by_route = Counter(station_route.get(a.nearest_station_id, "Off-route") for a in alerts if a.alert_type in TAMPER_TYPES)
    by_sev = Counter(a.severity for a in alerts)
    hour = Counter(a.created_at.hour for a in alerts if a.alert_type in TAMPER_TYPES)
    resp = [_mins(a.created_at, a.acknowledged_at) for a in alerts]
    resol = [_mins(a.created_at, a.resolved_at) for a in alerts]
    outcomes = Counter(i.outcome for i in incidents if i.outcome)
    total_seals = db.scalars(select(m.Seal)).all()
    faults = sum(1 for i in incidents if i.outcome == "DEVICE_FAULT")
    fa = sum(1 for a in alerts if a.status == "FALSE_ALARM")
    closed = sum(1 for a in alerts if a.status in ("RESOLVED", "FALSE_ALARM"))
    return {
        "days": days, "total_alerts": len(alerts), "total_incidents": len(incidents),
        "by_day": [{"date": k, **v} for k, v in sorted(by_day.items())],
        "by_type": [{"type": k, "count": v} for k, v in by_type.most_common()],
        "by_severity": [{"severity": k, "count": v} for k, v in by_sev.items()],
        "by_station": [{"station": stations[k].name, "code": stations[k].code, "count": v, "lat": stations[k].lat,
                        "lon": stations[k].lon} for k, v in by_station.most_common(12) if k in stations],
        "by_route": [{"route": k, "count": v} for k, v in by_route.most_common()],
        "by_hour": [{"hour": h, "count": hour.get(h, 0)} for h in range(24)],
        "avg_response_min": _avg(resp), "avg_resolution_min": _avg(resol),
        "outcomes": [{"outcome": k, "count": v} for k, v in outcomes.items()],
        "false_alarm_rate": round(fa / closed, 3) if closed else None,
        "seal_failure_rate": round(faults / len(total_seals), 4) if total_seals else None,
        "officer_entered_loss_inr": sum(i.loss_inr or 0 for i in incidents),
        "officer_entered_protected_value_inr": sum(i.protected_value_inr or 0 for i in incidents),
        "note": "Values include synthetic demonstration history (flagged simulated). Prevented-loss figures are only the "
                "sum of officer-entered values on resolved incidents; the system does not estimate savings.",
    }


@router.get("/analytics/anomalies")
def anomalies(db: Session = Depends(get_db), _u=Depends(require("analytics"))):
    """EXPERIMENTAL: Isolation Forest over vibration feature records (unsupervised)."""
    rows = db.scalars(select(m.TamperEvent).where(m.TamperEvent.event_type.in_(["VIBRATION", "VIBRATION_ANOMALY"]))
                      .order_by(m.TamperEvent.id.desc()).limit(3000)).all()
    feats, meta = [], []
    for r in rows:
        try:
            f = json.loads(r.payload_raw or "{}").get("features")
        except json.JSONDecodeError:
            f = None
        if not f:
            continue
        feats.append([float(f.get("rms_g", 0)), float(f.get("peak_g", 0)), float(f.get("dom_freq_hz", 0)),
                      float(f.get("duration_s", 0)), float(f.get("speed_kmh", 0))])
        meta.append(r)
    if len(feats) < 30:
        return {"status": "insufficient_data", "samples": len(feats), "points": []}
    from sklearn.ensemble import IsolationForest
    model = IsolationForest(n_estimators=150, contamination=0.05, random_state=7).fit(feats)
    scores = model.decision_function(feats)
    preds = model.predict(feats)
    pts = [{"id": r.id, "rms_g": x[0], "peak_g": x[1], "dom_freq_hz": x[2], "duration_s": x[3], "speed_kmh": x[4],
            "score": round(float(s), 4), "anomaly": bool(p == -1), "rule_class": r.classification}
           for r, x, s, p in zip(meta, feats, scores, preds)]
    agree = sum(1 for p in pts if p["anomaly"] == (p["rule_class"] == "SUSPICIOUS"))
    return {"status": "ok", "experimental": True, "samples": len(pts), "flagged": sum(p["anomaly"] for p in pts),
            "agreement_with_rules": round(agree / len(pts), 3), "points": pts[:600],
            "note": "Trained on synthetic vibration features. Not used for alerting; requires labelled field data before use."}


# ------------------------------------------------------------------ reports
REPORTS = {
    "daily_security": ("Daily Security Report", 1),
    "weekly_theft": ("Weekly Theft / Tamper Report", 7),
    "monthly_incidents": ("Monthly Incident Analytics", 30),
    "route_risk": ("Route-wise Risk Analysis", 90),
    "station_incidents": ("Station-wise Incident Analysis", 90),
    "seal_failure": ("Seal Failure & Device Health Report", 90),
    "maintenance": ("Device Maintenance Report", 90),
    "response_time": ("Response & Resolution Time Report", 30),
}


def build_report(db, kind, days):
    title, default_days = REPORTS[kind]
    days = days or default_days
    since = utcnow() - timedelta(days=days)
    stations = {s.id: s for s in db.scalars(select(m.Station)).all()}
    trains = {t.id: t.number for t in db.scalars(select(m.Train)).all()}
    if kind in ("daily_security", "weekly_theft", "monthly_incidents", "response_time"):
        q = select(m.Alert).where(m.Alert.created_at >= since).order_by(m.Alert.created_at.desc())
        alerts = db.scalars(q).all()
        if kind == "weekly_theft":
            alerts = [a for a in alerts if a.alert_type in TAMPER_TYPES]
        head = ["Alert", "Created (UTC)", "Type", "Severity", "Train", "Nearest station", "Status", "Response (min)", "Resolution (min)", "Simulated"]
        rows = [[a.code, iso(a.created_at), a.alert_type, a.severity, trains.get(a.train_id, "-"),
                 stations[a.nearest_station_id].name if a.nearest_station_id in stations else "-", a.status,
                 _mins(a.created_at, a.acknowledged_at) and round(_mins(a.created_at, a.acknowledged_at), 1),
                 _mins(a.created_at, a.resolved_at) and round(_mins(a.created_at, a.resolved_at), 1), "yes" if a.simulated else "no"]
                for a in alerts]
        summary = [f"Alerts in period: {len(alerts)}",
                   f"Critical: {sum(1 for a in alerts if a.severity == 'CRITICAL')}",
                   f"Average response: {_avg([_mins(a.created_at, a.acknowledged_at) for a in alerts])} min",
                   f"Average resolution: {_avg([_mins(a.created_at, a.resolved_at) for a in alerts])} min"]
    elif kind in ("route_risk", "station_incidents"):
        alerts = [a for a in db.scalars(select(m.Alert).where(m.Alert.created_at >= since)).all() if a.alert_type in TAMPER_TYPES]
        c = Counter(a.nearest_station_id for a in alerts)
        if kind == "station_incidents":
            head = ["Station", "Code", "Division", "Tamper alerts", "Share %"]
            rows = [[stations[k].name, stations[k].code, stations[k].division, v, round(100 * v / max(1, len(alerts)), 1)]
                    for k, v in c.most_common() if k in stations]
        else:
            route_of = {}
            for r in db.scalars(select(m.Route)).all():
                for s in r.stops:
                    route_of[s.station_id] = r
            rc = Counter(route_of[k].name if k in route_of else "Off-route" for k in (a.nearest_station_id for a in alerts))
            head = ["Route", "Tamper alerts", "Alerts per 100 km", "Share %"]
            dist = {r.name: r.distance_km for r in db.scalars(select(m.Route)).all()}
            rows = [[k, v, round(100 * v / dist[k], 2) if dist.get(k) else "-", round(100 * v / max(1, len(alerts)), 1)] for k, v in rc.most_common()]
        summary = [f"Tamper-class alerts in period: {len(alerts)}"]
    elif kind == "seal_failure":
        seals = db.scalars(select(m.Seal)).all()
        head = ["Seal", "Device", "HW", "Firmware", "Status", "Battery %", "Online", "Reuse count", "Last seen"]
        rows = [[s.serial, s.device.device_uid if s.device else "-", s.device.hw_version if s.device else "-",
                 s.device.firmware_version if s.device else "-", s.status, s.device.battery_pct if s.device else "-",
                 "yes" if s.device and s.device.online else "no", s.reuse_count, iso(s.device.last_seen) if s.device else "-"] for s in seals]
        summary = [f"Seals: {len(seals)}", f"Retired: {sum(1 for s in seals if s.status == 'RETIRED')}",
                   f"Low battery (<{setting_int(db, 'low_battery_pct')}%): {sum(1 for s in seals if s.device and (s.device.battery_pct or 100) < setting_int(db, 'low_battery_pct'))}"]
    elif kind == "maintenance":
        recs = db.scalars(select(m.MaintenanceRecord).where(m.MaintenanceRecord.created_at >= since).order_by(m.MaintenanceRecord.id.desc())).all()
        seals = {s.id: s.serial for s in db.scalars(select(m.Seal)).all()}
        devs = {d.id: d.device_uid for d in db.scalars(select(m.Device)).all()}
        head = ["Date (UTC)", "Seal", "Device", "Action", "Result", "Notes"]
        rows = [[iso(r.created_at), seals.get(r.seal_id, "-"), devs.get(r.device_id, "-"), r.action, r.result, r.notes or ""] for r in recs]
        summary = [f"Maintenance actions: {len(recs)}"]
    else:
        raise HTTPException(404, "Unknown report")
    return title, days, head, rows, summary


@router.get("/reports/types")
def report_types(_u=Depends(require("reports"))):
    return [{"id": k, "title": v[0], "default_days": v[1]} for k, v in REPORTS.items()]


@router.get("/reports/{kind}")
def report(kind: str, fmt: str = "json", days: int = 0, db: Session = Depends(get_db), user=Depends(require("reports"))):
    if kind not in REPORTS:
        raise HTTPException(404, "Unknown report")
    title, days, head, rows, summary = build_report(db, kind, days)
    audit(db, "REPORT_GENERATED", user, "report", kind, {"format": fmt, "days": days})
    db.commit()
    stamp = utcnow().strftime("%Y%m%d-%H%M")
    if fmt == "json":
        return {"title": title, "days": days, "generated_at": iso(utcnow()), "head": head, "rows": rows, "summary": summary}
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = "Report"
        ws.append([f"RailRakshak — {title}"])
        ws["A1"].font = Font(bold=True, size=14)
        ws.append([f"Period: last {days} day(s) · Generated {iso(utcnow())} · Contains synthetic demonstration data"])
        for s in summary:
            ws.append([s])
        ws.append([])
        ws.append(head)
        for c in ws[ws.max_row]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="102A43")
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 headers={"Content-Disposition": f'attachment; filename="railrakshak-{kind}-{stamp}.xlsx"'})
    if fmt == "pdf":
        return StreamingResponse(_pdf(title, days, head, rows, summary), media_type="application/pdf",
                                 headers={"Content-Disposition": f'attachment; filename="railrakshak-{kind}-{stamp}.pdf"'})
    raise HTTPException(400, "fmt must be json, xlsx or pdf")


def _pdf(title, days, head, rows, summary, extra=None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28,
                            title=f"RailRakshak {title}")
    ss = getSampleStyleSheet()
    els = [Paragraph(f"<b>RailRakshak</b> — {title}", ss["Title"]),
           Paragraph(f"Period: last {days} day(s) · Generated {iso(utcnow())} UTC · "
                     f"<font color='#B45309'>Contains synthetic demonstration data</font>", ss["Normal"]), Spacer(1, 8)]
    for s in summary:
        els.append(Paragraph(s, ss["Normal"]))
    for e in extra or []:
        els.append(Paragraph(e, ss["Normal"]))
    els.append(Spacer(1, 10))
    body = [[str(h) for h in head]] + [["" if c is None else str(c)[:60] for c in r] for r in rows[:400]]
    if len(body) > 1:
        t = Table(body, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#102A43")),
                               ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 7),
                               ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")])]))
        els.append(t)
    else:
        els.append(Paragraph("No records in this period.", ss["Normal"]))
    doc.build(els)
    buf.seek(0)
    return buf


@router.get("/incidents/{inc_id}/report.pdf")
def incident_report(inc_id: int, db: Session = Depends(get_db), user=Depends(require("view"))):
    from .serializers import incident_dict
    i = db.get(m.Incident, inc_id)
    if not i:
        raise HTTPException(404)
    d = incident_dict(db, i, full=True)
    a = db.get(m.Alert, i.alert_id) if i.alert_id else None
    extra = [f"<b>Incident:</b> {d['code']} — {d['title']}", f"<b>Severity:</b> {d['severity']} · <b>Status:</b> {d['status']}",
             f"<b>Train / Wagon:</b> {d['train_number']} / {d['wagon_number']}",
             f"<b>Location:</b> {a.lat:.5f}, {a.lon:.5f} (±{a.accuracy_m or 0:.0f} m, {a.location_source})" if a and a.lat else "<b>Location:</b> unavailable",
             f"<b>Nearest station:</b> {d['station']['name'] if d['station'] else '-'}",
             f"<b>Assigned officer:</b> {d['assigned_officer']['name'] if d['assigned_officer'] else '-'}",
             f"<b>Outcome:</b> {d['outcome'] or '-'} · <b>Resolution:</b> {d['resolution'] or '-'}"]
    head = ["Time (UTC)", "Action", "By", "Note", "Evidence SHA-256"]
    rows = [[r["created_at"], r["action"], r["user"], r["note"] or "", (r["evidence_sha256"] or "")[:24]] for r in d["records"]]
    from .security import has_perm
    if i.status == "RESOLVED" and has_perm(user, "incidents.manage"):  # viewers may download without advancing the workflow
        i.status, i.reported_at = "REPORTED", utcnow()
        db.add(m.InvestigationRecord(incident_id=i.id, user_id=user.id, action="REPORTED", note="Incident report generated"))
    audit(db, "INCIDENT_REPORT", user, "incident", i.code)
    db.commit()
    return StreamingResponse(_pdf(f"Incident Report {d['code']}", 0, head, rows, [], extra), media_type="application/pdf",
                             headers={"Content-Disposition": f'attachment; filename="{d["code"]}.pdf"'})
