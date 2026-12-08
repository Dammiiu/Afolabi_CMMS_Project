import React, { createContext, useContext, useState, useEffect } from 'react';
import { Notification } from '../types';
import { useAuth } from './AuthContext';
import { useToast } from './ToastContext';
import {
  getNotifications,
  markAllAsRead as markAllNotificationsRead,
  markAsRead as markNotificationRead
} from '../api/notifications';

interface NotificationContextType {
  notifications: Notification[];
  unreadCount: number;
  markAsRead: (id: number) => Promise<void>;
  markAllAsRead: () => Promise<void>;
}

const NotificationContext = createContext<NotificationContextType | undefined>(undefined);

export const NotificationProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const { user, isAuthenticated } = useAuth();
  const { addToast } = useToast();

  useEffect(() => {
    if (!isAuthenticated || !user) {
      setNotifications([]);
      return;
    }

    // Fetch initial notifications
    getNotifications({ limit: 20 })
      .then((res) => setNotifications((current) => {
        const fetchedIds = new Set(res.items.map((item) => item.id));
        const liveNotifications = current.filter((item) => !fetchedIds.has(item.id));
        return [...res.items, ...liveNotifications];
      }))
      .catch((err) => console.error('Failed to fetch notifications', err));

    const token = localStorage.getItem('access_token') || '';
    const protocol = window.location.protocol === 'https:' ? 'wss://' : 'ws://';
    const host = window.location.host;
    
    // Connect to WebSocket using relative protocol/host via Vite proxy
    let ws: WebSocket;
    let reconnectTimeout: number;

    const connectWs = () => {
      ws = new WebSocket(`${protocol}${host}/ws?token=${token}`);

      ws.onmessage = (event) => {
        try {
          const eventData = JSON.parse(event.data);
          if (eventData.event && eventData.event !== 'NEW_NOTIFICATION') return;
          const notification = eventData.data || eventData;
          setNotifications((prev) => [
            notification,
            ...prev.filter((item) => item.id !== notification.id)
          ]);
          addToast(notification.message || 'New notification', 'info');
        } catch (e) {
          console.error('Error parsing notification', e);
        }
      };

      ws.onclose = () => {
        // Retry connection after 5 seconds
        reconnectTimeout = window.setTimeout(connectWs, 5000);
      };

      ws.onerror = (err) => {
        console.error('WebSocket error:', err);
      };
    };

    connectWs();

    return () => {
      if (ws) ws.close();
      clearTimeout(reconnectTimeout);
    };
  }, [isAuthenticated, user, addToast]);

  const unreadCount = notifications.filter(n => !n.is_read).length;

  const markAsRead = async (id: number) => {
    const notification = notifications.find((item) => item.id === id);
    if (!notification || notification.is_read) return;

    setNotifications(prev => prev.map(n => n.id === id ? { ...n, is_read: true } : n));
    try {
      await markNotificationRead(id);
    } catch (error) {
      setNotifications(prev => prev.map(n => n.id === id ? { ...n, is_read: false } : n));
      console.error('Failed to mark notification as read', error);
      addToast('Could not mark notification as read', 'error');
    }
  };

  const markAllAsRead = async () => {
    const previousReadStates = new Map(notifications.map((item) => [item.id, item.is_read]));
    setNotifications(prev => prev.map(n => ({ ...n, is_read: true })));
    try {
      await markAllNotificationsRead();
    } catch (error) {
      setNotifications((current) => current.map((item) => ({
        ...item,
        is_read: previousReadStates.get(item.id) ?? item.is_read
      })));
      console.error('Failed to mark all notifications as read', error);
      addToast('Could not mark notifications as read', 'error');
    }
  };

  return (
    <NotificationContext.Provider value={{ notifications, unreadCount, markAsRead, markAllAsRead }}>
      {children}
    </NotificationContext.Provider>
  );
};

export const useNotifications = () => {
  const context = useContext(NotificationContext);
  if (!context) throw new Error('useNotifications must be used within NotificationProvider');
  return context;
};
