import asyncio

from app.models.notification import Notification
from app.models.user import RoleEnum, User
from app.services.notification_service import notify_role
from app.websocket.manager import manager


def test_role_notification_websocket_payload_matches_persisted_notification(db_session, monkeypatch):
    supervisor = User(
        full_name="Supervisor",
        email="supervisor@example.com",
        password_hash="hash",
        role=RoleEnum.supervisor
    )
    db_session.add(supervisor)
    db_session.commit()
    sent_events = []

    async def capture_event(user_id, event):
        sent_events.append((user_id, event))

    monkeypatch.setattr(manager, "send_to_user", capture_event)

    asyncio.run(notify_role(
        db_session,
        "supervisor",
        "New request #42 requires approval.",
        related_request_id=42
    ))

    notification = db_session.query(Notification).one()
    user_id, event = sent_events[0]
    payload = event["data"]

    assert user_id == supervisor.id
    assert event["event"] == "NEW_NOTIFICATION"
    assert payload == {
        "id": notification.id,
        "user_id": supervisor.id,
        "message": notification.message,
        "related_request_id": 42,
        "is_read": False,
        "created_at": notification.created_at.isoformat()
    }
