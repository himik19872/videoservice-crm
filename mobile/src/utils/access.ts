import type { User } from '../types';

/**
 * Права доступа в мобильном приложении.
 * Логика должна совпадать с бэкендом (OrderViewSet.get_queryset)
 * и веб-интерфейсом (frontend/src/utils/access.ts).
 */

/** Роли, которым бэкенд отдаёт заявки всех мастеров */
const ALL_ORDERS_ROLES = [
  'admin',
  'dispatcher',
  'chief_engineer',
  'supervisor',
  'tech_director',
  'executive_director',
  'general_director',
];

/** Роли, которым доступен фильтр по мастерам (инженер смотрит заявки своих мастеров) */
const MASTER_FILTER_ROLES = [...ALL_ORDERS_ROLES, 'engineer'];

export const effectiveRole = (user?: User | null): string =>
  String(user?.profile?.role || user?.role || '');

/** Персональное право включено администратором (permissions в профиле) */
export const hasPermission = (user: User | null | undefined, key: string): boolean => {
  const value = (user?.profile?.permissions || {})[key];
  return value === true || value === 'true';
};

/** Видит ли сотрудник заявки всех мастеров (можно фильтровать по мастеру) */
export const canViewAllOrders = (user?: User | null): boolean => {
  if (!user) return false;
  if (ALL_ORDERS_ROLES.includes(effectiveRole(user))) return true;
  return hasPermission(user, 'orders_view_all');
};

/** Доступен ли выбор конкретного мастера (диспетчер, руководство, инженер) */
export const canFilterOrdersByMaster = (user?: User | null): boolean => {
  if (!user) return false;
  if (MASTER_FILTER_ROLES.includes(effectiveRole(user))) return true;
  return hasPermission(user, 'orders_view_all');
};
