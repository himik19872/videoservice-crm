import React, { useEffect, useRef } from 'react';
import { NavigationContainer, DefaultTheme, DarkTheme } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { ActivityIndicator, View, Text, TouchableOpacity, StyleSheet, Alert, Platform, Modal, TextInput, ScrollView } from 'react-native';
import { AuthProvider, useAuth } from './src/contexts/AuthContext';
import { ThemeProvider, useTheme } from './src/contexts/ThemeContext';
import { OfflineProvider, setOfflineApi, useOffline } from './src/contexts/OfflineContext';
import { ServerProvider, useServer } from './src/contexts/ServerContext';
import { NotificationsProvider } from './src/contexts/NotificationsContext';
import api from './src/services/api';
import { autoCheckUpdates, checkForUpdates, downloadAndInstall } from './src/services/updateService';
import { navigationRef } from './src/services/navigationRef';
import { onOpenShiftRequest } from './src/services/shiftEvents';

// Screens
import LoginScreen from './src/screens/LoginScreen';
import OrdersListScreen from './src/screens/OrdersListScreen';
import OrderDetailScreen from './src/screens/OrderDetailScreen';
import SignatureScreen from './src/screens/SignatureScreen';
import InventoryScreen from './src/screens/InventoryScreen';
import InventoryDetailScreen from './src/screens/InventoryDetailScreen';
import MasterZipScreen from './src/screens/MasterZipScreen';
import PaymentsScreen from './src/screens/PaymentsScreen';
import AddPaymentScreen from './src/screens/AddPaymentScreen';
import MessagesScreen from './src/screens/MessagesScreen';
import ServerSetupScreen from './src/screens/ServerSetupScreen';
import WikiScreen from './src/screens/WikiScreen';
import ProfileScreen from './src/screens/ProfileScreen';
import StatisticsScreen from './src/screens/StatisticsScreen';
import FuelScreen from './src/screens/FuelScreen';

const Stack = createNativeStackNavigator();

// Прокидываем api в OfflineContext
setOfflineApi(api);

function AuthStack() {
  const { theme } = useTheme();
  const { isConfigured, loading } = useServer();
  const [showSetup, setShowSetup] = React.useState(false);

  React.useEffect(() => {
    // Если сервер не настроен, показываем экран настройки
    if (!loading && !isConfigured) {
      setShowSetup(true);
    }
  }, [loading, isConfigured]);

  if (loading) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: '#f0f2f5' }}>
        <ActivityIndicator size="large" color="#1677ff" />
        <Text style={{ marginTop: 12, color: '#888' }}>Загрузка...</Text>
      </View>
    );
  }

  if (showSetup || !isConfigured) {
    return <ServerSetupScreen onConfigured={() => setShowSetup(false)} />;
  }

  return (
    <Stack.Navigator>
      <Stack.Screen
        name="Login"
        component={LoginScreen}
        options={{ headerShown: false }}
      />
    </Stack.Navigator>
  );
}

function AppStack() {
  const { user } = useAuth();
  const { theme, isDark, toggleTheme } = useTheme();
  const { isOnline, pendingActions } = useOffline();
  const [shiftActive, setShiftActive] = React.useState(false);
  // Модалки смены: 'start' — «Доброе утро», 'end' — итоги смены, 'result' — результат закрытия
  const [shiftModal, setShiftModal] = React.useState<null | 'start' | 'end' | 'result'>(null);
  const [morning, setMorning] = React.useState<any>(null);
  const [morningLoading, setMorningLoading] = React.useState(false);
  const [shiftOdo, setShiftOdo] = React.useState('');
  const [prevOdo, setPrevOdo] = React.useState('');
  const [shiftSaving, setShiftSaving] = React.useState(false);
  const [shiftResult, setShiftResult] = React.useState<any>(null);

  const checkShift = async () => {
    try {
      const res = await api.get('/users/me/');
      const onShift = res.data?.profile?.is_on_shift || false;
      setShiftActive(onShift);
      // Утром принудительно напоминаем открыть смену: если есть заявки на сегодня — сразу «Доброе утро»
      const role = res.data?.role;
      if (!onShift && (role === 'master' || role === 'installer')) {
        try {
          const m = await api.get('/shifts/morning/');
          if ((m.data?.orders_today || 0) > 0 || m.data?.pending_odometer) {
            setMorning(m.data);
            setShiftOdo('');
            setPrevOdo('');
            setShiftModal('start');
          }
        } catch {}
      }
    } catch {}
  };
  React.useEffect(() => { checkShift(); }, []);

  // Другие экраны могут попросить открыть смену (например, при попытке взять заявку без смены)
  const shiftActiveRef = React.useRef(false);
  React.useEffect(() => { shiftActiveRef.current = shiftActive; }, [shiftActive]);
  React.useEffect(() => onOpenShiftRequest(() => {
    if (shiftActiveRef.current) {
      Alert.alert('Смена уже открыта', 'Можно работать с заявками.');
      return;
    }
    setShiftOdo('');
    setPrevOdo('');
    setShiftModal('start');
    setMorning(null);
    setMorningLoading(true);
    api.get('/shifts/morning/')
      .then((res) => setMorning(res.data))
      .catch(() => setMorning({ greeting: 'Доброе утро!', orders_today: 0, orders: [], overdue: 0, cash_on_hand: 0 }))
      .finally(() => setMorningLoading(false));
  }), []);

  const isStaff = user?.role === 'admin' || user?.role === 'dispatcher';
  const roleLabel = user?.role === 'admin' ? 'Админ' : user?.role === 'dispatcher' ? 'Диспетчер' : 'Мастер';
  // Есть ли у мастера автомобиль: без него одометр в смене не спрашиваем
  const hasVehicle = !(
    morning?.has_vehicle === false || (user as any)?.master_profile?.has_vehicle === false
  );

  /** Кнопка в шапке: если смена открыта — показать итоги и закрыть, иначе — «Доброе утро» */
  const toggleShift = async () => {
    setShiftOdo('');
    setPrevOdo('');
    if (shiftActive) {
      setShiftModal('end');
      return;
    }
    setShiftModal('start');
    setMorning(null);
    setMorningLoading(true);
    try {
      const res = await api.get('/shifts/morning/');
      setMorning(res.data);
    } catch (e: any) {
      setMorning({ greeting: 'Доброе утро!', orders_today: 0, orders: [], overdue: 0, cash_on_hand: 0 });
    } finally {
      setMorningLoading(false);
    }
  };

  const submitStartShift = async () => {
    if (shiftSaving) return;
    const raw = shiftOdo.trim().replace(',', '.');
    if (raw && isNaN(Number(raw))) {
      Alert.alert('Проверьте пробег', 'Введите число — показания одометра в км');
      return;
    }
    const body: any = {};
    // Прошлая смена без конечного пробега — сначала вводим его
    if (morning?.pending_odometer) {
      const prevRaw = prevOdo.trim().replace(',', '.');
      if (!prevRaw || isNaN(Number(prevRaw))) {
        Alert.alert(
          'Нужен пробег за прошлую смену',
          'Введите показание одометра на конец прошлой смены — без этого смену открыть нельзя.',
        );
        return;
      }
      if (Number(prevRaw) < Number(morning.pending_odometer.odometer_start || 0)) {
        Alert.alert('Проверьте пробег', 'Пробег на конец смены не может быть меньше начального.');
        return;
      }
      body.prev_odometer_end = Number(prevRaw);
    }
    setShiftSaving(true);
    try {
      if (raw) body.odometer_start = Number(raw);
      const res = await api.post('/shifts/start/', body);
      setShiftActive(true);
      setShiftModal(null);
      setMorning(res.data?.morning || morning);
      Alert.alert('🌅 Смена открыта', `Удачного дня! Заявок на сегодня: ${res.data?.morning?.orders_today ?? morning?.orders_today ?? 0}`);
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось открыть смену');
    } finally {
      setShiftSaving(false);
    }
  };

  const submitEndShift = async () => {
    if (shiftSaving) return;
    const raw = shiftOdo.trim().replace(',', '.');
    if (raw && isNaN(Number(raw))) {
      Alert.alert('Проверьте пробег', 'Введите число — показания одометра в км');
      return;
    }
    setShiftSaving(true);
    try {
      const body: any = {};
      if (raw) body.odometer_end = Number(raw);
      const res = await api.post('/shifts/end/', body);
      setShiftActive(false);
      setShiftResult(res.data);
      setShiftModal('result');
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось закрыть смену');
    } finally {
      setShiftSaving(false);
    }
  };

  const handleManualUpdate = async () => {
    try {
      const upd = await checkForUpdates();
      if (!upd) {
        Alert.alert('Не удалось проверить', 'Нет связи с сервером. Проверьте интернет и повторите.');
        return;
      }
      if (upd.hasUpdate && upd.downloadUrl) {
        Alert.alert(
          'Доступно обновление',
          `Новая версия: ${upd.latestVersion}\n\nЧто нового:\n${upd.changelog || '—'}`,
          [
            { text: 'Позже', style: 'cancel' },
            { text: 'Обновить', onPress: () => { downloadAndInstall(upd.downloadUrl!); } },
          ],
        );
      } else {
        Alert.alert('Обновлений нет', 'У вас актуальная версия приложения');
      }
    } catch (e: any) {
      Alert.alert('Ошибка проверки', e?.message || 'Попробуйте позже');
    }
  };

  const headerStyle = { backgroundColor: theme.headerBg };
  const headerTintColor = theme.headerTint;

  // Безопасный переход из шапки (используем глобальный navigationRef)
  const goTo = (screen: string, params?: any) => {
    try {
      if (navigationRef.isReady()) (navigationRef as any).navigate(screen, params);
    } catch (e) {
      console.log('[Nav] navigate error:', e);
    }
  };

  const commonHeaderRight = () => (
    <View style={{ flexDirection: 'row', alignItems: 'center' }}>
      {!isOnline && <Text style={{ color: '#ff4d4f', marginRight: 6, fontSize: 14 }}>📴</Text>}
      {pendingActions.length > 0 && (
        <Text style={{ color: '#fa8c16', marginRight: 6, fontSize: 12 }}>{pendingActions.length}⚡</Text>
      )}
      <TouchableOpacity onPress={handleManualUpdate} style={styles.themeBtn}>
        <Text style={{ fontSize: 16 }}>🔄</Text>
      </TouchableOpacity>
      <TouchableOpacity onPress={() => goTo('ServerSetup')} style={styles.themeBtn}>
        <Text style={{ fontSize: 16 }}>⚙️</Text>
      </TouchableOpacity>
      <TouchableOpacity onPress={toggleTheme} style={styles.themeBtn}>
        <Text style={{ fontSize: 16 }}>{isDark ? '☀️' : '🌙'}</Text>
      </TouchableOpacity>
      <TouchableOpacity onPress={toggleShift} style={[styles.shiftBtn, { backgroundColor: shiftActive ? '#52c41a' : '#fa8c16' }]}>
        <Text style={styles.shiftBtnText}>{shiftActive ? '🟢 Смена' : '▶ Старт'}</Text>
      </TouchableOpacity>
      <TouchableOpacity onPress={() => goTo('Profile')} style={styles.logoutBtn}>
        <Text style={styles.logoutText}>{roleLabel} · Профиль</Text>
      </TouchableOpacity>
    </View>
  );

  return (
    <>
    <Stack.Navigator>
      {/* Основные экраны */}
      <Stack.Screen
        name="OrdersList"
        component={OrdersListScreen}
        options={{
          title: 'Заявки',
          headerStyle,
          headerTintColor,
          headerTitleStyle: { fontWeight: '600' },
          headerRight: commonHeaderRight,
        }}
      />
      {/* Личные заявки мастера/инженера: только там, где он исполнитель */}
      <Stack.Screen
        name="MyOrders"
        component={OrdersListScreen as any}
        initialParams={{ mode: 'executor' }}
        options={{
          title: '🔧 Мои заявки',
          headerStyle,
          headerTintColor,
          headerTitleStyle: { fontWeight: '600' },
          headerRight: commonHeaderRight,
        }}
      />
      <Stack.Screen
        name="OrderDetail"
        component={OrderDetailScreen as any}
        options={{
          title: 'Детали заявки',
          headerStyle,
          headerTintColor,
        }}
      />
      <Stack.Screen
        name="Profile"
        component={ProfileScreen as any}
        options={{
          title: '👤 Профиль',
          headerStyle,
          headerTintColor,
        }}
      />
      <Stack.Screen
        name="Statistics"
        component={StatisticsScreen as any}
        options={{
          title: '📈 Статистика',
          headerStyle,
          headerTintColor,
        }}
      />
      <Stack.Screen
        name="Fuel"
        component={FuelScreen as any}
        options={{
          title: '⛽ Заправки',
          headerStyle,
          headerTintColor,
        }}
      />
      <Stack.Screen
        name="AddPayment"
        component={AddPaymentScreen as any}
        options={{
          title: 'Приём оплаты',
          headerStyle,
          headerTintColor,
        }}
      />

      {/* Склад (только staff) */}
      {isStaff && (
        <>
          <Stack.Screen
            name="Inventory"
            component={InventoryScreen}
            options={{
              title: '📦 Склад',
              headerStyle,
              headerTintColor,
            }}
          />
          <Stack.Screen
            name="InventoryDetail"
            component={InventoryDetailScreen}
            options={{
              title: 'Детали оборудования',
              headerStyle,
              headerTintColor,
            }}
          />
        </>
      )}

      {/* Сообщения */}
      <Stack.Screen
        name="Messages"
        component={MessagesScreen}
        options={{
          title: '💬 Сообщения',
          headerStyle,
          headerTintColor,
          headerShown: false,
        }}
      />

      {/* Инструкции (Wiki) */}
      <Stack.Screen
        name="Wiki"
        component={WikiScreen}
        options={{
          title: '📚 Wiki',
          headerStyle,
          headerTintColor,
        }}
      />

      {/* Мой ЗИП */}
      <Stack.Screen
        name="MasterZip"
        component={MasterZipScreen}
        options={{
          title: '🎒 Мой ЗИП',
          headerStyle,
          headerTintColor,
        }}
      />

      {/* Настройки сервера */}
      <Stack.Screen
        name="ServerSetup"
        component={ServerSetupScreen as any}
        options={{
          title: '⚙️ Настройки сервера',
          headerStyle,
          headerTintColor,
        }}
      />

      {/* Оплаты (только staff) */}
      {isStaff && (
        <Stack.Screen
          name="Payments"
          component={PaymentsScreen}
          options={{
            title: '💰 Оплаты',
            headerStyle,
            headerTintColor,
          }}
        />
      )}

      {/* Подпись */}
      <Stack.Screen
        name="Signature"
        component={SignatureScreen as any}
        options={{
          title: 'Подпись клиента',
          headerStyle,
          headerTintColor,
        }}
      />
    </Stack.Navigator>

      {/* Модалка «Доброе утро» — открытие смены */}
      <Modal visible={shiftModal === 'start'} transparent animationType="fade" onRequestClose={() => setShiftModal(null)}>
        <View style={styles.modalOverlay}>
          <View style={[styles.modalCard, { backgroundColor: theme.card }]}>
            <ScrollView style={{ maxHeight: 540 }}>
              {morningLoading ? (
                <ActivityIndicator size="large" color="#1677ff" style={{ padding: 24 }} />
              ) : (
                <>
                  <Text style={[styles.modalTitle, { color: theme.text }]}>☀️ {morning?.greeting || 'Доброе утро!'}</Text>
                  <View style={styles.shiftStatsRow}>
                    <View style={styles.shiftStatBox}>
                      <Text style={styles.shiftStatNum}>{morning?.orders_today ?? 0}</Text>
                      <Text style={styles.shiftStatLbl}>заявок{String.fromCharCode(10)}на сегодня</Text>
                    </View>
                    <View style={styles.shiftStatBox}>
                      <Text style={styles.shiftStatNum}>{morning?.scheduled_today ?? 0}</Text>
                      <Text style={styles.shiftStatLbl}>по времени</Text>
                    </View>
                    <View style={styles.shiftStatBox}>
                      <Text style={[styles.shiftStatNum, (morning?.overdue ?? 0) > 0 ? { color: '#ff4d4f' } : null]}>
                        {morning?.overdue ?? 0}
                      </Text>
                      <Text style={styles.shiftStatLbl}>просрочено</Text>
                    </View>
                  </View>

                  {(morning?.orders || []).length > 0 && (
                    <View style={{ marginTop: 10 }}>
                      <Text style={{ fontSize: 12, color: theme.textSecondary, marginBottom: 4 }}>Заявки:</Text>
                      {(morning.orders || []).slice(0, 6).map((o: any) => (
                        <Text key={o.id} style={{ fontSize: 13, color: theme.text, marginBottom: 2 }} numberOfLines={1}>
                          • №{o.number} {o.sla_due_display ? 'до ' + o.sla_due_display + ' ' : ''}{o.address}
                        </Text>
                      ))}
                      {(morning.orders || []).length > 6 && (
                        <Text style={{ fontSize: 12, color: theme.textTertiary }}>…и ещё {(morning.orders || []).length - 6}</Text>
                      )}
                    </View>
                  )}

                  {(morning?.cash_on_hand ?? 0) > 0 && (
                    <Text style={{ fontSize: 13, color: '#cf1322', marginTop: 8 }}>
                      💰 Наличные на руках: {morning.cash_on_hand} ₽ ({morning.cash_count || 0}) — не забыть сдать в кассу
                    </Text>
                  )}

                  {hasVehicle && morning?.pending_odometer && (
                    <View style={{
                      marginTop: 12, padding: 10, borderRadius: 10,
                      backgroundColor: '#fff2e8', borderWidth: 1, borderColor: '#ffbb96',
                    }}>
                      <Text style={{ fontWeight: '700', color: '#ad4e00', fontSize: 13 }}>
                        ⚠️ Прошлая смена ({morning.pending_odometer.date_display}) без конечного пробега
                      </Text>
                      <Text style={{ fontSize: 12, color: '#ad4e00', marginTop: 2 }}>
                        Вчера начало было {Number(morning.pending_odometer.odometer_start).toLocaleString('ru-RU')} км.
                        Введите показание одометра на конец той смены — без этого новую смену открыть нельзя.
                      </Text>
                      <TextInput
                        style={[styles.modalInput, {
                          borderColor: theme.border, color: theme.text,
                          backgroundColor: theme.inputBg, marginTop: 8,
                        }]}
                        value={prevOdo}
                        onChangeText={setPrevOdo}
                        keyboardType="numeric"
                        placeholder={`Больше ${Math.round(Number(morning.pending_odometer.odometer_start || 0))}`}
                        placeholderTextColor={theme.textTertiary}
                      />
                    </View>
                  )}

                  {hasVehicle ? (
                    <>
                      <Text style={styles.modalLabel}>Пробег по одометру на старте (км)</Text>
                      <TextInput
                        style={[styles.modalInput, { borderColor: theme.border, color: theme.text, backgroundColor: theme.inputBg }]}
                        value={shiftOdo}
                        onChangeText={setShiftOdo}
                        keyboardType="numeric"
                        placeholder="Например: 123456"
                        placeholderTextColor={theme.textTertiary}
                      />
                      <Text style={{ fontSize: 11, color: theme.textTertiary, marginTop: 4 }}>
                        Введите показания одометра сейчас, чтобы в конце смены посчитать пробег.
                      </Text>
                    </>
                  ) : (
                    <Text style={{ fontSize: 12, color: theme.textTertiary, marginTop: 8 }}>
                      🚫 У вас не указан автомобиль — одометр вводить не нужно, смену можно открывать сразу.
                    </Text>
                  )}

                  <View style={{ flexDirection: 'row', gap: 10, marginTop: 14 }}>
                    <TouchableOpacity
                      style={[styles.modalBtn, { backgroundColor: '#8c8c8c' }]}
                      onPress={() => setShiftModal(null)}
                    >
                      <Text style={styles.modalBtnText}>Отмена</Text>
                    </TouchableOpacity>
                    <TouchableOpacity
                      style={[
                        styles.modalBtn,
                        {
                          backgroundColor: (morning?.pending_odometer && !prevOdo.trim()) ? '#a0d911' : '#52c41a',
                          flex: 1,
                        },
                      ]}
                      onPress={submitStartShift}
                      disabled={shiftSaving}
                    >
                      <Text style={styles.modalBtnText}>{shiftSaving ? 'Открываем…' : '▶ Открыть смену'}</Text>
                    </TouchableOpacity>
                  </View>
                </>
              )}
            </ScrollView>
          </View>
        </View>
      </Modal>

      {/* Модалка закрытия смены — конечный пробег */}
      <Modal visible={shiftModal === 'end'} transparent animationType="fade" onRequestClose={() => setShiftModal(null)}>
        <View style={styles.modalOverlay}>
          <View style={[styles.modalCard, { backgroundColor: theme.card }]}>
            <Text style={[styles.modalTitle, { color: theme.text }]}>🌇 Закрытие смены</Text>
            <Text style={{ fontSize: 13, color: theme.textSecondary, marginBottom: 10 }}>
              {hasVehicle
                ? 'Введите показания одометра сейчас — посчитаем пробег за смену и покажем итоги.'
                : 'У вас не указан автомобиль — одометр не нужен. Нажмите «Закрыть смену».'}
            </Text>
            {hasVehicle ? (
              <>
                <Text style={styles.modalLabel}>Пробег по одометру на финише (км)</Text>
                <TextInput
                  style={[styles.modalInput, { borderColor: theme.border, color: theme.text, backgroundColor: theme.inputBg }]}
                  value={shiftOdo}
                  onChangeText={setShiftOdo}
                  keyboardType="numeric"
                  placeholder="Например: 123520"
                  placeholderTextColor={theme.textTertiary}
                />
              </>
            ) : null}
            <View style={{ flexDirection: 'row', gap: 10, marginTop: 14 }}>
              <TouchableOpacity
                style={[styles.modalBtn, { backgroundColor: '#8c8c8c' }]}
                onPress={() => setShiftModal(null)}
              >
                <Text style={styles.modalBtnText}>Отмена</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.modalBtn, { backgroundColor: '#fa8c16', flex: 1 }]}
                onPress={submitEndShift}
                disabled={shiftSaving}
              >
                <Text style={styles.modalBtnText}>{shiftSaving ? 'Закрываем…' : '⏹ Закрыть смену'}</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>

      {/* Модалка итогов смены */}
      <Modal visible={shiftModal === 'result'} transparent animationType="fade" onRequestClose={() => setShiftModal(null)}>
        <View style={styles.modalOverlay}>
          <View style={[styles.modalCard, { backgroundColor: theme.card }]}>
            <ScrollView style={{ maxHeight: 540 }}>
              <Text style={[styles.modalTitle, { color: theme.text }]}>✅ Смена закрыта</Text>
              <Text style={{ fontSize: 15, color: '#52c41a', fontWeight: '600', textAlign: 'center', marginBottom: 12 }}>
                {shiftResult?.summary?.thanks || 'Спасибо за работу!'}
              </Text>

              <View style={styles.shiftStatsRow}>
                <View style={styles.shiftStatBox}>
                  <Text style={[styles.shiftStatNum, { color: '#52c41a' }]}>{shiftResult?.summary?.orders_completed ?? 0}</Text>
                  <Text style={styles.shiftStatLbl}>выполнено</Text>
                </View>
                <View style={styles.shiftStatBox}>
                  <Text style={[styles.shiftStatNum, { color: '#fa8c16' }]}>{shiftResult?.summary?.orders_postponed ?? 0}</Text>
                  <Text style={styles.shiftStatLbl}>перенесено</Text>
                </View>
                <View style={styles.shiftStatBox}>
                  <Text style={[styles.shiftStatNum, { color: '#ff4d4f' }]}>{shiftResult?.summary?.orders_not_done ?? 0}</Text>
                  <Text style={styles.shiftStatLbl}>осталось</Text>
                </View>
              </View>

              <View style={{ marginTop: 12 }}>
                <Text style={styles.modalRow}>🕒 Смена: {shiftResult?.hours_worked ?? 0} ч</Text>
                {hasVehicle ? (
                  <Text style={styles.modalRow}>
                    🚗 Пробег по одометру: {shiftResult?.summary?.odometer_km ?? 0} км
                    {shiftResult?.odometer_start != null && shiftResult?.odometer_end != null
                      ? ` (${shiftResult.odometer_start} → ${shiftResult.odometer_end})`
                      : ''}
                  </Text>
                ) : null}
                <Text style={styles.modalRow}>
                  📡 Пробег по GPS: {shiftResult?.summary?.gps_km ?? 0} км
                  {shiftResult?.summary?.has_tracker ? ' (по маяку)' : ' (по приложению)'}
                </Text>
                {shiftResult?.summary?.rating && (
                  <Text style={styles.modalRow}>
                    🏆 Рейтинг среди мастеров: {shiftResult.summary.rating.place} место из {shiftResult.summary.rating.total}
                    {shiftResult.summary.rating.closed_orders != null
                      ? ` (закрыто ${shiftResult.summary.rating.closed_orders} заявок за месяц)`
                      : ''}
                  </Text>
                )}
              </View>

              <TouchableOpacity
                style={[styles.modalBtn, { backgroundColor: theme.primary, marginTop: 16 }]}
                onPress={() => setShiftModal(null)}
              >
                <Text style={styles.modalBtnText}>Понятно</Text>
              </TouchableOpacity>
            </ScrollView>
          </View>
        </View>
      </Modal>
    </>
  );
}

function Root() {
  const { isAuthenticated, isLoading } = useAuth();
  const { theme, isDark } = useTheme();
  const [updateInfo, setUpdateInfo] = React.useState<any>(null);
  const [updateChecking, setUpdateChecking] = React.useState(false);
  const checkedRef = React.useRef(false);

  // Проверка обновлений при старте (один раз после авторизации)
  React.useEffect(() => {
    if (!isAuthenticated || isLoading || checkedRef.current) return;

    checkedRef.current = true;
    setUpdateChecking(true);
    autoCheckUpdates((update) => {
      setUpdateInfo(update);
      setUpdateChecking(false);

      if (update.isRequired) {
        Alert.alert(
          'Обязательное обновление',
          `Доступна новая версия ${update.latestVersion}. Для продолжения работы необходимо обновиться.\n\nЧто нового:\n${update.changelog || '—'}`,
          [
            {
              text: 'Обновить сейчас',
              onPress: () => {
                if (update.downloadUrl) {
                  downloadAndInstall(update.downloadUrl);
                }
              },
            },
          ],
          { cancelable: false },
        );
      } else if (update.hasUpdate) {
        Alert.alert(
          'Доступно обновление',
          `Новая версия: ${update.latestVersion}\n\nЧто нового:\n${update.changelog || '—'}`,
          [
            { text: 'Позже', style: 'cancel' },
            {
              text: 'Обновить',
              onPress: () => {
                if (update.downloadUrl) {
                  downloadAndInstall(update.downloadUrl);
                }
              },
            },
          ],
        );
      }
    });
  }, [isAuthenticated, isLoading]);

  // Кастомная тема для навигации (тёмный фон для тем)
  const navTheme = {
    ...(isDark ? DarkTheme : DefaultTheme),
    colors: {
      ...(isDark ? DarkTheme : DefaultTheme).colors,
      background: theme.background,
      card: theme.card,
      text: theme.text,
      primary: theme.primary,
    },
  };

  if (isLoading) {
    return (
      <View style={[styles.splash, { backgroundColor: theme.background }]}>
        <ActivityIndicator size="large" color={theme.primary} />
        <Text style={[styles.splashText, { color: theme.primary }]}>CRM Система</Text>
      </View>
    );
  }

  return (
    <NavigationContainer ref={navigationRef} theme={navTheme}>
      {isAuthenticated ? <AppStack /> : <AuthStack />}
    </NavigationContainer>
  );
}

export default function App() {
  return (
    <ServerProvider>
      <ThemeProvider>
        <OfflineProvider>
          <AuthProvider>
            <NotificationsProvider>
              <Root />
            </NotificationsProvider>
          </AuthProvider>
        </OfflineProvider>
      </ThemeProvider>
    </ServerProvider>
  );
}

const styles = StyleSheet.create({
  splash: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  splashText: { marginTop: 12, fontSize: 18, fontWeight: '600' },
  themeBtn: { marginRight: 8, paddingHorizontal: 4 },
  logoutBtn: { marginRight: 8 },
  logoutText: { color: '#fff', fontSize: 13, fontWeight: '500' },
  shiftBtn: { marginRight: 10, paddingVertical: 4, paddingHorizontal: 10, borderRadius: 12 },
  shiftBtnText: { color: '#fff', fontSize: 13, fontWeight: '600' },
  // Модалки смены
  modalOverlay: { flex: 1, backgroundColor: 'rgba(0,0,0,0.55)', justifyContent: 'center', padding: 16 },
  modalCard: { borderRadius: 14, padding: 16 },
  modalTitle: { fontSize: 18, fontWeight: '700', textAlign: 'center', marginBottom: 12 },
  modalLabel: { fontSize: 13, fontWeight: '600', marginTop: 12, marginBottom: 4, color: '#555' },
  modalInput: { borderWidth: 1, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontSize: 16 },
  modalBtn: { paddingVertical: 12, paddingHorizontal: 16, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  modalBtnText: { color: '#fff', fontSize: 15, fontWeight: '700' },
  modalRow: { fontSize: 14, marginBottom: 4 },
  shiftStatsRow: { flexDirection: 'row', justifyContent: 'space-between', gap: 8 },
  shiftStatBox: { flex: 1, alignItems: 'center', paddingVertical: 8 },
  shiftStatNum: { fontSize: 22, fontWeight: '700', color: '#333' },
  shiftStatLbl: { fontSize: 11, color: '#888', textAlign: 'center' },
});