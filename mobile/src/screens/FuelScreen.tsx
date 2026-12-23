import React, { useState, useEffect, useCallback } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, ScrollView,
  Alert, RefreshControl, Modal, ActivityIndicator, KeyboardAvoidingView, Platform,
} from 'react-native';
import api from '../services/api';
import { useAuth } from '../contexts/AuthContext';
import { useTheme } from '../contexts/ThemeContext';

const FUEL_TYPES = [
  { key: 'ai92', label: 'АИ-92' },
  { key: 'ai95', label: 'АИ-95' },
  { key: 'ai98', label: 'АИ-98' },
  { key: 'dt', label: 'Дизель' },
  { key: 'gas', label: 'Газ' },
];

const pad2 = (n: number) => String(n).padStart(2, '0');

/** Сегодняшняя дата в формате YYYY-MM-DD */
const todayIso = (): string => {
  const d = new Date();
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
};

/** YYYY-MM-DD → ДД.ММ.ГГГГ */
const isoToDisplay = (iso: string): string => {
  const parts = String(iso || '').slice(0, 10).split('-');
  if (parts.length !== 3) return String(iso || '');
  return `${parts[2]}.${parts[1]}.${parts[0]}`;
};

/** ДД.ММ.ГГГГ (или ДД.ММ.ГГ) → YYYY-MM-DD; null, если дата некорректна */
const displayToIso = (text: string): string | null => {
  const m = text.trim().match(/^(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{2,4})$/);
  if (!m) return null;
  const dd = Number(m[1]);
  const mo = Number(m[2]);
  let y = Number(m[3]);
  if (y < 100) y += 2000;
  const d = new Date(y, mo - 1, dd);
  if (d.getFullYear() !== y || d.getMonth() !== mo - 1 || d.getDate() !== dd) return null;
  return `${y}-${pad2(mo)}-${pad2(dd)}`;
};

const addDays = (iso: string, days: number): string => {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(y, (m || 1) - 1, (d || 1) + days);
  return `${dt.getFullYear()}-${pad2(dt.getMonth() + 1)}-${pad2(dt.getDate())}`;
};

const FuelScreen: React.FC<{ navigation: any }> = () => {
  const { user } = useAuth();
  const { theme } = useTheme();
  const masterId = (user as any)?.master_profile?.id;

  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  // Форма новой заправки
  const [modalOpen, setModalOpen] = useState(false);
  const [dateText, setDateText] = useState(isoToDisplay(todayIso()));
  const [liters, setLiters] = useState('');
  const [fuelType, setFuelType] = useState('ai95');
  const [price, setPrice] = useState('');
  const [odometer, setOdometer] = useState('');
  const [station, setStation] = useState('');
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);

  const fetchRecords = useCallback(async () => {
    if (!masterId) { setLoading(false); return; }
    try {
      const res = await api.get(`/masters/${masterId}/fuel_records/`);
      setData(res.data);
    } catch (e: any) {
      /* тихо: покажем пустой список */
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [masterId]);

  useEffect(() => {
    fetchRecords();
  }, [fetchRecords]);

  const openModal = () => {
    const d = data?.defaults || {};
    setDateText(isoToDisplay(todayIso()));
    setLiters('');
    setFuelType(d.fuel_type || 'ai95');
    setPrice(d.fuel_price ? String(d.fuel_price) : '');
    setOdometer('');
    setStation('');
    setNotes('');
    setModalOpen(true);
  };

  const shiftDate = (days: number) => {
    const iso = displayToIso(dateText) || todayIso();
    setDateText(isoToDisplay(addDays(iso, days)));
  };

  const submit = async () => {
    const lit = parseFloat(liters.replace(',', '.'));
    if (!lit || lit <= 0) {
      Alert.alert('Ошибка', 'Укажите количество литров');
      return;
    }
    const filledAt = displayToIso(dateText);
    if (!filledAt) {
      Alert.alert('Ошибка', 'Дата должна быть в формате ДД.ММ.ГГГГ');
      return;
    }
    const p = price.trim() ? parseFloat(price.replace(',', '.')) : 0;
    setSaving(true);
    try {
      await api.post(`/masters/${masterId}/fuel_records/`, {
        filled_at: filledAt,
        liters: lit,
        fuel_type: fuelType,
        price_per_liter: p || 0,
        odometer: odometer.trim() ? Math.round(Number(odometer.replace(/\D/g, ''))) : null,
        station: station.trim(),
        notes: notes.trim(),
        source: 'app',
      });
      setModalOpen(false);
      Alert.alert('Готово', 'Заправка записана');
      await fetchRecords();
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || e?.response?.data?.detail || 'Не удалось сохранить заправку');
    } finally {
      setSaving(false);
    }
  };

  const removeRecord = (rec: any) => {
    Alert.alert('Удалить заправку?', `${isoToDisplay(rec.filled_at)} · ${rec.liters} л`, [
      { text: 'Отмена', style: 'cancel' },
      {
        text: 'Удалить', style: 'destructive', onPress: async () => {
          try {
            await api.delete(`/masters/${masterId}/fuel_records/${rec.id}/`);
            fetchRecords();
          } catch (e: any) {
            Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось удалить');
          }
        },
      },
    ]);
  };

  if (!masterId) {
    return (
      <View style={[styles.centered, { backgroundColor: theme.background }]}>
        <Text style={{ color: theme.textSecondary, textAlign: 'center', padding: 24 }}>
          Раздел доступен только мастеру (в профиле нет карточки мастера).
        </Text>
      </View>
    );
  }

  const items = data?.items || [];
  const d = data?.defaults || {};
  const num = (v: any, digits = 2) => Number(v || 0).toLocaleString('ru-RU', {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  });

  return (
    <View style={{ flex: 1, backgroundColor: theme.background }}>
      <ScrollView
        contentContainerStyle={styles.container}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); fetchRecords(); }} />}
      >
        {/* Сводка */}
        <View style={[styles.card, { backgroundColor: theme.card, borderColor: theme.border }]}>
          <Text style={[styles.cardTitle, { color: theme.primary }]}>⛽ Мои заправки</Text>
          <View style={styles.sumRow}>
            <View style={styles.sumCell}>
              <Text style={[styles.sumLabel, { color: theme.textSecondary }]}>Заправлено</Text>
              <Text style={[styles.sumValue, { color: theme.text }]}>{num(data?.total_liters || 0)} л</Text>
            </View>
            <View style={styles.sumCell}>
              <Text style={[styles.sumLabel, { color: theme.textSecondary }]}>Сумма</Text>
              <Text style={[styles.sumValue, { color: theme.text }]}>{num(data?.total_cost || 0, 0)} ₽</Text>
            </View>
            <View style={styles.sumCell}>
              <Text style={[styles.sumLabel, { color: theme.textSecondary }]}>Записей</Text>
              <Text style={[styles.sumValue, { color: theme.text }]}>{data?.count || 0}</Text>
            </View>
          </View>
          {(d.fuel_consumption || d.fuel_price) ? (
            <Text style={{ color: theme.textTertiary, fontSize: 12, marginTop: 8 }}>
              {d.vehicle_name ? `${d.vehicle_name} · ` : ''}
              {d.fuel_type_display || ''} · норма {d.fuel_consumption || 0} л/100 км
              {d.fuel_price ? ` · ${d.fuel_price} ₽/л` : ''}
            </Text>
          ) : null}
          <TouchableOpacity style={styles.addBtn} onPress={openModal}>
            <Text style={styles.addBtnText}>＋ Добавить заправку</Text>
          </TouchableOpacity>
        </View>

        {/* Список заправок */}
        {loading ? (
          <ActivityIndicator size="large" color={theme.primary} style={{ marginTop: 24 }} />
        ) : items.length === 0 ? (
          <Text style={{ color: theme.textTertiary, textAlign: 'center', marginTop: 24 }}>
            Заправок пока нет. Нажмите «Добавить заправку», чтобы внести первую.
          </Text>
        ) : (
          items.map((r: any) => (
            <TouchableOpacity
              key={r.id}
              activeOpacity={0.8}
              onLongPress={() => removeRecord(r)}
              style={[styles.card, { backgroundColor: theme.card, borderColor: theme.border }]}
            >
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                <Text style={{ color: theme.text, fontSize: 15, fontWeight: '700' }}>
                  {isoToDisplay(r.filled_at)} · {num(r.liters)} л
                </Text>
                <Text style={{ color: theme.primary, fontSize: 15, fontWeight: '700' }}>
                  {Number(r.total_cost || 0) > 0 ? `${num(r.total_cost, 0)} ₽` : '—'}
                </Text>
              </View>
              <Text style={{ color: theme.textSecondary, fontSize: 13, marginTop: 4 }}>
                {r.fuel_type_display}
                {Number(r.price_per_liter || 0) > 0 ? ` · ${num(r.price_per_liter)} ₽/л` : ''}
                {r.odometer ? ` · одометр ${Number(r.odometer).toLocaleString('ru-RU')} км` : ''}
              </Text>
              {r.station ? (
                <Text style={{ color: theme.textSecondary, fontSize: 13, marginTop: 2 }}>📍 {r.station}</Text>
              ) : null}
              {r.notes ? (
                <Text style={{ color: theme.textTertiary, fontSize: 12, marginTop: 2 }}>{r.notes}</Text>
              ) : null}
              {r.source === 'app' ? (
                <Text style={{ color: theme.textTertiary, fontSize: 11, marginTop: 4 }}>внесено из приложения</Text>
              ) : null}
            </TouchableOpacity>
          ))
        )}

        {items.length > 0 && (
          <Text style={{ color: theme.textTertiary, fontSize: 11, textAlign: 'center', marginTop: 8 }}>
            Долгое нажатие на запись — удалить
          </Text>
        )}
      </ScrollView>

      {/* Модалка новой заправки */}
      <Modal visible={modalOpen} transparent animationType="fade" onRequestClose={() => setModalOpen(false)}>
        <KeyboardAvoidingView
          style={[styles.modalOverlay, { backgroundColor: theme.overlay }]}
          behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        >
          <View style={[styles.modalCard, { backgroundColor: theme.card }]}>
            <ScrollView keyboardShouldPersistTaps="handled">
              <Text style={[styles.modalTitle, { color: theme.text }]}>⛽ Новая заправка</Text>

              <Text style={[styles.label, { color: theme.textSecondary }]}>Дата</Text>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                <TouchableOpacity
                  style={[styles.dateBtn, { borderColor: theme.border, backgroundColor: theme.chipBg }]}
                  onPress={() => shiftDate(-1)}
                >
                  <Text style={{ color: theme.text, fontSize: 14 }}>−1 дн</Text>
                </TouchableOpacity>
                <TextInput
                  style={[styles.input, { flex: 1, backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
                  value={dateText}
                  onChangeText={setDateText}
                  placeholder="ДД.ММ.ГГГГ"
                  placeholderTextColor={theme.textTertiary}
                  keyboardType="numbers-and-punctuation"
                />
                <TouchableOpacity
                  style={[styles.dateBtn, { borderColor: theme.border, backgroundColor: theme.chipBg }]}
                  onPress={() => setDateText(isoToDisplay(todayIso()))}
                >
                  <Text style={{ color: theme.text, fontSize: 14 }}>Сегодня</Text>
                </TouchableOpacity>
              </View>

              <Text style={[styles.label, { color: theme.textSecondary }]}>Литров</Text>
              <TextInput
                style={[styles.input, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
                value={liters}
                onChangeText={setLiters}
                keyboardType="decimal-pad"
                placeholder="45"
                placeholderTextColor={theme.textTertiary}
              />

              <Text style={[styles.label, { color: theme.textSecondary }]}>Топливо</Text>
              <View style={styles.chipsWrap}>
                {FUEL_TYPES.map((f) => (
                  <TouchableOpacity
                    key={f.key}
                    style={[
                      styles.chip,
                      { backgroundColor: theme.chipBg, borderColor: theme.border },
                      fuelType === f.key && { backgroundColor: theme.chipActiveBg, borderColor: theme.chipActiveBg },
                    ]}
                    onPress={() => setFuelType(f.key)}
                  >
                    <Text style={{ color: fuelType === f.key ? '#fff' : theme.text, fontSize: 14 }}>{f.label}</Text>
                  </TouchableOpacity>
                ))}
              </View>

              <View style={{ flexDirection: 'row', gap: 10 }}>
                <View style={{ flex: 1 }}>
                  <Text style={[styles.label, { color: theme.textSecondary }]}>Цена за литр, ₽</Text>
                  <TextInput
                    style={[styles.input, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
                    value={price}
                    onChangeText={setPrice}
                    keyboardType="decimal-pad"
                    placeholder={d.fuel_price ? String(d.fuel_price) : '0'}
                    placeholderTextColor={theme.textTertiary}
                  />
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={[styles.label, { color: theme.textSecondary }]}>Одометр, км</Text>
                  <TextInput
                    style={[styles.input, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
                    value={odometer}
                    onChangeText={setOdometer}
                    keyboardType="number-pad"
                    placeholder="123456"
                    placeholderTextColor={theme.textTertiary}
                  />
                </View>
              </View>

              <Text style={[styles.label, { color: theme.textSecondary }]}>АЗС</Text>
              <TextInput
                style={[styles.input, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
                value={station}
                onChangeText={setStation}
                placeholder="Например: Лукойл"
                placeholderTextColor={theme.textTertiary}
              />

              <Text style={[styles.label, { color: theme.textSecondary }]}>Примечание</Text>
              <TextInput
                style={[styles.input, { height: 70, textAlignVertical: 'top', backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
                value={notes}
                onChangeText={setNotes}
                placeholder="Необязательно"
                placeholderTextColor={theme.textTertiary}
                multiline
              />

              <View style={{ flexDirection: 'row', gap: 10, marginTop: 18 }}>
                <TouchableOpacity
                  style={[styles.modalBtn, { borderColor: theme.border, backgroundColor: theme.chipBg }]}
                  onPress={() => setModalOpen(false)}
                  disabled={saving}
                >
                  <Text style={{ color: theme.text, fontWeight: '600' }}>Отмена</Text>
                </TouchableOpacity>
                <TouchableOpacity
                  style={[styles.modalBtn, { backgroundColor: theme.primary, borderColor: theme.primary }]}
                  onPress={submit}
                  disabled={saving}
                >
                  <Text style={{ color: '#fff', fontWeight: '700' }}>
                    {saving ? 'Сохранение…' : '💾 Сохранить'}
                  </Text>
                </TouchableOpacity>
              </View>
            </ScrollView>
          </View>
        </KeyboardAvoidingView>
      </Modal>
    </View>
  );
};

const styles = StyleSheet.create({
  container: { padding: 12, paddingBottom: 40 },
  centered: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  card: { borderWidth: 1, borderRadius: 12, padding: 14, marginBottom: 12 },
  cardTitle: { fontSize: 16, fontWeight: '700', marginBottom: 10 },
  sumRow: { flexDirection: 'row', justifyContent: 'space-between' },
  sumCell: { flex: 1 },
  sumLabel: { fontSize: 12 },
  sumValue: { fontSize: 17, fontWeight: '700', marginTop: 2 },
  addBtn: { backgroundColor: '#1677ff', borderRadius: 10, paddingVertical: 12, alignItems: 'center', marginTop: 14 },
  addBtnText: { color: '#fff', fontSize: 15, fontWeight: '700' },
  modalOverlay: { flex: 1, justifyContent: 'center', padding: 14 },
  modalCard: { borderRadius: 14, padding: 16, maxHeight: '88%' },
  modalTitle: { fontSize: 18, fontWeight: '700', marginBottom: 6 },
  label: { fontSize: 13, fontWeight: '600', marginTop: 12, marginBottom: 6 },
  input: { borderWidth: 1, borderRadius: 8, padding: 11, fontSize: 16 },
  dateBtn: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 11 },
  chipsWrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 12, paddingVertical: 8 },
  modalBtn: { flex: 1, borderWidth: 1, borderRadius: 10, paddingVertical: 13, alignItems: 'center' },
});

export default FuelScreen;
