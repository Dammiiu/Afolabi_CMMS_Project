from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from sqlalchemy.orm import Session
from typing import Optional
from app.core.dependencies import get_db, get_current_user, require_role
from app.models.maintenance_request import MaintenanceRequest, StatusEnum, CategoryEnum
from app.models.user import User, RoleEnum
from app.models.audit_log import AuditLog
from app.models.work_order import WorkOrder, WOStatusEnum
from app.schemas.maintenance_request import MaintenanceRequestCreate, MaintenanceRequestOut, RequestStatusUpdate, TriageUpdate
from app.services.workflow import process_submission, approve_request
from app.services.notification_service import create_notification
import uuid
import os
from app.config import settings
import aiofiles

router = APIRouter()


async def _set_request_status(
    db: Session,
    req: MaintenanceRequest,
    status: StatusEnum,
    supervisor: User,
    reason: Optional[str] = None
) -> dict[str, str]:
    previous_status = req.status
    req.status = status
    work_order_status = {
        StatusEnum.in_progress: WOStatusEnum.in_progress,
        StatusEnum.completed: WOStatusEnum.completed,
        StatusEnum.closed: WOStatusEnum.closed,
        StatusEnum.rejected: WOStatusEnum.closed
    }.get(status)
    if work_order_status is not None:
        db.query(WorkOrder).filter(WorkOrder.request_id == req.id).update(
            {WorkOrder.status: work_order_status},
            synchronize_session="fetch"
        )
    db.add(AuditLog(
        user_id=supervisor.id,
        action="Updated Request Status",
        entity_type="MaintenanceRequest",
        entity_id=req.id,
        details=f"Status changed from {previous_status.value} to {req.status.value}"
        + (f": {reason}" if reason else "")
    ))
    db.commit()
    if previous_status != req.status:
        await create_notification(
            db,
            req.requestor_id,
            f"Your request #{req.id} status was updated to {req.status.value.replace('_', ' ')}.",
            req.id
        )
    return {"message": f"Status updated to {req.status.value}"}


@router.post("", response_model=dict)
async def create_request(
    request_in: MaintenanceRequestCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    req = MaintenanceRequest(
        requestor_id=user.id,
        location_id=request_in.location_id,
        category=request_in.category,
        description=request_in.description
    )
    req, triage_info = await process_submission(db, req, user)
    return {"request": MaintenanceRequestOut.model_validate(req), "triage": triage_info.model_dump()}

@router.get("", response_model=dict)
def list_requests(
    status: Optional[StatusEnum] = None,
    category: Optional[CategoryEnum] = None,
    skip: int = 0, limit: int = 50,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    query = db.query(MaintenanceRequest)
    if user.role == RoleEnum.requestor:
        query = query.filter(MaintenanceRequest.requestor_id == user.id)
    if status:
        query = query.filter(MaintenanceRequest.status == status)
    if category:
        query = query.filter(MaintenanceRequest.category == category)
        
    total = query.count()
    reqs = query.offset(skip).limit(limit).all()
    return {"items": [MaintenanceRequestOut.model_validate(r) for r in reqs], "total": total, "skip": skip, "limit": limit}

@router.get("/{id}", response_model=MaintenanceRequestOut)
def get_request(id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    req = db.query(MaintenanceRequest).filter(MaintenanceRequest.id == id).first()
    if not req: raise HTTPException(404, "Not found")
    if user.role == RoleEnum.requestor and req.requestor_id != user.id:
        raise HTTPException(403, "Forbidden")
    return req

@router.patch("/{id}/triage", response_model=dict)
async def triage_request_endpoint(
    id: int,
    triage_in: TriageUpdate,
    db: Session = Depends(get_db),
    supervisor: User = Depends(require_role(["supervisor", "admin"]))
):
    if triage_in.status == StatusEnum.approved:
        wo = await approve_request(db, id, supervisor, triage_in.priority)
        return {"message": "Approved and Work Order created", "work_order_id": wo.id}
    else:
        req = db.query(MaintenanceRequest).filter(MaintenanceRequest.id == id).first()
        if not req: raise HTTPException(404, "Not found")
        req.priority = triage_in.priority
        return await _set_request_status(
            db, req, triage_in.status, supervisor, triage_in.reason
        )

@router.patch("/{id}/status", response_model=dict)
async def update_request_status(
    id: int,
    status_in: RequestStatusUpdate,
    db: Session = Depends(get_db),
    supervisor: User = Depends(require_role(["supervisor", "admin"]))
):
    req = db.query(MaintenanceRequest).filter(MaintenanceRequest.id == id).first()
    if not req:
        raise HTTPException(404, "Not found")

    if status_in.status == StatusEnum.approved:
        work_order = await approve_request(db, req.id, supervisor, req.priority)
        return {"message": "Approved and Work Order created", "work_order_id": work_order.id}

    return await _set_request_status(
        db, req, status_in.status, supervisor, status_in.reason
    )

@router.post("/{id}/upload-photo")
async def upload_photo(id: int, file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    req = db.query(MaintenanceRequest).filter(MaintenanceRequest.id == id).first()
    if not req or (req.requestor_id != user.id and user.role.value not in ["admin", "supervisor"]):
        raise HTTPException(404, "Not found")
        
    ext = file.filename.split(".")[-1]
    filename = f"{uuid.uuid4()}.{ext}"
    path = os.path.join(settings.UPLOAD_DIR, filename)
    
    async with aiofiles.open(path, 'wb') as out_file:
        content = await file.read()
        await out_file.write(content)
        
    req.photo_attachment = f"/uploads/{filename}"
    db.commit()
    return {"photo_url": req.photo_attachment}
