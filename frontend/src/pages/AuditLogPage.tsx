import React, { useState, useEffect } from 'react';
import { Typography, Card, Table, Tag, Space, Input, Select, DatePicker, Row, Col, Button, Tooltip } from 'antd';
import { AuditOutlined, SearchOutlined, UserOutlined, ReloadOutlined } from '@ant-design/icons';
import api from '../services/api';
import dayjs from 'dayjs';

const { Title, Text } = Typography;
const { RangePicker } = DatePicker;

const actionColors: Record<string, string> = {
  create: 'green', update: 'blue', delete: 'red', login: 'cyan',
  logout: 'orange', import: 'purple', export: 'geekblue',
  migrate: 'magenta', other: 'default',
};

// Человекопонятные названия полей в блоке «Что изменили»
const FIELD_LABELS: Record<string, string> = {
  status: 'Статус', priority: 'Приоритет', master_id: 'Мастер', master: 'Мастер',
  order_type: 'Тип заявки', description: 'Описание', address: 'Адрес',
  city: 'Город', street_name: 'Улица', house_number: 'Дом',
  building_number: 'Корпус', apartment: 'Квартира', entrance: 'Подъезд',
  cost: 'Стоимость', payment_type: 'Тип оплаты', deadline: 'Срок',
  scheduled_at: 'Запланировано', client_id: 'Клиент', notes: 'Комментарий',
  helper_ids: 'Помощники', late_reason: 'Причина просрочки',
  is_problem: 'Проблемная', problem_reason: 'Причина проблемы',
  full_name: 'ФИО', phone: 'Телефон', email: 'Email', password: 'Пароль',
  quantity: 'Количество', cost_price: 'Закупка', sale_price: 'Цена продажи',
  name: 'Название', title: 'Заголовок', reason: 'Причина', amount: 'Сумма',
};

const VALUE_LABELS: Record<string, Record<string, string>> = {
  status: {
    new: 'Новая', assigned: 'Назначена', accepted: 'Принята', in_progress: 'В работе',
    paused: 'На паузе', need_help: 'Требует помощи', completed: 'Выполнена',
    confirmed: 'Подтверждена', cancelled: 'Отменена',
  },
  priority: { low: 'Низкий', medium: 'Средний', high: 'Высокий', urgent: 'Срочный' },
  payment_type: { cash: 'Наличные', cashless: 'Безналичные' },
};

const humanValue = (key: string, value: any) => {
  const map = VALUE_LABELS[key];
  if (map && typeof value === 'string' && map[value]) return map[value];
  if (typeof value === 'boolean') return value ? 'да' : 'нет';
  if (Array.isArray(value)) return value.join(', ');
  return String(value ?? '');
};

const isMobileAgent = (ua?: string) => /okhttp|expo|reactnative|react-native|cfnetwork|darwin/i.test(ua || '');

const AuditLogPage: React.FC = () => {
  const [logs, setLogs] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [actionFilter, setActionFilter] = useState<string | undefined>(undefined);
  const [dateRange, setDateRange] = useState<[dayjs.Dayjs, dayjs.Dayjs] | null>(null);
  const [userFilter, setUserFilter] = useState<number | undefined>(undefined);
  const [users, setUsers] = useState<any[]>([]);

  const fetchLogs = async () => {
    setLoading(true);
    try {
      const params: any = { page, page_size: 50 };
      if (search) params.search = search;
      if (actionFilter) params.action = actionFilter;
      if (userFilter) params.user = userFilter;
      if (dateRange && dateRange[0] && dateRange[1]) {
        params.created_at_after = dateRange[0].startOf('day').toISOString();
        params.created_at_before = dateRange[1].endOf('day').toISOString();
      }
      const res = await api.get('/audit-logs/', { params });
      setLogs(res.data.results || res.data);
      setTotal(res.data.count || 0);
    } catch (e) { console.error('Audit log error:', e); }
    finally { setLoading(false); }
  };

  useEffect(() => { fetchLogs(); }, [page, actionFilter, dateRange, userFilter]);

  // Список сотрудников для фильтра
  useEffect(() => {
    api.get('/users/', { params: { page_size: 500 } })
      .then(res => {
        const rows = res.data.results || res.data || [];
        setUsers(rows.map((u: any) => ({
          value: u.id,
          label: [u.last_name, u.first_name].filter(Boolean).join(' ') || u.username,
        })));
      })
      .catch(() => setUsers([]));
  }, []);

  const renderChanges = (r: any) => {
    const changes = r.details?.changes || {};
    const keys = Object.keys(changes);
    if (!keys.length) {
      const snap = Object.entries(r.details || {}).filter(([k]) =>
        !['changes', 'action_label', 'subaction', 'object_id', 'count'].includes(k)
      );
      if (!snap.length) return <Text type="secondary">—</Text>;
      return (
        <span style={{ fontSize: 12 }}>
          {snap.slice(0, 3).map(([k, v]) => (
            <Tag key={k} style={{ marginBottom: 2 }}>
              {FIELD_LABELS[k] || k}: <b>{humanValue(k, v)}</b>
            </Tag>
          ))}
        </span>
      );
    }
    return (
      <span style={{ fontSize: 12 }}>
        {keys.slice(0, 3).map(k => (
          <Tag key={k} color="blue" style={{ marginBottom: 2 }}>
            {FIELD_LABELS[k] || k}: <b>{humanValue(k, changes[k])}</b>
          </Tag>
        ))}
        {keys.length > 3 && <Text type="secondary" style={{ fontSize: 11 }}>+{keys.length - 3}…</Text>}
      </span>
    );
  };

  const expandedRowRender = (r: any) => {
    const changes = r.details?.changes || {};
    const keys = Object.keys(changes);
    const rest = Object.entries(r.details || {}).filter(([k]) =>
      !['changes', 'action_label', 'subaction', 'object_id'].includes(k)
    );
    return (
      <div style={{ fontSize: 12, padding: '4px 8px' }}>
        <Space size={16} wrap style={{ marginBottom: 8 }}>
          <Text type="secondary">Запрос: <Text code>{r.method || '—'} {r.path || '—'}</Text></Text>
          <Text type="secondary">Клиент: {isMobileAgent(r.user_agent) ? '📱 приложение' : '💻 браузер'}</Text>
          {r.object_id && <Text type="secondary">ID объекта: <Text code>{r.object_id}</Text></Text>}
        </Space>
        {keys.length > 0 && (
          <>
            <Text strong>Изменённые поля:</Text>
            <div style={{ marginTop: 6 }}>
              {keys.map(k => (
                <div key={k} style={{ padding: '2px 0' }}>
                  <Text strong>{FIELD_LABELS[k] || k}:</Text>{' '}
                  <Text>{humanValue(k, changes[k])}</Text>
                </div>
              ))}
            </div>
          </>
        )}
        {rest.length > 0 && (
          <div style={{ marginTop: 8 }}>
            <Text strong>Снимок объекта:</Text>{' '}
            {rest.map(([k, v]) => (
              <Tag key={k} style={{ marginBottom: 2 }}>{FIELD_LABELS[k] || k}: {humanValue(k, v)}</Tag>
            ))}
          </div>
        )}
        {rest.length === 0 && keys.length === 0 && <Text type="secondary">Подробностей нет</Text>}
        {r.user_agent && (
          <div style={{ marginTop: 8 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>{r.user_agent}</Text>
          </div>
        )}
      </div>
    );
  };

  const columns = [
    { title: 'Время', dataIndex: 'created_at', key: 'time', width: 165,
      render: (v: string) => <Text style={{ fontFamily: 'monospace', fontSize: 12 }}>{dayjs(v).format('DD.MM.YYYY HH:mm:ss')}</Text>,
    },
    { title: 'Сотрудник', dataIndex: 'user_name', key: 'user', width: 170,
      render: (v: string) => <Space size={4}><UserOutlined /><Text strong>{v}</Text></Space>,
    },
    { title: 'Действие', dataIndex: 'action_display', key: 'action', width: 150,
      render: (v: string, r: any) => (
        <span>
          <Tag color={actionColors[r.action] || 'default'}>{v}</Tag>
          {r.action_label && (
            <div style={{ fontSize: 11, color: '#888', marginTop: 2 }}>{r.action_label}</div>
          )}
        </span>
      ),
    },
    { title: 'Объект', dataIndex: 'model_name', key: 'model', width: 190,
      render: (v: string, r: any) => (
        <span>
          <Tag color={v && v !== 'Неизвестно' ? 'default' : 'red'}>{v || '—'}</Tag>
          {r.object_repr && <div style={{ fontSize: 12, marginTop: 2 }}>{r.object_repr}</div>}
        </span>
      ),
    },
    { title: 'Что изменили', key: 'changes', render: (_: any, r: any) => renderChanges(r) },
    { title: 'IP', dataIndex: 'ip_address', key: 'ip', width: 135,
      render: (v: string, r: any) => v ? (
        <Tooltip title={isMobileAgent(r.user_agent) ? 'Мобильное приложение' : 'Веб-браузер'}>
          <Space size={4}>
            <Text>{isMobileAgent(r.user_agent) ? '📱' : '💻'}</Text>
            <Text code style={{ fontSize: 11 }}>{v}</Text>
          </Space>
        </Tooltip>
      ) : <Text type="secondary">—</Text>,
    },
  ];

  return (
    <div>
      <Title level={3}><AuditOutlined /> Журнал действий</Title>

      <Card size="small" style={{ marginBottom: 16 }}>
        <Row gutter={[12, 8]} align="middle">
          <Col>
            <Input
              prefix={<SearchOutlined />}
              placeholder="Поиск по объекту или сотруднику..."
              value={search}
              onChange={e => setSearch(e.target.value)}
              onPressEnter={() => { setPage(1); fetchLogs(); }}
              style={{ width: 280 }}
              allowClear
            />
          </Col>
          <Col>
            <Select
              showSearch
              allowClear
              placeholder="Сотрудник"
              value={userFilter}
              onChange={v => { setUserFilter(v); setPage(1); }}
              style={{ width: 220 }}
              optionFilterProp="label"
              options={users}
            />
          </Col>
          <Col>
            <Select
              allowClear
              placeholder="Тип действия"
              value={actionFilter}
              onChange={v => { setActionFilter(v); setPage(1); }}
              style={{ width: 150 }}
              options={[
                { label: 'Создание', value: 'create' },
                { label: 'Изменение', value: 'update' },
                { label: 'Удаление', value: 'delete' },
                { label: 'Вход', value: 'login' },
                { label: 'Выход', value: 'logout' },
                { label: 'Импорт', value: 'import' },
                { label: 'Экспорт', value: 'export' },
                { label: 'Перенос', value: 'migrate' },
              ]}
            />
          </Col>
          <Col>
            <RangePicker
              value={dateRange}
              onChange={v => { setDateRange(v as any); setPage(1); }}
              format="DD.MM.YYYY"
              placeholder={['С', 'По']}
            />
          </Col>
          <Col>
            <Space>
              <Button type="primary" icon={<SearchOutlined />} onClick={() => { setPage(1); fetchLogs(); }}>
                Найти
              </Button>
              <Button icon={<ReloadOutlined />} onClick={() => fetchLogs()} />
              <Button
                onClick={() => { setSearch(''); setActionFilter(undefined); setUserFilter(undefined); setDateRange(null); setPage(1); }}
              >
                Сброс
              </Button>
            </Space>
          </Col>
        </Row>
      </Card>

      <Card>
        <Table
          columns={columns}
          dataSource={logs}
          rowKey="id"
          loading={loading}
          size="small"
          expandable={{ expandedRowRender, rowExpandable: () => true }}
          pagination={{
            current: page,
            total,
            pageSize: 50,
            showTotal: (t: number) => `Всего: ${t}`,
            onChange: (p) => setPage(p),
          }}
          locale={{ emptyText: 'Записей нет. Действия будут появляться здесь по мере работы сотрудников.' }}
        />
      </Card>
    </div>
  );
};

export default AuditLogPage;
