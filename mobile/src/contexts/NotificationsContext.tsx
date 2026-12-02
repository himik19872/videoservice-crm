/**
 * Контекст уведомлений — WS + Background Fetch + локальные уведомления.
 *
 * Когда приложение открыто: WebSocket → мгновенные уведомления
 * Когда приложение в фоне: Background Fetch → проверка новых заявок → локальное уведомление
 */
import React, { createContext, useContext, useEffect, useRef, ReactNode } from 'react';
import { AppState, AppStateStatus, Platform } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as TaskManager from 'expo-task-manager';
import * as BackgroundFetch from 'expo-background-fetch';
import api from '../services/api';
import { connectWs, disconnectWs, onWsMessage } from '../services/wsService';
import { showLocalNotification } from '../services/notificationsService';
import { useAuth } from './AuthContext';

const BG_TASK = 'videoservice.background.fetch';
const BG_NOTIFIED_KEY = 'bg_notified_orders';

/**
 * Фоновая проверка новых заявок.
 *
 * Важно: уведомляем только о СВОИХ заявках (я исполнитель или помощник)
 * и только о тех, о которых ещё не уведомляли — иначе мастеру приходят
 * уведомления о чужих заявках и один и тот же список повторяется каждые 15 минут.
 */
TaskManager.defineTask(BG_TASK, async () => {
  try {
    const savedUserRaw = await AsyncStorage.getItem('saved_user');
    if (!savedUserRaw) {
      return BackgroundFetch.BackgroundFetchResult.NoData;
    }
    const me = JSON.parse(savedUserRaw);
    const myMasterId = me?.master_profile?.id;
    const myUserId = me?.id;

    const res = await api.get('/orders/?status=assigned&page_size=50');
    const orders = res.data.results || res.data || [];

    // Только мои заявки: я исполнитель или помощник
    const mine = orders.filter((o: any) => {
      const isMaster = myMasterId && o.master?.id === myMasterId;
      const isHelper = (o.helpers || []).some((h: any) => h.id === myUserId);
      return Boolean(isMaster || isHelper);
    });

    // Дедупликация: помним, о чём уже уведомляли (для каждого пользователя отдельно)
    const notifiedKey = `${BG_NOTIFIED_KEY}_${myUserId}`;
    let notified: number[] = [];
    try {
      notified = JSON.parse((await AsyncStorage.getItem(notifiedKey)) || '[]');
    } catch {
      notified = [];
    }
    const notifiedSet = new Set(notified);

    let sentNew = 0;
    for (const o of mine) {
      if (notifiedSet.has(o.id)) continue;
      await showLocalNotification(
        '🔧 Новая заявка',
        `#${o.number} — ${o.order_type_display || o.order_type}, ${o.address}`,
        { order_id: o.id },
      );
      notifiedSet.add(o.id);
      sentNew += 1;
    }

    // Храним последние 200 id, чтобы файл не разрастался
    const updated = Array.from(notifiedSet).slice(-200);
    await AsyncStorage.setItem(notifiedKey, JSON.stringify(updated));

    return sentNew > 0
      ? BackgroundFetch.BackgroundFetchResult.NewData
      : BackgroundFetch.BackgroundFetchResult.NoData;
  } catch (e: any) {
    console.log('[BG] Fetch error:', e?.message);
    return BackgroundFetch.BackgroundFetchResult.Failed;
  }
});

interface NotifContextType {}

const NotifContext = createContext<NotifContextType | undefined>(undefined);

export function NotificationsProvider({ children }: { children: ReactNode }) {
  const appState = useRef<AppStateStatus>(AppState.currentState);
  const { user } = useAuth();

  // === WebSocket: подключаемся при старте ===
  useEffect(() => {
    if (!user) return;

    // Обработчик сообщений из WS
    onWsMessage((msg) => {
      showLocalNotification(msg.title, msg.body, msg.data);
    });

    connectWs();

    // Переподключаем WS при возврате из фона
    const sub = AppState.addEventListener('change', (nextState) => {
      if (appState.current.match(/inactive|background/) && nextState === 'active') {
        connectWs();
      }
      if (nextState.match(/inactive|background/)) {
        // Не отключаем — пусть WS висит, ОС сама закроет
      }
      appState.current = nextState;
    });

    return () => {
      sub.remove();
      disconnectWs();
    };
  }, [user]);

  // === Background Fetch: регистрируем при старте ===
  useEffect(() => {
    if (!user) return;

    const registerBg = async () => {
      try {
        const status = await BackgroundFetch.getStatusAsync();
        if (status === BackgroundFetch.BackgroundFetchStatus.Denied) {
          console.log('[BG] Background fetch denied');
          return;
        }

        const isRegistered = await TaskManager.isTaskRegisteredAsync(BG_TASK);
        if (!isRegistered) {
          await BackgroundFetch.registerTaskAsync(BG_TASK, {
            minimumInterval: 15 * 60, // 15 минут минимум
            stopOnTerminate: false,
            startOnBoot: true,
          });
          console.log('[BG] Task registered');
        } else {
          console.log('[BG] Task already registered');
        }
      } catch (e: any) {
        console.log('[BG] Register error:', e?.message);
      }
    };

    registerBg();

    return () => {
      // Не анрегистрируем — пусть работает в фоне
    };
  }, [user]);

  return (
    <NotifContext.Provider value={{}}>
      {children}
    </NotifContext.Provider>
  );
}

export function useNotifications() {
  const ctx = useContext(NotifContext);
  if (!ctx) throw new Error('useNotifications must be within NotificationsProvider');
  return ctx;
}
