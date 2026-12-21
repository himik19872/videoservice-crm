import React, { useCallback, useEffect, useState } from 'react';
import {
  Card, Table, Tabs, Tag, Button, Space, Typography, Row, Col, Statistic,
  Modal, Input, message, Alert, Empty, Spin, Popconfirm, DatePicker, Select,
} from 'antd';
import {
  ReloadOutlined, PrinterOutlined, CheckCircleOutlined, DollarOutlined,
  CreditCardOutlined, BankOutlined, TeamOutlined, SendOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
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

  // Сдача кассы генеральному директору (РКО)
  const [box, setBox] = useState<any>(null);
  const [boxLoading, setBoxLoading] = useState(false);
  const [handoverModal, setHandoverModal] = useState(false);
  const [handoverIds, setHandoverIds] = useState<number[]>([]);
  const [handoverRecipient, setHandoverRecipient] = useState<number | null>(null);
  const [handoverNotes, setHandoverNotes] = useState('');
  const [handoverBusy, setHandoverBusy] = useState(false);
  const [handoverResult, setHandoverResult] = useState<any>(null);

  // Отчёт по платежам на карту
  const [reportRange, setReportRange] = useState<any>([dayjs().startOf('month'), dayjs()]);
  const [cardReport, setCardReport] = useState<any>(null);
  const [reportLoading, setReportLoading] = useState(false);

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
    if (tab === 'box') loadBox();
    if (tab === 'card_report') loadCardReport();
  }, [tab]);

  const loadBox = useCallback(async () => {
    setBoxLoading(true);
    try {
      const res = await api.get('/cash/box/');
      setBox(res.data);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось загрузить кассу');
    } finally {
      setBoxLoading(false);
    }
  }, []);

  const loadCardReport = useCallback(async (range?: any) => {
    const r = range !== undefined ? range : reportRange;
    setReportLoading(true);
    try {
      const params: any = {};
      if (r && r[0] && r[1]) {
        params.date_from = r[0].format('YYYY-MM-DD');
        params.date_to = r[1].format('YYYY-MM-DD');
      }
      const res = await api.get('/cash/card_report/', { params });
      setCardReport(res.data);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось сформировать отчёт');
    } finally {
      setReportLoading(false);
    }
  }, [reportRange]);

  /** Открыть печатную форму с токеном.
   *  Окно открываем СРАЗУ (синхронно в обработчике клика), а содержимое
   *  дописываем после загрузки — иначе браузер блокирует попап и окно пустое. */
  const openPrint = async (url: string, errMsg: string) => {
    const w = window.open('', '_blank');
    if (!w) {
      message.error('Браузер заблокировал окно печати — разрешите всплывающие окна для сайта');
      return;
    }
    try {
      w.document.write(
        '<html><head><meta charset="utf-8"><title>Печать…</title></head>' +
        '<body style="font-family:Arial,sans-serif;padding:24px;color:#555">Формируем документ…</body></html>'
      );
      w.document.close();
    } catch { /* окно могло ещё не создаться */ }
    try {
      const token = localStorage.getItem('token');
      const response = await fetch(url, { headers: { Authorization: `Token ${token}` } });
      const html = await response.text();
      if (!response.ok) {
        try {
          w.document.body.innerHTML =
            `<p style="font-family:Arial,sans-serif;padding:24px;color:#cf1322">${errMsg}</p>`;
        } catch { /* ignore */ }
        message.error(errMsg);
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

  const printHandover = (id: number) => openPrint(`/api/cash/handovers/${id}/print/`, 'Не удалось сформировать РКО');

  const printCardReport = () => {
    const params = new URLSearchParams();
    if (reportRange && reportRange[0] && reportRange[1]) {
      params.set('date_from', reportRange[0].format('YYYY-MM-DD'));
      params.set('date_to', reportRange[1].format('YYYY-MM-DD'));
    }
    openPrint(`/api/cash/card_report/print/?${params.toString()}`, 'Не удалось сформировать отчёт');
  };

  const openHandoverModal = () => {
    const ids = (box?.receipts_in_box || []).map((r: any) => r.id);
    setHandoverIds(ids);
    setHandoverRecipient(box?.recipients?.[0]?.id ?? null);
    setHandoverNotes('');
    setHandoverModal(true);
  };

  const handoverReceipts = (box?.receipts_in_box || []).filter((r: any) => handoverIds.includes(r.id));
  const handoverSum = handoverReceipts.reduce((s: number, r: any) => s + Number(r.amount || 0), 0);

  const submitHandover = async () => {
    if (!handoverRecipient) {
      message.warning('Выберите получателя');
      return;
    }
    if (!handoverIds.length) {
      message.warning('Выберите ордера для сдачи');
      return;
    }
    setHandoverBusy(true);
    try {
      const res = await api.post('/cash/handover/', {
        received_by_id: handoverRecipient,
        receipt_ids: handoverIds,
        notes: handoverNotes,
      });
      message.success(`Сдано ${money(res.data.amount)} · ${res.data.handover.number}`);
      setHandoverModal(false);
      setHandoverResult(res.data.handover);
      await loadBox();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось оформить сдачу кассы');
    } finally {
      setHandoverBusy(false);
    }
  };

  /** Печать приходного кассового ордера */
  const printReceipt = (id: number) =>
    openPrint(`/api/cash/receipts/${id}/print/`, 'Не удалось сформировать печатную форму ПКО');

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

  const reportColumns: any[] = [
    { title: 'Дата', dataIndex: 'confirmed_at_display', key: 'd', width: 150, render: (v: string, r: any) => v || r.paid_at_display },
    {
      title: 'Заявка', dataIndex: 'order_number', key: 'o', width: 160,
      render: (v: string, r: any) => (
        <span>
          <Text strong>{v}</Text>
          {r.client_name && <div style={{ fontSize: 12, color: '#8c8c8c' }}>{r.client_name}</div>}
        </span>
      ),
    },
    { title: 'Мастер', dataIndex: 'master_name', key: 'm', width: 170, render: (v: string) => v || '—' },
    {
      title: 'Способ', dataIndex: 'method_display', key: 'method', width: 120,
      render: (v: string, r: any) => (
        <Tag color={r.method === 'card' ? 'blue' : 'purple'}>{methodIcons[r.method] || '💳'} {v}</Tag>
      ),
    },
    {
      title: 'Сумма', dataIndex: 'amount', key: 'a', width: 120,
      render: (v: number) => <Text strong>{money(v)}</Text>,
    },
    { title: 'ПКО', dataIndex: 'receipt_number', key: 'r', width: 160, render: (v: string) => v || '—' },
    { title: 'Подтвердил', dataIndex: 'confirmed_by_name', key: 'c', width: 160, render: (v: string) => v || '—' },
  ];

  const boxReceiptColumns: any[] = [
    { title: 'ПКО', dataIndex: 'number', key: 'number', width: 170, render: (v: string) => <Text strong>{v}</Text> },
    { title: 'Дата', dataIndex: 'created_at_display', key: 'date', width: 150 },
    { title: 'От кого', dataIndex: 'payer_name', key: 'payer', render: (v: string, r: Receipt) => v || r.master_name || '—' },
    { title: 'Основание', dataIndex: 'basis', key: 'basis', ellipsis: true },
    { title: 'Сумма', dataIndex: 'amount', key: 'amount', width: 130, render: (v: number) => <Text strong>{money(v)}</Text> },
  ];

  const handoverColumns: any[] = [
    { title: 'РКО', dataIndex: 'number', key: 'number', width: 170, render: (v: string) => <Text strong>{v}</Text> },
    { title: 'Дата', dataIndex: 'created_at_display', key: 'date', width: 150 },
    { title: 'Сумма', dataIndex: 'amount', key: 'amount', width: 140, render: (v: number) => <Text strong style={{ color: '#cf1322' }}>{money(v)}</Text> },
    { title: 'Получено', dataIndex: 'recipient_name', key: 'rec', width: 200 },
    { title: 'Сдал', dataIndex: 'handed_by_name', key: 'hand', width: 170 },
    { title: 'Ордеров', dataIndex: 'receipts_count', key: 'cnt', width: 90 },
    {
      title: '', key: 'act', width: 120,
      render: (_: any, r: any) => (
        <Button icon={<PrinterOutlined />} onClick={() => printHandover(r.id)}>Печать</Button>
      ),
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
            <Button icon={<ReloadOutlined />} onClick={() => { loadQueue(); loadReceipts(); loadPayments(); if (tab === 'box') loadBox(); if (tab === 'card_report') loadCardReport(); }} loading={loading}>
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
              key: 'box',
              label: (
                <span>
                  <BankOutlined /> Сдача кассы
                  {(box?.balance || 0) > 0 && (
                    <Tag color="gold" style={{ marginLeft: 6 }}>{money(box.balance)}</Tag>
                  )}
                </span>
              ),
              children: boxLoading ? <Spin /> : (
                <div>
                  <Row gutter={16} style={{ marginBottom: 16 }}>
                    <Col xs={24} sm={8}>
                      <Statistic
                        title="Остаток наличных в кассе"
                        value={box?.balance || 0}
                        precision={2}
                        suffix="₽"
                        valueStyle={{ color: (box?.balance || 0) > 0 ? '#cf1322' : '#3f8600' }}
                      />
                    </Col>
                    <Col xs={24} sm={8}>
                      <Statistic title="Принято от мастеров (всего)" value={box?.incoming_total || 0} precision={2} suffix="₽" />
                    </Col>
                    <Col xs={24} sm={8}>
                      <Statistic title="Сдано директору (всего)" value={box?.handed_total || 0} precision={2} suffix="₽" />
                    </Col>
                  </Row>

                  <Space style={{ marginBottom: 12 }} wrap>
                    <Button
                      type="primary"
                      icon={<SendOutlined />}
                      disabled={!canManage || !(box?.receipts_in_box_count > 0)}
                      onClick={openHandoverModal}
                    >
                      Сдать кассу генеральному директору {box?.balance ? `(${money(box.balance)})` : ''}
                    </Button>
                    <Button icon={<ReloadOutlined />} onClick={loadBox}>Обновить</Button>
                  </Space>

                  {!canManage && (
                    <Alert
                      type="info"
                      showIcon
                      style={{ marginBottom: 12 }}
                      message="Сдать кассу может сотрудник с правом «Финансы: управление»"
                    />
                  )}

                  <Card size="small" title={`Ордера в кассе — ещё не сданы (${box?.receipts_in_box_count || 0})`} style={{ marginBottom: 16 }}>
                    {(box?.receipts_in_box || []).length === 0
                      ? <Empty description="В кассе нет наличных" />
                      : <Table dataSource={box.receipts_in_box} rowKey="id" size="small" pagination={false} columns={boxReceiptColumns} />}
                  </Card>

                  <Card size="small" title="История сдачи кассы (РКО)">
                    {(box?.handovers || []).length === 0
                      ? <Empty description="Сдач кассы ещё не было" />
                      : <Table dataSource={box.handovers} rowKey="id" size="small" pagination={{ pageSize: 10 }} columns={handoverColumns} />}
                  </Card>
                </div>
              ),
            },
            {
              key: 'card_report',
              label: <span><CreditCardOutlined /> Отчёт по карте</span>,
              children: (
                <div>
                  <Space wrap style={{ marginBottom: 12 }}>
                    <DatePicker.RangePicker
                      value={reportRange}
                      onChange={(v) => setReportRange(v)}
                      format="DD.MM.YYYY"
                      allowClear={false}
                    />
                    <Button type="primary" onClick={() => loadCardReport()} loading={reportLoading}>
                      Сформировать
                    </Button>
                    <Button icon={<PrinterOutlined />} onClick={printCardReport}>
                      Печать отчёта
                    </Button>
                  </Space>

                  {cardReport && (
                    <>
                      <Row gutter={16} style={{ marginBottom: 12 }}>
                        <Col xs={24} sm={8}>
                          <Statistic title="Подтверждено за период" value={cardReport.total} precision={2} suffix="₽" valueStyle={{ color: '#1677ff' }} />
                        </Col>
                        <Col xs={24} sm={8}>
                          <Statistic title="Платежей" value={cardReport.count} />
                        </Col>
                        <Col xs={24} sm={8}>
                          <Statistic
                            title="Ждут подтверждения кассы"
                            value={cardReport.pending_total}
                            precision={2}
                            suffix="₽"
                            valueStyle={{ color: cardReport.pending_count > 0 ? '#fa8c16' : undefined }}
                          />
                        </Col>
                      </Row>

                      {cardReport.by_method && Object.keys(cardReport.by_method).length > 0 && (
                        <div style={{ marginBottom: 12 }}>
                          {Object.entries(cardReport.by_method).map(([m, sum]) => (
                            <Tag key={m} color={m === 'card' ? 'blue' : 'purple'} style={{ marginBottom: 4 }}>
                              {methodIcons[m] || '💳'} {m === 'card' ? 'Карта' : m === 'transfer' ? 'Перевод' : m === 'online' ? 'Онлайн' : m}: {money(sum as number)}
                            </Tag>
                          ))}
                        </div>
                      )}

                      <Card size="small" title={`Платежи на карту (подтверждены кассой): ${cardReport.count}`} style={{ marginBottom: 16 }}>
                        {cardReport.count === 0
                          ? <Empty description="За период нет подтверждённых платежей на карту" />
                          : <Table dataSource={cardReport.items} rowKey="id" size="middle" pagination={{ pageSize: 20 }} columns={reportColumns} />}
                      </Card>

                      {cardReport.pending_count > 0 && (
                        <Card size="small" title={`Ещё не подтверждены: ${cardReport.pending_count}`}>
                          <Table dataSource={cardReport.pending} rowKey="id" size="small" pagination={{ pageSize: 10 }} columns={reportColumns} />
                        </Card>
                      )}
                    </>
                  )}
                </div>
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

      {/* Сдача кассы генеральному директору */}
      <Modal
        title="Сдача кассы генеральному директору"
        open={handoverModal}
        onCancel={() => setHandoverModal(false)}
        onOk={submitHandover}
        okText={`Сдать ${money(handoverSum)} и оформить РКО`}
        cancelText="Отмена"
        okButtonProps={{ disabled: !handoverIds.length || !handoverRecipient }}
        confirmLoading={handoverBusy}
        width={760}
      >
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={`Наличных в кассе: ${money(box?.balance || 0)}`}
          description="Отметьте ордера, которые передаёте, и выберите получателя. После подтверждения будет сформирован расходный кассовый ордер (РКО)."
        />

        <div style={{ marginBottom: 12 }}>
          <Text type="secondary">Кому сдаём (получатель)</Text>
          <Select
            style={{ width: '100%', marginTop: 4 }}
            value={handoverRecipient}
            onChange={setHandoverRecipient}
            placeholder="Выберите получателя"
            options={(box?.recipients || []).map((r: any) => ({
              value: r.id,
              label: `${r.name} — ${r.role_display}`,
            }))}
          />
          {(box?.recipients || []).length === 0 && (
            <Text type="danger" style={{ fontSize: 12 }}>
              Не найден пользователь с ролью «Генеральный директор»
            </Text>
          )}
        </div>

        <Table
          dataSource={box?.receipts_in_box || []}
          rowKey="id"
          size="small"
          pagination={false}
          rowSelection={{
            selectedRowKeys: handoverIds,
            onChange: (keys) => setHandoverIds(keys as number[]),
          }}
          columns={[
            { title: 'ПКО', dataIndex: 'number', key: 'n', width: 160 },
            { title: 'Дата', dataIndex: 'created_at_display', key: 'd', width: 140 },
            { title: 'От кого', dataIndex: 'payer_name', key: 'p', render: (v: string, r: Receipt) => v || r.master_name || '—' },
            {
              title: 'Сумма', dataIndex: 'amount', key: 'a', width: 120,
              render: (v: number) => <Text strong>{money(v)}</Text>,
            },
          ]}
          summary={() => (
            <Table.Summary.Row>
              <Table.Summary.Cell index={0} colSpan={3}><Text strong>Выбрано к сдаче</Text></Table.Summary.Cell>
              <Table.Summary.Cell index={3}>
                <Text strong style={{ color: '#cf1322' }}>{money(handoverSum)}</Text>
              </Table.Summary.Cell>
            </Table.Summary.Row>
          )}
        />

        <div style={{ marginTop: 12 }}>
          <Text type="secondary">Примечание (необязательно)</Text>
          <TextArea
            rows={2}
            value={handoverNotes}
            onChange={e => setHandoverNotes(e.target.value)}
            placeholder="Например: сдача кассы за неделю"
          />
        </div>
      </Modal>

      {/* Сформированный РКО */}
      <Modal
        title="✅ Расходный кассовый ордер сформирован"
        open={!!handoverResult}
        onCancel={() => setHandoverResult(null)}
        footer={[
          <Button key="close" onClick={() => setHandoverResult(null)}>Закрыть</Button>,
          <Button
            key="print"
            type="primary"
            icon={<PrinterOutlined />}
            onClick={() => handoverResult && printHandover(handoverResult.id)}
          >
            Печать РКО
          </Button>,
        ]}
        width={520}
      >
        {handoverResult && (
          <div>
            <p style={{ fontSize: 16, marginBottom: 6 }}>
              <Text strong>РКО {handoverResult.number}</Text>
            </p>
            <p style={{ fontSize: 15, margin: '4px 0' }}>
              Сумма: <Text strong style={{ fontSize: 18, color: '#cf1322' }}>{money(handoverResult.amount)}</Text>
            </p>
            <p style={{ fontSize: 13, margin: '4px 0' }}>
              <Text type="secondary">Получатель:</Text> {handoverResult.recipient_name || '—'}
            </p>
            <p style={{ fontSize: 13, margin: '4px 0' }}>
              <Text type="secondary">Сдал:</Text> {handoverResult.handed_by_name || '—'}
            </p>
            <p style={{ fontSize: 13, margin: '4px 0' }}>
              <Text type="secondary">Ордеров:</Text> {handoverResult.receipts_count}
            </p>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Нажмите «Печать РКО» — откроется форма для принтера.
            </Text>
          </div>
        )}
      </Modal>
    </div>
  );
};

export default CashRegisterPage;
