// Types for CRM System

export interface User {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  role: 'admin' | 'dispatcher' | 'master';
  master_profile?: MasterProfile;
}

export interface MasterProfile {
  id: number;
  phone: string;
  region: number;
}

export interface Region {
  id: number;
  name: string;
  description?: string;
}

export interface Client {
  id: number;
  full_name: string;
  phone: string;
  email?: string;
  address: string;
  // Комментарий по клиенту (ведут сотрудники с правом clients_edit)
  comment?: string;
  region?: Region;
  region_id?: number;
  personal_account_number?: string;
  entrance_number?: string;
  management_company?: number;
  management_company_name?: string;
  entrance?: number;
  apartment?: string;
  district?: string;
  contract_type: 'erc' | 'uk_tszh' | 'one_time';
  erc_enabled: boolean;
  tariff?: number;
  tariff_name?: string;
  tariff_amount?: string;
  monthly_payment: string;
  source: 'manual' | 'excel_import' | 'erc';
  /** ID дома (адресная структура) */
  building?: number | null;
  building_notes?: string | null;
  building_equipment?: string | null;
  building_address?: string | null;
  entrance_programming_code?: string | null;
  entrance_access_code?: string | null;
  is_legal?: boolean;
  legal_type?: string;
  inn?: string;
  kpp?: string;
  ogrn?: string;
  legal_address?: string;
  director_name?: string;
  created_at: string;
  notes?: string;
  // ── Долг по ЕРЦ (последний период) ──
  erc_debt?: number;
  erc_debt_total?: number;
  erc_advance?: number;
  erc_debt_period?: string | null;
  erc_debt_months?: number;
  erc_debt_long?: boolean;
  erc_debt_paid_at?: string | null;
  erc_debt_paid_by?: number | null;
  erc_debt_paid_by_name?: string;
  erc_debt_paid_amount?: string | number | null;
  erc_debt_paid_comment?: string;
  // ── Тарифы дома/подъезда, действующие для квартиры ──
  tariff_list?: { name: string; display: string; amount: number; system_type: string; source: string }[];
  tariff_monthly?: number;
}

export interface ManagementCompany {
  id: number;
  name: string;
  short_name?: string;
  inn?: string;
  phone?: string;
  email?: string;
  payment_method?: string;
  payment_method_display?: string;
  notes?: string;
  is_active?: boolean;
  clients_count?: number;
  buildings_count?: number;
  apartments_count?: number;
}

export interface Tariff {
  id: number;
  name: string;
  amount: string;
  description?: string;
  is_active: boolean;
}

export interface BuildingEntrance {
  id: number;
  building: number;
  building_address?: string;
  number: number;
  apartment_from: number;
  apartment_to: number;
  apartments_count: number;
  ip_address?: string;
  access_code?: string;
  programming_code?: string;
  notes?: string;
}

export interface BewardDevice {
  id: number;
  region: string;
  address: string;
  entrance_number: string;
  ip_address: string;
  access_code?: string;
  programming_code?: string;
  door_opening_code?: string;
  apartment_range?: string;
  date_issued?: string;
  notes?: string;
  building?: number | null;
  building_name?: string;
  entrance?: number | null;
  entrance_info?: string;
  created_at: string;
  updated_at: string;
}

export interface PaymentRecord {
  id: number;
  client: number;
  client_name?: string;
  period: string;
  amount: string;
  payment_type: 'accrual' | 'payment' | 'debt';
  description?: string;
}

export interface Equipment {
  id: number;
  name: string;
  equipment_type: string;
  client?: Client;
  client_id?: number;
  serial_number: string;
  status: string;
  warranty_until?: string;
  created_at: string;
  updated_at: string;
}

export interface Order {
  id: number;
  number: string;
  order_type: 'repair' | 'sale' | 'maintenance' | 'installation' | 'contract_install' | 'contract_service' | 'inspection' | 'connection';
  client: Client;
  client_id: number;
  client_info?: ClientInfo;
  region: Region;
  region_id: number;
  region_info?: RegionInfo;
  master: Master | null;
  master_id?: number | null;
  master_info?: MasterInfo;
  equipment?: Equipment | null;
  equipment_id?: number | null;
  building_id?: number | null;
  status: 'new' | 'assigned' | 'accepted' | 'in_progress' | 'paused' | 'need_help' | 'completed' | 'confirmed' | 'cancelled';
  description: string;
  created_at: string;
  updated_at: string;
  assigned_at?: string;
  accepted_at?: string;
  started_at?: string;
  paused_at?: string;
  completed_at?: string;
  confirmed_at?: string;
  confirmed_by?: User | null;
  // Отчёт мастера при закрытии заявки («что сделано»)
  master_report?: string;
  master_report_at?: string | null;
  master_report_by?: string;
  priority: 'low' | 'medium' | 'high' | 'urgent';
  address: string;
  city?: string;
  street_name?: string;
  house_number?: string;
  building_number?: string;
  apartment?: string;
  entrance?: string;
  scheduled_at?: string | null;
  cost?: number | null;
  payment_type?: 'cash' | 'cashless' | null;
  payment_type_display?: string | null;
  photo_report_required: boolean;
  deadline?: string | null;
  history?: OrderHistory[];
  media?: OrderMedia[];
  helpers?: { id: number; username: string; full_name: string }[];
  issue_orders?: IssueOrderInfo[];
  used_materials?: UsedMaterial[];
  entrance_ip?: string | null;
  entrance_access_code?: string | null;
  entrance_programming_code?: string | null;
  parent_order?: { id: number; number: string } | null;
  parent_order_id?: number | null;
  linked_orders?: { id: number; number: string; status: string; address: string }[];
  estimates?: EstimateInfo[];
  management_company_id?: number | null;
  management_company_name?: string | null;
  building_entrance_id?: number | null;
  entrance_info?: {
    id: number;
    number: number;
    building: number;
    address: string;
    apartment_from?: number;
    apartment_to?: number;
    ip_address?: string;
    access_code?: string;
    programming_code?: string;
    contact_name?: string;
    contact_phone?: string;
    contact_role?: string;
    management_company?: string;
  } | null;
  is_problem?: boolean;
  problem_reason?: string;
  problem_at?: string | null;
  problem_by?: number | null;
  problem_by_name?: string;
  // Контроль заявки (ждём документы, оплату и т.п.)
  is_on_control?: boolean;
  control_reason?: string;
  control_at?: string | null;
  control_by?: number | null;
  control_by_name?: string;
  controller?: number | null;
  controller_name?: string;
  // Перенос на другую дату
  postpone_reason?: string;
  postponed_at?: string | null;
  postponed_by?: number | null;
  postponed_by_name?: string;
  // Регламентные сроки (SLA)
  created_by?: number | null;
  created_by_name?: string;
  sla_due_at?: string | null;
  sla_state?: 'ok' | 'warning' | 'overdue' | 'done' | 'done_late' | 'cancelled' | 'none';
  sla_left_hours?: number | null;
  sla_hours?: number;
  late_reason?: string;
  // Документы: договор и акт
  contract_required?: boolean;
  contract_note?: string;
  act_required?: boolean;
  has_act?: boolean;
  act_media?: any[];
}

export interface EstimateInfo {
  id: number;
  number: string;
  name: string;
  status: string;
  status_display: string;
  total: string;
  created_at: string;
}

export interface IssueOrderInfo {
  id: number;
  master_name: string;
  status: string;
  status_display: string;
  notes: string;
  issued_at: string;
  received_at: string | null;
  items: IssueOrderItemInfo[];
}

export interface IssueOrderItemInfo {
  id: number;
  item_name: string;
  barcode: string;
  quantity_issued: number;
  quantity_used: number;
  quantity_returned: number;
  remaining: number;
  need_return_old: boolean;
  old_item_description: string;
  old_item_returned: boolean;
}

export interface UsedMaterial {
  id: number;
  inventory_item_id: number;
  item_name: string;
  item_barcode: string;
  item_type: string;
  quantity: number;
  source: string;
  source_display: string;
  payment_type: string;
  payment_type_display: string;
  price: string | null;
  used_at: string | null;
}

export interface OrderMedia {
  id: number;
  order: number;
  file: string;
  file_type: 'image' | 'video';
  uploaded_by?: User;
  notes?: string;
  uploaded_at: string;
}

export interface OrderStatusUpdateValues {
  status: string;
  notes?: string;
  master_id?: number;
  cost?: number;
  payment_type?: string;
}

export interface MasterStats {
  master_id: number;
  master_name: string;
  total_orders: number;
  completed_orders: number;
  closed_orders?: number;
  confirmed_orders?: number;
  overdue_orders: number;
  avg_completion_hours: number;
  avg_accept_hours?: number | null;
  total_cost: number;
  paid_total?: number;
  payments_by_method?: Record<string, number>;
  cash_pending?: number;
  cash_pending_count?: number;
  cash_submitted?: number;
  cash_submitted_count?: number;
  in_work?: number;
  as_helper?: number;
  on_time?: number;
  late?: number;
  on_time_percent?: number | null;
  by_type: Record<string, number>;
  month: string;
  period?: { date_from: string; date_to: string };
  // Пробег, топливо и разбивка денег
  distance_km?: number;
  app_distance_km?: number;
  fuel_liters?: number;
  fuel_cost?: number;
  has_vehicle?: boolean;
  fuel_filled_liters?: number;
  fuel_filled_cost?: number;
  fuel_records_count?: number;
  fuel_consumption?: number;
  fuel_price?: number;
  fuel_type?: string;
  cash_total?: number;
  card_total?: number;
  // Одометр авто (вводит мастер в сменах) и расхождение с GPS
  odometer_km?: number;
  odometer_shifts?: number;
  shift_gps_km?: number;
  odometer_diff_km?: number;
  odometer_diff_percent?: number | null;
  // Пробег в рабочее время / за всё время / к учёту для топлива
  work_distance_km?: number;
  billable_km?: number;
  mileage_all_time?: boolean;
}

/** Строка отчёта по производительности мастеров */
export interface MasterPerformanceRow {
  master_id: number;
  master_name: string;
  region: string;
  vehicle_name: string;
  fuel_type: string;
  fuel_consumption: number;
  fuel_price: number;
  created_orders: number;
  closed_orders: number;
  confirmed_orders: number;
  in_work: number;
  overdue_now: number;
  on_time: number;
  late: number;
  on_time_percent: number | null;
  avg_completion_hours: number | null;
  cost_total: number;
  paid_total: number;
  cash_total: number;
  card_total: number;
  cash_on_hand: number;
  distance_km: number;
  fuel_liters: number;
  fuel_cost: number;
  odometer_km?: number;
  shift_gps_km?: number;
  odometer_shifts?: number;
  odometer_diff_km?: number;
  odometer_diff_percent?: number | null;
  work_distance_km?: number;
  billable_km?: number;
  mileage_all_time?: boolean;
}

export interface Master {
  id: number;
  user: { id: number; username: string; email: string; first_name: string; last_name: string };
  full_name?: string;
  region?: Region;
  region_id?: number;
  phone: string;
  is_available: boolean;
  created_at: string;
  traccar_device?: TraccarDeviceInfo | null;
}

export interface TraccarDeviceInfo {
  id: number;
  device_name: string;
  internal_device_id: number;
  unique_id: string;
  last_latitude: number | null;
  last_longitude: number | null;
  last_speed: number | null;
  last_update: string | null;
  is_online: boolean;
}

export interface ClientInfo {
  id: number;
  full_name: string;
  phone: string;
  address: string;
}

export interface RegionInfo {
  id: number;
  name: string;
}

export interface MasterInfo {
  id: number;
  full_name: string;
  phone: string;
}

export interface OrderHistory {
  id: number;
  order: number;
  changed_by?: User;
  old_status: string;
  new_status: string;
  notes?: string;
  changed_at?: string;
}

// Form types
export interface OrderFormValues {
  client_id: number;
  region_id: number;
  order_type: 'repair' | 'connection' | 'sale';
  city?: string;
  street_name?: string;
  house_number?: string;
  building_number?: string;
  apartment?: string;
  entrance?: string;
  address?: string;
  description: string;
  equipment_id?: number;
  building_id?: number;
  master_id?: number;
  priority?: 'low' | 'medium' | 'high' | 'urgent';
  cost?: number;
  payment_type?: 'cash' | 'cashless';
  photo_report_required?: boolean;
  contract_required?: boolean;
  contract_note?: string;
  act_required?: boolean;
  deadline?: string;
  scheduled_at?: string;
}

export interface ClientFormValues {
  full_name: string;
  phone: string;
  email?: string;
  address: string;
  region_id: number;
  notes?: string;
}

export interface MasterFormValues {
  full_name: string;
  phone: string;
  region_id: number;
  is_available?: boolean;
  username?: string;
  password?: string;
}

export interface EquipmentFormValues {
  name: string;
  equipment_type: string;
  serial_number: string;
  client_id: number;
  status: string;
  warranty_until?: string;
}

export interface RegionFormValues {
  name: string;
  description?: string;
}

// Reports
export interface Report {
  id: number;
  title: string;
  report_type: 'daily' | 'weekly' | 'monthly' | 'custom';
  period_start: string;
  period_end: string;
  data: Record<string, any>;
  status: 'draft' | 'generated' | 'sent';
  generated_at: string;
  created_by?: User;
}

// Building (справочник обслуживаемых адресов)
export interface Building {
  id: number;
  region?: Region;
  region_id: number;
  city: string;
  street_type: string;
  street_type_display: string;
  street_name: string;
  house_number: string;
  building_number: string;
  apartments_count: number;
  entrances_count: number;
  equipment_type: string;
  equipment_type_display: string;
  notes: string;
  created_at: string;
  updated_at: string;
  orders?: BuildingOrder[];
  entrances?: BuildingEntranceInfo[];
}

export interface BuildingEntranceInfo {
  id: number;
  number: number;
  apartment_from: number;
  apartment_to: number;
  apartments_count: number;
  ip_address?: string;
  access_code?: string;
  programming_code?: string;
  notes?: string;
}

export interface BuildingOrder {
  id: number;
  number: string;
  order_type: string;
  order_type_display: string;
  status: string;
  status_display: string;
  master_name: string;
  created_at: string;
}

export interface BuildingFormValues {
  region_id: number;
  city: string;
  street_type: string;
  street_name: string;
  house_number: string;
  building_number?: string;
  apartments_count: number;
  entrances_count: number;
  equipment_type: string;
  notes?: string;
}

// Склад
export interface InventoryItem {
  id: number;
  name: string;
  item_type: string;
  item_type_display: string;
  serial_number: string;
  model_name: string;
  barcode: string | null;
  quantity: number;
  issued_qty?: number;
  issued_breakdown?: { master: string; qty: number }[];
  photo?: string | null;
  photo_url?: string;
  photo_display?: string;
  product_url?: string;
  unit: string;
  cost_price: number | null;
  sale_price: number | null;
  storage_location: number | null;
  storage_location_info?: {
    id: number;
    code: string;
    barcode: string | null;
    zone: string;
    rack: string;
    shelf: string;
  } | null;
  total_value: number | null;
  status: string;
  status_display: string;
  location: string;
  supplier: string;
  warranty_months: number;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface InventoryMovement {
  id: number;
  movement_type: string;
  movement_type_display: string;
  item_name: string;
  master_name: string;
  order_number: string;
  performed_by_name: string;
  supply_invoice_info: { id: number; invoice_number: string; supplier_name: string } | null;
  quantity: number;
  notes: string;
  created_at: string;
  item: number;
  master: number | null;
  order: number | null;
  supply_invoice: number | null;
}

// Склад v2: Поставщики и накладные
export interface Supplier {
  id: number;
  name: string;
  phone: string;
  email: string;
  contact_person: string;
  inn: string;
  kpp: string;
  legal_address: string;
  notes: string;
  created_at: string;
}

export interface SupplyInvoiceItem {
  id: number;
  invoice: number;
  inventory_item: number;
  item_name: string;
  item_barcode: string;
  item_type_display: string;
  quantity_ordered: number;
  quantity_received: number;
  unit_price: number;
  shortage: number;
  ordered_total: number;
  received_total: number;
  notes: string;
}

export interface SupplyInvoice {
  id: number;
  supplier: number;
  supplier_name: string;
  invoice_number: string;
  invoice_date: string;
  status: string;
  status_display: string;
  received_by: number | null;
  received_by_name: string;
  received_at: string | null;
  total_ordered: number;
  total_received: number;
  notes: string;
  items: SupplyInvoiceItem[];
  created_at: string;
  updated_at: string;
}

// Финансы
export interface Payment {
  id: number;
  order: number;
  order_number: string;
  amount: number;
  payment_method: string;
  payment_method_display: string;
  is_received: boolean;
  paid_at: string;
  received_by_name: string;
  notes: string;
  created_at: string;
}

export interface MasterSalary {
  id: number;
  master: number;
  master_name: string;
  period_start: string;
  period_end: string;
  orders_total: number;
  orders_completed: number;
  total_revenue: number;
  commission_percent: number;
  bonus: number;
  deduction: number;
  total_salary: number;
  status: string;
  status_display: string;
  notes: string;
  created_at: string;
}

// Склад v3: Расходные ордера и заявки на закупку
export interface IssueOrderItem {
  id: number;
  issue_order: number;
  inventory_item: number;
  item_name: string;
  item_barcode: string | null;
  quantity_issued: number;
  quantity_used: number;
  quantity_returned: number;
  remaining: number;
  need_return_old: boolean;
  old_item_description: string;
  old_item_returned: boolean;
  notes: string;
}

export interface IssueOrder {
  id: number;
  order: number;
  order_number: string;
  master: number;
  master_name: string;
  issued_by: number;
  issued_by_name: string;
  status: 'pending' | 'received' | 'partially_used' | 'fully_used' | 'returned';
  status_display: string;
  notes: string;
  items: IssueOrderItem[];
  issued_at: string;
  received_at: string | null;
  completed_at: string | null;
}

export interface PurchaseRequestItem {
  id: number;
  purchase_request: number;
  inventory_item: number | null;
  name: string;
  quantity: number;
  unit: string;
  estimated_price: number | null;
  supplier: number | null;
  notes: string;
}

export interface PurchaseRequest {
  id: number;
  number: string;
  status: 'draft' | 'pending' | 'ordered' | 'received' | 'cancelled';
  status_display: string;
  estimate: number | null;
  order: number | null;
  created_by: number;
  created_by_name: string;
  notes: string;
  items: PurchaseRequestItem[];
  created_at: string;
  updated_at: string;
}

// ═══ ERC (Единый расчётный центр) ═══
export interface ErcAccount {
  id: number;
  account_number: string;
  full_name: string;
  address: string;
  residents_count: number;
  is_active: boolean;
  last_payment?: { period: string; paid: string; paid_percent: string };
  billing_records_count: number;
  created_at: string;
  updated_at: string;
}

export interface ErcBillingRecord {
  id: number;
  account: number;
  account_number: string;
  account_name: string;
  period: string;
  balance_start: string;
  charged: string;
  charged_no_benefits: string;
  paid: string;
  paid_percent: string;
  balance_end: string;
  credit: string;
  imported_at: string;
}

export interface ImportResult {
  success: boolean;
  total_rows: number;
  client_rows?: number;
  payment_rows?: number;
  clients_created?: number;
  clients_updated?: number;
  buildings_created?: number;
  erc_accounts_created?: number;
  erc_records_created?: number;
  erc_records_updated?: number;
  skipped?: number;
  // Старые поля для обратной совместимости
  total?: number;
  created?: number;
  updated?: number;
  accounts?: { created: number; updated: number };
  billing_records?: { created: number; updated: number };
  period?: string;
  format?: string;
  column_mapping?: Record<string, any>;
  errors: string[];
  error?: string;
}


// ══════════════════════════════════════════════════════════════════
// Storage Location
// ══════════════════════════════════════════════════════════════════

export interface StorageLocation {
  id: number;
  code: string;
  barcode: string | null;
  zone: string;
  rack: string;
  shelf: string;
  capacity: number;
  is_active: boolean;
  notes: string;
  items_count: number;
  is_full: boolean;
  free_space: number | null;
  created_at: string;
  updated_at: string;
}

export interface StorageLocationDetail extends StorageLocation {
  items: {
    id: number;
    name: string;
    barcode: string | null;
    serial_number: string;
    model_name: string;
    item_type: string;
    item_type_display: string;
    quantity: number;
    cost_price: string | null;
    sale_price: string | null;
    status: string;
    status_display: string;
  }[];
}
