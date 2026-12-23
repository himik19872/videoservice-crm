import React, { useCallback, useEffect, useState } from 'react';
import {
  View, Text, StyleSheet, Image, TouchableOpacity, ScrollView,
  ActivityIndicator, Alert,
} from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import api, { getServerBaseUrl } from '../services/api';
import { useTheme } from '../contexts/ThemeContext';
import { useAuth } from '../contexts/AuthContext';
import { canViewAllOrders } from '../utils/access';

const ROLE_NAMES: Record<string, string> = {
  admin: 'Администратор',
  dispatcher: 'Диспетчер',
  master: 'Мастер',
  installer: 'Монтажник',
  engineer: 'Инженер',
  chief_engineer: 'Главный инженер',
  supervisor: 'Начальник сервисной службы',
  tech_director: 'Технический директор',
  executive_director: 'Исполнительный директор',
  general_director: 'Генеральный директор',
  clerk: 'Делопроизводитель',
  accountant: 'Бухгалтер',
  cashier: 'Кассир',
  secretary: 'Секретарь',
};

const ProfileScreen: React.FC<{ navigation: any }> = ({ navigation }) => {
  const { theme } = useTheme();
  const { user } = useAuth();
  const [profile, setProfile] = useState<any>(null);
  const [photoUrl, setPhotoUrl] = useState('');
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [cashDebts, setCashDebts] = useState<any>(null);

  const toAbsolute = async (path?: string) => {
    if (!path) return '';
    if (path.startsWith('http')) return path;
    const base = await getServerBaseUrl();
    return `${base}${path}`;
  };

  const load = useCallback(async () => {
    try {
      const res = await api.get('/users/me/');
      setProfile(res.data);
      setPhotoUrl(await toAbsolute(res.data?.profile?.photo));
      if (res.data?.master_profile) {
        try {
          const cash = await api.get('/cash/my_debts/');
          setCashDebts(cash.data);
        } catch (e) { /* нет данных по кассе */ }
      }
    } catch (e) {
      Alert.alert('Ошибка', 'Не удалось загрузить профиль');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const pickPhoto = async () => {
    const { status } = await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (status !== 'granted') {
      Alert.alert('Нет доступа', 'Разрешите доступ к галерее, чтобы выбрать фото');
      return;
    }
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'],
      allowsEditing: true,
      aspect: [1, 1],
      quality: 0.7,
    });
    if (result.canceled || !result.assets?.length) return;

    const uri = result.assets[0].uri;
    const formData = new FormData();
    const ext = uri.split('.').pop() || 'jpg';
    formData.append('photo', {
      uri,
      name: `photo.${ext}`,
      type: `image/${ext === 'png' ? 'png' : 'jpeg'}`,
    } as any);

    setUploading(true);
    try {
      const res = await api.post('/users/me/photo/', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setPhotoUrl(await toAbsolute(res.data?.photo));
      Alert.alert('Готово', 'Фото обновлено');
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось загрузить фото');
    } finally {
      setUploading(false);
    }
  };

  const fullName = [profile?.last_name, profile?.first_name].filter(Boolean).join(' ')
    || user?.last_name || user?.first_name || profile?.username || '—';
  const role = profile?.profile?.role || profile?.role || user?.role || '';
  const phone = profile?.profile?.phone || profile?.master_profile?.phone || '';
  const email = profile?.email || user?.email || '';
  const initials = (fullName || '?')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((s: string) => s[0]?.toUpperCase())
    .join('');

  if (loading) {
    return (
      <View style={[styles.centered, { backgroundColor: theme.background }]}>
        <ActivityIndicator size="large" color={theme.primary} />
      </View>
    );
  }

  return (
    <ScrollView style={{ backgroundColor: theme.background }} contentContainerStyle={styles.container}>
      <View style={styles.avatarWrap}>
        <TouchableOpacity onPress={pickPhoto} disabled={uploading} activeOpacity={0.8}>
          {photoUrl ? (
            <Image source={{ uri: photoUrl }} style={styles.avatar} />
          ) : (
            <View style={[styles.avatar, styles.avatarEmpty, { backgroundColor: theme.primary }]}>
              <Text style={styles.avatarInitials}>{initials}</Text>
            </View>
          )}
          <View style={[styles.cameraBadge, { backgroundColor: theme.primary }]}>
            <Text style={{ color: '#fff', fontSize: 12 }}>{uploading ? '…' : '📷'}</Text>
          </View>
        </TouchableOpacity>
        <Text style={[styles.name, { color: theme.text }]}>{fullName}</Text>
        <Text style={[styles.role, { color: theme.textSecondary }]}>
          {ROLE_NAMES[role] || role}
        </Text>
      </View>

      <View style={[styles.card, { backgroundColor: theme.card, borderColor: theme.border }]}>
        <Text style={[styles.cardTitle, { color: theme.primary }]}>Контактные данные</Text>
        <View style={[styles.row, { borderBottomColor: theme.border }]}>
          <Text style={[styles.rowLabel, { color: theme.textSecondary }]}>Телефон</Text>
          <Text style={[styles.rowValue, { color: theme.text }]}>{phone || '—'}</Text>
        </View>
        <View style={[styles.row, { borderBottomColor: theme.border }]}>
          <Text style={[styles.rowLabel, { color: theme.textSecondary }]}>Email</Text>
          <Text style={[styles.rowValue, { color: theme.text }]}>{email || '—'}</Text>
        </View>
        <View style={[styles.row, { borderBottomWidth: 0 }]}>
          <Text style={[styles.rowLabel, { color: theme.textSecondary }]}>Логин</Text>
          <Text style={[styles.rowValue, { color: theme.text }]}>{profile?.username || '—'}</Text>
        </View>
      </View>

      <TouchableOpacity style={[styles.photoBtn, { borderColor: theme.primary }]} onPress={pickPhoto} disabled={uploading}>
        <Text style={{ color: theme.primary, fontWeight: '600' }}>
          {uploading ? 'Загрузка фото…' : '📷 Изменить фото'}
        </Text>
      </TouchableOpacity>

      {cashDebts && (cashDebts.count > 0 || (cashDebts.submitted || []).length > 0) && (
        <View style={[styles.card, { backgroundColor: theme.card, borderColor: theme.border }]}>
          <Text style={[styles.cardTitle, { color: theme.primary }]}>💵 Наличные к сдаче в кассу</Text>

          {cashDebts.count > 0 ? (
            <>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <Text style={{ color: theme.textSecondary, fontSize: 13 }}>Всего к сдаче:</Text>
                <Text style={{ color: '#cf1322', fontWeight: '700', fontSize: 18 }}>
                  {Number(cashDebts.total || 0).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₽
                </Text>
              </View>
              {(cashDebts.pending || []).map((d: any) => (
                <View key={d.id} style={[styles.row, { borderBottomColor: theme.border }]}>
                  <Text style={[styles.rowLabel, { color: theme.textSecondary }]}>
                    Заявка {d.order_number}
                    {d.days_ago > 0 ? ` · ${d.days_ago} дн.` : ' · сегодня'}
                  </Text>
                  <Text style={[styles.rowValue, { color: '#cf1322', fontWeight: '700' }]}>
                    {Number(d.amount || 0).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₽
                  </Text>
                </View>
              ))}
              <Text style={{ fontSize: 12, color: theme.textTertiary, marginTop: 8 }}>
                Наличные находятся у вас до момента сдачи кассиру
              </Text>
            </>
          ) : (
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 4 }}>
              <Text style={{ color: '#52c41a', fontWeight: '700' }}>✅ Все наличные сданы</Text>
            </View>
          )}

          {(cashDebts.submitted || []).length > 0 && (
            <>
              <Text style={{ color: theme.textSecondary, fontSize: 13, fontWeight: '700', marginTop: 12, marginBottom: 4 }}>
                Сдано
              </Text>
              {(cashDebts.submitted || []).slice(0, 5).map((d: any) => (
                <View key={d.id} style={[styles.row, { borderBottomColor: theme.border }]}>
                  <Text style={[styles.rowLabel, { color: theme.textSecondary }]}>
                    Заявка {d.order_number}
                    {d.receipt_number ? ` · ${d.receipt_number}` : ''}
                  </Text>
                  <Text style={[styles.rowValue, { color: theme.success }]}>
                    ✅ {Number(d.amount || 0).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₽
                    {d.submitted_at_display ? ` · ${d.submitted_at_display}` : ''}
                  </Text>
                </View>
              ))}
            </>
          )}
        </View>
      )}

      {canViewAllOrders(user) && (
        <TouchableOpacity
          style={[styles.photoBtn, { borderColor: '#52c41a', backgroundColor: '#f6ffed' }]}
          onPress={() => navigation.navigate('Statistics')}
        >
          <Text style={{ color: '#237804', fontWeight: '700' }}>📈 Статистика и сроки</Text>
        </TouchableOpacity>
      )}

      {(user as any)?.master_profile?.id ? (
        <TouchableOpacity
          style={[styles.photoBtn, { borderColor: theme.primary, backgroundColor: theme.chipBg }]}
          onPress={() => navigation.navigate('Fuel')}
        >
          <Text style={{ color: theme.primary, fontWeight: '700' }}>⛽ Мои заправки (топливо)</Text>
        </TouchableOpacity>
      ) : null}

      <Text style={[styles.hint, { color: theme.textTertiary }]}>
        Нажмите на фото, чтобы обновить его. Пароль меняет администратор.
      </Text>
    </ScrollView>
  );
};

const styles = StyleSheet.create({
  container: { padding: 16, paddingBottom: 40 },
  centered: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  avatarWrap: { alignItems: 'center', marginBottom: 20 },
  avatar: { width: 120, height: 120, borderRadius: 60 },
  avatarEmpty: { justifyContent: 'center', alignItems: 'center' },
  avatarInitials: { color: '#fff', fontSize: 40, fontWeight: '700' },
  cameraBadge: {
    position: 'absolute', right: 0, bottom: 0, width: 34, height: 34,
    borderRadius: 17, justifyContent: 'center', alignItems: 'center',
  },
  name: { fontSize: 20, fontWeight: '700', marginTop: 12, textAlign: 'center' },
  role: { fontSize: 14, marginTop: 2 },
  card: { borderWidth: 1, borderRadius: 12, padding: 14, marginBottom: 16 },
  cardTitle: { fontSize: 15, fontWeight: '700', marginBottom: 8 },
  row: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 10, borderBottomWidth: 1 },
  rowLabel: { fontSize: 13 },
  rowValue: { fontSize: 14, fontWeight: '500', flexShrink: 1, textAlign: 'right', marginLeft: 12 },
  photoBtn: { borderWidth: 1, borderRadius: 10, paddingVertical: 12, alignItems: 'center', marginBottom: 12 },
  hint: { fontSize: 12, textAlign: 'center', lineHeight: 1.4 },
});

export default ProfileScreen;
