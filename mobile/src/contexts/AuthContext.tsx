import React, { createContext, useContext, useState, useEffect, ReactNode, useRef } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { Platform } from 'react-native';
import api from '../services/api';
import { navigateToChat, navigationRef } from '../services/navigationRef';
import type { User } from '../types';

// Ленивый импорт — expo-notifications не работает в Expo Go с SDK 53+
let Notifications: any = null;
let Device: any = null;

const loadNotifications = async () => {
  try {
    Notifications = require('expo-notifications');
    Device = require('expo-device');
    try {
      Notifications.setNotificationHandler({
        handleNotification: async () => ({
          shouldShowAlert: true,
          shouldPlaySound: true,
          shouldSetBadge: true,
        }),
      });
    } catch {}
    return true;
  } catch {
    return false;
  }
};

interface AuthContextType {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const notificationListener = useRef<any>(null);
  const responseListener = useRef<any>(null);
  const notifReady = useRef(false);

  useEffect(() => {
    initApp();
    return () => {
      if (Notifications && notificationListener.current) {
        try { Notifications.removeNotificationSubscription(notificationListener.current); } catch {}
      }
      if (Notifications && responseListener.current) {
        try { Notifications.removeNotificationSubscription(responseListener.current); } catch {}
      }
    };
  }, []);

  // Последовательная инициализация: сначала нотификации, потом сессия
  const initApp = async () => {
    await setupNotifications();
    await restoreSession();
  };

  const setupNotifications = async () => {
    const ok = await loadNotifications();
    if (!ok) {
      console.log('[Push] expo-notifications not available');
      return;
    }

    // Проверяем, что это физическое устройство (не эмулятор/Expo Go)
    try {
      if (!Device.isDevice) {
        console.log('[Push] Not a physical device, skipping push setup');
        return;
      }
    } catch (e) {
      console.log('[Push] Device check failed:', e);
      return;
    }

    // Запрашиваем разрешение на уведомления
    try {
      const { status } = await Notifications.getPermissionsAsync();
      if (status !== 'granted') {
        const { status: newStatus } = await Notifications.requestPermissionsAsync();
        if (newStatus !== 'granted') {
          console.log('[Push] Permission denied');
          return;
        }
      }
    } catch (e) {
      console.log('[Push] Permission error:', e);
      return;
    }

    // Настраиваем канал для Android
    if (Platform.OS === 'android') {
      try {
        await Notifications.setNotificationChannelAsync('orders', {
          name: 'Заявки',
          importance: Notifications.AndroidImportance?.HIGH ?? 5,
          sound: 'default',
          vibrationPattern: [0, 250, 250, 250],
        });
      } catch (e) {
        console.log('[Push] Channel error:', e);
      }
    }

    // Слушатели уведомлений
    try {
      notificationListener.current = Notifications.addNotificationReceivedListener(
        (notification: any) => {
          console.log('[Push] Received:', notification?.request?.content?.title);
        }
      );
      responseListener.current = Notifications.addNotificationResponseReceivedListener(
        (response: any) => {
          const data = response?.notification?.request?.content?.data || {};
          console.log('[Push] Tapped:', response?.notification?.request?.content?.title, data);
          // Переходим в нужный экран по данным уведомления
          try {
            if (data.type === 'message') {
              const isBroadcast = String(data.is_broadcast) === 'true';
              navigateToChat({
                recipientId: isBroadcast ? 0 : Number(data.sender_id) || 0,
                recipientName: data.sender_name ? String(data.sender_name) : undefined,
              });
            } else if (data.type === 'order' && data.order_id) {
              if (navigationRef.isReady()) {
                (navigationRef as any).navigate('OrderDetail', { orderId: Number(data.order_id) });
              }
            }
          } catch (e) {
            console.log('[Push] Navigate error:', e);
          }
        }
      );
    } catch (e) {
      console.log('[Push] Listener error:', e);
    }

    // Холодный старт: приложение открыли нажатием на уведомление
    try {
      const last: any = await Notifications.getLastNotificationResponseAsync?.();
      const data = last?.notification?.request?.content?.data;
      if (data && data.type === 'message') {
        const isBroadcast = String(data.is_broadcast) === 'true';
        setTimeout(() => {
          navigateToChat({
            recipientId: isBroadcast ? 0 : Number(data.sender_id) || 0,
            recipientName: data.sender_name ? String(data.sender_name) : undefined,
          });
        }, 1200);
      }
    } catch (e) {
      // нет данных
    }

    notifReady.current = true;
    console.log('[Push] Setup complete, ready to register token');
  };

  const registerPushToken = async () => {
    if (!notifReady.current || !Notifications) {
      console.log('[Push] Not ready, skipping token registration');
      return;
    }
    // FCM-токен устройства — по нему сервер отправляет push напрямую через
    // Firebase Cloud Messaging (локально собранные APK). Expo-токен оставляем
    // как резервный канал.
    try {
      const device = await Notifications.getDevicePushTokenAsync();
      const fcmToken = typeof device?.data === 'string' ? device.data : '';
      if (fcmToken) {
        await api.post('/push-tokens/', { token: fcmToken, platform: Platform.OS });
        console.log('[Push] FCM token registered:', fcmToken.slice(0, 16) + '…');
      }
    } catch (e: any) {
      console.log('[Push] Device token error:', e?.message || e);
    }

    try {
      const expoPushToken = await Notifications.getExpoPushTokenAsync();
      const token = expoPushToken.data;
      console.log('[Push] Token obtained:', token.slice(0, 20) + '...');
      await api.post('/push-tokens/', { token, platform: Platform.OS });
      console.log('[Push] Token registered on server');
    } catch (e: any) {
      console.log('[Push] Register error:', e?.message || e);
    }
  };

  const restoreSession = async () => {
    const token = await AsyncStorage.getItem('token');
    const savedUser = await AsyncStorage.getItem('saved_user');
    if (token) {
      try {
        const res = await api.get('/users/me/');
        setUser(res.data);
        // Кешируем пользователя локально для офлайн-режима
        await AsyncStorage.setItem('saved_user', JSON.stringify(res.data));
        await registerPushToken();
      } catch {
        // Если сеть недоступна — восстанавливаем из кеша
        if (savedUser) {
          try {
            setUser(JSON.parse(savedUser));
            console.log('[Auth] Session restored from cache (offline)');
          } catch {}
        } else {
          // Если и кеша нет — сбрасываем
          await AsyncStorage.removeItem('token');
        }
      }
    } else if (savedUser) {
      // Токена нет, но есть кеш пользователя — показываем экран логина
      await AsyncStorage.removeItem('saved_user');
    }
    setIsLoading(false);
  };

  const login = async (username: string, password: string) => {
    // client='mobile' — бэкенд проверяет, разрешён ли сотруднику вход из приложения
    const res = await api.post('/auth/login/', { username, password, client: 'mobile' });
    const { token, user: userData } = res.data;
    await AsyncStorage.setItem('token', token);
    // Кешируем пользователя: по нему фоновая задача определяет «свои» заявки
    await AsyncStorage.setItem('saved_user', JSON.stringify(userData));
    setUser(userData);
    // При входе тоже регистрируем токен (setup уже должен быть готов)
    await registerPushToken();
  };

  const logout = async () => {
    await AsyncStorage.multiRemove(['token', 'saved_user']);
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, isAuthenticated: !!user, isLoading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be within AuthContext');
  return ctx;
}
