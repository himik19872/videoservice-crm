import React, { useState, useEffect } from 'react';
import { Typography, Card, Table, Button, Space, Modal, Form, Input, message, Tag, Popconfirm, Select, Row, Col, Checkbox, Radio, Alert } from 'antd';
import { PlusOutlined, EditOutlined, DeleteOutlined, HomeOutlined, DollarOutlined, ReloadOutlined, MergeCellsOutlined } from '@ant-design/icons';
import api from '../services/api';
import { Link } from 'react-router-dom';
import type { ManagementCompany, Tariff } from '../types';

const { Title, Text } = Typography;

const CompaniesPage: React.FC = () => {
  const [companies, setCompanies] = useState<ManagementCompany[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ManagementCompany | null>(null);
  const [form] = Form.useForm();
  const [tariffs, setTariffs] = useState<Tariff[]>([]);
  const [tariffModalOpen, setTariffModalOpen] = useState(false);
  const [tariffForm] = Form.useForm();
  const [selectedCompany, setSelectedCompany] = useState<ManagementCompany | null>(null);
  // Поиск и фильтры
  const [searchText, setSearchText] = useState('');
  const [query, setQuery] = useState('');
  const [filterPayment, setFilterPayment] = useState('');
  const [onlyActive, setOnlyActive] = useState(false);
  // Объединение УК-дублей
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [mergeOpen, setMergeOpen] = useState(false);
  const [mergeKeeperId, setMergeKeeperId] = useState<number | null>(null);
  const [merging, setMerging] = useState(false);

  const fetchData = async (search?: string) => {
    setLoading(true);
    try {
      const q = search !== undefined ? search : query;
      const [cr, tr] = await Promise.all([
        api.get('/management-companies/', { params: q ? { search: q } : {} }),
        api.get('/tariffs/'),
      ]);
      setCompanies(cr.data.results || cr.data);
      setTariffs(tr.data.results || tr.data);
    } catch (e) { message.error('Ошибка загрузки'); }
    finally { setLoading(false); }
  };

  useEffect(() => { fetchData(); }, []);

  const doSearch = (value: string) => {
    const v = value.trim();
    setQuery(v);
    setSelectedRowKeys([]);
    fetchData(v);
  };

  // Фильтры по способу оплаты и статусу — на уже загруженном списке
  const visibleCompanies = companies.filter((c) => {
    if (filterPayment && (c.payment_method || 'contract') !== filterPayment) return false;
    if (onlyActive && c.is_active === false) return false;
    return true;
  });

  const openCreate = () => { setEditing(null); form.resetFields(); setModalOpen(true); };
  const openEdit = (rec: ManagementCompany) => { setEditing(rec); form.setFieldsValue(rec); setModalOpen(true); };

  const handleDelete = async (id: number) => {
    try { await api.delete(`/management-companies/${id}/`); message.success('Удалена'); fetchData(); }
    catch (e) { message.error('Ошибка удаления'); }
  };

  const handleSubmit = async (values: any) => {
    try {
      if (editing) { await api.patch(`/management-companies/${editing.id}/`, values); message.success('Обновлена'); }
      else { await api.post('/management-companies/', values); message.success('Создана'); }
      setModalOpen(false); fetchData();
    } catch (e) { message.error('Ошибка сохранения'); }
  };

  // ── Объединение УК-дублей ──
  const selectedCompanies = companies.filter((c) => selectedRowKeys.includes(c.id));

  const openMerge = () => {
    if (selectedRowKeys.length < 2) {
      message.warning('Выберите минимум две УК для объединения');
      return;
    }
    setMergeKeeperId(Number(selectedRowKeys[0]));
    setMergeOpen(true);
  };

  const handleMerge = async () => {
    if (!mergeKeeperId) {
      message.warning('Укажите, какую УК оставить');
      return;
    }
    const sourceIds = selectedRowKeys.map(Number).filter((x) => x !== mergeKeeperId);
    if (!sourceIds.length) return;
    setMerging(true);
    try {
      const res = await api.post(`/management-companies/${mergeKeeperId}/merge/`,
        { source_ids: sourceIds }, { timeout: 180000 });
      const d = res.data || {};
      message.success(
        `Объединено УК: ${(d.merged || []).length}. Перенесено: домов ${d.buildings_moved || 0}, ` +
        `клиентов ${d.clients_moved || 0}, заявок ${d.orders_moved || 0}, ` +
        `договоров ${d.contracts_moved || 0}, начислений ${d.payments_moved || 0}`,
        8
      );
      setMergeOpen(false);
      setSelectedRowKeys([]);
      fetchData();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка объединения', 6);
    } finally {
      setMerging(false);
    }
  };

  // ── Применить тариф ──
  const openTariffModal = (company: ManagementCompany) => {
    setSelectedCompany(company);
    tariffForm.resetFields();
    setTariffModalOpen(true);
  };

  const handleApplyTariff = async (values: any) => {
    if (!selectedCompany) return;
    try {
      await api.post(`/management-companies/${selectedCompany.id}/apply_tariff/`, values);
      message.success(`Тариф применён к ${selectedCompany.name}`);
      setTariffModalOpen(false);
    } catch (e) { message.error('Ошибка применения тарифа'); }
  };

  // ── Expandable: дома УК ──
  const expandedRowRender = (record: ManagementCompany) => {
    const BuildingsTable: React.FC = () => {
      const [buildings, setBuildings] = useState<any[]>([]);
      const [bLoading, setBLoading] = useState(false);

      useEffect(() => {
        setBLoading(true);
        api.get(`/management-companies/${record.id}/buildings/`)
          .then(r => setBuildings(r.data || []))
          .catch(() => {})
          .finally(() => setBLoading(false));
      }, [record.id]);

      if (bLoading) return <Text type="secondary">Загрузка...</Text>;
      if (!buildings.length) return <Text type="secondary">Нет домов</Text>;

      return (
        <Table
          dataSource={buildings}
          rowKey="id"
          size="small"
          pagination={false}
          columns={[
            { title: 'Адрес', key: 'address', render: (_: any, b: any) =>
              `г. ${b.city}, ${b.street_name}, д. ${b.house_number}${b.building_number ? ' корп. ' + b.building_number : ''}`
            },
            { title: 'Квартир', dataIndex: 'clients_count', key: 'cl', align: 'right' as const, width: 80,
              render: (v: number) => <Tag color="blue">{v}</Tag> },
          ]}
        />
      );
    };
    return <BuildingsTable />;
  };

  const paymentColors: Record<string, string> = { contract: 'green', erc: 'orange', mixed: 'purple' };

  const columns = [
    { title: 'Название', dataIndex: 'name', key: 'name', width: 220, ellipsis: true,
      render: (n: string, rec: ManagementCompany) => (
        <span>
          <Link to={`/management-companies/${rec.id}`}>{n}</Link>
          {rec.short_name && rec.short_name !== n ? (
            <div style={{ fontSize: 11, color: '#8c8c8c' }}>{rec.short_name}</div>
          ) : null}
          {rec.is_active === false && <Tag color="red" style={{ marginLeft: 6 }}>снята с обслуживания</Tag>}
        </span>
      ) },
    { title: 'Оплата', dataIndex: 'payment_method_display', key: 'pm', width: 140,
      render: (v: string, rec: ManagementCompany) => v ? <Tag color={paymentColors[rec.payment_method || ''] || 'default'}>{v}</Tag> : <Tag>По договору</Tag>
    },
    { title: 'ИНН', dataIndex: 'inn', key: 'inn', width: 120 },
    { title: 'Телефон', dataIndex: 'phone', key: 'phone', width: 130 },
    { title: 'Клиентов', dataIndex: 'clients_count', key: 'count', width: 85, align: 'right' as const,
      render: (v: number) => <Tag color="blue">{v}</Tag> },
    {
      title: '', key: 'actions', width: 140,
      render: (_: any, rec: ManagementCompany) => (
        <Space size="small">
          <Button size="small" title="Применить тариф" icon={<DollarOutlined />} onClick={() => openTariffModal(rec)} />
          <Button size="small" icon={<EditOutlined />} onClick={() => openEdit(rec)} />
          <Popconfirm title="Удалить?" onConfirm={() => handleDelete(rec.id)}>
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 16 }}>
        <Title level={3} style={{ margin: 0 }}>🏢 Управляющие компании / ТСЖ</Title>
        <Space>
          {selectedRowKeys.length >= 2 && (
            <Button icon={<MergeCellsOutlined />} onClick={openMerge}>
              Объединить выбранные ({selectedRowKeys.length})
            </Button>
          )}
          <Link to="/management-companies/create">
            <Button type="primary" icon={<PlusOutlined />}>Создать с домами</Button>
          </Link>
          <Button icon={<PlusOutlined />} onClick={openCreate}>Быстрое добавление</Button>
        </Space>
      </Space>

      <Card size="small" style={{ marginBottom: 12 }}>
        <Row gutter={[12, 12]} align="middle">
          <Col xs={24} md={10}>
            <Input.Search
              placeholder="Поиск: название, ИНН, телефон, адрес дома..."
              value={searchText}
              onChange={(e) => {
                setSearchText(e.target.value);
                if (!e.target.value) doSearch('');
              }}
              onSearch={(v) => doSearch(v)}
              allowClear
              enterButton
              loading={loading}
            />
          </Col>
          <Col xs={12} md={5}>
            <Select
              style={{ width: '100%' }}
              allowClear
              placeholder="Способ оплаты"
              value={filterPayment || undefined}
              onChange={(v) => setFilterPayment(v || '')}
              options={[
                { value: 'contract', label: 'По договору с УК/ТСЖ' },
                { value: 'erc', label: 'Через ЕРЦ' },
                { value: 'mixed', label: 'Смешанная' },
              ]}
            />
          </Col>
          <Col xs={12} md={4}>
            <Checkbox checked={onlyActive} onChange={(e) => setOnlyActive(e.target.checked)}>
              Только действующие
            </Checkbox>
          </Col>
          <Col xs={24} md={5}>
            <Space>
              <Text type="secondary">Найдено: {visibleCompanies.length} из {companies.length}</Text>
              <Button icon={<ReloadOutlined />} onClick={() => doSearch(query)} loading={loading} />
            </Space>
          </Col>
        </Row>
      </Card>

      <Card>
        <Table
          columns={columns}
          dataSource={visibleCompanies}
          rowKey="id"
          loading={loading}
          pagination={{ pageSize: 20, showSizeChanger: true }}
          size="small"
          rowSelection={{
            selectedRowKeys,
            onChange: (keys) => setSelectedRowKeys(keys),
          }}
          locale={{ emptyText: query ? 'Ничего не найдено по запросу' : 'Список пуст' }}
          expandable={{
            expandedRowRender,
            rowExpandable: (rec) => (rec.clients_count || 0) > 0,
          }}
        />
      </Card>

      {/* Модалка объединения УК-дублей */}
      <Modal
        title="Объединить УК / ТСЖ"
        open={mergeOpen}
        onCancel={() => setMergeOpen(false)}
        onOk={handleMerge}
        okText={mergeKeeperId ? `Объединить (${selectedRowKeys.length})` : 'Объединить'}
        okButtonProps={{ loading: merging, icon: <MergeCellsOutlined /> }}
        width={620}
      >
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message="Дубли будут удалены"
          description="Дома, жители, заявки, сметы, договоры обслуживания, начисления и контакты выбранных УК будут перенесены на основную УК. Действие необратимо."
        />
        <Text strong style={{ display: 'block', marginBottom: 8 }}>
          Оставить основной (все данные перейдут в неё):
        </Text>
        <Radio.Group
          value={mergeKeeperId}
          onChange={(e) => setMergeKeeperId(e.target.value)}
          style={{ width: '100%' }}
        >
          <Space direction="vertical" style={{ width: '100%' }}>
            {selectedCompanies.map((c) => (
              <Radio key={c.id} value={c.id} style={{ width: '100%' }}>
                <Text strong>{c.name}</Text>
                {c.short_name ? <Text type="secondary"> ({c.short_name})</Text> : null}
                {c.inn ? <Text type="secondary"> · ИНН {c.inn}</Text> : null}
                <Tag color="blue" style={{ marginLeft: 6 }}>клиентов: {(c as any).clients_count ?? 0}</Tag>
              </Radio>
            ))}
          </Space>
        </Radio.Group>
        <div style={{ marginTop: 12, fontSize: 12, color: '#8c8c8c' }}>
          Остальные выбранные УК ({Math.max(0, selectedRowKeys.length - 1)}) будут удалены,
          всё их содержимое перейдёт на основную.
        </div>
      </Modal>

      {/* Модалка создания/редактирования */}
      <Modal title={editing ? 'Редактировать УК' : 'Новая УК'} open={modalOpen}
        onCancel={() => setModalOpen(false)} footer={null} width={500}
      >
        <Form form={form} layout="vertical" onFinish={handleSubmit}>
          <Form.Item name="name" label="Полное название" rules={[{ required: true }]}><Input /></Form.Item>
          <Form.Item name="short_name" label="Короткое название"><Input /></Form.Item>
          <Form.Item name="inn" label="ИНН"><Input maxLength={12} /></Form.Item>
          <Form.Item name="phone" label="Телефон"><Input /></Form.Item>
          <Form.Item name="email" label="Email"><Input /></Form.Item>
          <Form.Item name="payment_method" label="Способ оплаты за домофон">
            <Select allowClear placeholder="По договору" options={[
              { label: 'По договору с УК/ТСЖ', value: 'contract' },
              { label: 'Через ЕРЦ (прямые платежи жителей)', value: 'erc' },
              { label: 'Смешанная', value: 'mixed' },
            ]} />
          </Form.Item>
          <Form.Item name="notes" label="Примечания"><Input.TextArea rows={2} /></Form.Item>
          <Button type="primary" htmlType="submit">{editing ? 'Сохранить' : 'Создать'}</Button>
        </Form>
      </Modal>

      {/* Модалка применения тарифа */}
      <Modal title={`Применить тариф: ${selectedCompany?.name}`} open={tariffModalOpen}
        onCancel={() => setTariffModalOpen(false)} footer={null} width={400}
      >
        <Form form={tariffForm} layout="vertical" onFinish={handleApplyTariff}>
          <Form.Item name="tariff_id" label="Тариф" rules={[{ required: true, message: 'Выберите тариф' }]}>
            <Select
              placeholder="Выберите тариф"
              options={tariffs.map(t => ({ label: `${t.name} — ${t.amount} ₽/мес`, value: t.id }))}
            />
          </Form.Item>
          <Button type="primary" htmlType="submit" icon={<DollarOutlined />}>Применить ко всем квартирам</Button>
        </Form>
      </Modal>
    </div>
  );
};

export default CompaniesPage;
