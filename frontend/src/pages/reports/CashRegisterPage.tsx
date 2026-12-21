import React, { useCallback, useEffect, useState } from 'react';
import {
  Card, Table, Tabs, Tag, Button, Space, Typography, Row, Col, Statistic,
  Modal, Input, message, Alert, Empty, Spin, Popconfirm,
} from 'antd';
import {
  ReloadOutlined, PrinterOutlined, CheckCircleOutlined, DollarOutlined,
  CreditCardOutlined, BankOutlined, TeamOutlined,
} from '@ant-design/icons';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';
import { can } from '../../utils/access';

const { Title, Text } = Typography;
const { TextArea } = Input;

interface CardPayment {
  id: number;
  order_id: number;
  order_number: string;
  client_name: string;
  master_id: number | null;
  master_name: string;
  amount: number;
  method: string;
  method_display: string;
  paid_at: string;
  paid_at_display: string;
  notes: string;
}

interface MasterDebt {
  id: number;
  order_id: number;
  order_number: string;
  client_name: string;
  amount: number;
  payment_id: number | null;
  method_display: string;
  created_at: string;
  created_at_display: string;
}

interface MasterGroup {
  id: number;
  name: string;
  phone: string;
  amount: number;
  debts_count: number;
  oldest_days: number;
  debts: MasterDebt[];
}

interface Receipt {
  id: number;
  number: string;
  kind: string;
  kind_display: string;
  amount: number;
  master_name: string;
  payer_name: string;
  basis: string;
  received_by_name: string;
  created_at_display: string;
  payments_count: number;
}

const money = (v: number | string | null | undefined) =>
  `${Number(v || 0).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ₽`;

const methodIcons: Record<string, string> = {
  cash: '💵', card: '💳', transfer: '🏦', online: '🌐',
};

const CashRegisterPage: React.FC = () => {
  const { user } = useAuth();
  const canManage = can(user, 'payments_manage');

  const [loading, setLoading] = useState(false);
  const [queue, setQueue] = useState<any>({ cards: [], masters: [], summary: {} });
  const [receipts, setReceipts] = useState<Receipt[]>([]);
  const [receiptsLoading, setReceiptsLoading] = useState(false);
  const [payments, setPayments] = useState<any[]>([]);
  const [paymentsLoading, setPaymentsLoading] = useState(false);
  const [tab, setTab] = useState('cash');

  // Приём наличных от мастера
  const [acceptMaster, setAcceptMaster] = useState<MasterGroup | null>(null);
  const [acceptNotes, setAcceptNotes] = useState('');
  const [acceptBusy, setAcceptBusy] = useState(false);

  // Подтверждение поступления на карту
  const [confirmCard, setConfirmCard] = useState<CardPayment | null>(null);
  const [confirmNotes, setConfirmNotes] = useState('');
  const [confirmBusy, setConfirmBusy] = useState(false);

  // Только что сформированный ПКО
  const [receipt, setReceipt] = useState<Receipt | null>(null);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get('/cash/queue/');
      setQueue(res.data);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось загрузить очередь кассы');
    } finally {
      setLoading(false);
    }
  }, []);

  const loadReceipts = useCallback(async () => {
    setReceiptsLoading(true);
    try {
      const res = await api.get('/cash/receipts/');
      setReceipts(res.data.items || []);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось загрузить ордера');
    } finally {
      setReceiptsLoading(false);
    }
  }, []);

  const loadPayments = useCallback(async () => {
    setPaymentsLoading(true);
    try {
      const res = await api.get('/payments/?page_size=300');
      setPayments(res.data.results || res.data);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось загрузить оплаты');
    } finally {
      setPaymentsLoading(false);
    }
  }, []);

  useEffect(() => { loadQueue(); }, [loadQueue]);
  useEffect(() => {
    if (tab === 'receipts') loadReceipts();
    if (tab === 'all') loadPayments();
  }, [tab, loadReceipts, loadPayments]);

  /** Печать приходного кассового ордера */
  const printReceipt = async (id: number) => {
    try {
      const token = localStorage.getItem('token');
      const response = await fetch(`/api/cash/receipts/${id}/print/`, {
        headers: { Authorization: `Token ${token}` },
      });
      const html = await response.text();
      if (!response.ok) {
        message.error('Не удалось сформировать печатную форму ПКО');
        return;
      }
      const w = window.open('', '_blank');
      if (w) {
        w.document.write(html);
        w.document.close();
      }
    } catch (e) {
      message.error('Ошибка печати');
    }
  };

  const openAccept = (m: MasterGroup) => {
    setAcceptMaster(m);
    setAcceptNotes('');
  };

  const submitAccept = async () => {
    if (!acceptMaster) return;
    setAcceptBusy(true);
    try {
      const res = await api.post('/cash/accept_master/', {
        master_id: acceptMaster.id,
        notes: acceptNotes,
      });
      message.success(`Принято ${money(res.data.amount)} · ${res.data.receipt.number}`);
      setAcceptMaster(null);
      setReceipt(res.data.receipt);
      await loadQueue();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось принять наличные');
    } finally {
      setAcceptBusy(false);
    }
  };

  const submitConfirmCard = async () => {
    if (!confirmCard) return;
    setConfirmBusy(true);
    try {
      const res = await api.post('/cash/confirm_card/', {
        payment_id: confirmCard.id,
        notes: confirmNotes,
      });
      message.success(`Приход на карту ${money(res.data.amount)} зафиксирован`);
      setConfirmCard(null);
      setReceipt(res.data.receipt);
      await loadQueue();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось подтвердить оплату');
    } finally {
      setConfirmBusy(false);
    }
  };

  const s = queue.summary || {};

  // ── Колонки ────────────────────────────────────────────────────────────

  const cashColumns: any[] = [
    {
      title: 'Мастер', key: 'name',
      render: (_: any, m: MasterGroup) => (
        <div>
          <Text strong>{m.name || '—'}</Text>
          {m.phone && <div style={{ fontSize: 12, color: '#8c8c8c' }}>{m.phone}</div>}
        </div>
      ),
    },
    {
      title: 'Заявок к сдаче', dataIndex: 'debts_count', key: 'count', width: 140,
      render: (v: number) => <Tag color="blue">{v}</Tag>,
    },
    {
      title: 'Сумма к сдаче', dataIndex: 'amount', key: 'amount', width: 160,
      render: (v: number) => <Text strong style={{ color: '#cf1322', fontSize: 15 }}>{money(v)}</Text>,
    },
    {
      title: 'Самый старый', dataIndex: 'oldest_days', key: 'oldest', width: 130,
      render: (v: number) => v > 0
        ? <Tag color={v > 14 ? 'red' : v > 7 ? 'orange' : 'default'}>{v} дн. назад</Tag>
        : <Tag color="green">сегодня</Tag>,
    },
    {
      title: '', key: 'actions', width: 220,
      render: (_: any, m: MasterGroup) => (
        <Space>
          <Button
            type="primary"
            icon={<DollarOutlined />}
            disabled={!canManage}
            onClick={() => openAccept(m)}
          >
            Принять {money(m.amount)}
          </Button>
        </Space>
      ),
    },
  ];

  const cardColumns: any[] = [
    {
      title: 'Дата', dataIndex: 'paid_at_display', key: 'date', width: 150,
      sorter: (a: CardPayment, b: CardPayment) => a.paid_at.localeCompare(b.paid_at),
    },
    {
      title: 'Заявка', dataIndex: 'order_number', key: 'order', width: 160,
      render: (v: string, r: CardPayment) => (
        <span>
          <Text strong>{v}</Text>
          {r.client_name && <div style={{ fontSize: 12, color: '#8c8c8c' }}>{r.client_name}</div>}
        </span>
      ),
    },
    {
      title: 'Мастер', dataIndex: 'master_name', key: 'master', width: 170,
      render: (v: string) => v || '—',
    },
    {
      title: 'Вид оплаты', dataIndex: 'method_display', key: 'method', width: 120,
      render: (v: string, r: CardPayment) => (
        <Tag color={r.method === 'card' ? 'blue' : 'purple'}>
          {methodIcons[r.method] || '💳'} {v}
        </Tag>
      ),
    },
    {
      title: 'Сумма', dataIndex: 'amount', key: 'amount', width: 130,
      render: (v: number) => <Text strong style={{ color: '#1677ff' }}>{money(v)}</Text>,
    },
    {
      title: '', key: 'actions', width: 240,
      render: (_: any, r: CardPayment) => (
        <Button
          type="primary"
          icon={<CheckCircleOutlined />}
          disabled={!canManage}
          onClick={() => { setConfirmCard(r); setConfirmNotes(''); }}
        >
          Приход на карту
        </Button>
      ),
    },
  ];

  const receiptColumns: any[] = [
    { title: 'Номер', dataIndex: 'number', key: 'number', width: 170, render: (v: string) => <Text strong>{v}</Text> },
    { title: 'Дата', dataIndex: 'created_at_display', key: 'date', width: 150 },
    {
      title: 'Вид', dataIndex: 'kind_display', key: 'kind', width: 210,
      render: (v: string, r: Receipt) => (
        <Tag color={r.kind === 'cash_master' ? 'green' : 'blue'}>{v}</Tag>
      ),
    },
    { title: 'От кого', key: 'payer', render: (_: any, r: Receipt) => r.payer_name || r.master_name || '—' },
    { title: 'Основание', dataIndex: 'basis', key: 'basis', ellipsis: true },
    {
      title: 'Сумма', dataIndex: 'amount', key: 'amount', width: 130,
      render: (v: number) => <Text strong>{money(v)}</Text>,
    },
    { title: 'Кассир', dataIndex: 'received_by_name', key: 'cashier', width: 170 },
    {
      title: '', key: 'actions', width: 120,
      render: (_: any, r: Receipt) => (
        <Button icon={<PrinterOutlined />} onClick={() => printReceipt(r.id)}>
          Печать
        </Button>
      ),
    },
  ];

  const paymentsColumns: any[] = [
    {
      title: 'Дата', dataIndex: 'paid_at', key: 'date', width: 150,
      render: (v: string) => new Date(v).toLocaleString('ru-RU'),
    },
    {
      title: 'Заявка', dataIndex: 'order_number', key: 'order', width: 160,
      render: (v: string, r: any) => (
        <span>
          <Text strong>{v}</Text>
          {r.client_name && <div style={{ fontSize: 12, color: '#8c8c8c' }}>{r.client_name}</div>}
        </span>
      ),
    },
    { title: 'Мастер', dataIndex: 'master_name', key: 'master', width: 170, render: (v: string) => v || '—' },
    {
      title: 'Вид оплаты', dataIndex: 'payment_method_display', key: 'method', width: 130,
      render: (v: string, r: any) => (
        <Tag color={r.payment_method === 'cash' ? 'green' : 'blue'}>
          {methodIcons[r.payment_method] || '💳'} {v}
        </Tag>
      ),
    },
    {
      title: 'Сумма', dataIndex: 'amount', key: 'amount', width: 120,
      render: (v: number) => <Text strong>{money(v)}</Text>,
    },
    {
      title: 'Касса', key: 'cashier', width: 200,
      render: (_: any, r: any) => r.cashier_confirmed
        ? <Tag color="green">✔ Подтверждено{r.cashier_confirmed_by_name ? ` · ${r.cashier_confirmed_by_name}` : ''}</Tag>
        : <Tag color="orange">⏳ Ждёт кассу</Tag>,
    },
    {
      title: 'Ордер', key: 'receipt', width: 110,
      render: (_: any, r: any) => r.receipt
        ? (
          <Button size="small" icon={<PrinterOutlined />} onClick={() => printReceipt(r.receipt)}>
            ПКО
          </Button>
        ) : '—',
    },
  ];

  return (
    <div>
      <Title level={3}>💼 Касса</Title>

      <Row gutter={16} style={{ marginBottom: 20 }}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="На карту — ждут подтверждения"
              value={s.cards_count || 0}
              suffix={<span style={{ fontSize: 13 }}>шт.</span>}
              prefix={<CreditCardOutlined />}
            />
            <Text type="secondary" style={{ fontSize: 12 }}>{money(s.cards_amount || 0)}</Text>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="Наличные у мастеров"
              value={s.cash_amount || 0}
              precision={2}
              suffix="₽"
              prefix={<DollarOutlined />}
              valueStyle={{ color: (s.cash_amount || 0) > 0 ? '#cf1322' : undefined }}
            />
            <Text type="secondary" style={{ fontSize: 12 }}>
              {s.cash_masters || 0} мастер(ов) · {s.cash_debts || 0} заявок
            </Text>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="Принято сегодня"
              value={s.today_received || 0}
              precision={2}
              suffix="₽"
              prefix={<BankOutlined />}
              valueStyle={{ color: '#3f8600' }}
            />
            <Text type="secondary" style={{ fontSize: 12 }}>ордеров: {s.today_receipts || 0}</Text>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <div style={{ marginBottom: 12 }}>
              <Text type="secondary">Обновление очереди</Text>
            </div>
            <Button icon={<ReloadOutlined />} onClick={() => { loadQueue(); loadReceipts(); loadPayments(); }} loading={loading}>
              Обновить
            </Button>
          </Card>
        </Col>
      </Row>

      {!canManage && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message="Режим просмотра"
          description="Для приёма наличных и подтверждения карты нужно право «Финансы: управление»."
        />
      )}

      <Card>
        <Tabs
          activeKey={tab}
          onChange={setTab}
          items={[
            {
              key: 'cash',
              label: (
                <span>
                  <DollarOutlined /> Наличные от мастеров
                  {(s.cash_masters || 0) > 0 && (
                    <Tag color="red" style={{ marginLeft: 6 }}>{s.cash_masters}</Tag>
                  )}
                </span>
              ),
              children: loading ? <Spin /> : (queue.masters || []).length === 0 ? (
                <Empty description="Наличных у мастеров нет" />
              ) : (
                <Table
                  dataSource={queue.masters}
                  rowKey="id"
                  size="middle"
                  pagination={false}
                  columns={cashColumns}
                  expandable={{
                    expandedRowRender: (m: MasterGroup) => (
                      <Table
                        dataSource={m.debts}
                        rowKey="id"
                        size="small"
                        pagination={false}
                        columns={[
                          {
                            title: 'Заявка', dataIndex: 'order_number', key: 'order', width: 160,
                            render: (v: string, d: MasterDebt) => (
                              <span>
                                <Text strong>{v}</Text>
                                {d.client_name && <div style={{ fontSize: 12, color: '#8c8c8c' }}>{d.client_name}</div>}
                              </span>
                            ),
                          },
                          { title: 'Клиент', dataIndex: 'client_name', key: 'client' },
                          { title: 'Дата получения денег', dataIndex: 'created_at_display', key: 'date', width: 170 },
                          { title: 'Вид', dataIndex: 'method_display', key: 'method', width: 120 },
                          {
                            title: 'Сумма', dataIndex: 'amount', key: 'amount', width: 130,
                            render: (v: number) => <Text strong>{money(v)}</Text>,
                          },
                        ]}
                      />
                    ),
                  }}
                />
              ),
            },
            {
              key: 'cards',
              label: (
                <span>
                  <CreditCardOutlined /> Оплата на карту
                  {(s.cards_count || 0) > 0 && (
                    <Tag color="orange" style={{ marginLeft: 6 }}>{s.cards_count}</Tag>
                  )}
                </span>
              ),
              children: loading ? <Spin /> : (queue.cards || []).length === 0 ? (
                <Empty description="Нет оплат на карту, ожидающих подтверждения" />
              ) : (
                <Table
                  dataSource={queue.cards}
                  rowKey="id"
                  size="middle"
                  pagination={{ pageSize: 20 }}
                  columns={cardColumns}
                />
              ),
            },
            {
              key: 'all',
              label: <span><TeamOutlined /> Все оплаты по заявкам</span>,
              children: (
                <Table
                  dataSource={payments}
                  rowKey="id"
                  size="middle"
                  loading={paymentsLoading}
                  pagination={{ pageSize: 20 }}
                  columns={paymentsColumns}
                />
              ),
            },
            {
              key: 'receipts',
              label: <span><BankOutlined /> Приходные ордера (ПКО)</span>,
              children: (
                <Table
                  dataSource={receipts}
                  rowKey="id"
                  size="middle"
                  loading={receiptsLoading}
                  pagination={{ pageSize: 20 }}
                  columns={receiptColumns}
                />
              ),
            },
          ]}
        />
      </Card>

      {/* Приём наличных от мастера */}
      <Modal
        title={`Приём наличных от мастера: ${acceptMaster?.name || ''}`}
        open={!!acceptMaster}
        onCancel={() => setAcceptMaster(null)}
        onOk={submitAccept}
        okText={`Принять ${money(acceptMaster?.amount || 0)} и оформить ПКО`}
        cancelText="Отмена"
        confirmLoading={acceptBusy}
        width={760}
      >
        {acceptMaster && (
          <>
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 12 }}
              message={`К сдаче: ${money(acceptMaster.amount)} (${acceptMaster.debts_count} заявок)`}
              description="После подтверждения долги будут закрыты, а приходный кассовый ордер сформирован."
            />
            <Table
              dataSource={acceptMaster.debts}
              rowKey="id"
              size="small"
              pagination={false}
              columns={[
                { title: 'Заявка', dataIndex: 'order_number', key: 'o', width: 160 },
                { title: 'Клиент', dataIndex: 'client_name', key: 'c' },
                { title: 'Дата', dataIndex: 'created_at_display', key: 'd', width: 150 },
                {
                  title: 'Сумма', dataIndex: 'amount', key: 'a', width: 120,
                  render: (v: number) => <Text strong>{money(v)}</Text>,
                },
              ]}
              summary={() => (
                <Table.Summary.Row>
                  <Table.Summary.Cell index={0} colSpan={3}><Text strong>Итого к сдаче</Text></Table.Summary.Cell>
                  <Table.Summary.Cell index={3}>
                    <Text strong style={{ color: '#cf1322' }}>{money(acceptMaster.amount)}</Text>
                  </Table.Summary.Cell>
                </Table.Summary.Row>
              )}
            />
            <div style={{ marginTop: 14 }}>
              <Text type="secondary">Примечание к ордеру (необязательно)</Text>
              <TextArea
                rows={2}
                value={acceptNotes}
                onChange={e => setAcceptNotes(e.target.value)}
                placeholder="Например: сдал вместе с накладной №…"
              />
            </div>
          </>
        )}
      </Modal>

      {/* Подтверждение поступления на карту */}
      <Modal
        title="Подтверждение прихода на карту"
        open={!!confirmCard}
        onCancel={() => setConfirmCard(null)}
        onOk={submitConfirmCard}
        okText="Подтвердить приход"
        cancelText="Отмена"
        confirmLoading={confirmBusy}
        width={560}
      >
        {confirmCard && (
          <>
            <p style={{ fontSize: 15 }}>
              <Text strong>{confirmCard.order_number}</Text>
              {' · '}
              {confirmCard.client_name || '—'}
              {' · '}
              {confirmCard.master_name || '—'}
            </p>
            <p style={{ fontSize: 15, margin: '10px 0' }}>
              Сумма: <Text strong style={{ color: '#1677ff', fontSize: 18 }}>{money(confirmCard.amount)}</Text>
              {' '}<Tag color="blue">{confirmCard.method_display}</Tag>
            </p>
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 12 }}
              message="Проверьте, что деньги действительно поступили на карту / счёт"
              description="После подтверждения будет сформирован приходный кассовый ордер."
            />
            <Text type="secondary">Примечание (необязательно)</Text>
            <TextArea
              rows={2}
              value={confirmNotes}
              onChange={e => setConfirmNotes(e.target.value)}
              placeholder="Например: поступление по выписке от 03.12"
            />
          </>
        )}
      </Modal>

      {/* Сформированный ПКО */}
      <Modal
        title="✅ Приходный кассовый ордер сформирован"
        open={!!receipt}
        onCancel={() => setReceipt(null)}
        footer={[
          <Button key="close" onClick={() => setReceipt(null)}>Закрыть</Button>,
          <Button
            key="print"
            type="primary"
            icon={<PrinterOutlined />}
            onClick={() => receipt && printReceipt(receipt.id)}
          >
            Печать ПКО
          </Button>,
        ]}
        width={520}
      >
        {receipt && (
          <div>
            <p style={{ fontSize: 16, marginBottom: 6 }}>
              <Text strong>ПКО {receipt.number}</Text>
            </p>
            <p style={{ fontSize: 15, margin: '4px 0' }}>
              Сумма: <Text strong style={{ fontSize: 18, color: '#3f8600' }}>{money(receipt.amount)}</Text>
            </p>
            <p style={{ fontSize: 13, margin: '4px 0' }}>
              <Text type="secondary">От кого:</Text> {receipt.payer_name || receipt.master_name || '—'}
            </p>
            <p style={{ fontSize: 13, margin: '4px 0' }}>
              <Text type="secondary">Основание:</Text> {receipt.basis}
            </p>
            <p style={{ fontSize: 13, margin: '4px 0' }}>
              <Text type="secondary">Принял:</Text> {receipt.received_by_name || '—'}
            </p>
            <Popconfirm title="Открыть форму для печати?" onConfirm={() => printReceipt(receipt.id)}>
              <Text type="secondary" style={{ fontSize: 12 }}>
                Нажмите «Печать ПКО» — откроется форма КО-1 для принтера.
              </Text>
            </Popconfirm>
          </div>
        )}
      </Modal>
    </div>
  );
};

export default CashRegisterPage;
