import { Notification, UserRole } from '../types';

export const getNotificationTarget = (
  notification: Notification,
  role: UserRole
): string | null => {
  if (!notification.related_request_id) return null;

  const requestId = notification.related_request_id;
  if (role === 'supervisor' || role === 'admin') {
    return `/supervisor/triage?requestId=${requestId}`;
  }
  if (role === 'requestor') {
    return `/requestor/requests?requestId=${requestId}`;
  }
  return `/technician/tasks?requestId=${requestId}`;
};
