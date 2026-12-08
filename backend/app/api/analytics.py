from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import func, select
import csv
import io
from datetime import datetime, timedelta

from app.core.dependencies import get_db, require_role
from app.models.maintenance_request import MaintenanceRequest, StatusEnum, CategoryEnum
from app.models.work_order import WorkOrder, WorkOrderAssignment, WOStatusEnum
from app.models.user import User, RoleEnum
from app.models.maintenance_record import MaintenanceRecord
from app.models.location import Location
from app.models.audit_log import AuditLog

router = APIRouter()

EVALUATION_PERIOD_DAYS = 30
MANUAL_BASELINE_HOURS = 156.0


def _operational_request_ids(db: Session):
    submitted_request_ids = select(AuditLog.entity_id).where(
        AuditLog.entity_type == "MaintenanceRequest",
        AuditLog.action == "Submitted Request",
        AuditLog.entity_id.isnot(None)
    )
    return select(MaintenanceRequest.id).where(
        MaintenanceRequest.id.in_(submitted_request_ids),
        ~MaintenanceRequest.description.ilike("%[MANUAL ERA]%"),
        ~MaintenanceRequest.description.ilike("%[TEST]%"),
        ~MaintenanceRequest.description.ilike("%[DEMO]%"),
        ~MaintenanceRequest.description.ilike("%test entry%")
    )


def _operational_requests(db: Session):
    return db.query(MaintenanceRequest).filter(
        MaintenanceRequest.id.in_(_operational_request_ids(db))
    )


def _average_report_to_assignment_hours(db: Session, now: datetime) -> tuple[float | None, int]:
    period_start = now - timedelta(days=EVALUATION_PERIOD_DAYS)
    operational_request_ids = _operational_request_ids(db)
    assignments = db.query(
        MaintenanceRequest.id,
        MaintenanceRequest.submitted_at,
        func.min(WorkOrderAssignment.assigned_at)
    ).join(
        WorkOrder, WorkOrder.request_id == MaintenanceRequest.id
    ).join(
        WorkOrderAssignment, WorkOrderAssignment.work_order_id == WorkOrder.id
    ).filter(
        MaintenanceRequest.id.in_(operational_request_ids),
        MaintenanceRequest.submitted_at >= period_start,
        MaintenanceRequest.submitted_at < now,
        WorkOrderAssignment.assigned_at >= MaintenanceRequest.submitted_at,
        WorkOrderAssignment.assigned_at <= now
    ).group_by(
        MaintenanceRequest.id,
        MaintenanceRequest.submitted_at
    ).all()

    durations = [
        (assigned_at - submitted_at).total_seconds() / 3600
        for _, submitted_at, assigned_at in assignments
    ]
    return (sum(durations) / len(durations) if durations else None, len(durations))


@router.get("/overview")
def get_overview(db: Session = Depends(get_db), user: User = Depends(require_role(["admin", "supervisor"]))):
    requests = _operational_requests(db)
    total_reqs = requests.count()
    open_reqs = requests.filter(
        MaintenanceRequest.status.in_([StatusEnum.submitted, StatusEnum.triaged, StatusEnum.approved, StatusEnum.in_progress])
    ).count()
    completed_reqs = requests.filter(
        MaintenanceRequest.status.in_([StatusEnum.completed, StatusEnum.closed])
    ).count()

    operational_request_ids = _operational_request_ids(db)
    active_wos = db.query(WorkOrder).filter(
        WorkOrder.request_id.in_(operational_request_ids),
        WorkOrder.status.in_([WOStatusEnum.assigned, WOStatusEnum.in_progress])
    ).count()
    total_techs = db.query(User).filter(User.role == RoleEnum.technician, User.is_active == True).count()
    now = datetime.utcnow()
    avg_response, assigned_request_count = _average_report_to_assignment_hours(db, now)
    reduction = (
        round((MANUAL_BASELINE_HOURS - avg_response) / MANUAL_BASELINE_HOURS * 100, 1)
        if avg_response is not None else None
    )

    return {
        "total_requests": total_reqs,
        "open_requests": open_reqs,
        "completed_requests": completed_reqs,
        "active_work_orders": active_wos,
        "total_technicians": total_techs,
        "completion_rate_percent": round((completed_reqs / total_reqs * 100) if total_reqs > 0 else 0, 1),
        "avg_response_time_hours": round(avg_response, 1) if avg_response is not None else None,
        "reduction_vs_manual_baseline_percent": reduction,
        "evaluation_period_days": EVALUATION_PERIOD_DAYS,
        "average_response_sample_size": assigned_request_count
    }

@router.get("/by-category")
def get_by_category(db: Session = Depends(get_db), user: User = Depends(require_role(["admin", "supervisor"]))):
    results = _operational_requests(db).with_entities(
        MaintenanceRequest.category,
        func.count(MaintenanceRequest.id)
    ).group_by(MaintenanceRequest.category).all()
    return [{"category": cat.value, "count": count} for cat, count in results]

@router.get("/by-location")
def get_by_location(db: Session = Depends(get_db), user: User = Depends(require_role(["admin", "supervisor"]))):
    results = _operational_requests(db).join(
        Location, Location.id == MaintenanceRequest.location_id
    ).with_entities(
        Location.name,
        func.count(MaintenanceRequest.id)
    ).group_by(Location.name).all()
    return [{"location_name": name, "count": count} for name, count in results]

@router.get("/technician-workload")
def get_technician_workload(db: Session = Depends(get_db), user: User = Depends(require_role(["admin", "supervisor"]))):
    technicians = db.query(User).filter(User.role == RoleEnum.technician).all()
    workload = []
    operational_request_ids = _operational_request_ids(db)
    for tech in technicians:
        active = db.query(WorkOrder).filter(
            WorkOrder.assigned_technician_id == tech.id,
            WorkOrder.request_id.in_(operational_request_ids),
            WorkOrder.status.in_([WOStatusEnum.assigned, WOStatusEnum.in_progress])
        ).count()
        completed = db.query(WorkOrder).filter(
            WorkOrder.assigned_technician_id == tech.id,
            WorkOrder.request_id.in_(operational_request_ids),
            WorkOrder.status.in_([WOStatusEnum.completed, WOStatusEnum.closed])
        ).count()
        workload.append({
            "technician_name": tech.full_name,
            "active_orders": active,
            "completed_orders": completed
        })
    return workload

@router.get("/response-time-trend")
def get_response_time_trend(db: Session = Depends(get_db), user: User = Depends(require_role(["admin", "supervisor"]))):
    now = datetime.utcnow()
    average, _ = _average_report_to_assignment_hours(db, now)
    return [
        {"name": "Manual Baseline", "hours": MANUAL_BASELINE_HOURS},
        {"name": "CMMS Report-to-Assignment", "hours": round(average, 1) if average is not None else None}
    ]

@router.get("/monthly-trend")
def get_monthly_trend(db: Session = Depends(get_db), user: User = Depends(require_role(["admin", "supervisor"]))):
    now = datetime.utcnow()
    trend = []
    for months_ago in (2, 1, 0):
        month_index = now.year * 12 + now.month - 1 - months_ago
        year, month = divmod(month_index, 12)
        start_date = datetime(year, month + 1, 1)
        next_month_index = month_index + 1
        end_year, end_month = divmod(next_month_index, 12)
        end_date = datetime(end_year, end_month + 1, 1)

        requests = _operational_requests(db)
        submitted = requests.filter(
            MaintenanceRequest.submitted_at >= start_date,
            MaintenanceRequest.submitted_at < end_date
        ).count()
        completed = _operational_requests(db).filter(
            MaintenanceRequest.status.in_([StatusEnum.completed, StatusEnum.closed]),
            MaintenanceRequest.updated_at >= start_date,
            MaintenanceRequest.updated_at < end_date
        ).count()

        trend.append({
            "month": start_date.strftime("%b %Y"),
            "submitted": submitted,
            "completed": completed
        })
    return trend

@router.get("/export/csv")
def export_csv(db: Session = Depends(get_db), user: User = Depends(require_role(["admin", "supervisor"]))):
    operational_request_ids = _operational_request_ids(db)
    records = db.query(MaintenanceRecord).join(WorkOrder).filter(
        WorkOrder.request_id.in_(operational_request_ids)
    ).all()
    output = io.StringIO()
    writer = csv.writer(output)
    
    writer.writerow([
        "Record ID", "Work Order ID", "Technician", 
        "Completion Notes", "Time Spent (min)", "Completed At"
    ])
    
    for r in records:
        tech_name = db.query(User.full_name).filter(User.id == r.technician_id).scalar() or "Unknown"
        writer.writerow([
            r.id, r.work_order_id, tech_name,
            r.completion_notes, r.time_spent_minutes, r.completed_at
        ])
        
    output.seek(0)
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=maintenance_records.csv"}
    )

@router.get("/export/pdf")
def export_pdf(db: Session = Depends(get_db), user: User = Depends(require_role(["admin", "supervisor"]))):
    # Generate simple PDF report using ReportLab
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors
    
    pdf_buffer = io.BytesIO()
    doc = SimpleDocTemplate(pdf_buffer, pagesize=letter, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    story = []
    
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'TitleStyle',
        parent=styles['Heading1'],
        fontSize=22,
        textColor=colors.HexColor('#0f766e'),
        spaceAfter=15
    )
    
    # Title
    story.append(Paragraph("Abiola Ajimobi Technical University (AATU) CMMS", title_style))
    story.append(Paragraph("Facilities Maintenance Performance Report", styles['Heading2']))
    story.append(Spacer(1, 15))
    
    # Overview stats table
    overview = get_overview(db, user)
    data = [
        ["Total Logged Faults", str(overview["total_requests"])],
        ["Open Fault Tickets", str(overview["open_requests"])],
        ["Closed/Completed Tickets", str(overview["completed_requests"])],
        ["Active Repair Work Orders", str(overview["active_work_orders"])],
        ["Average Report-to-Assignment Time", f"{overview['avg_response_time_hours'] if overview['avg_response_time_hours'] is not None else 'N/A'} hours"],
        ["Completion Rate", f"{overview['completion_rate_percent']}%"]
    ]
    
    t = Table(data, colWidths=[200, 150])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f8fafc')),
        ('TEXTCOLOR', (0,0), (-1,-1), colors.HexColor('#0f172a')),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
        ('PADDING', (0,0), (-1,-1), 8),
        ('FONTNAME', (0,0), (-1,-1), 'Helvetica-Bold')
    ]))
    story.append(t)
    story.append(Spacer(1, 20))
    
    # Diagnostic comparison note
    story.append(Paragraph("Report-to-Assignment Comparison (Manual Baseline vs Digital CMMS)", styles['Heading3']))
    trend = get_response_time_trend(db, user)
    story.append(Spacer(1, 10))
    
    comp_data = [
        ["Maintenance Approach", "Average Report-to-Assignment Time (Hours)"],
        [trend[0]["name"], f"{trend[0]['hours']} hrs"],
        [trend[1]["name"], f"{trend[1]['hours'] if trend[1]['hours'] is not None else 'N/A'} hrs"]
    ]
    t2 = Table(comp_data, colWidths=[220, 180])
    t2.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#0f766e')),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
        ('PADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(t2)
    
    doc.build(story)
    pdf_buffer.seek(0)
    
    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=maintenance_performance_report.pdf"}
    )
