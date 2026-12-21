import React, { useState, useEffect, useRef } from 'react';
import {
  View, Text, ScrollView, TouchableOpacity, StyleSheet,
  ActivityIndicator, Alert, Linking, Image, Modal, TextInput,
  KeyboardAvoidingView, Platform,
} from 'react-native';
import * as ImagePicker from 'expo-image-picker';
import * as Location from 'expo-location';
import api from '../services/api';
import { requestOpenShift } from '../services/shiftEvents';
import { useTheme } from '../contexts/ThemeContext';
import { useOffline, cacheSingleOrder, getCachedOrders } from '../contexts/OfflineContext';
import { useAuth } from '../contexts/AuthContext';
import type { Order } from '../types';

interface Props {
  route: { params: { id: number } };
  navigation: any;
}

const statusLabels: Record<string, string> = {
  new: 'Новая', assigned: 'Назначена', accepted: 'Принята',
  in_progress: 'В работе', paused: 'На паузе', need_help: 'Требуется помощь',
  completed: 'Выполнена', confirmed: 'Подтверждена', cancelled: 'Отменена',
};

const statusColors: Record<string, string> = {
  new: '#1677ff', assigned: '#722ed1', accepted: '#13c2c2',
  in_progress: '#fa8c16', paused: '#faad14', need_help: '#f5222d',
  completed: '#52c41a', confirmed: '#52c41a', cancelled: '#d9d9d9',
};

/** «1 заявка», «2 заявки», «5 заявок» */
const pluralOrders = (n: number): string => {
  const m10 = n % 10;
  const m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return 'заявка';
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return 'заявки';
  return 'заявок';
};

const OrderDetailScreen: React.FC<Props> = ({ route, navigation }) => {
  const { id } = route.params;
  const { theme, isDark } = useTheme();
  const { isOnline, addPendingAction } = useOffline();
  const { user } = useAuth();
  // Отменять заявки могут диспетчер, инженерная служба и руководство.
  // Мастер/монтажник — НЕТ (только через диспетчера).
  const userRole = String((user as any)?.profile?.role || (user as any)?.role || '');
  const canCancelOrder = !['master', 'installer'].includes(userRole);
  const [order, setOrder] = useState<Order | null>(null);
  const [loading, setLoading] = useState(true);
  // Другие заявки по этому же дому
  const [sameAddress, setSameAddress] = useState<{ count: number; orders: any[] } | null>(null);
  const [sameAddressModal, setSameAddressModal] = useState(false);
  const [updating, setUpdating] = useState(false);
  const statusSavingRef = useRef(false);
  const [media, setMedia] = useState<any[]>([]);
  const [issueOrders, setIssueOrders] = useState<any[]>([]);
  const [usedMaterials, setUsedMaterials] = useState<any[]>([]);
  const [inventoryDebts, setInventoryDebts] = useState<any[]>([]);
  const [comments, setComments] = useState<any[]>([]);
  const [commentInput, setCommentInput] = useState('');
  const [sendingComment, setSendingComment] = useState(false);

  // Состояние для модального окна комментария
  const [commentModal, setCommentModal] = useState(false);
  const [commentText, setCommentText] = useState('');
  const [pendingStatus, setPendingStatus] = useState('');
  // Просроченная заявка: причина просрочки обязательна
  const [requireLateReason, setRequireLateReason] = useState(false);
  const [lateReasonText, setLateReasonText] = useState('');

  // Оплата при закрытии платной заявки
  const [payModal, setPayModal] = useState(false);
  const [payAmount, setPayAmount] = useState('');
  const [payMethod, setPayMethod] = useState('cash');
  const [payBusy, setPayBusy] = useState(false);
  const [pendingComplete, setPendingComplete] = useState<{ notes: string; lateReason: string } | null>(null);

  // Состояние для модалки «Отчитаться об использовании материалов»
  const [usageModal, setUsageModal] = useState<any>(null); // io
  const [usageItems, setUsageItems] = useState<Record<number, { used: number; returned: number; returnType: string; oldReturned: boolean; serials: string }>>({});

  // Состояние для модалки «Добавить материал из ЗИП»
  const [zipModal, setZipModal] = useState(false);
  const [zipItems, setZipItems] = useState<any[]>([]);
  const [zipLoading, setZipLoading] = useState(false);
  const [zipQty, setZipQty] = useState<Record<number, number>>({});
  const [zipPaymentType, setZipPaymentType] = useState<'warranty' | 'paid'>('warranty');

  // Состояние для модалки ввода серийника при сдаче старого оборудования
  const [serialModal, setSerialModal] = useState<{ debtId: number; desc: string; oldSerial: string } | null>(null);
  const [serialInput, setSerialInput] = useState('');
  const [zipPrice, setZipPrice] = useState('');

  // Перенос заявки на другую дату
  const [postponeModal, setPostponeModal] = useState(false);
  const [postponeDate, setPostponeDate] = useState('');
  const [postponeTime, setPostponeTime] = useState('10:00');
  const [postponeReason, setPostponeReason] = useState('');
  const [postponing, setPostponing] = useState(false);

  useEffect(() => {
    fetchOrder();
    fetchMedia();
    fetchIssueOrders();
    fetchComments();
    fetchSameAddress();
  }, [id]);

  const fetchOrder = async () => {
    try {
      const res = await api.get(`/orders/${id}/`);
      setOrder(res.data);
      setUsedMaterials(res.data.used_materials || []);
      setInventoryDebts(res.data.inventory_debts || []);
      // Кешируем заявку для офлайн-режима
      await cacheSingleOrder(res.data);
    } catch (e) {
      // При ошибке сети — пробуем загрузить из кеша
      const cached = await getCachedOrders();
      const cachedOrder = cached.find((o: any) => o.id === id);
      if (cachedOrder) {
        setOrder(cachedOrder);
        console.log('[Offline] Order loaded from cache:', id);
      } else {
        Alert.alert('Ошибка', 'Нет сети и заявка не найдена в кеше');
        navigation.goBack();
      }
    } finally {
      setLoading(false);
    }
  };

  const fetchSameAddress = async () => {
    try {
      const res = await api.get(`/orders/${id}/same_address/`);
      setSameAddress(res.data || null);
    } catch (e) {
      setSameAddress(null);
    }
  };

  const fetchMedia = async () => {
    try {
      const res = await api.get(`/order-media/?order=${id}`);
      setMedia(res.data.results || res.data);
    } catch (e) {}
  };

  const fetchIssueOrders = async () => {
    try {
      const res = await api.get(`/issue-orders/?order=${id}`);
      setIssueOrders(res.data.results || res.data || []);
    } catch (e) {}
  };

  const fetchComments = async () => {
    try {
      const res = await api.get(`/orders/${id}/comments/`);
      setComments(res.data || []);
    } catch (e) {}
  };

  const sendComment = async () => {
    if (!commentInput.trim()) return;
    setSendingComment(true);
    try {
      await api.post(`/orders/${id}/comments/`, { text: commentInput.trim() });
      setCommentInput('');
      fetchComments();
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось отправить');
    } finally {
      setSendingComment(false);
    }
  };

  const receiveMaterials = async (issueOrderId: number) => {
    Alert.alert(
      'Подтверждение',
      'Вы подтверждаете получение материалов?',
      [
        { text: 'Отмена', style: 'cancel' },
        {
          text: '✅ Подтверждаю',
          onPress: async () => {
            try {
              await api.post(`/issue-orders/${issueOrderId}/receive/`);
              Alert.alert('Готово', 'Материалы получены');
              fetchIssueOrders();
            } catch (e: any) {
              Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось');
            }
          },
        },
      ],
    );
  };

  const openUsageModal = (io: any) => {
    const init: Record<number, any> = {};
    io.items.forEach((item: any) => {
      init[item.inventory_item_id] = {
        used: item.quantity_used || 0,
        returned: item.quantity_returned || 0,
        returnType: item.return_type || 'working',
        oldReturned: item.old_item_returned || false,
        serials: '',
      };
    });
    setUsageItems(init);
    setUsageModal(io);
  };

  const submitUsage = async () => {
    if (!usageModal) return;
    setUpdating(true);
    try {
      const items = Object.entries(usageItems).map(([itemId, v]) => ({
        item_id: parseInt(itemId),
        quantity_used: v.used,
        quantity_returned: v.returned,
        return_type: v.returnType,
        old_item_returned: v.oldReturned,
        returned_serials: (v.serials || '').split(/[,\n;]/).map((s: string) => s.trim()).filter(Boolean),
      }));
      await api.post(`/issue-orders/${usageModal.id}/report_usage/`, { items });
      Alert.alert('Готово', 'Отчёт об использовании отправлен');
      setUsageModal(null);
      fetchIssueOrders();
      fetchOrder();
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось');
    } finally {
      setUpdating(false);
    }
  };

  const openZipModal = async () => {
    setZipModal(true);
    setZipLoading(true);
    setZipQty({});
    setZipPaymentType('warranty');
    setZipPrice('');
    try {
      const masterId = order?.master?.id;
      if (!masterId) {
        Alert.alert('Нет мастера', 'У заявки нет исполнителя');
        setZipModal(false);
        return;
      }
      const res = await api.get(`/masters/${masterId}/inventory/`);
      setZipItems(res.data.items || []);
    } catch (e) {
      setZipItems([]);
    } finally {
      setZipLoading(false);
    }
  };

  const addMaterialFromZip = async (invItemId: number, name: string) => {
    const qty = zipQty[invItemId] || 1;
    setUpdating(true);
    try {
      const body: any = {
        inventory_item_id: invItemId,
        quantity: qty,
        source: 'master_zip',
        payment_type: zipPaymentType,
      };
      if (zipPaymentType === 'paid' && zipPrice) {
        body.price = zipPrice;
      }
      await api.post(`/orders/${id}/add_material/`, body);
      const typeLabel = zipPaymentType === 'warranty' ? 'по гарантии' : `за ${zipPrice || '...'} ₽`;
      Alert.alert('Готово', `Материал «${name}» добавлен в заявку (${qty} шт, ${typeLabel})`);
      setZipModal(false);
      fetchOrder();
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось добавить');
    } finally {
      setUpdating(false);
    }
  };

  const submitReturn = (debt: any) => {
    setSerialModal({ debtId: debt.id, desc: debt.description, oldSerial: debt.serial_number || '' });
    setSerialInput(debt.serial_number || '');
  };

  const confirmReturnSerial = async () => {
    if (!serialModal) return;
    try {
      await api.post(`/orders/${id}/return_item/`, {
        debt_id: serialModal.debtId,
        serial_number: serialInput.trim(),
      });
      Alert.alert('Готово', 'Оборудование сдано на склад. Ожидает приёмки кладовщиком.');
      setSerialModal(null);
      setSerialInput('');
      fetchOrder();
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось');
    }
  };

  const takePhoto = async () => {
    const { status } = await ImagePicker.requestCameraPermissionsAsync();
    if (status !== 'granted') { Alert.alert('Нет доступа к камере'); return; }
    const result = await ImagePicker.launchCameraAsync({ mediaTypes: ['images'], quality: 0.8 });
    if (!result.canceled) await uploadMedia(result.assets[0].uri, 'image');
  };

  const takeVideo = async () => {
    const result = await ImagePicker.launchCameraAsync({ mediaTypes: ['videos'], quality: 0.8 });
    if (!result.canceled) await uploadMedia(result.assets[0].uri, 'video');
  };

  const uploadMedia = async (uri: string, fileType: string) => {
    const formData = new FormData();
    const ext = uri.split('.').pop() || 'jpg';
    const mime = fileType === 'video' ? 'video/mp4' : 'image/jpeg';
    const name = fileType === 'act' ? `act.${ext}` : `media.${ext}`;
    formData.append('file', { uri, name, type: mime } as any);
    formData.append('order_id', String(id));
    formData.append('file_type', fileType);
    try {
      await api.post('/order-media/upload/', formData, { headers: { 'Content-Type': 'multipart/form-data' } });
      Alert.alert('Готово',
        fileType === 'act' ? 'Фото акта загружено'
          : fileType === 'image' ? 'Фото загружено' : 'Видео загружено');
      fetchMedia();
      fetchOrder();
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось загрузить');
    }
  };

  // Фото подписанного акта выполненных работ
  const uploadAct = async (fromCamera: boolean) => {
    try {
      if (fromCamera) {
        const { status } = await ImagePicker.requestCameraPermissionsAsync();
        if (status !== 'granted') { Alert.alert('Нет доступа к камере'); return; }
        const result = await ImagePicker.launchCameraAsync({ mediaTypes: ['images'], quality: 0.8 });
        if (!result.canceled) await uploadMedia(result.assets[0].uri, 'act');
      } else {
        const result = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 0.8 });
        if (!result.canceled) await uploadMedia(result.assets[0].uri, 'act');
      }
    } catch (e) {
      Alert.alert('Ошибка', 'Не удалось открыть камеру/галерею');
    }
  };

  const callClient = () => {
    const phone = order?.client_info?.phone || order?.client?.phone;
    if (phone) Linking.openURL(`tel:${phone}`);
    else Alert.alert('Нет номера');
  };

  const changeStatus = async (status: string, notes = '') => {
    // Нужен акт выполненных работ — без фото акта закрыть нельзя
    if (status === 'completed' && order?.act_required && !order?.has_act) {
      Alert.alert(
        '📄 Нужен акт выполненных работ',
        'Сначала загрузите фото подписанного акта — без него заявку закрыть нельзя.',
        [
          { text: 'Позже', style: 'cancel' },
          { text: '📷 Снять акт', onPress: () => uploadAct(true) },
          { text: '🖼 Из галереи', onPress: () => uploadAct(false) },
        ],
      );
      return;
    }
    // Просроченную заявку нельзя закрыть без причины просрочки (регламент)
    if (status === 'completed' && order?.sla_state === 'overdue') {
      setPendingStatus(status);
      setCommentText(notes || '');
      setLateReasonText('');
      setRequireLateReason(true);
      setCommentModal(true);
      return;
    }
    // Для завершения и паузы комментарий обязателен (требование бэкенда)
    if ((status === 'completed' || status === 'paused') && (!notes || !notes.trim())) {
      setPendingStatus(status);
      setCommentText('');
      setRequireLateReason(false);
      setCommentModal(true);
      return;
    }

    await doChangeStatus(status, notes.trim());
  };

  const doChangeStatus = async (status: string, notes: string, lateReason = '', skipPayment = false) => {
    if (!order) return;
    if (statusSavingRef.current) return; // не запускаем параллельные смены статуса

    // Платная заявка: при закрытии нужно отметить, как клиент заплатил
    if (
      status === 'completed' && !skipPayment &&
      order.cost != null && Number(order.cost) > 0 && !order.is_paid
    ) {
      setPendingComplete({ notes, lateReason });
      setPayAmount(String(order.cost));
      setPayMethod(order.payment_type === 'cashless' ? 'card' : 'cash');
      setCommentModal(false);
      setPayModal(true);
      return;
    }

    const prevStatus = order.status;
    statusSavingRef.current = true;
    setCommentModal(false);
    setUpdating(true);

    // 1. Сразу показываем новый статус (оптимистичное обновление):
    //    мастер видит результат мгновенно, запрос уходит в фоне.
    setOrder(prev => prev ? { ...prev, status } : prev);

    try {
      // 2. GPS не должен задерживать смену статуса:
      //    берём последнюю известную позицию, иначе ждём не дольше 2 секунд
      let gps: any = {};
      try {
        const { status: perm } = await Location.getForegroundPermissionsAsync();
        if (perm === 'granted') {
          let pos: any = await Location.getLastKnownPositionAsync({ maxAge: 10 * 60 * 1000 });
          if (!pos) {
            pos = await Promise.race([
              Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced }),
              new Promise(resolve => setTimeout(() => resolve(null), 2000)),
            ]);
          }
          if (pos?.coords) {
            gps = { master_lat: pos.coords.latitude, master_lon: pos.coords.longitude };
          }
        } else {
          // Разрешение не выдано — просим в фоне, но ответ не ждём
          Location.requestForegroundPermissionsAsync().catch(() => {});
        }
      } catch (e) {}

      if (!isOnline) {
        await addPendingAction({
          method: 'PATCH',
          url: `/orders/${id}/`,
          body: { status, notes, late_reason: lateReason || undefined, ...gps },
          description: `Смена статуса на "${statusLabels[status]}" для заявки ${order?.number}`,
        });
        Alert.alert('Сохранено офлайн', 'Изменение будет отправлено при восстановлении связи');
        return;
      }

      const payload: any = { status, ...gps };
      if (notes) payload.notes = notes;
      if (lateReason) payload.late_reason = lateReason;

      try {
        const res = await api.patch(`/orders/${id}/`, payload, { timeout: 30000 });
        setOrder(res.data);
      } catch (err: any) {
        // Сервер мог применить изменение, но ответ не дошёл — перечитываем
        let serverStatus: string | undefined;
        try {
          const fresh = await api.get(`/orders/${id}/`);
          serverStatus = fresh.data?.status;
          setOrder(fresh.data);
        } catch (e) {}
        if (serverStatus === status) return; // всё сохранилось
        // Откатываем оптимистичное изменение
        setOrder(prev => prev ? { ...prev, status: prevStatus } : prev);
        throw err;
      }
    } catch (error: any) {
      const data = error?.response?.data;
      // Сервер требует причину просрочки — открываем окно с полем причины
      if (data?.require_late_reason) {
        setPendingStatus('completed');
        setCommentText(notes);
        setLateReasonText('');
        setRequireLateReason(true);
        setCommentModal(true);
        Alert.alert('⚠️ Заявка просрочена', data.error || 'Укажите причину просрочки');
        return;
      }
      // Сервер требует открыть смену — предлагаем открыть
      if (data?.shift_required) {
        Alert.alert(
          '⛔ Смена не открыта',
          data.error || 'Откройте смену, чтобы приступить к заявке.',
          [
            { text: 'Понятно', style: 'cancel' },
            { text: '▶ Открыть смену', onPress: () => requestOpenShift() },
          ],
        );
        return;
      }
      const errMsg = data?.error || 'Не удалось изменить статус';
      Alert.alert('Ошибка', errMsg);
    } finally {
      statusSavingRef.current = false;
      setUpdating(false);
    }
  };

  const submitPaymentAndComplete = async () => {
    if (!order) return;
    const amt = parseFloat(payAmount.replace(',', '.'));
    if (!amt || amt <= 0) {
      Alert.alert('Ошибка', 'Введите корректную сумму оплаты');
      return;
    }
    setPayBusy(true);
    try {
      await api.post('/payments/', {
        order: order.id,
        amount: amt,
        payment_method: payMethod,
      });
    } catch (e: any) {
      Alert.alert('Ошибка', e?.response?.data?.error || 'Не удалось сохранить оплату');
      setPayBusy(false);
      return;
    }
    setPayBusy(false);
    setPayModal(false);
    // Отмечаем, что оплата зафиксирована, чтобы не запрашивать её повторно
    setOrder(prev => prev ? { ...prev, is_paid: true } : prev);
    const p = pendingComplete;
    setPendingComplete(null);
    if (p) {
      await doChangeStatus('completed', p.notes, p.lateReason, true);
    }
  };

  const pad2 = (n: number) => String(n).padStart(2, '0');
  const fmtDate = (d: Date) => `${pad2(d.getDate())}.${pad2(d.getMonth() + 1)}.${d.getFullYear()}`;

  const openPostponeModal = () => {
    const base = order?.scheduled_at ? new Date(order.scheduled_at) : new Date();
    // если плановая дата уже прошла — предлагаем завтра
    const target = base.getTime() > Date.now() ? base : new Date(Date.now() + 24 * 60 * 60 * 1000);
    setPostponeDate(fmtDate(target));
    setPostponeTime(`${pad2(target.getHours())}:${pad2(target.getMinutes())}`);
    setPostponeReason('');
    setPostponeModal(true);
  };

  const setPostponePreset = (daysAhead: number) => {
    const d = new Date();
    d.setDate(d.getDate() + daysAhead);
    setPostponeDate(fmtDate(d));
  };

  const handlePostpone = async () => {
    if (!order) return;
    const dm = postponeDate.trim().match(/^(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})$/);
    if (!dm) {
      Alert.alert('Проверьте дату', 'Формат: ДД.ММ.ГГГГ');
      return;
    }
    const tm = postponeTime.trim().match(/^(\d{1,2}):(\d{2})$/);
    if (!tm) {
      Alert.alert('Проверьте время', 'Формат: ЧЧ:ММ');
      return;
    }
    const reason = postponeReason.trim();
    if (!reason) {
      Alert.alert('Нужна причина', 'Без причины перенести заявку нельзя');
      return;
    }
    const dt = new Date(
      Number(dm[3]), Number(dm[2]) - 1, Number(dm[1]),
      Number(tm[1]), Number(tm[2]), 0, 0,
    );
    if (isNaN(dt.getTime())) {
      Alert.alert('Неверная дата', 'Проверьте дату и время');
      return;
    }
    if (dt.getTime() < Date.now() - 60000) {
      Alert.alert('Дата в прошлом', 'Выберите будущую дату и время');
      return;
    }
    const localIso = `${dt.getFullYear()}-${pad2(dt.getMonth() + 1)}-${pad2(dt.getDate())}T${pad2(dt.getHours())}:${pad2(dt.getMinutes())}:00`;

    setPostponing(true);
    try {
      if (!isOnline) {
        await addPendingAction({
          method: 'POST',
          url: `/orders/${id}/postpone/`,
          body: { scheduled_at: localIso, reason },
          description: `Перенос заявки ${order.number} на ${postponeDate} ${postponeTime}`,
        });
        setOrder(prev => prev ? { ...prev, scheduled_at: localIso, postpone_reason: reason } : prev);
        setPostponeModal(false);
        Alert.alert('Сохранено офлайн', 'Перенос отправится при восстановлении связи');
        return;
      }
      const res = await api.post(`/orders/${id}/postpone/`, { scheduled_at: localIso, reason });
      setOrder(res.data);
      setPostponeModal(false);
      Alert.alert('Готово', `Заявка перенесена на ${postponeDate} ${postponeTime}`);
    } catch (error: any) {
      Alert.alert('Ошибка', error?.response?.data?.error || 'Не удалось перенести заявку');
    } finally {
      setPostponing(false);
    }
  };

  /**
   * Построить маршрут до адреса заявки.
   * Приоритет: точные координаты (DaData) → текстовый адрес → 2GIS → браузер.
   */
  const openRoute = async () => {
    const o: any = order;
    if (!o) return;
    // Чистый адрес без квартиры/подъезда — они мешают геокодеру навигатора
    const rawAddr = o.address || [
      o.city,
      o.street_name,
      o.house_number ? `д. ${o.house_number}` : '',
      o.building_number ? `к${o.building_number}` : '',
    ].filter(Boolean).join(', ');
    const cleanAddr = rawAddr
      .replace(/,?\s*кв\.?\s*[\w\-/]+/gi, '')
      .replace(/,?\s*(квартира|офис)\s*[\w\-/]+/gi, '')
      .replace(/,?\s*подъезд\s*[\w\-/]+/gi, '')
      .replace(/\s{2,}/g, ' ')
      .replace(/\s*,\s*$/, '')
      .trim();

    if (!cleanAddr && !o.latitude) {
      Alert.alert('Нет адреса', 'В заявке не заполнен адрес — маршрут построить нельзя');
      return;
    }

    let lat = o.latitude as number | null | undefined;
    let lon = o.longitude as number | null | undefined;

    // Координаты не определены — просим сервер геокодировать адрес (DaData)
    if (lat == null || lon == null) {
      try {
        const res = await api.post(`/orders/${id}/geocode/`);
        if (res.data?.success) {
          lat = res.data.latitude;
          lon = res.data.longitude;
          setOrder((prev: any) => prev ? { ...prev, latitude: lat, longitude: lon } : prev);
        }
      } catch (e) {
        // не критично — попробуем текстовый адрес
      }
    }

    const encoded = encodeURIComponent(cleanAddr);
    const hasCoords = lat != null && lon != null;

    // Яндекс.Навигатор: по координатам — точное место; иначе поиск по адресу
    const naviCoords = hasCoords
      ? `yandexnavi://build_route_on_map?lat_to=${lat}&lon_to=${lon}`
      : '';
    const naviText = `yandexnavi://build_route_on_map?text_to=${encoded}`;
    const dgis = `dgis://2gis.ru/routeSearch/to/${encoded}/go`;
    const yandexWeb = hasCoords
      ? `https://yandex.ru/maps/?rtext=~${lat},${lon}&rtt=auto`
      : `https://yandex.ru/maps/?rtext=~${encoded}&rtt=auto`;

    const openFirstAvailable = async (urls: string[]) => {
      for (const url of urls) {
        try {
          const ok = await Linking.canOpenURL(url);
          if (ok) {
            await Linking.openURL(url);
            return true;
          }
        } catch (e) { /* пробуем следующий */ }
      }
      return false;
    };

    const candidates = [
      ...(naviCoords ? [naviCoords] : []),
      naviText,
      dgis,
    ];
    const opened = await openFirstAvailable(candidates);
    if (!opened) {
      try {
        await Linking.openURL(yandexWeb);
      } catch (e) {
        Alert.alert('Не удалось открыть карты', cleanAddr);
      }
    }
  };

  if (loading) return <View style={[styles.centered, { backgroundColor: theme.background }]}><ActivityIndicator size="large" color={theme.primary} /></View>;
  if (!order) return null;

  const s = order.status;
  // Сотрудник добавлен помощником, а не назначен исполнителем
  const isHelper = (order.helpers || []).some(h => h.id === user?.id) &&
    order.master?.id !== user?.master_profile?.id;
  const canAct = !['completed', 'confirmed', 'cancelled'].includes(s);

  return (
    <KeyboardAvoidingView
      style={{ flex: 1 }}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
      keyboardVerticalOffset={Platform.OS === 'ios' ? 90 : 0}
    >
    <ScrollView
      style={[styles.container, { backgroundColor: theme.background }]}
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ paddingBottom: 40 }}
    >
      {!isOnline && (
        <View style={styles.offlineBanner}>
          <Text style={styles.offlineBannerText}>📴 Офлайн-режим — изменения сохранятся локально</Text>
        </View>
      )}
      <View style={styles.statusRow}>
        <View style={[styles.statusBadge, { backgroundColor: statusColors[order.status] }]}>
          <Text style={styles.statusText}>{statusLabels[order.status]}</Text>
        </View>
        {isHelper && (
          <View style={styles.helperHeaderChip}>
            <Text style={styles.helperHeaderText}>👥 ПОМОЩНИК</Text>
          </View>
        )}
      {order.master_info?.full_name ? (
        <Text style={{ color: theme.textSecondary, fontSize: 13, marginBottom: 2 }}>
          👨‍🔧 Исполнитель: {order.master_info.full_name}
        </Text>
      ) : null}
      {isHelper && (
        <Text style={[styles.desc, { backgroundColor: '#fff7e6', borderLeftWidth: 3, borderLeftColor: '#fa8c16', marginTop: 8 }]}>
          👥 Вы назначены помощником по этой заявке
          {order.master_info?.full_name ? ` · исполнитель: ${order.master_info.full_name}` : ''}
        </Text>
      )}
        {order.photo_report_required && <Text style={styles.requiredBadge}>📸 Фотоотчёт</Text>}
      </View>

      <Text style={[styles.orderNum, { color: theme.text }]}>{order.number}</Text>
      {order.order_source ? (
        <View style={{
          alignSelf: 'flex-start',
          marginTop: 4,
          paddingHorizontal: 8,
          paddingVertical: 3,
          borderRadius: 6,
          backgroundColor: order.order_source === 'uk' ? '#f9f0ff'
            : order.order_source === 'entrance' ? '#fff7e6' : '#e6f4ff',
        }}>
          <Text style={{
            fontSize: 12,
            fontWeight: '600',
            color: order.order_source === 'uk' ? '#722ed1'
              : order.order_source === 'entrance' ? '#ad4e00' : '#0958d9',
          }}>
            {order.order_source === 'uk' ? '🏢' : order.order_source === 'entrance' ? '🚪' : '🏠'}
            {' '}Заявка: {order.order_source_display || '—'}
          </Text>
        </View>
      ) : null}
      <Text style={[styles.client, { color: theme.text }]}>{order.client_info?.full_name || '—'}</Text>
      <Text style={[styles.phone, { color: theme.primary }]}>📞 {order.client_info?.phone || order.client?.phone || '—'}</Text>
      <TouchableOpacity onPress={openRoute}>
        <Text style={[styles.address, { color: theme.textSecondary }]}>📍 {order.address || [order.city, order.street_name, 'д.' + order.house_number].filter(Boolean).join(', ')}</Text>
        <Text style={[styles.navHint, { color: theme.primary }]}>🚗 Нажмите, чтобы построить маршрут</Text>
      </TouchableOpacity>

      {sameAddress && sameAddress.count > 0 && (
        <TouchableOpacity
          onPress={() => setSameAddressModal(true)}
          style={[styles.sameAddressBanner, { backgroundColor: '#fff7e6', borderColor: '#fa8c16' }]}
        >
          <Text style={{ color: '#ad4e00', fontWeight: '600', fontSize: 13 }}>
            🏠 На этом адресе ещё {sameAddress.count} {pluralOrders(sameAddress.count)}
          </Text>
          <Text style={{ color: '#ad4e00', fontSize: 12, marginTop: 2 }}>
            Нажмите, чтобы посмотреть
          </Text>
        </TouchableOpacity>
      )}

      {/* Регламентный срок выполнения */}
      {order.sla_due_at && (() => {
        const state = order.sla_state || 'none';
        const colors: Record<string, { bg: string; border: string; text: string }> = {
          ok: { bg: '#f6ffed', border: '#52c41a', text: '#237804' },
          warning: { bg: '#fffbe6', border: '#faad14', text: '#ad6800' },
          overdue: { bg: '#fff1f0', border: '#f5222d', text: '#a8071a' },
          done: { bg: '#f6ffed', border: '#52c41a', text: '#237804' },
          done_late: { bg: '#fff2e8', border: '#fa541c', text: '#ad2102' },
          cancelled: { bg: '#f5f5f5', border: '#bfbfbf', text: '#595959' },
          none: { bg: '#f5f5f5', border: '#bfbfbf', text: '#595959' },
        };
        const labels: Record<string, string> = {
          ok: '🟢 В срок', warning: '🟠 Мало времени', overdue: '🔴 ПРОСРОЧЕНА',
          done: '✅ Выполнена в срок', done_late: '⚠️ Выполнена с опозданием',
          cancelled: 'Отменена', none: '—',
        };
        const c = colors[state] || colors.none;
        const left = order.sla_left_hours;
        const due = new Date(order.sla_due_at).toLocaleString('ru-RU', {
          day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
        });
        return (
          <View style={[styles.slaBlock, { backgroundColor: c.bg, borderColor: c.border }]}>
            <Text style={{ color: c.text, fontWeight: '700', fontSize: 13 }}>
              {labels[state]} · до {due}
            </Text>
            <Text style={{ color: c.text, fontSize: 12, marginTop: 2 }}>
              {left != null
                ? (left >= 0 ? `Осталось ${left} раб. ч` : `Просрочка ${Math.abs(left)} раб. ч`)
                : 'Срок не рассчитан'}
              {order.sla_hours != null ? ` · норматив ${order.sla_hours} раб. ч` : ''}
            </Text>
            {!!order.late_reason && (
              <Text style={{ color: c.text, fontSize: 12, marginTop: 4 }}>
                Причина просрочки: {order.late_reason}
              </Text>
            )}
          </View>
        );
      })()}

      {/* Время визита клиента */}
      {(order.client_available_from || order.client_available_to) && (
        <Text style={[styles.desc, { backgroundColor: '#fff7e6', borderLeftWidth: 3, borderLeftColor: '#fa8c16', marginTop: 10 }]}>
          🏠 Клиент дома: {order.client_available_from || '09:00'} – {order.client_available_to || '18:00'}
        </Text>
      )}

      {order.description ? (
        <Text style={[styles.desc, { color: theme.text, backgroundColor: theme.inputBg }]}>{order.description}</Text>
      ) : null}

      {/* 📝 Договор: комментарий диспетчера видит мастер */}
      {order.contract_required ? (
        <View style={[styles.desc, { backgroundColor: isDark ? '#16233a' : '#e6f4ff', borderLeftWidth: 3, borderLeftColor: '#1677ff' }]}> 
          <Text style={{ color: theme.text, fontWeight: '700', fontSize: 13 }}>📝 Нужно заключить договор</Text>
          <Text style={{ color: theme.text, fontSize: 13, marginTop: 4 }}>
            {order.contract_note || 'Комментарий по договору не указан'}
          </Text>
        </View>
      ) : null}

      {/* 📄 Акт выполненных работ: без фото акта заявку не закрыть */}
      {order.act_required ? (
        <View style={[styles.desc, {
          backgroundColor: order.has_act ? (isDark ? '#132b18' : '#f6ffed') : (isDark ? '#33280f' : '#fffbe6'),
          borderLeftWidth: 3,
          borderLeftColor: order.has_act ? '#52c41a' : '#faad14',
        }]}> 
          <Text style={{ color: theme.text, fontWeight: '700', fontSize: 13 }}>
            {order.has_act ? '📄 Акт выполненных работ загружен' : '📄 Нужно подписать акт выполненных работ'}
          </Text>
          {!order.has_act && (
            <Text style={{ color: theme.textSecondary, fontSize: 12, marginTop: 2 }}>
              Загрузите фото подписанного акта — без него нельзя закрыть заявку.
            </Text>
          )}
          {(order.act_media || []).length > 0 && (
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginTop: 6 }}>
              {(order.act_media || []).map((m) => (
                <Image
                  key={m.id}
                  source={{ uri: m.file.startsWith('http') ? m.file : `${api.defaults.baseURL?.replace('/api', '') || ''}${m.file}` }}
                  style={{ width: 84, height: 108, borderRadius: 4, marginRight: 6, marginBottom: 6, backgroundColor: '#eee' }}
                />
              ))}
            </View>
          )}
          {canAct && (
            <View style={{ flexDirection: 'row', marginTop: 6 }}>
              <TouchableOpacity
                onPress={() => uploadAct(true)}
                style={{ backgroundColor: '#1677ff', paddingHorizontal: 12, paddingVertical: 7, borderRadius: 6, marginRight: 8 }}
              >
                <Text style={{ color: '#fff', fontSize: 12, fontWeight: '600' }}>📷 Снять акт</Text>
              </TouchableOpacity>
              <TouchableOpacity
                onPress={() => uploadAct(false)}
                style={{ backgroundColor: theme.card, borderWidth: 1, borderColor: '#1677ff', paddingHorizontal: 12, paddingVertical: 7, borderRadius: 6 }}
              >
                <Text style={{ color: '#1677ff', fontSize: 12, fontWeight: '600' }}>🖼 Из галереи</Text>
              </TouchableOpacity>
            </View>
          )}
        </View>
      ) : null}

      {/* Плановая дата и перенос */}
      {order.postpone_reason ? (
        <View style={[styles.desc, { backgroundColor: isDark ? '#2b2b1a' : '#fffbe6', borderLeftWidth: 3, borderLeftColor: '#faad14' }]}>
          <Text style={{ color: theme.text, fontWeight: '600', fontSize: 13 }}>
            📅 Перенесена на {order.scheduled_at
              ? new Date(order.scheduled_at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
              : '—'}
          </Text>
          <Text style={{ color: theme.textSecondary, fontSize: 12, marginTop: 2 }}>
            Причина: {order.postpone_reason}{order.postponed_by_name ? ` (${order.postponed_by_name})` : ''}
          </Text>
        </View>
      ) : order.scheduled_at ? (
        <Text style={[styles.desc, { backgroundColor: theme.inputBg, color: theme.textSecondary }]}>
          📅 Плановая дата: {new Date(order.scheduled_at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}
        </Text>
      ) : null}

      {/* Умный домофон: IP и коды */}
      {(order.entrance_ip || order.entrance_access_code || order.entrance_programming_code) && (
        <View style={[styles.desc, { backgroundColor: '#e6f7ff', borderLeftWidth: 3, borderLeftColor: '#1890ff' }]}>
          {order.entrance_ip ? (
            <Text style={{ color: theme.text, fontWeight: '600', fontSize: 14 }}>
              🔌 IP панели: <Text style={{ color: '#1890ff' }}>{order.entrance_ip}</Text>
            </Text>
          ) : null}
          {order.entrance_access_code ? (
            <Text style={{ color: theme.text, fontWeight: '600', fontSize: 14, marginTop: 4 }}>
              🔑 Код доступа: <Text style={{ color: '#52c41a' }}>{order.entrance_access_code}</Text>
            </Text>
          ) : null}
          {order.entrance_programming_code ? (
            <Text style={{ color: theme.text, fontWeight: '600', fontSize: 14, marginTop: 4 }}>
              ⚙️ Код программирования: <Text style={{ color: '#fa8c16' }}>{order.entrance_programming_code}</Text>
            </Text>
          ) : null}
        </View>
      )}

      {/* Финансовая информация */}
      {order.cost != null && (
        <View style={[styles.financeRow, { backgroundColor: theme.card }]}>
          <Text style={[styles.costLabel, { color: theme.textSecondary }]}>
            💰 Стоимость: <Text style={{ color: theme.text, fontWeight: '700' }}>{order.cost} ₽</Text>
          </Text>
          {order.payment_type && (
            <Text style={[styles.paymentType, { color: theme.textTertiary }]}>
              {order.payment_type === 'cash' ? '💵 Наличные' : order.payment_type === 'cashless' ? '🏦 Безналичные' : order.payment_type}
            </Text>
          )}
          <Text style={{ color: order.is_paid ? theme.success : theme.warning, fontWeight: '600', fontSize: 13 }}>
            {order.is_paid ? '✅ Оплачено' : '⚠️ Не оплачено'}
          </Text>
        </View>
      )}

      {/* GPS-история мастера */}
      {order.history && order.history.filter((h: any) => h.master_lat && h.master_lon).length > 0 && (
        <View style={[styles.mapContainer, { backgroundColor: theme.card }]}>
          <Text style={[styles.mapTitle, { color: theme.primary }]}>📍 GPS-история мастера</Text>
          {order.history.filter((h: any) => h.master_lat && h.master_lon).map((h: any, i: number) => (
            <TouchableOpacity
              key={i}
              style={[styles.gpsPoint, { borderBottomColor: theme.border }]}
              onPress={() => {
                Linking.openURL(
                  `https://yandex.ru/maps/?pt=${h.master_lon},${h.master_lat}&z=16`
                );
              }}
            >
              <Text style={[styles.gpsStatus, { color: theme.text }]}>
                {statusLabels[h.new_status] || h.new_status}: {h.master_lat.toFixed(4)}, {h.master_lon.toFixed(4)}
              </Text>
              <Text style={[styles.gpsTime, { color: theme.textTertiary }]}>{h.changed_at ? new Date(h.changed_at).toLocaleString('ru-RU') : ''}</Text>
              <Text style={{ fontSize: 10, color: theme.primary }}>🗺️ Открыть на карте</Text>
            </TouchableOpacity>
          ))}
        </View>
      )}

      {/* Материалы со склада */}
      <View style={styles.section}>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <Text style={[styles.sectionTitle, { color: theme.primary, marginBottom: 0 }]}>📦 Материалы</Text>
          {canAct && (
            <TouchableOpacity
              style={[styles.addZipBtn, { backgroundColor: theme.primary }]}
              onPress={openZipModal}
            >
              <Text style={styles.addZipBtnText}>➕ Из ЗИП</Text>
            </TouchableOpacity>
          )}
        </View>
        {issueOrders.length > 0 ? (
          issueOrders.map((io: any) => (
            <View key={io.id} style={[styles.materialCard, { backgroundColor: theme.card }]}>
              <View style={styles.materialCardHeader}>
                <Text style={[styles.materialCardTitle, { color: theme.text }]}>
                  Ордер №{io.id}
                </Text>
                <View style={[styles.miniBadge, { backgroundColor: io.status === 'pending' ? '#fa8c16' : io.status === 'received' ? '#13c2c2' : '#52c41a' }]}>
                  <Text style={styles.miniBadgeText}>{io.status_display}</Text>
                </View>
              </View>
              <Text style={[styles.materialMaster, { color: theme.textSecondary }]}>
                {io.master_name} · {new Date(io.issued_at).toLocaleDateString('ru-RU')}
              </Text>
              {io.items.map((item: any) => (
                <View key={item.id} style={[styles.materialItem, { borderBottomColor: theme.border }]}>
                  <View style={styles.materialItemHeader}>
                    <Text style={[styles.materialItemName, { color: theme.text }]}>{item.item_name}</Text>
                    {item.source === 'master_zip' ? (
                      <View style={[styles.sourceBadge, { backgroundColor: '#f9f0ff', borderColor: '#d3adf7' }]}>
                        <Text style={[styles.sourceBadgeText, { color: '#722ed1' }]}>🎒 ЗИП</Text>
                      </View>
                    ) : (
                      <View style={[styles.sourceBadge, { backgroundColor: '#e6f7ff', borderColor: '#91d5ff' }]}>
                        <Text style={[styles.sourceBadgeText, { color: '#1677ff' }]}>🏭 Склад</Text>
                      </View>
                    )}
                  </View>
                  <View style={styles.materialItemRow}>
                    <Text style={[styles.materialQty, { color: theme.textSecondary }]}>Выдано: {item.quantity_issued}</Text>
                    <Text style={[styles.materialQty, { color: theme.textSecondary }]}>Остаток: {item.remaining}</Text>
                  </View>
                  {item.barcode ? <Text style={[styles.materialBarcode, { color: theme.textTertiary }]}>🏷️ {item.barcode}</Text> : null}
                </View>
              ))}
              {io.status === 'pending' && (
                <TouchableOpacity
                  style={[styles.receiveBtn, { backgroundColor: theme.primary }]}
                  onPress={() => receiveMaterials(io.id)}
                >
                  <Text style={styles.receiveBtnText}>✅ Подтвердить получение</Text>
                </TouchableOpacity>
              )}
              {io.status === 'received' && (
                <TouchableOpacity
                  style={[styles.receiveBtn, { backgroundColor: '#fa8c16' }]}
                  onPress={() => openUsageModal(io)}
                >
                  <Text style={styles.receiveBtnText}>📝 Отчитаться об использовании</Text>
                </TouchableOpacity>
              )}
            </View>
          ))
        ) : (
          <Text style={[styles.emptyText, { color: theme.textTertiary }]}>Материалов пока нет</Text>
        )}

        {/* Использованные материалы из ЗИП */}
        {usedMaterials.length > 0 && (
          <>
            <Text style={[styles.subSectionTitle, { color: theme.primary, marginTop: 12 }]}>📝 Добавлено из ЗИП</Text>
            {usedMaterials.map((um: any) => (
              <View key={`um-${um.id}`} style={[styles.materialCard, { backgroundColor: theme.card }]}>
                <View style={styles.materialItemHeader}>
                  <Text style={[styles.materialItemName, { color: theme.text }]}>{um.item_name}</Text>
                  <View style={[styles.sourceBadge, { backgroundColor: '#f9f0ff', borderColor: '#d3adf7' }]}>
                    <Text style={[styles.sourceBadgeText, { color: '#722ed1' }]}>🎒 ЗИП</Text>
                  </View>
                </View>
                <View style={styles.materialItemRow}>
                  <Text style={[styles.materialQty, { color: theme.textSecondary }]}>Кол-во: {um.quantity}</Text>
                  <Text style={[styles.materialQty, { color: um.payment_type === 'paid' ? '#fa8c16' : '#52c41a' }]}>
                    {um.payment_type_display}{um.price ? ` · ${um.price}₽` : ''}
                  </Text>
                </View>
              </View>
            ))}
          </>
        )}

        {/* Долги по возврату старого оборудования */}
        {inventoryDebts.length > 0 && (
          <>
            <Text style={[styles.subSectionTitle, { color: theme.primary, marginTop: 12 }]}>🔄 Возврат старого оборудования</Text>
            {inventoryDebts.map((d: any) => (
              <View key={`debt-${d.id}`} style={[styles.materialCard, { backgroundColor: theme.card }]}>
                <View style={styles.materialItemHeader}>
                  <Text style={[styles.materialItemName, { color: theme.text }]}>{d.description}</Text>
                  {d.is_returned ? (
                    <View style={[styles.sourceBadge, { backgroundColor: '#f6ffed', borderColor: '#b7eb8f' }]}>
                      <Text style={[styles.sourceBadgeText, { color: '#52c41a' }]}>✅ Принято</Text>
                    </View>
                  ) : d.submitted_at ? (
                    <View style={[styles.sourceBadge, { backgroundColor: '#e6fffb', borderColor: '#87e8de' }]}>
                      <Text style={[styles.sourceBadgeText, { color: '#13c2c2' }]}>📦 Сдано</Text>
                    </View>
                  ) : (
                    <View style={[styles.sourceBadge, { backgroundColor: '#fff1f0', borderColor: '#ffa39e' }]}>
                      <Text style={[styles.sourceBadgeText, { color: '#f5222d' }]}>❌ На руках</Text>
                    </View>
                  )}
                </View>
                {d.serial_number ? (
                  <Text style={[styles.materialBarcode, { color: '#fa8c16' }]}>🔑 Серийник: {d.serial_number}</Text>
                ) : null}
                <Text style={[styles.materialQty, { color: theme.textSecondary, marginTop: 4 }]}>
                  {d.is_returned
                    ? `Принял: ${d.accepted_by_name || '—'}`
                    : d.submitted_at
                      ? `Сдал: ${d.submitted_by_name || '—'} · ${new Date(d.submitted_at).toLocaleDateString('ru-RU')}`
                      : 'Оборудование числится за мастером до приёмки кладовщиком'}
                </Text>
                {!d.is_returned && !d.submitted_at && (
                  <TouchableOpacity
                    style={[styles.receiveBtn, { backgroundColor: '#fa8c16' }]}
                    onPress={() => submitReturn(d)}
                  >
                    <Text style={styles.receiveBtnText}>🚚 Сдать на склад</Text>
                  </TouchableOpacity>
                )}
              </View>
            ))}
          </>
        )}
      </View>

      {/* Модалка: ввод серийника снимаемого оборудования */}
      {serialModal && (
        <Modal
          visible={!!serialModal}
          animationType="slide"
          transparent
          onRequestClose={() => setSerialModal(null)}
        >
          <View style={[styles.usageOverlay, { backgroundColor: 'rgba(0,0,0,0.5)' }]}>
            <View style={[styles.usageModal, { backgroundColor: theme.card }]}>
              <Text style={[styles.usageTitle, { color: theme.text }]}>🔑 Сдача старого оборудования</Text>
              <Text style={[styles.usageSubtitle, { color: theme.textSecondary }]}>
                {serialModal.desc}
              </Text>
              <Text style={[styles.usageLabel, { color: theme.textSecondary, marginTop: 12 }]}>
                Серийный номер снятого оборудования:
              </Text>
              <TextInput
                style={[styles.serialInput, { color: theme.text, borderColor: theme.border, backgroundColor: theme.card }]}
                value={serialInput}
                onChangeText={setSerialInput}
                placeholder="Впишите серийный номер"
                placeholderTextColor={theme.textTertiary}
                autoCapitalize="characters"
              />
              <View style={styles.usageModalButtons}>
                <TouchableOpacity style={[styles.usageCancelBtn, { borderColor: theme.border }]} onPress={() => setSerialModal(null)}>
                  <Text style={{ color: theme.textSecondary }}>Отмена</Text>
                </TouchableOpacity>
                <TouchableOpacity style={[styles.usageSubmitBtn, { backgroundColor: '#fa8c16' }]} onPress={confirmReturnSerial}>
                  <Text style={styles.usageSubmitText}>🚚 Сдать на склад</Text>
                </TouchableOpacity>
              </View>
            </View>
          </View>
        </Modal>
      )}

      {/* Модалка: отчёт об использовании материалов */}
      {usageModal && (
        <Modal
          visible={!!usageModal}
          animationType="slide"
          transparent
          onRequestClose={() => setUsageModal(null)}
        >
          <View style={[styles.usageOverlay, { backgroundColor: 'rgba(0,0,0,0.5)' }]}>
            <View style={[styles.usageModal, { backgroundColor: theme.card }]}>
              <Text style={[styles.usageTitle, { color: theme.text }]}>📝 Использование материалов</Text>
              <Text style={[styles.usageSubtitle, { color: theme.textSecondary }]}>
                Ордер №{usageModal.id} — укажите, сколько использовано и что вернуть
              </Text>
              <ScrollView style={{ maxHeight: 400 }}>
                {usageModal.items.map((item: any) => {
                  const u = usageItems[item.inventory_item_id];
                  if (!u) return null;
                  return (
                    <View key={item.id} style={[styles.usageItem, { borderBottomColor: theme.border }]}>
                      <Text style={[styles.usageItemName, { color: theme.text }]}>{item.item_name}</Text>
                      <Text style={[styles.usageItemMeta, { color: theme.textTertiary }]}>
                        Выдано: {item.quantity_issued} · Остаток: {item.remaining}
                      </Text>
                      <View style={styles.usageRow}>
                        <View style={styles.usageField}>
                          <Text style={[styles.usageLabel, { color: theme.textSecondary }]}>Использовано</Text>
                          <View style={styles.usageCounter}>
                            <TouchableOpacity style={styles.usageCounterBtn} onPress={() => setUsageItems(prev => ({ ...prev, [item.inventory_item_id]: { ...prev[item.inventory_item_id], used: Math.max(0, prev[item.inventory_item_id].used - 1) } }))}>
                              <Text style={styles.usageCounterBtnText}>−</Text>
                            </TouchableOpacity>
                            <Text style={[styles.usageCounterValue, { color: theme.text }]}>{u.used}</Text>
                            <TouchableOpacity style={styles.usageCounterBtn} onPress={() => setUsageItems(prev => ({ ...prev, [item.inventory_item_id]: { ...prev[item.inventory_item_id], used: Math.min(item.remaining + prev[item.inventory_item_id].returned, prev[item.inventory_item_id].used + 1) } }))}>
                              <Text style={styles.usageCounterBtnText}>+</Text>
                            </TouchableOpacity>
                          </View>
                        </View>
                        <View style={styles.usageField}>
                          <Text style={[styles.usageLabel, { color: theme.textSecondary }]}>Возврат</Text>
                          <View style={styles.usageCounter}>
                            <TouchableOpacity style={styles.usageCounterBtn} onPress={() => setUsageItems(prev => ({ ...prev, [item.inventory_item_id]: { ...prev[item.inventory_item_id], returned: Math.max(0, prev[item.inventory_item_id].returned - 1) } }))}>
                              <Text style={styles.usageCounterBtnText}>−</Text>
                            </TouchableOpacity>
                            <Text style={[styles.usageCounterValue, { color: theme.text }]}>{u.returned}</Text>
                            <TouchableOpacity style={styles.usageCounterBtn} onPress={() => setUsageItems(prev => ({ ...prev, [item.inventory_item_id]: { ...prev[item.inventory_item_id], returned: Math.min(item.remaining - prev[item.inventory_item_id].used, prev[item.inventory_item_id].returned + 1) } }))}>
                              <Text style={styles.usageCounterBtnText}>+</Text>
                            </TouchableOpacity>
                          </View>
                        </View>
                      </View>
                      {/* Тип возврата */}
                      <View style={styles.usageReturnRow}>
                        <Text style={[styles.usageLabel, { color: theme.textSecondary }]}>Куда сдать:</Text>
                        <View style={styles.usageReturnTypes}>
                          {[
                            { v: 'working', l: '✅ Рабочее' },
                            { v: 'repair', l: '🔧 В ремонт' },
                            { v: 'defect', l: '🗑 Брак' },
                          ].map(rt => (
                            <TouchableOpacity
                              key={rt.v}
                              style={[styles.usageReturnType, { borderColor: theme.border }, u.returnType === rt.v && { backgroundColor: theme.primary, borderColor: theme.primary }]}
                              onPress={() => setUsageItems(prev => ({ ...prev, [item.inventory_item_id]: { ...prev[item.inventory_item_id], returnType: rt.v } }))}
                            >
                              <Text style={[styles.usageReturnTypeText, { color: u.returnType === rt.v ? '#fff' : theme.textSecondary }]}>{rt.l}</Text>
                            </TouchableOpacity>
                          ))}
                        </View>
                      </View>
                      {/* Серийные номера возвращаемого оборудования */}
                      {u.returned > 0 && (
                        <View style={styles.usageReturnRow}>
                          <Text style={[styles.usageLabel, { color: theme.textSecondary }]}>
                            Серийные номера (через запятую):
                          </Text>
                          <TextInput
                            style={[styles.serialInput, { color: theme.text, borderColor: theme.border, backgroundColor: theme.card }]}
                            value={u.serials}
                            onChangeText={(text) => setUsageItems(prev => ({ ...prev, [item.inventory_item_id]: { ...prev[item.inventory_item_id], serials: text } }))}
                            placeholder="SN-001, SN-002..."
                            placeholderTextColor={theme.textTertiary}
                          />
                        </View>
                      )}
                    </View>
                  );
                })}
              </ScrollView>
              <View style={styles.usageModalButtons}>
                <TouchableOpacity style={[styles.usageCancelBtn, { borderColor: theme.border }]} onPress={() => setUsageModal(null)}>
                  <Text style={{ color: theme.textSecondary }}>Отмена</Text>
                </TouchableOpacity>
                <TouchableOpacity style={[styles.usageSubmitBtn, { backgroundColor: theme.primary }]} onPress={submitUsage}>
                  <Text style={styles.usageSubmitText}>Отправить</Text>
                </TouchableOpacity>
              </View>
            </View>
          </View>
        </Modal>
      )}

      {/* Модалка: добавить материал из ЗИП */}
      {zipModal && (
        <Modal
          visible={zipModal}
          animationType="slide"
          transparent
          onRequestClose={() => setZipModal(false)}
        >
          <View style={[styles.usageOverlay, { backgroundColor: 'rgba(0,0,0,0.5)' }]}>
            <View style={[styles.usageModal, { backgroundColor: theme.card }]}>
              <Text style={[styles.usageTitle, { color: theme.text }]}>🎒 Материалы из ЗИП</Text>
              <Text style={[styles.usageSubtitle, { color: theme.textSecondary }]}>
                Выберите материал, укажите количество и условия
              </Text>
              {zipLoading ? (
                <Text style={[styles.emptyText, { color: theme.textTertiary, padding: 16 }]}>Загрузка...</Text>
              ) : zipItems.length === 0 ? (
                <Text style={[styles.emptyText, { color: theme.textTertiary, padding: 16 }]}>В вашем ЗИП нет материалов</Text>
              ) : (
                <ScrollView style={{ maxHeight: 400 }}>
                  {/* Выбор: гарантия или платно */}
                  <View style={[styles.usageReturnRow, { paddingHorizontal: 0, marginBottom: 12 }]}>
                    <Text style={[styles.usageLabel, { color: theme.textSecondary, marginBottom: 8 }]}>
                      Тип использования:
                    </Text>
                    <View style={styles.usageReturnTypes}>
                      <TouchableOpacity
                        style={[styles.usageReturnType, { borderColor: theme.border }, zipPaymentType === 'warranty' && { backgroundColor: '#52c41a', borderColor: '#52c41a' }]}
                        onPress={() => setZipPaymentType('warranty')}
                      >
                        <Text style={[styles.usageReturnTypeText, { color: zipPaymentType === 'warranty' ? '#fff' : theme.textSecondary }]}>
                          ✅ По гарантии
                        </Text>
                      </TouchableOpacity>
                      <TouchableOpacity
                        style={[styles.usageReturnType, { borderColor: theme.border }, zipPaymentType === 'paid' && { backgroundColor: theme.primary, borderColor: theme.primary }]}
                        onPress={() => setZipPaymentType('paid')}
                      >
                        <Text style={[styles.usageReturnTypeText, { color: zipPaymentType === 'paid' ? '#fff' : theme.textSecondary }]}>
                          💰 За деньги
                        </Text>
                      </TouchableOpacity>
                    </View>
                  </View>
                  {/* Поле цены (если платно) */}
                  {zipPaymentType === 'paid' && (
                    <View style={{ marginBottom: 12 }}>
                      <Text style={[styles.usageLabel, { color: theme.textSecondary, marginBottom: 4 }]}>
                        Цена за материал (₽):
                      </Text>
                      <TextInput
                        style={[styles.modalInput, { minHeight: 40, marginBottom: 0, color: theme.text, borderColor: theme.border, backgroundColor: theme.card }]}
                        value={zipPrice}
                        onChangeText={setZipPrice}
                        placeholder="Например: 1500"
                        placeholderTextColor={theme.textTertiary}
                        keyboardType="numeric"
                      />
                    </View>
                  )}
                  {/* Список материалов */}
                  {zipItems.map((item: any) => {
                    const invId = item.inventory_item_id != null ? item.inventory_item_id : item.id;
                    const qty = zipQty[invId] || 1;
                    const avail = item.remaining != null ? item.remaining : 0;
                    if (avail <= 0) return null;
                    return (
                      <View key={invId} style={[styles.usageItem, { borderBottomColor: theme.border }]}>
                        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                          <Text style={[styles.usageItemName, { color: theme.text, flex: 1 }]}>{item.item_name || item.name}</Text>
                          <Text style={[styles.materialQty, { color: theme.textSecondary }]}>Остаток: {avail}</Text>
                        </View>
                        <View style={[styles.usageRow, { alignItems: 'center' }]}>
                          <View style={styles.usageField}>
                            <Text style={[styles.usageLabel, { color: theme.textSecondary }]}>Кол-во</Text>
                            <View style={styles.usageCounter}>
                              <TouchableOpacity style={styles.usageCounterBtn} onPress={() => setZipQty(prev => ({ ...prev, [invId]: Math.max(1, (prev[invId] || 1) - 1) }))}>
                                <Text style={styles.usageCounterBtnText}>−</Text>
                              </TouchableOpacity>
                              <Text style={[styles.usageCounterValue, { color: theme.text }]}>{qty}</Text>
                              <TouchableOpacity style={styles.usageCounterBtn} onPress={() => setZipQty(prev => ({ ...prev, [invId]: Math.min(avail, (prev[invId] || 1) + 1) }))}>
                                <Text style={styles.usageCounterBtnText}>+</Text>
                              </TouchableOpacity>
                            </View>
                          </View>
                          <TouchableOpacity
                            style={[styles.addZipItemBtn, { backgroundColor: theme.primary }]}
                            onPress={() => addMaterialFromZip(invId, item.item_name || item.name)}
                          >
                            <Text style={styles.usageSubmitText}>Добавить</Text>
                          </TouchableOpacity>
                        </View>
                      </View>
                    );
                  })}
                </ScrollView>
              )}
              <View style={styles.usageModalButtons}>
                <TouchableOpacity style={[styles.usageCancelBtn, { borderColor: theme.border }]} onPress={() => setZipModal(false)}>
                  <Text style={{ color: theme.textSecondary }}>Закрыть</Text>
                </TouchableOpacity>
              </View>
            </View>
          </View>
        </Modal>
      )}

      {/* Комментарии / диалог */}
      <View style={styles.section}>
        <Text style={[styles.sectionTitle, { color: theme.primary }]}>💬 Обсуждение</Text>
        {comments.length === 0 ? (
          <Text style={[styles.emptyText, { color: theme.textTertiary }]}>Пока нет комментариев</Text>
        ) : (
          comments.slice(-20).map((c: any) => (
            <View key={c.id} style={[styles.commentItem, { backgroundColor: theme.card }]}>
              <View style={styles.commentHeader}>
                <Text style={[styles.commentAuthor, { color: theme.primary }]}>{c.author_name}</Text>
                <Text style={[styles.commentTime, { color: theme.textTertiary }]}>
                  {new Date(c.created_at).toLocaleString('ru-RU')}
                </Text>
              </View>
              <Text style={[styles.commentText, { color: theme.text }]}>{c.text}</Text>
            </View>
          ))
        )}
        <View style={styles.commentInputRow}>
          <TextInput
            style={[styles.commentInput, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
            placeholder="Комментарий..."
            placeholderTextColor={theme.textTertiary}
            value={commentInput}
            onChangeText={setCommentInput}
            multiline
            returnKeyType="send"
            onSubmitEditing={sendComment}
          />
          <TouchableOpacity
            style={[styles.commentSendBtn, { backgroundColor: theme.primary, opacity: commentInput.trim() ? 1 : 0.5 }]}
            onPress={sendComment}
            disabled={!commentInput.trim() || sendingComment}
          >
            <Text style={styles.commentSendText}>➤</Text>
          </TouchableOpacity>
        </View>
      </View>

      <View style={styles.toolbar}>
        <TouchableOpacity style={[styles.toolBtn, { backgroundColor: theme.card }]} onPress={takePhoto}>
          <Text style={[styles.toolText, { color: theme.text }]}>📷 Фото</Text>
        </TouchableOpacity>
        <TouchableOpacity style={[styles.toolBtn, { backgroundColor: theme.card }]} onPress={takeVideo}>
          <Text style={[styles.toolText, { color: theme.text }]}>🎥 Видео</Text>
        </TouchableOpacity>
        <TouchableOpacity style={[styles.toolBtn, { backgroundColor: theme.card }]} onPress={callClient}>
          <Text style={[styles.toolText, { color: theme.text }]}>📞 Позвонить</Text>
        </TouchableOpacity>
      </View>

      {media.length > 0 && (
        <View style={styles.mediaRow}>
          {media.map((m: any) => m.file_type === 'image' ? (
            <Image key={m.id} source={{ uri: m.file }} style={styles.thumb} />
          ) : (
            <View key={m.id} style={styles.videoTag}><Text>🎬 Видео</Text></View>
          ))}
        </View>
      )}

      {/* Кнопка приёма оплаты */}
      {canAct && order.cost != null && !order.is_paid && (
        <TouchableOpacity
          style={[styles.payBtn, { backgroundColor: theme.warning }]}
          onPress={() => navigation.navigate('AddPayment', { orderId: order.id, orderNumber: order.number, orderCost: order.cost })}
        >
          <Text style={styles.payBtnText}>💰 Принять оплату</Text>
        </TouchableOpacity>
      )}

      {canAct && (
        <View style={styles.actions}>
          {s === 'assigned' && (
            <TouchableOpacity style={[styles.btn, { backgroundColor: '#13c2c2' }]} onPress={() => changeStatus('accepted')}>
              <Text style={styles.btnText}>✅ Принять</Text>
            </TouchableOpacity>
          )}
          {s === 'accepted' && (
            <TouchableOpacity style={[styles.btn, { backgroundColor: '#fa8c16' }]} onPress={() => changeStatus('in_progress')}>
              <Text style={styles.btnText}>▶️ Начать</Text>
            </TouchableOpacity>
          )}
          {s === 'in_progress' && (
            <>
              <TouchableOpacity style={[styles.btn, { backgroundColor: '#52c41a' }]} onPress={() => changeStatus('completed')}>
                <Text style={styles.btnText}>✅ Выполнено</Text>
              </TouchableOpacity>
              <TouchableOpacity style={[styles.btn, { backgroundColor: '#faad14' }]} onPress={() => changeStatus('paused')}>
                <Text style={styles.btnText}>⏸ Пауза</Text>
              </TouchableOpacity>
            </>
          )}
          {s === 'paused' && (
            <TouchableOpacity style={[styles.btn, { backgroundColor: '#fa8c16' }]} onPress={() => changeStatus('in_progress')}>
              <Text style={styles.btnText}>▶️ Продолжить</Text>
            </TouchableOpacity>
          )}
          {canCancelOrder && (
            <TouchableOpacity style={[styles.btn, { backgroundColor: '#ff4d4f' }]} onPress={() => changeStatus('cancelled')}>
              <Text style={styles.btnText}>❌ Отменить</Text>
            </TouchableOpacity>
          )}
        </View>
      )}

      {canAct && (
        <TouchableOpacity
          style={[styles.postponeBtn, { backgroundColor: theme.card, borderColor: theme.primary }]}
          onPress={openPostponeModal}
          disabled={updating}
        >
          <Text style={[styles.postponeBtnText, { color: theme.primary }]}>📅 Перенести на другую дату</Text>
        </TouchableOpacity>
      )}

      {!canAct && (
        <View style={[styles.doneBlock, { backgroundColor: isDark ? '#1a3a1a' : '#f6ffed', borderColor: isDark ? '#2d6a2d' : '#b7eb8f' }]}>
          <Text style={[styles.doneText, { color: theme.success }]}>✅ Заявка {statusLabels[order.status].toLowerCase()}</Text>
        </View>
      )}

      {/* Другие заявки по этому адресу */}
      <Modal
        visible={sameAddressModal}
        transparent
        animationType="fade"
        onRequestClose={() => setSameAddressModal(false)}
      >
        <View style={styles.modalOverlay}>
          <View style={[styles.modalContent, { backgroundColor: theme.card, maxHeight: '70%' }]}>
            <Text style={[styles.modalTitle, { color: theme.text }]}>🏠 Другие заявки по этому адресу</Text>
            <ScrollView>
              {(sameAddress?.orders || []).map((o: any) => (
                <TouchableOpacity
                  key={o.id}
                  style={{ paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: theme.border }}
                  onPress={() => {
                    setSameAddressModal(false);
                    navigation.push('OrderDetail', { id: o.id });
                  }}
                >
                  <Text style={{ color: theme.text, fontWeight: '600', fontSize: 14 }}>{o.number}</Text>
                  <Text style={{ color: theme.textSecondary, fontSize: 12, marginTop: 2 }}>
                    {statusLabels[o.status] || o.status_display}
                    {o.apartment ? ` · кв. ${o.apartment}` : ''}
                    {o.master_name ? ` · ${o.master_name}` : ''}
                  </Text>
                </TouchableOpacity>
              ))}
            </ScrollView>
            <TouchableOpacity onPress={() => setSameAddressModal(false)} style={{ paddingTop: 10, alignItems: 'center' }}>
              <Text style={{ color: theme.primary, fontWeight: '600' }}>Закрыть</Text>
            </TouchableOpacity>
          </View>
        </View>
      </Modal>

      {/* Оплата при закрытии платной заявки */}
      <Modal
        visible={payModal}
        transparent
        animationType="fade"
        onRequestClose={() => { setPayModal(false); setPendingComplete(null); }}
      >
        <View style={styles.modalOverlay}>
          <View style={[styles.modalContent, { backgroundColor: theme.card }]}>
            <Text style={[styles.modalTitle, { color: theme.text }]}>💰 Оплата по заявке</Text>
            <Text style={[styles.modalSubtitle, { color: theme.textSecondary }]}>
              Заявка #{order?.number}: укажите, как клиент оплатил работу.
              {payMethod === 'cash'
                ? ' Наличные будут числиться у вас до сдачи кассиру.'
                : ' Деньги на карте кассир подтвердит в CRM.'}
            </Text>

            <Text style={{ color: theme.textSecondary, fontWeight: '700', fontSize: 13, marginBottom: 4 }}>
              Сумма оплаты
            </Text>
            <TextInput
              style={[styles.modalInput, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
              keyboardType="numeric"
              value={payAmount}
              onChangeText={setPayAmount}
              placeholder="0 ₽"
              placeholderTextColor={theme.textTertiary}
            />

            <Text style={{ color: theme.textSecondary, fontWeight: '700', fontSize: 13, marginBottom: 6, marginTop: 12 }}>
              Способ оплаты
            </Text>
            <View style={styles.presetRow}>
              {[
                { key: 'cash', label: '💰 Наличные' },
                { key: 'card', label: '💳 Карта' },
                { key: 'transfer', label: '🏦 Перевод' },
                { key: 'online', label: '🌐 Онлайн' },
              ].map(m => (
                <TouchableOpacity
                  key={m.key}
                  style={[
                    styles.presetChip,
                    { backgroundColor: theme.chipBg, borderColor: theme.border },
                    payMethod === m.key && { backgroundColor: theme.primary, borderColor: theme.primary },
                  ]}
                  onPress={() => setPayMethod(m.key)}
                >
                  <Text style={{ color: payMethod === m.key ? '#fff' : theme.text, fontSize: 13 }}>{m.label}</Text>
                </TouchableOpacity>
              ))}
            </View>

            <View style={styles.modalButtons}>
              <TouchableOpacity
                style={[styles.modalBtn, { backgroundColor: theme.border }]}
                onPress={() => { setPayModal(false); setPendingComplete(null); }}
              >
                <Text style={[styles.modalBtnText, { color: theme.text }]}>Отмена</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.modalBtn, { backgroundColor: '#52c41a', opacity: payBusy ? 0.5 : 1 }]}
                onPress={submitPaymentAndComplete}
                disabled={payBusy}
              >
                <Text style={styles.modalBtnTextWhite}>{payBusy ? 'Сохранение...' : '✅ Сохранить и закрыть'}</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>

      {/* Модальное окно для комментария при закрытии заявки */}
      <Modal
        visible={commentModal}
        transparent
        animationType="fade"
        onRequestClose={() => setCommentModal(false)}
      >
        <View style={styles.modalOverlay}>
          <View style={[styles.modalContent, { backgroundColor: theme.card }]}>
            <Text style={[styles.modalTitle, { color: theme.text }]}>
              {requireLateReason
                ? '⚠️ Заявка просрочена'
                : pendingStatus === 'paused' ? '⏸️ Причина паузы' : '📝 Комментарий обязателен'}
            </Text>
            <Text style={[styles.modalSubtitle, { color: theme.textSecondary }]}>
              {requireLateReason
                ? `Срок по заявке #${order?.number} истёк (просрочка ${Math.abs(order?.sla_left_hours || 0)} раб. ч). Опишите, почему не успели.`
                : pendingStatus === 'paused'
                  ? `Укажите причину паузы по заявке #${order?.number}`
                  : `Опишите выполненные работы для заявки #${order?.number}`}
            </Text>
            {requireLateReason && (
              <>
                <Text style={{ color: '#a8071a', fontWeight: '700', fontSize: 13, marginBottom: 4 }}>
                  Причина просрочки *
                </Text>
                <TextInput
                  style={[styles.modalInput, {
                    backgroundColor: theme.inputBg,
                    borderColor: '#f5222d',
                    color: theme.text,
                  }]}
                  placeholder="Например: не было доступа в квартиру, ждали запчасть..."
                  placeholderTextColor={theme.textTertiary}
                  value={lateReasonText}
                  onChangeText={setLateReasonText}
                  multiline
                  numberOfLines={3}
                  textAlignVertical="top"
                  autoFocus
                />
                <Text style={{ color: theme.textSecondary, fontWeight: '700', fontSize: 13, marginBottom: 4 }}>
                  Что сделано *
                </Text>
              </>
            )}
            <TextInput
              style={[styles.modalInput, {
                backgroundColor: theme.inputBg,
                borderColor: theme.border,
                color: theme.text,
              }]}
              placeholder={pendingStatus === 'paused'
                ? 'Почему заявка приостановлена...'
                : 'Что было сделано, какие материалы использованы...'}
              placeholderTextColor={theme.textTertiary}
              value={commentText}
              onChangeText={setCommentText}
              multiline
              numberOfLines={4}
              textAlignVertical="top"
              autoFocus={!requireLateReason}
            />
            <View style={styles.modalButtons}>
              <TouchableOpacity
                style={[styles.modalBtn, { backgroundColor: theme.border }]}
                onPress={() => {
                  setCommentModal(false);
                  setCommentText('');
                  setLateReasonText('');
                  setRequireLateReason(false);
                }}
              >
                <Text style={[styles.modalBtnText, { color: theme.text }]}>Отмена</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.modalBtn, {
                  backgroundColor: '#52c41a',
                  opacity: (commentText.trim() && (!requireLateReason || lateReasonText.trim())) ? 1 : 0.5,
                }]}
                onPress={() => {
                  const canSubmit = commentText.trim() && (!requireLateReason || lateReasonText.trim());
                  if (canSubmit) {
                    doChangeStatus(pendingStatus, commentText.trim(), lateReasonText.trim());
                    setCommentText('');
                    setLateReasonText('');
                    setRequireLateReason(false);
                  }
                }}
                disabled={!(commentText.trim() && (!requireLateReason || lateReasonText.trim()))}
              >
                <Text style={styles.modalBtnTextWhite}>
                  {pendingStatus === 'paused' ? '⏸️ На паузу' : '✅ Завершить'}
                </Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>

      {/* Перенос заявки на другую дату */}
      <Modal
        visible={postponeModal}
        transparent
        animationType="fade"
        onRequestClose={() => setPostponeModal(false)}
      >
        <View style={styles.modalOverlay}>
          <View style={[styles.modalContent, { backgroundColor: theme.card }]}>
            <Text style={[styles.modalTitle, { color: theme.text }]}>📅 Перенести заявку</Text>
            <Text style={[styles.modalSubtitle, { color: theme.textSecondary }]}>
              Заявка #{order?.number}
            </Text>

            <View style={styles.presetRow}>
              {[{ d: 0, t: 'Сегодня' }, { d: 1, t: 'Завтра' }, { d: 2, t: 'Послезавтра' }, { d: 7, t: '+ неделя' }].map(p => (
                <TouchableOpacity
                  key={p.t}
                  style={[styles.presetChip, { borderColor: theme.border, backgroundColor: theme.chipBg }]}
                  onPress={() => setPostponePreset(p.d)}
                >
                  <Text style={[styles.presetChipText, { color: theme.textSecondary }]}>{p.t}</Text>
                </TouchableOpacity>
              ))}
            </View>

            <View style={{ flexDirection: 'row', gap: 10 }}>
              <TextInput
                style={[styles.modalInput, styles.dateInput, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
                placeholder="ДД.ММ.ГГГГ"
                placeholderTextColor={theme.textTertiary}
                keyboardType="numbers-and-punctuation"
                value={postponeDate}
                onChangeText={setPostponeDate}
              />
              <TextInput
                style={[styles.modalInput, styles.dateInput, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
                placeholder="ЧЧ:ММ"
                placeholderTextColor={theme.textTertiary}
                value={postponeTime}
                onChangeText={setPostponeTime}
              />
            </View>

            <TextInput
              style={[styles.modalInput, { backgroundColor: theme.inputBg, borderColor: theme.border, color: theme.text }]}
              placeholder="Причина переноса (обязательно)"
              placeholderTextColor={theme.textTertiary}
              value={postponeReason}
              onChangeText={setPostponeReason}
              multiline
              numberOfLines={3}
              textAlignVertical="top"
            />

            <View style={styles.modalButtons}>
              <TouchableOpacity
                style={[styles.modalBtn, { backgroundColor: theme.border }]}
                onPress={() => setPostponeModal(false)}
              >
                <Text style={[styles.modalBtnText, { color: theme.text }]}>Отмена</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[styles.modalBtn, { backgroundColor: theme.primary, opacity: postponeReason.trim() && !postponing ? 1 : 0.5 }]}
                onPress={handlePostpone}
                disabled={!postponeReason.trim() || postponing}
              >
                <Text style={styles.modalBtnTextWhite}>{postponing ? '⏳...' : '📅 Перенести'}</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
    </ScrollView>
    </KeyboardAvoidingView>
  );
};

const styles = StyleSheet.create({
  container: { flex: 1, padding: 16 },
  centered: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  offlineBanner: { backgroundColor: '#ff4d4f', padding: 8, borderRadius: 8, marginBottom: 10 },
  offlineBannerText: { color: '#fff', fontSize: 12, textAlign: 'center', fontWeight: '600' },
  statusRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 },
  statusBadge: { paddingHorizontal: 14, paddingVertical: 4, borderRadius: 12 },
  statusText: { color: '#fff', fontWeight: '700', fontSize: 16 },
  requiredBadge: { color: '#fa8c16', fontSize: 12, fontWeight: '600' },
  orderNum: { fontSize: 22, fontWeight: '800', marginBottom: 8 },
  client: { fontSize: 18, marginBottom: 4 },
  phone: { fontSize: 15, marginBottom: 4 },
  address: { fontSize: 15, marginBottom: 4 },
  desc: { fontSize: 14, padding: 12, borderRadius: 8, marginBottom: 12 },
  navHint: { fontSize: 11, marginBottom: 4 },
  sameAddressBanner: { borderWidth: 1, borderRadius: 8, padding: 10, marginTop: 10, marginBottom: 2 },
  slaBlock: { borderWidth: 1, borderLeftWidth: 4, borderRadius: 8, padding: 10, marginTop: 10 },
  helperHeaderChip: { backgroundColor: '#e6f4ff', borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, borderWidth: 1, borderColor: '#91caff' },
  helperHeaderText: { color: '#0958d9', fontSize: 11, fontWeight: '700' },
  financeRow: { padding: 12, borderRadius: 8, marginBottom: 12, elevation: 1 },
  costLabel: { fontSize: 14, marginBottom: 2 },
  paymentType: { fontSize: 12, marginBottom: 2 },
  payBtn: { padding: 12, borderRadius: 8, alignItems: 'center', marginBottom: 12 },
  payBtnText: { color: '#fff', fontWeight: '700', fontSize: 14 },
  mapContainer: { padding: 12, borderRadius: 8, marginBottom: 12 },
  mapTitle: { fontWeight: '700', fontSize: 14, marginBottom: 8 },
  gpsPoint: { paddingVertical: 4, borderBottomWidth: 1 },
  gpsStatus: { fontSize: 12 },
  gpsTime: { fontSize: 10 },
  toolbar: { flexDirection: 'row', gap: 10, marginBottom: 14 },
  toolBtn: { paddingHorizontal: 16, paddingVertical: 10, borderRadius: 8, elevation: 1 },
  toolText: { fontSize: 14 },
  mediaRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 14 },
  thumb: { width: 80, height: 80, borderRadius: 8, backgroundColor: '#ddd' },
  videoTag: { padding: 8, backgroundColor: '#e6f7ff', borderRadius: 6 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  btn: { paddingHorizontal: 18, paddingVertical: 12, borderRadius: 10 },
  btnText: { color: '#fff', fontWeight: '700', fontSize: 14 },
  doneBlock: { padding: 20, borderRadius: 10, borderWidth: 1, alignItems: 'center' },
  doneText: { fontSize: 16, fontWeight: '600' },
  // Modal styles
  modalOverlay: {
    flex: 1, backgroundColor: 'rgba(0,0,0,0.5)',
    justifyContent: 'center', alignItems: 'center',
    padding: 24,
  },
  modalContent: {
    width: '100%', borderRadius: 14, padding: 20,
    shadowColor: '#000', shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.25, shadowRadius: 10, elevation: 10,
  },
  modalTitle: { fontSize: 18, fontWeight: '700', marginBottom: 4 },
  modalSubtitle: { fontSize: 13, marginBottom: 16 },
  modalInput: {
    borderWidth: 1, borderRadius: 10,
    padding: 12, fontSize: 15,
    minHeight: 100, marginBottom: 16,
  },
  modalButtons: { flexDirection: 'row', justifyContent: 'flex-end', gap: 10 },
  postponeBtn: { marginTop: 12, paddingVertical: 14, borderRadius: 10, borderWidth: 1.5, alignItems: 'center' },
  postponeBtnText: { fontSize: 14, fontWeight: '700' },
  presetRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 },
  presetChip: { paddingHorizontal: 12, paddingVertical: 6, borderRadius: 16, borderWidth: 1 },
  presetChipText: { fontSize: 12 },
  dateInput: { flex: 1, marginBottom: 12 },
  modalBtn: { paddingHorizontal: 20, paddingVertical: 10, borderRadius: 8 },
  modalBtnText: { fontSize: 14, fontWeight: '600' },
  modalBtnTextWhite: { color: '#fff', fontSize: 14, fontWeight: '700' },
  // Материалы
  section: { marginBottom: 16 },
  sectionTitle: { fontWeight: '700', fontSize: 15, marginBottom: 8 },
  subSectionTitle: { fontWeight: '600', fontSize: 13, marginBottom: 6 },
  emptyText: { fontSize: 13, fontStyle: 'italic' },
  materialCard: { borderRadius: 10, padding: 12, marginBottom: 8, elevation: 1 },
  materialCardHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 },
  materialCardTitle: { fontWeight: '700', fontSize: 14 },
  miniBadge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 10 },
  miniBadgeText: { color: '#fff', fontSize: 11, fontWeight: '600' },
  materialMaster: { fontSize: 12, marginBottom: 8 },
  materialItem: { paddingVertical: 6, borderBottomWidth: 1 },
  materialItemHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 },
  materialItemName: { fontSize: 13, fontWeight: '600', flex: 1 },
  sourceBadge: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 8, borderWidth: 1 },
  sourceBadgeText: { fontSize: 11, fontWeight: '700' },
  materialItemRow: { flexDirection: 'row', gap: 16, marginTop: 2 },
  materialQty: { fontSize: 12 },
  materialBarcode: { fontSize: 11 },
  receiveBtn: { marginTop: 10, padding: 10, borderRadius: 8, alignItems: 'center' },
  receiveBtnText: { color: '#fff', fontWeight: '700', fontSize: 14 },
  addZipBtn: { paddingHorizontal: 12, paddingVertical: 6, borderRadius: 14 },
  addZipBtnText: { color: '#fff', fontWeight: '700', fontSize: 12 },
  addZipItemBtn: { paddingHorizontal: 16, paddingVertical: 9, borderRadius: 8, alignItems: 'center', justifyContent: 'center' },
  // Отчёт об использовании
  usageOverlay: { flex: 1, justifyContent: 'center', padding: 16 },
  usageModal: { borderRadius: 14, padding: 16, maxHeight: '80%' },
  usageTitle: { fontSize: 17, fontWeight: '700', marginBottom: 4 },
  usageSubtitle: { fontSize: 12, marginBottom: 12 },
  usageItem: { paddingVertical: 10, borderBottomWidth: 1 },
  usageItemName: { fontSize: 14, fontWeight: '600' },
  usageItemMeta: { fontSize: 11, marginTop: 2 },
  usageRow: { flexDirection: 'row', gap: 24, marginTop: 8 },
  usageField: {},
  usageLabel: { fontSize: 11 },
  usageCounter: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 4 },
  usageCounterBtn: { width: 28, height: 28, borderRadius: 14, backgroundColor: '#f0f0f0', justifyContent: 'center', alignItems: 'center' },
  usageCounterBtnText: { fontSize: 18, fontWeight: '700', color: '#555' },
  usageCounterValue: { fontSize: 16, fontWeight: '700', minWidth: 24, textAlign: 'center' },
  usageReturnRow: { marginTop: 10 },
  usageReturnTypes: { flexDirection: 'row', gap: 8, marginTop: 6, flexWrap: 'wrap' },
  usageReturnType: { paddingHorizontal: 10, paddingVertical: 5, borderRadius: 14, borderWidth: 1 },
  usageReturnTypeText: { fontSize: 11, fontWeight: '600' },
  serialInput: { borderWidth: 1, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 8, fontSize: 13, marginTop: 6 },
  usageModalButtons: { flexDirection: 'row', justifyContent: 'flex-end', gap: 10, marginTop: 14 },
  usageCancelBtn: { paddingHorizontal: 18, paddingVertical: 9, borderRadius: 8, borderWidth: 1 },
  usageSubmitBtn: { paddingHorizontal: 18, paddingVertical: 9, borderRadius: 8 },
  usageSubmitText: { color: '#fff', fontWeight: '700', fontSize: 14 },
  // Комментарии
  commentItem: { borderRadius: 8, padding: 10, marginBottom: 6 },
  commentHeader: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 4 },
  commentAuthor: { fontWeight: '700', fontSize: 13 },
  commentTime: { fontSize: 10 },
  commentText: { fontSize: 14, lineHeight: 20 },
  commentInputRow: { flexDirection: 'row', alignItems: 'flex-end', marginTop: 8, gap: 8 },
  commentInput: { flex: 1, borderWidth: 1, borderRadius: 10, padding: 10, fontSize: 14, maxHeight: 80 },
  commentSendBtn: { width: 40, height: 40, borderRadius: 20, justifyContent: 'center', alignItems: 'center' },
  commentSendText: { color: '#fff', fontSize: 18, fontWeight: '700' },
});

export default OrderDetailScreen;
