import api from '../services/api';
import type { Order } from '../types';

/**
 * Загружает ВСЕ заявки постранично.
 *
 * API отдаёт по 100 записей (PAGE_SIZE). Раньше интерфейс запрашивал только
 * первую страницу, из-за чего старые незакрытые заявки не отображались
 * (например, мастер видел их в мобильном приложении, но не в вебе).
 */
export async function fetchAllOrders(
  params: Record<string, any> = {},
): Promise<{ orders: Order[]; total: number }> {
  const orders: Order[] = [];
  let page = 1;
  let total = 0;

  for (let guard = 0; guard < 200; guard += 1) {
    const response = await api.get('/orders/', {
      params: { ...params, page, page_size: 100 },
    });
    const data = response.data;

    // Если пагинация отключена — API вернул просто массив
    if (Array.isArray(data)) {
      orders.push(...data);
      total = orders.length;
      break;
    }

    const chunk: Order[] = data.results || [];
    orders.push(...chunk);
    total = data.count ?? orders.length;

    if (!data.next || chunk.length === 0) break;
    page += 1;
  }

  return { orders, total };
}
