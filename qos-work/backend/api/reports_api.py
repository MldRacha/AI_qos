"""
Export & Reporting API.

Endpoints:
  GET /reports/daily          → JSON daily QoS report
  GET /reports/weekly         → JSON weekly anomaly report
  GET /export/metrics.csv     → CSV metrics export
  GET /export/report.pdf      → PDF report (requires reportlab)
"""
import csv
import io
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.models import get_db, MetricModel, AlertModel, AnomalyModel

router = APIRouter()
logger = logging.getLogger(__name__)


# ── Helpers ────────────────────────────────────────────────────────────────

def _metrics_in_range(db: Session, since: datetime, until: datetime) -> List[MetricModel]:
    return (
        db.query(MetricModel)
        .filter(MetricModel.timestamp >= since, MetricModel.timestamp <= until)
        .order_by(MetricModel.timestamp.asc())
        .all()
    )


def _alerts_in_range(db: Session, since: datetime, until: datetime) -> List[AlertModel]:
    return (
        db.query(AlertModel)
        .filter(AlertModel.created_at >= since, AlertModel.created_at <= until)
        .order_by(AlertModel.created_at.desc())
        .all()
    )


def _compute_summary(metrics: List[MetricModel]) -> Dict[str, Any]:
    """Compute aggregate statistics from a list of metric rows."""
    if not metrics:
        return {}
    latencies   = [m.latency      for m in metrics if m.latency      is not None]
    losses      = [m.packet_loss  for m in metrics if m.packet_loss  is not None]
    throughputs = [m.throughput   for m in metrics if m.throughput   is not None]
    jitters     = [m.jitter       for m in metrics if m.jitter       is not None]
    cpus        = [m.cpu_usage    for m in metrics if m.cpu_usage    is not None]

    def _stats(lst):
        if not lst:
            return {}
        return {
            "min":  round(min(lst), 3),
            "max":  round(max(lst), 3),
            "avg":  round(sum(lst) / len(lst), 3),
        }

    return {
        "sample_count": len(metrics),
        "latency_ms":       _stats(latencies),
        "packet_loss_pct":  _stats(losses),
        "throughput_mbps":  _stats(throughputs),
        "jitter_ms":        _stats(jitters),
        "cpu_usage":        _stats(cpus),
    }


# ── Daily Report ───────────────────────────────────────────────────────────

@router.get("/reports/daily", tags=["reports"])
async def daily_report(
    date: Optional[str] = Query(None, description="ISO date YYYY-MM-DD, defaults to today"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Generate a daily QoS report."""
    if date:
        since = datetime.fromisoformat(date)
    else:
        since = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    until = since + timedelta(days=1)

    metrics = _metrics_in_range(db, since, until)
    alerts  = _alerts_in_range(db, since, until)
    summary = _compute_summary(metrics)

    return {
        "report_type": "daily",
        "period": {"from": since.isoformat(), "to": until.isoformat()},
        "generated_at": datetime.utcnow().isoformat(),
        "metrics_summary": summary,
        "alerts_count": len(alerts),
        "critical_alerts": sum(1 for a in alerts if a.severity == "critical"),
        "warnings":        sum(1 for a in alerts if a.severity == "warning"),
        "alerts": [
            {
                "id": a.id,
                "title": a.title,
                "severity": a.severity,
                "agent_id": a.agent_id,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in alerts[:20]
        ],
    }


# ── Weekly Report ──────────────────────────────────────────────────────────

@router.get("/reports/weekly", tags=["reports"])
async def weekly_report(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Generate a weekly anomaly/QoS trend report."""
    until = datetime.utcnow()
    since = until - timedelta(days=7)

    metrics = _metrics_in_range(db, since, until)
    alerts  = _alerts_in_range(db, since, until)

    # Day-by-day breakdown
    daily_breakdown = []
    for day_offset in range(7):
        day_start = since + timedelta(days=day_offset)
        day_end   = day_start + timedelta(days=1)
        day_m = [m for m in metrics if day_start <= (m.timestamp or since) < day_end]
        day_a = [a for a in alerts  if day_start <= (a.created_at or since) < day_end]
        daily_breakdown.append({
            "date": day_start.date().isoformat(),
            "metrics_count": len(day_m),
            "alerts_count": len(day_a),
            "avg_latency": round(
                sum(m.latency for m in day_m if m.latency) / max(len(day_m), 1), 2
            ),
        })

    return {
        "report_type": "weekly",
        "period": {"from": since.isoformat(), "to": until.isoformat()},
        "generated_at": datetime.utcnow().isoformat(),
        "total_metrics": len(metrics),
        "total_alerts": len(alerts),
        "metrics_summary": _compute_summary(metrics),
        "daily_breakdown": daily_breakdown,
    }


# ── CSV Export ─────────────────────────────────────────────────────────────

@router.get("/export/metrics.csv", tags=["export"])
async def export_metrics_csv(
    days: int = Query(7, ge=1, le=90),
    agent_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Export metrics as a downloadable CSV file."""
    since = datetime.utcnow() - timedelta(days=days)
    q = db.query(MetricModel).filter(MetricModel.timestamp >= since)
    if agent_id:
        q = q.filter(MetricModel.agent_id == agent_id)
    rows = q.order_by(MetricModel.timestamp.asc()).all()

    output = io.StringIO()
    fieldnames = ["timestamp", "agent_id", "location", "latency", "jitter",
                  "packet_loss", "throughput", "cpu_usage", "ram_usage",
                  "active_connections"]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for m in rows:
        writer.writerow({
            "timestamp": m.timestamp.isoformat() if m.timestamp else "",
            "agent_id": m.agent_id or "",
            "location": m.location or "",
            "latency": m.latency or "",
            "jitter": m.jitter or "",
            "packet_loss": m.packet_loss or "",
            "throughput": m.throughput or "",
            "cpu_usage": m.cpu_usage or "",
            "ram_usage": m.ram_usage or "",
            "active_connections": m.active_connections or "",
        })

    output.seek(0)
    filename = f"qos_metrics_{datetime.utcnow().strftime('%Y%m%d')}.csv"
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode()),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ── PDF Export ─────────────────────────────────────────────────────────────

@router.get("/export/report.pdf", tags=["export"])
async def export_report_pdf(
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Generate and download a PDF QoS report."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.units import cm
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
    except ImportError:
        # Return a helpful error as plain text if reportlab not installed
        from fastapi.responses import PlainTextResponse
        return PlainTextResponse(
            "PDF export requires 'reportlab'. Install it with: pip install reportlab",
            status_code=503,
        )

    since = datetime.utcnow() - timedelta(days=days)
    until = datetime.utcnow()
    metrics = _metrics_in_range(db, since, until)
    alerts  = _alerts_in_range(db, since, until)
    summary = _compute_summary(metrics)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4)
    styles = getSampleStyleSheet()
    story = []

    # Title
    story.append(Paragraph(f"QoS Supervision Report — Last {days} days", styles["Title"]))
    story.append(Paragraph(f"Generated: {until.strftime('%Y-%m-%d %H:%M UTC')}", styles["Normal"]))
    story.append(Spacer(1, 0.5 * cm))

    # Summary table
    if summary:
        table_data = [["Metric", "Min", "Avg", "Max"]]
        for key, label in [
            ("latency_ms", "Latency (ms)"),
            ("packet_loss_pct", "Packet Loss (%)"),
            ("throughput_mbps", "Throughput (Mbps)"),
            ("jitter_ms", "Jitter (ms)"),
            ("cpu_usage", "CPU Usage (%)"),
        ]:
            s = summary.get(key, {})
            table_data.append([
                label,
                str(s.get("min", "N/A")),
                str(s.get("avg", "N/A")),
                str(s.get("max", "N/A")),
            ])

        t = Table(table_data, colWidths=[8 * cm, 3 * cm, 3 * cm, 3 * cm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2563EB")),
            ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
            ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID",       (0, 0), (-1, -1), 0.5, colors.grey),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F0F4FF")]),
        ]))
        story.append(t)
        story.append(Spacer(1, 0.5 * cm))

    # Alerts summary
    story.append(Paragraph(f"Alerts: {len(alerts)} total", styles["Heading2"]))
    crit = sum(1 for a in alerts if a.severity == "critical")
    warn = sum(1 for a in alerts if a.severity == "warning")
    story.append(Paragraph(f"Critical: {crit} | Warning: {warn}", styles["Normal"]))

    doc.build(story)
    buf.seek(0)
    filename = f"qos_report_{until.strftime('%Y%m%d')}.pdf"
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
