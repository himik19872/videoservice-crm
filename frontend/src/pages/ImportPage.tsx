import React, { useState } from 'react';
import { Upload, Card, Typography, Button, message, Alert, Progress, Tabs, Table, DatePicker } from 'antd';
import { InboxOutlined, ImportOutlined } from '@ant-design/icons';
import api from '../services/api';
import dayjs from 'dayjs';

const { Title, Text } = Typography;

const StatBox: React.FC<{ label: string; value: number | string; color: string }> = ({ label, value, color }) => (
  <div style={{ background: '#fafafa', borderRadius: 8, padding: '10px 14px', textAlign: 'center' }}>
    <div style={{ fontSize: 20, fontWeight: 700, color }}>{value}</div>
    <div style={{ fontSize: 11, color: '#666', marginTop: 2 }}>{label}</div>
  </div>
);

interface ImportTabPreset {
  key: string; label: string; description: string; hint: string; endpoint: string; accept?: string;
}

const TABS: ImportTabPreset[] = [
  { key: 'address-base', label: '🏠 Адресная база', description: 'Дома, подъезды, диапазоны квартир, тариф, УК, оборудование, контакты старших. Предпросмотр перед записью.', hint: 'Адресная база - Коммунар (абонемент).xlsx', endpoint: 'import/address-base/' },
  { key: 'agalatovo', label: '🏘️ ЕРЦ Агалатово', description: 'Оборотная ведомость ЕРЦ: № л/с, ФИО, нас.пункт, улица, дом, кв., сальдо.', hint: '05_ЕИРЦ Агалатово_май 2026.xlsx', endpoint: 'import/agalatovo/' },
  { key: 'kommunar', label: '🏙️ ЕРЦ Коммунар', description: 'Адрес в строке «Коммунар г, Бумажников ул, 2, 2». Автоопределение.', hint: '05_ЕИРЦ Коммунар_май 2026.xlsx', endpoint: 'import/kommunar/' },
  { key: 'lo', label: '🌲 ЕРЦ ЛО', description: 'Дебет/кредит. Адрес в строке. Всеволожский, Гатчинский, Ломоносовский р-ны.', hint: '05_ЕИРЦ ЛО_май 2026.xlsx', endpoint: 'import/lo/' },
  { key: 'spb', label: '🏛️ ЕРЦ СПб', description: 'Адрес «д..1 лит. А». 36 тыс. строк. Импорт ~10 мин.', hint: '05_ЕИРЦ СПб_май 2026.xlsx', endpoint: 'import/spb/' },
  { key: 'krasnoe', label: '🏘️ Красное Село', description: 'Квартира в кол.1, ФИО в кол.4, дом в заголовке.', hint: '05_Красное Село_май 2026.xlsx', endpoint: 'import/krasnoe/' },
  { key: 'str63', label: '📋 Стр.6-3', description: 'л/счет, ФИО, Адрес, начислено, оплачено, сальдо.', hint: '05_Стр.6-3.xlsx', endpoint: 'import/str63/' },
  { key: 'tszh', label: '🏢 ТСЖ Битрикс', description: '№ л/с, ФИО, Адрес, № парадной, ТСЖ. 24 тыс. строк.', hint: 'ТСЖ 2026 для Битрикс.xlsx', endpoint: 'import/tszh/' },
  { key: 'beward-ip', label: '🔌 Beward IP', description: 'Справочник IP: Район, Адрес, Подъезд, IP панели.', hint: 'адрес панели-ipвсе.xlsx', endpoint: 'import/beward-ip/' },
  { key: 'beward-codes', label: '🔑 Beward Коды', description: 'Коды доступа и программирования ключей.', hint: 'Все коды Бевард-Спутник-Рубитек.xlsx', endpoint: 'import/beward-codes/' },
  { key: 'erc-update', label: '🔄 Обновление ЕРЦ', description: 'Обновление сальдо, начислений и оплат по номеру лицевого счёта (без адреса). Выберите период.', hint: 'Любой файл ЕРЦ', endpoint: 'import/erc-update/' },
  { key: 'universal', label: '📋 Универсальный CSV', description: '19 колонок: city, region, district, street_name, house_number, building_number, apartment, entrance_number, full_name, personal_account, phone, source, source_file, period, balance_start, charged, paid, balance_end.', hint: 'CSV через внешний конвертер (dadata)', endpoint: 'import/clients-csv/', accept: '.csv' },
];

const ImportTab: React.FC<{ preset: ImportTabPreset }> = ({ preset }) => {
  const [loading, setLoading] = useState(false);
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [preview, setPreview] = useState<any[] | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [period, setPeriod] = useState<string>(dayjs().format('YYYY-MM-01'));
  const [relinking, setRelinking] = useState(false);
  // Долгий импорт: сервер считает в фоне, мы опрашиваем статус
  const [jobStatus, setJobStatus] = useState<string>('');
  const [jobElapsed, setJobElapsed] = useState<number>(0);
  const [jobProgress, setJobProgress] = useState<number>(0);
  const [jobMessage, setJobMessage] = useState<string>('');
  const [jobPartial, setJobPartial] = useState<any>(null);
  const isCSV = preset.accept === '.csv';
  const isBeward = preset.key === 'beward-ip' || preset.key === 'beward-codes';
  const isErcUpdate = preset.key === 'erc-update';
  const isAddressBase = preset.key === 'address-base';

  // Шаг 1: предпросмотр (или прямой импорт для Beward/CSV/ERC-update)
  const handlePreview = async (f: File) => {
    setFile(f); setLoading(true); setResult(null); setPreview(null);
    const fd = new FormData(); fd.append('file', f);
    if (isErcUpdate) {
      fd.append('period', period);
    }
    try {
      if (isBeward || isCSV || isErcUpdate) {
        // Прямой импорт без предпросмотра
        const res = await api.post(`/${preset.endpoint}`, fd, {
          headers: { 'Content-Type': 'multipart/form-data' }, timeout: 600000,
        });
        if (res.data.success) {
          setResult(res.data);
          message.success(`Готово: +${res.data.created || res.data.clients_created || res.data.erc_created || 0}`);
        } else message.error(res.data.error || 'Ошибка');
      } else if (isAddressBase) {
        const res = await api.post('/import/address-base/preview/', fd, {
          headers: { 'Content-Type': 'multipart/form-data' }, timeout: 600000,
        });
        if (res.data.success) {
          setPreview(res.data.preview || []);
          message.success(`Предпросмотр: ${res.data.total_rows || 0} строк. Проверьте и нажмите «Импортировать».`);
        } else message.error(res.data.error || 'Ошибка');
      } else {
        const res = await api.post('/import/xlsx-preview/', fd, {
          headers: { 'Content-Type': 'multipart/form-data' },
        });
        if (res.data.success) {
          setPreview(res.data.preview || []);
          message.success(`Предпросмотр: ${res.data.preview?.length || 0} строк. Проверьте и нажмите «Импортировать».`);
        } else message.error(res.data.error || 'Ошибка');
      }
    } catch (e: any) { message.error(e?.response?.data?.error || e?.message || 'Ошибка'); }
    setLoading(false); return false;
  };

  // Шаг 2: импорт в базу
  const handleImport = async () => {
    if (!file) return;
    setImporting(true); setResult(null); setJobStatus(''); setJobElapsed(0);
    const fd = new FormData(); fd.append('file', file);
    if (isAddressBase) fd.append('dry_run', 'false');
    try {
      // Тяжёлые файлы обрабатываем в фоне: прокси обрывает соединение через
      // несколько минут, а импорт ЕРЦ СПб идёт ~10 минут.
      const useBackground = !isCSV && !isBeward;
      if (useBackground) fd.append('background', '1');

      const res = await api.post(`/${preset.endpoint}`, fd, {
        headers: { 'Content-Type': 'multipart/form-data' }, timeout: 600000,
      });

      let data = res.data;
      if (data?.background && data?.job_id) {
        setJobStatus('running');
        // Опрашиваем статус: до 40 минут
        for (let i = 0; i < 800; i += 1) {
          await new Promise(r => setTimeout(r, 3000));
          try {
            const jobRes = await api.get(`/import/jobs/${data.job_id}/`, { timeout: 30000 });
            const job = jobRes.data;
            setJobElapsed(job.elapsed_seconds || 0);
            setJobProgress(job.progress || 0);
            setJobMessage(job.message || '');
            setJobPartial(job.partial || null);
            if (job.status === 'done') {
              data = { success: true, ...(job.result || {}) };
              break;
            }
            if (job.status === 'error') {
              throw new Error(job.error || 'Ошибка импорта');
            }
          } catch (pollErr: any) {
            // Сетевой сбой опроса не фатален — продолжаем ждать
            if (pollErr?.response?.status === 404) throw pollErr;
          }
        }
        setJobStatus('');
      }

      if (data.success) {
        setResult(data);
        message.success(isAddressBase
          ? `Импорт: +${data.buildings_created || 0} домов, +${data.entrances_created || 0} подъездов`
          : `Импорт: +${data.clients_created || data.created || 0} создано, ~${data.clients_updated || 0} обновлено`);
      } else message.error(data.error || 'Ошибка');
    } catch (e: any) {
      message.error(e?.response?.data?.error || e?.message || 'Ошибка');
    }
    setJobStatus('');
    setImporting(false);
  };

  // Перепривязка уже импортированных устройств Beward к домам/подъездам
  const handleRelink = async () => {
    setRelinking(true);
    try {
      const res = await api.post('/import/beward-relink/', {}, { timeout: 600000 });
      if (res.data.success) {
        setResult(res.data);
        message.success(res.data.message || 'Готово');
      } else message.error(res.data.error || 'Ошибка');
    } catch (e: any) {
      message.error(e?.response?.data?.error || e?.message || 'Ошибка');
    }
    setRelinking(false);
  };

  return (
    <div>
      <Alert type="info" showIcon style={{ marginBottom: 16 }}
        message={<div style={{ fontSize: 13 }}>{preset.description}<br/><Text type="secondary">{preset.hint}</Text></div>} />
      {isErcUpdate && (
        <Card size="small" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <Text strong>Период начислений:</Text>
            <DatePicker
              picker="month"
              value={dayjs(period)}
              onChange={(d) => d && setPeriod(d.format('YYYY-MM-01'))}
              format="MMMM YYYY"
              allowClear={false}
            />
            <Text type="secondary">Все записи будут обновлены на 1-е число выбранного месяца</Text>
          </div>
        </Card>
      )}
      {isBeward && (
        <Card size="small" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <Text strong>Коды не появились в заявках?</Text>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Перепривязать уже загруженные устройства к домам и подъездам (файл заново не нужен)
            </Text>
            <Button onClick={handleRelink} loading={relinking}>🔄 Перепривязать к домам</Button>
          </div>
        </Card>
      )}
      <Card>
        <Upload.Dragger accept={preset.accept || '.xlsx,.xls'} beforeUpload={handlePreview} showUploadList={false} disabled={loading}>
          <p className="ant-upload-drag-icon">{loading ? <Progress type="circle" percent={99} size={48} /> : <InboxOutlined />}</p>
          <p className="ant-upload-text">{loading ? 'Анализируем...' : preview ? 'Загрузите файл снова чтобы обновить' : 'Нажмите или перетащите файл'}</p>
          {preset.key === 'universal' && <Button type="link" size="small" onClick={() => window.open('/api/import/sample-csv/', '_blank')}>📥 Образец CSV</Button>}
        </Upload.Dragger>
      </Card>
      {importing && (
        <Card size="small" style={{ marginTop: 12, borderColor: '#1677ff' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
            {jobProgress > 0
              ? <Progress type="circle" percent={jobProgress} size={44} />
              : <Progress type="circle" percent={99} size={44} />}
            <div style={{ flex: 1 }}>
              <Text strong>
                {jobStatus === 'running'
                  ? 'Импорт выполняется на сервере — можно не закрывать страницу и подождать'
                  : 'Загрузка и обработка файла...'}
              </Text>
              <div style={{ fontSize: 12, color: '#888', marginTop: 2 }}>
                {jobMessage ? `${jobMessage}. ` : ''}
                Прошло: {Math.floor(jobElapsed / 60)} мин {Math.round(jobElapsed % 60)} сек.
              </div>
              {jobPartial && (
                <div style={{ fontSize: 12, color: '#555', marginTop: 2 }}>
                  Клиентов +{jobPartial.clients_created || 0}, обновлено ~{jobPartial.clients_updated || 0}
                  {jobPartial.errors ? `, ошибок: ${jobPartial.errors}` : ''}
                </div>
              )}
              {jobProgress > 0 && (
                <Progress percent={jobProgress} size="small" style={{ marginTop: 6, maxWidth: 420 }} />
              )}
            </div>
          </div>
        </Card>
      )}
      {preview && preview.length > 0 && (
        <Card title={`Предпросмотр (${preview.length} строк)`} size="small" style={{ marginTop: 16 }}
          extra={!isCSV && <Button type="primary" size="large" icon={<ImportOutlined />} onClick={handleImport} loading={importing}>Импортировать в базу</Button>}>
          <Table dataSource={preview.map((r: any, i: number) => ({ ...r, _k: i }))}
            columns={Object.keys(preview[0] || {}).filter(k => !k.startsWith('_')).map(k => ({ title: k, dataIndex: k, key: k, ellipsis: true, render: (v: any) => <span style={{ fontSize: 11 }}>{String(v ?? '')}</span> }))}
            size="small" scroll={{ x: 'max-content' }} pagination={{ pageSize: 10, size: 'small' }} rowKey="_k" />
        </Card>
      )}
      {result && (
        <Card style={{ marginTop: 16 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(135px, 1fr))', gap: 10 }}>
            {result.total_rows != null && <StatBox label="Всего строк" value={result.total_rows} color="#1677ff" />}
            {result.clients_created != null && <StatBox label="Клиентов +" value={result.clients_created} color="#52c41a" />}
            {result.clients_updated != null && <StatBox label="Клиентов ~" value={result.clients_updated} color="#1677ff" />}
            {result.buildings_created != null && <StatBox label="Домов +" value={result.buildings_created} color="#722ed1" />}
            {result.buildings_updated != null && <StatBox label="Домов ~" value={result.buildings_updated} color="#722ed1" />}
            {result.buildings_deleted != null && <StatBox label="Домов-дублей удалено" value={result.buildings_deleted} color="#ff4d4f" />}
            {result.entrances_created != null && <StatBox label="Подъездов +" value={result.entrances_created} color="#13c2c2" />}
            {result.entrances_updated != null && <StatBox label="Подъездов ~" value={result.entrances_updated} color="#13c2c2" />}
            {result.entrances_deleted != null && <StatBox label="Подъездов удалено" value={result.entrances_deleted} color="#ff4d4f" />}
            {result.rows_saved != null && <StatBox label="Строк сохранено" value={result.rows_saved} color="#1677ff" />}
            {result.dormitories != null && <StatBox label="Общежитий" value={result.dormitories} color="#eb2f96" />}
            {result.erc_created != null && <StatBox label="ЕРЦ +" value={result.erc_created} color="#fa8c16" />}
            {result.erc_updated != null && <StatBox label="ЕРЦ ~" value={result.erc_updated} color="#fa8c16" />}
            {result.created != null && <StatBox label="Создано" value={result.created} color="#52c41a" />}
            {result.skipped != null && <StatBox label="Пропущено" value={result.skipped} color="#faad14" />}
            {result.junk != null && <StatBox label="Мусорных строк" value={result.junk} color="#8c8c8c" />}
            {result.linked != null && <StatBox label="Привязано" value={result.linked} color="#52c41a" />}
            {result.already != null && <StatBox label="Уже были" value={result.already} color="#1677ff" />}
            {result.unmatched != null && (
              <StatBox
                label="Без дома"
                value={Array.isArray(result.unmatched) ? result.unmatched.length : result.unmatched}
                color="#ff4d4f"
              />
            )}
            {result.no_building != null && <StatBox label="Без дома" value={result.no_building} color="#ff4d4f" />}
          </div>
          {(() => {
            const list: string[] = Array.isArray(result.unmatched) ? result.unmatched : (result.samples || []);
            return list.length > 0 ? (
              <Alert type="warning" style={{ marginTop: 12 }} message={`Не найдено в адресной базе: ${list.length}`}
                description={<ul style={{ margin: 0, paddingLeft: 20, maxHeight: 180, overflow: 'auto' }}>{list.map((a: string, i: number) => <li key={i} style={{ fontSize: 12 }}>{a}</li>)}</ul>} />
            ) : null;
          })()}
          {result.errors?.length > 0 && <Alert type="warning" style={{ marginTop: 12 }} message={`Ошибок: ${result.errors.length}`}
            description={<ul style={{ margin: 0, paddingLeft: 20, maxHeight: 150, overflow: 'auto' }}>{result.errors.slice(0, 15).map((e: string, i: number) => <li key={i} style={{ fontSize: 12 }}>{e}</li>)}</ul>} />}
          {result.failed_rows?.length > 0 && (
            <Card title={`⚠️ Строки, не прошедшие парсинг (${result.failed_rows.length})`} size="small" style={{ marginTop: 12, borderColor: '#ff4d4f' }}>
              <Alert type="error" showIcon style={{ marginBottom: 8 }} message="Эти строки не были импортированы. Проверьте адреса и занесите вручную." />
              <Table
                dataSource={result.failed_rows.map((r: any, i: number) => ({ ...r, _k: i }))}
                rowKey="_k"
                size="small"
                pagination={{ pageSize: 20, size: 'small' }}
                columns={[
                  { title: 'Строка', dataIndex: 'row', width: 70 },
                  { title: 'Л/с', dataIndex: 'personal_account', width: 130, render: (v: string) => <Text code>{v}</Text> },
                  { title: 'ФИО', dataIndex: 'name', ellipsis: true },
                  { title: 'Адрес (сырой)', dataIndex: 'raw_address', ellipsis: true, render: (v: string) => <Text style={{ fontSize: 11 }}>{v}</Text> },
                  { title: 'Причина', dataIndex: 'reason', width: 200, render: (v: string) => <Text type="danger" style={{ fontSize: 11 }}>{v}</Text> },
                ]}
              />
            </Card>
          )}
        </Card>
      )}
    </div>
  );
};

const ImportPage: React.FC = () => (
  <div style={{ maxWidth: 1050, margin: '0 auto' }}>
    <Title level={3}><ImportOutlined /> Импорт данных</Title>
    <Tabs defaultActiveKey="agalatovo" tabPosition="left" style={{ minHeight: 400 }}
      items={TABS.map(p => ({ key: p.key, label: <span style={{ fontSize: 13 }}>{p.label}</span>, children: <ImportTab preset={p} /> }))}
    />
  </div>
);

export default ImportPage;
