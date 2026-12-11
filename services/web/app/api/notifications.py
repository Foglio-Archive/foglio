from typing import Annotated

from fastapi import APIRouter, Path

from app.api.movies import PageNo, PageSize
from app.schemas import notifications as dto
from app.services import notifications
from app.services.auth import DbSession, OnboardedUser

router = APIRouter(prefix="/me/notifications", tags=["notifications"])

NotificationId = Annotated[str, Path(max_length=64)]


@router.get("")
def list_notifications(
    user: OnboardedUser, db: DbSession, page: PageNo = 1, page_size: PageSize = 20
) -> dto.NotificationPage:
    return notifications.list_notifications(db, user, page, page_size)


@router.post("/read-all")
def read_all(user: OnboardedUser, db: DbSession) -> dto.ReadAllResult:
    return notifications.read_all(db, user)


@router.patch("/{notification_id}")
def mark_read(
    notification_id: NotificationId, body: dto.NotificationPatch, user: OnboardedUser, db: DbSession
) -> dto.Notification:
    return notifications.mark_read(db, user, notification_id)
