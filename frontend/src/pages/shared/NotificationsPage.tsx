import React from 'react';
import { useNavigate } from 'react-router-dom';
import PageHeader from '../../components/PageHeader';
import { useNotifications } from '../../contexts/NotificationContext';
import { useAuth } from '../../contexts/AuthContext';
import { getNotificationTarget } from '../../utils/notificationNavigation';

const NotificationsPage = () => {
  const { notifications, markAllAsRead, markAsRead } = useNotifications();
  const { user } = useAuth();
  const navigate = useNavigate();

  const openNotification = async (id: number) => {
    await markAsRead(id);
    const notification = notifications.find((item) => item.id === id);
    if (!notification) return;

    const target = user && getNotificationTarget(notification, user.role);
    if (target) navigate(target);
  };

  return (
    <div className="max-w-4xl mx-auto">
      <PageHeader 
        title="Notifications" 
        actions={<button onClick={() => void markAllAsRead()} className="btn-secondary">Mark All Read</button>}
      />
      <div className="card divide-y divide-slate-100">
        {notifications.map(n => (
          <button key={n.id} onClick={() => void openNotification(n.id)} className={`block w-full p-4 text-left hover:bg-slate-50 ${!n.is_read ? 'bg-primary-50/20' : ''}`}>
            <p className="font-medium text-slate-800">{n.message}</p>
            <p className="text-sm text-slate-500 mt-1">{new Date(n.created_at).toLocaleString()}</p>
          </button>
        ))}
        {notifications.length === 0 && <div className="p-8 text-center text-slate-500">No notifications</div>}
      </div>
    </div>
  );
};

export default NotificationsPage;
