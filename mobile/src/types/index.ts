// ═══ Типы данных CRM ═══

// API_URL теперь определяется динамически в src/services/api.ts
// Настройки сервера хранятся в AsyncStorage (ключи: @videoservice_server_ip, @videoservice_server_port)

export interface User {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  role: 'admin' | 'dispatcher' | 'master' | 'installer' | 'engineer' | 'chief_engineer'
    | 'supervisor' | 'tech_director' | 'executive_director' | 'general_director'
    | 'accountant' | 'cashier' | 'clerk' | 'secretary';
  master_profile?: { id: number; phone: string; region: number; has_vehicle?: boolean };
  profile?: {
    role?: string;
    phone?: string;
    permissions?: Record<string, boolean | string>;
    access_scope?: string;
  };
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
  region?: Region;
  region_id?: number;
}

export interface Master {
  id: number;
  full_name?: string;
  phone: string;
  region?: Region;
  region_id?: number;
  is_available: boolean;
}

export interface Order {
  id: number;
  number: string;
  order_type: 'repair' | 'connection' | 'sale' | 'installation' | 'maintenance';
  client_info?: { id: number; full_name: string; phone: string; address: string };
  client?: { id: number; phone?: string };
  region_info?: { id: number; name: string };
  master_info?: { id: number; full_name: string; phone: string };
  master?: Master | null;
  helpers?: { id: number; username?: string; full_name: string }[];
  status: string;
  description: string;
  address: string;
  priority: string;
  cost?: number | null;
  payment_type?: string | null;
  is_paid?: boolean;
  photo_report_required?: boolean;
  // Документы по заявке: договор и акт выполненных работ
  contract_required?: boolean;
  contract_note?: string;
  act_required?: boolean;
  has_act?: boolean;
  act_media?: { id: number; file: string; uploaded_at?: string; uploaded_by?: string }[];
  // Откуда заявка: квартира / УК / подъезд
  order_source?: 'apartment' | 'uk' | 'entrance';
  order_source_display?: string;
  client_available_from?: string;
  client_available_to?: string;
  city?: string;
  street_name?: string;
  house_number?: string;
  building_number?: string;
  apartment?: string;
  entrance_ip?: string | null;
  entrance_access_code?: string | null;
  entrance_programming_code?: string | null;
  created_at: string;
  updated_at: string;
  scheduled_at?: string | null;
  // Перенос заявки на другую дату
  postpone_reason?: string;
  postponed_at?: string | null;
  postponed_by_name?: string;
  // Контроль заявки (ждём документы, оплату и т.п.)
  is_on_control?: boolean;
  control_reason?: string;
  controller_name?: string;
  deadline?: string | null;
  completed_at?: string;
  confirmed_at?: string;
  // Регламентные сроки (SLA)
  sla_due_at?: string | null;
  sla_state?: 'ok' | 'warning' | 'overdue' | 'done' | 'done_late' | 'cancelled' | 'none';
  sla_left_hours?: number | null;
  sla_hours?: number;
  late_reason?: string;
  created_by_name?: string;
  history?: OrderHistory[];
}

export interface OrderHistory {
  id: number;
  old_status: string;
  new_status: string;
  notes?: string;
  changed_at?: string;
  changed_by?: { username: string };
  master_lat?: number;
  master_lon?: number;
}

// Склад
export interface InventoryItem {
  id: number;
  name: string;
  item_type: string;
  item_type_display: string;
  serial_number: string;
  model_name: string;
  quantity: number;
  unit: string;
  cost_price: number | null;
  sale_price: number | null;
  status: string;
  status_display: string;
  location: string;
  supplier: string;
  warranty_months: number;
  notes: string;
  created_at: string;
}

export interface InventoryMovement {
  id: number;
  movement_type: string;
  movement_type_display: string;
  item_name: string;
  master_name: string;
  order_number: string;
  performed_by_name: string;
  quantity: number;
  notes: string;
  created_at: string;
}

// Оплаты
export interface Payment {
  id: number;
  order: number;
  order_number: string;
  amount: string | number;
  payment_method: string;
  payment_method_display: string;
  is_received: boolean;
  paid_at: string;
  received_by_name: string;
  notes: string;
}