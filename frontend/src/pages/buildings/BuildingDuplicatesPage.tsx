import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Typography, Card, Tag, Space, Button, Alert, Spin, Input, Switch, Select,
  message, Empty, Collapse, Table, Tooltip, Divider,
} from 'antd';
import {
  ArrowLeftOutlined, MergeCellsOutlined, ReloadOutlined, LinkOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import dayjs from 'dayjs';

const { Title, Text } = Typography;

interface GroupBuilding {
  id: number;
  full_address: string;
  management_company?: string;
  clients_count: number;
  orders_count: number;
  apartments_count: number;
  entrances_count: number;
  systems_count: number;
  devices_count: number;
  notes?: string;
  equipment_list?: string;
  created_at?: string | null;
}

interface Group {
  key: string;
  confidence: 'high' | 'medium' | 'low';
  reason: string;
  recommended_id: number;
  total_clients: number;
  total_orders: number;
  buildings: GroupBuilding[];
}

const BuildingDuplicatesPage: React.FC = () => {
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);
  const [groups, setGroups] = useState<Group[]>([]);
  const [search, setSearch] = useState('');
  const [onlyWithClients, setOnlyWithClients] = useState(false);
  const [confidenceFilter, setConfidenceFilter] = useState<string>('');
  // Для каждой группы: какой дом оставляем и какие присоединяем
  const [keeperByGroup, setKeeperByGroup] = useState<Record<string, number>>({});
  const [mergingKey, setMergingKey] = useState<string | null>(null);
  const [doneKeys, setDoneKeys] = useState<Record<string, boolean>>({});

  const fetchGroups = useCallback(async () => {
    setLoading(true);
    try {
      const params: any = {};
      if (search.trim()) params.search = search.trim();
      if (onlyWithClients) params.min_clients = 1;
      if (confidenceFilter) params.confidence = confidenceFilter;
      const res = await api.get('/buildings/duplicate_groups/', { params, timeout: 120000 });
      const list: Group[] = res.data.groups || [];
      setGroups(list);
      const keepers: Record<string, number> = {};
      list.forEach(g => { keepers[g.key] = g.recommended_id; });
      setKeeperByGroup(keepers);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось загрузить дубли домов');
    } finally {
      setLoading(false);
    }
  }, [search, onlyWithClients, confidenceFilter]);

  useEffect(() => { fetchGroups(); }, [fetchGroups]);

  const visibleGroups = useMemo(
    () => groups.filter(g => !doneKeys[g.key]),
    [groups, doneKeys],
  );

  const handleIgnoreGroup = async (group: Group) => {
    try {
      await api.post('/buildings/ignore_duplicates/', {
        ids: group.buildings.map(b => b.id),
      });
      message.success('Отмечено как «не дубли» — больше не будет предлагаться');
      setGroups(prev => prev.filter(g => g.key !== group.key));
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось сохранить отметку');
    }
  };

  const handleResetIgnores = async () => {
    try {
      const res = await api.post('/buildings/reset_duplicate_ignores/', {});
      message.success(`Сброшено отметок: ${res.data.deleted || 0}`);
      fetchGroups();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка сброса');
    }
  };

  const handleMergeGroup = async (group: Group) => {
    const keeperId = keeperByGroup[group.key] || group.recommended_id;
    const sources = group.buildings.map(b => b.id).filter(id => id !== keeperId);
    if (sources.length === 0) {
      message.warning('В группе должен остаться один дом, остальные — присоединяются');
      return;
    }
    setMergingKey(group.key);
    try {
      const res = await api.post(`/buildings/${keeperId}/merge/`, { source_ids: sources }, { timeout: 180000 });
      const d = res.data;
      message.success(
        `Объединено домов: ${(d.merged || []).length}. ` +
        `Перенесено: жителей ${d.clients_moved}, заявок ${d.orders_moved}, ` +
        `квартир ${d.apartments_moved}, подъездов ${d.entrances_moved}` +
        (d.clients_merged ? `, дублей жителей объединено: ${d.clients_merged}` : '')
      );
      setDoneKeys(prev => ({ ...prev, [group.key]: true }));
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка объединения');
    } finally {
      setMergingKey(null);
    }
  };

  const buildGroupItem = (group: Group, index: number) => {
    const keeperId = keeperByGroup[group.key] || group.recommended_id;
    return {
      key: group.key,
      label: (
          <Space wrap>
            <Tag color="blue">#{index + 1}</Tag>
            <Text strong>{group.buildings[0]?.house_number
              ? `${group.buildings[0].full_address.split(',')[0]}, д. ${group.buildings[0].house_number}`
              : group.key}</Text>
            {group.confidence === 'high' && <Tag color="green">совпадение</Tag>}
            {group.confidence === 'medium' && <Tag color="orange">написание похоже</Tag>}
            {group.confidence === 'low' && <Tag>требует проверки</Tag>}
            <Tag>{group.buildings.length} дом(а)</Tag>
            <Tag color="green">{group.total_clients} жителей</Tag>
            {group.total_orders > 0 && <Tag color="orange">{group.total_orders} заявок</Tag>}
          </Space>
      ),
      children: (
      <>
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={group.reason}
          description="Выберите, какой дом оставить — остальные будут присоединены к нему и удалены. Жители, квартиры и заявки переносятся, дубли жителей объединяются автоматически."
        />
        <Table
          dataSource={group.buildings}
          rowKey="id"
          size="small"
          pagination={false}
          onRow={(r: GroupBuilding) => ({
            style: r.id === keeperId
              ? { background: '#f6ffed' }
              : undefined,
          })}
          columns={[
            {
              title: 'Оставить', key: 'keep', width: 110,
              render: (_: any, r: GroupBuilding) => (
                <Space>
                  <input
                    type="radio"
                    name={`keeper-${group.key}`}
                    checked={keeperId === r.id}
                    onChange={() => setKeeperByGroup(prev => ({ ...prev, [group.key]: r.id }))}
                  />
                  {group.recommended_id === r.id && <Tag color="green" style={{ fontSize: 10 }}>реком.</Tag>}
                </Space>
              ),
            },
            {
              title: 'Адрес', key: 'addr',
              render: (_: any, r: GroupBuilding) => (
                <div style={{ whiteSpace: 'normal' }}>
                  <a onClick={() => window.open(`/buildings/${r.id}`, '_blank')}>{r.full_address}</a>
                  {r.management_company ? <div style={{ fontSize: 11, color: '#888' }}>УК: {r.management_company}</div> : null}
                  {r.notes ? <div style={{ fontSize: 11, color: '#888' }}>📝 {r.notes}</div> : null}
                </div>
              ),
            },
            { title: 'Жителей', dataIndex: 'clients_count', width: 95, align: 'right' as const },
            { title: 'Квартир', dataIndex: 'apartments_count', width: 95, align: 'right' as const },
            { title: 'Заявок', dataIndex: 'orders_count', width: 90, align: 'right' as const },
            { title: 'Под.', dataIndex: 'entrances_count', width: 70, align: 'right' as const },
            { title: 'Сист./Устр.', key: 'sys', width: 105, align: 'center' as const,
              render: (_: any, r: GroupBuilding) => `${r.systems_count}/${r.devices_count}` },
            { title: 'Создан', dataIndex: 'created_at', width: 105,
              render: (v: string) => v ? dayjs(v).format('DD.MM.YYYY') : '—' },
          ]}
        />
        <Divider style={{ margin: '12px 0' }} />
        <Space wrap>
          <Button
            type="primary"
            icon={<MergeCellsOutlined />}
            loading={mergingKey === group.key}
            onClick={() => handleMergeGroup(group)}
          >
            Объединить в выбранный дом
          </Button>
          <Button danger onClick={() => handleIgnoreGroup(group)}>
            Не дубли (запомнить)
          </Button>
          <Tooltip title="Открыть оставляемый дом в новой вкладке">
            <Button icon={<LinkOutlined />} onClick={() => window.open(`/buildings/${keeperId}`, '_blank')}>
              Открыть «оставить»
            </Button>
          </Tooltip>
        </Space>
      </>
      ),
    };
  };

  const activeGroups = visibleGroups;

  return (
    <div>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }} wrap>
        <Space>
          <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/buildings')}>Назад</Button>
          <Title level={3} style={{ margin: 0 }}>🔗 Дубли домов</Title>
        </Space>
        <Space wrap>
          <Input.Search
            placeholder="Поиск по адресу или УК"
            allowClear
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onSearch={fetchGroups}
            style={{ width: 280 }}
          />
          <Space size={6}>
            <Text type="secondary" style={{ fontSize: 12 }}>только с жителями</Text>
            <Switch checked={onlyWithClients} onChange={setOnlyWithClients} size="small" />
          </Space>
          <Select
            value={confidenceFilter}
            onChange={setConfidenceFilter}
            style={{ width: 200 }}
            options={[
              { value: '', label: 'Все совпадения' },
              { value: 'high', label: '✅ Точные' },
              { value: 'medium', label: '🟠 Похожее написание' },
              { value: 'low', label: '⚠️ Требует проверки' },
            ]}
          />
          <Button onClick={handleResetIgnores}>Сбросить «не дубли»</Button>
          <Button icon={<ReloadOutlined />} onClick={fetchGroups} loading={loading}>Обновить</Button>
        </Space>
      </Space>

      <Alert
        type="warning"
        showIcon
        style={{ marginBottom: 8 }}
        message="Объединение необратимо"
        description="Сравните дома в группе и выберите, какой оставить. Он останется с тем адресом, который у него указан; остальные дома будут удалены, а их жители (квартиры), заявки, подъезды и оборудование перейдут к нему."
      />

      {loading ? (
        <div style={{ textAlign: 'center', padding: 40 }}><Spin size="large" /></div>
      ) : activeGroups.length === 0 ? (
        <Empty description="Дублей домов не найдено" />
      ) : (
        <>
          <Text type="secondary" style={{ display: 'block', marginBottom: 8 }}>
            Найдено групп: {activeGroups.length}, домов в них: {activeGroups.reduce((s, g) => s + g.buildings.length, 0)}
          </Text>
          <Collapse
            defaultActiveKey={activeGroups.slice(0, 3).map(g => g.key)}
            items={activeGroups.map((g, i) => buildGroupItem(g, i))}
          />
        </>
      )}

    </div>
  );
};

export default BuildingDuplicatesPage;
