from datetime import datetime, timedelta

from app.api.analytics import (
    _average_report_to_assignment_hours,
    get_by_category,
    get_overview,
    get_response_time_trend
)
from app.models.location import BuildingTypeEnum, Location
from app.models.maintenance_request import CategoryEnum, MaintenanceRequest, PriorityEnum, StatusEnum
from app.models.user import RoleEnum, User
from app.models.work_order import WorkOrder, WorkOrderAssignment, WOStatusEnum, WOPriorityEnum
from app.models.audit_log import AuditLog


def test_analytics_use_first_assignment_and_exclude_seeded_requests(db_session):
    requestor = User(
        full_name="Requestor",
        email="requestor@example.com",
        password_hash="hash",
        role=RoleEnum.requestor
    )
    supervisor = User(
        full_name="Supervisor",
        email="supervisor@example.com",
        password_hash="hash",
        role=RoleEnum.supervisor
    )
    technician = User(
        full_name="Technician",
        email="technician@example.com",
        password_hash="hash",
        role=RoleEnum.technician
    )
    location = Location(name="Test Building", building_type=BuildingTypeEnum.lab)
    db_session.add_all([requestor, supervisor, technician, location])
    db_session.commit()

    now = datetime.utcnow()

    def add_request(description, submitted_hours_ago, status, assigned_hours_after=None):
        request = MaintenanceRequest(
            requestor_id=requestor.id,
            location_id=location.id,
            category=CategoryEnum.electrical,
            description=description,
            priority=PriorityEnum.medium,
            status=status,
            submitted_at=now - timedelta(hours=submitted_hours_ago)
        )
        db_session.add(request)
        db_session.commit()
        db_session.add(AuditLog(
            user_id=requestor.id,
            action="Submitted Request",
            entity_type="MaintenanceRequest",
            entity_id=request.id
        ))
        db_session.commit()
        if assigned_hours_after is not None:
            order = WorkOrder(
                request_id=request.id,
                assigned_technician_id=technician.id,
                created_by=supervisor.id,
                status=WOStatusEnum.assigned,
                priority=WOPriorityEnum.medium
            )
            db_session.add(order)
            db_session.commit()
            assignment = WorkOrderAssignment(
                work_order_id=order.id,
                technician_id=technician.id,
                assigned_at=request.submitted_at + timedelta(hours=assigned_hours_after)
            )
            db_session.add(assignment)
            db_session.commit()
            return request, order
        return request, None

    first_request, first_order = add_request("Fault one", 10, StatusEnum.approved, 2)
    db_session.add(WorkOrderAssignment(
        work_order_id=first_order.id,
        technician_id=technician.id,
        assigned_at=first_request.submitted_at + timedelta(hours=5)
    ))
    add_request("Fault two", 8, StatusEnum.in_progress, 4)
    add_request("Awaiting assignment", 6, StatusEnum.triaged)
    add_request("Assignment predates report", 7, StatusEnum.approved, -1)
    add_request("Outside evaluation period", 31 * 24, StatusEnum.approved, 1)
    add_request("[TEST] Synthetic fault", 9, StatusEnum.approved, 1)
    add_request("[MANUAL ERA] Historical paper request", 12, StatusEnum.completed, 1)

    overview = get_overview(db_session, User(role=RoleEnum.admin))
    average, sample_size = _average_report_to_assignment_hours(db_session, now)
    trend = get_response_time_trend(db_session, User(role=RoleEnum.admin))
    categories = get_by_category(db_session, User(role=RoleEnum.admin))

    assert overview["total_requests"] == 5
    assert overview["avg_response_time_hours"] == 3.0
    assert overview["average_response_sample_size"] == 2
    assert average == 3.0
    assert sample_size == 2
    assert overview["reduction_vs_manual_baseline_percent"] == 98.1
    assert trend == [
        {"name": "Manual Baseline", "hours": 156.0},
        {"name": "CMMS Report-to-Assignment", "hours": 3.0}
    ]
    assert categories == [{"category": "electrical", "count": 5}]


def test_analytics_do_not_invent_assignment_average_without_data(db_session):
    assert _average_report_to_assignment_hours(db_session, datetime.utcnow()) == (None, 0)
