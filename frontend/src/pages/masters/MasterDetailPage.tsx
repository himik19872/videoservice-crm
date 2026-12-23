import React, { useState, useEffect } from 'react';
import { Typography, Card, Descriptions, Tag, Space, Button, Divider, Form, Input, Select, Switch, message, Spin, Popconfirm, Row, Col, Statistic, Table, Modal, InputNumber, Tabs, DatePicker, Avatar, Segmented, Tooltip, Checkbox, TimePicker, Dropdown } from 'antd';
import { ArrowLeftOutlined, EditOutlined, DeleteOutlined, SaveOutlined, CloseOutlined, BarChartOutlined, ReloadOutlined, AimOutlined, ToolOutlined, ShopOutlined, ExportOutlined, ImportOutlined, CheckCircleOutlined, WarningOutlined, SendOutlined, QrcodeOutlined, KeyOutlined, UserOutlined, PrinterOutlined, PlusOutlined } from '@ant-design/icons';
import { QRCodeSVG } from 'qrcode.react';
import { useNavigate, useParams } from 'react-router-dom';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import type { Master, Region, MasterStats } from '../../types';
import MasterMap from '../../components/MasterMap';
import MasterTrackMap from '../../components/MasterTrackMap';
import dayjs from 'dayjs';

const { Title, Text } = Typography;

/** Названия типов заявок для статистики */
const ORDER_TYPE_LABELS: Record<string, string> = {
  repair: 'Ремонт',
  connection: 'Подключение',
  sale: 'Продажа',
  maintenance: 'Сервисное ТО',
  installation: 'Монтаж',
  contract_install: 'Договор на монтаж',
  contract_service: 'Договор на обслуживание',
  inspection: 'Обследование',
};

const MasterDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [master, setMaster] = useState<Master | null>(null);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [regions, setRegions] = useState<Region[]>([]);
  const [stats, setStats] = useState<MasterStats | null>(null);
  const [statsLoading, setStatsLoading] = useState(false);
  const [statsRange, setStatsRange] = useState<'month' | 'prev' | 'quarter' | 'year' | 'all'>('month');
  const [gpsLoading, setGpsLoading] = useState(false);
  const [gpsData, setGpsData] = useState<any>(null);
  const [form] = Form.useForm();
  const [qrOpen, setQrOpen] = useState(false);
  const [qrPassword, setQrPassword] = useState<string | null>(null);
  const [qrResetting, setQrResetting] = useState(false);
  const { user: currentUser } = useAuth();
  const isAdmin = currentUser?.role === 'admin';

  // Данные карточки
  const [card, setCard] = useState<any>(null);
  const [cardLoading, setCardLoading] = useState(false);

  // Выдача материала
  const [issueModal, setIssueModal] = useState(false);
  const [warehouseItems, setWarehouseItems] = useState<any[]>([]);
  const [issueQty, setIssueQty] = useState<Record<number, number>>({});

  // Запрос возврата материала
  const [reqReturnModal, setReqReturnModal] = useState(false);
  const [reqReturnItem, setReqReturnItem] = useState<any>(null);
  const [reqReturnQty, setReqReturnQty] = useState(1);

  // Запрос возврата инструмента
  const [reqToolReturnModal, setReqToolReturnModal] = useState(false);
  const [reqToolReturnItem, setReqToolReturnItem] = useState<any>(null);

  // Ордер приёмки
  const [acceptModal, setAcceptModal] = useState(false);
  const [acceptOrder, setAcceptOrder] = useState<any>(null);

  // Пробег и топливо
  const [mileage, setMileage] = useState<any>(null);
  const [mileageLoading, setMileageLoading] = useState(false);
  const [mileagePeriod, setMileagePeriod] = useState<'day' | 'week' | 'month'>('week');
  const [mileageDate, setMileageDate] = useState<string>(dayjs().format('YYYY-MM-DD'));

  // Журнал заправок
  const [fuelRecords, setFuelRecords] = useState<any>(null);
  const [fuelLoading, setFuelLoading] = useState(false);
  const [fuelModal, setFuelModal] = useState(false);
  const [fuelSaving, setFuelSaving] = useState(false);
  const [fuelForm] = Form.useForm();

  // История заявок мастера
  const [historyPeriod, setHistoryPeriod] = useState<'day' | 'week' | 'month' | 'year' | 'all' | 'custom'>('month');
  const [historyRange, setHistoryRange] = useState<any>(null);
  const [historyStatus, setHistoryStatus] = useState<'all' | 'done' | 'active' | 'cancelled'>('all');
  const [history, setHistory] = useState<any>(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Смены мастера
  const [shifts, setShifts] = useState<any>(null);
  const [shiftsLoading, setShiftsLoading] = useState(false);

  useEffect(() => {
    fetchMaster();
    fetchRegions();
    fetchCard();
    fetchMileage('week');
    fetchShifts();
    fetchFuelRecords();
  }, [id]);

  useEffect(() => {
    fetchStats(statsRange);
  }, [id, statsRange]);

  useEffect(() => {
    fetchHistory();
  }, [id, historyPeriod, historyStatus, historyRange]);

  const fetchShifts = async () => {
    setShiftsLoading(true);
    try {
      const res = await api.get(`/masters/${id}/shifts/`);
      setShifts(res.data);
    } catch (e) {
      /* истории смен может не быть */
    } finally {
      setShiftsLoading(false);
    }
  };

  const fetchHistory = async () => {
    setHistoryLoading(true);
    try {
      const params: any = { status: historyStatus };
      if (historyPeriod === 'custom') {
        if (historyRange && historyRange[0] && historyRange[1]) {
          params.date_from = historyRange[0].format('YYYY-MM-DD');
          params.date_to = historyRange[1].format('YYYY-MM-DD');
        } else {
          params.period = 'month';
        }
      } else {
        params.period = historyPeriod;
      }
      const res = await api.get(`/masters/${id}/orders/`, { params });
      setHistory(res.data);
    } catch (e) {
      /* истории может не быть */
    } finally {
      setHistoryLoading(false);
    }
  };

  const fetchMileage = async (period: 'day' | 'week' | 'month', date?: string, sync = false) => {
    setMileageLoading(true);
    try {
      const res = await api.get(`/masters/${id}/mileage/`, {
        params: { period, date: date || mileageDate, ...(sync ? { sync: 1 } : {}) },
      });
      setMileage(res.data);
    } catch (e) {
      /* данных может ещё не быть */
    } finally {
      setMileageLoading(false);
    }
  };

  // ── Журнал заправок мастера ──
  const fetchFuelRecords = async () => {
    setFuelLoading(true);
    try {
      const res = await api.get(`/masters/${id}/fuel_records/`);
      setFuelRecords(res.data);
    } catch (e) {
      /* журнал может быть недоступен */
    } finally {
      setFuelLoading(false);
    }
  };

  const openFuelModal = () => {
    fuelForm.resetFields();
    fuelForm.setFieldsValue({
      filled_at: dayjs(),
      fuel_type: (master as any)?.fuel_type || 'ai95',
      price_per_liter: Number((master as any)?.fuel_price) || undefined,
    });
    setFuelModal(true);
  };

  const handleSaveFuel = async (v: any) => {
    setFuelSaving(true);
    try {
      await api.post(`/masters/${id}/fuel_records/`, {
        filled_at: v.filled_at ? dayjs(v.filled_at).format('YYYY-MM-DD') : dayjs().format('YYYY-MM-DD'),
        liters: v.liters,
        fuel_type: v.fuel_type,
        price_per_liter: v.price_per_liter ?? 0,
        odometer: v.odometer ?? null,
        station: v.station || '',
        notes: v.notes || '',
      });
      message.success('Заправка добавлена');
      setFuelModal(false);
      fetchFuelRecords();
      fetchStats(statsRange);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка сохранения');
    } finally {
      setFuelSaving(false);
    }
  };

  const handleDeleteFuel = async (rid: number) => {
    try {
      await api.delete(`/masters/${id}/fuel_records/${rid}/`);
      message.success('Запись удалена');
      fetchFuelRecords();
      fetchStats(statsRange);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка удаления');
    }
  };

  // ── Печать отчёта по пробегу и топливу ──
  //  Окно открываем СРАЗУ (синхронно в обработчике клика), содержимое
  //  дописываем после загрузки — иначе браузер блокирует попап.
  const printMileageReport = async (period: 'day' | 'week' | 'month') => {
    const w = window.open('', '_blank');
    if (!w) {
      message.error('Браузер заблокировал окно печати — разрешите всплывающие окна для сайта');
      return;
    }
    try {
      w.document.write(
        '<html><head><meta charset="utf-8"><title>Печать…</title></head>' +
        '<body style="font-family:Arial,sans-serif;padding:24px;color:#555">Формируем отчёт…</body></html>'
      );
      w.document.close();
    } catch { /* окно могло ещё не создаться */ }
    try {
      const token = localStorage.getItem('token');
      const url = `/api/masters/${id}/mileage/print/?period=${period}&date=${mileageDate}`;
      const response = await fetch(url, { headers: { Authorization: `Token ${token}` } });
      const html = await response.text();
      if (!response.ok) {
        try {
          w.document.body.innerHTML =
            '<p style="font-family:Arial,sans-serif;padding:24px;color:#cf1322">Не удалось сформировать отчёт</p>';
        } catch { /* ignore */ }
        message.error('Не удалось сформировать отчёт');
        return;
      }
      w.document.open();
      w.document.write(html);
      w.document.close();
    } catch (e) {
      try {
        w.document.body.innerHTML =
          '<p style="font-family:Arial,sans-serif;padding:24px;color:#cf1322">Ошибка печати</p>';
      } catch { /* ignore */ }
      message.error('Ошибка печати');
    }
  };

  const fetchCard = async () => {
    setCardLoading(true);
    try {
      const res = await api.get(`/masters/${id}/card/`);
      setCard(res.data);
    } catch (e) { /* ignore */ }
    finally { setCardLoading(false); }
  };

  const fetchMaster = async () => {
    setLoading(true);
    try {
      const response = await api.get(`/masters/${id}/`);
      setMaster(response.data);
    } catch (error) {
      message.error('Ошибка загрузки мастера');
      navigate('/masters');
    } finally {
      setLoading(false);
    }
  };

  const fetchRegions = async () => {
    try {
      const response = await api.get('/regions/');
      setRegions(response.data.results || response.data);
    } catch (error) {
      console.error('Ошибка загрузки районов:', error);
    }
  };

  const statsRangeParams = (range: string) => {
    const now = dayjs();
    if (range === 'prev') {
      const p = now.subtract(1, 'month');
      return { date_from: p.startOf('month').format('YYYY-MM-DD'), date_to: p.endOf('month').format('YYYY-MM-DD') };
    }
    if (range === 'quarter') {
      return { date_from: now.subtract(2, 'month').startOf('month').format('YYYY-MM-DD'), date_to: now.endOf('month').format('YYYY-MM-DD') };
    }
    if (range === 'year') {
      return { date_from: now.startOf('year').format('YYYY-MM-DD'), date_to: now.endOf('year').format('YYYY-MM-DD') };
    }
    if (range === 'all') {
      return { date_from: '2020-01-01', date_to: now.format('YYYY-MM-DD') };
    }
    return { date_from: now.startOf('month').format('YYYY-MM-DD'), date_to: now.endOf('month').format('YYYY-MM-DD') };
  };

  const fetchStats = async (range?: string) => {
    const r = range || statsRange;
    setStatsLoading(true);
    try {
      const response = await api.get(`/masters/${id}/stats/`, { params: statsRangeParams(r) });
      setStats(response.data);
    } catch (error) {
      message.error('Ошибка загрузки статистики');
    } finally {
      setStatsLoading(false);
    }
  };

  const handleUpdateGps = async () => {
    setGpsLoading(true);
    try {
      const response = await api.post(`/masters/${id}/update_gps/`);
      setGpsData(response.data);
      if (response.data.ok) {
        message.success('GPS-данные обновлены');
      }
    } catch (error: any) {
      const errData = error?.response?.data;
      setGpsData(errData || { ok: false, error: 'Ошибка' });
      message.error(errData?.error || 'Ошибка запроса GPS');
    } finally {
      setGpsLoading(false);
    }
  };

  const handleEdit = () => {
    if (!master) return;
    form.setFieldsValue({
      first_name: master.user?.first_name || '',
      last_name: master.user?.last_name || '',
      email: master.user?.email || '',
      phone: master.phone,
      region_id: master.region?.id || master.region_id,
      is_available: master.is_available,
      username: master.user?.username || '',
      has_vehicle: (master as any).has_vehicle !== false,
      vehicle_name: (master as any).vehicle_name || '',
      fuel_consumption: Number((master as any).fuel_consumption ?? 8),
      fuel_type: (master as any).fuel_type || 'ai95',
      fuel_price: Number((master as any).fuel_price ?? 0),
      work_days: ((master as any).work_days || '')
        .split(',').filter(Boolean).map((d: string) => Number(d)),
      work_start: (master as any).work_start
        ? dayjs(`2020-01-01 ${(master as any).work_start}`) : null,
      work_end: (master as any).work_end
        ? dayjs(`2020-01-01 ${(master as any).work_end}`) : null,
      mileage_all_time: !!(master as any).mileage_all_time,
    });
    setEditing(true);
  };

  const handleSave = async (values: any) => {
    setSaving(true);
    try {
      const payload: any = {
        phone: values.phone,
        region_id: values.region_id,
        is_available: values.is_available,
        first_name: values.first_name,
        last_name: values.last_name,
        email: values.email || '',
        username: values.username,
        has_vehicle: values.has_vehicle !== false,
        vehicle_name: values.vehicle_name || '',
        fuel_consumption: values.fuel_consumption ?? 8,
        fuel_type: values.fuel_type || 'ai95',
        fuel_price: values.fuel_price ?? 0,
        work_days: (values.work_days || []).join(','),
        work_start: values.work_start ? dayjs(values.work_start).format('HH:mm') : '',
        work_end: values.work_end ? dayjs(values.work_end).format('HH:mm') : '',
        mileage_all_time: !!values.mileage_all_time,
      };
      if (values.password) {
        payload.password = values.password;
      }
      const response = await api.put(`/masters/${id}/`, payload);
      setMaster(response.data);
      setEditing(false);
      message.success('Данные мастера обновлены');
    } catch (error) {
      message.error('Ошибка сохранения');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    try {
      await api.delete(`/masters/${id}/`);
      message.success('Мастер удалён');
      navigate('/masters');
    } catch (error) {
      message.error('Ошибка удаления мастера');
    }
  };

  if (loading) {
    return <div style={{ textAlign: 'center', padding: 40 }}><Spin size="large" /></div>;
  }

  const handleResetMasterPassword = async () => {
    const username = master?.user?.username;
    if (!username) {
      message.warning('У мастера нет учётной записи');
      return;
    }
    setQrResetting(true);
    try {
      const found = await api.get('/users/', { params: { search: username, page_size: 5 } });
      const list = found.data.results || found.data;
      const profile = list.find((p: any) => (p.user?.username || '') === username);
      if (!profile) throw new Error('Профиль сотрудника не найден');

      const res = await api.post(`/users/${profile.id}/reset_password/`);
      setQrPassword(res.data.password);
      message.success('Новый пароль сгенерирован — QR готов для автовхода');
    } catch (e: any) {
      message.error(e?.response?.data?.error || e?.message || 'Не удалось сбросить пароль');
    } finally {
      setQrResetting(false);
    }
  };

  if (!master) return null;

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/masters')}>Назад</Button>
        <Avatar
          size={44}
          src={(master.user as any)?.profile?.photo || undefined}
          icon={!(master.user as any)?.profile?.photo ? <UserOutlined /> : undefined}
        />
        <Title level={3} style={{ margin: 0 }}>{master.full_name || master.user?.username}</Title>
        <Button icon={<QrcodeOutlined />} onClick={() => { setQrPassword(null); setQrOpen(true); }}>QR-код подключения</Button>
      </Space>

      {/* QR-код для быстрой настройки мобильного приложения */}
      <Modal
        title="📱 Подключение мобильного приложения"
        open={qrOpen}
        onCancel={() => { setQrOpen(false); setQrPassword(null); }}
        footer={null}
        width={420}
      >
        <div style={{ textAlign: 'center' }}>
          <QRCodeSVG
            value={JSON.stringify({
              app: 'vscrm',
              host: window.location.hostname,
              port: window.location.port || (window.location.protocol === 'https:' ? '443' : '80'),
              user: master.user?.username || '',
              ...(qrPassword ? { pass: qrPassword } : {}),
            })}
            size={240}
            includeMargin
          />
          <div style={{ marginTop: 14, fontSize: 13, lineHeight: '20px' }}>
            <div><b>{master.full_name || master.user?.username}</b></div>
            <div>Логин: <Tag color="blue">{master.user?.username || '-'}</Tag></div>
            {qrPassword && (
              <div>Пароль: <Tag color="red" style={{ fontFamily: 'monospace' }}>{qrPassword}</Tag></div>
            )}
            <div style={{ color: '#888' }}>
              Сервер: {window.location.hostname}:{window.location.port || (window.location.protocol === 'https:' ? '443' : '80')}
            </div>
          </div>
          <p style={{ fontSize: 12, color: '#888', marginTop: 12, marginBottom: 0 }}>
            В приложении: «📷 Сканировать QR-код» → наведите камеру.<br />
            {qrPassword
              ? 'Адрес, логин и пароль подставятся автоматически — вход выполнится сразу.'
              : 'Адрес сервера и логин подставятся автоматически, останется ввести пароль.'}
          </p>
          {qrPassword && (
            <div style={{ marginTop: 10, fontSize: 12, color: '#d4380d', background: '#fff7e6', border: '1px solid #ffd591', borderRadius: 6, padding: '8px 10px' }}>
              ⚠️ Прежний пароль мастера больше не действует. Сохраните новый или отсканируйте QR.
            </div>
          )}
          {!qrPassword && isAdmin && (
            <Popconfirm
              title="Сгенерировать новый пароль?"
              description="Текущий пароль мастера перестанет работать. Новый будет показан здесь и попадёт в QR для автовхода."
              okText="Сгенерировать"
              cancelText="Отмена"
              onConfirm={handleResetMasterPassword}
            >
              <Button type="primary" icon={<KeyOutlined />} loading={qrResetting} style={{ marginTop: 14 }}>
                🔑 Новый пароль + QR для автовхода
              </Button>
            </Popconfirm>
          )}
          {!qrPassword && !isAdmin && (
            <p style={{ fontSize: 12, color: '#aaa', marginTop: 12, marginBottom: 0 }}>
              Генерация пароля и QR с автовходом доступна только администратору.
            </p>
          )}
        </div>
      </Modal>

      <Row gutter={16}>
        <Col span={14}>
          <Card
            title="Профиль мастера"
            extra={
              <Space>
                {!editing ? (
                  <>
                    <Button icon={<EditOutlined />} onClick={handleEdit}>Редактировать</Button>
                    <Button icon={<BarChartOutlined />} onClick={() => fetchStats()} loading={statsLoading}>Статистика</Button>
                    <Popconfirm title="Удалить мастера?" onConfirm={handleDelete} okText="Да" cancelText="Нет">
                      <Button danger icon={<DeleteOutlined />}>Удалить</Button>
                    </Popconfirm>
                  </>
                ) : (
                  <>
                    <Button icon={<CloseOutlined />} onClick={() => setEditing(false)}>Отмена</Button>
                    <Button type="primary" icon={<SaveOutlined />} onClick={() => form.submit()} loading={saving}>Сохранить</Button>
                  </>
                )}
              </Space>
            }
          >
            {!editing ? (
              <Descriptions column={2} size="small">
                <Descriptions.Item label="Логин">{master.user?.username || '-'}</Descriptions.Item>
                <Descriptions.Item label="Email">{master.user?.email || '-'}</Descriptions.Item>
                <Descriptions.Item label="Имя">{master.user?.first_name || '-'}</Descriptions.Item>
                <Descriptions.Item label="Фамилия">{master.user?.last_name || '-'}</Descriptions.Item>
                <Descriptions.Item label="Телефон">{master.phone}</Descriptions.Item>
                <Descriptions.Item label="Район">{master.region?.name || '-'}</Descriptions.Item>
                <Descriptions.Item label="Доступен">
                  <Tag color={master.is_available ? 'green' : 'red'}>{master.is_available ? 'Да' : 'Нет'}</Tag>
                </Descriptions.Item>
                <Descriptions.Item label="График работы">
                  {(master as any).work_schedule ? (
                    <span>
                      <Tag color={(master as any).work_schedule.source === 'master' ? 'purple' : 'default'}>
                        🗓 {(master as any).work_schedule.text}
                      </Tag>
                      {(master as any).work_schedule.source === 'system' && (
                        <Text type="secondary" style={{ fontSize: 11 }}>по графику системы</Text>
                      )}
                    </span>
                  ) : '—'}
                </Descriptions.Item>
                <Descriptions.Item label="Учёт пробега">
                  {(master as any).has_vehicle === false ? (
                    <Tag color="default">🚫 Без автомобиля — топливо не оплачивается</Tag>
                  ) : (master as any).mileage_all_time ? (
                    <Tag color="blue">🚗 За всё время (от дома до дома)</Tag>
                  ) : (
                    <Tag>⏱ Только в рабочее время</Tag>
                  )}
                </Descriptions.Item>
                <Descriptions.Item label="Дата регистрации">{dayjs(master.created_at).format('DD.MM.YYYY')}</Descriptions.Item>
              </Descriptions>
            ) : (
              <Form form={form} layout="vertical" onFinish={handleSave}>
                <Row gutter={16}>
                  <Col span={12}>
                    <Form.Item name="username" label="Логин" rules={[{ required: true }]}>
                      <Input />
                    </Form.Item>
                  </Col>
                  <Col span={12}>
                    <Form.Item name="password" label="Пароль (оставьте пустым, чтобы не менять)">
                      <Input.Password placeholder="Новый пароль" />
                    </Form.Item>
                  </Col>
                </Row>
                <Row gutter={16}>
                  <Col span={12}>
                    <Form.Item name="first_name" label="Имя"><Input /></Form.Item>
                  </Col>
                  <Col span={12}>
                    <Form.Item name="last_name" label="Фамилия"><Input /></Form.Item>
                  </Col>
                </Row>
                <Row gutter={16}>
                  <Col span={12}>
                    <Form.Item name="email" label="Email"><Input /></Form.Item>
                  </Col>
                  <Col span={12}>
                    <Form.Item name="phone" label="Телефон" rules={[{ required: true }]}>
                      <Input />
                    </Form.Item>
                  </Col>
                </Row>
                <Row gutter={16}>
                  <Col span={12}>
                    <Form.Item name="region_id" label="Район">
                      <Select placeholder="Выберите район" options={regions.map((r) => ({ value: r.id, label: r.name }))} />
                    </Form.Item>
                  </Col>
                  <Col span={12}>
                    <Form.Item name="is_available" label="Доступен" valuePropName="checked">
                      <Switch />
                    </Form.Item>
                  </Col>
                </Row>
                <Divider titlePlacement="start" style={{ fontSize: 12, margin: '8px 0' }}>🚗 Автомобиль и топливо</Divider>
                <Form.Item
                  name="has_vehicle"
                  label="Есть автомобиль"
                  valuePropName="checked"
                  extra="Выключено — топливо не оплачивается (расход = 0), мастер может открывать смену без одометра и машины в смене"
                >
                  <Switch />
                </Form.Item>
                <Form.Item
                  noStyle
                  shouldUpdate={(prev, cur) => prev.has_vehicle !== cur.has_vehicle}
                >
                  {({ getFieldValue }) => getFieldValue('has_vehicle') !== false ? (
                    <>
                <Row gutter={16}>
                  <Col span={12}>
                    <Form.Item name="vehicle_name" label="Автомобиль">
                      <Input placeholder="Лада Веста, О123АА78" />
                    </Form.Item>
                  </Col>
                  <Col span={12}>
                    <Form.Item name="fuel_type" label="Топливо">
                      <Select options={[
                        { value: 'ai92', label: 'Бензин АИ-92' },
                        { value: 'ai95', label: 'Бензин АИ-95' },
                        { value: 'ai98', label: 'Бензин АИ-98' },
                        { value: 'dt', label: 'Дизель' },
                        { value: 'gas', label: 'Газ' },
                        { value: 'electric', label: 'Электро' },
                      ]} />
                    </Form.Item>
                  </Col>
                </Row>
                <Row gutter={16}>
                  <Col span={12}>
                    <Form.Item name="fuel_consumption" label="Расход (л/100 км)">
                      <InputNumber min={0} max={100} step={0.1} style={{ width: '100%' }} />
                    </Form.Item>
                  </Col>
                  <Col span={12}>
                    <Form.Item name="fuel_price" label="Цена топлива (₽/л)">
                      <InputNumber min={0} step={0.5} style={{ width: '100%' }} />
                    </Form.Item>
                  </Col>
                </Row>
                    </>
                  ) : (
                    <Text type="secondary">
                      Автомобиля нет — топливо не оплачивается, одометр в смене не запрашивается.
                    </Text>
                  )}
                </Form.Item>
                <Divider titlePlacement="start" style={{ fontSize: 12, margin: '8px 0' }}>🗓 График работы (предполагаемый)</Divider>
                <Form.Item
                  name="work_days"
                  label="Рабочие дни"
                  extra="Ничего не выбрано — по графику из настроек системы (по умолчанию Пн–Пт, 09:00–18:00)"
                >
                  <Checkbox.Group
                    options={[
                      { label: 'Пн', value: 1 }, { label: 'Вт', value: 2 }, { label: 'Ср', value: 3 },
                      { label: 'Чт', value: 4 }, { label: 'Пт', value: 5 }, { label: 'Сб', value: 6 }, { label: 'Вс', value: 7 },
                    ]}
                  />
                </Form.Item>
                <Row gutter={16}>
                  <Col span={12}>
                    <Form.Item name="work_start" label="Начало работы">
                      <TimePicker format="HH:mm" minuteStep={15} style={{ width: '100%' }} placeholder="09:00" />
                    </Form.Item>
                  </Col>
                  <Col span={12}>
                    <Form.Item name="work_end" label="Конец работы">
                      <TimePicker format="HH:mm" minuteStep={15} style={{ width: '100%' }} placeholder="18:00" />
                    </Form.Item>
                  </Col>
                </Row>
                <Form.Item
                  name="mileage_all_time"
                  label="Топливо «от дома и до дома»"
                  valuePropName="checked"
                  extra="Включено — топливо считается по всему пробегу за день (включая дорогу домой и из дома), выключено — только пробег в рабочее время"
                >
                  <Switch />
                </Form.Item>
              </Form>
            )}

            {/* Карта GPS */}
            {master.traccar_device && (
              <>
                <Divider />
                <Card title="GPS-местоположение" size="small"
                  extra={
                    <Button icon={<ReloadOutlined />} loading={gpsLoading} size="small" onClick={handleUpdateGps}>
                      Обновить GPS
                    </Button>
                  }
                >
                  {(gpsData?.ok || master.traccar_device.last_latitude != null) ? (
                    <MasterMap
                      latitude={gpsData?.latitude ?? master.traccar_device.last_latitude}
                      longitude={gpsData?.longitude ?? master.traccar_device.last_longitude}
                      masterName={master.full_name || master.user?.username}
                      speed={gpsData?.speed ?? master.traccar_device.last_speed}
                      height="300px"
                    />
                  ) : (
                    <div style={{ textAlign: 'center', padding: 20, color: '#999' }}>Нет данных о местоположении</div>
                  )}
                  {gpsData?.error && (
                    <div style={{ marginTop: 8, color: '#ff4d4f', fontSize: 12 }}>{gpsData.error}</div>
                  )}
                  {master.traccar_device.last_update && (
                    <div style={{ marginTop: 8, color: '#888', fontSize: 12 }}>
                      Обновлено: {new Date(master.traccar_device.last_update).toLocaleString('ru-RU')}
                      {' · '}
                      {master.traccar_device.is_online ? '🟢 Онлайн' : '🔴 Офлайн'}
                    </div>
                  )}
                </Card>
              </>
            )}
          </Card>
        </Col>

        {/* Статистика */}
        <Col span={10}>
          {stats && (
            <Card
              title={`📊 Статистика: ${stats.period?.date_from ? dayjs(stats.period.date_from).format('DD.MM.YYYY') + ' — ' + dayjs(stats.period.date_to).format('DD.MM.YYYY') : stats.month}`}
              extra={
                <Space>
                  <Select
                    size="small"
                    value={statsRange}
                    style={{ width: 150 }}
                    onChange={v => setStatsRange(v)}
                    options={[
                      { value: 'month', label: 'Текущий месяц' },
                      { value: 'prev', label: 'Прошлый месяц' },
                      { value: 'quarter', label: '3 месяца' },
                      { value: 'year', label: 'Год' },
                      { value: 'all', label: 'Всё время' },
                    ]}
                  />
                  <Button size="small" icon={<ReloadOutlined />} onClick={() => fetchStats()} loading={statsLoading} />
                </Space>
              }
            >
              <Divider style={{ margin: '4px 0 12px' }}>Заявки</Divider>
              <Row gutter={[12, 16]}>
                <Col span={12}>
                  <Statistic title="Создано за период" value={stats.total_orders} />
                </Col>
                <Col span={12}>
                  <Statistic title="Закрыто за период" value={stats.closed_orders ?? stats.completed_orders} valueStyle={{ color: '#3f8600' }} />
                </Col>
                <Col span={12}>
                  <Statistic title="В работе сейчас" value={stats.in_work ?? 0} />
                </Col>
                <Col span={12}>
                  <Statistic title="Просрочено сейчас" value={stats.overdue_orders} valueStyle={{ color: stats.overdue_orders > 0 ? '#cf1322' : undefined }} />
                </Col>
                <Col span={12}>
                  <Statistic title="Среднее выполнение" value={stats.avg_completion_hours} suffix="раб. ч" precision={1} />
                </Col>
                <Col span={12}>
                  <Statistic title="Среднее принятие" value={(stats.avg_accept_hours ?? 0) as number} suffix="раб. ч" precision={1} />
                </Col>
              </Row>

              {(stats.on_time != null || stats.late != null) && (
                <>
                  <Divider style={{ margin: '12px 0' }}>Сроки (SLA)</Divider>
                  <Space wrap>
                    <Tag color="green">В срок: {stats.on_time ?? 0}</Tag>
                    <Tag color={(stats.late ?? 0) > 0 ? 'red' : 'default'}>С опозданием: {stats.late ?? 0}</Tag>
                    {stats.on_time_percent != null && (
                      <Tag color={stats.on_time_percent >= 90 ? 'green' : stats.on_time_percent >= 70 ? 'orange' : 'red'}>
                        {stats.on_time_percent}% в срок
                      </Tag>
                    )}
                  </Space>
                </>
              )}

              <Divider style={{ margin: '12px 0' }}>Деньги</Divider>
              <Row gutter={[12, 16]}>
                <Col span={12}>
                  <Statistic title="Стоимость закрытых заявок" value={stats.total_cost} suffix="₽" precision={2} valueStyle={{ color: '#1890ff' }} />
                </Col>
                <Col span={12}>
                  <Statistic title="Принято оплат за период" value={stats.paid_total ?? 0} suffix="₽" precision={2} valueStyle={{ color: '#3f8600' }} />
                </Col>
                <Col span={12}>
                  <Statistic
                    title={`Наличные на руках${stats.cash_pending_count ? ` (${stats.cash_pending_count} заяв.)` : ''}`}
                    value={stats.cash_pending ?? 0}
                    suffix="₽"
                    precision={2}
                    valueStyle={{ color: (stats.cash_pending ?? 0) > 0 ? '#cf1322' : undefined }}
                  />
                </Col>
                <Col span={12}>
                  <Statistic
                    title={`Сдано в кассу${stats.cash_submitted_count ? ` (${stats.cash_submitted_count} заяв.)` : ''}`}
                    value={stats.cash_submitted ?? 0}
                    suffix="₽"
                    precision={2}
                  />
                </Col>
              </Row>

              {stats.payments_by_method && Object.keys(stats.payments_by_method).length > 0 && (
                <div style={{ marginTop: 8 }}>
                  {Object.entries(stats.payments_by_method).map(([m, sum]) => (
                    <Tag key={m} color={m === 'cash' ? 'green' : 'blue'}>
                      {m === 'cash' ? '💵 Наличные' : m === 'card' ? '💳 Карта' : m === 'transfer' ? '🏦 Перевод' : m === 'online' ? '🌐 Онлайн' : m}: {Number(sum).toLocaleString('ru-RU')} ₽
                    </Tag>
                  ))}
                </div>
              )}

              <Row gutter={[12, 12]} style={{ marginTop: 8 }}>
                <Col span={12}>
                  <Statistic title="💵 Наличные за период" value={stats.cash_total ?? 0} suffix="₽" precision={2} valueStyle={{ color: '#3f8600' }} />
                </Col>
                <Col span={12}>
                  <Statistic title="💳 На карту за период" value={stats.card_total ?? 0} suffix="₽" precision={2} valueStyle={{ color: '#1677ff' }} />
                </Col>
              </Row>

              <Divider style={{ margin: '12px 0' }}>Пробег и топливо за период</Divider>
              <Row gutter={[12, 12]}>
                <Col span={8}>
                  <Statistic title="Пробег в рабочее время" value={stats.work_distance_km ?? 0} suffix="км" precision={1} valueStyle={{ color: '#3f8600' }} />
                </Col>
                <Col span={8}>
                  <Statistic title="Пробег за всё время" value={stats.distance_km ?? 0} suffix="км" precision={1} valueStyle={{ color: '#8c8c8c' }} />
                </Col>
                <Col span={8}>
                  <Statistic
                    title={`К учёту для топлива${stats.mileage_all_time ? ' (от дома до дома)' : ''}`}
                    value={stats.billable_km ?? 0}
                    suffix="км"
                    precision={1}
                    valueStyle={{ color: '#1677ff' }}
                  />
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    {stats.mileage_all_time
                      ? 'топливо по всему пробегу'
                      : 'топливо только в рабочее время'}
                  </Text>
                </Col>
              </Row>
              <Row gutter={[12, 12]} style={{ marginTop: 8 }}>
                <Col span={8}>
                  <Statistic title="Топливо" value={stats.fuel_liters ?? 0} suffix="л" precision={2} />
                </Col>
                <Col span={8}>
                  <Statistic title="Стоимость топлива" value={stats.fuel_cost ?? 0} suffix="₽" precision={2} />
                </Col>
                <Col span={8}>
                  <Statistic
                    title={`Заправлено по журналу${stats.fuel_records_count ? ` (${stats.fuel_records_count})` : ''}`}
                    value={stats.fuel_filled_liters ?? 0}
                    suffix="л"
                    precision={2}
                    valueStyle={{ color: '#cf1322' }}
                  />
                  {(stats.fuel_filled_cost ?? 0) > 0 && (
                    <Text type="secondary" style={{ fontSize: 11 }}>
                      {Number(stats.fuel_filled_cost).toLocaleString('ru-RU')} ₽
                    </Text>
                  )}
                </Col>
              </Row>
              {(stats.distance_km ?? 0) > 0 && stats.has_vehicle === false && (
                <Text type="secondary" style={{ fontSize: 12, marginTop: 4, display: 'block' }}>
                  🚫 У мастера нет автомобиля — топливо не оплачивается (расход по норме и стоимость = 0).
                </Text>
              )}
              {(stats.distance_km ?? 0) > 0 && stats.has_vehicle !== false && (stats.fuel_price ?? 0) === 0 && (
                <Text type="warning" style={{ fontSize: 12 }}>
                  ⚠ Цена топлива не задана — стоимость не считается. Укажите «Цена топлива (₽/л)» в карточке мастера.
                </Text>
              )}

              <Divider style={{ margin: '12px 0' }}>Одометр автомобиля мастера</Divider>
              <Row gutter={[12, 12]}>
                <Col span={8}>
                  <Statistic
                    title={`Одометр авто${stats.odometer_shifts ? ` (${stats.odometer_shifts} см.)` : ''}`}
                    value={stats.odometer_km ?? 0}
                    suffix="км"
                    precision={1}
                    valueStyle={{ color: '#722ed1' }}
                  />
                </Col>
                <Col span={8}>
                  <Statistic title="Пробег по GPS за смены" value={stats.shift_gps_km ?? 0} suffix="км" precision={1} />
                </Col>
                <Col span={8}>
                  <Statistic
                    title="Расхождение с GPS"
                    value={stats.odometer_diff_km ?? 0}
                    suffix="км"
                    precision={1}
                    valueStyle={{
                      color: Math.abs(stats.odometer_diff_percent ?? 0) > 20 ? '#cf1322' : '#3f8600',
                    }}
                  />
                  {stats.odometer_diff_percent != null && (
                    <Text type="secondary" style={{ fontSize: 11 }}>
                      {stats.odometer_diff_percent > 0 ? '+' : ''}{stats.odometer_diff_percent}% к GPS
                    </Text>
                  )}
                </Col>
              </Row>
              {(stats.odometer_shifts ?? 0) === 0
                && !(shifts?.items || []).some((s: any) => s.odometer_start != null) && (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  Одометр не вводился — мастер вводит пробег с одометра при открытии и закрытии смены в приложении.
                </Text>
              )}

              <Divider style={{ margin: '12px 0' }}>По типам (создано за период)</Divider>
              <Descriptions size="small" column={2}>
                {Object.entries(stats.by_type || {}).map(([t, cnt]) => (
                  <Descriptions.Item key={t} label={ORDER_TYPE_LABELS[t] || t}>{cnt}</Descriptions.Item>
                ))}
              </Descriptions>
            </Card>
          )}          <Divider />
          <Card
            title="🚗 Пробег и топливо"
            size="small"
            extra={
              <Space wrap>
                <Select size="small" value={mileagePeriod} style={{ width: 110 }}
                  onChange={v => { setMileagePeriod(v); fetchMileage(v, mileageDate); }}
                  options={[
                    { value: 'day', label: 'День' },
                    { value: 'week', label: '7 дней' },
                    { value: 'month', label: 'Месяц' },
                  ]} />
                <DatePicker size="small" value={dayjs(mileageDate)} allowClear={false}
                  onChange={d => {
                    const value = d ? d.format('YYYY-MM-DD') : mileageDate;
                    setMileageDate(value);
                    fetchMileage(mileagePeriod, value);
                  }} />
                <Button size="small" icon={<ReloadOutlined />} loading={mileageLoading}
                  onClick={() => fetchMileage(mileagePeriod, mileageDate, true)}>
                  Синхронизировать
                </Button>
                <Dropdown
                  trigger={['click']}
                  menu={{
                    items: [
                      { key: 'day', label: '🖨 За день' },
                      { key: 'week', label: '🖨 За неделю (7 дней)' },
                      { key: 'month', label: '🖨 За календарный месяц' },
                    ],
                    onClick: ({ key }) => printMileageReport(key as 'day' | 'week' | 'month'),
                  }}
                >
                  <Button size="small" type="primary" icon={<PrinterOutlined />}>Печать</Button>
                </Dropdown>
              </Space>
            }
          >
            <Row gutter={[12, 12]}>
              <Col span={8}><Statistic title="В рабочее время" value={mileage?.total_work_distance_km || 0} suffix="км" precision={1} valueStyle={{ color: '#3f8600' }} /></Col>
              <Col span={8}><Statistic title="За всё время" value={mileage?.total_distance_km || 0} suffix="км" precision={1} valueStyle={{ color: '#8c8c8c' }} /></Col>
              <Col span={8}>
                <Statistic
                  title={`К учёту${mileage?.mileage_all_time ? ' (от дома до дома)' : ''}`}
                  value={mileage?.total_billable_km || 0}
                  suffix="км"
                  precision={1}
                  valueStyle={{ color: '#1677ff' }}
                />
              </Col>
            </Row>
            <Row gutter={[12, 12]} style={{ marginTop: 8 }}>
              <Col span={8}><Statistic title="Топливо" value={mileage?.total_fuel_liters || 0} suffix="л" precision={2} /></Col>
              <Col span={8}><Statistic title="Стоимость" value={mileage?.total_fuel_cost || 0} suffix="₽" precision={2} /></Col>
            </Row>
            <div style={{ marginTop: 6, color: '#888', fontSize: 12 }}>
              {mileage?.has_vehicle === false
                ? 'У мастера нет автомобиля — топливо не оплачивается, одометр не требуется. '
                : (mileage?.mileage_all_time
                  ? 'Топливо «от дома и до дома» — учитывается весь пробег. '
                  : 'Топливо считается только за пробег в рабочее время. ')}
              {mileage?.has_vehicle === false ? '' : `${mileage?.fuel_type || '—'} · расход ${mileage?.fuel_consumption ?? '—'} л/100 км${mileage?.fuel_price ? ` · ${mileage.fuel_price} ₽/л` : ' · цена топлива не задана'}`}
              {mileage?.total_app_distance_km > 0 ? ` · по приложению ${mileage.total_app_distance_km} км` : ''}
            </div>
            {(mileage?.total_distance_km ?? 0) > 0 && mileage?.has_vehicle !== false && !mileage?.fuel_price && (
              <div style={{ marginTop: 4 }}>
                <Text type="warning" style={{ fontSize: 12 }}>
                  ⚠ Цена топлива не задана — стоимость топлива не считается (укажите «Цена топлива (₽/л)» в карточке мастера)
                </Text>
              </div>
            )}
            <Table
              style={{ marginTop: 8 }}
              dataSource={mileage?.days || []}
              rowKey="date"
              size="small"
              pagination={false}
              loading={mileageLoading}
              locale={{ emptyText: 'Нет данных за период. Нажмите «Синхронизировать».' }}
              columns={[
                { title: 'Дата', dataIndex: 'date', key: 'date', render: (v: string) => dayjs(v).format('DD.MM.YYYY') },
                { title: 'В раб. время, км', dataIndex: 'work_distance_km', key: 'wkm', render: (v: number) => Number(v || 0).toFixed(1) },
                { title: 'За всё время, км', dataIndex: 'distance_km', key: 'km', render: (v: number) => Number(v || 0).toFixed(1) },
                { title: 'Точек', dataIndex: 'points_count', key: 'points' },
                { title: 'л', dataIndex: 'fuel_liters', key: 'liters', render: (v: number) => Number(v || 0).toFixed(2) },
                { title: '₽', dataIndex: 'fuel_cost', key: 'cost', render: (v: number) => Number(v || 0).toFixed(0) },
              ]}
            />
            <div style={{ marginTop: 12 }}>
              <div style={{ marginBottom: 6, fontSize: 12, color: '#888' }}>
                🔵 линия и метка — GPS-маяк · 🟠 метки — точки, где отбило приложение
              </div>
              <MasterTrackMap points={mileage?.points || []} height="320px" />
            </div>
          </Card>

          <Divider />
          <Card
            title="⛽ Заправки мастера"
            size="small"
            extra={
              <Button size="small" type="primary" icon={<PlusOutlined />} onClick={openFuelModal}>
                Добавить заправку
              </Button>
            }
          >
            <Row gutter={[12, 12]}>
              <Col span={8}>
                <Statistic title="Заправлено" value={fuelRecords?.total_liters || 0} suffix="л" precision={2} />
              </Col>
              <Col span={8}>
                <Statistic title="Сумма заправок" value={fuelRecords?.total_cost || 0} suffix="₽" precision={2} />
              </Col>
              <Col span={8}>
                <Statistic title="Записей" value={fuelRecords?.count || 0} />
              </Col>
            </Row>
            <div style={{ marginTop: 6, color: '#888', fontSize: 12 }}>
              Заправки видит и мастер в приложении (будет добавлено позже).
              Расход по норме за этот же период — в разделе «Пробег и топливо» выше.
            </div>
            <Table
              style={{ marginTop: 8 }}
              dataSource={fuelRecords?.items || []}
              rowKey="id"
              size="small"
              loading={fuelLoading}
              pagination={{ pageSize: 10 }}
              locale={{ emptyText: 'Заправок пока нет — нажмите «Добавить заправку»' }}
              columns={[
                { title: 'Дата', dataIndex: 'filled_at', key: 'filled_at', width: 110,
                  render: (v: string) => dayjs(v).format('DD.MM.YYYY') },
                { title: 'Литры', dataIndex: 'liters', key: 'liters', width: 90, align: 'right' as const,
                  render: (v: any) => <b>{Number(v || 0).toFixed(2)}</b> },
                { title: 'Топливо', dataIndex: 'fuel_type_display', key: 'ft', width: 130 },
                { title: 'Цена ₽/л', dataIndex: 'price_per_liter', key: 'price', width: 100, align: 'right' as const,
                  render: (v: any) => Number(v || 0) > 0 ? Number(v).toFixed(2) : '—' },
                { title: 'Сумма ₽', dataIndex: 'total_cost', key: 'cost', width: 110, align: 'right' as const,
                  render: (v: any) => Number(v || 0) > 0 ? Number(v).toFixed(2) : '—' },
                { title: 'Одометр', dataIndex: 'odometer', key: 'odometer', width: 110,
                  render: (v: any) => v ? `${Number(v).toLocaleString('ru-RU')} км` : '—' },
                { title: 'АЗС', dataIndex: 'station', key: 'station', ellipsis: true },
                { title: 'Примечание', dataIndex: 'notes', key: 'notes', ellipsis: true },
                { title: '', key: 'del', width: 50,
                  render: (_: any, r: any) => (
                    <Popconfirm title="Удалить заправку?" onConfirm={() => handleDeleteFuel(r.id)}>
                      <Button size="small" danger icon={<DeleteOutlined />} />
                    </Popconfirm>
                  ) },
              ]}
            />
          </Card>

          <Divider />
          <Title level={5}><ToolOutlined /> Оборудование и инструменты мастера</Title>
          <Tabs
            defaultActiveKey="materials"
            items={[
              {
                key: 'materials',
                label: `📦 Материалы (${(card?.materials || []).length})`,
                children: (
                  <Table
                    dataSource={card?.materials || []}
                    loading={cardLoading}
                    rowKey={(r, i) => `mat-${r.inventory_item_id || i}`}
                    size="small"
                    pagination={false}
                    columns={[
                      { title: 'Номенклатура', dataIndex: 'name', key: 'name' },
                      { title: 'Выдано', dataIndex: 'issued', key: 'issued' },
                      { title: 'Использовано', dataIndex: 'used', key: 'used' },
                      { title: 'Остаток', dataIndex: 'remaining', key: 'remaining',
                        render: (v: number) => <Tag color={v > 0 ? 'orange' : 'green'}>{v}</Tag>
                      },
                      {
                        title: '', key: 'actions', width: 140,
                        render: (_: any, r: any) => r.remaining > 0 ? (
                          <Button size="small" danger icon={<SendOutlined />}
                            onClick={() => { setReqReturnItem(r); setReqReturnQty(1); setReqReturnModal(true); }}>
                            Запросить сдачу
                          </Button>
                        ) : null,
                      },
                    ]}
                    locale={{ emptyText: 'Материалов нет' }}
                  />
                ),
              },
              {
                key: 'tools',
                label: `🔧 Инструменты (${(card?.tools || []).length})`,
                children: (
                  <Table
                    dataSource={card?.tools || []}
                    loading={cardLoading}
                    rowKey={(r) => `tool-${r.id}`}
                    size="small"
                    pagination={false}
                    columns={[
                      { title: 'Инструмент', dataIndex: 'name', key: 'name' },
                      { title: 'Тип', dataIndex: 'tool_type', key: 'type' },
                      { title: 'Инв. №', dataIndex: 'serial_number', key: 'sn', render: (v: string) => v || '—' },
                      {
                        title: '', key: 'actions', width: 140,
                        render: (_: any, r: any) => (
                          <Button size="small" danger icon={<SendOutlined />}
                            onClick={() => { setReqToolReturnItem(r); setReqToolReturnModal(true); }}>
                            Запросить сдачу
                          </Button>
                        ),
                      },
                    ]}
                    locale={{ emptyText: 'Инструментов нет' }}
                  />
                ),
              },
              {
                key: 'requests',
                label: `↩ Запросы возврата (${(card?.return_requests || []).length})`,
                children: (
                  <Table
                    dataSource={card?.return_requests || []}
                    loading={cardLoading}
                    rowKey={(r) => `req-${r.id}`}
                    size="small"
                    pagination={false}
                    columns={[
                      { title: 'Позиция', dataIndex: 'item_name', key: 'name' },
                      { title: 'Тип', dataIndex: 'item_type_display', key: 'type' },
                      { title: 'Кол-во', dataIndex: 'quantity', key: 'qty' },
                      { title: 'Серийник', dataIndex: 'serial_number', key: 'sn', render: (v: string) => v || '—' },
                      {
                        title: 'Статус', dataIndex: 'status_display', key: 'status',
                        render: (s: string, r: any) => {
                          const color = r.status === 'pending' ? 'orange' : r.status === 'submitted' ? 'blue' : 'green';
                          return <Tag color={color}>{s}</Tag>;
                        },
                      },
                      { title: 'Дата', dataIndex: 'created_at', key: 'date',
                        render: (v: string) => v ? new Date(v).toLocaleDateString('ru-RU') : '—'
                      },
                      {
                        title: '', key: 'actions', width: 120,
                        render: (_: any, r: any) => r.status === 'submitted' ? (
                          <Button size="small" type="primary" icon={<CheckCircleOutlined />}
                            onClick={async () => {
                              await api.post(`/return-requests/${r.id}/accept/`);
                              message.success('Позиция принята на склад');
                              fetchCard();
                            }}>
                            Принять
                          </Button>
                        ) : r.status === 'pending' ? (
                          <Popconfirm title="Удалить запрос?" onConfirm={async () => {
                            await api.delete(`/return-requests/${r.id}/`);
                            message.success('Запрос удалён');
                            fetchCard();
                          }}>
                            <Button size="small" danger>Удалить</Button>
                          </Popconfirm>
                        ) : null,
                      },
                    ]}
                    locale={{ emptyText: 'Запросов нет' }}
                  />
                ),
              },
              {
                key: 'orders',
                label: `📋 Ордера приёмки (${(card?.return_orders || []).length})`,
                children: (
                  <Table
                    dataSource={card?.return_orders || []}
                    loading={cardLoading}
                    rowKey={(r) => `ro-${r.id}`}
                    size="small"
                    pagination={false}
                    columns={[
                      { title: '№', dataIndex: 'id', key: 'id' },
                      {
                        title: 'Статус', dataIndex: 'status_display', key: 'status',
                        render: (s: string, r: any) => {
                          const color = r.status === 'pending' ? 'blue' : r.status === 'completed' ? 'green' : 'default';
                          return <Tag color={color}>{s}</Tag>;
                        },
                      },
                      { title: 'Позиций', key: 'cnt', render: (_: any, r: any) => (r.items || []).length },
                      { title: 'Создан', dataIndex: 'created_at', key: 'date',
                        render: (v: string) => v ? new Date(v).toLocaleString('ru-RU') : '—'
                      },
                      {
                        title: '', key: 'actions', width: 120,
                        render: (_: any, r: any) => (
                          <Button size="small" type="primary" icon={<ImportOutlined />}
                            onClick={() => { setAcceptOrder(r); setAcceptModal(true); }}>
                            Приёмка
                          </Button>
                        ),
                      },
                    ]}
                    locale={{ emptyText: 'Ордеров нет' }}
                  />
                ),
              },
            ]}
          />

          <Divider />
          <Button type="primary" icon={<ShopOutlined />} onClick={async () => {
            const res = await api.get('/inventory/', { params: { page_size: 300, status: 'in_stock' } });
            setWarehouseItems(res.data.results || res.data);
            setIssueQty({});
            setIssueModal(true);
          }}>
            Выдать материал / ЗИП
          </Button>
        </Col>
      </Row>

      {/* Смены мастера */}
      <Card
        style={{ marginTop: 16 }}
        title={<span>🕒 Смены мастера</span>}
        size="small"
        extra={
          <Space>
            {shifts?.active_shift && (
              <Tag color="green">На смене с {dayjs(shifts.active_shift.started_at).format('HH:mm')}</Tag>
            )}
            <Button size="small" icon={<ReloadOutlined />} loading={shiftsLoading} onClick={fetchShifts} />
          </Space>
        }
      >
        {/* Табличка с показаниями одометра по текущей / последней смене */}
        {(() => {
          const s = shifts?.active_shift || (shifts?.items || [])[0];
          if (!s) return null;
          const hasStart = s.odometer_start != null;
          const hasEnd = s.odometer_end != null;
          return (
            <Card
              size="small"
              style={{
                marginBottom: 12,
                background: s.is_active ? '#f6ffed' : '#fafafa',
                borderColor: s.is_active ? '#b7eb8f' : undefined,
              }}
              title={s.is_active
                ? <span>🚗 Одометр автомобиля — смена идёт (открыта {dayjs(s.started_at).format('DD.MM в HH:mm')})</span>
                : <span>🚗 Одометр автомобиля — последняя смена ({dayjs(s.started_at).format('DD.MM HH:mm')})</span>}
            >
              <Row gutter={16}>
                <Col span={8}>
                  <Statistic
                    title="Начальный пробег (одометр)"
                    value={hasStart ? Number(s.odometer_start).toLocaleString('ru-RU') : '—'}
                    suffix={hasStart ? 'км' : undefined}
                    valueStyle={{ color: hasStart ? '#1677ff' : '#8c8c8c', fontSize: 22 }}
                  />
                </Col>
                <Col span={8}>
                  <Statistic
                    title="Пробег на конец смены (одометр)"
                    value={hasEnd ? Number(s.odometer_end).toLocaleString('ru-RU') : '—'}
                    suffix={hasEnd ? 'км' : undefined}
                    valueStyle={{ color: hasEnd ? '#52c41a' : '#8c8c8c', fontSize: 22 }}
                  />
                  {!hasEnd && (
                    <Text type="secondary" style={{ fontSize: 11 }}>
                      {s.is_active
                        ? 'введёт при закрытии смены'
                        : (s.auto_closed
                          ? 'смена закрыта автоматически — мастер введёт пробег при открытии следующей'
                          : 'не введён')}
                    </Text>
                  )}
                </Col>
                <Col span={8}>
                  <Statistic
                    title="Пробег за смену по одометру"
                    value={s.odometer_km ? Number(s.odometer_km).toFixed(1) : '—'}
                    suffix={s.odometer_km ? 'км' : undefined}
                    valueStyle={{ color: '#722ed1', fontSize: 22 }}
                  />
                  <Text type="secondary" style={{ fontSize: 11 }}>
                    по GPS: {Number(s.gps_km || 0).toFixed(1)} км
                  </Text>
                </Col>
              </Row>
            </Card>
          );
        })()}

        {(shifts?.items || []).length === 0 ? (
          <Text type="secondary">Смен ещё не было</Text>
        ) : (
          <Table
            dataSource={shifts?.items || []}
            rowKey="id"
            size="small"
            loading={shiftsLoading}
            pagination={{ pageSize: 10, showSizeChanger: false }}
            columns={[
              {
                title: 'Дата', dataIndex: 'started_at', key: 'date', width: 110,
                render: (v: string) => dayjs(v).format('DD.MM.YYYY'),
              },
              {
                title: 'Открыл', dataIndex: 'started_at', key: 'start', width: 90,
                render: (v: string) => dayjs(v).format('HH:mm'),
              },
              {
                title: 'Закрыл', dataIndex: 'ended_at', key: 'end', width: 130,
                render: (v: string | null, r: any) => v
                  ? (
                    <span>
                      {dayjs(v).format('HH:mm')}
                      {r.auto_closed && (
                        <Tooltip title="Смена закрыта автоматически — мастер забыл закрыть вечером">
                          <Tag color="orange" style={{ marginLeft: 4 }}>авто</Tag>
                        </Tooltip>
                      )}
                    </span>
                  )
                  : (r.is_active ? <Tag color="green">сейчас на смене</Tag> : '—'),
              },
              {
                title: 'Часов', dataIndex: 'hours_worked', key: 'hours', width: 80,
                render: (v: number) => v ? `${v} ч` : '—',
              },
              {
                title: 'Заявок', key: 'orders', width: 150,
                render: (_: any, r: any) => (
                  <span>
                    <Tag color="green">{r.orders_completed}</Tag>
                    <Text type="secondary" style={{ fontSize: 11 }}>из {r.orders_total}</Text>
                  </span>
                ),
              },
              {
                title: 'Перенесено', dataIndex: 'orders_postponed', key: 'postp', width: 100,
                render: (v: number) => v ? <Tag color="orange">{v}</Tag> : '—',
              },
              {
                title: 'Осталось', dataIndex: 'orders_not_done', key: 'left', width: 100,
                render: (v: number) => v ? <Tag color="red">{v}</Tag> : '—',
              },
              {
                title: 'Одометр начало', dataIndex: 'odometer_start', key: 'odo_start', width: 120,
                render: (v: number | null) => v != null
                  ? <Text strong>{Number(v).toLocaleString('ru-RU')}</Text>
                  : '—',
              },
              {
                title: 'Одометр конец', dataIndex: 'odometer_end', key: 'odo_end', width: 130,
                render: (v: number | null, r: any) => v != null
                  ? <Text strong>{Number(v).toLocaleString('ru-RU')}</Text>
                  : (r.is_active ? <Tag color="green">смена идёт</Tag> : '—'),
              },
              {
                title: 'За смену, км', key: 'odo_km', width: 110,
                render: (_: any, r: any) => r.odometer_km
                  ? <Text strong style={{ color: '#722ed1' }}>{Number(r.odometer_km).toFixed(1)}</Text>
                  : '—',
              },
              {
                title: 'GPS, км', dataIndex: 'gps_km', key: 'gps', width: 90,
                render: (v: number) => v ? Number(v).toFixed(1) : '—',
              },
              {
                title: 'Расхождение', key: 'diff', width: 130,
                render: (_: any, r: any) => {
                  if (r.odometer_diff_km == null) return '—';
                  const diff = Number(r.odometer_diff_km);
                  const pct = r.gps_km ? Math.round((diff / r.gps_km) * 100) : null;
                  return (
                    <Tooltip title="Одометр минус GPS">
                      <Text strong style={{ color: Math.abs(pct ?? 0) > 20 ? '#cf1322' : '#3f8600' }}>
                        {diff > 0 ? '+' : ''}{diff.toFixed(1)} км{pct != null ? ` (${pct > 0 ? '+' : ''}${pct}%)` : ''}
                      </Text>
                    </Tooltip>
                  );
                },
              },
            ]}
          />
        )}
      </Card>

      {/* История заявок мастера */}
      <Card
        style={{ marginTop: 16 }}
        title={<span>📋 История заявок мастера</span>}
        size="small"
        extra={
          <Space wrap>
            <Segmented
              size="small"
              value={historyPeriod}
              onChange={(v) => setHistoryPeriod(v as any)}
              options={[
                { value: 'day', label: 'День' },
                { value: 'week', label: 'Неделя' },
                { value: 'month', label: 'Месяц' },
                { value: 'year', label: 'Год' },
                { value: 'all', label: 'Все' },
                { value: 'custom', label: 'Период' },
              ]}
            />
            {historyPeriod === 'custom' && (
              <DatePicker.RangePicker
                size="small"
                value={historyRange}
                onChange={(v) => setHistoryRange(v)}
                format="DD.MM.YYYY"
              />
            )}
            <Select
              size="small"
              value={historyStatus}
              style={{ width: 140 }}
              onChange={(v) => setHistoryStatus(v)}
              options={[
                { value: 'all', label: 'Все статусы' },
                { value: 'done', label: 'Закрытые' },
                { value: 'active', label: 'В работе' },
                { value: 'cancelled', label: 'Отменённые' },
              ]}
            />
            <Button size="small" icon={<ReloadOutlined />} loading={historyLoading} onClick={fetchHistory} />
          </Space>
        }
      >
        <Row gutter={12} style={{ marginBottom: 8 }}>
          <Col span={6}><Statistic title="Заявок" value={history?.count ?? 0} /></Col>
          <Col span={6}><Statistic title="Период" value={history?.period ? `${dayjs(history.period.date_from).format('DD.MM.YY')} — ${dayjs(history.period.date_to).format('DD.MM.YY')}` : '—'} valueStyle={{ fontSize: 14 }} /></Col>
          <Col span={6}><Statistic title="Сумма по заявкам" value={history?.total_cost ?? 0} suffix="₽" precision={2} /></Col>
          <Col span={6}><Statistic title="Оплачено" value={history?.total_paid ?? 0} suffix="₽" precision={2} valueStyle={{ color: '#3f8600' }} /></Col>
        </Row>
        <Table
          dataSource={history?.items || []}
          rowKey="id"
          size="small"
          loading={historyLoading}
          pagination={{ pageSize: 20, showSizeChanger: false }}
          locale={{ emptyText: 'Заявок за период нет' }}
          onRow={(r) => ({
            onClick: () => navigate(`/orders/${r.id}`),
            style: { cursor: 'pointer' },
          })}
          columns={[
            {
              title: '№', dataIndex: 'number', key: 'number', width: 130,
              render: (v: string, r: any) => (
                <a onClick={(e) => { e.stopPropagation(); navigate(`/orders/${r.id}`); }}>{v}</a>
              ),
            },
            { title: 'Создана', dataIndex: 'created_at_display', key: 'created', width: 140 },
            { title: 'Тип', dataIndex: 'order_type_display', key: 'type', width: 150 },
            {
              title: 'Клиент', dataIndex: 'client_name', key: 'client',
              render: (v: string, r: any) => (
                <span>
                  {v || '—'}
                  {r.phone ? <div style={{ fontSize: 11, color: '#8c8c8c' }}>{r.phone}</div> : null}
                </span>
              ),
            },
            { title: 'Адрес', dataIndex: 'address', key: 'address', ellipsis: true },
            {
              title: 'Статус', dataIndex: 'status_display', key: 'status', width: 130,
              render: (v: string, r: any) => {
                const color = r.status === 'confirmed' ? 'green'
                  : r.status === 'completed' ? 'cyan'
                  : r.status === 'cancelled' ? 'default'
                  : 'orange';
                return (
                  <span>
                    <Tag color={color}>{v}</Tag>
                    {r.is_problem && <Tag color="red">проблемная</Tag>}
                    {r.on_time === false && <Tag color="volcano">просрочена</Tag>}
                  </span>
                );
              },
            },
            { title: 'Закрыта', dataIndex: 'completed_at_display', key: 'done', width: 140, render: (v: string) => v || '—' },
            {
              title: 'Стоимость', dataIndex: 'cost', key: 'cost', width: 110,
              render: (v: number) => v ? `${Number(v).toLocaleString('ru-RU')} ₽` : '—',
            },
            {
              title: 'Оплачено', dataIndex: 'paid', key: 'paid', width: 110,
              render: (v: number, r: any) => (
                v ? <Text type={r.is_paid ? 'success' : undefined}>{Number(v).toLocaleString('ru-RU')} ₽</Text> : '—'
              ),
            },
          ]}
        />
      </Card>

      {/* Модал: выдача материала */}
      <Modal title="Выдать материал мастеру" open={issueModal} onCancel={() => setIssueModal(false)} width={650} footer={null}>
        <Table
          dataSource={warehouseItems}
          rowKey="id"
          pagination={false}
          size="small"
          columns={[
            { title: 'Номенклатура', dataIndex: 'name', key: 'name' },
            { title: 'На складе', dataIndex: 'quantity', key: 'qty' },
            {
              title: 'Выдать', key: 'issue', width: 120,
              render: (_: any, item: any) => (
                <InputNumber min={0} max={item.quantity} value={issueQty[item.id] || 0}
                  onChange={v => setIssueQty(prev => ({ ...prev, [item.id]: v || 0 }))} style={{ width: 70 }} />
              ),
            },
          ]}
        />
        <Button type="primary" block style={{ marginTop: 12 }} onClick={async () => {
          const items = Object.entries(issueQty).filter(([, q]) => q > 0);
          if (items.length === 0) { message.warning('Выберите материалы'); return; }
          try {
            await api.post('/issue-orders/', {
              order_id: null, master_id: parseInt(id || '0'),
              items: items.map(([invId, qty]) => ({ inventory_item_id: parseInt(invId), quantity_issued: qty, source: 'warehouse' })),
              notes: 'Выдача со склада',
            });
            message.success('Материалы выданы');
            setIssueModal(false);
            setIssueQty({});
            fetchCard();
          } catch (e: any) { message.error(e?.response?.data?.error || 'Ошибка'); }
        }}>
          Выдать
        </Button>
      </Modal>

      {/* Модал: запрос возврата материала */}
      <Modal title="Запрос возврата материала" open={reqReturnModal}
        onCancel={() => setReqReturnModal(false)} onOk={async () => {
          try {
            await api.post('/return-requests/', {
              master_id: parseInt(id || '0'),
              item_type: 'material',
              inventory_item_id: reqReturnItem?.inventory_item_id,
              quantity: reqReturnQty,
              notes: 'Склад запросил возврат',
            });
            message.success('Запрос отправлен мастеру');
            setReqReturnModal(false);
            fetchCard();
          } catch (e: any) { message.error(e?.response?.data?.error || 'Ошибка'); }
        }} okText="Запросить" cancelText="Отмена">
        <p>Материал: <b>{reqReturnItem?.name}</b></p>
        <p>Количество к сдаче:</p>
        <InputNumber min={1} max={reqReturnItem?.remaining || 1} value={reqReturnQty}
          onChange={v => setReqReturnQty(v || 1)} style={{ width: 120 }} />
      </Modal>

      {/* Модал: запрос возврата инструмента */}
      <Modal title="Запрос возврата инструмента" open={reqToolReturnModal}
        onCancel={() => setReqToolReturnModal(false)} onOk={async () => {
          try {
            await api.post('/return-requests/', {
              master_id: parseInt(id || '0'),
              item_type: 'tool',
              tool_id: reqToolReturnItem?.id,
              quantity: 1,
              notes: 'Склад запросил возврат инструмента',
            });
            message.success('Запрос отправлен мастеру');
            setReqToolReturnModal(false);
            fetchCard();
          } catch (e: any) { message.error(e?.response?.data?.error || 'Ошибка'); }
        }} okText="Запросить" cancelText="Отмена">
        <p>Инструмент: <b>{reqToolReturnItem?.name}</b></p>
        <p>Инв. номер: {reqToolReturnItem?.serial_number || '—'}</p>
      </Modal>

      {/* Модал: приёмка ордера */}
      <Modal title={`Приёмка от мастера — ордер №${acceptOrder?.id}`} open={acceptModal}
        onCancel={() => setAcceptModal(false)} width={700} footer={[
          <Button key="close" onClick={() => { setAcceptModal(false); fetchCard(); }}>Закрыть</Button>,
          <Button key="complete" type="primary" icon={<CheckCircleOutlined />}
            onClick={async () => {
              try {
                await api.post(`/return-orders/${acceptOrder?.id}/complete/`);
                message.success('Приёмка завершена');
                setAcceptModal(false);
                fetchCard();
              } catch (e: any) { message.error(e?.response?.data?.error || 'Ошибка'); }
            }}>
            Завершить приёмку
          </Button>,
        ]}>
        <Table
          dataSource={acceptOrder?.items || []}
          rowKey={(r) => `roi-${r.id}`}
          pagination={false}
          size="small"
          columns={[
            { title: 'Позиция', dataIndex: 'name', key: 'name' },
            { title: 'К сдаче', dataIndex: 'quantity', key: 'qty' },
            { title: 'Серийник', dataIndex: 'serial_number', key: 'sn', render: (v: string) => v || '—' },
            {
              title: 'Принято', key: 'acc', width: 100,
              render: (_: any, r: any) => (
                <InputNumber min={0} max={r.quantity} value={r.quantity_accepted}
                  onChange={async (v) => {
                    await api.post(`/return-orders/${acceptOrder?.id}/accept_item/`, {
                      item_id: r.id, quantity_accepted: v || 0,
                    });
                    fetchCard();
                    const updated = acceptOrder?.items?.map((it: any) => it.id === r.id ? { ...it, quantity_accepted: v || 0 } : it);
                    setAcceptOrder({ ...acceptOrder, items: updated });
                  }} style={{ width: 70 }} />
              ),
            },
            {
              title: 'Состояние', key: 'cond', width: 170,
              render: (_: any, r: any) => (
                <Select
                  value={r.condition}
                  style={{ width: 150 }}
                  onChange={async (v) => {
                    await api.post(`/return-orders/${acceptOrder?.id}/accept_item/`, {
                      item_id: r.id, condition: v,
                    });
                    const updated = acceptOrder?.items?.map((it: any) => it.id === r.id ? { ...it, condition: v } : it);
                    setAcceptOrder({ ...acceptOrder, items: updated });
                  }}
                  options={[
                    { value: 'working', label: 'Рабочее' },
                    { value: 'broken', label: 'Сломанное' },
                    { value: 'repairable', label: 'Ремонтопригодное' },
                    { value: 'missing', label: 'Отсутствует' },
                  ]}
                />
              ),
            },
            {
              title: 'Примечание', key: 'notes', width: 150,
              render: (_: any, r: any) => (
                <Input size="small" defaultValue={r.notes} placeholder="Комментарий"
                  onBlur={async (e) => {
                    await api.post(`/return-orders/${acceptOrder?.id}/accept_item/`, {
                      item_id: r.id, notes: e.target.value,
                    });
                  }} />
              ),
            },
          ]}
          locale={{ emptyText: 'Позиций нет — мастер ещё ничего не сдал' }}
        />
      </Modal>

      {/* Модалка: заправка мастера */}
      <Modal title="⛽ Новая заправка" open={fuelModal} onCancel={() => setFuelModal(false)} footer={null} width={460}>
        <Form form={fuelForm} layout="vertical" onFinish={handleSaveFuel}>
          <Form.Item name="filled_at" label="Дата заправки" rules={[{ required: true, message: 'Укажите дату' }]}>
            <DatePicker style={{ width: '100%' }} format="DD.MM.YYYY" />
          </Form.Item>
          <Space style={{ width: '100%' }}>
            <Form.Item name="liters" label="Литров" rules={[{ required: true, message: 'Укажите литры' }]} style={{ width: 200 }}>
              <InputNumber min={0.01} step={1} style={{ width: '100%' }} placeholder="45" />
            </Form.Item>
            <Form.Item name="fuel_type" label="Топливо" style={{ width: 230 }}>
              <Select options={[
                { label: 'Бензин АИ-92', value: 'ai92' },
                { label: 'Бензин АИ-95', value: 'ai95' },
                { label: 'Бензин АИ-98', value: 'ai98' },
                { label: 'Дизель', value: 'dt' },
                { label: 'Газ', value: 'gas' },
                { label: 'Электро', value: 'electric' },
              ]} />
            </Form.Item>
          </Space>
          <Space style={{ width: '100%' }}>
            <Form.Item name="price_per_liter" label="Цена за литр (₽)" style={{ width: 200 }}
              extra="Сумма посчитается автоматически">
              <InputNumber min={0} step={0.5} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="odometer" label="Показание одометра (км)" style={{ width: 230 }}>
              <InputNumber min={0} step={1} style={{ width: '100%' }} />
            </Form.Item>
          </Space>
          <Form.Item name="station" label="АЗС"><Input placeholder="Например: Лукойл, ул. Ленина" /></Form.Item>
          <Form.Item name="notes" label="Примечание"><Input.TextArea rows={2} /></Form.Item>
          <Button type="primary" htmlType="submit" block loading={fuelSaving}>Сохранить</Button>
        </Form>
      </Modal>
    </div>
  );
};

export default MasterDetailPage;
