import type {
  EventDetail,
  EventSummary,
  TagWithCount,
} from "./types";

// 服务端渲染时走 docker 内部地址，浏览器侧走公开地址
const BASE_URL =
  process.env.INTERNAL_API_BASE_URL ||
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  "http://localhost:8000";

async function get<T>(path: string, revalidate = 300): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    next: { revalidate },
  });
  if (!res.ok) {
    throw new Error(`API ${path} 请求失败: ${res.status}`);
  }
  return res.json() as Promise<T>;
}

async function safeGet<T>(path: string, fallback: T, revalidate = 300): Promise<T> {
  try {
    return await get<T>(path, revalidate);
  } catch {
    return fallback;
  }
}

export const api = {
  today: (limit = 12) =>
    safeGet<EventSummary[]>(`/api/events/today?limit=${limit}`, []),
  trending: (limit = 10) =>
    safeGet<EventSummary[]>(`/api/events/trending?limit=${limit}`, []),
  latest: (limit = 24) =>
    safeGet<EventSummary[]>(`/api/events/latest?limit=${limit}`, []),
  detail: (slug: string) =>
    get<EventDetail>(`/api/events/${slug}`, 300),
  byTag: (slug: string, limit = 40) =>
    safeGet<EventSummary[]>(`/api/events/by-tag/${slug}?limit=${limit}`, []),
  tags: (kind?: string) =>
    safeGet<TagWithCount[]>(
      `/api/tags${kind ? `?kind=${kind}` : ""}`,
      [],
    ),
  search: (q: string, limit = 40) =>
    safeGet<EventSummary[]>(
      `/api/search?q=${encodeURIComponent(q)}&limit=${limit}`,
      [],
    ),
};
