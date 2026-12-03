import React, { useEffect, useState, useCallback } from 'react';
import {
  Card, Table, Tag, Button, Space, Input, Typography, Statistic,
  Row, Col, message, Popconfirm, Alert, Tooltip, Empty, Spin, Result,
} from 'antd';
import { DeleteOutlined, ReloadOutlined, SearchOutlined, ExportOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';

const { Title, Text } = Typography;

interface DupClient {
  id: number;
  name: string;
  phone: string;
  address: string;
  apartment?: string;
  building_id?: number | null;
  personal_account_number?: string;
  created_at: string | null;
  source?: string;
  orders_count: number;
}

interface DupGroup {
  reason: string;
  key: string;
  label?: string;
  count: number;
  recommended_id: number;
  clients: DupClient[];
}

const REASON_COLORS: Record<string, string> = {
  'адрес и квартира': 'green',
};
const ClientsDuplicatesPage: React.FC = () => {
  const navigate = useNavigate();
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';

  const [loading, setLoading] = useState(false);
  const [groups, setGroups] = useState<DupGroup[]>([]);
  const [query, setQuery] = useState('');
  const [summary, setSummary] = useState({ groups: 0, clients: 0, extra: 0, scanned: 0 });
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get('/clients/duplicates/');
      setGroups(res.data.groups || []);
      setSummary({
        groups: res.data.total_groups || 0,
        clients: res.data.total_clients || 0,
        extra: res.data.extra_clients || 0,
        scanned: res.data.scanned || 0,
      });
    } catch (e: any) {
      if (e?.response?.status === 403) {
        message.error('Доступ только для администратора');
      } else {
        message.error(e?.response?.data?.error || 'Не удалось загрузить отчёт по дублям');
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (isAdmin) load();
  }, [isAdmin, load]);

  const handleDelete = async (id: number) => {
    setDeletingId(id);
    try {
      await api.delete(`/clients/${id}/`);
      message.success(`Клиент #${id} удалён`);
      await load();
    } catch (e: any) {
      message.error(e?.response?.data?.detail || e?.response?.data?.error || 'Не удалось удалить клиента');
    } finally {
      setDeletingId(null);
    }
  };

  const filteredGroups = query.trim()
    ? groups.filter(g =>
        g.clients.some(c =>
          [c.name, c.phone, c.address, c.personal_account_number]
            .join(' ')
            .toLowerCase()
            .includes(query.trim().toLowerCase())
        )
      )
    : groups;

  if (!isAdmin) {
    return (
      <Result
        status="403"
        title="403"
        subTitle="Страница доступна только администратору."
      />
    );
  }

  const clientColumns = (g: DupGroup) => [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
    {
      title: 'ФИО', dataIndex: 'name', key: 'name',
      render: (v: string, r: DupClient) => (
        <Space size={6}>
          <Text strong>{v}</Text>
          {r.id === g.recommended_id && <Tag color="green">рекомендуется оставить</Tag>}
        </Space>
      ),
    },
    { title: 'Телефон', dataIndex: 'phone', key: 'phone', width: 150 },
    {
      title: 'Адрес', dataIndex: 'address', key: 'address',
      render: (v: string, r: DupClient) => (
        <span style={{ fontSize: 12 }}>{v || '—'}{r.apartment ? `, кв. ${r.apartment}` : ''}</span>
      ),
    },
    { title: 'Лицевой счёт', dataIndex: 'personal_account_number', key: 'pan', width: 130 },
    {
      title: 'Заявок', dataIndex: 'orders_count', key: 'orders_count', width: 90,
      render: (v: number) => <Tag color={v > 0 ? 'blue' : 'default'}>{v}</Tag>,
    },
    {
      title: 'Создан', dataIndex: 'created_at', key: 'created_at', width: 120,
      render: (v: string | null) => (v ? new Date(v).toLocaleDateString('ru-RU') : '—'),
    },
    {
      title: 'Действия', key: 'actions', width: 190,
      render: (_: any, r: DupClient) => (
        <Space size={4}>
          <Button size="small" icon={<ExportOutlined />} onClick={() => navigate(`/clients/${r.id}`)}>
            Открыть
          </Button>
          <Popconfirm
            title="Удалить эту карточку клиента?"
            description={
              <span style={{ fontSize: 12 }}>
                Действие необратимо. Заявки клиента останутся, но потеряют привязку к карточке.
              </span>
            }
            okText="Удалить"
            cancelText="Отмена"
            okButtonProps={{ danger: true }}
            onConfirm={() => handleDelete(r.id)}
          >
            <Button size="small" danger icon={<DeleteOutlined />} loading={deletingId === r.id} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Title level={3}>🧹 Дубли клиентов</Title>

      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="Дубли ищутся только по адресу (дом + квартира)"
        description={
          <span style={{ fontSize: 13 }}>
            ФИО и телефоны не используются — в базе слишком много тёзок и общих номеров.
            В группу попадают карточки с одинаковым домом и номером квартиры.<br />
            1. Откройте карточку с бóльшим числом заявок (отмечена зелёным «рекомендуется оставить»).<br />
            2. Перенесите нужные данные из лишних карточек.<br />
            3. Удалите лишние карточки кнопкой 🗑.
          </span>
        }
      />

      <Card style={{ marginBottom: 16 }}>
        <Row gutter={16} align="middle">
          <Col span={6}>
            <Statistic title="Групп дублей" value={summary.groups} />
          </Col>
          <Col span={6}>
            <Statistic title="Клиентов в группах" value={summary.clients} />
          </Col>
          <Col span={6}>
            <Statistic
              title="Лишних карточек"
              value={summary.extra}
              valueStyle={{ color: summary.extra > 0 ? '#cf1322' : undefined }}
            />
          </Col>
          <Col span={6}>
            <Statistic title="Всего клиентов в базе" value={summary.scanned} />
          </Col>
        </Row>
      </Card>

      <Card
        title="Группы совпадений"
        extra={
          <Space>
            <Input
              allowClear
              prefix={<SearchOutlined />}
              placeholder="Поиск по адресу / ФИО / телефону"
              value={query}
              onChange={e => setQuery(e.target.value)}
              style={{ width: 300 }}
            />
            <Button icon={<ReloadOutlined />} onClick={load} loading={loading}>
              Обновить
            </Button>
          </Space>
        }
      >
        {loading ? (
          <div style={{ textAlign: 'center', padding: 40 }}><Spin /></div>
        ) : filteredGroups.length === 0 ? (
          <Empty description="Дублей не найдено — база в порядке 👍" />
        ) : (
          <Table
            dataSource={filteredGroups}
            rowKey={r => `${r.reason}|${r.key}`}
            size="small"
            pagination={{ pageSize: 20, showSizeChanger: true }}
            expandable={{
              defaultExpandAllRows: false,
              expandedRowRender: (g: DupGroup) => (
                <Table
                  dataSource={g.clients}
                  rowKey="id"
                  size="small"
                  pagination={false}
                  columns={clientColumns(g) as any}
                />
              ),
              rowExpandable: () => true,
            }}
            columns={[
              {
                title: 'Адрес (дом, квартира)', key: 'label',
                render: (_: any, g: DupGroup) => (
                  <Tooltip title={g.key}>
                    <Text strong>{g.label || g.key}</Text>
                  </Tooltip>
                ),
              },
              {
                title: 'Карточек', dataIndex: 'count', key: 'count', width: 110,
                render: (v: number) => <Tag color={v > 2 ? 'red' : 'orange'}>{v}</Tag>,
              },
              {
                title: 'ФИО в группе', key: 'names',
                render: (_: any, g: DupGroup) => (
                  <span style={{ fontSize: 12 }}>
                    {g.clients.map(c => c.name).join(' · ')}
                  </span>
                ),
              },
            ]}
          />
        )}
      </Card>
    </div>
  );
};

export default ClientsDuplicatesPage;
