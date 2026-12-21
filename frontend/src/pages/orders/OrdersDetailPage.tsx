import React, { useState, useEffect } from 'react';
import { Card, Typography, Spin, Tag, Space, Descriptions, Button, Divider, message, Modal, Select, Row, Col, Tabs, Input, InputNumber, List, Avatar, Table, Checkbox, Popconfirm, DatePicker, TimePicker, Alert, Upload, Image } from 'antd';
import { ArrowLeftOutlined, EditOutlined, PoweroffOutlined, PauseCircleOutlined, QuestionCircleOutlined, UndoOutlined, CheckOutlined, AimOutlined, EnvironmentOutlined, DollarOutlined, ToolOutlined, SendOutlined, PlusOutlined, MinusCircleOutlined, LinkOutlined, DisconnectOutlined, FileTextOutlined, CalendarOutlined, TeamOutlined, UserSwitchOutlined, ClockCircleOutlined } from '@ant-design/icons';
import { useNavigate, useParams } from 'react-router-dom';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { can } from '../../utils/access';
import type { Order, Master } from '../../types';
import MasterMap from '../../components/MasterMap';
import dayjs from 'dayjs';

const { Title, Text } = Typography;

const OrdersDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const isStaff = user?.role === 'admin' || user?.role === 'dispatcher';
  // Права на действия с заявкой (не только admin/dispatcher — инженер, начальник службы и др.)
  const canAssignOrder = isStaff || can(user, 'orders_assign');
  const canConfirmOrder = isStaff || can(user, 'orders_confirm');
  const canEditOrder = isStaff || can(user, 'orders_edit');
  const canManageHelpers = canEditOrder || can(user, 'orders_create');
  // Исполнитель (мастер/монтажник) — для него причина просрочки обязательна
  const isExecutor = user?.role === 'master' || user?.role === 'installer';
  const [order, setOrder] = useState<Order | null>(null);
  const [loading, setLoading] = useState(true);
  const [updating, setUpdating] = useState(false);
  const [masters, setMasters] = useState<Master[]>([]);
  const [allUsers, setAllUsers] = useState<any[]>([]);  // Все сотрудники для назначения
  const [assignModalOpen, setAssignModalOpen] = useState(false);
  const [selectedMasterId, setSelectedMasterId] = useState<number | null>(null);
  const [selectedUserId, setSelectedUserId] = useState<number | null>(null);
  const [helperModalOpen, setHelperModalOpen] = useState(false);
  const [selectedHelperIds, setSelectedHelperIds] = useState<number[]>([]);
  const [scheduledAt, setScheduledAt] = useState<string | null>(null);
  // Контроль заявки и перенос даты
  const [controlModalOpen, setControlModalOpen] = useState(false);
  const [controlReason, setControlReason] = useState('');
  const [controllerId, setControllerId] = useState<number | null>(null);
  const [controlSaving, setControlSaving] = useState(false);
  const [postponeModalOpen, setPostponeModalOpen] = useState(false);
  const [postponeDate, setPostponeDate] = useState<string | null>(null);
  const [postponeReason, setPostponeReason] = useState('');
  const [postponeSaving, setPostponeSaving] = useState(false);
  // Продление регламентного срока (SLA)
  const [slaModalOpen, setSlaModalOpen] = useState(false);
  const [slaHours, setSlaHours] = useState<number>(24);
  const [slaReason, setSlaReason] = useState('');
  const [slaSaving, setSlaSaving] = useState(false);
  const [availableFrom, setAvailableFrom] = useState<string>('09:00');
  const [availableTo, setAvailableTo] = useState<string>('18:00');
  const [gpsHistory, setGpsHistory] = useState<any>(null);
  const [gpsLoading, setGpsLoading] = useState(false);
  const [comments, setComments] = useState<any[]>([]);
  const [commentText, setCommentText] = useState('');
  const [commentsLoading, setCommentsLoading] = useState(false);
  // Закрытие заявки: описание работ + причина просрочки
  const [completeModalOpen, setCompleteModalOpen] = useState(false);
  const [completeNotes, setCompleteNotes] = useState('');
  const [completeLateReason, setCompleteLateReason] = useState('');
  const [materialModalOpen, setMaterialModalOpen] = useState(false);
  const [inventoryItems, setInventoryItems] = useState<any[]>([]);
  const [inventorySearch, setInventorySearch] = useState('');
  const [inventoryLoading, setInventoryLoading] = useState(false);
  const [materialForm, setMaterialForm] = useState<Record<number, { qty: number; needReturn: boolean; oldDesc: string; oldSerial: string; serials: string }>>({});
  const [materialSaving, setMaterialSaving] = useState(false);
  // Объединение заявок
  const [linkModalOpen, setLinkModalOpen] = useState(false);
  const [linkSearchText, setLinkSearchText] = useState('');
  const [linkSearchResults, setLinkSearchResults] = useState<any[]>([]);
  const [selectedLinkIds, setSelectedLinkIds] = useState<number[]>([]);
  // Сметы / КП
  const [estimates, setEstimates] = useState<any[]>([]);
  const [estimatesLoading, setEstimatesLoading] = useState(false);
  const [createEstimateModalOpen, setCreateEstimateModalOpen] = useState(false);
  const [linkEstimateModalOpen, setLinkEstimateModalOpen] = useState(false);
  const [allEstimates, setAllEstimates] = useState<any[]>([]);
  const [estimateForm, setEstimateForm] = useState({
    name: '', discount: 0, commission: 0, dealer_fee: 0,
    unexpected_costs: 0, delivery_type: 'client', delivery_cost: 0,
    tax_type: 'usn', tax_rate: 6, note: '',
    employee: '', employee_phone: '',
  });
  const [estimateItems, setEstimateItems] = useState<any[]>([]);
  const [createEstimateSaving, setCreateEstimateSaving] = useState(false);

  useEffect(() => {
    fetchOrder();
    fetchAssignableUsers();
  }, [id]);

  useEffect(() => {
    if (order) {
      fetchComments();
      fetchEstimates();
    }
  }, [order?.id]);

  const fetchEstimates = async () => {
    if (!order) return;
    setEstimatesLoading(true);
    try {
      const res = await api.get(`/estimates/?order=${order.id}&page_size=50`);
      setEstimates(res.data.results || res.data);
    } catch (e) { /* ignore */ }
    finally { setEstimatesLoading(false); }
  };

  const fetchAssignableUsers = async () => {
    if (!canAssignOrder) return;
    try {
      // Загружаем и мастеров, и всех пользователей
      const [mastersRes, usersRes] = await Promise.all([
        api.get('/masters/?page_size=100'),
        api.get('/users/?page_size=200'),
      ]);
      setMasters(mastersRes.data.results || mastersRes.data || []);
      setAllUsers(usersRes.data.results || usersRes.data || []);
    } catch (error) {
      console.error('Ошибка загрузки:', error);
    }
  };

  const fetchOrder = async () => {
    setLoading(true);
    try {
      const response = await api.get(`/orders/${id}/`);
      setOrder(response.data);
    } catch (error) {
      message.error('Ошибка загрузки заявки');
      navigate('/orders');
    } finally {
      setLoading(false);
    }
  };

  // Загрузка фото подписанного акта выполненных работ
  const [uploadingAct, setUploadingAct] = useState(false);
  const handleUploadAct = async (file: File) => {
    if (!order) return;
    setUploadingAct(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('order_id', String(order.id));
      fd.append('file_type', 'act');
      await api.post('/order-media/upload/', fd, { headers: { 'Content-Type': 'multipart/form-data' } });
      message.success('Фото акта загружено');
      fetchOrder();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось загрузить акт');
    } finally {
      setUploadingAct(false);
    }
  };

  const handleStatusChange = async (newStatus: string, notes?: string, extra?: Record<string, any>) => {
    if (!order) return;
    setUpdating(true);
    try {
      const response = await api.patch(`/orders/${order.id}/`, {
        status: newStatus,
        notes: notes || '',
        ...(extra || {}),
      });
      setOrder(response.data);
      message.success(`Статус изменён: ${newStatus}`);
    } catch (error: any) {
      message.error(error?.response?.data?.error || 'Ошибка изменения статуса');
    } finally {
      setUpdating(false);
    }
  };

  const openControlModal = () => {
    setControlReason('');
    setControllerId(user?.id ?? null);
    setControlModalOpen(true);
  };

  const handleSetControl = async () => {
    if (!order) return;
    if (!controlReason.trim()) {
      message.warning('Укажите, что контролируем');
      return;
    }
    setControlSaving(true);
    try {
      const res = await api.post(`/orders/${order.id}/set_control/`, {
        reason: controlReason.trim(),
        controller_id: controllerId || undefined,
      });
      setOrder(res.data);
      setControlModalOpen(false);
      message.success('Заявка поставлена на контроль');
    } catch (error: any) {
      message.error(error?.response?.data?.error || 'Ошибка постановки на контроль');
    } finally {
      setControlSaving(false);
    }
  };

  const handleRemoveControl = async () => {
    if (!order) return;
    setUpdating(true);
    try {
      const res = await api.post(`/orders/${order.id}/remove_control/`, {});
      setOrder(res.data);
      message.success('Заявка снята с контроля');
    } catch (error: any) {
      message.error(error?.response?.data?.error || 'Ошибка');
    } finally {
      setUpdating(false);
    }
  };

  const openPostponeModal = () => {
    setPostponeDate(order?.scheduled_at || null);
    setPostponeReason('');
    setPostponeModalOpen(true);
  };

  const handleExtendSla = async () => {
    if (!order) return;
    if (!slaHours || slaHours <= 0) {
      message.warning('Укажите количество рабочих часов');
      return;
    }
    if (!slaReason.trim()) {
      message.warning('Укажите причину продления срока');
      return;
    }
    setSlaSaving(true);
    try {
      const res = await api.post(`/orders/${order.id}/extend_sla/`, {
        hours: slaHours,
        reason: slaReason.trim(),
      });
      setOrder(res.data);
      setSlaModalOpen(false);
      setSlaReason('');
      message.success('Регламентный срок продлён');
    } catch (error: any) {
      message.error(error?.response?.data?.error || 'Ошибка продления срока');
    } finally {
      setSlaSaving(false);
    }
  };

  const handlePostpone = async () => {
    if (!order) return;
    if (!postponeDate) {
      message.warning('Выберите новую дату');
      return;
    }
    if (!postponeReason.trim()) {
      message.warning('Укажите причину переноса');
      return;
    }
    setPostponeSaving(true);
    try {
      const res = await api.post(`/orders/${order.id}/postpone/`, {
        scheduled_at: postponeDate,
        reason: postponeReason.trim(),
      });
      setOrder(res.data);
      setPostponeModalOpen(false);
      message.success('Заявка перенесена');
    } catch (error: any) {
      message.error(error?.response?.data?.error || 'Ошибка переноса');
    } finally {
      setPostponeSaving(false);
    }
  };

  const handleReceivePayment = async () => {
    const amount = prompt('Сумма оплаты (₽):', String(order?.cost || ''));
    if (!amount || !Number(amount)) return;
    const method = prompt('Способ оплаты: cash/card/transfer/online', 'cash') || 'cash';
    setUpdating(true);
    try {
      await api.post(`/orders/${order!.id}/receive_payment/`, { amount: Number(amount), payment_method: method });
      message.success('Оплата принята');
      fetchOrder();
    } catch (e: any) { message.error(e?.response?.data?.error || 'Ошибка'); }
    finally { setUpdating(false); }
  };

  const handleSubmitCash = async () => {
    setUpdating(true);
    try {
      await api.post(`/orders/${order!.id}/submit_cash/`);
      message.success('Наличные сданы в кассу');
      fetchOrder();
    } catch (e: any) { message.error(e?.response?.data?.error || 'Ошибка'); }
    finally { setUpdating(false); }
  };

  const handleAssignMaster = async () => {
    if (!order) return;
    const payload: any = {};
    if (selectedUserId) {
      payload.user_id = selectedUserId;
    } else if (selectedMasterId) {
      payload.master_id = selectedMasterId;
    } else {
      message.warning('Выберите сотрудника');
      return;
    }
    setUpdating(true);
    try {
      const response = await api.post(`/orders/${order.id}/assign/`, {
        ...payload,
        scheduled_at: scheduledAt || undefined,
        client_available_from: availableFrom,
        client_available_to: availableTo,
      });
      setOrder(response.data);
      setAssignModalOpen(false);
      setSelectedMasterId(null);
      setSelectedUserId(null);
      setScheduledAt(null);
      setAvailableFrom('09:00');
      setAvailableTo('18:00');
      message.success('Сотрудник назначен');
    } catch (error) {
      message.error('Ошибка назначения');
    } finally {
      setUpdating(false);
    }
  };

  const openHelpersModal = () => {
    setSelectedHelperIds((order?.helpers || []).map((h: any) => h.id));
    setHelperModalOpen(true);
  };

  const handleSaveHelpers = async () => {
    if (!order) return;
    setUpdating(true);
    try {
      await api.post(`/orders/${order.id}/helpers/`, { helper_ids: selectedHelperIds });
      await fetchOrder();
      setHelperModalOpen(false);
      message.success('Помощники обновлены');
    } catch (error: any) {
      message.error(error?.response?.data?.error || 'Ошибка сохранения помощников');
    } finally {
      setUpdating(false);
    }
  };

  const handleNotifyMaster = async () => {
    if (!order) return;
    Modal.confirm({
      title: 'Отправить уведомление',
      content: `Мастер ${order.master_info?.full_name || ''} получит push-уведомление о заявке #${order.number}. Отправить?`,
      okText: '📣 Отправить',
      cancelText: 'Отмена',
      onOk: async () => {
        try {
          await api.post(`/orders/${order.id}/notify_master/`);
          message.success(`Уведомление отправлено мастеру`);
        } catch (e: any) {
          message.error(e?.response?.data?.error || 'Ошибка');
        }
      },
    });
  };

  const searchOrdersForLink = async (text: string) => {
    setLinkSearchText(text);
    if (text.length < 2) { setLinkSearchResults([]); return; }
    try {
      const res = await api.get(`/orders/?search=${text}&page_size=20`);
      const all = res.data.results || res.data || [];
      // Исключаем текущую и уже привязанные
      setLinkSearchResults(all.filter((o: any) => o.id !== order?.id && !o.parent_order));
    } catch {}
  };

  const handleLinkOrders = async () => {
    if (!order || selectedLinkIds.length === 0) return;
    try {
      const res = await api.post(`/orders/${order.id}/link_orders/`, { child_ids: selectedLinkIds });
      message.success(`Объединено заявок: ${res.data.linked_count}`);
      setLinkModalOpen(false);
      setSelectedLinkIds([]);
      setLinkSearchText('');
      fetchOrder();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка');
    }
  };

  const handleUnlinkOrders = async () => {
    if (!order) return;
    Modal.confirm({
      title: 'Разъединить заявки',
      content: `Все дочерние заявки будут отвязаны от #${order.number}. Продолжить?`,
      onOk: async () => {
        try {
          const res = await api.post(`/orders/${order.id}/unlink_orders/`);
          message.success(`Отвязано заявок: ${res.data.unlinked_count}`);
          fetchOrder();
        } catch (e: any) {
          message.error(e?.response?.data?.error || 'Ошибка');
        }
      },
    });
  };

  const openAssignModal = () => {
    setSelectedMasterId(null);
    setSelectedUserId(null);
    setScheduledAt(order?.scheduled_at || null);
    setAssignModalOpen(true);
  };

  const handleRework = () => {
    const notes = prompt('Опишите причину возврата в работу (что нужно доделать):');
    if (!notes || !notes.trim()) {
      message.warning('Необходимо указать причину возврата');
      return;
    }
    handleStatusChange('in_progress', notes);
  };

  const fetchComments = async () => {
    if (!order) return;
    setCommentsLoading(true);
    try {
      const res = await api.get(`/orders/${order.id}/comments/`);
      setComments(res.data);
    } catch (e) { /* ignore */ }
    finally { setCommentsLoading(false); }
  };

  const handleSendComment = async () => {
    if (!order || !commentText.trim()) return;
    try {
      await api.post(`/orders/${order.id}/comments/`, { text: commentText.trim() });
      setCommentText('');
      fetchComments();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка отправки');
    }
  };

  const openMaterialModal = async () => {
    setMaterialModalOpen(true);
    setMaterialForm({});
    setInventorySearch('');
    fetchInventory('');
  };

  const fetchInventory = async (search: string) => {
    setInventoryLoading(true);
    try {
      const params = new URLSearchParams({ page_size: '500', status: 'in_stock' });
      if (search.trim()) params.append('search', search.trim());
      const res = await api.get(`/inventory/?${params.toString()}`);
      setInventoryItems(res.data.results || res.data || []);
    } catch (e) {
      setInventoryItems([]);
    } finally {
      setInventoryLoading(false);
    }
  };

  const handleIssueMaterials = async () => {
    if (!order) return;
    const items = Object.entries(materialForm)
      .filter(([, v]) => v.qty > 0)
      .map(([invId, v]) => ({
        inventory_item_id: parseInt(invId),
        quantity_issued: v.qty,
        source: v.source || 'warehouse',
        serials: (v.serials || '').split(/[,\n;]/).map((s: string) => s.trim()).filter(Boolean),
        need_return_old: v.needReturn,
        old_item_description: v.oldDesc,
        old_item_serial: v.oldSerial || '',
      }));
    if (items.length === 0) { message.warning('Выберите хотя бы один материал'); return; }

    // Ищем мастера — либо назначенный, либо текущий сотрудник
    let masterId = order.master?.id;
    if (!masterId) {
      try {
        const usersRes = await api.get('/masters/?page_size=100');
        const mastersList = usersRes.data.results || usersRes.data || [];
        // Ищем мастера текущего пользователя
        const me = mastersList.find((m: any) => m.user?.id === user?.id);
        if (me) masterId = me.id;
      } catch (e) { /* ignore */ }
    }
    if (!masterId) { message.warning('У заявки нет исполнителя. Сначала назначьте сотрудника.'); return; }

    setMaterialSaving(true);
    try {
      await api.post('/issue-orders/', {
        order_id: order.id,
        master_id: masterId,
        notes: `Выдача материалов по заявке #${order.number}`,
        items,
      });
      message.success('Материалы выданы!');
      setMaterialModalOpen(false);
      fetchOrder();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка выдачи материалов');
    } finally {
      setMaterialSaving(false);
    }
  };

  const fetchGpsHistory = async () => {
    if (!order) return;
    setGpsLoading(true);
    try {
      const response = await api.get(`/orders/${order.id}/gps_history/`);
      setGpsHistory(response.data);
    } catch (error) {
      setGpsHistory(null);
    } finally {
      setGpsLoading(false);
    }
  };

  const handleCreateEstimate = async () => {
    if (!order || !estimateForm.name.trim()) {
      message.warning('Введите название сметы');
      return;
    }
    setCreateEstimateSaving(true);
    try {
      // Создаём смету
      const res = await api.post('/estimates/', {
        ...estimateForm,
        client_id: order.client?.id,
        order_id: order.id,
        status: 'draft',
      });
      const estimateId = res.data.id;
      // Добавляем позиции, если есть
      for (const item of estimateItems) {
        await api.post(`/estimates/${estimateId}/add_item/`, item);
      }
      message.success('Смета создана и привязана к заявке');
      setCreateEstimateModalOpen(false);
      setEstimateForm({ name: '', discount: 0, commission: 0, dealer_fee: 0, unexpected_costs: 0, delivery_type: 'client', delivery_cost: 0, tax_type: 'usn', tax_rate: 6, note: '', employee: '', employee_phone: '' });
      setEstimateItems([]);
      fetchEstimates();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка создания сметы');
    } finally {
      setCreateEstimateSaving(false);
    }
  };

  const handleLinkEstimate = async () => {
    if (!order || selectedLinkIds.length === 0) return;
    try {
      for (const estId of selectedLinkIds) {
        await api.patch(`/estimates/${estId}/`, { order: order.id });
      }
      message.success(`Привязано смет: ${selectedLinkIds.length}`);
      setLinkEstimateModalOpen(false);
      setSelectedLinkIds([]);
      fetchEstimates();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка привязки сметы');
    }
  };

  const handleUnlinkEstimate = async (estimateId: number) => {
    try {
      await api.patch(`/estimates/${estimateId}/`, { order: null });
      message.success('Смета отвязана');
      fetchEstimates();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка');
    }
  };

  const openCreateEstimateModal = () => {
    setEstimateForm({
      name: `Смета по заявке #${order?.number || ''}`,
      discount: 0, commission: 0, dealer_fee: 0,
      unexpected_costs: 0, delivery_type: 'client', delivery_cost: 0,
      tax_type: 'usn', tax_rate: 6, note: '',
      employee: '', employee_phone: '',
    });
    setEstimateItems([]);
    setCreateEstimateModalOpen(true);
  };

  const openLinkEstimateModal = async () => {
    setSelectedLinkIds([]);
    try {
      const res = await api.get('/estimates/?page_size=50&status=draft');
      const all = res.data.results || res.data;
      // Исключаем уже привязанные к этой заявке
      setAllEstimates(all.filter((e: any) => !e.order || e.order !== order?.id));
    } catch (e) { setAllEstimates([]); }
    setLinkEstimateModalOpen(true);
  };

  const addEstimateItem = () => {
    setEstimateItems(prev => [...prev, {
      item_type: 'custom_service',
      name: '', unit: 'шт', quantity: 1, cost_price: 0, sale_price: 0, discount: 0,
    }]);
  };

  const handleConfirm = async () => {
    if (!order) return;
    setUpdating(true);
    try {
      const response = await api.post(`/orders/${order.id}/confirm/`, { notes: 'Заявка подтверждена' });
      setOrder(response.data);
      message.success('Заявка подтверждена');
    } catch (error: any) {
      message.error(error?.response?.data?.error || 'Ошибка подтверждения');
    } finally {
      setUpdating(false);
    }
  };
  const handleAccept = () => handleStatusChange('accepted', 'Заявка принята');
  const handleStart = () => handleStatusChange('in_progress', 'Начато выполнение');
  const handleComplete = () => {
    setCompleteNotes('');
    setCompleteLateReason(order?.late_reason || '');
    setCompleteModalOpen(true);
  };

  const submitComplete = async () => {
    if (!completeNotes.trim()) {
      message.warning('Опишите, что сделано по заявке');
      return;
    }
    const overdue = order?.sla_state === 'overdue';
    // Причину просрочки требует только исполнитель (мастер/монтажник)
    if (overdue && isExecutor && !completeLateReason.trim()) {
      message.warning('Укажите причину просрочки');
      return;
    }
    setCompleteModalOpen(false);
    await handleStatusChange('completed', completeNotes, {
      ...(completeLateReason.trim() ? { late_reason: completeLateReason.trim() } : {}),
    });
  };
  const handleCancel = () => handleStatusChange('cancelled', 'Заявка отменена');
  const handlePause = () => {
    const notes = prompt('Укажите причину паузы (обязательно):');
    if (notes) handleStatusChange('paused', notes);
  };
  const handleNeedHelp = () => {
    const notes = prompt('Опишите, какая помощь требуется:');
    if (notes) handleStatusChange('need_help', notes);
  };

  if (loading) {
    return (
      <div style={{ textAlign: 'center', padding: 40 }}>
        <Spin size="large" />
      </div>
    );
  }

  if (!order) {
    return null;
  }

  const getStatusLabel = (status: string) => {
    const labels: Record<string, string> = {
      new: 'Новая', assigned: 'Назначена', accepted: 'Принята',
      in_progress: 'В работе', paused: 'На паузе', need_help: 'Требуется помощь',
      completed: 'Выполнена', confirmed: 'Подтверждена', cancelled: 'Отменена',
    };
    return labels[status] || status;
  };

  const getStatusColor = (status: string) => {
    const colors: Record<string, string> = {
      new: 'blue', assigned: 'purple', accepted: 'cyan',
      in_progress: 'orange', paused: 'gold', need_help: 'red',
      completed: 'green', confirmed: 'green', cancelled: 'default',
    };
    return colors[status] || 'default';
  };

  const getTypeColor = (type: string) => {
    const colors: Record<string, string> = {
      repair: 'blue',
      connection: 'purple',
      sale: 'green',
    };
    return colors[type] || 'default';
  };

  const priorities: Record<string, string> = {
    low: 'Низкий',
    medium: 'Средний',
    high: 'Высокий',
    urgent: 'Срочный',
  };

  const statusLabels: Record<string, string> = {
    new: 'Новая', assigned: 'Назначена', accepted: 'Принята',
    in_progress: 'В работе', paused: 'На паузе', need_help: 'Нужна помощь',
    completed: 'Выполнена', confirmed: 'Подтверждена', cancelled: 'Отменена',
  };

  const formatDateTime = (dateString: string | null) => {
    if (!dateString) return '-';
    return new Date(dateString).toLocaleString('ru-RU', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  };

  return (
    <Card>
      <Space style={{ marginBottom: 16 }}>
        <Button
          icon={<ArrowLeftOutlined />}
          onClick={() => navigate('/orders')}
        >
          Назад
        </Button>
        <Title level={3} style={{ margin: 0 }}>
          Заявка #{order.number}
        </Title>
      </Space>

      <Descriptions bordered column={3} size="small">
        <Descriptions.Item label="Статус" span={1}>
          <Tag color={getStatusColor(order.status)}>
            {getStatusLabel(order.status)}
          </Tag>
        </Descriptions.Item>
        <Descriptions.Item label="Тип" span={1}>
          <Tag color={getTypeColor(order.order_type)}>
            {order.order_type === 'repair' ? 'Ремонт' : order.order_type === 'connection' ? 'Подключение' : 'Продажа'}
          </Tag>
        </Descriptions.Item>
        <Descriptions.Item label="Приоритет" span={1}>
          <Text>
            {priorities[order.priority] || order.priority}
          </Text>
        </Descriptions.Item>
      </Descriptions>

      <Divider />

      {order.is_on_control && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message={`🟡 Заявка на контроле${order.controller_name ? ` — контролирует ${order.controller_name}` : ''}`}
          description={(
            <div>
              <div style={{ whiteSpace: 'pre-wrap' }}>{order.control_reason || '—'}</div>
              <div style={{ fontSize: 12, color: '#8c6d1f', marginTop: 4 }}>
                Поставил: {order.control_by_name || '—'}
                {order.control_at ? `, ${dayjs(order.control_at).format('DD.MM.YYYY HH:mm')}` : ''}
              </div>
            </div>
          )}
          action={(
            <Button size="small" onClick={handleRemoveControl} loading={updating}>
              Снять с контроля
            </Button>
          )}
        />
      )}

      {order.postpone_reason && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message={`📅 Перенесена на ${order.scheduled_at ? dayjs(order.scheduled_at).format('DD.MM.YYYY HH:mm') : '—'}`}
          description={
            `Причина: ${order.postpone_reason}` +
            (order.postponed_by_name ? ` (${order.postponed_by_name})` : '')
          }
        />
      )}

      {/* ── Документы: договор и акт выполненных работ ── */}
      {order.contract_required && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message="📝 Нужно заключить договор"
          description={
            <div style={{ whiteSpace: 'pre-wrap' }}>
              {order.contract_note || 'Комментарий по договору не указан'}
            </div>
          }
        />
      )}

      {order.act_required && (
        <Alert
          type={order.has_act ? 'success' : 'warning'}
          showIcon
          style={{ marginBottom: 16 }}
          message={order.has_act
            ? '📄 Акт выполненных работ загружен'
            : '📄 Нужно подписать акт выполненных работ'}
          description={(
            <div>
              {!order.has_act && (
                <div style={{ marginBottom: 8 }}>
                  Мастер должен загрузить фото подписанного акта — без этого заявку нельзя закрыть.
                </div>
              )}
              {((order as any).act_media || []).length > 0 && (
                <Space wrap>
                  {((order as any).act_media || []).map((m: any) => (
                    <div key={m.id} style={{ textAlign: 'center' }}>
                      <Image src={m.file} width={110} style={{ borderRadius: 6, border: '1px solid #eee' }} />
                      <div style={{ fontSize: 11, color: '#888' }}>
                        {m.uploaded_at ? dayjs(m.uploaded_at).format('DD.MM.YYYY HH:mm') : ''}
                      </div>
                    </div>
                  ))}
                </Space>
              )}
              {canEditOrder && (
                <div style={{ marginTop: 8 }}>
                  <Upload
                    accept="image/*"
                    showUploadList={false}
                    beforeUpload={(file) => { handleUploadAct(file as File); return false; }}
                  >
                    <Button size="small" loading={uploadingAct}>
                      {order.has_act ? 'Загрузить ещё' : 'Загрузить фото акта'}
                    </Button>
                  </Upload>
                </div>
              )}
            </div>
          )}
        />
      )}

      <Descriptions title="Информация о заявке" column={2} size="small">
        <Descriptions.Item label="Номер">{order.number}</Descriptions.Item>
        <Descriptions.Item label="Клиент">
          {order.client?.id ? (
            <a onClick={() => navigate(`/clients/${order.client.id}`)} style={{ cursor: 'pointer', textDecoration: 'underline', color: '#1677ff' }}>
              {order.client_info?.full_name || '—'}
            </a>
          ) : (order.client_info?.full_name || '—')}
        </Descriptions.Item>
        <Descriptions.Item label="Телефон клиента">{order.client_info?.phone || '-'}</Descriptions.Item>
        <Descriptions.Item label="Адрес">{order.address}</Descriptions.Item>
        {order.entrance_info && (
          <>
            <Descriptions.Item label="🚪 Подъезд">
              <a
                onClick={() => navigate(`/entrances/${order.entrance_info!.id}`)}
                style={{ cursor: 'pointer', textDecoration: 'underline', color: '#1677ff' }}
              >
                №{order.entrance_info.number}
              </a>
              {order.entrance_info.management_company
                ? <Tag style={{ marginLeft: 8 }}>{order.entrance_info.management_company}</Tag>
                : null}
            </Descriptions.Item>
            <Descriptions.Item label="Старший по подъезду">
              {order.entrance_info.contact_name || order.entrance_info.contact_phone
                ? `${order.entrance_info.contact_name || '—'}${order.entrance_info.contact_phone ? `, ${order.entrance_info.contact_phone}` : ''}`
                : '—'}
            </Descriptions.Item>
          </>
        )}
        {/* Умный домофон: IP и коды */}
        {(order.entrance_ip || order.entrance_access_code || order.entrance_programming_code) && (
          <>
            <Descriptions.Item label="🔌 IP панели">
              {order.entrance_ip ? <Tag color="blue">{order.entrance_ip}</Tag> : '—'}
            </Descriptions.Item>
            <Descriptions.Item label="🔑 Код доступа">
              {order.entrance_access_code ? <Tag color="green">{order.entrance_access_code}</Tag> : '—'}
            </Descriptions.Item>
            <Descriptions.Item label="⚙️ Код программирования">
              {order.entrance_programming_code ? <Tag color="orange">{order.entrance_programming_code}</Tag> : '—'}
            </Descriptions.Item>
          </>
        )}
        <Descriptions.Item label="Район">{order.region_info?.name || '-'}</Descriptions.Item>
        <Descriptions.Item label="Исполнитель">
          <Space>
            <span>{order.master_info?.full_name || 'Не назначен'}</span>
            {order.master_info && canAssignOrder && (
              <Button
                size="small"
                type="primary"
                ghost
                icon={<SendOutlined />}
                onClick={handleNotifyMaster}
              >
                Уведомить
              </Button>
            )}
          </Space>
        </Descriptions.Item>
        <Descriptions.Item label="👥 Помощники">
          <Space wrap>
            {(order.helpers && order.helpers.length > 0)
              ? order.helpers.map((h: any) => <Tag key={h.id} color="blue">{h.full_name}</Tag>)
              : <span>—</span>}
            {canManageHelpers && (
              <Button size="small" onClick={openHelpersModal}>Изменить</Button>
            )}
          </Space>
        </Descriptions.Item>
        <Descriptions.Item label="Описание">{order.description}</Descriptions.Item>
        <Descriptions.Item label="Источник заявки">
          {(() => {
            const src = (order as any).order_source;
            const label = (order as any).order_source_display || '—';
            const color = src === 'uk' ? 'purple' : src === 'entrance' ? 'orange' : 'blue';
            const icon = src === 'uk' ? '🏢' : src === 'entrance' ? '🚪' : '🏠';
            return <Tag color={color}>{icon} {label}</Tag>;
          })()}
        </Descriptions.Item>
        {order.contract_required && (
          <Descriptions.Item label="Договор" span={2}>
            <Tag color="blue">Заключить договор</Tag>
            {order.contract_note ? <span style={{ marginLeft: 8 }}>{order.contract_note}</span> : null}
          </Descriptions.Item>
        )}
        {order.act_required && (
          <Descriptions.Item label="Акт вып. работ" span={2}>
            {order.has_act
              ? <Tag color="green">Загружен ({((order as any).act_media || []).length})</Tag>
              : <Tag color="red">Не загружен</Tag>}
          </Descriptions.Item>
        )}
        {order.cost != null && <Descriptions.Item label="Стоимость">{order.cost} ₽</Descriptions.Item>}
        {order.payment_type && <Descriptions.Item label="Тип оплаты">{order.payment_type_display}</Descriptions.Item>}
        {order.photo_report_required && <Descriptions.Item label="Фотоотчёт"><Tag color="orange">Требуется</Tag></Descriptions.Item>}
        {order.deadline && <Descriptions.Item label="Срок">{new Date(order.deadline).toLocaleDateString('ru-RU')}</Descriptions.Item>}
        {order.sla_due_at && (
          <Descriptions.Item label="Срок по регламенту">
            {(() => {
              const state = order.sla_state || 'none';
              const colors: Record<string, string> = {
                ok: 'green', warning: 'orange', overdue: 'red',
                done: 'green', done_late: 'volcano', cancelled: 'default', none: 'default',
              };
              const labels: Record<string, string> = {
                ok: 'в работе', warning: 'мало времени', overdue: 'просрочена',
                done: 'в срок', done_late: 'с опозданием', cancelled: 'отменена', none: '—',
              };
              const left = order.sla_left_hours;
              const closed = ['completed', 'confirmed', 'cancelled'].includes(order.status);
              return (
                <Space size={6} wrap>
                  <span>{new Date(order.sla_due_at).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}</span>
                  <Tag color={colors[state]}>{labels[state]}</Tag>
                  {left != null && (
                    <Text type={left < 0 ? 'danger' : 'secondary'} style={{ fontSize: 12 }}>
                      {left > 0 ? `осталось ${left} раб. ч` : `просрочка ${Math.abs(left)} раб. ч`}
                    </Text>
                  )}
                  {order.sla_hours != null && (
                    <Text type="secondary" style={{ fontSize: 12 }}>норматив {order.sla_hours} раб. ч</Text>
                  )}
                  {canEditOrder && !closed && (
                    <Button
                      size="small"
                      icon={<ClockCircleOutlined />}
                      onClick={() => {
                        setSlaHours(24);
                        setSlaReason('');
                        setSlaModalOpen(true);
                      }}
                    >
                      Продлить срок
                    </Button>
                  )}
                </Space>
              );
            })()}
          </Descriptions.Item>
        )}
      </Descriptions>

      {/* Объединённые заявки */}
      {canEditOrder && (
        <>
          <Divider />
          <Space>
            <Text strong>🔗 Объединённые заявки:</Text>
            <Button size="small" icon={<LinkOutlined />} onClick={() => { setSelectedLinkIds([]); setLinkSearchText(''); setLinkSearchResults([]); setLinkModalOpen(true); }}>Объединить</Button>
            {order.linked_orders && order.linked_orders.length > 0 && (
              <Button size="small" icon={<DisconnectOutlined />} danger onClick={handleUnlinkOrders}>Разъединить</Button>
            )}
          </Space>
          {order.linked_orders && order.linked_orders.length > 0 ? (
            <Table
              size="small"
              pagination={false}
              style={{ marginTop: 8 }}
              dataSource={order.linked_orders}
              rowKey="id"
              columns={[
                { title: 'Номер', dataIndex: 'number', key: 'number', render: (v: string, r: any) => <a onClick={() => navigate(`/orders/${r.id}`)}>{v}</a> },
                { title: 'Адрес', dataIndex: 'address', key: 'address' },
                { title: 'Статус', dataIndex: 'status', key: 'status', render: (s: string) => <Tag>{statusLabels[s] || s}</Tag> },
              ]}
            />
          ) : (
            <Text type="secondary" style={{ marginLeft: 8 }}>Нет</Text>
          )}
          {order.parent_order && (
            <div style={{ marginTop: 4 }}>
              <Text type="secondary">↳ Входит в заявку: </Text>
              <a onClick={() => order.parent_order && navigate(`/orders/${order.parent_order.id}`)}>
                #{order.parent_order.number}
              </a>
            </div>
          )}
        </>
      )}

      {/* Диалог / комментарии внутри заявки */}
      <Divider />
      <Title level={5}>💬 Обсуждение заявки</Title>
      <div style={{ maxHeight: 400, overflowY: 'auto', marginBottom: 12, background: '#fafafa', borderRadius: 8, padding: 12 }}>
        {commentsLoading ? (
          <Spin size="small" />
        ) : comments.length === 0 ? (
          <Text type="secondary">Пока нет комментариев. Начните обсуждение.</Text>
        ) : (
          <List
            dataSource={comments}
            renderItem={(c: any) => (
              <List.Item style={{ padding: '8px 0', borderBottom: '1px solid #f0f0f0' }}>
                <List.Item.Meta
                  avatar={<Avatar style={{ backgroundColor: c.event_type === 'status_changed' ? '#1677ff' : '#52c41a' }}>{c.author_name?.[0]?.toUpperCase()}</Avatar>}
                  title={
                    <Space>
                      <Text strong>{c.author_name}</Text>
                      <Text type="secondary" style={{ fontSize: 11 }}>{new Date(c.created_at).toLocaleString('ru-RU')}</Text>
                      {c.event_type !== 'comment' && <Tag color="blue" style={{ fontSize: 10 }}>{c.event_type}</Tag>}
                    </Space>
                  }
                  description={<Text style={{ whiteSpace: 'pre-wrap' }}>{c.text}</Text>}
                />
              </List.Item>
            )}
          />
        )}
      </div>
      <Space.Compact style={{ width: '100%' }}>
        <Input
          placeholder="Напишите комментарий..."
          value={commentText}
          onChange={(e) => setCommentText(e.target.value)}
          onPressEnter={handleSendComment}
        />
        <Button type="primary" icon={<SendOutlined />} onClick={handleSendComment} loading={commentsLoading}>
          Отправить
        </Button>
      </Space.Compact>

      {/* Материалы со склада */}
      <Divider />
      <Space style={{ marginBottom: 8 }}>
        <Title level={5} style={{ margin: 0 }}>📦 Материалы со склада</Title>
        <Button type="primary" size="small" icon={<PlusOutlined />} onClick={openMaterialModal}>
          Выдать материалы
        </Button>
      </Space>
      {order.issue_orders && order.issue_orders.length > 0 ? (
        order.issue_orders.map((io: any) => (
          <Card key={io.id} size="small" style={{ marginBottom: 8 }} title={
            <Space>
              <Text strong>Ордер №{io.id}</Text>
              <Tag>{io.status_display}</Tag>
              <Text type="secondary">{io.master_name} · {new Date(io.issued_at).toLocaleDateString('ru-RU')}</Text>
            </Space>
          }>
            <Table
              dataSource={io.items}
              rowKey="id"
              size="small"
              pagination={false}
              columns={[
                { title: 'Материал', dataIndex: 'item_name', key: 'item_name' },
                { title: 'Штрихкод', dataIndex: 'barcode', key: 'barcode', render: (v: string) => v || '—' },
                { title: 'Серийники (выдано)', dataIndex: 'issued_serials', key: 'serials_out', render: (v: string[]) => v && v.length > 0 ? v.map(s => <Tag key={s} color="blue">{s}</Tag>) : '—' },
                { title: 'Серийники (возврат)', dataIndex: 'returned_serials', key: 'serials_in', render: (v: string[]) => v && v.length > 0 ? v.map(s => <Tag key={s} color="orange">{s}</Tag>) : '—' },
                { title: 'Выдано', dataIndex: 'quantity_issued', key: 'quantity_issued' },
                { title: 'Исп.', dataIndex: 'quantity_used', key: 'quantity_used' },
                { title: 'Возвр.', dataIndex: 'quantity_returned', key: 'quantity_returned' },
                { title: 'Остаток', dataIndex: 'remaining', key: 'remaining', render: (v: number) => v > 0 ? <Tag color="orange">{v}</Tag> : <Tag color="green">0</Tag> },
                { title: 'Возврат старого', dataIndex: 'old_item_description', key: 'old', render: (v: string, r: any) => r.need_return_old ? (r.old_item_returned ? <Tag color="green">✓ {v}</Tag> : <Tag color="red">Ожидает: {v || '?'}</Tag>) : '—' },
              ]}
            />
          </Card>
        ))
      ) : (
        <Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>Материалы ещё не выдавались</Text>
      )}

      {/* Материалы, добавленные из ЗИП мастера */}
      {(order as any).used_materials && (order as any).used_materials.length > 0 && (
        <>
          <Divider />
          <Title level={5}>📝 Добавлено из ЗИП мастером</Title>
          <Table
            dataSource={(order as any).used_materials}
            rowKey="id"
            size="small"
            pagination={false}
            columns={[
              { title: 'Материал', dataIndex: 'item_name', key: 'item_name' },
              { title: 'Кол-во', dataIndex: 'quantity', key: 'quantity' },
              { title: 'Источник', dataIndex: 'source_display', key: 'source', render: (v: string) => <Tag color="purple">{v}</Tag> },
              { title: 'Оплата', dataIndex: 'payment_type_display', key: 'payment', render: (v: string, r: any) => (
                <Space>
                  <Tag color={r.payment_type === 'paid' ? 'orange' : 'green'}>{v}</Tag>
                  {r.price && <Text>{r.price} ₽</Text>}
                </Space>
              )},
              { title: 'Дата', dataIndex: 'used_at', key: 'date', render: (v: string) => v ? new Date(v).toLocaleString('ru-RU') : '—' },
            ]}
          />
        </>
      )}

      {/* Долги мастеров по возврату старого оборудования */}
      {(order as any).inventory_debts && (order as any).inventory_debts.length > 0 && (
        <>
          <Divider />
          <Title level={5}>🔄 Возврат старого оборудования (долги мастеров)</Title>
          <Table
            dataSource={(order as any).inventory_debts}
            rowKey="id"
            size="small"
            pagination={false}
            columns={[
              { title: 'Мастер', dataIndex: 'master_name', key: 'master', render: (v: string) => <Text strong>{v}</Text> },
              { title: 'Что сдать', dataIndex: 'description', key: 'desc' },
              { title: 'Серийник старого', dataIndex: 'serial_number', key: 'sn', render: (v: string) => v ? <Tag color="orange">{v}</Tag> : '—' },
              { title: 'Кол-во', dataIndex: 'quantity', key: 'qty', width: 60 },
              {
                title: 'Статус', key: 'status', width: 220,
                render: (_: any, d: any) => {
                  if (d.is_returned) return <Tag color="green">✅ Принято на склад</Tag>;
                  if (d.submitted_at) return <Tag color="cyan">📦 Сдано мастером — ожидает приёмки</Tag>;
                  return <Tag color="red">❌ Числится за мастером</Tag>;
                },
              },
              {
                title: 'Сдал', dataIndex: 'submitted_by_name', key: 'submitted_by', width: 130,
                render: (v: string, d: any) => d.submitted_at ? `${v || '—'} · ${new Date(d.submitted_at).toLocaleDateString('ru-RU')}` : '—',
              },
              {
                title: 'Принял', dataIndex: 'accepted_by_name', key: 'accepted_by', width: 130,
                render: (v: string, d: any) => d.is_returned ? `${v || '—'} · ${new Date(d.returned_at).toLocaleDateString('ru-RU')}` : '—',
              },
              {
                title: '', key: 'actions', width: 150,
                render: (_: any, d: any) => {
                  if (d.is_returned) return null;
                  if (d.submitted_at && isStaff) {
                    return (
                      <Button size="small" type="primary" onClick={async () => {
                        try {
                          await api.post(`/orders/${order.id}/accept_return/`, { debt_id: d.id });
                          message.success('Оборудование принято на склад');
                          fetchOrder();
                        } catch (e: any) { message.error(e?.response?.data?.error || 'Ошибка'); }
                      }}>✅ Принять на склад</Button>
                    );
                  }
                  return <Text type="secondary">Ожидает сдачи мастером</Text>;
                },
              },
            ]}
          />
        </>
      )}

      {/* Модалка: выдать материалы со склада */}
      <Modal
        title="Выдать материалы"
        open={materialModalOpen}
        onCancel={() => setMaterialModalOpen(false)}
        onOk={handleIssueMaterials}
        confirmLoading={materialSaving}
        okText="Выдать"
        cancelText="Отмена"
        width={750}
      >
        <div style={{ marginBottom: 12 }}>
          <Input
            placeholder="🔍 Поиск по названию, артикулу, штрихкоду..."
            value={inventorySearch}
            onChange={(e) => {
              setInventorySearch(e.target.value);
              fetchInventory(e.target.value);
            }}
            allowClear
            style={{ marginBottom: 8 }}
          />
        </div>
        <div style={{ maxHeight: 400, overflowY: 'auto' }}>
          {inventoryLoading || inventoryItems.length === 0 ? (
            <Spin />
          ) : (
            <Table
              dataSource={inventoryItems}
              rowKey="id"
              size="small"
              pagination={false}
              columns={[
                { title: 'Материал', dataIndex: 'name', key: 'name' },
                { title: 'Штрихкод', dataIndex: 'barcode', key: 'barcode', render: (v: string) => v || '—' },
                { title: 'На складе', dataIndex: 'quantity', key: 'quantity', render: (v: number) => <Tag color={v > 0 ? 'green' : 'red'}>{v}</Tag> },
                {
                  title: 'Источник', key: 'source', width: 110,
                  render: (_: any, r: any) => (
                    <Select
                      size="small"
                      value={materialForm[r.id]?.source || 'warehouse'}
                      onChange={(v) => setMaterialForm(prev => ({ ...prev, [r.id]: { ...prev[r.id], source: v } }))}
                      style={{ width: 105 }}
                      options={[
                        { value: 'warehouse', label: '🏭 Склад' },
                        { value: 'master_zip', label: '🎒 ЗИП' },
                      ]}
                    />
                  ),
                },
                {
                  title: 'Кол-во', key: 'qty', width: 80,
                  render: (_: any, r: any) => (
                    <InputNumber
                      min={0}
                      max={r.quantity}
                      value={materialForm[r.id]?.qty || 0}
                      onChange={(v) => setMaterialForm(prev => ({ ...prev, [r.id]: { ...prev[r.id], qty: v || 0 } }))}
                      style={{ width: 60 }}
                      size="small"
                    />
                  ),
                },
                {
                  title: 'Серийные номера', key: 'serials', width: 180,
                  render: (_: any, r: any) => (
                    <Input
                      size="small"
                      placeholder="SN1, SN2..."
                      value={materialForm[r.id]?.serials || ''}
                      onChange={(e) => setMaterialForm(prev => ({ ...prev, [r.id]: { ...prev[r.id], serials: e.target.value } }))}
                      disabled={(materialForm[r.id]?.qty || 0) === 0}
                    />
                  ),
                },
                {
                  title: 'Возврат старого', key: 'needReturn', width: 210,
                  render: (_: any, r: any) => (
                    <Space size={4} direction="vertical" style={{ width: '100%' }}>
                      <Space size={4}>
                        <Checkbox
                          checked={materialForm[r.id]?.needReturn || false}
                          onChange={(e) => setMaterialForm(prev => ({ ...prev, [r.id]: { ...prev[r.id], needReturn: e.target.checked } }))}
                        />
                        <Input
                          size="small"
                          placeholder="Что вернуть?"
                          value={materialForm[r.id]?.oldDesc || ''}
                          onChange={(e) => setMaterialForm(prev => ({ ...prev, [r.id]: { ...prev[r.id], oldDesc: e.target.value } }))}
                          style={{ width: 110 }}
                          disabled={!materialForm[r.id]?.needReturn}
                        />
                      </Space>
                      <Input
                        size="small"
                        placeholder="Серийник старого"
                        value={materialForm[r.id]?.oldSerial || ''}
                        onChange={(e) => setMaterialForm(prev => ({ ...prev, [r.id]: { ...prev[r.id], oldSerial: e.target.value } }))}
                        disabled={!materialForm[r.id]?.needReturn}
                      />
                    </Space>
                  ),
                },
                { title: 'Ед.', dataIndex: 'unit', key: 'unit', width: 50, render: (v: string) => v || 'шт.' },
              ]}
            />
          )}
        </div>
      </Modal>

      {/* Сметы / КП */}
      <Divider />
      <Space style={{ marginBottom: 8 }}>
        <Title level={5} style={{ margin: 0 }}>📋 Сметы / КП</Title>
        <Button type="primary" size="small" icon={<PlusOutlined />} onClick={openCreateEstimateModal}>
          Создать смету
        </Button>
        <Button size="small" icon={<LinkOutlined />} onClick={openLinkEstimateModal}>
          Привязать существующую
        </Button>
      </Space>
      {estimatesLoading ? (
        <Spin size="small" />
      ) : estimates.length === 0 ? (
        <Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>Нет привязанных смет</Text>
      ) : (
        <Table
          dataSource={estimates}
          rowKey="id"
          size="small"
          pagination={false}
          style={{ marginBottom: 12 }}
          columns={[
            {
              title: 'Номер', dataIndex: 'number', key: 'number',
              render: (v: string, r: any) => (
                <a onClick={() => navigate(`/estimates/${r.id}`)} style={{ cursor: 'pointer' }}>
                  {v}
                </a>
              ),
            },
            { title: 'Название', dataIndex: 'name', key: 'name' },
            {
              title: 'Статус', dataIndex: 'status_display', key: 'status',
              render: (v: string) => {
                const colors: Record<string, string> = { 'Черновик': 'default', 'Отправлено': 'blue', 'Согласовано': 'green', 'Отклонено': 'red', 'В работе': 'orange', 'Завершено': 'green' };
                return <Tag color={colors[v] || 'default'}>{v}</Tag>;
              },
            },
            { title: 'Сумма', dataIndex: 'total', key: 'total', render: (v: string) => `${Number(v).toLocaleString('ru-RU')} ₽` },
            {
              title: '', key: 'actions', width: 80,
              render: (_: any, r: any) => (
                <Popconfirm title="Отвязать смету от заявки?" onConfirm={() => handleUnlinkEstimate(r.id)}>
                  <Button size="small" danger icon={<DisconnectOutlined />} />
                </Popconfirm>
              ),
            },
          ]}
        />
      )}

      {/* Модалка: создать смету */}
      <Modal
        title="Создать смету / КП"
        open={createEstimateModalOpen}
        onCancel={() => setCreateEstimateModalOpen(false)}
        onOk={handleCreateEstimate}
        confirmLoading={createEstimateSaving}
        okText="Создать"
        cancelText="Отмена"
        width={700}
      >
        <Descriptions bordered size="small" column={2} style={{ marginBottom: 12 }}>
          <Descriptions.Item label="Название" span={2}>
            <Input value={estimateForm.name} onChange={e => setEstimateForm(f => ({ ...f, name: e.target.value }))} />
          </Descriptions.Item>
          <Descriptions.Item label="Скидка (%)">
            <InputNumber min={0} max={100} value={estimateForm.discount} onChange={v => setEstimateForm(f => ({ ...f, discount: v || 0 }))} style={{ width: '100%' }} />
          </Descriptions.Item>
          <Descriptions.Item label="Доставка (₽)">
            <InputNumber min={0} value={estimateForm.delivery_cost} onChange={v => setEstimateForm(f => ({ ...f, delivery_cost: v || 0 }))} style={{ width: '100%' }} />
          </Descriptions.Item>
          <Descriptions.Item label="Непредвиденные (₽)">
            <InputNumber min={0} value={estimateForm.unexpected_costs} onChange={v => setEstimateForm(f => ({ ...f, unexpected_costs: v || 0 }))} style={{ width: '100%' }} />
          </Descriptions.Item>
          <Descriptions.Item label="Примечание" span={2}>
            <Input.TextArea rows={2} value={estimateForm.note} onChange={e => setEstimateForm(f => ({ ...f, note: e.target.value }))} />
          </Descriptions.Item>
        </Descriptions>
        <Space style={{ marginBottom: 8 }}>
          <Text strong>Позиции сметы:</Text>
          <Button size="small" icon={<PlusOutlined />} onClick={addEstimateItem}>Добавить позицию</Button>
        </Space>
        {estimateItems.map((item, idx) => (
          <Card key={idx} size="small" style={{ marginBottom: 8 }}>
            <Row gutter={8} align="middle">
              <Col span={8}>
                <Input placeholder="Наименование" value={item.name} onChange={e => {
                  const newItems = [...estimateItems];
                  newItems[idx].name = e.target.value;
                  setEstimateItems(newItems);
                }} size="small" />
              </Col>
              <Col span={3}>
                <Input placeholder="Ед." value={item.unit} onChange={e => {
                  const newItems = [...estimateItems];
                  newItems[idx].unit = e.target.value;
                  setEstimateItems(newItems);
                }} size="small" />
              </Col>
              <Col span={2}>
                <InputNumber min={1} value={item.quantity} onChange={v => {
                  const newItems = [...estimateItems];
                  newItems[idx].quantity = v || 1;
                  setEstimateItems(newItems);
                }} size="small" style={{ width: '100%' }} />
              </Col>
              <Col span={3}>
                <InputNumber min={0} placeholder="Цена" value={item.sale_price} onChange={v => {
                  const newItems = [...estimateItems];
                  newItems[idx].sale_price = v || 0;
                  setEstimateItems(newItems);
                }} size="small" style={{ width: '100%' }} />
              </Col>
              <Col span={2}>
                <InputNumber min={0} placeholder="Себест." value={item.cost_price} onChange={v => {
                  const newItems = [...estimateItems];
                  newItems[idx].cost_price = v || 0;
                  setEstimateItems(newItems);
                }} size="small" style={{ width: '100%' }} />
              </Col>
              <Col span={3}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  Сумма: {(item.sale_price * item.quantity).toLocaleString('ru-RU')} ₽
                </Text>
              </Col>
              <Col span={3}>
                <Button size="small" danger onClick={() => {
                  setEstimateItems(prev => prev.filter((_, i) => i !== idx));
                }}>✕</Button>
              </Col>
            </Row>
          </Card>
        ))}
        {estimateItems.length > 0 && (
          <div style={{ textAlign: 'right', marginTop: 8 }}>
            <Text strong>
              Итого позиций: {estimateItems.reduce((sum, i) => sum + (i.sale_price * i.quantity), 0).toLocaleString('ru-RU')} ₽
            </Text>
          </div>
        )}
      </Modal>

      {/* Модалка: привязать существующую смету */}
      <Modal
        title="Привязать существующую смету"
        open={linkEstimateModalOpen}
        onOk={handleLinkEstimate}
        onCancel={() => setLinkEstimateModalOpen(false)}
        okText="Привязать"
        cancelText="Отмена"
        okButtonProps={{ disabled: selectedLinkIds.length === 0 }}
        width={600}
      >
        <div style={{ maxHeight: 400, overflowY: 'auto' }}>
          {allEstimates.length === 0 ? (
            <Text type="secondary">Нет доступных смет для привязки</Text>
          ) : (
            allEstimates.map((e: any) => (
              <div key={e.id} style={{ padding: '6px 0', borderBottom: '1px solid #f0f0f0', display: 'flex', alignItems: 'center' }}>
                <Checkbox
                  checked={selectedLinkIds.includes(e.id)}
                  onChange={ev => {
                    if (ev.target.checked) setSelectedLinkIds([...selectedLinkIds, e.id]);
                    else setSelectedLinkIds(selectedLinkIds.filter(x => x !== e.id));
                  }}
                />
                <span style={{ marginLeft: 8 }}>
                  <Text strong>{e.number}</Text> — {e.name} &nbsp;
                  {e.total && <Tag color="blue">{Number(e.total).toLocaleString('ru-RU')} ₽</Tag>}
                </span>
              </div>
            ))
          )}
        </div>
      </Modal>

      {order.media && order.media.length > 0 && (
        <>
          <Divider />
          <Title level={5}>Фото/видео отчёты мастера</Title>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, marginBottom: 16 }}>
            {order.media.map((mediaItem) => {
              const fileUrl = mediaItem.file;
              return (
                <Card key={mediaItem.id} size="small" style={{ width: 220 }} hoverable>
                  {mediaItem.file_type === 'image' ? (
                    <img
                      src={fileUrl}
                      alt={mediaItem.notes || 'Фото'}
                      style={{ width: '100%', height: 150, objectFit: 'cover', borderRadius: 4, cursor: 'pointer' }}
                      onClick={() => window.open(fileUrl, '_blank')}
                    />
                  ) : (
                    <video
                      src={fileUrl}
                      controls
                      style={{ width: '100%', height: 150, borderRadius: 4 }}
                    />
                  )}
                  <div style={{ marginTop: 6, fontSize: 11, color: '#888' }}>
                    <div>{mediaItem.file_type === 'image' ? '📷 Фото' : '🎬 Видео'}</div>
                    <div>{new Date(mediaItem.uploaded_at).toLocaleString('ru-RU')}</div>
                    {mediaItem.uploaded_by && <div>Загрузил: {mediaItem.uploaded_by.username}</div>}
                    {mediaItem.notes && <div style={{ color: '#555', marginTop: 2 }}>{mediaItem.notes}</div>}
                  </div>
                </Card>
              );
            })}
          </div>
        </>
      )}

      {order.history && order.history.length > 0 && (
        <>
          <Divider />
          <Title level={5}>История изменений</Title>
          {order.history.map((historyItem, index) => (
            <Card key={index} size="small" title={`Изменение ${index + 1}`} style={{ marginBottom: 8 }}>
              <Descriptions size="small" column={2}>
                <Descriptions.Item label="Статус">
                  {historyItem.old_status && historyItem.new_status ? (
                    <Space>
                      <Tag color="red">{getStatusLabel(historyItem.old_status)}</Tag>
                      →
                      <Tag color="green">{getStatusLabel(historyItem.new_status)}</Tag>
                    </Space>
                  ) : (
                    <Tag color="green">{getStatusLabel(historyItem.new_status)}</Tag>
                  )}
                </Descriptions.Item>
                <Descriptions.Item label="Время">
                  {formatDateTime(historyItem.changed_at)}
                </Descriptions.Item>
                <Descriptions.Item label="Изменил">
                  {historyItem.changed_by?.username || '-'}
                </Descriptions.Item>
                {historyItem.notes && (
                  <Descriptions.Item label="Примечания" span={2}>
                    {historyItem.notes}
                  </Descriptions.Item>
                )}
              </Descriptions>
            </Card>
          ))}
        </>
      )}

      {order.master && (
        <>
          <Divider />
          <Space align="center" style={{ marginBottom: 8 }}>
            <Button icon={<AimOutlined />} onClick={fetchGpsHistory} loading={gpsLoading} size="small">
              GPS-история
            </Button>
            <Text type="secondary">Показать где был мастер при смене статусов</Text>
          </Space>

          {gpsHistory && gpsHistory.history && (
            <Card size="small" style={{ marginBottom: 16 }}>
              <Row gutter={16}>
                <Col span={14}>
                  <MasterMap
                    latitude={gpsHistory.current?.lat || 0}
                    longitude={gpsHistory.current?.lon || 0}
                    masterName={order.master_info?.full_name || order.master?.full_name || ''}
                    speed={gpsHistory.current?.speed}
                    height="280px"
                  />
                  {gpsHistory.current?.last_update && (
                    <div style={{ marginTop: 4, color: '#888', fontSize: 11 }}>
                      Текущая позиция: {new Date(gpsHistory.current.last_update).toLocaleString('ru-RU')}
                      {' · '}{gpsHistory.current.is_online ? '🟢 Онлайн' : '🔴 Офлайн'}
                    </div>
                  )}
                </Col>
                <Col span={10}>
                  <div style={{ fontSize: 12, maxHeight: 280, overflowY: 'auto' }}>
                    <Text strong>Точки по статусам:</Text>
                    {gpsHistory.history.filter((h: any) => h.lat && h.lon).map((h: any, i: number) => (
                      <div key={i} style={{ marginTop: 8, padding: '4px 0', borderBottom: '1px solid #f0f0f0' }}>
                        <Tag>{getStatusLabel(h.status)}{h.lat && h.lon ? ' 📍' : ''}</Tag>
                        <div style={{ color: '#888' }}>{formatDateTime(h.changed_at)}</div>
                        {h.lat && (
                          <a
                            href={`https://yandex.ru/maps/?pt=${h.lon},${h.lat}&z=16`}
                            target="_blank"
                            rel="noreferrer"
                            style={{ color: '#1677ff', cursor: 'pointer', fontSize: 12 }}
                          >
                            🗺️ {h.lat.toFixed(5)}, {h.lon.toFixed(5)} — открыть на карте
                          </a>
                        )}
                      </div>
                    ))}
                    {gpsHistory.history.filter((h: any) => h.lat && h.lon).length === 0 && (
                      <div style={{ color: '#999', marginTop: 8 }}>
                        <EnvironmentOutlined /> Нет записанных GPS-координат для этой заявки.
                        Координаты фиксируются при смене статуса мастером.
                      </div>
                    )}
                  </div>
                </Col>
              </Row>
            </Card>
          )}

          {gpsHistory && gpsHistory.error && (
            <div style={{ marginBottom: 16, color: '#ff4d4f', fontSize: 13 }}>{gpsHistory.error}</div>
          )}
        </>
      )}

      <Divider />

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {order.status === 'new' && canAssignOrder && (
          <Button type="primary" onClick={openAssignModal} loading={updating} icon={<UserSwitchOutlined />}>
            Назначить сотрудника
          </Button>
        )}
        {canAssignOrder && order.status !== 'new' && !['confirmed', 'cancelled'].includes(order.status) && (
          <Button onClick={openAssignModal} loading={updating} icon={<UserSwitchOutlined />}>
            Переназначить сотрудника
          </Button>
        )}
        {canManageHelpers && (
          <Button onClick={openHelpersModal} loading={updating} icon={<TeamOutlined />}>
            {order.helpers && order.helpers.length > 0 ? 'Изменить помощников' : 'Добавить помощника'}
          </Button>
        )}
        {order.status === 'assigned' && (
          <Button type="primary" onClick={handleAccept} loading={updating}>
            Принять заявку
          </Button>
        )}
        {order.status === 'accepted' && (
          <Button type="primary" icon={<PoweroffOutlined />} onClick={handleStart} loading={updating}>
            Начать выполнение
          </Button>
        )}
        {order.status === 'in_progress' && (
          <>
            <Button type="primary" icon={<PoweroffOutlined />} onClick={handleComplete} loading={updating}>
              Выполнено
            </Button>
            <Button icon={<PauseCircleOutlined />} onClick={handlePause} loading={updating}>
              На паузу
            </Button>
            <Button danger icon={<QuestionCircleOutlined />} onClick={handleNeedHelp} loading={updating}>
              Требуется помощь
            </Button>
          </>
        )}
        {order.status === 'paused' && (
          <Button type="primary" icon={<PoweroffOutlined />} onClick={handleStart} loading={updating}>
            Продолжить
          </Button>
        )}
        {order.status === 'need_help' && (
          <Button type="primary" icon={<PoweroffOutlined />} onClick={handleStart} loading={updating}>
            Продолжить
          </Button>
        )}
        {/* Сотрудник с правом редактирования может закрыть заявку из любого активного статуса */}
        {canEditOrder && !['in_progress', 'completed', 'confirmed', 'cancelled'].includes(order.status) && (
          <Button type="primary" icon={<CheckOutlined />} onClick={handleComplete} loading={updating}>
            Завершить заявку
          </Button>
        )}
        {order.status === 'completed' && canConfirmOrder && (
          <>
            <Button type="primary" icon={<CheckOutlined />} onClick={handleConfirm} loading={updating}>
              Подтвердить
            </Button>
            <Button icon={<UndoOutlined />} onClick={handleRework} loading={updating}>
              Вернуть в работу
            </Button>
          </>
        )}
        {order.status === 'completed' && !canConfirmOrder && (
          <Tag color="orange">Ожидает подтверждения диспетчера</Tag>
        )}
        <Divider />
        <Space>
          <Button icon={<DollarOutlined />} onClick={handleReceivePayment} loading={updating}>
            💰 Принять оплату
          </Button>
          <Button onClick={handleSubmitCash} loading={updating}>
            🏦 Сдать в кассу
          </Button>
        </Space>
        {!['completed', 'cancelled', 'confirmed'].includes(order.status) && (
          <Button danger onClick={handleCancel} loading={updating}>
            Отменить
          </Button>
        )}
        {isStaff && !order.is_on_control && !['confirmed', 'cancelled'].includes(order.status) && (
          <Button onClick={openControlModal} loading={updating}>
            🟡 Поставить на контроль
          </Button>
        )}
        {!['completed', 'confirmed', 'cancelled'].includes(order.status)
          && (isStaff || order.master?.user?.id === user?.id) && (
            <Button icon={<CalendarOutlined />} onClick={openPostponeModal} loading={updating}>
              Перенести на другую дату
            </Button>
          )}
        {!['completed', 'confirmed'].includes(order.status) && canEditOrder && (
          <Button onClick={() => navigate(`/orders/${order.id}/edit`)}>
            <EditOutlined /> Редактировать
          </Button>
        )}
      </div>

      <Modal
        title="Завершение заявки"
        open={completeModalOpen}
        onOk={submitComplete}
        onCancel={() => setCompleteModalOpen(false)}
        okText="Завершить"
        cancelText="Отмена"
        confirmLoading={updating}
        width={560}
      >
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
          {order?.sla_state === 'overdue' && (
            <div style={{
              background: '#fff1f0', border: '1px solid #ffa39e',
              borderRadius: 6, padding: '8px 10px', fontSize: 13, color: '#a8071a',
            }}>
              ⏰ Заявка просрочена по регламенту. Причина просрочки попадёт в историю и отчёт по срокам.
            </div>
          )}
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
              Что сделано по заявке <Text type="danger">*</Text>
            </Text>
            <Input.TextArea
              rows={4}
              value={completeNotes}
              onChange={e => setCompleteNotes(e.target.value)}
              placeholder="Например: заменён замок, проверена работа домофона"
            />
          </div>
          {order?.sla_state === 'overdue' && (
            <div>
              <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
                Причина просрочки {isExecutor ? <Text type="danger">*</Text> : <Text type="secondary">(необязательно)</Text>}
              </Text>
              <Input.TextArea
                rows={2}
                value={completeLateReason}
                onChange={e => setCompleteLateReason(e.target.value)}
                placeholder="Например: не было доступа в квартиру, ждали запчасть"
              />
            </div>
          )}
        </Space>
      </Modal>

      <Modal
        title="Назначить сотрудника"
        open={assignModalOpen}
        onOk={handleAssignMaster}
        onCancel={() => setAssignModalOpen(false)}
        confirmLoading={updating}
        okText="Назначить"
        cancelText="Отмена"
        okButtonProps={{ disabled: !selectedMasterId && !selectedUserId }}
        width={450}
      >
        <Space direction="vertical" style={{ width: '100%' }}>
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
              <CalendarOutlined /> Запланировать на дату и время
            </Text>
            <DatePicker
              showTime={{ format: 'HH:mm' }}
              format="DD.MM.YYYY HH:mm"
              placeholder="Выберите дату и время"
              style={{ width: '100%' }}
              value={scheduledAt ? dayjs(scheduledAt) : null}
              onChange={(d) => setScheduledAt(d ? d.toISOString() : null)}
            />
          </div>
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
              🏠 Клиент доступен (время визита)
            </Text>
            <Row gutter={12}>
              <Col span={12}>
                <TimePicker format="HH:mm" placeholder="С"
                  value={availableFrom ? dayjs(availableFrom, 'HH:mm') : null}
                  onChange={(t) => setAvailableFrom(t ? t.format('HH:mm') : '09:00')}
                  style={{ width: '100%' }} />
              </Col>
              <Col span={12}>
                <TimePicker format="HH:mm" placeholder="До"
                  value={availableTo ? dayjs(availableTo, 'HH:mm') : null}
                  onChange={(t) => setAvailableTo(t ? t.format('HH:mm') : '18:00')}
                  style={{ width: '100%' }} />
              </Col>
            </Row>
          </div>
          <Divider style={{ margin: '8px 0' }} />
          <Tabs
            items={[
            {
              key: 'masters',
              label: '👨‍🔧 Мастера',
              children: (
                <Select
                  style={{ width: '100%' }}
                  placeholder="Выберите мастера"
                  value={selectedMasterId}
                  onChange={(v) => { setSelectedMasterId(v); setSelectedUserId(null); }}
                  showSearch
                  optionFilterProp="label"
                  options={masters
                    .filter(m => true) // все мастера
                    .map(m => ({
                      value: m.id,
                      label: `${m.full_name || m.user?.first_name} — ${m.region?.name || 'без района'} (${m.phone})`,
                    }))}
                />
              ),
            },
            {
              key: 'all',
              label: '👥 Все сотрудники',
              children: (
                <Select
                  style={{ width: '100%' }}
                  placeholder="Любой сотрудник (инженер, монтажник...)"
                  value={selectedUserId}
                  onChange={(v) => { setSelectedUserId(v); setSelectedMasterId(null); }}
                  showSearch
                  optionFilterProp="label"
                  options={allUsers
                    .filter(u => u.user?.id && u.role) // все с ролью
                    .map(u => ({
                      value: u.user.id,
                      label: `${u.user.first_name} ${u.user.last_name} (${u.user.username}) — ${u.role}`,
                    }))}
                />
              ),
            },
          ]}
          />
        </Space>
      </Modal>

      {/* Модалка помощников */}
      <Modal
        title="👥 Помощники по заявке"
        open={helperModalOpen}
        onOk={handleSaveHelpers}
        onCancel={() => setHelperModalOpen(false)}
        confirmLoading={updating}
        okText="Сохранить"
        cancelText="Отмена"
        width={480}
      >
        <Space direction="vertical" style={{ width: '100%' }}>
          <Text type="secondary">
            Помощники видят заявку в мобильном приложении, но исполнителем остаётся назначенный мастер.
          </Text>
          <Select
            mode="multiple"
            style={{ width: '100%' }}
            placeholder="Выберите сотрудников"
            value={selectedHelperIds}
            onChange={setSelectedHelperIds}
            showSearch
            optionFilterProp="label"
            allowClear
            options={allUsers
              .filter(u => u.user?.id && u.role)
              .map(u => ({
                value: u.user.id,
                label: `${u.user.first_name} ${u.user.last_name} (${u.user.username}) — ${u.role}`,
              }))}
          />
        </Space>
      </Modal>

      {/* Модалка объединения заявок */}
      <Modal
        title="🔗 Объединение заявок"
        open={linkModalOpen}
        onOk={handleLinkOrders}
        onCancel={() => setLinkModalOpen(false)}
        okText="Объединить"
        cancelText="Отмена"
        okButtonProps={{ disabled: selectedLinkIds.length === 0 }}
        width={600}
      >
        <Text type="secondary">Главная заявка: <Text strong>#{order?.number}</Text> — {order?.address}</Text>
        <Divider style={{ margin: '12px 0' }} />
        <Input.Search
          placeholder="Поиск заявок по номеру или адресу..."
          value={linkSearchText}
          onChange={e => searchOrdersForLink(e.target.value)}
          style={{ marginBottom: 12 }}
        />
        <div style={{ maxHeight: 300, overflowY: 'auto' }}>
          {linkSearchResults.length === 0 && linkSearchText.length >= 2 && (
            <Text type="secondary">Ничего не найдено</Text>
          )}
          {linkSearchResults.map((o: any) => (
            <div key={o.id} style={{ padding: '6px 0', borderBottom: '1px solid #f0f0f0', display: 'flex', alignItems: 'center' }}>
              <Checkbox
                checked={selectedLinkIds.includes(o.id)}
                onChange={e => {
                  if (e.target.checked) setSelectedLinkIds([...selectedLinkIds, o.id]);
                  else setSelectedLinkIds(selectedLinkIds.filter(x => x !== o.id));
                }}
              />
              <span style={{ marginLeft: 8 }}>
                <Text strong>#{o.number}</Text> — {o.address} &nbsp;
                <Tag>{statusLabels[o.status] || o.status}</Tag>
              </span>
            </div>
          ))}
        </div>
      </Modal>

      <Modal
        title="🟡 Поставить заявку на контроль"
        open={controlModalOpen}
        onOk={handleSetControl}
        onCancel={() => setControlModalOpen(false)}
        confirmLoading={controlSaving}
        okText="Поставить на контроль"
        cancelText="Отмена"
        width={520}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={12}>
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
              Что контролируем (причина)
            </Text>
            <Input.TextArea
              rows={3}
              value={controlReason}
              onChange={(e) => setControlReason(e.target.value)}
              placeholder="Например: ждём документы от клиента / не поступила оплата / ожидаем согласование УК"
            />
          </div>
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
              Кто контролирует
            </Text>
            <Select
              style={{ width: '100%' }}
              showSearch
              optionFilterProp="label"
              placeholder="Выберите сотрудника"
              value={controllerId ?? undefined}
              onChange={(v) => setControllerId(v)}
              options={allUsers
                .filter((u: any) => u.user?.id)
                .map((u: any) => ({
                  value: u.user.id,
                  label: `${u.user.first_name || ''} ${u.user.last_name || ''} (${u.user.username}) — ${u.role || ''}`.trim(),
                }))}
            />
          </div>
          <Text type="secondary" style={{ fontSize: 12 }}>
            Пока заявка на контроле, напоминания о нарушении регламентного срока по ней не отправляются.
          </Text>
        </Space>
      </Modal>

      <Modal
        title="📅 Перенести заявку на другую дату"
        open={postponeModalOpen}
        onOk={handlePostpone}
        onCancel={() => setPostponeModalOpen(false)}
        confirmLoading={postponeSaving}
        okText="Перенести"
        cancelText="Отмена"
        width={520}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={12}>
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
              Новая дата и время
            </Text>
            <DatePicker
              showTime={{ format: 'HH:mm' }}
              format="DD.MM.YYYY HH:mm"
              style={{ width: '100%' }}
              value={postponeDate ? dayjs(postponeDate) : null}
              onChange={(d) => setPostponeDate(d ? d.toISOString() : null)}
            />
          </div>
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
              Причина переноса (обязательно)
            </Text>
            <Input.TextArea
              rows={3}
              value={postponeReason}
              onChange={(e) => setPostponeReason(e.target.value)}
              placeholder="Например: клиент не дома, согласовали другую дату / не привезли оборудование"
            />
          </div>
          <Text type="secondary" style={{ fontSize: 12 }}>
            Причина сохранится в истории заявки.
          </Text>
        </Space>
      </Modal>
      <Modal
        title="⏱ Продлить срок по регламенту"
        open={slaModalOpen}
        onOk={handleExtendSla}
        onCancel={() => setSlaModalOpen(false)}
        confirmLoading={slaSaving}
        okText="Продлить"
        cancelText="Отмена"
        width={520}
      >
        <Space direction="vertical" style={{ width: '100%' }} size={12}>
          {order?.sla_due_at && (
            <Text type="secondary">
              Действующий срок: {new Date(order.sla_due_at).toLocaleString('ru-RU', {
                day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
              })}
            </Text>
          )}
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
              Продлить на (рабочих часов)
            </Text>
            <Space wrap>
              <InputNumber
                min={1}
                max={720}
                value={slaHours}
                onChange={(v) => setSlaHours(Number(v) || 0)}
                style={{ width: 120 }}
              />
              {[4, 8, 24, 72].map((h) => (
                <Button key={h} size="small" onClick={() => setSlaHours(h)}>{h > 0 ? `+${h} ч` : ''}</Button>
              ))}
            </Space>
            <div style={{ fontSize: 12, color: '#888', marginTop: 4 }}>
              Часы рабочие (с учётом графика работы из настроек). Если заявка уже просрочена,
              срок считается от текущего момента.
            </div>
          </div>
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 4 }}>
              Причина продления (обязательно)
            </Text>
            <Input.TextArea
              rows={3}
              value={slaReason}
              onChange={(e) => setSlaReason(e.target.value)}
              placeholder="Например: клиент просит перенести визит на завтра / ждём запчасти"
            />
          </div>
          <Text type="secondary" style={{ fontSize: 12 }}>
            Продление и причина сохранятся в истории заявки.
          </Text>
        </Space>
      </Modal>
    </Card>
  );
};

export default OrdersDetailPage;
