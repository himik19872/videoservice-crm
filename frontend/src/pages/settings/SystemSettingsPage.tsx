import React, { useState, useEffect } from 'react';
import {
  Card, Form, Input, Button, Switch, Typography, message, Spin, Tabs, Tag, InputNumber,
  Divider, Row, Col, Alert, Space, Checkbox,
} from 'antd';
import { useNavigate } from 'react-router-dom';
import {
  SettingOutlined, GlobalOutlined, ApiOutlined, SafetyOutlined,
  EnvironmentOutlined, MessageOutlined, AimOutlined, CloudDownloadOutlined,
  ExportOutlined, ImportOutlined, SyncOutlined, PhoneOutlined, ClockCircleOutlined,
} from '@ant-design/icons';
import api from '../../services/api';

const { Title, Text } = Typography;
const { TabPane } = Tabs;

const SettingsPage: React.FC = () => {
  const navigate = useNavigate();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [bxLoading, setBxLoading] = useState('');
  const [bxResult, setBxResult] = useState<any>(null);
  const [settings, setSettings] = useState<any>({});
  const [recalcSla, setRecalcSla] = useState(false);
  const [form] = Form.useForm();

  useEffect(() => {
    fetchSettings();
  }, []);

  const fetchSettings = async () => {
    try {
      const res = await api.get('/system-settings/');
      setSettings(res.data);
      form.setFieldsValue(res.data);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  const onFinish = async (values: any) => {
    setSaving(true);
    try {
      await api.put(`/system-settings/${settings.id || 1}/`, values);
      if (recalcSla) {
        const r = await api.post('/system-settings/recalc_sla/');
        message.success(`Настройки сохранены. Сроки пересчитаны у ${r.data?.updated ?? 0} активных заявок`);
        setRecalcSla(false);
      } else {
        message.success('Настройки сохранены');
      }
      fetchSettings();
    } catch (e: any) {
      message.error(e?.response?.data?.error || 'Ошибка сохранения');
    } finally {
      setSaving(false);
    }
  };

  // Битрикс24/Ростелеком: экспорт/импорт/синхронизация
  const bxAction = async (url: string, label: string, method: 'get' | 'post' = 'post') => {
    setBxLoading(label);
    setBxResult(null);
    try {
      const res = method === 'get' ? await api.get(url) : await api.post(url);
      setBxResult(res.data);
      message.success(`${label}: выполнено`);
    } catch (err: any) {
      setBxResult(err.response?.data || { error: 'Ошибка' });
      message.error(`${label}: ошибка`);
    } finally {
      setBxLoading('');
    }
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <Card>
      <Alert
        type="info"
        showIcon
        icon={<CloudDownloadOutlined />}
        message={
          <Space>
            <span>Обновление системы и управление версиями</span>
            <Button type="link" size="small" onClick={() => navigate('/settings/update')} style={{ padding: 0 }}>
              Открыть обновления →
            </Button>
          </Space>
        }
        style={{ marginBottom: 16 }}
      />
      <Title level={3}><SettingOutlined /> Настройки системы</Title>

      <Form form={form} layout="vertical" onFinish={onFinish} style={{ maxWidth: 700 }}>

        <Tabs defaultActiveKey="network">
          <TabPane tab={<span><GlobalOutlined /> Сеть</span>} key="network">
            <Row gutter={16}>
              <Col span={12}>
                <Form.Item name="external_ip" label="Внешний IP">
                  <Input placeholder="83.243.73.86" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="internal_ip" label="Внутренний IP">
                  <Input placeholder="192.168.1.38" />
                </Form.Item>
              </Col>
            </Row>
            <Row gutter={16}>
              <Col span={12}>
                <Form.Item name="external_port" label="Внешний порт">
                  <InputNumber min={1} max={65535} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="internal_port" label="Внутренний порт">
                  <InputNumber min={1} max={65535} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item name="dns_name" label="DNS-имя">
              <Input placeholder="crm.mydomain.ru" />
            </Form.Item>
            <Form.Item name="api_base_url" label="API base URL">
              <Input placeholder="/api" />
            </Form.Item>
          </TabPane>

          <TabPane tab={<span><ApiOutlined /> Внешние API</span>} key="api">
            <Divider>DaData (подсказки адресов)</Divider>
            <Form.Item name="dadata_token" label="DaData API токен">
              <Input.Password placeholder="Token xxx..." />
            </Form.Item>
            <Form.Item name="dadata_secret" label="DaData секретный ключ">
              <Input.Password placeholder="Secret xxx..." />
            </Form.Item>

            <Divider>Мессенджеры и GPS</Divider>
            <Alert
              type="info"
              showIcon
              message="Эти интеграции настраиваются в отдельных разделах"
              description={
                <Space direction="vertical" size={4}>
                  <Button type="link" size="small" onClick={() => navigate('/settings/telegram')} style={{ padding: 0 }}>
                    ✈️ Telegram-бот — открыть настройки →
                  </Button>
                  <Button type="link" size="small" onClick={() => navigate('/settings/traccar')} style={{ padding: 0 }}>
                    📡 Traccar GPS — открыть настройки →
                  </Button>
                </Space>
              }
            />
          </TabPane>

          <TabPane tab={<span><SafetyOutlined /> Медиа</span>} key="media">
            <Form.Item name="media_max_size_mb" label="Макс. размер файла (МБ)">
              <InputNumber min={1} max={500} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="media_allowed_types" label="Разрешённые типы">
              <Input placeholder="jpg,jpeg,png,mp4,mov,avi" />
            </Form.Item>
            <Form.Item name="media_retention_days" label="Хранить дней">
              <InputNumber min={1} max={365} style={{ width: '100%' }} />
            </Form.Item>
          </TabPane>

          <TabPane tab={<span><SyncOutlined /> Битрикс24</span>} key="bitrix24">
            <Divider>Настройки подключения</Divider>
            <Form.Item name="bitrix24_webhook" label="Webhook URL" help="Входящий вебхук: https://yourdomain.bitrix24.ru/rest/1/xxxx.../">
              <Input.Password placeholder="https://yourdomain.bitrix24.ru/rest/1/abc123.../" />
            </Form.Item>
            <Form.Item name="bitrix24_active" label="Интеграция активна" valuePropName="checked">
              <Switch />
            </Form.Item>

            <Divider>Экспорт / Импорт</Divider>
            <Alert
              type="info" showIcon
              message="Инструкция"
              description={
                <div style={{ fontSize: 13 }}>
                  <p><strong>1.</strong> В Битрикс24: Разработчикам → Другой → Входящий вебхук.</p>
                  <p><strong>2.</strong> Выдайте права: <code>crm</code> (контакты, товары).</p>
                  <p><strong>3.</strong> Скопируйте URL вебхука и вставьте в поле «Webhook URL» выше, нажмите «Сохранить все настройки».</p>
                  <p><strong>4.</strong> Используйте кнопки ниже для синхронизации.</p>
                  <p><strong>Экспорт в Битрикс</strong> — передаёт клиентов/товары из CRM в Битрикс24.</p>
                  <p><strong>Импорт из Битрикс</strong> — загружает контакты/товары из Битрикс24 в CRM.</p>
                </div>
              }
              style={{ marginBottom: 16 }}
            />

            <Row gutter={[16, 16]}>
              <Col span={12}>
                <Card size="small" title="👥 Клиенты">
                  <Space direction="vertical" style={{ width: '100%' }}>
                    <Button icon={<ExportOutlined />} block loading={bxLoading === 'Экспорт клиентов'}
                      onClick={() => bxAction('/bitrix24/clients/to-bitrix/', 'Экспорт клиентов')}>
                      Экспорт в Битрикс24
                    </Button>
                    <Button icon={<ImportOutlined />} block loading={bxLoading === 'Импорт клиентов'}
                      onClick={() => bxAction('/bitrix24/clients/from-bitrix/', 'Импорт клиентов')}>
                      Импорт из Битрикс24
                    </Button>
                  </Space>
                </Card>
              </Col>
              <Col span={12}>
                <Card size="small" title="📦 Товары">
                  <Space direction="vertical" style={{ width: '100%' }}>
                    <Button icon={<ExportOutlined />} block loading={bxLoading === 'Экспорт товаров'}
                      onClick={() => bxAction('/bitrix24/products/to-bitrix/', 'Экспорт товаров')}>
                      Экспорт в Битрикс24
                    </Button>
                    <Button icon={<ImportOutlined />} block loading={bxLoading === 'Импорт товаров'}
                      onClick={() => bxAction('/bitrix24/products/from-bitrix/', 'Импорт товаров')}>
                      Импорт из Битрикс24
                    </Button>
                  </Space>
                </Card>
              </Col>
            </Row>

            {bxResult && (
              <Card size="small" title="Результат" style={{ marginTop: 16 }}>
                <pre style={{ fontSize: 12, maxHeight: 200, overflow: 'auto' }}>
                  {JSON.stringify(bxResult, null, 2)}
                </pre>
              </Card>
            )}
          </TabPane>

          <TabPane tab={<span><PhoneOutlined /> Ростелеком АТС</span>} key="rostelecom">
            <Divider>Настройки подключения</Divider>
            <Form.Item name="rostelecom_account_id" label="Account ID">
              <Input placeholder="ID аккаунта Ростелеком" />
            </Form.Item>
            <Form.Item name="rostelecom_api_token" label="API токен">
              <Input.Password placeholder="Токен доступа к API" />
            </Form.Item>
            <Form.Item name="rostelecom_active" label="Интеграция активна" valuePropName="checked">
              <Switch />
            </Form.Item>

            <Divider>Управление</Divider>
            <Alert
              type="info" showIcon
              message="Инструкция"
              description={
                <div style={{ fontSize: 13 }}>
                  <p>Интеграция с <strong>Ростелеком АТС</strong> позволяет получать историю звонков (CDR) напрямую в CRM.</p>
                  <p><strong>1.</strong> Получите Account ID и API токен в личном кабинете Ростелеком АТС.</p>
                  <p><strong>2.</strong> Заполните поля выше и включите интеграцию, нажмите «Сохранить все настройки».</p>
                  <p><strong>3.</strong> Используйте кнопки ниже для синхронизации звонков.</p>
                  <p>⚠️ Для работы входящего вебхука (мгновенное уведомление о звонке) настройте URL в личном кабинете Ростелеком:<br/>
                  <code>{window.location.origin}/api/rostelecom/webhook/</code></p>
                </div>
              }
              style={{ marginBottom: 16 }}
            />

            <Space direction="vertical" style={{ width: '100%' }}>
              <Button icon={<PhoneOutlined />} block loading={bxLoading === 'Получение звонков'}
                onClick={() => bxAction('/rostelecom/get-calls/?days=7', 'Получение звонков', 'get')}>
                Получить звонки за 7 дней
              </Button>
              <Button icon={<SyncOutlined />} block loading={bxLoading === 'Синхронизация'}
                onClick={() => bxAction('/rostelecom/sync-calls/', 'Синхронизация', 'post')}>
                Синхронизировать звонки в CRM
              </Button>
              <Button block loading={bxLoading === 'Статус'}
                onClick={() => bxAction('/rostelecom/status/', 'Статус', 'get')}>
                Проверить статус интеграции
              </Button>
            </Space>
          </TabPane>
          <TabPane tab={<span><ClockCircleOutlined /> Регламент (SLA)</span>} key="sla">
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 16 }}
              message="Регламентные сроки выполнения заявок"
              description={
                <div style={{ fontSize: 13 }}>
                  <p style={{ marginBottom: 4 }}>
                    Срок задаётся в <strong>рабочих часах</strong> и тикает только в рабочее время
                    и рабочие дни. Заявка, пришедшая ночью или в выходной, начинает отсчёт с 09:00
                    следующего рабочего дня.
                  </p>
                  <p style={{ marginBottom: 4 }}>
                    9 раб. ч ≈ 1 рабочий день (при графике 09:00–18:00).
                  </p>
                  <p style={{ marginBottom: 0 }}>
                    Изменения применяются к новым заявкам. Для уже созданных заявок их можно
                    пересчитать галочкой ниже. В карточке заявки диспетчер может продлить срок
                    вручную. При смене мастера срок начинается заново.
                  </p>
                </div>
              }
            />

            <Row gutter={16}>
              <Col span={12}>
                <Form.Item name="workday_start" label="Начало рабочего дня (ЧЧ:ММ)">
                  <Input placeholder="09:00" />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="workday_end" label="Конец рабочего дня (ЧЧ:ММ)">
                  <Input placeholder="18:00" />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item
              name="workdays"
              label="Рабочие дни (1 = Пн … 7 = Вс, через запятую)"
              help="Например: 1,2,3,4,5 — только будни; 1,2,3,4,5,6 — включая субботу"
            >
              <Input placeholder="1,2,3,4,5,6" />
            </Form.Item>

            <Divider>Нормативы по приоритету (рабочие часы)</Divider>
            <Row gutter={16}>
              <Col span={6}>
                <Form.Item name="sla_urgent_hours" label="Срочный">
                  <InputNumber min={1} max={720} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col span={6}>
                <Form.Item name="sla_high_hours" label="Высокий">
                  <InputNumber min={1} max={720} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col span={6}>
                <Form.Item name="sla_medium_hours" label="Средний">
                  <InputNumber min={1} max={720} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col span={6}>
                <Form.Item name="sla_low_hours" label="Низкий">
                  <InputNumber min={1} max={720} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
            </Row>

            <Form.Item>
              <Checkbox checked={recalcSla} onChange={(e) => setRecalcSla(e.target.checked)}>
                Пересчитать сроки у активных заявок после сохранения
              </Checkbox>
              <div style={{ fontSize: 12, color: '#888', marginTop: 4 }}>
                Срок будет пересчитан по новым нормативам от даты создания заявки.
                <br />
                Ручные продления сроков при этом сбрасываются.
              </div>
            </Form.Item>
          </TabPane>
        </Tabs>

        <Divider />
        <Button type="primary" htmlType="submit" loading={saving} icon={<SettingOutlined />} size="large">
          Сохранить все настройки
        </Button>
      </Form>
    </Card>
  );
};

export default SettingsPage;
