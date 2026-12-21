import React, { useState, useEffect } from 'react';
import {
  Card, Table, Button, Space, Typography, Tag, message, Modal, DatePicker, Row, Col, Statistic,
  Tabs, Progress, Spin, Alert,
} from 'antd';
import {
  BarChartOutlined, ReloadOutlined, FileTextOutlined, TeamOutlined, UsergroupAddOutlined,
  DollarOutlined, ClockCircleOutlined, TrophyOutlined,
} from '@ant-design/icons';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import type { Report } from '../../types';
import dayjs from 'dayjs';

const { Title, Text } = Typography;
const { RangePicker } = DatePicker;

const ReportsPage: React.FC = () => {
  const [reports, setReports] = useState<Report[]>([]);
  const [loading, setLoading] = useState(false);
  const [generatingDaily, setGeneratingDaily] = useState(false);
  const [generatingMaster, setGeneratingMaster] = useState(false);
  const [stats, setStats] = useState<any>(null);
  const [activeTab, setActiveTab] = useState<string>('reports');

  // ЕРЦ-отчёт
  const [ercData, setErcData] = useState<any>(null);
  const [ercLoading, setErcLoading] = useState(false);

  // Регламентная статистика (мастера, диспетчеры, сроки)
  const [statData, setStatData] = useState<any>(null);
  const [statLoading, setStatLoading] = useState(false);
  const [statRange, setStatRange] = useState<any>([dayjs().startOf('month'), dayjs()]);
  // Отчёт по производительности мастеров (заявки + пробег + топливо + деньги)
  const [perfData, setPerfData] = useState<any>(null);
  const [perfLoading, setPerfLoading] = useState(false);
  const [perfRange, setPerfRange] = useState<any>([dayjs().startOf('month'), dayjs()]);
  // Просмотр отчёта
  const [viewReport, setViewReport] = useState<Report | null>(null);
  const [generatingWeekly, setGeneratingWeekly] = useState(false);

  useEffect(() => {
    fetchReports();
    fetchStats();
    fetchErcReport();
    fetchStatDetailed();
  }, []);

  const fetchStatDetailed = async (from?: any, to?: any) => {
    setStatLoading(true);
    try {
      const f = from || (statRange && statRange[0]) || dayjs().startOf('month');
      const t = to || (statRange && statRange[1]) || dayjs();
      const res = await api.get('/reports/statistics/', {
        params: { date_from: dayjs(f).format('YYYY-MM-DD'), date_to: dayjs(t).format('YYYY-MM-DD') },
      });
      setStatData(res.data);
    } catch (error) {
      message.error('Ошибка загрузки статистики');
    } finally {
      setStatLoading(false);
    }
  };

  const applyRange = (from: any, to: any) => {
    setStatRange([from, to]);
    fetchStatDetailed(from, to);
  };

  useEffect(() => {
    if (activeTab === 'performance' && !perfData) fetchPerformance();
  }, [activeTab]);

  const fetchPerformance = async (from?: any, to?: any) => {
    setPerfLoading(true);
    try {
      const f = from || (perfRange && perfRange[0]) || dayjs().startOf('month');
      const t = to || (perfRange && perfRange[1]) || dayjs();
      const res = await api.get('/masters/performance/', {
        params: { date_from: dayjs(f).format('YYYY-MM-DD'), date_to: dayjs(t).format('YYYY-MM-DD') },
      });
      setPerfData(res.data);
    } catch (error) {
      message.error('Ошибка загрузки отчёта по производительности');
    } finally {
      setPerfLoading(false);
    }
  };

  const applyPerfRange = (from: any, to: any) => {
    setPerfRange([from, to]);
    fetchPerformance(from, to);
  };

  const DAY_NAMES = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];


  const fetchReports = async () => {
    setLoading(true);
    try {
      const response = await api.get('/reports/');
      setReports(response.data.results || response.data);
    } catch (error) {
      message.error('Ошибка загрузки отчётов');
    } finally {
      setLoading(false);
    }
  };

  const fetchStats = async () => {
    try {
      const response = await api.get('/reports/dashboard/');
      const data = response.data;
      const masters = data.masters || [];
      const dispatchers = data.dispatchers || [];
      const totalCompleted = masters.reduce((s: number, m: any) => s + m.completed, 0);
      const totalInWork = masters.reduce((s: number, m: any) => s + m.in_work, 0);

      setStats({
        masters,
        dispatchers,
        totalCompleted,
        totalInWork,
        totalToday: masters.reduce((s: number, m: any) => s + m.total_month, 0),
      });
    } catch (error) {
      console.error('Stats error:', error);
    }
  };

  const fetchErcReport = async () => {
    setErcLoading(true);
    try {
      const res = await api.get('/reports/erc-summary/');
      setErcData(res.data);
    } catch (error) {
      console.error('ERC report error:', error);
    } finally {
      setErcLoading(false);
    }
  };

  const handleGenerateDaily = async () => {
    setGeneratingDaily(true);
    try {
      const response = await api.post('/reports/generate_daily/');
      setReports([response.data, ...reports]);
      message.success('Ежедневный отчёт сгенерирован');
    } catch (error) {
      message.error('Ошибка генерации отчёта');
    } finally {
      setGeneratingDaily(false);
    }
  };

  const handleGenerateMasterPerformance = async () => {
    setGeneratingMaster(true);
    try {
      const today = dayjs().format('YYYY-MM-DD');
      const monthAgo = dayjs().subtract(30, 'day').format('YYYY-MM-DD');
      const response = await api.post('/reports/generate_master_performance/', {
        period_start: monthAgo,
        period_end: today,
      });
      setReports([response.data, ...reports]);
      message.success('Отчёт по мастерам сгенерирован');
    } catch (error) {
      message.error('Ошибка генерации отчёта');
    } finally {
      setGeneratingMaster(false);
    }
  };

  const handleGenerateWeekly = async () => {
    setGeneratingWeekly(true);
    try {
      const res = await api.post('/reports/generate_weekly/', {
        period_end: dayjs().format('YYYY-MM-DD'),
      });
      setReports([res.data, ...reports]);
      setViewReport(res.data);
      message.success('Недельный отчёт по срокам сформирован');
    } catch (error) {
      message.error('Ошибка генерации отчёта');
    } finally {
      setGeneratingWeekly(false);
    }
  };

  const getStatusColor = (status: string) => {
    const colors: Record<string, string> = {
      draft: 'blue',
      generated: 'green',
      sent: 'purple',
    };
    return colors[status] || 'default';
  };

  const getTypeLabel = (type: string) => {
    const labels: Record<string, string> = {
      daily: 'Ежедневный',
      weekly: 'Еженедельный',
      monthly: 'Ежемесячный',
      custom: 'Пользовательский',
    };
    return labels[type] || type;
  };

  const getStatusLabel = (status: string) => {
    const labels: Record<string, string> = {
      draft: 'Черновик',
      generated: 'Сгенерирован',
      sent: 'Отправлен',
    };
    return labels[status] || status;
  };

  const columns = [
    {
      title: 'Название',
      dataIndex: 'title',
      key: 'title',
      render: (text: string, record: Report) => (
        <Space>
          <FileTextOutlined />
          <span>{text}</span>
        </Space>
      ),
    },
    {
      title: 'Тип',
      dataIndex: 'report_type',
      key: 'report_type',
      width: 140,
      render: (type: string) => <Tag>{getTypeLabel(type)}</Tag>,
    },
    {
      title: 'Период',
      key: 'period',
      width: 220,
      render: (_: any, record: Report) =>
        `${dayjs(record.period_start).format('DD.MM.YYYY')} — ${dayjs(record.period_end).format('DD.MM.YYYY')}`,
    },
    {
      title: 'Статус',
      dataIndex: 'status',
      key: 'status',
      width: 130,
      render: (status: string) => (
        <Tag color={getStatusColor(status)}>{getStatusLabel(status)}</Tag>
      ),
    },
    {
      title: 'Создан',
      dataIndex: 'generated_at',
      key: 'generated_at',
      width: 180,
      render: (date: string) => dayjs(date).format('DD.MM.YYYY HH:mm'),
    },
    {
      title: 'Создал',
      key: 'created_by',
      width: 150,
      render: (_: any, record: Report) => record.created_by?.username || '-',
    },
  ];

  return (
    <div>
      <Row justify="space-between" align="middle" style={{ marginBottom: 16 }}>
        <Col>
          <Title level={3} style={{ margin: 0 }}>
            <BarChartOutlined /> Отчёты
          </Title>
        </Col>
        <Col>
          <Space>
            <Button
              icon={<ReloadOutlined />}
              onClick={handleGenerateDaily}
              loading={generatingDaily}
            >
              Ежедневный отчёт
            </Button>
            <Button
              type="primary"
              icon={<TeamOutlined />}
              onClick={handleGenerateMasterPerformance}
              loading={generatingMaster}
            >
              Отчёт по мастерам
            </Button>
            <Button
              icon={<BarChartOutlined />}
              onClick={handleGenerateWeekly}
              loading={generatingWeekly}
            >
              📅 Недельный отчёт по срокам
            </Button>
          </Space>
        </Col>
      </Row>

      <Tabs activeKey={activeTab} onChange={setActiveTab} items={[
        {
          key: 'performance',
          label: '🚗 Производительность мастеров',
          children: (
            <Spin spinning={perfLoading}>
              <Card size="small" style={{ marginBottom: 16 }}>
                <Space wrap>
                  <Text strong>Период:</Text>
                  <RangePicker
                    value={perfRange}
                    onChange={(v) => { if (v && v[0] && v[1]) applyPerfRange(v[0], v[1]); }}
                    format="DD.MM.YYYY"
                    allowClear={false}
                  />
                  <Button onClick={() => applyPerfRange(dayjs(), dayjs())}>Сегодня</Button>
                  <Button onClick={() => applyPerfRange(dayjs().subtract(6, 'day'), dayjs())}>7 дней</Button>
                  <Button onClick={() => applyPerfRange(dayjs().startOf('month'), dayjs())}>Этот месяц</Button>
                  <Button onClick={() => applyPerfRange(
                    dayjs().subtract(1, 'month').startOf('month'),
                    dayjs().subtract(1, 'month').endOf('month'),
                  )}>Прошлый месяц</Button>
                  <Button icon={<ReloadOutlined />} onClick={() => fetchPerformance()} />
                </Space>
              </Card>

              {perfData && (
                <>
                  <Row gutter={12} style={{ marginBottom: 16 }}>
                    <Col span={4}><Card size="small"><Statistic title="Закрыто заявок" value={perfData.totals?.closed_orders ?? 0} /></Card></Col>
                    <Col span={4}><Card size="small"><Statistic title="В срок" value={perfData.totals?.on_time_percent ?? 0} suffix="%" valueStyle={{ color: '#3f8600' }} /></Card></Col>
                    <Col span={4}><Card size="small"><Statistic title="Пробег" value={perfData.totals?.distance_km ?? 0} suffix="км" precision={1} /></Card></Col>
                    <Col span={4}><Card size="small"><Statistic title="Топливо" value={perfData.totals?.fuel_liters ?? 0} suffix="л" precision={1} /></Card></Col>
                    <Col span={4}><Card size="small"><Statistic title="Стоимость топлива" value={perfData.totals?.fuel_cost ?? 0} suffix="₽" precision={0} /></Card></Col>
                    <Col span={4}><Card size="small"><Statistic title="Принято денег" value={perfData.totals?.paid_total ?? 0} suffix="₽" precision={0} /></Card></Col>
                  </Row>

                  <Table
                    dataSource={perfData.rows || []}
                    rowKey="master_id"
                    size="small"
                    pagination={false}
                    scroll={{ x: 1700 }}
                    summary={() => (
                      <Table.Summary.Row>
                        <Table.Summary.Cell index={0} colSpan={2}><Text strong>Итого</Text></Table.Summary.Cell>
                        <Table.Summary.Cell index={2}><Text strong>{perfData.totals?.closed_orders ?? 0}</Text></Table.Summary.Cell>
                        <Table.Summary.Cell index={3}>{perfData.totals?.in_work ?? 0}</Table.Summary.Cell>
                        <Table.Summary.Cell index={4}>{perfData.totals?.on_time_percent != null ? `${perfData.totals.on_time_percent}%` : '—'}</Table.Summary.Cell>
                        <Table.Summary.Cell index={5}>—</Table.Summary.Cell>
                        <Table.Summary.Cell index={6}><Text strong>{Number(perfData.totals?.distance_km || 0).toFixed(1)}</Text></Table.Summary.Cell>
                        <Table.Summary.Cell index={7}>{Number(perfData.totals?.fuel_liters || 0).toFixed(1)}</Table.Summary.Cell>
                        <Table.Summary.Cell index={8}>{Number(perfData.totals?.fuel_cost || 0).toLocaleString('ru-RU')} ₽</Table.Summary.Cell>
                        <Table.Summary.Cell index={9}>{Number(perfData.totals?.cash_total || 0).toLocaleString('ru-RU')} ₽</Table.Summary.Cell>
                        <Table.Summary.Cell index={10}>{Number(perfData.totals?.card_total || 0).toLocaleString('ru-RU')} ₽</Table.Summary.Cell>
                        <Table.Summary.Cell index={11}>{Number(perfData.totals?.cash_on_hand || 0).toLocaleString('ru-RU')} ₽</Table.Summary.Cell>
                        <Table.Summary.Cell index={12}>{Number(perfData.totals?.cost_total || 0).toLocaleString('ru-RU')} ₽</Table.Summary.Cell>
                      </Table.Summary.Row>
                    )}
                    columns={[
                      {
                        title: 'Мастер', dataIndex: 'master_name', key: 'name', fixed: 'left', width: 200,
                        render: (v: string, r: any) => <Link to={`/masters/${r.master_id}`}>{v}</Link>,
                      },
                      { title: 'Район', dataIndex: 'region', key: 'region', width: 130 },
                      {
                        title: 'Закрыто', dataIndex: 'closed_orders', key: 'closed', width: 90,
                        sorter: (a: any, b: any) => a.closed_orders - b.closed_orders,
                        render: (v: number, r: any) => (
                          <span>
                            <Text strong>{v}</Text>
                            {r.in_work > 0 && <Tag color="orange" style={{ marginLeft: 4 }}>{r.in_work} в работе</Tag>}
                          </span>
                        ),
                      },
                      { title: 'В работе', dataIndex: 'in_work', key: 'in_work', width: 90 },
                      {
                        title: 'В срок, %', dataIndex: 'on_time_percent', key: 'ontime', width: 110,
                        sorter: (a: any, b: any) => (a.on_time_percent || 0) - (b.on_time_percent || 0),
                        render: (v: number | null) => v == null ? '—' : (
                          <Progress percent={v} size="small" format={() => `${v}%`} />
                        ),
                      },
                      {
                        title: 'Ср. ч', dataIndex: 'avg_completion_hours', key: 'hours', width: 80,
                        render: (v: number | null) => v ?? '—',
                      },
                      {
                        title: 'Пробег, км', dataIndex: 'distance_km', key: 'km', width: 100,
                        sorter: (a: any, b: any) => a.distance_km - b.distance_km,
                        render: (v: number) => Number(v || 0).toFixed(1),
                      },
                      {
                        title: 'Топливо, л', dataIndex: 'fuel_liters', key: 'liters', width: 100,
                        render: (v: number) => Number(v || 0).toFixed(1),
                      },
                      {
                        title: 'Топливо, ₽', dataIndex: 'fuel_cost', key: 'fuelcost', width: 110,
                        sorter: (a: any, b: any) => a.fuel_cost - b.fuel_cost,
                        render: (v: number) => `${Number(v || 0).toLocaleString('ru-RU')} ₽`,
                      },
                      {
                        title: 'Наличные, ₽', dataIndex: 'cash_total', key: 'cash', width: 120,
                        render: (v: number) => `${Number(v || 0).toLocaleString('ru-RU')} ₽`,
                      },
                      {
                        title: 'На карту, ₽', dataIndex: 'card_total', key: 'card', width: 120,
                        render: (v: number) => `${Number(v || 0).toLocaleString('ru-RU')} ₽`,
                      },
                      {
                        title: 'На руках, ₽', dataIndex: 'cash_on_hand', key: 'onhand', width: 120,
                        render: (v: number) => v > 0
                          ? <Text type="danger">{Number(v).toLocaleString('ru-RU')} ₽</Text>
                          : '—',
                      },
                      {
                        title: 'Сумма заявок, ₽', dataIndex: 'cost_total', key: 'cost', width: 130,
                        render: (v: number) => `${Number(v || 0).toLocaleString('ru-RU')} ₽`,
                      },
                    ]}
                  />
                </>
              )}
            </Spin>
          ),
        },
        {
          key: 'stats',
          label: '📈 Статистика и сроки',
          children: (
            <Spin spinning={statLoading}>
              <Card size="small" style={{ marginBottom: 16 }}>
                <Space wrap>
                  <Text strong>Период:</Text>
                  <RangePicker
                    value={statRange}
                    onChange={(v) => { if (v && v[0] && v[1]) applyRange(v[0], v[1]); }}
                    format="DD.MM.YYYY"
                    allowClear={false}
                  />
                  <Button onClick={() => applyRange(dayjs(), dayjs())}>Сегодня</Button>
                  <Button onClick={() => applyRange(dayjs().subtract(6, 'day'), dayjs())}>7 дней</Button>
                  <Button onClick={() => applyRange(dayjs().startOf('month'), dayjs())}>Этот месяц</Button>
                  <Button icon={<ReloadOutlined />} onClick={() => fetchStatDetailed()} />
                </Space>
              </Card>

              {statData && (
                <>
                  <Alert
                    type="info"
                    showIcon
                    icon={<ClockCircleOutlined />}
                    style={{ marginBottom: 16 }}
                    message={
                      <span style={{ fontSize: 13 }}>
                        <b>Регламент:</b> срочный — {statData.config?.sla_hours?.urgent} раб. ч,
                        высокий — {statData.config?.sla_hours?.high} раб. ч,
                        средний — {statData.config?.sla_hours?.medium} раб. ч,
                        низкий — {statData.config?.sla_hours?.low} раб. ч.
                        <br />
                        <b>Рабочее время:</b> {statData.config?.workday_start}–{statData.config?.workday_end},{' '}
                        {(statData.config?.workdays || []).map((d: number) => DAY_NAMES[d]).join(', ')}.
                        Заявки, поступившие вне графика, начинают отсчёт с 09:00 следующего рабочего дня.
                      </span>
                    }
                  />

                  <Row gutter={16} style={{ marginBottom: 16 }}>
                    <Col span={4}><Card><Statistic title="Создано" value={statData.summary?.created ?? 0} /></Card></Col>
                    <Col span={4}><Card><Statistic title="Выполнено" value={statData.summary?.done ?? 0} valueStyle={{ color: '#3f8600' }} /></Card></Col>
                    <Col span={4}><Card><Statistic title="В работе" value={statData.summary?.in_work ?? 0} valueStyle={{ color: '#faad14' }} /></Card></Col>
                    <Col span={4}><Card><Statistic title="Просрочено сейчас" value={statData.summary?.overdue_now ?? 0} valueStyle={{ color: '#cf1322' }} suffix={<span style={{ fontSize: 11, color: '#cf1322' }}> · &gt;24ч: {statData.summary?.escalated_now ?? 0}</span>} /></Card></Col>
                    <Col span={4}>
                      <Card>
                        <Statistic
                          title="Выполнено в срок"
                          value={statData.summary?.on_time_percent ?? 0}
                          suffix="%"
                          valueStyle={{ color: (statData.summary?.on_time_percent ?? 0) >= 90 ? '#3f8600' : '#faad14' }}
                        />
                      </Card>
                    </Col>
                    <Col span={4}>
                      <Card>
                        <Statistic
                          title="Ср. выполнение"
                          value={statData.summary?.avg_completion_hours ?? 0}
                          suffix="раб. ч"
                          valueStyle={{ color: '#1677ff' }}
                        />
                      </Card>
                    </Col>
                  </Row>

                  <Title level={4}><TrophyOutlined style={{ color: '#faad14' }} /> Топ мастеров</Title>
                  <Table
                    dataSource={statData.top_masters || []}
                    rowKey="master_id"
                    pagination={false}
                    size="small"
                    style={{ marginBottom: 24 }}
                    columns={[
                      {
                        title: '', dataIndex: 'rank', key: 'rank', width: 50,
                        render: (v: number) => ['🥇', '🥈', '🥉'][v - 1] || v,
                      },
                      { title: 'Мастер', dataIndex: 'master_name', key: 'name' },
                      { title: 'Назначено', dataIndex: 'assigned', key: 'assigned' },
                      { title: 'Принято', dataIndex: 'accepted', key: 'accepted' },
                      { title: 'Выполнено', dataIndex: 'completed', key: 'completed', render: (v: number) => <Tag color="green">{v}</Tag> },
                      { title: 'Помощником', dataIndex: 'as_helper', key: 'helper', render: (v: number) => v ? <Tag color="blue">{v}</Tag> : '—' },
                      { title: 'В работе', dataIndex: 'in_work', key: 'in_work', render: (v: number) => <Tag color="orange">{v}</Tag> },
                      {
                        title: 'В срок', dataIndex: 'on_time_percent', key: 'ontime',
                        render: (v: number | null) => v == null ? '—' : (
                          <Tag color={v >= 90 ? 'green' : v >= 70 ? 'orange' : 'red'}>{v}%</Tag>
                        ),
                      },
                      { title: 'Ср. принятие, ч', dataIndex: 'avg_accept_hours', key: 'accept', render: (v: any) => v ?? '—' },
                      { title: 'Ср. выполнение, ч', dataIndex: 'avg_completion_hours', key: 'compl', render: (v: any) => v ?? '—' },
                    ]}
                    locale={{ emptyText: 'За период данных нет' }}
                  />

                  <Title level={4}><UsergroupAddOutlined /> Все мастера</Title>
                  <Table
                    dataSource={statData.masters || []}
                    rowKey="master_id"
                    size="small"
                    style={{ marginBottom: 24 }}
                    pagination={{ pageSize: 15, size: 'small' }}
                    columns={[
                      { title: '№', dataIndex: 'rank', key: 'rank', width: 50 },
                      { title: 'Мастер', dataIndex: 'master_name', key: 'name' },
                      { title: 'Назначено', dataIndex: 'assigned', key: 'assigned' },
                      { title: 'Принято', dataIndex: 'accepted', key: 'accepted' },
                      { title: 'Выполнено', dataIndex: 'completed', key: 'completed' },
                      { title: 'Помощником', dataIndex: 'as_helper', key: 'helper' },
                      { title: 'Отменено', dataIndex: 'cancelled', key: 'cancelled' },
                      { title: 'В работе', dataIndex: 'in_work', key: 'in_work' },
                      { title: 'Просрочено', dataIndex: 'late', key: 'late', render: (v: number) => v ? <Tag color="red">{v}</Tag> : '0' },
                      {
                        title: 'Просрочено сейчас', dataIndex: 'overdue_now', key: 'overdue_now',
                        render: (v: number) => v ? <Tag color="red">{v}</Tag> : '0',
                      },
                      { title: 'В срок, %', dataIndex: 'on_time_percent', key: 'ontime', render: (v: any) => v == null ? '—' : `${v}%` },
                    ]}
                  />

                  <Title level={4}><TrophyOutlined style={{ color: '#1677ff' }} /> Топ диспетчеров</Title>
                  <Table
                    dataSource={statData.top_dispatchers || []}
                    rowKey="dispatcher_id"
                    pagination={false}
                    size="small"
                    style={{ marginBottom: 24 }}
                    columns={[
                      {
                        title: '', dataIndex: 'rank', key: 'rank', width: 50,
                        render: (v: number) => ['🥇', '🥈', '🥉'][v - 1] || v,
                      },
                      { title: 'Диспетчер', dataIndex: 'name', key: 'name' },
                      { title: 'Создано заявок', dataIndex: 'created', key: 'created', render: (v: number) => <Tag color="blue">{v}</Tag> },
                      { title: 'Назначено', dataIndex: 'assigned', key: 'assigned' },
                      { title: 'Подтверждено', dataIndex: 'confirmed', key: 'confirmed', render: (v: number) => <Tag color="green">{v}</Tag> },
                      { title: 'В проблемные', dataIndex: 'problem', key: 'problem', render: (v: number) => v ? <Tag color="orange">{v}</Tag> : '—' },
                      { title: 'Ср. подтверждение, ч', dataIndex: 'avg_confirm_hours', key: 'conf', render: (v: any) => v ?? '—' },
                    ]}
                    locale={{ emptyText: 'За период данных нет' }}
                  />

                  <Title level={4}><TeamOutlined /> Все диспетчеры</Title>
                  <Table
                    dataSource={statData.dispatchers || []}
                    rowKey="dispatcher_id"
                    size="small"
                    style={{ marginBottom: 24 }}
                    pagination={{ pageSize: 15, size: 'small' }}
                    columns={[
                      { title: '№', dataIndex: 'rank', key: 'rank', width: 50 },
                      { title: 'Диспетчер', dataIndex: 'name', key: 'name' },
                      { title: 'Создано', dataIndex: 'created', key: 'created' },
                      { title: 'Назначено', dataIndex: 'assigned', key: 'assigned' },
                      { title: 'Подтверждено', dataIndex: 'confirmed', key: 'confirmed' },
                      { title: 'Отменено', dataIndex: 'cancelled', key: 'cancelled' },
                      { title: 'В проблемные', dataIndex: 'problem', key: 'problem' },
                      { title: 'Всего действий', dataIndex: 'total_actions', key: 'total' },
                    ]}
                  />

                  <Title level={4}><BarChartOutlined /> Сроки по приоритетам</Title>
                  <Table
                    dataSource={statData.sla_by_priority || []}
                    rowKey="priority"
                    pagination={false}
                    size="small"
                    style={{ marginBottom: 24 }}
                    columns={[
                      { title: 'Приоритет', dataIndex: 'label', key: 'label' },
                      { title: 'Норматив, раб. ч', dataIndex: 'sla_hours', key: 'hours' },
                      { title: 'Активных', dataIndex: 'active', key: 'active' },
                      { title: 'Просрочено', dataIndex: 'overdue', key: 'overdue', render: (v: number) => v ? <Tag color="red">{v}</Tag> : '0' },
                      { title: 'Закрыто', dataIndex: 'done', key: 'done' },
                      { title: 'В срок', dataIndex: 'on_time', key: 'ontime' },
                      { title: 'С опозданием', dataIndex: 'late', key: 'late', render: (v: number) => v ? <Tag color="volcano">{v}</Tag> : '0' },
                      {
                        title: '% в срок', dataIndex: 'on_time_percent', key: 'pct',
                        render: (v: any) => v == null ? '—' : (
                          <Progress percent={v} size="small" status={v >= 90 ? 'success' : 'normal'} />
                        ),
                      },
                    ]}
                  />

                  {statData.overdue_orders?.length > 0 && (
                    <>
                      <Title level={4} style={{ color: '#cf1322' }}>
                        ⚠️ Просроченные заявки ({statData.summary?.overdue_now})
                      </Title>
                      <Table
                        dataSource={statData.overdue_orders}
                        rowKey="id"
                        size="small"
                        pagination={false}
                        columns={[
                          {
                            title: 'Номер', dataIndex: 'number', key: 'number', width: 150,
                            render: (v: string, r: any) => <Link to={`/orders/${r.id}`}>{v}</Link>,
                          },
                          { title: 'Приоритет', dataIndex: 'priority_label', key: 'priority', width: 110 },
                          { title: 'Мастер', dataIndex: 'master_name', key: 'master', width: 160 },
                          { title: 'Адрес', dataIndex: 'address', key: 'address' },
                          {
                            title: 'Срок', dataIndex: 'sla_due_at', key: 'due', width: 130,
                            render: (v: string) => v ? dayjs(v).format('DD.MM HH:mm') : '—',
                          },
                          {
                            title: 'Просрочка, раб. ч', dataIndex: 'hours_late', key: 'late', width: 150,
                            render: (v: number) => <Tag color="red">{v} ч</Tag>,
                          },
                        ]}
                      />
                    </>
                  )}

                  {statData.late_reasons?.length > 0 && (
                    <>
                      <Title level={4}>📝 Причины просрочек (закрытые с опозданием)</Title>
                      <Table
                        dataSource={statData.late_reasons}
                        rowKey="id"
                        size="small"
                        pagination={{ pageSize: 10, size: 'small' }}
                        columns={[
                          {
                            title: 'Номер', dataIndex: 'number', key: 'number', width: 150,
                            render: (v: string, r: any) => <Link to={`/orders/${r.id}`}>{v}</Link>,
                          },
                          { title: 'Мастер', dataIndex: 'master_name', key: 'master', width: 170 },
                          {
                            title: 'Причина',
                            dataIndex: 'reason',
                            key: 'reason',
                            render: (v: string) => (
                              <span style={{ fontSize: 12, color: v.startsWith('—') ? '#bfbfbf' : undefined }}>{v}</span>
                            ),
                          },
                          {
                            title: 'Опоздание, раб. ч', dataIndex: 'hours_late', key: 'late', width: 150,
                            render: (v: number) => <Tag color="volcano">{v} ч</Tag>,
                          },
                          {
                            title: 'Закрыта', dataIndex: 'completed_at', key: 'completed', width: 130,
                            render: (v: string) => (v ? dayjs(v).format('DD.MM HH:mm') : '—'),
                          },
                        ]}
                      />
                    </>
                  )}
                </>
              )}
            </Spin>
          ),
        },
        {
          key: 'reports',
          label: '📊 Заявки и мастера',
          children: (
            <>
              {stats && (
                <>
                  <Row gutter={16} style={{ marginBottom: 16 }}>
                    <Col span={6}><Card><Statistic title="Заявок за месяц" value={stats.totalToday} /></Card></Col>
                    <Col span={6}><Card><Statistic title="Выполнено" value={stats.totalCompleted} valueStyle={{ color: '#3f8600' }} /></Card></Col>
                    <Col span={6}><Card><Statistic title="В работе" value={stats.totalInWork} valueStyle={{ color: '#faad14' }} /></Card></Col>
                  </Row>

                  <Title level={4}><TeamOutlined /> Мастера</Title>
                  <Table
                    dataSource={stats.masters || []}
                    rowKey="master_id"
                    pagination={false}
                    size="small"
                    style={{ marginBottom: 24 }}
                    columns={[
                      { title: 'Мастер', dataIndex: 'master_name', key: 'name' },
                      { title: 'Всего', dataIndex: 'total_month', key: 'total' },
                      { title: 'Принято', dataIndex: 'accepted', key: 'accepted' },
                      { title: 'Выполнено', dataIndex: 'completed', key: 'completed', render: (v: number) => <Tag color="green">{v}</Tag> },
                      { title: 'В работе', dataIndex: 'in_work', key: 'in_work', render: (v: number) => <Tag color="orange">{v}</Tag> },
                      { title: '%', dataIndex: 'completion_rate', key: 'rate', render: (v: number) => v + '%' },
                      { title: 'Пробег, км', dataIndex: 'mileage_km', key: 'mileage' },
                    ]}
                  />

                  <Title level={4}><UsergroupAddOutlined /> Диспетчеры</Title>
                  <Table
                    dataSource={stats.dispatchers || []}
                    rowKey="dispatcher_id"
                    pagination={false}
                    size="small"
                    columns={[
                      { title: 'Диспетчер', dataIndex: 'name', key: 'name' },
                      { title: 'Создано заявок', dataIndex: 'created_orders', key: 'created' },
                      { title: 'Подтверждено', dataIndex: 'confirmed_orders', key: 'confirmed', render: (v: number) => <Tag color="green">{v}</Tag> },
                    ]}
                  />
                </>
              )}

              <Card>
                <Table
                  columns={columns}
                  dataSource={reports}
                  rowKey="id"
                  loading={loading}
                  pagination={{ pageSize: 10 }}
                  onRow={(r) => ({
                    onClick: () => setViewReport(r),
                    style: { cursor: 'pointer' },
                  })}
                  locale={{ emptyText: 'Отчётов пока нет. Нажмите кнопку выше, чтобы сгенерировать.' }}
                />
              </Card>
            </>
          ),
        },
        {
          key: 'erc',
          label: '💰 ЕРЦ Начисления',
          children: (
            <>
              {ercData ? (
                <>
                  <Row gutter={16} style={{ marginBottom: 16 }}>
                    <Col span={4}>
                      <Card><Statistic title="Лицевых счетов" value={ercData.accounts_count} /></Card>
                    </Col>
                    <Col span={4}>
                      <Card><Statistic title="Клиентов с ЕРЦ" value={ercData.clients_with_erc} /></Card>
                    </Col>
                    <Col span={4}>
                      <Card><Statistic title="Всего записей" value={ercData.totals.records_count} /></Card>
                    </Col>
                    <Col span={4}>
                      <Card><Statistic title="Начислено (всего)" value={`${ercData.totals.charged_total.toLocaleString()} ₽`} valueStyle={{ color: '#1677ff' }} /></Card>
                    </Col>
                    <Col span={4}>
                      <Card><Statistic title="Оплачено (всего)" value={`${ercData.totals.paid_total.toLocaleString()} ₽`} valueStyle={{ color: '#52c41a' }} /></Card>
                    </Col>
                    <Col span={4}>
                      <Card>
                        <Statistic
                          title="Собираемость"
                          value={ercData.totals.paid_percent}
                          suffix="%"
                          valueStyle={{ color: ercData.totals.paid_percent >= 80 ? '#52c41a' : '#faad14' }}
                        />
                      </Card>
                    </Col>
                  </Row>

                  <Title level={4}><DollarOutlined /> По месяцам</Title>
                  <Table
                    dataSource={ercData.months.map((m: any, i: number) => ({ ...m, _k: i }))}
                    rowKey="_k"
                    loading={ercLoading}
                    size="small"
                    pagination={{ pageSize: 24 }}
                    columns={[
                      { 
                        title: 'Месяц', dataIndex: 'period_label', key: 'period', width: 150,
                        render: (v: string) => <Text strong>{v}</Text>,
                      },
                      { 
                        title: 'Записей', dataIndex: 'records_count', key: 'cnt', width: 90,
                        align: 'right' as const,
                      },
                      { 
                        title: 'Начислено', dataIndex: 'charged_total', key: 'ch', width: 160,
                        align: 'right' as const,
                        render: (v: number) => <Text style={{ color: '#1677ff' }}>{v.toLocaleString()} ₽</Text>,
                      },
                      { 
                        title: 'Оплачено', dataIndex: 'paid_total', key: 'pd', width: 160,
                        align: 'right' as const,
                        render: (v: number) => <Text style={{ color: '#52c41a' }}>{v.toLocaleString()} ₽</Text>,
                      },
                      { 
                        title: 'Сальдо нач.', dataIndex: 'balance_start_total', key: 'bs', width: 150,
                        align: 'right' as const,
                        render: (v: number) => <Text type={v >= 0 ? 'secondary' : 'danger'}>{v.toLocaleString()} ₽</Text>,
                      },
                      { 
                        title: 'Сальдо кон.', dataIndex: 'balance_end_total', key: 'be', width: 150,
                        align: 'right' as const,
                        render: (v: number) => <Text type={v >= 0 ? 'secondary' : 'danger'}>{v.toLocaleString()} ₽</Text>,
                      },
                      {
                        title: '% оплаты', dataIndex: 'paid_percent', key: 'pp', width: 200,
                        render: (v: number) => (
                          <Progress
                            percent={v}
                            size="small"
                            strokeColor={v >= 80 ? '#52c41a' : v >= 50 ? '#faad14' : '#ff4d4f'}
                            format={(p) => `${p}%`}
                          />
                        ),
                      },
                    ]}
                  />
                </>
              ) : (
                <Card><Spin />{ercLoading && ' Загрузка данных ЕРЦ...'}</Card>
              )}
            </>
          ),
        },
      ]} />

      <Modal
        open={!!viewReport}
        onCancel={() => setViewReport(null)}
        footer={null}
        width={980}
        title={viewReport ? `${viewReport.title} · ${dayjs(viewReport.period_start).format('DD.MM')}–${dayjs(viewReport.period_end).format('DD.MM')}` : ''}
      >
        {viewReport ? (() => {
          const d: any = viewReport.data || {};
          if (Array.isArray(d.master_stats)) {
            const s = d.summary || {};
            return (
              <>
                <Row gutter={12} style={{ marginBottom: 12 }}>
                  <Col span={4}><Card size="small"><Statistic title="Создано" value={s.created ?? '—'} /></Card></Col>
                  <Col span={4}><Card size="small"><Statistic title="Выполнено" value={s.completed ?? '—'} /></Card></Col>
                  <Col span={4}><Card size="small"><Statistic title="С опозданием" value={s.late ?? '—'} valueStyle={{ color: '#fa541c' }} /></Card></Col>
                  <Col span={4}><Card size="small"><Statistic title="% опозданий" value={s.late_percent ?? '—'} suffix={s.late_percent != null ? '%' : ''} /></Card></Col>
                  <Col span={4}><Card size="small"><Statistic title="Просрочено сейчас" value={s.overdue_now ?? '—'} valueStyle={{ color: '#cf1322' }} /></Card></Col>
                  <Col span={4}><Card size="small"><Statistic title="Более суток" value={s.escalated ?? '—'} valueStyle={{ color: '#cf1322' }} /></Card></Col>
                </Row>
                <Table
                  dataSource={d.master_stats}
                  rowKey="master_id"
                  size="small"
                  pagination={{ pageSize: 15, size: 'small' }}
                  locale={{ emptyText: 'За период данных нет' }}
                  columns={[
                    { title: 'Мастер', dataIndex: 'master_name', key: 'name', width: 200 },
                    { title: 'Назначено', dataIndex: 'assigned', key: 'a', width: 100 },
                    { title: 'Выполнено', dataIndex: 'completed', key: 'c', width: 100 },
                    {
                      title: 'С опозданием', dataIndex: 'late', key: 'l', width: 120,
                      render: (v: number) => v ? <Tag color="volcano">{v}</Tag> : '0',
                    },
                    {
                      title: '% опозданий', dataIndex: 'late_percent', key: 'lp', width: 110,
                      render: (v: any) => v == null ? '—' : (
                        <Tag color={v >= 30 ? 'red' : v >= 10 ? 'orange' : 'green'}>{v}%</Tag>
                      ),
                    },
                    {
                      title: 'Ср. опоздание, раб. ч', dataIndex: 'avg_hours_late', key: 'hl', width: 160,
                      render: (v: any) => v ?? '—',
                    },
                    {
                      title: 'Просрочено сейчас', dataIndex: 'overdue_now', key: 'o', width: 160,
                      render: (v: number) => v ? <Tag color="red">{v}</Tag> : '0',
                    },
                    {
                      title: 'Причины (последние)', dataIndex: 'reasons', key: 'r',
                      render: (v: string[]) => (v && v.length)
                        ? <span style={{ fontSize: 12 }}>{v.join('; ')}</span>
                        : <span style={{ color: '#bfbfbf' }}>—</span>,
                    },
                  ]}
                />
              </>
            );
          }
          return <pre style={{ fontSize: 12, maxHeight: 500, overflow: 'auto' }}>{JSON.stringify(d, null, 2)}</pre>;
        })() : null}
      </Modal>
    </div>
  );
};

export default ReportsPage;
