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
  role: 'Роль', username: 'Логин', login: 'Логин', region_id: 'Район',
  equipment_id: 'Оборудование', building_id: 'Дом', management_company_id: 'УК/ТСЖ',
  parent_order_id: 'Главная заявка', ordered: 'Заказано', apartment_from: 'Квартиры с',
  apartment_to: 'Квартиры по', apartures_count: 'Кол-во квартир',
  apartments_count: 'Кол-во квартир', ip_address: 'IP-адрес', number: 'Номер',
  is_paid: 'Оплачена', is_warranty: 'Гарантийная', count: 'Количество',
  period: 'Период', balance: 'Баланс', paid: 'Оплачено', charged: 'Начислено',
  serial_number: 'Серийный номер', model: 'Модель', is_active: 'Активен',
  is_dormitory: 'Общежитие', street_type: 'Тип улицы', district: 'Район',
};

const ROLE_LABELS: Record<string, string> = {
  admin: 'Администратор', dispatcher: 'Диспетчер', master: 'Мастер',
  installer: 'Монтажник', engineer: 'Инженер', chief_engineer: 'Главный инженер',
  supervisor: 'Начальник сервисной службы', tech_director: 'Технический директор',
  executive_director: 'Исполнительный директор', general_director: 'Генеральный директор',
  clerk: 'Делопроизводитель', accountant: 'Бухгалтер', cashier: 'Кассир',
  secretary: 'Секретарь',
};

const VALUE_LABELS: Record<string, Record<string, string>> = {
  status: {
    new: 'Новая', assigned: 'Назначена', accepted: 'Принята', in_progress: 'В работе',
    paused: 'На паузе', need_help: 'Требует помощи', completed: 'Выполнена',
    confirmed: 'Подтверждена', cancelled: 'Отменена',
  },
  priority: { low: 'Низкий', medium: 'Средний', high: 'Высокий', urgent: 'Срочный' },
  payment_type: { cash: 'Наличные', cashless: 'Безналичные' },
  role: ROLE_LABELS,
  order_type: {
    repair: 'Ремонт', sale: 'Продажа оборудования', maintenance: 'Сервисное ТО',
    installation: 'Монтаж', contract_install: 'Договор на монтаж',
    contract_service: 'Договор на обслуживание', inspection: 'Обследование',
    connection: 'Подключение',
  },
};

/** «master_id» → «Мастер»; неизвестные ключи приводим к читаемому виду */
const humanKey = (key: string): string => {
  if (FIELD_LABELS[key]) return FIELD_LABELS[key];
  if (key.endsWith('_id')) {
    const base = key.slice(0, -3);
    return FIELD_LABELS[base] ? `ID: ${FIELD_LABELS[base]}` : `ID: ${base}`;
  }
  return key.replace(/_/g, ' ');
};

/** Значение поля → читаемый текст: даты, роли, статусы, массивы */
const humanValue = (key: string, value: any): string => {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'да' : 'нет';
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—';
  if (typeof value === 'object') return JSON.stringify(value);

  const text = String(value);
  const dict = VALUE_LABELS[key];
  if (dict && dict[text]) return dict[text];
  if (key.endsWith('_id') && /^\d+$/.test(text)) return `#${text}`;
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(text)) {
    const d = dayjs(text);
    return d.isValid() ? d.format('DD.MM.YYYY HH:mm') : text;
  }
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) {
    const d = dayjs(text);
    return d.isValid() ? d.format('DD.MM.YYYY') : text;
  }
  return text.length > 140 ? `${text.slice(0, 140)}…` : text;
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

  const DETAIL_IGNORED = ['changes', 'action_label', 'subaction', 'object_id', 'count'];

  const renderChanges = (r: any) => {
    const details = r.details || {};
    const changes = details.changes || {};
    const snapshot = Object.entries(details).filter(([k]) => !DETAIL_IGNORED.includes(k));
    const items: [string, any][] = Object.keys(changes).length
      ? Object.entries(changes)
      : snapshot;

    if (!items.length) return <Text type="secondary">—</Text>;

    return (
      <div style={{ fontSize: 12, lineHeight: 1.5, maxWidth: 360 }}>
        {items.slice(0, 2).map(([k, v]) => (
          <div key={k} style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
            <Text type="secondary">{humanKey(k)}: </Text>
            <Text strong>{humanValue(k, v)}</Text>
          </div>
        ))}
        {items.length > 2 && (
          <Text type="secondary" style={{ fontSize: 11 }}>+{items.length - 2} ещё</Text>
        )}
      </div>
    );
  };

  const expandedRowRender = (r: any) => {
    const details = r.details || {};
    const changes = details.changes || {};
    const snapshot = Object.entries(details).filter(([k]) => !DETAIL_IGNORED.includes(k));
    const changeKeys = Object.keys(changes);

    const tile = ([k, v]: [string, any], idx: number) => (
      <div
        key={`${k}-${idx}`}
        style={{ background: '#fafafa', border: '1px solid #f0f0f0', borderRadius: 6, padding: '6px 8px' }}
      >
        <div style={{ fontSize: 11, color: '#8c8c8c', marginBottom: 2 }}>{humanKey(k)}</div>
        <div style={{ fontSize: 12, wordBreak: 'break-word' }}>{humanValue(k, v)}</div>
      </div>
    );

    return (
      <div style={{ padding: '6px 10px' }}>
        <Space size={[16, 4]} wrap style={{ marginBottom: 10 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            Запрос: <Text code style={{ fontSize: 11 }}>{r.method || '—'} {r.path || '—'}</Text>
          </Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {isMobileAgent(r.user_agent) ? '📱 мобильное приложение' : '💻 веб-браузер'}
          </Text>
          {r.object_id && (
            <Text type="secondary" style={{ fontSize: 12 }}>
              ID объекта: <Text code style={{ fontSize: 11 }}>{r.object_id}</Text>
            </Text>
          )}
        </Space>

        {changeKeys.length > 0 && (
          <>
            <Text strong style={{ fontSize: 13 }}>Что изменили</Text>
            <div style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))',
              gap: 6, margin: '6px 0 12px',
            }}>
              {Object.entries(changes).map(tile)}
            </div>
          </>
        )}

        {snapshot.length > 0 && (
          <>
            <Text strong style={{ fontSize: 13 }}>Данные объекта</Text>
            <div style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))',
              gap: 6, marginTop: 6,
            }}>
              {snapshot.map(tile)}
            </div>
          </>
        )}

        {changeKeys.length === 0 && snapshot.length === 0 && (
          <Text type="secondary">Подробностей нет</Text>
        )}

        {r.user_agent && (
          <div style={{ marginTop: 10, fontSize: 11, color: '#bfbfbf', wordBreak: 'break-all' }}>
            {r.user_agent}
          </div>
        )}
      </div>
    );
  };

  const columns = [
    { title: 'Время', dataIndex: 'created_at', key: 'time', width: 155,
      render: (v: string) => (
        <Text style={{ fontFamily: 'monospace', fontSize: 12, whiteSpace: 'nowrap' }}>
          {dayjs(v).format('DD.MM.YYYY HH:mm:ss')}
        </Text>
      ),
    },
    { title: 'Сотрудник', dataIndex: 'user_name', key: 'user', width: 165,
      render: (v: string) => (
        <Space size={4} style={{ whiteSpace: 'nowrap' }}>
          <UserOutlined /><Text strong>{v}</Text>
        </Space>
      ),
    },
    { title: 'Действие', dataIndex: 'action_display', key: 'action', width: 175,
      render: (v: string, r: any) => (
        <div>
          <Tag color={actionColors[r.action] || 'default'} style={{ marginBottom: 2 }}>{v}</Tag>
          {r.action_label && (
            <div style={{ fontSize: 11, color: '#8c8c8c', lineHeight: 1.3 }}>{r.action_label}</div>
          )}
        </div>
      ),
    },
    { title: 'Объект', dataIndex: 'model_name', key: 'model', width: 200,
      render: (v: string, r: any) => (
        <div>
          <Tag color={v && v !== 'Неизвестно' ? 'default' : 'red'} style={{ marginBottom: 2 }}>
            {v || '—'}
          </Tag>
          {r.object_repr && (
            <div
              title={r.object_repr}
              style={{
                fontSize: 12, lineHeight: 1.3, maxWidth: 185,
                overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
              }}
            >
              {r.object_repr}
            </div>
          )}
        </div>
      ),
    },
    { title: 'Что изменили', key: 'changes', render: (_: any, r: any) => renderChanges(r) },
    { title: 'IP', dataIndex: 'ip_address', key: 'ip', width: 125,
      render: (v: string, r: any) => v ? (
        <Tooltip title={isMobileAgent(r.user_agent) ? 'Мобильное приложение' : 'Веб-браузер'}>
          <Space size={4} style={{ whiteSpace: 'nowrap' }}>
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
