import React, { useState, useEffect } from 'react';
import { Form, Input, Button, Select, Typography, Card, message, Checkbox, Row, Col, Modal, Table, Tag, Space, Alert } from 'antd';
import { useNavigate } from 'react-router-dom';
import api from '../../services/api';
import InnSuggest from '../../components/InnSuggest';
import type { ClientFormValues } from '../../types';

const { Title, Text } = Typography;

const ClientsCreatePage: React.FC = () => {
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);
  const [regions, setRegions] = useState([]);
  const [form] = Form.useForm();
  // Проверка дублей
  const [dupModal, setDupModal] = useState(false);
  const [duplicates, setDuplicates] = useState<any[]>([]);
  const [pendingValues, setPendingValues] = useState<any>(null);
  const [updatingId, setUpdatingId] = useState<number | null>(null);

  useEffect(() => {
    fetchRegions();
  }, []);

  const fetchRegions = async () => {
    try {
      const response = await api.get('/regions/');
      setRegions(response.data.results || response.data);
    } catch (error) {
      console.error('Ошибка загрузки районов:', error);
    }
  };

  const handleInnFound = (company: any) => {
    // Заполняем поля юрлица
    form.setFieldsValue({
      full_name: company.name || company.short_name,
      inn: company.inn,
      kpp: company.kpp,
      ogrn: company.ogrn,
      legal_address: company.legal_address,
      director_name: company.director,
    });
    message.success(company.short_name || company.name);
  };

  const createClient = async (values: any) => {
    await api.post('/clients/', values);
    message.success('Клиент создан успешно');
    navigate('/clients');
  };

  const onFinish = async (values: ClientFormValues) => {
    setLoading(true);
    try {
      // Проверяем, нет ли клиента по этому же адресу (дом + квартира)
      const check = await api.post('/clients/check_duplicates/', {
        address: (values as any).address,
        building_id: (values as any).building_id,
        apartment: (values as any).apartment,
      });
      const found = check.data?.duplicates || [];
      if (found.length > 0) {
        setPendingValues(values);
        setDuplicates(found);
        setDupModal(true);
        return;
      }
      await createClient(values);
    } catch (error: any) {
      message.error(error?.response?.data?.error || 'Ошибка создания клиента');
    } finally {
      setLoading(false);
    }
  };

  /** Обновить существующего клиента данными из формы */
  const updateExisting = async (dupId: number) => {
    if (!pendingValues) return;
    setUpdatingId(dupId);
    try {
      await api.patch(`/clients/${dupId}/`, pendingValues);
      message.success('Данные существующего клиента обновлены');
      setDupModal(false);
      navigate(`/clients/${dupId}`);
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Не удалось обновить клиента');
    } finally {
      setUpdatingId(null);
    }
  };

  /** Создать нового клиента, несмотря на похожего */
  const createAnyway = async () => {
    if (!pendingValues) return;
    setLoading(true);
    try {
      await createClient(pendingValues);
    } catch (error: any) {
      message.error(error?.response?.data?.error || 'Ошибка создания клиента');
    } finally {
      setLoading(false);
    }
  };

  return (
    <Card>
      <Title level={3}>Создать нового клиента</Title>

      <Form
        form={form}
        layout="vertical"
        onFinish={onFinish}
        style={{ maxWidth: 600 }}
      >
        <Form.Item
          name="full_name"
          label="ФИО"
          rules={[{ required: true, message: 'Введите ФИО' }]}
        >
          <Input placeholder="Введите ФИО" />
        </Form.Item>

        <Form.Item
          name="phone"
          label="Телефон"
          rules={[{ required: true, message: 'Введите телефон' }]}
        >
          <Input placeholder="Введите телефон" />
        </Form.Item>

        <Form.Item
          name="email"
          label="Email"
        >
          <Input placeholder="Введите email" />
        </Form.Item>

        <Form.Item
          name="address"
          label="Адрес"
          rules={[{ required: true, message: 'Введите адрес' }]}
        >
          <Input placeholder="Улица, дом" />
        </Form.Item>

        <Form.Item
          name="apartment"
          label="Квартира / помещение"
          extra="Нужна для проверки дублей — по адресу и квартире ищутся совпадения"
        >
          <Input placeholder="Например, 12" />
        </Form.Item>

        {/* Блок для юридического лица */}
        <Card title="🏢 Юридическое лицо (если клиент — организация)" size="small" style={{ marginBottom: 16 }}>
          <Form.Item name="is_legal" valuePropName="checked" style={{ marginBottom: 8 }}>
            <Checkbox>Клиент является юридическим лицом</Checkbox>
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, cur) => prev.is_legal !== cur.is_legal}>
            {({ getFieldValue }) => {
              const isLegal = getFieldValue('is_legal');
              if (!isLegal) return null;
              return (
                <>
                  <Form.Item name="inn" label="ИНН" style={{ marginBottom: 8 }}>
                    <InnSuggest onFound={handleInnFound} placeholder="ИНН для автозаполнения реквизитов" />
                  </Form.Item>
                  <Row gutter={12}>
                    <Col span={12}>
                      <Form.Item name="kpp" label="КПП"><Input maxLength={9} /></Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name="ogrn" label="ОГРН"><Input maxLength={15} /></Form.Item>
                    </Col>
                  </Row>
                  <Form.Item name="legal_address" label="Юридический адрес"><Input /></Form.Item>
                  <Form.Item name="director_name" label="ФИО руководителя"><Input /></Form.Item>
                </>
              );
            }}
          </Form.Item>
        </Card>

        <Form.Item
          name="region_id"
          label="Район"
          rules={[{ required: true, message: 'Выберите район' }]}
        >
          <Select
            placeholder="Выберите район"
            options={regions.map((region: any) => ({
              value: region.id,
              label: region.name,
            }))}
          />
        </Form.Item>

        <Form.Item
          name="notes"
          label="Примечания"
        >
          <Input.TextArea rows={4} placeholder="Дополнительная информация" />
        </Form.Item>

        <Form.Item>
          <Button type="primary" htmlType="submit" loading={loading} block>
            Создать клиента
          </Button>
        </Form.Item>

        <Form.Item>
          <Button type="default" onClick={() => navigate('/clients')} block>
            Отмена
          </Button>
        </Form.Item>
      </Form>

      {/* Модалка проверки дублей */}
      <Modal
        title="⚠️ По адресу уже есть клиент"
        open={dupModal}
        onCancel={() => setDupModal(false)}
        width={860}
        footer={[
          <Button key="cancel" onClick={() => setDupModal(false)}>
            Отменить создание
          </Button>,
          <Button key="create" type="primary" danger loading={loading} onClick={createAnyway}>
            Всё равно создать нового
          </Button>,
        ]}
      >
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message="Проверьте совпадения по адресу"
          description={
            <span style={{ fontSize: 13 }}>
              В базе уже есть клиент с таким же адресом и квартирой. Поиск идёт только по адресу —
              ФИО и телефоны не учитываются, т.к. слишком часто совпадают.
              Если это тот же человек — нажмите «Обновить этого клиента»: данные из формы
              обновятся у существующей карточки, дубль не появится.
            </span>
          }
        />
        <Table
          dataSource={duplicates}
          rowKey="id"
          size="small"
          pagination={false}
          columns={[
            {
              title: 'ФИО', dataIndex: 'name', key: 'name',
              render: (v: string, r: any) => (
                <span>
                  <Text strong>{v}</Text>
                  <div style={{ fontSize: 11, color: '#8c8c8c' }}>ID {r.id}</div>
                </span>
              ),
            },
            { title: 'Телефон', dataIndex: 'phone', key: 'phone', width: 140 },
            {
              title: 'Адрес', dataIndex: 'address', key: 'address',
              render: (v: string) => <span style={{ fontSize: 12 }}>{v || '—'}</span>,
            },
            { title: 'Лицевой счёт', dataIndex: 'personal_account_number', key: 'pan', width: 130 },
            {
              title: 'Совпадение', dataIndex: 'reasons', key: 'reasons', width: 170,
              render: (v: string[]) => (v || []).map(r => <Tag color="orange" key={r}>{r}</Tag>),
            },
            {
              title: '', key: 'actions', width: 200,
              render: (_: any, r: any) => (
                <Space>
                  <Button
                    size="small"
                    type="primary"
                    loading={updatingId === r.id}
                    onClick={() => updateExisting(r.id)}
                  >
                    Обновить этого
                  </Button>
                  <Button size="small" onClick={() => navigate(`/clients/${r.id}`)}>
                    Открыть
                  </Button>
                </Space>
              ),
            },
          ]}
        />
      </Modal>
    </Card>
  );
};

export default ClientsCreatePage;
