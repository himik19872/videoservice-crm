import React, { useState, useEffect } from 'react';
import { Table, Card, Typography, Input, Tag, Space, message, Spin, Row, Col, Statistic, Progress, Button } from 'antd';
import { SearchOutlined, ReloadOutlined } from '@ant-design/icons';
import api from '../services/api';
import type { ErcBillingRecord } from '../types';

const { Title, Text } = Typography;

const ErcPaymentsPage: React.FC = () => {
  const [data, setData] = useState<ErcBillingRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState('');
  const [searched, setSearched] = useState(false);

  // Статистика по начислениям (для бухгалтера)
  const [summary, setSummary] = useState<any>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [noAccess, setNoAccess] = useState(false);

  useEffect(() => {
    fetchSummary();
  }, []);

  const fetchSummary = async () => {
    setSummaryLoading(true);
    try {
      const res = await api.get('/reports/erc-summary/');
      setSummary(res.data);
      setNoAccess(false);
    } catch (e: any) {
      // у сотрудника может не быть права reports_view — просто скрываем статистику
      if (e?.response?.status === 403) setNoAccess(true);
    } finally {
      setSummaryLoading(false);
    }
  };

  const handleSearch = async (value: string) => {
    if (!value.trim()) return;
    setSearch(value);
    setLoading(true);
    setSearched(true);
    try {
      // Ищем по номеру счёта или адресу
      const res = await api.get('/erc-billing/', {
        params: { search: value, page_size: 100 },
      });
      setData(res.data.results || []);
      if ((res.data.results || []).length === 0) {
        message.info('Ничего не найдено');
      }
    } catch (err) {
      message.error('Ошибка поиска');
    } finally {
      setLoading(false);
    }
  };

  const columns = [
    { title: 'Л/счёт', dataIndex: 'account_number', key: 'account', width: 160 },
    { title: 'ФИО', dataIndex: 'account_name', key: 'name', width: 200, ellipsis: true },
    { title: 'Период', dataIndex: 'period', key: 'period', width: 100,
      render: (d: string) => { const [y, m] = d.split('-'); return `${m}.${y}`; },
    },
    { title: 'Начислено', dataIndex: 'charged', key: 'charged', align: 'right' as const, width: 120,
      render: (v: string) => `${parseFloat(v).toFixed(2)} ₽`,
    },
    { title: 'Оплачено', dataIndex: 'paid', key: 'paid', align: 'right' as const, width: 120,
      render: (v: string) => {
        const n = parseFloat(v);
        return <Text strong style={{ color: n > 0 ? '#52c41a' : '#ff4d4f' }}>{n.toFixed(2)} ₽</Text>;
      },
    },
    {
      title: '%', dataIndex: 'paid_percent', key: 'pct', align: 'right' as const, width: 70,
      render: (v: string) => {
        const p = parseFloat(v);
        return <Tag color={p >= 100 ? 'green' : p >= 50 ? 'orange' : 'red'}>{p.toFixed(1)}%</Tag>;
      },
    },
    { title: 'Сальдо кон.', dataIndex: 'balance_end', key: 'balance', align: 'right' as const, width: 120,
      render: (v: string) => `${parseFloat(v).toFixed(2)} ₽`,
    },
  ];

  return (
    <div style={{ maxWidth: 1100 }}>
      <Title level={3}>🏦 Платежи ЕРЦ</Title>

      {/* Статистика по начислениям */}
      {!noAccess && (
        <Spin spinning={summaryLoading}>
          <Card
            size="small"
            style={{ marginBottom: 16 }}
            title="📊 Статистика по начислениям"
            extra={<Button size="small" icon={<ReloadOutlined />} onClick={fetchSummary} />}
          >
            {summary ? (
              <>
                <Row gutter={16} style={{ marginBottom: 16 }}>
                  <Col span={4}>
                    <Statistic title="Лицевых счетов" value={summary.accounts_count} />
                  </Col>
                  <Col span={4}>
                    <Statistic title="Клиентов с ЕРЦ" value={summary.clients_with_erc} />
                  </Col>
                  <Col span={4}>
                    <Statistic title="Всего записей" value={summary.totals?.records_count} />
                  </Col>
                  <Col span={4}>
                    <Statistic
                      title="Начислено (всего)"
                      value={`${(summary.totals?.charged_total || 0).toLocaleString()} ₽`}
                      valueStyle={{ color: '#1677ff' }}
                    />
                  </Col>
                  <Col span={4}>
                    <Statistic
                      title="Оплачено (всего)"
                      value={`${(summary.totals?.paid_total || 0).toLocaleString()} ₽`}
                      valueStyle={{ color: '#52c41a' }}
                    />
                  </Col>
                  <Col span={4}>
                    <Statistic
                      title="Собираемость"
                      value={summary.totals?.paid_percent}
                      suffix="%"
                      valueStyle={{
                        color: (summary.totals?.paid_percent ?? 0) >= 80 ? '#52c41a' : '#faad14',
                      }}
                    />
                  </Col>
                </Row>

                <Table
                  dataSource={(summary.months || []).map((m: any, i: number) => ({ ...m, _k: i }))}
                  rowKey="_k"
                  size="small"
                  pagination={{ pageSize: 12, showSizeChanger: false }}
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
                      render: (v: number) => <Text style={{ color: '#1677ff' }}>{Number(v || 0).toLocaleString()} ₽</Text>,
                    },
                    {
                      title: 'Оплачено', dataIndex: 'paid_total', key: 'pd', width: 160,
                      align: 'right' as const,
                      render: (v: number) => <Text style={{ color: '#52c41a' }}>{Number(v || 0).toLocaleString()} ₽</Text>,
                    },
                    {
                      title: 'Сальдо нач.', dataIndex: 'balance_start_total', key: 'bs', width: 150,
                      align: 'right' as const,
                      render: (v: number) => <Text type={v >= 0 ? 'secondary' : 'danger'}>{Number(v || 0).toLocaleString()} ₽</Text>,
                    },
                    {
                      title: 'Сальдо кон.', dataIndex: 'balance_end_total', key: 'be', width: 150,
                      align: 'right' as const,
                      render: (v: number) => <Text type={v >= 0 ? 'secondary' : 'danger'}>{Number(v || 0).toLocaleString()} ₽</Text>,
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
              <Text type="secondary">Данных пока нет</Text>
            )}
          </Card>
        </Spin>
      )}

      <Card size="small" style={{ marginBottom: 16 }}>
        <Text type="secondary">
          Поиск по номеру лицевого счёта или ФИО абонента. Показывает последние начисления и факт оплаты.
        </Text>
      </Card>

      <Input.Search
        placeholder="Введите № лицевого счёта или ФИО..."
        enterButton={<><SearchOutlined /> Найти</>}
        size="large"
        onSearch={handleSearch}
        style={{ marginBottom: 16 }}
        allowClear
      />

      {searched && (
        <Table
          columns={columns}
          dataSource={data}
          rowKey="id"
          loading={loading}
          pagination={false}
          size="small"
          scroll={{ x: 900 }}
          locale={{ emptyText: 'Ничего не найдено' }}
        />
      )}
    </div>
  );
};

export default ErcPaymentsPage;
