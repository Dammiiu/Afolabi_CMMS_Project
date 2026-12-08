import asyncio

from app.api.requests import update_request_status
from app.models.location import BuildingTypeEnum, Location
from app.models.maintenance_request import CategoryEnum, MaintenanceRequest, PriorityEnum, StatusEnum
from app.models.notification import Notification
from app.models.user import RoleEnum, User
from app.models.work_order import WorkOrder
from app.schemas.maintenance_request import RequestStatusUpdate


def test_supervisor_status_changes_notify_requestor_and_approval_is_idempotent(db_session):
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
    location = Location(name="Test Building", building_type=BuildingTypeEnum.lab)
    db_session.add_all([requestor, supervisor, location])
    db_session.commit()

    request = MaintenanceRequest(
        requestor_id=requestor.id,
        location_id=location.id,
        category=CategoryEnum.electrical,
        description="A fault",
        priority=PriorityEnum.medium,
        status=StatusEnum.triaged
    )
    db_session.add(request)
    db_session.commit()

    asyncio.run(update_request_status(
        request.id,
        RequestStatusUpdate(status=StatusEnum.approved),
        db_session,
        supervisor
    ))
    asyncio.run(update_request_status(
        request.id,
        RequestStatusUpdate(status=StatusEnum.in_progress),
        db_session,
        supervisor
    ))
    work_order = db_session.query(WorkOrder).filter(WorkOrder.request_id == request.id).one()
    assert work_order.status.value == "in_progress"
    asyncio.run(update_request_status(
        request.id,
        RequestStatusUpdate(status=StatusEnum.approved),
        db_session,
        supervisor
    ))

    assert db_session.query(WorkOrder).filter(WorkOrder.request_id == request.id).count() == 1
    assert request.status == StatusEnum.approved
    assert work_order.status.value == "pending"
    messages = [
        notification.message
        for notification in db_session.query(Notification).filter(Notification.user_id == requestor.id).all()
    ]
    assert any("status was updated to in progress" in message for message in messages)
