import React, { useState, useEffect } from 'react';
import { Typography, Card, Descriptions, Tag, Space, Button, Divider, Table, message, Spin, List, Modal, Form, Select, InputNumber, Input, Popconfirm, Alert } from 'antd';
import { ArrowLeftOutlined, HomeOutlined, UserOutlined, EditOutlined, PlusOutlined, DeleteOutlined } from '@ant-design/icons';
import { useNavigate, useParams, Link } from 'react-router-dom';
import api from '../services/api';
import { useAuth } from '../contexts/AuthContext';
import { can } from '../utils/access';
import dayjs from 'dayjs';

const { Title, Text } = Typography;

const SYSTEM_TYPES: Record<string, string> = {
  intercom: 'Домофон', cctv: 'Видеонаблюдение', access_control: 'СКУД',
  dispatch: 'Диспетчеризация', auskue: 'АУСКУЭ', gate: 'Ворота',
  barrier: 'Шлагбаум', fire_alarm: 'Пож.сигнализация',
  elevator_dispatch: 'Лифты', other: 'Другое',
};

const EntranceDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const canManage = can(user, 'buildings_manage');
  const [entrance, setEntrance] = useState<any>(null);
  const [orders, setOrders] = useState<any[]>([]);
  const [apartments, setApartments] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [systems, setSystems] = useState<any[]>([]);
  const [summary, setSummary] = useState<any>(null);
  const [payStats, setPayStats] = useState<any>(null);
  const [payPeriod, setPayPeriod] = useState<string>('');
  const [tariffs, setTariffs] = useState<any[]>([]);
  const [sysModalOpen, setSysModalOpen] = useState(false);
  const [sysForm] = Form.useForm();

  useEffect(() => { fetchData(); }, [id]);

  const fetchData = async () => {
    setLoading(true);
    try {
      const [eRes, oRes, aRes] = await Promise.all([
        api.get(`/entrances/${id}/`),
        api.get(`/entrances/${id}/orders/`),
        api.get(`/entrances/${id}/apartments/`),
      ]);
      setEntrance(eRes.data);
      setOrders(oRes.data);
      setApartments(aRes.data);
      fetchSystems();
    } catch (e) { message.error('Ошибка загрузки'); navigate('/entrances'); }
    finally { setLoading(false); }
  };

  const fetchSystems = async () => {
    try {
      const [sRes, sumRes, tRes, payRes] = await Promise.all([
        api.get(`/entrances/${id}/systems/`).catch(() => ({ data: [] })),
        api.get(`/entrances/${id}/tariff_summary/`).catch(() => ({ data: null })),
        api.get('/tariffs/').catch(() => ({ data: [] })),
        api.get(`/entrances/${id}/payment_stats/`, { params: payPeriod ? { period: payPeriod } : {} }).catch(() => ({ data: null })),
      ]);
      setSystems(sRes.data || []);
      setSummary(sumRes.data);
      setTariffs(tRes.data?.results || tRes.data || []);
      setPayStats(payRes.data);
    } catch (e) { /* не критично */ }
  };

  const fetchPayStats = async (period: string) => {
    try {
      const res = await api.get(`/entrances/${id}/payment_stats/`, { params: period ? { period } : {} });
      setPayStats(res.data);
    } catch { /* не критично */ }
  };

  const monthLabel = (p: string) => {
    const parts = String(p).split('-');
    return `${String(Number(parts[1])).padStart(2, '0')}.${parts[0]}`;
  };

  const openSysAdd = () => { sysForm.resetFields(); setSysModalOpen(true); };
  const openSysEdit = (s: any) => {
    sysForm.setFieldsValue({
      id: s.id, system_type: s.system_type, tariff: s.tariff,
      monthly_amount: parseFloat(s.monthly_amount) || 0, notes: s.notes,
    });
    setSysModalOpen(true);
  };

  const handleSysSave = async (v: any) => {
    try {
      await api.post(`/entrances/${id}/systems/`, v);
      message.success(v.id ? 'Система обновлена' : 'Система добавлена');
      setSysModalOpen(false);
      fetchSystems();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка');
    }
  };

  const handleSysDelete = async (sysId: number) => {
    try {
      await api.delete(`/entrances/${id}/systems/${sysId}/`);
      message.success('Удалена');
      fetchSystems();
    } catch { message.error('Ошибка'); }
  };

  const handleTariffChange = (tariffId: number) => {
    const t = tariffs.find((x: any) => x.id === tariffId);
    const count = summary?.apartments_count || entrance?.apartments_count || 0;
    if (t && count) {
      sysForm.setFieldValue('monthly_amount', parseFloat(t.amount) * count);
    }
  };

  if (loading) return <div style={{ textAlign: 'center', padding: 40 }}><Spin size="large" /></div>;
  if (!entrance) return null;

  const bld = entrance.building_address || `Дом #${entrance.building}`;

  const orderCols = [
    { title: 'Номер', dataIndex: 'number', key: 'number', width: 140,
      render: (n: string, rec: any) => <Link to={`/orders/${rec.id}`}>#{n}</Link> },
    { title: 'Тип', dataIndex: 'order_type_display', key: 'type', width: 130, render: (t: string) => <Tag>{t}</Tag> },
    { title: 'Статус', dataIndex: 'status_display', key: 'status', width: 120, render: (t: string) => <Tag>{t}</Tag> },
    { title: 'Мастер', dataIndex: 'master_name', key: 'master', width: 180 },
    { title: 'Дата', dataIndex: 'created_at', key: 'date', width: 120, render: (d: string) => dayjs(d).format('DD.MM.YYYY') },
  ];

  return (
    <div>
      <Space style={{ marginBottom: 16 }}>
        <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/entrances')}>Назад</Button>
        <Title level={3} style={{ margin: 0 }}>🚪 {bld}, подъезд №{entrance.number}</Title>
        <Link to={`/buildings/${entrance.building}`}><Button icon={<HomeOutlined />}>Карточка дома</Button></Link>
        <Button
          type="primary"
          icon={<PlusOutlined />}
          onClick={() => navigate(`/orders/create?entrance_id=${entrance.id}`)}
        >
          Создать заявку
        </Button>
      </Space>

      <Card>
        <Descriptions column={3} size="small">
          <Descriptions.Item label="Дом">
            <Link to={`/buildings/${entrance.building}`}>{bld}</Link>
          </Descriptions.Item>
          <Descriptions.Item label="Подъезд №">{entrance.number}</Descriptions.Item>
          <Descriptions.Item label="Квартиры">{entrance.apartment_from && entrance.apartment_to ? `${entrance.apartment_from}–${entrance.apartment_to}` : `${entrance.apartments_count} кв.`}</Descriptions.Item>
          <Descriptions.Item label="IP-адрес">{entrance.ip_address || '—'}</Descriptions.Item>
          <Descriptions.Item label="Код доступа">{entrance.access_code ? <Tag color="green">{entrance.access_code}</Tag> : '—'}</Descriptions.Item>
          <Descriptions.Item label="Код программирования">{entrance.programming_code ? <Tag color="orange">{entrance.programming_code}</Tag> : '—'}</Descriptions.Item>
          <Descriptions.Item label="Старший/контакт">
            {entrance.contact_name || entrance.contact_phone
              ? <span>{entrance.contact_name || '—'}{entrance.contact_phone ? `, ${entrance.contact_phone}` : ''}</span>
              : '—'}
          </Descriptions.Item>
          {entrance.contact_role && <Descriptions.Item label="Роль контакта">{entrance.contact_role}</Descriptions.Item>}
          {entrance.notes && <Descriptions.Item label="Примечания" span={3}>{entrance.notes}</Descriptions.Item>}
        </Descriptions>
      </Card>

      {/* Сборы по ЕРЦ: начислено / оплачено / должники */}
      {payStats && payStats.apartments_erc > 0 && (
        <>
          <Divider />
          <Card
            title={`💵 Сборы по ЕРЦ за ${payStats.period ? monthLabel(payStats.period) : 'месяц'}`}
            extra={(payStats.periods && payStats.periods.length > 1) ? (
              <Space>
                <Text type="secondary" style={{ fontSize: 12 }}>Месяц:</Text>
                <Select
                  size="small"
                  style={{ width: 130 }}
                  value={payPeriod || payStats.period || undefined}
                  options={(payStats.periods || []).map((p: string) => ({ value: p, label: monthLabel(p) }))}
                  onChange={(v) => { setPayPeriod(v); fetchPayStats(v); }}
                />
              </Space>
            ) : null}
          >
            <Space size="large" wrap style={{ marginBottom: 12 }}>
              <div>
                <Text type="secondary">Квартир по ЕРЦ</Text>
                <div style={{ fontSize: 20, fontWeight: 700 }}>{payStats.apartments_erc}</div>
              </div>
              {payStats.mode === 'tariff' ? (
                <>
                  <div>
                    <Text type="secondary">Тариф с квартиры</Text>
                    <div style={{ fontSize: 20, fontWeight: 700, color: '#1677ff' }}>
                      {Number(payStats.per_apartment || 0).toFixed(2)} ₽
                    </div>
                  </div>
                  <div>
                    <Text type="secondary">Начислено за месяц</Text>
                    <div style={{ fontSize: 22, fontWeight: 700 }}>{Number(payStats.accrued || 0).toFixed(2)} ₽</div>
                  </div>
                  <div>
                    <Text type="secondary">Пришло за месяц ({payStats.paid_count} кв.)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700, color: '#52c41a' }}>
                      {Number(payStats.paid_amount || 0).toFixed(2)} ₽
                    </div>
                  </div>
                  <div>
                    <Text type="secondary">Не оплачено за месяц ({Math.max((payStats.apartments_erc || 0) - (payStats.paid_count || 0), 0)} кв.)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700, color: (payStats.unpaid_amount || 0) > 0 ? '#cf1322' : undefined }}>
                      {Number(payStats.unpaid_amount || 0).toFixed(2)} ₽
                    </div>
                  </div>
                  <div>
                    <Text type="secondary">Процент сбора</Text>
                    <div style={{ fontSize: 22, fontWeight: 700 }}>
                      <Tag color={payStats.percent >= 90 ? 'green' : payStats.percent >= 70 ? 'orange' : 'red'} style={{ fontSize: 16 }}>
                        {Number(payStats.percent || 0).toFixed(1)}%
                      </Tag>
                    </div>
                  </div>
                </>
              ) : (
                <>
                  <div>
                    <Text type="secondary">Начислено за месяц (ЕРЦ)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700 }}>{Number(payStats.erc_charged || 0).toFixed(2)} ₽</div>
                  </div>
                  <div>
                    <Text type="secondary">Пришло за месяц ({payStats.paid_count} кв.)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700, color: '#52c41a' }}>
                      {Number(payStats.erc_paid || 0).toFixed(2)} ₽
                    </div>
                  </div>
                  <div>
                    <Text type="secondary">Не оплачено за месяц ({Math.max((payStats.apartments_erc || 0) - (payStats.paid_count || 0), 0)} кв.)</Text>
                    <div style={{ fontSize: 22, fontWeight: 700, color: (payStats.erc_unpaid || 0) > 0 ? '#cf1322' : undefined }}>
                      {Number(payStats.erc_unpaid || 0).toFixed(2)} ₽
                    </div>
                  </div>
                  <div>
                    <Text type="secondary">Процент сбора</Text>
                    <div style={{ fontSize: 22, fontWeight: 700 }}>
                      <Tag color={payStats.percent_erc >= 90 ? 'green' : payStats.percent_erc >= 70 ? 'orange' : 'red'} style={{ fontSize: 16 }}>
                        {Math.min(Number(payStats.percent_erc || 0), 100).toFixed(1)}%
                      </Tag>
                    </div>
                  </div>
                </>
              )}
            </Space>
            {payStats.mode === 'tariff' && payStats.erc_charged > 0 && (
              <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 8 }}>
                За {payStats.period ? monthLabel(payStats.period) : 'месяц'} по файлам ЕРЦ:
                начислено {Number(payStats.erc_charged || 0).toFixed(2)} ₽,
                оплачено {Number(payStats.erc_paid || 0).toFixed(2)} ₽,
                не оплачено {Number(payStats.erc_unpaid || 0).toFixed(2)} ₽
              </Text>
            )}
            {payStats.mode !== 'tariff' && (
              <Alert
                type="info"
                showIcon
                style={{ marginBottom: 12 }}
                message="Тариф подъезда не задан — суммы показаны по данным ЕРЦ"
                description="Чтобы считать сборы по тарифу (тариф × количество квартир), добавьте систему в блоке «Системы и тарифы подъезда» ниже."
              />
            )}
            <Table
              dataSource={payStats.rows || []}
              rowKey="client_id"
              size="small"
              pagination={{ pageSize: 20, showSizeChanger: false }}
              onRow={(r: any) => ({ style: r.status === 'debt' ? { background: '#fff1f0' } : {} })}
              columns={[
                { title: 'Кв.', dataIndex: 'apartment', key: 'ap', width: 70 },
                { title: 'Жилец', dataIndex: 'name', key: 'nm',
                  render: (v: string, r: any) => <Link to={`/clients/${r.client_id}`}>{v || '—'}</Link> },
                { title: 'Л/с', dataIndex: 'account', key: 'acc', width: 140 },
                { title: 'Статус', dataIndex: 'status', key: 'st', width: 130,
                  render: (s: string) => {
                    const m: Record<string, { label: string; color: string }> = {
                      paid: { label: 'Оплачено', color: 'green' },
                      debt: { label: 'Должник', color: 'red' },
                      unpaid: { label: 'Не оплачено', color: 'orange' },
                      no_data: { label: 'Нет данных', color: 'default' },
                    };
                    const it = m[s] || m.no_data;
                    return <Tag color={it.color}>{it.label}</Tag>;
                  } },
                { title: 'Начислено ЕРЦ', dataIndex: 'erc_charged', key: 'ch', width: 130, align: 'right' as const,
                  render: (v: any) => `${Number(v || 0).toFixed(2)} ₽` },
                { title: 'Оплачено ЕРЦ', dataIndex: 'erc_paid', key: 'pd', width: 130, align: 'right' as const,
                  render: (v: any) => <Text style={{ color: Number(v || 0) > 0 ? '#52c41a' : '#bfbfbf' }}>{Number(v || 0).toFixed(2)} ₽</Text> },
                { title: 'Долг (всего)', dataIndex: 'erc_overdue', key: 'od', width: 120, align: 'right' as const,
                  render: (v: any) => Number(v || 0) > 0
                    ? <Text strong style={{ color: '#cf1322' }}>{Number(v).toFixed(2)} ₽</Text>
                    : <span style={{ color: '#bfbfbf' }}>—</span> },
              ]}
            />
          </Card>
        </>
      )}

      {/* Системы и тарифы подъезда */}
      <Divider />
      <Card
        title="⚙️ Системы и тарифы подъезда"
        extra={canManage && <Button size="small" icon={<PlusOutlined />} onClick={openSysAdd}>Добавить</Button>}
      >
        {summary && (
          <Space size="large" wrap style={{ marginBottom: 12 }}>
            <div>
              <Text type="secondary">Тариф с квартиры</Text>
              <div style={{ fontSize: 20, fontWeight: 700, color: '#1677ff' }}>
                {Number(summary.per_apartment || 0).toFixed(2)} ₽/мес
              </div>
            </div>
            <div>
              <Text type="secondary">Квартир в подъезде</Text>
              <div style={{ fontSize: 20, fontWeight: 700 }}>{summary.apartments_count}</div>
            </div>
            <div>
              <Text type="secondary">Итого с подъезда</Text>
              <div style={{ fontSize: 20, fontWeight: 700, color: '#52c41a' }}>
                {Number(summary.total || 0).toFixed(2)} ₽/мес
              </div>
            </div>
            <Tag color={summary.source === 'entrance' ? 'blue' : 'default'}>
              {summary.source === 'entrance' ? 'Свои тарифы подъезда' : 'Тарифы дома'}
            </Tag>
          </Space>
        )}
        {systems.length === 0 ? (
          <Text type="secondary">
            Нет своих систем подъезда — используются тарифы дома.
            {canManage ? ' Нажмите «Добавить», чтобы задать отдельные тарифы для этого подъезда.' : ''}
          </Text>
        ) : (
          <Table
            dataSource={systems}
            rowKey="id"
            size="small"
            pagination={false}
            columns={[
              { title: 'Система', dataIndex: 'system_type_display', key: 't', width: 180,
                render: (t: string) => <Tag color="blue">{t}</Tag> },
              { title: 'Тариф', dataIndex: 'tariff_name', key: 'tar', width: 160 },
              { title: 'Сумма/мес', dataIndex: 'monthly_amount', key: 'am', width: 130,
                render: (v: any) => <Text strong style={{ color: '#1677ff' }}>{Number(v || 0).toFixed(2)} ₽</Text> },
              { title: 'Прим.', dataIndex: 'notes', key: 'n', ellipsis: true },
              { title: '', key: 'act', width: 90,
                render: (_: any, r: any) => canManage && (
                  <Space size="small">
                    <Button size="small" icon={<EditOutlined />} onClick={() => openSysEdit(r)} />
                    <Popconfirm title="Удалить систему?" onConfirm={() => handleSysDelete(r.id)}>
                      <Button size="small" danger icon={<DeleteOutlined />} />
                    </Popconfirm>
                  </Space>
                ) },
            ]}
          />
        )}
      </Card>

      {/* Квартиры */}
      {apartments.length > 0 && (
        <>
          <Divider />
          <Card title={`🏠 Квартиры (${apartments.length})`}>
            <List size="small" dataSource={apartments}
              renderItem={(c: any) => (
                <List.Item style={{ padding: '4px 0' }}>
                  <Space>
                    <Text strong>кв. {c.apartment}</Text>
                    <Link to={`/clients/${c.id}`}><UserOutlined /> {c.name}</Link>
                    {c.phone && <Text type="secondary">{c.phone}</Text>}
                    {c.personal_account_number && <Tag>{c.personal_account_number}</Tag>}
                  </Space>
                </List.Item>
              )}
            />
          </Card>
        </>
      )}

      {/* История заявок */}
      <Divider />
      <Card title={`📋 История заявок (${orders.length})`}>
        <Table columns={orderCols} dataSource={orders} rowKey="id" size="small"
          pagination={{ pageSize: 10 }} locale={{ emptyText: 'Заявок нет' }} />
      </Card>

      {/* Модалка добавления/изменения системы подъезда */}
      <Modal
        title={sysForm.getFieldValue('id') ? 'Изменить тариф подъезда' : 'Добавить систему подъезда'}
        open={sysModalOpen}
        onCancel={() => setSysModalOpen(false)}
        footer={null}
        width={420}
      >
        <Form form={sysForm} layout="vertical" onFinish={handleSysSave}>
          <Form.Item name="id" hidden><Input /></Form.Item>
          <Form.Item name="system_type" label="Тип системы" rules={[{ required: true, message: 'Обязательно' }]}>
            <Select
              options={Object.entries(SYSTEM_TYPES).map(([k, v]) => ({ label: v, value: k }))}
              disabled={!!sysForm.getFieldValue('id')}
            />
          </Form.Item>
          <Form.Item name="tariff" label="Тариф (₽ с квартиры)">
            <Select
              allowClear
              placeholder="Без тарифа"
              onChange={handleTariffChange}
              options={tariffs.map((t: any) => ({ label: `${t.name} (${t.amount}₽)`, value: t.id }))}
            />
          </Form.Item>
          <Form.Item name="monthly_amount" label="Сумма в месяц со всего подъезда (₽)">
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="notes" label="Примечания"><Input.TextArea rows={2} /></Form.Item>
          <Button type="primary" htmlType="submit" block>
            {sysForm.getFieldValue('id') ? 'Сохранить' : 'Добавить'}
          </Button>
        </Form>
      </Modal>
    </div>
  );
};

export default EntranceDetailPage;
