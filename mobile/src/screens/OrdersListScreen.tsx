import React, { useState, useCallback, useMemo, useEffect } from 'react';
import {
  View, Text, FlatList, TouchableOpacity, StyleSheet,
  RefreshControl, ActivityIndicator, TextInput,
} from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import Constants from 'expo-constants';
import api from '../services/api';
import { useTheme } from '../contexts/ThemeContext';
import { useOffline, cacheOrders, getCachedOrders, getCacheTime } from '../contexts/OfflineContext';
import { useAuth } from '../contexts/AuthContext';
import { canViewAllOrders } from '../utils/access';
import type { Order } from '../types';

interface Props {
  navigation: any;
  isMaster?: boolean;
}

const statusColors: Record<string, string> = {
  new: '#1677ff', assigned: '#722ed1', accepted: '#13c2c2',
  in_progress: '#fa8c16', paused: '#faad14', need_help: '#f5222d',
  completed: '#52c41a', confirmed: '#52c41a', cancelled: '#d9d9d9',
};

const statusLabels: Record<string, string> = {
  new: 'Новая', assigned: 'Назначена', accepted: 'Принята',
  in_progress: 'В работе', paused: 'На паузе', need_help: 'Требуется помощь',
  completed: 'Выполнена', confirmed: 'Подтверждена', cancelled: 'Отменена',
};

const OrdersListScreen: React.FC<Props> = ({ navigation, isMaster }) => {
  const { theme } = useTheme();
  const { isOnline } = useOffline();
  const { user } = useAuth();
  const isStaff = user?.role === 'admin' || user?.role === 'dispatcher';
  const myMasterId = user?.master_profile?.id;
  // Заявка пришла потому, что сотрудник назначен помощником, а не исполнителем
  const isHelperOf = (o: Order) =>
    (o.helpers || []).some(h => h.id === user?.id) && o.master?.id !== myMasterId;
  // Админ / диспетчер / руководство или сотрудник с правом «видеть все заявки»
  const canFilterByMaster = canViewAllOrders(user);
  const [masters, setMasters] = useState<any[]>([]);
  const [mastersLoading, setMastersLoading] = useState(false);
  const [mastersError, setMastersError] = useState(false);
  const [masterFilter, setMasterFilter] = useState<number | null>(null);
  const [masterModalOpen, setMasterModalOpen] = useState(false);
  const [masterSearch, setMasterSearch] = useState('');
  const [orders, setOrders] = useState<Order[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('active');

  // Список мастеров нужен только тем, кто видит все заявки
  const loadMasters = useCallback(() => {
    if (!canFilterByMaster) return;
    setMastersLoading(true);
    setMastersError(false);
    api.get('/masters/?page_size=100')
      .then(res => {
        const list = res.data.results || res.data || [];
        setMasters([...list].sort((a: any, b: any) =>
          (a.full_name || '').localeCompare(b.full_name || '', 'ru')
        ));
      })
      .catch(() => setMastersError(true))
      .finally(() => setMastersLoading(false));
  }, [canFilterByMaster]);

  useEffect(() => { loadMasters(); }, [loadMasters]);

  useFocusEffect(
    useCallback(() => {
      fetchOrders(masterFilter);
    }, [masterFilter])
  );

  const fetchOrders = async (masterId: number | null = masterFilter) => {
    setRefreshing(true);
    try {
      const params: any = { page_size: 100 };
      if (masterId) params.master = masterId;
      const res = await api.get('/orders/', { params });
      const data = res.data.results || res.data;
      setOrders(data);
      // Кешируем только полный список (не отфильтрованный по мастеру)
      if (!masterId) await cacheOrders(data);
    } catch (e) {
      console.error('Fetch orders error:', e);
      // При ошибке сети — загружаем из кеша
      const cached = await getCachedOrders();
      if (cached.length > 0) {
        setOrders(cached);
      }
    } finally {
      setRefreshing(false);
    }
  };

  const filtered = useMemo(() => {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).toISOString();

    return orders
      .filter(o => {
        // Скрываем завершённые/отменённые/подтверждённые
        if (['completed', 'confirmed', 'cancelled'].includes(o.status)) return false;
        return true;
      })
      .filter(o => !masterFilter || o.master?.id === masterFilter)
      .filter(o =>
        o.number?.toLowerCase().includes(search.toLowerCase()) ||
        o.client_info?.full_name?.toLowerCase().includes(search.toLowerCase())
      );
  }, [orders, search, isStaff, masterFilter]);

  const selectedMaster = masters.find((m: any) => m.id === masterFilter);
  const masterOptions = useMemo(() => {
    const q = masterSearch.trim().toLowerCase();
    return masters.filter((m: any) =>
      !q || (m.full_name || '').toLowerCase().includes(q)
    );
  }, [masters, masterSearch]);

  const renderOrder = ({ item }: { item: Order }) => {
    const isOverdue = item.sla_state === 'overdue';
    const isWarning = item.sla_state === 'warning';
    return (
    <TouchableOpacity
      style={[
        styles.card,
        { backgroundColor: theme.card },
        isOverdue && { borderWidth: 2, borderColor: '#f5222d', backgroundColor: '#fff1f0' },
        isWarning && { borderWidth: 1, borderColor: '#faad14' },
      ]}
      onPress={() => navigation.navigate('OrderDetail', { id: item.id })}
    >
      <View style={styles.cardHeader}>
        <Text style={[styles.orderNumber, { color: theme.text }]}>{item.number}</Text>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
          {isHelperOf(item) && (
            <View style={styles.helperChip}>
              <Text style={styles.helperChipText}>👥 ПОМОЩНИК</Text>
            </View>
          )}
          <View style={[styles.statusBadge, { backgroundColor: statusColors[item.status] || '#d9d9d9' }]}>
            <Text style={styles.statusText}>{statusLabels[item.status] || item.status}</Text>
          </View>
        </View>
      </View>
      {isOverdue && (
        <Text style={styles.overdueBadge}>
          🔴 ПРОСРОЧЕНА · {Math.abs(item.sla_left_hours || 0)} раб. ч
        </Text>
      )}
      {isWarning && (
        <Text style={styles.warningBadge}>
          🟠 Мало времени · осталось {item.sla_left_hours ?? 0} раб. ч
        </Text>
      )}
      <Text style={[styles.clientName, { color: theme.text }]}>{item.client_info?.full_name || '—'}</Text>
      {canFilterByMaster && (
        <Text style={[styles.masterLine, { color: theme.textTertiary }]}>
          👨‍🔧 {item.master_info?.full_name || 'не назначен'}
        </Text>
      )}
      {isHelperOf(item) && (
        <Text style={[styles.helperBadge, { color: theme.primary, backgroundColor: theme.chipBg }]}>
          👥 Вы помощник · исполнитель: {item.master_info?.full_name || '—'}
        </Text>
      )}
      <Text style={[styles.address, { color: theme.textSecondary }]}>{item.address}</Text>
      <View style={styles.cardFooter}>
        <Text style={[styles.type, { color: theme.textTertiary }]}>
          {item.order_type === 'repair' ? '🔧 Ремонт' : item.order_type === 'connection' ? '🔌 Подключение' : item.order_type === 'installation' ? '🏗️ Монтаж' : item.order_type === 'maintenance' ? '🔄 ТО' : '💰 Продажа'}
        </Text>
        <Text style={[styles.priority, { color: theme.textTertiary }]}>
          {item.priority === 'urgent' ? '🔴 Срочно' : item.priority === 'high' ? '🟠 Высокий' : item.priority === 'medium' ? '🟡 Средний' : '🟢 Низкий'}
        </Text>
      </View>
      {item.scheduled_at && (
        <Text style={[styles.scheduled, { color: theme.primary }]}>
          📅 {new Date(item.scheduled_at).toLocaleDateString('ru-RU')}
        </Text>
      )}
    </TouchableOpacity>
    );
  };

  return (
    <View style={[styles.container, { backgroundColor: theme.background }]}>
      {!isOnline && (
        <View style={styles.offlineBanner}>
          <Text style={styles.offlineBannerText}>📴 Офлайн-режим — данные могут быть неактуальны</Text>
        </View>
      )}
      <TextInput
        style={[styles.search, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
        placeholder="Поиск по номеру или клиенту..."
        placeholderTextColor={theme.textTertiary}
        value={search}
        onChangeText={setSearch}
      />
      <View style={styles.filterRow}>
        <TouchableOpacity
          style={[styles.filterChip, { backgroundColor: theme.chipBg, borderColor: theme.border }, statusFilter === 'active' && { backgroundColor: theme.chipActiveBg, borderColor: theme.chipActiveBg }]}
          onPress={() => setStatusFilter('active')}
        >
          <Text style={[styles.filterChipText, { color: theme.textSecondary }, statusFilter === 'active' && styles.filterChipTextActive]}>
            🔄 Активные
          </Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[styles.filterChip, { backgroundColor: theme.chipBg, borderColor: theme.border }, statusFilter === 'all' && { backgroundColor: theme.chipActiveBg, borderColor: theme.chipActiveBg }]}
          onPress={() => setStatusFilter('all')}
        >
          <Text style={[styles.filterChipText, { color: theme.textSecondary }, statusFilter === 'all' && styles.filterChipTextActive]}>
            📋 Все
          </Text>
        </TouchableOpacity>
      </View>

      {canFilterByMaster && (
        <View style={styles.masterFilterWrap}>
          <TouchableOpacity
            style={[
              styles.masterFilterBtn,
              { backgroundColor: theme.chipBg, borderColor: masterFilter ? theme.primary : theme.border },
            ]}
            onPress={() => setMasterModalOpen(v => !v)}
          >
            <Text style={[styles.masterFilterText, { color: masterFilter ? theme.primary : theme.textSecondary }]}>
              👨‍🔧 {selectedMaster ? selectedMaster.full_name : `Все мастера${masters.length ? ` (${masters.length})` : ''}`} {masterModalOpen ? '▴' : '▾'}
            </Text>
          </TouchableOpacity>

          {masterModalOpen && (
            <View style={[styles.masterDropdown, { backgroundColor: theme.card, borderColor: theme.border }]}>
              <TextInput
                style={[styles.masterSearch, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
                placeholder="Поиск мастера..."
                placeholderTextColor={theme.textTertiary}
                value={masterSearch}
                onChangeText={setMasterSearch}
              />
              {mastersLoading && (
                <Text style={{ color: theme.textTertiary, padding: 8 }}>Загрузка мастеров...</Text>
              )}
              {!mastersLoading && mastersError && (
                <TouchableOpacity onPress={loadMasters} style={{ padding: 10 }}>
                  <Text style={{ color: theme.primary, fontWeight: '600' }}>
                    Не удалось загрузить мастеров. Нажмите, чтобы повторить
                  </Text>
                </TouchableOpacity>
              )}
              {!mastersLoading && !mastersError && masters.length === 0 && (
                <Text style={{ color: theme.textTertiary, padding: 8 }}>Список мастеров пуст</Text>
              )}
              <FlatList
                style={{ maxHeight: 300 }}
                keyboardShouldPersistTaps="handled"
                data={[{ id: 0, full_name: 'Все мастера' }, ...masterOptions]}
                keyExtractor={(m: any) => String(m.id)}
                renderItem={({ item }: any) => {
                  const active = item.id === (masterFilter || 0);
                  return (
                    <TouchableOpacity
                      style={[styles.masterOption, { borderBottomColor: theme.border }]}
                      onPress={() => {
                        setMasterFilter(item.id ? item.id : null);
                        setMasterModalOpen(false);
                        setMasterSearch('');
                      }}
                    >
                      <View style={{ flex: 1 }}>
                        <Text style={{ color: active ? theme.primary : theme.text, fontWeight: active ? '700' : '400', fontSize: 14 }}>
                          {item.id ? item.full_name : 'Все мастера'}
                        </Text>
                        {item.region?.name ? (
                          <Text style={{ color: theme.textTertiary, fontSize: 11 }}>{item.region.name}</Text>
                        ) : null}
                      </View>
                      {active && <Text style={{ color: theme.primary, fontWeight: '700' }}>✓</Text>}
                    </TouchableOpacity>
                  );
                }}
              />
            </View>
          )}
        </View>
      )}

      {/* Быстрая навигация */}
      <View style={styles.navRow}>
        <TouchableOpacity
          style={[styles.navChip, { backgroundColor: theme.chipBg, borderColor: theme.border }]}
          onPress={() => navigation.navigate('MasterZip')}
        >
          <Text style={[styles.navChipText, { color: theme.textSecondary }]}>🎒 ЗИП</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[styles.navChip, { backgroundColor: theme.chipBg, borderColor: theme.border }]}
          onPress={() => navigation.navigate('Wiki')}
        >
          <Text style={[styles.navChipText, { color: theme.textSecondary }]}>📚 Wiki</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={[styles.navChip, { backgroundColor: theme.chipBg, borderColor: theme.border }]}
          onPress={() => navigation.navigate('Messages')}
        >
          <Text style={[styles.navChipText, { color: theme.textSecondary }]}>💬 Чат</Text>
        </TouchableOpacity>
        <Text style={{ marginLeft: 'auto', alignSelf: 'center', fontSize: 10, color: theme.textTertiary }}>
          v{Constants.expoConfig?.version || ''}
        </Text>
      </View>

      <FlatList
        data={filtered}
        keyExtractor={item => String(item.id)}
        renderItem={renderOrder}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={fetchOrders} />}
        ListEmptyComponent={<Text style={[styles.empty, { color: theme.textTertiary }]}>Нет заявок</Text>}
      />
    </View>
  );
};

const styles = StyleSheet.create({
  container: { flex: 1, padding: 12 },
  offlineBanner: { backgroundColor: '#ff4d4f', padding: 8, borderRadius: 8, marginBottom: 10 },
  offlineBannerText: { color: '#fff', fontSize: 12, textAlign: 'center', fontWeight: '600' },
  search: { borderRadius: 8, padding: 12, fontSize: 14, marginBottom: 12, borderWidth: 1 },
  card: { borderRadius: 10, padding: 14, marginBottom: 10, elevation: 2, shadowColor: '#000', shadowOffset: { width: 0, height: 1 }, shadowOpacity: 0.1, shadowRadius: 4 },
  overdueBadge: { color: '#a8071a', backgroundColor: '#ffccc7', borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, fontSize: 12, fontWeight: '700', alignSelf: 'flex-start', marginBottom: 6 },
  warningBadge: { color: '#ad6800', backgroundColor: '#fff1b8', borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, fontSize: 11, fontWeight: '600', alignSelf: 'flex-start', marginBottom: 6 },
  helperChip: { backgroundColor: '#e6f4ff', borderRadius: 6, paddingHorizontal: 6, paddingVertical: 2, borderWidth: 1, borderColor: '#91caff' },
  helperChipText: { color: '#0958d9', fontSize: 10, fontWeight: '700' },
  cardHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 },
  orderNumber: { fontSize: 14, fontWeight: '700' },
  statusBadge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 10 },
  statusText: { color: '#fff', fontSize: 11, fontWeight: '600' },
  clientName: { fontSize: 15, marginBottom: 2 },
  helperBadge: { fontSize: 11, fontWeight: '600', paddingHorizontal: 6, paddingVertical: 3, borderRadius: 6, alignSelf: 'flex-start', marginBottom: 4 },
  masterLine: { fontSize: 12, marginBottom: 4 },
  masterFilterWrap: { marginBottom: 10 },
  masterFilterBtn: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8, alignSelf: 'flex-start' },
  masterFilterText: { fontSize: 13, fontWeight: '600' },
  masterDropdown: { borderWidth: 1, borderRadius: 10, marginTop: 6, padding: 8, elevation: 4, shadowColor: '#000', shadowOffset: { width: 0, height: 2 }, shadowOpacity: 0.15, shadowRadius: 6 },
  masterSearch: { borderRadius: 8, paddingHorizontal: 10, paddingVertical: 8, fontSize: 13, marginBottom: 6, borderWidth: 1 },
  masterOption: { paddingVertical: 8, paddingHorizontal: 4, borderBottomWidth: 1, flexDirection: 'row', alignItems: 'center' },
  address: { fontSize: 13, marginBottom: 6 },
  cardFooter: { flexDirection: 'row', justifyContent: 'space-between' },
  type: { fontSize: 12 },
  priority: { fontSize: 12 },
  scheduled: { fontSize: 12, marginTop: 4 },
  empty: { textAlign: 'center', marginTop: 40, fontSize: 16 },
  filterRow: { flexDirection: 'row', gap: 8, marginBottom: 12 },
  filterChip: { paddingHorizontal: 14, paddingVertical: 6, borderRadius: 20, borderWidth: 1 },
  filterChipText: { fontSize: 13 },
  filterChipTextActive: { color: '#fff', fontWeight: '600' },
  navRow: { flexDirection: 'row', gap: 8, marginBottom: 12 },
  navChip: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 8, borderWidth: 1 },
  navChipText: { fontSize: 13, fontWeight: '500' },
});

export default OrdersListScreen;