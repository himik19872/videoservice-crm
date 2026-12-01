import React, { useCallback, useEffect, useState } from 'react';
import {
  View, Text, StyleSheet, TouchableOpacity, ScrollView,
  ActivityIndicator, Alert, RefreshControl,
} from 'react-native';
import api from '../services/api';
import { useTheme } from '../contexts/ThemeContext';
import { useAuth } from '../contexts/AuthContext';

/**
 * Статистика за период: сводка, регламентные сроки, топ мастеров и диспетчеров.
 * Данные: GET /reports/statistics/
 */

const fmtDate = (d: Date): string =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const todayStr = () => fmtDate(new Date());
const daysAgoStr = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return fmtDate(d);
};
const monthStartStr = () => {
  const d = new Date();
  return fmtDate(new Date(d.getFullYear(), d.getMonth(), 1));
};

type Period = { key: string; label: string; from: () => string; to: () => string };

const PERIODS: Period[] = [
  { key: 'today', label: 'Сегодня', from: todayStr, to: todayStr },
  { key: 'week', label: '7 дней', from: () => daysAgoStr(6), to: todayStr },
  { key: 'month', label: 'Месяц', from: monthStartStr, to: todayStr },
];

const DAY_NAMES = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];
const MEDALS = ['🥇', '🥈', '🥉'];

const StatisticsScreen: React.FC<{ navigation: any }> = ({ navigation }) => {
  const { theme } = useTheme();
  const { user } = useAuth();
  const [period, setPeriod] = useState<Period>(PERIODS[2]);
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async (p: Period, silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await api.get('/reports/statistics/', {
        params: { date_from: p.from(), date_to: p.to() },
        timeout: 60000,
      });
      setData(res.data);
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось загрузить статистику');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => { load(period); }, [load, period]);

  const summary = data?.summary || {};
  const cfg = data?.config || {};
  const myRow = (data?.masters || []).find((m: any) =>
    m.master_id === user?.master_profile?.id
  );

  const Card = ({ label, value, color }: { label: string; value: any; color?: string }) => (
    <View style={[styles.statCard, { backgroundColor: theme.card, borderColor: theme.border }]}>
      <Text style={[styles.statValue, { color: color || theme.text }]}>{value ?? '—'}</Text>
      <Text style={[styles.statLabel, { color: theme.textSecondary }]}>{label}</Text>
    </View>
  );

  return (
    <ScrollView
      style={{ backgroundColor: theme.background }}
      contentContainerStyle={styles.container}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => { setRefreshing(true); load(period, true); }}
          colors={[theme.primary]}
        />
      }
    >
      {/* Период */}
      <View style={styles.periodRow}>
        {PERIODS.map(p => (
          <TouchableOpacity
            key={p.key}
            onPress={() => setPeriod(p)}
            style={[styles.periodBtn, {
              backgroundColor: period.key === p.key ? theme.primary : theme.card,
              borderColor: theme.border,
            }]}
          >
            <Text style={{
              color: period.key === p.key ? '#fff' : theme.text,
              fontSize: 13, fontWeight: '600',
            }}>{p.label}</Text>
          </TouchableOpacity>
        ))}
      </View>

      {loading && (
        <View style={{ paddingVertical: 40, alignItems: 'center' }}>
          <ActivityIndicator size="large" color={theme.primary} />
        </View>
      )}

      {!loading && data && (
        <>
          {/* Сводка */}
          <View style={styles.grid}>
            <Card label="Создано" value={summary.created} />
            <Card label="Выполнено" value={summary.done} color="#52c41a" />
            <Card label="В работе" value={summary.in_work} color="#fa8c16" />
            <Card label="Просрочено" value={summary.overdue_now} color="#f5222d" />
            <Card
              label="В срок"
              value={summary.on_time_percent != null ? `${summary.on_time_percent}%` : '—'}
              color={(summary.on_time_percent ?? 0) >= 90 ? '#52c41a' : '#fa8c16'}
            />
            <Card
              label="Ср. выполнение"
              value={summary.avg_completion_hours != null ? `${summary.avg_completion_hours} ч` : '—'}
              color="#1677ff"
            />
          </View>

          {/* Регламент */}
          <View style={[styles.block, { backgroundColor: theme.card, borderColor: theme.border }]}>
            <Text style={[styles.blockTitle, { color: theme.primary }]}>⏱ Регламент сроков</Text>
            <Text style={[styles.blockText, { color: theme.text }]}>
              Срочный — {cfg.sla_hours?.urgent} раб. ч · Высокий — {cfg.sla_hours?.high} · Средний — {cfg.sla_hours?.medium} · Низкий — {cfg.sla_hours?.low}
            </Text>
            <Text style={[styles.blockText, { color: theme.textSecondary, marginTop: 4 }]}>
              Рабочее время: {cfg.workday_start}–{cfg.workday_end},{' '}
              {(cfg.workdays || []).map((d: number) => DAY_NAMES[d]).join(', ')}.
              Заявки вне графика считаются с 09:00 следующего рабочего дня.
            </Text>
          </View>

          {/* Моя статистика */}
          {myRow && (
            <View style={[styles.block, { backgroundColor: '#e6f4ff', borderColor: '#1677ff' }]}>
              <Text style={[styles.blockTitle, { color: '#0958d9' }]}>👤 Моя статистика</Text>
              <Text style={[styles.blockText, { color: '#0958d9' }]}>
                Выполнено: {myRow.completed} · В работе: {myRow.in_work}
                {myRow.as_helper ? ` · Помощником: ${myRow.as_helper}` : ''}
              </Text>
              <Text style={[styles.blockText, { color: '#0958d9', marginTop: 2 }]}>
                В срок: {myRow.on_time_percent != null ? `${myRow.on_time_percent}%` : '—'}
                {myRow.avg_completion_hours != null ? ` · среднее ${myRow.avg_completion_hours} раб. ч` : ''}
              </Text>
            </View>
          )}

          {/* Топ мастеров */}
          <Text style={[styles.sectionTitle, { color: theme.text }]}>🏆 Топ мастеров</Text>
          {(data.top_masters || []).length === 0 && (
            <Text style={[styles.empty, { color: theme.textSecondary }]}>За период данных нет</Text>
          )}
          {(data.top_masters || []).map((m: any) => (
            <View key={m.master_id} style={[styles.topRow, { backgroundColor: theme.card, borderColor: theme.border }]}>
              <Text style={styles.medal}>{MEDALS[m.rank - 1] || m.rank}</Text>
              <View style={{ flex: 1 }}>
                <Text style={{ color: theme.text, fontWeight: '600', fontSize: 14 }}>{m.master_name}</Text>
                <Text style={{ color: theme.textSecondary, fontSize: 12, marginTop: 2 }}>
                  Выполнено {m.completed} · В работе {m.in_work}
                  {m.as_helper ? ` · Помощником ${m.as_helper}` : ''}
                </Text>
                {m.overdue_now > 0 && (
                  <Text style={{ color: '#cf1322', fontSize: 12, marginTop: 2, fontWeight: '600' }}>
                    🔴 Просрочено сейчас: {m.overdue_now}
                  </Text>
                )}
              </View>
              <View style={{ alignItems: 'flex-end' }}>
                <Text style={{
                  color: (m.on_time_percent ?? 0) >= 90 ? '#52c41a' : '#fa8c16',
                  fontWeight: '700', fontSize: 14,
                }}>
                  {m.on_time_percent != null ? `${m.on_time_percent}%` : '—'}
                </Text>
                <Text style={{ color: theme.textSecondary, fontSize: 10 }}>в срок</Text>
              </View>
            </View>
          ))}

          {/* Топ диспетчеров */}
          <Text style={[styles.sectionTitle, { color: theme.text }]}>📞 Топ диспетчеров</Text>
          {(data.top_dispatchers || []).length === 0 && (
            <Text style={[styles.empty, { color: theme.textSecondary }]}>За период данных нет</Text>
          )}
          {(data.top_dispatchers || []).map((d: any) => (
            <View key={d.dispatcher_id} style={[styles.topRow, { backgroundColor: theme.card, borderColor: theme.border }]}>
              <Text style={styles.medal}>{MEDALS[d.rank - 1] || d.rank}</Text>
              <View style={{ flex: 1 }}>
                <Text style={{ color: theme.text, fontWeight: '600', fontSize: 14 }}>{d.name}</Text>
                <Text style={{ color: theme.textSecondary, fontSize: 12, marginTop: 2 }}>
                  Создано {d.created} · Назначено {d.assigned} · Подтверждено {d.confirmed}
                  {d.problem ? ` · В проблемные ${d.problem}` : ''}
                </Text>
              </View>
            </View>
          ))}

          {/* Просроченные заявки */}
          {(data.overdue_orders || []).length > 0 && (
            <>
              <Text style={[styles.sectionTitle, { color: '#cf1322' }]}>
                🔴 Просроченные заявки ({summary.overdue_now})
              </Text>
              {data.overdue_orders.map((o: any) => (
                <TouchableOpacity
                  key={o.id}
                  onPress={() => navigation.navigate('OrderDetail', { id: o.id })}
                  style={[styles.topRow, { backgroundColor: '#fff1f0', borderColor: '#ffa39e' }]}
                >
                  <View style={{ flex: 1 }}>
                    <Text style={{ color: '#a8071a', fontWeight: '700', fontSize: 13 }}>
                      {o.number} · {o.priority_label}
                    </Text>
                    <Text style={{ color: '#a8071a', fontSize: 12, marginTop: 2 }} numberOfLines={1}>
                      {o.address || '—'}
                    </Text>
                    <Text style={{ color: '#a8071a', fontSize: 11, marginTop: 2 }}>
                      {o.master_name || 'мастер не назначен'} · просрочка {o.hours_late} раб. ч
                    </Text>
                  </View>
                  <Text style={{ color: '#a8071a', fontSize: 16 }}>›</Text>
                </TouchableOpacity>
              ))}
            </>
          )}

          {/* Причины просрочек */}
          {(data.late_reasons || []).length > 0 && (
            <>
              <Text style={[styles.sectionTitle, { color: theme.text }]}>📝 Причины просрочек</Text>
              {data.late_reasons.map((r: any) => (
                <View key={r.id} style={[styles.reasonRow, { backgroundColor: theme.card, borderColor: theme.border }]}>
                  <Text style={{ color: theme.text, fontSize: 13, fontWeight: '600' }}>
                    {r.number} · {r.master_name || '—'}
                  </Text>
                  <Text style={{ color: theme.textSecondary, fontSize: 12, marginTop: 2 }}>
                    {r.reason}
                  </Text>
                  <Text style={{ color: '#fa541c', fontSize: 11, marginTop: 2 }}>
                    опоздание {r.hours_late} раб. ч
                  </Text>
                </View>
              ))}
            </>
          )}
        </>
      )}

      {!loading && !data && (
        <Text style={[styles.empty, { color: theme.textSecondary }]}>Нет данных</Text>
      )}
    </ScrollView>
  );
};

const styles = StyleSheet.create({
  container: { padding: 12, paddingBottom: 40 },
  periodRow: { flexDirection: 'row', gap: 8, marginBottom: 12 },
  periodBtn: { flex: 1, paddingVertical: 8, borderRadius: 8, borderWidth: 1, alignItems: 'center' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 },
  statCard: {
    width: '31.5%', borderWidth: 1, borderRadius: 10, paddingVertical: 10, alignItems: 'center',
  },
  statValue: { fontSize: 18, fontWeight: '700' },
  statLabel: { fontSize: 10, marginTop: 2, textAlign: 'center' },
  block: { borderWidth: 1, borderRadius: 10, padding: 12, marginBottom: 12 },
  blockTitle: { fontSize: 14, fontWeight: '700', marginBottom: 6 },
  blockText: { fontSize: 12, lineHeight: 17 },
  sectionTitle: { fontSize: 15, fontWeight: '700', marginTop: 8, marginBottom: 8 },
  topRow: {
    flexDirection: 'row', alignItems: 'center', gap: 10,
    borderWidth: 1, borderRadius: 10, padding: 10, marginBottom: 6,
  },
  medal: { fontSize: 20, width: 28, textAlign: 'center' },
  reasonRow: { borderWidth: 1, borderRadius: 10, padding: 10, marginBottom: 6 },
  empty: { fontSize: 13, textAlign: 'center', paddingVertical: 12 },
});

export default StatisticsScreen;
