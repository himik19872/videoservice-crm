import React, { useState, useEffect } from 'react';
import {
  Typography, Card, Descriptions, Tag, Space, Button, Divider, Table, List,
  message, Spin, Modal, Form, Input, InputNumber, Select, Popconfirm, Tabs, Alert, Image, Checkbox,
  Upload, DatePicker, Empty,
} from 'antd';
import {
  ArrowLeftOutlined, PlusOutlined, EditOutlined, DeleteOutlined,
  PhoneOutlined, MailOutlined, DollarOutlined, CommentOutlined,
  HomeOutlined, StopOutlined, CheckCircleOutlined, FileAddOutlined,
  UploadOutlined, PaperClipOutlined,
} from '@ant-design/icons';
import { useNavigate, useParams, Link } from 'react-router-dom';
import api from '../services/api';
import { useAuth } from '../contexts/AuthContext';
import dayjs from 'dayjs';

const { Title, Text, Paragraph } = Typography;

const COMMENT_TYPES: Record<string, string> = {
  call: 'Звонок', email: 'Письмо', complaint: 'Жалоба',
  request: 'Запрос', meeting: 'Встреча', note: 'Заметка',
};

const SERVICE_TYPES: { label: string; value: string }[] = [
  { label: 'Домофон', value: 'intercom' },
  { label: 'Видеонаблюдение', value: 'video' },
  { label: 'Автоматика (ворота, шлагбаум)', value: 'gate' },
  { label: 'Прочее', value: 'other' },
];

const PAYMENT_METHODS: { label: string; value: string }[] = [
  { label: '🏦 Банковский перевод', value: 'bank' },
  { label: '💵 Наличные', value: 'cash' },
  { label: 'Другое', value: 'other' },
];

const CompanyDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user: currentUser } = useAuth();
  const role = (currentUser as any)?.role || '';
  // Вносить начисления/оплаты и менять договоры может бухгалтер или руководство
  const canEditPayments = ['accountant', 'admin', 'general_director', 'executive_director',
    'tech_director'].includes(role);
  const [company, setCompany] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  // Подчинённые данные
  const [buildings, setBuildings] = useState<any[]>([]);
  const [orders, setOrders] = useState<any[]>([]);
  const [contacts, setContacts] = useState<any[]>([]);
  const [comments, setComments] = useState<any[]>([]);
  const [payments, setPayments] = useState<any[]>([]);
  const [allBuildings, setAllBuildings] = useState<any[]>([]);
  const [tariffs, setTariffs] = useState<any[]>([]);
  const [estimates, setEstimates] = useState<any[]>([]);
  const [acts, setActs] = useState<any[]>([]);
  const [contracts, setContracts] = useState<any[]>([]);
  const [billing, setBilling] = useState<any>({ year: dayjs().year(), rows: [], totals: { charged: 0, paid: 0, debt: 0 } });
  const [billingYear, setBillingYear] = useState<number>(dayjs().year());
  const [tariffSummary, setTariffSummary] = useState<any>(null);

  // Модалки
  const [editOpen, setEditOpen] = useState(false);
  const [contactOpen, setContactOpen] = useState(false);
  const [commentOpen, setCommentOpen] = useState(false);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [addBldOpen, setAddBldOpen] = useState(false);
  const [terminateOpen, setTerminateOpen] = useState(false);
  const [createOrderOpen, setCreateOrderOpen] = useState(false);
  const [orderCreating, setOrderCreating] = useState(false);
  const [contractOpen, setContractOpen] = useState(false);
  const [editingContract, setEditingContract] = useState<any>(null);
  const [contractFile, setContractFile] = useState<File | null>(null);
  const [contractSaving, setContractSaving] = useState(false);
  const [payRow, setPayRow] = useState<any>(null);
  const [paySaving, setPaySaving] = useState(false);
  const [form] = Form.useForm();
  const [orderForm] = Form.useForm();
  const [contractForm] = Form.useForm();
  const [paymentForm] = Form.useForm();

  const fetchBilling = async (year: number) => {
    try {
      const res = await api.get(`/management-companies/${id}/billing/`, { params: { year } });
      setBilling(res.data || { year, rows: [], totals: { charged: 0, paid: 0, debt: 0 } });
    } catch { /* раздел может быть недоступен по правам */ }
  };

  const fetchAll = async () => {
    setLoading(true);
    try {
      // Дополнительные разделы грузим «мягко»: если один из них недоступен,
      // карточка УК всё равно откроется (раньше любая 404 роняла всю страницу)
      const empty = { data: [] as any[] };
      const [cRes, bRes, oRes, ctRes, cmRes, pRes, abRes, tRes, estRes, actRes, conRes] = await Promise.all([
        api.get(`/management-companies/${id}/`),
        api.get(`/management-companies/${id}/buildings/`).catch(() => empty),
        api.get(`/management-companies/${id}/orders/`).catch(() => empty),
        api.get(`/management-companies/${id}/contacts/`).catch(() => empty),
        api.get(`/management-companies/${id}/comments/`).catch(() => empty),
        api.get(`/management-companies/${id}/payments/`).catch(() => empty),
        api.get('/buildings/').catch(() => empty),
        api.get('/tariffs/').catch(() => empty),
        api.get(`/management-companies/${id}/estimates_list/`).catch(() => empty),
        api.get(`/management-companies/${id}/acts/`).catch(() => empty),
        api.get(`/management-companies/${id}/contracts/`).catch(() => empty),
      ]);
      setCompany(cRes.data);
      setBuildings(bRes.data || []);
      setOrders(oRes.data || []);
      setContacts(ctRes.data || []);
      setComments(cmRes.data || []);
      setPayments(pRes.data || []);
      setEstimates(estRes.data || []);
      setActs(actRes.data || []);
      setContracts(conRes.data || []);
      setAllBuildings(abRes.data.results || abRes.data || []);
      setTariffs(tRes.data.results || tRes.data || []);
      await fetchBilling(billingYear);
      api.get(`/management-companies/${id}/tariff_summary/`)
        .then(r => setTariffSummary(r.data))
        .catch(() => setTariffSummary(null));
    } catch { message.error('Ошибка загрузки'); navigate('/management-companies'); }
    finally { setLoading(false); }
  };

  useEffect(() => { fetchAll(); }, [id]);

  const openEdit = () => { form.setFieldsValue(company); setEditOpen(true); };
  const handleEdit = async (v: any) => {
    await api.patch(`/management-companies/${id}/`, v);
    message.success('Сохранено'); setEditOpen(false); fetchAll();
  };

  const handleToggleActive = () => {
    if (company.is_active) {
      setTerminateOpen(true);
    } else {
      api.post(`/management-companies/${id}/toggle_active/`, {}).then(() => fetchAll());
    }
  };
  const handleTerminate = async (v: any) => {
    await api.post(`/management-companies/${id}/toggle_active/`, { reason: v.reason });
    message.success('УК снята с обслуживания'); setTerminateOpen(false); fetchAll();
  };

  const handleAddBuilding = async (v: any) => {
    await api.post(`/management-companies/${id}/add_building/`, v);
    message.success('Дом добавлен'); setAddBldOpen(false); fetchAll();
  };
  const handleGenerateClients = async (bldId?: number) => {
    const payload: any = {};
    if (bldId) payload.building_id = bldId;
    const res = await api.post(`/management-companies/${id}/generate_clients/`, payload);
    message.success(`Создано квартир: ${res.data.clients_created || 0}`);
    fetchAll();
  };
  const handleRemoveBuilding = async (bldId: number) => {
    await api.post(`/management-companies/${id}/remove_building/`, { building_id: bldId });
    message.success('Дом отвязан'); fetchAll();
  };

  const handleAddContact = async (v: any) => {
    await api.post(`/management-companies/${id}/contacts/`, v);
    message.success('Контакт добавлен'); setContactOpen(false); fetchAll();
  };
  const handleDeleteContact = async (cid: number) => {
    await api.delete(`/management-companies/${id}/contacts/${cid}/`);
    message.success('Удалён'); fetchAll();
  };

  const handleAddComment = async (v: any) => {
    await api.post(`/management-companies/${id}/comments/`, v);
    message.success('Добавлено'); setCommentOpen(false); fetchAll();
  };

  // ── Договоры обслуживания ──
  const openContract = (c?: any) => {
    setEditingContract(c || null);
    setContractFile(null);
    contractForm.resetFields();
    if (c) {
      contractForm.setFieldsValue({
        ...c,
        signed_at: c.signed_at ? dayjs(c.signed_at) : null,
      });
    } else {
      contractForm.setFieldsValue({ service_type: 'intercom', is_active: true, monthly_amount: 0 });
    }
    setContractOpen(true);
  };

  const handleSaveContract = async (v: any) => {
    setContractSaving(true);
    try {
      const fd = new FormData();
      fd.append('title', v.title || '');
      fd.append('service_type', v.service_type || 'other');
      fd.append('number', v.number || '');
      fd.append('signed_at', v.signed_at ? dayjs(v.signed_at).format('YYYY-MM-DD') : '');
      fd.append('monthly_amount', String(v.monthly_amount ?? 0));
      fd.append('notes', v.notes || '');
      fd.append('is_active', v.is_active ? 'true' : 'false');
      if (contractFile) fd.append('file', contractFile);
      const opts = { headers: { 'Content-Type': 'multipart/form-data' } };
      if (editingContract) {
        await api.patch(`/management-companies/${id}/contracts/${editingContract.id}/`, fd, opts);
        message.success('Договор обновлён');
      } else {
        await api.post(`/management-companies/${id}/contracts/`, fd, opts);
        message.success('Договор добавлен');
      }
      setContractOpen(false);
      fetchAll();
    } catch (e: any) {
      message.error(e?.response?.data?.error || e?.response?.data?.detail || 'Ошибка сохранения договора');
    } finally {
      setContractSaving(false);
    }
  };

  const handleDeleteContract = async (cid: number) => {
    try {
      await api.delete(`/management-companies/${id}/contracts/${cid}/`);
      message.success('Договор удалён');
      fetchAll();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка удаления');
    }
  };

  // ── Внести начисление/оплату по договору за месяц ──
  const openPayment = (row: any) => {
    setPayRow(row);
    paymentForm.resetFields();
    paymentForm.setFieldsValue({
      amount_charged: row.charged,
      amount_paid: row.paid || (row.charged || 0),
      paid_at: row.paid_at ? dayjs(row.paid_at) : dayjs(),
      payment_method: row.payment_method || 'bank',
      document_number: row.document_number || '',
      notes: row.notes || '',
    });
    setPaymentOpen(true);
  };

  const handleSavePayment = async (v: any) => {
    if (!payRow) return;
    setPaySaving(true);
    try {
      await api.post(`/management-companies/${id}/payments/`, {
        contract: payRow.contract_id,
        period: payRow.period,
        amount_charged: v.amount_charged ?? 0,
        amount_paid: v.amount_paid ?? 0,
        paid_at: v.paid_at ? dayjs(v.paid_at).format('YYYY-MM-DD') : '',
        payment_method: v.payment_method || 'bank',
        document_number: v.document_number || '',
        notes: v.notes || '',
      });
      message.success('Сохранено');
      setPaymentOpen(false);
      await fetchBilling(billingYear);
      fetchAll();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка сохранения');
    } finally {
      setPaySaving(false);
    }
  };

  const handleCreateOrder = async (v: any) => {
    if (!company) return;
    setOrderCreating(true);
    try {
      const payload: any = {
        order_type: v.order_type || 'repair',
        description: v.description,
        priority: v.priority || 'medium',
        region_id: v.region_id || undefined,
        address: v.address || company.short_name || company.name,
        management_company_id: company.id,
        contract_required: v.contract_required ?? false,
        contract_note: v.contract_required ? (v.contract_note || '') : '',
        act_required: v.act_required ?? false,
      };
      if (v.building_id) payload.building_id = v.building_id;
      const res = await api.post('/orders/', payload);
      message.success(`Заявка #${res.data.number} создана`);
      setCreateOrderOpen(false);
      orderForm.resetFields();
      fetchAll();
      // Открыть заявку в новой вкладке
      navigate(`/orders/${res.data.id}`);
    } catch (e: any) {
      message.error(e?.response?.data?.detail || 'Ошибка создания заявки');
    } finally {
      setOrderCreating(false);
    }
  };

  if (loading) return <div style={{ textAlign: 'center', padding: 40 }}><Spin size="large" /></div>;
  if (!company) return null;

  const isTerminated = !company.is_active;

  const totalApartments = buildings.reduce((s: number, b: any) => s + (b.apartments_count || 0), 0);
  const totalClients = buildings.reduce((s: number, b: any) => s + (b.clients_count || 0), 0);

  return (
    <div>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <Space>
          <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/management-companies')}>Назад</Button>
          <Title level={3} style={{ margin: 0 }}>
            {company.short_name || company.name}
            {isTerminated && <Tag color="red" style={{ marginLeft: 8 }}>Снята с обслуживания</Tag>}
          </Title>
        </Space>
        <Space>
          <Button icon={<StopOutlined />} danger={company.is_active}
            onClick={handleToggleActive}
            type={company.is_active ? 'default' : 'primary'}>
            {company.is_active ? 'Снять с обслуживания' : 'Вернуть на обслуживание'}
          </Button>
          <Button icon={<FileAddOutlined />} type="primary" onClick={() => { orderForm.resetFields(); setCreateOrderOpen(true); }}>
            Создать заявку
          </Button>
          <Button icon={<EditOutlined />} onClick={openEdit}>Редактировать</Button>
        </Space>
      </Space>

      {/* Основная карточка */}
      <Card>
        <Descriptions column={4} size="small">
          <Descriptions.Item label="Полное название" span={2}>{company.name}</Descriptions.Item>
          <Descriptions.Item label="ИНН">{company.inn || '—'}</Descriptions.Item>
          <Descriptions.Item label="Телефон">{company.phone || '—'}</Descriptions.Item>
          <Descriptions.Item label="Оплата домофона">
            <Tag color={company.payment_method === 'erc' ? 'orange' : company.payment_method === 'mixed' ? 'purple' : 'green'}>
              {company.payment_method_display || '—'}
            </Tag>
          </Descriptions.Item>
          <Descriptions.Item label="№ договора">{company.contract_number || '—'}</Descriptions.Item>
          <Descriptions.Item label="Дата договора">{company.contract_date ? dayjs(company.contract_date).format('DD.MM.YYYY') : '—'}</Descriptions.Item>
          <Descriptions.Item label="Сумма/мес">{company.contract_amount ? `${company.contract_amount} ₽` : '—'}</Descriptions.Item>
          {isTerminated && (
            <>
              <Descriptions.Item label="Дата расторжения">{company.terminated_at ? dayjs(company.terminated_at).format('DD.MM.YYYY') : '—'}</Descriptions.Item>
              <Descriptions.Item label="Причина" span={3}>{company.termination_reason}</Descriptions.Item>
            </>
          )}
        </Descriptions>

        <Divider style={{ margin: '12px 0' }} />
        <Space size="large">
          <Text><HomeOutlined /> <strong>{buildings.length}</strong> домов</Text>
          <Text><strong>{totalApartments}</strong> квартир</Text>
          <Text>👥 <strong>{totalClients}</strong> клиентов</Text>
          <Text>📋 <strong>{orders.length}</strong> заявок</Text>
        </Space>
      </Card>

      <Tabs defaultActiveKey="buildings" style={{ marginTop: 16 }} items={[
        // ═══ Дома ═══
        {
          key: 'buildings', label: `🏠 Дома (${buildings.length})`,
          children: <div>
            <Space style={{ marginBottom: 12 }}>
              <Button icon={<PlusOutlined />} onClick={() => { form.resetFields(); setAddBldOpen(true); }}>Привязать дом</Button>
              {buildings.length > 0 && (
                <Popconfirm title="Создать квартиры и клиентов во ВСЕХ домах? Это может занять время." onConfirm={() => handleGenerateClients()}>
                  <Button type="primary" icon={<HomeOutlined />}>Сгенерировать квартиры</Button>
                </Popconfirm>
              )}
            </Space>
            <Table dataSource={buildings} rowKey="id" size="small" pagination={{ pageSize: 20 }}
              columns={[
                { title: 'Адрес', key: 'addr', render: (_: any, b: any) =>
                  <Link to={`/buildings/${b.id}`}>{b.street_name}, д. {b.house_number}{b.building_number ? ` корп. ${b.building_number}` : ''}</Link> },
                { title: 'Квартир', dataIndex: 'apartments_count', width: 80, align: 'right' as const },
                { title: 'Клиентов', dataIndex: 'clients_count', width: 80, align: 'right' as const,
                  render: (v: number) => <Tag color="blue">{v}</Tag> },
                { title: '', width: 140, render: (_: any, b: any) =>
                  <Space size="small">
                    {b.clients_count === 0 && (
                      <Popconfirm title="Создать квартиры из подъездов?" onConfirm={() => handleGenerateClients(b.id)}>
                        <Button size="small" type="primary" ghost>Создать квартиры</Button>
                      </Popconfirm>
                    )}
                    <Popconfirm title="Отвязать дом от УК?" onConfirm={() => handleRemoveBuilding(b.id)}>
                      <Button size="small" danger icon={<DeleteOutlined />} />
                    </Popconfirm>
                  </Space> },
              ]} locale={{ emptyText: 'Нет привязанных домов' }} />
          </div>
        },

        // ═══ Доходы по тарифам ═══
        {
          key: 'tariffs', label: `💵 Доходы по тарифам`,
          children: <div>
            {!tariffSummary ? <Empty description="Нет данных. Задайте тарифы в карточках домов / подъездов." /> : (
              <>
                <Alert
                  type="info"
                  showIcon
                  style={{ marginBottom: 12 }}
                  message={
                    <span>
                      Плановый доход с домов УК: <b style={{ fontSize: 18, color: '#52c41a' }}>
                        {Number(tariffSummary.total || 0).toFixed(2)} ₽/мес
                      </b> ({tariffSummary.buildings_count} домов)
                    </span>
                  }
                  description="Сумма = тариф с квартиры × количество квартир (в подъезде — по его тарифам, если заданы, иначе — по тарифам дома)."
                />
                <Table
                  dataSource={tariffSummary.buildings || []}
                  rowKey="building_id"
                  size="small"
                  pagination={{ pageSize: 30 }}
                  locale={{ emptyText: 'У домов УК не заданы тарифы' }}
                  columns={[
                    { title: 'Дом', key: 'addr', render: (_: any, r: any) =>
                      <Link to={`/buildings/${r.building_id}`}>{r.address}</Link> },
                    { title: 'Подъездов', dataIndex: 'entrances_count', key: 'ent', width: 100, align: 'right' as const },
                    { title: 'Квартир', dataIndex: 'apartments_count', key: 'kv', width: 90, align: 'right' as const },
                    { title: 'С квартиры', dataIndex: 'per_apartment', key: 'pa', width: 120, align: 'right' as const,
                      render: (v: any) => `${Number(v || 0).toFixed(2)} ₽` },
                    { title: 'В месяц', dataIndex: 'total', key: 'tot', width: 140, align: 'right' as const,
                      render: (v: any) => <Text strong style={{ color: Number(v || 0) > 0 ? '#52c41a' : undefined }}>
                        {Number(v || 0).toFixed(2)} ₽
                      </Text> },
                  ]}
                  summary={() => (
                    <Table.Summary.Row>
                      <Table.Summary.Cell index={0}><Text strong>Итого</Text></Table.Summary.Cell>
                      <Table.Summary.Cell index={1} />
                      <Table.Summary.Cell index={2} />
                      <Table.Summary.Cell index={3} />
                      <Table.Summary.Cell index={4} align="right">
                        <Text strong style={{ color: '#52c41a' }}>
                          {Number(tariffSummary.total || 0).toFixed(2)} ₽
                        </Text>
                      </Table.Summary.Cell>
                    </Table.Summary.Row>
                  )}
                />
              </>
            )}
          </div>
        },

        // ═══ Заявки ═══
        {
          key: 'orders', label: `📋 Заявки (${orders.length})`,
          children: <Table dataSource={orders} rowKey="id" size="small" pagination={{ pageSize: 20 }}
            columns={[
              { title: 'Номер', dataIndex: 'number', width: 150, render: (n: string, r: any) => <Link to={`/orders/${r.id}`}>#{n}</Link> },
              { title: 'Клиент', dataIndex: 'client_name', width: 160, render: (v: string) => v || '—' },
              { title: 'Адрес', dataIndex: 'address', width: 200, ellipsis: true, render: (v: string) => v || '—' },
              { title: 'Тип', dataIndex: 'order_type_display', width: 140, render: (t: string) => <Tag>{t}</Tag> },
              { title: 'Статус', dataIndex: 'status_display', width: 130, render: (t: string) => <Tag>{t}</Tag> },
              { title: 'Мастер', dataIndex: 'master_name', width: 160 },
              { title: 'Дата', dataIndex: 'created_at', width: 120, render: (d: string) => dayjs(d).format('DD.MM.YYYY') },
            ]} locale={{ emptyText: 'Заявок нет' }} />
        },

        // ═══ Акты выполненных работ (хранилище документов УК) ═══
        {
          key: 'acts', label: `📄 Акты (${acts.length})`,
          children: acts.length === 0
            ? <Alert type="info" showIcon message="Актов пока нет"
                description="Фото подписанных актов попадают сюда автоматически после закрытия заявки, если в ней было указано «Подписать акт выполненных работ»." />
            : <Table dataSource={acts} rowKey="id" size="small" pagination={{ pageSize: 20 }}
                columns={[
                  { title: 'Заявка', dataIndex: 'order_number', width: 150,
                    render: (n: string, r: any) => <Link to={`/orders/${r.order_id}`}>#{n}</Link> },
                  { title: 'Акт', key: 'file', width: 110,
                    render: (_: any, r: any) => r.file
                      ? <Image src={r.file} width={80} style={{ borderRadius: 6, border: '1px solid #eee' }} />
                      : '—' },
                  { title: 'Адрес', dataIndex: 'address', ellipsis: true },
                  { title: 'Мастер', dataIndex: 'master_name', width: 160, render: (v: string) => v || '—' },
                  { title: 'Загружен', dataIndex: 'uploaded_at', width: 140,
                    render: (d: string) => d ? dayjs(d).format('DD.MM.YYYY HH:mm') : '—' },
                  { title: '', key: 'dl', width: 120,
                    render: (_: any, r: any) => r.file
                      ? <Button size="small" href={r.file} target="_blank">Открыть</Button>
                      : null },
                ]} locale={{ emptyText: 'Актов нет' }} />
        },

        // ═══ Договоры обслуживания ═══
        {
          key: 'contracts', label: `📄 Договоры (${contracts.length})`,
          children: <div>
            {canEditPayments && (
              <Button icon={<PlusOutlined />} type="primary" onClick={() => openContract()}
                style={{ marginBottom: 12 }}>Добавить договор</Button>
            )}
            <Table dataSource={contracts} rowKey="id" size="small" pagination={false}
              columns={[
                { title: 'Предмет договора', dataIndex: 'title', ellipsis: true },
                { title: 'Услуга', dataIndex: 'service_type_display', width: 170,
                  render: (v: string) => <Tag color="blue">{v}</Tag> },
                { title: '№', dataIndex: 'number', width: 100, render: (v: string) => v || '—' },
                { title: 'Дата', dataIndex: 'signed_at', width: 100,
                  render: (d: string) => d ? dayjs(d).format('DD.MM.YYYY') : '—' },
                { title: 'Сумма/мес', dataIndex: 'monthly_amount', width: 120, align: 'right' as const,
                  render: (v: string) => `${Number(v || 0).toLocaleString('ru-RU')} ₽` },
                { title: 'Файл', key: 'file', width: 110,
                  render: (_: any, c: any) => c.file_url
                    ? <Button size="small" icon={<PaperClipOutlined />} href={c.file_url} target="_blank">Открыть</Button>
                    : <Text type="secondary">нет</Text> },
                { title: 'Статус', dataIndex: 'is_active', width: 100,
                  render: (v: boolean) => v ? <Tag color="green">Действует</Tag> : <Tag>Архив</Tag> },
                { title: '', key: 'act', width: 100,
                  render: (_: any, c: any) => canEditPayments ? (
                    <Space size="small">
                      <Button size="small" icon={<EditOutlined />} onClick={() => openContract(c)} />
                      <Popconfirm title="Удалить договор?" onConfirm={() => handleDeleteContract(c.id)}>
                        <Button size="small" danger icon={<DeleteOutlined />} />
                      </Popconfirm>
                    </Space>
                  ) : null },
              ]} locale={{ emptyText: 'Договоры не добавлены' }} />
          </div>
        },

        // ═══ Сметы ═══
        {
          key: 'estimates', label: `📑 Сметы (${estimates.length})`,
          children: <Table dataSource={estimates} rowKey="id" size="small" pagination={{ pageSize: 20 }}
            columns={[
              { title: 'Номер', dataIndex: 'number', width: 150, render: (n: string, r: any) => <Link to={`/estimates/${r.id}`}>{n}</Link> },
              { title: 'Название', dataIndex: 'name', ellipsis: true },
              { title: 'Статус', dataIndex: 'status_display', width: 130, render: (t: string) => {
                const colors: Record<string, string> = { 'Черновик': 'default', 'Отправлено': 'blue', 'Согласовано': 'green', 'Отклонено': 'red', 'В работе': 'orange', 'Завершено': 'green' };
                return <Tag color={colors[t] || 'default'}>{t}</Tag>;
              }},
              { title: 'Сумма', dataIndex: 'total', width: 130, align: 'right' as const, render: (v: string) => v ? `${Number(v).toLocaleString('ru-RU')} ₽` : '—' },
              { title: 'Дата', dataIndex: 'created_at', width: 120, render: (d: string) => dayjs(d).format('DD.MM.YYYY') },
            ]} locale={{ emptyText: 'Смет нет' }} />
        },

        // ═══ Контакты ═══
        {
          key: 'contacts', label: `📞 Контакты (${contacts.length})`,
          children: <div>
            <Button icon={<PlusOutlined />} onClick={() => { form.resetFields(); setContactOpen(true); }} style={{ marginBottom: 12 }}>Добавить</Button>
            <List dataSource={contacts} renderItem={(c: any) => (
              <List.Item actions={[
                <Popconfirm title="Удалить?" onConfirm={() => handleDeleteContact(c.id)}>
                  <Button size="small" danger icon={<DeleteOutlined />} />
                </Popconfirm>
              ]}>
                <List.Item.Meta title={`${c.name}${c.position ? ` — ${c.position}` : ''}`}
                  description={<Space>{c.phone && <><PhoneOutlined /> {c.phone}</>}{c.email && <><MailOutlined /> {c.email}</>}{c.notes}</Space>} />
              </List.Item>
            )} locale={{ emptyText: 'Нет контактов' }} />
          </div>
        },

        // ═══ История обращений ═══
        {
          key: 'comments', label: `💬 Обращения (${comments.length})`,
          children: <div>
            <Button icon={<PlusOutlined />} onClick={() => { form.resetFields(); setCommentOpen(true); }} style={{ marginBottom: 12 }}>Добавить</Button>
            <List dataSource={comments} renderItem={(c: any) => (
              <List.Item>
                <List.Item.Meta
                  title={<Space>{c.author_name && <Tag>{c.author_name}</Tag>}<Tag color="blue">{COMMENT_TYPES[c.comment_type] || c.comment_type}</Tag><Text type="secondary">{dayjs(c.created_at).format('DD.MM.YYYY HH:mm')}</Text></Space>}
                  description={<Text style={{ whiteSpace: 'pre-wrap' }}>{c.text}</Text>} />
              </List.Item>
            )} locale={{ emptyText: 'Нет обращений' }} />
          </div>
        },

        // ═══ Бухгалтерия: начисления и оплаты по договорам ═══
        {
          key: 'payments', label: `💰 Начисления и оплаты`,
          children: <div>
            <Space style={{ marginBottom: 12 }} wrap>
              <Text strong>Год:</Text>
              <Select
                value={billingYear}
                style={{ width: 110 }}
                options={Array.from({ length: 6 }, (_, i) => dayjs().year() - i).map(y => ({ label: String(y), value: y }))}
                onChange={(y) => { setBillingYear(y); fetchBilling(y); }}
              />
              <Tag color="blue">Начислено: {Number(billing?.totals?.charged || 0).toLocaleString('ru-RU')} ₽</Tag>
              <Tag color="green">Оплачено: {Number(billing?.totals?.paid || 0).toLocaleString('ru-RU')} ₽</Tag>
              <Tag color={(billing?.totals?.debt || 0) > 0 ? 'red' : 'default'}>
                Долг: {Number(billing?.totals?.debt || 0).toLocaleString('ru-RU')} ₽
              </Tag>
              {!canEditPayments && (
                <Text type="secondary">Начисления и оплаты вносит бухгалтер</Text>
              )}
            </Space>
            <Table dataSource={billing?.rows || []} rowKey="key" size="small"
              pagination={{ pageSize: 36 }} scroll={{ x: 1000 }}
              columns={[
                { title: 'Договор', dataIndex: 'contract_title', width: 200, ellipsis: true },
                { title: 'Услуга', dataIndex: 'service_type_display', width: 150,
                  render: (v: string) => <Tag color="blue">{v}</Tag> },
                { title: 'Месяц', dataIndex: 'period_label', width: 130 },
                { title: 'Начислено', dataIndex: 'charged', width: 120, align: 'right' as const,
                  render: (v: number) => `${Number(v || 0).toLocaleString('ru-RU')} ₽` },
                { title: 'Оплачено', dataIndex: 'paid', width: 120, align: 'right' as const,
                  render: (v: number) => <Text type={v > 0 ? undefined : 'secondary'}>{Number(v || 0).toLocaleString('ru-RU')} ₽</Text> },
                { title: 'Долг', dataIndex: 'debt', width: 120, align: 'right' as const,
                  render: (v: number) => v > 0
                    ? <Text type="danger">{Number(v).toLocaleString('ru-RU')} ₽</Text>
                    : <Text type="success">0 ₽</Text> },
                { title: 'Дата оплаты', dataIndex: 'paid_at', width: 110,
                  render: (d: string) => d ? dayjs(d).format('DD.MM.YYYY') : '—' },
                { title: 'Способ', dataIndex: 'payment_method_display', width: 160,
                  render: (v: string) => v ? <Tag>{v}</Tag> : '—' },
                { title: '№ п/п', dataIndex: 'document_number', width: 110, render: (v: string) => v || '—' },
                { title: 'Прим.', dataIndex: 'notes', width: 150, ellipsis: true },
                { title: '', key: 'act', width: 130, fixed: 'right' as const,
                  render: (_: any, r: any) => canEditPayments ? (
                    <Button size="small" type={r.payment_id ? 'default' : 'primary'} ghost
                      onClick={() => openPayment(r)}>
                      {r.payment_id ? 'Изменить' : 'Внести оплату'}
                    </Button>
                  ) : (r.payment_id ? <Tag color="green">внесено</Tag> : null) },
              ]} locale={{ emptyText: 'Добавьте договор — начисления появятся автоматически' }} />
          </div>
        },
      ]} />

      {/* Модалки */}
      <Modal title="Редактировать УК" open={editOpen} onCancel={() => setEditOpen(false)} footer={null} width={500}>
        <Form form={form} layout="vertical" onFinish={handleEdit}>
          <Form.Item name="name" label="Полное название"><Input /></Form.Item>
          <Form.Item name="short_name" label="Короткое"><Input /></Form.Item>
          <Form.Item name="payment_method" label="Способ оплаты">
            <Select options={[{ label: 'По договору', value: 'contract' }, { label: 'Через ЕРЦ', value: 'erc' }, { label: 'Смешанная', value: 'mixed' }]} />
          </Form.Item>
          <Form.Item name="contract_number" label="№ договора"><Input /></Form.Item>
          <Form.Item name="contract_date" label="Дата договора"><Input type="date" /></Form.Item>
          <Form.Item name="contract_amount" label="Сумма/мес"><InputNumber min={0} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="inn" label="ИНН"><Input /></Form.Item>
          <Form.Item name="phone" label="Телефон"><Input /></Form.Item>
          <Form.Item name="email" label="Email"><Input /></Form.Item>
          <Form.Item name="notes" label="Примечания"><Input.TextArea rows={3} /></Form.Item>
          <Button type="primary" htmlType="submit" block>Сохранить</Button>
        </Form>
      </Modal>

      <Modal title="Снять с обслуживания" open={terminateOpen} onCancel={() => setTerminateOpen(false)} footer={null}>
        <Form layout="vertical" onFinish={handleTerminate}>
          <Alert type="warning" showIcon style={{ marginBottom: 12 }}
            message="Клиенты этой УК будут помечены как снятые с обслуживания" />
          <Form.Item name="reason" label="Причина расторжения" rules={[{ required: true, message: 'Обязательно' }]}>
            <Input.TextArea rows={4} placeholder="Укажите причину..." />
          </Form.Item>
          <Button type="primary" htmlType="submit" danger block>Подтвердить снятие</Button>
        </Form>
      </Modal>

      <Modal title="Привязать дом" open={addBldOpen} onCancel={() => setAddBldOpen(false)} footer={null}>
        <Form layout="vertical" onFinish={handleAddBuilding}>
          <Form.Item name="building_id" label="Дом" rules={[{ required: true }]}>
            <Select showSearch placeholder="Выберите дом" filterOption={(input, option) => (option?.label as string || '').toLowerCase().includes(input.toLowerCase())}
              options={allBuildings.map((b: any) => ({
                label: `${b.street_name}, д. ${b.house_number}${b.building_number ? ' корп. ' + b.building_number : ''} (${b.city})`,
                value: b.id,
              }))} />
          </Form.Item>
          <Button type="primary" htmlType="submit" block>Привязать</Button>
        </Form>
      </Modal>

      <Modal title="Добавить контакт" open={contactOpen} onCancel={() => setContactOpen(false)} footer={null}>
        <Form form={form} layout="vertical" onFinish={handleAddContact}>
          <Form.Item name="name" label="ФИО" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="position" label="Должность"><Input /></Form.Item>
          <Form.Item name="phone" label="Телефон"><Input /></Form.Item>
          <Form.Item name="email" label="Email"><Input /></Form.Item>
          <Form.Item name="notes" label="Примечания"><Input.TextArea rows={2} /></Form.Item>
          <Button type="primary" htmlType="submit">Добавить</Button>
        </Form>
      </Modal>

      <Modal title="Добавить обращение" open={commentOpen} onCancel={() => setCommentOpen(false)} footer={null}>
        <Form form={form} layout="vertical" onFinish={handleAddComment}>
          <Form.Item name="comment_type" label="Тип" initialValue="note">
            <Select options={Object.entries(COMMENT_TYPES).map(([k, v]) => ({ label: v, value: k }))} />
          </Form.Item>
          <Form.Item name="text" label="Текст" rules={[{ required: true }]}><Input.TextArea rows={4} /></Form.Item>
          <Button type="primary" htmlType="submit">Добавить</Button>
        </Form>
      </Modal>

      <Modal title={editingContract ? 'Редактировать договор' : 'Новый договор обслуживания'}
        open={contractOpen} onCancel={() => setContractOpen(false)} footer={null} width={520}>
        <Form form={contractForm} layout="vertical" onFinish={handleSaveContract}>
          <Form.Item name="title" label="Предмет договора" rules={[{ required: true, message: 'Укажите название' }]}>
            <Input placeholder="Например: Обслуживание домофонов" />
          </Form.Item>
          <Form.Item name="service_type" label="Услуга" rules={[{ required: true }]}>
            <Select options={SERVICE_TYPES} />
          </Form.Item>
          <Space style={{ width: '100%' }}>
            <Form.Item name="number" label="№ договора" style={{ width: 200 }}><Input /></Form.Item>
            <Form.Item name="signed_at" label="Дата договора" style={{ width: 200 }}>
              <DatePicker style={{ width: '100%' }} format="DD.MM.YYYY" />
            </Form.Item>
          </Space>
          <Form.Item name="monthly_amount" label="Сумма начисления в месяц (₽)"
            extra="Подставляется в начисления по этому договору, бухгалтер может скорректировать за конкретный месяц">
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="Файл договора (PDF / скан)">
            <Upload
              beforeUpload={(f) => { setContractFile(f); return false; }}
              maxCount={1}
              onRemove={() => setContractFile(null)}
              fileList={contractFile ? [{ uid: '-1', name: contractFile.name }] : []}
            >
              <Button icon={<UploadOutlined />}>Выбрать файл</Button>
            </Upload>
            {editingContract?.file_url && !contractFile && (
              <div style={{ marginTop: 6 }}>
                <Button size="small" icon={<PaperClipOutlined />} href={editingContract.file_url} target="_blank">
                  Текущий файл
                </Button>
              </div>
            )}
          </Form.Item>
          <Form.Item name="notes" label="Примечания"><Input.TextArea rows={2} /></Form.Item>
          <Form.Item name="is_active" valuePropName="checked"><Checkbox>Договор действует</Checkbox></Form.Item>
          <Button type="primary" htmlType="submit" block loading={contractSaving}>Сохранить</Button>
        </Form>
      </Modal>

      <Modal title={payRow ? `Начисление: ${payRow.contract_title} — ${payRow.period_label}` : 'Начисление'}
        open={paymentOpen} onCancel={() => setPaymentOpen(false)} footer={null} width={480}>
        <Form form={paymentForm} layout="vertical" onFinish={handleSavePayment}>
          <Form.Item name="amount_charged" label="Начислено по тарифу (₽)">
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="amount_paid" label="Факт оплаты (₽)">
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="paid_at" label="Дата оплаты">
            <DatePicker style={{ width: '100%' }} format="DD.MM.YYYY" />
          </Form.Item>
          <Form.Item name="payment_method" label="Способ оплаты">
            <Select options={PAYMENT_METHODS} />
          </Form.Item>
          <Form.Item name="document_number" label="№ платёжного поручения / документа"><Input /></Form.Item>
          <Form.Item name="notes" label="Примечания"><Input.TextArea rows={2} /></Form.Item>
          <Button type="primary" htmlType="submit" block loading={paySaving}>Сохранить</Button>
        </Form>
      </Modal>

      {/* Модалка: создать заявку от имени УК */}
      <Modal
        title={`Новая заявка от ${company.short_name || company.name}`}
        open={createOrderOpen}
        onCancel={() => setCreateOrderOpen(false)}
        footer={null}
        width={500}
      >
        <Form form={orderForm} layout="vertical" onFinish={handleCreateOrder}>
          <Form.Item name="order_type" label="Тип заявки" initialValue="repair">
            <Select options={[
              { label: '🔧 Ремонт', value: 'repair' },
              { label: '🔌 Подключение', value: 'connection' },
              { label: '🛠️ Монтаж', value: 'installation' },
              { label: '📋 Обследование', value: 'inspection' },
              { label: '🔍 Сервисное ТО', value: 'maintenance' },
              { label: '📄 Договор на монтаж', value: 'contract_install' },
              { label: '📄 Договор на обслуживание', value: 'contract_service' },
              { label: '💰 Продажа', value: 'sale' },
            ]} />
          </Form.Item>
          <Form.Item name="building_id" label="Дом (опционально)">
            <Select
              showSearch allowClear placeholder="Без привязки к дому"
              filterOption={(input, option) => (option?.label as string || '').toLowerCase().includes(input.toLowerCase())}
              options={buildings.map((b: any) => ({
                label: `${b.street_name}, д. ${b.house_number}${b.building_number ? ' корп. ' + b.building_number : ''}`,
                value: b.id,
              }))}
            />
          </Form.Item>
          <Form.Item name="address" label="Адрес / описание места">
            <Input placeholder={`${company.short_name || company.name}`} />
          </Form.Item>
          <Form.Item name="description" label="Описание" rules={[{ required: true, message: 'Опишите проблему' }]}>
            <Input.TextArea rows={4} placeholder="Опишите, что нужно сделать..." />
          </Form.Item>
          <Form.Item name="priority" label="Приоритет" initialValue="medium">
            <Select options={[
              { label: '🟢 Низкий', value: 'low' },
              { label: '🟡 Средний', value: 'medium' },
              { label: '🟠 Высокий', value: 'high' },
              { label: '🔴 Срочный', value: 'urgent' },
            ]} />
          </Form.Item>
          <Form.Item name="contract_required" valuePropName="checked" style={{ marginBottom: 8 }}>
            <Checkbox>Заключить договор</Checkbox>
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(p, c) => p.contract_required !== c.contract_required}>
            {({ getFieldValue }) => getFieldValue('contract_required') ? (
              <Form.Item name="contract_note" label="Комментарий по договору (мастер увидит в заявке)"
                rules={[{ required: true, message: 'Укажите, что нужно сделать по договору' }]}>
                <Input.TextArea rows={2} />
              </Form.Item>
            ) : null}
          </Form.Item>
          <Form.Item name="act_required" valuePropName="checked"
            extra="Мастер загрузит фото подписанного акта, акт попадёт в карточку этой УК">
            <Checkbox>Подписать акт выполненных работ</Checkbox>
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={orderCreating}>
            Создать заявку
          </Button>
        </Form>
      </Modal>
    </div>
  );
};

export default CompanyDetailPage;
