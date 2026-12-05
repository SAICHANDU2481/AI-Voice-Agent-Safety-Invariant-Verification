export interface UserInfo {
  id: string;
  username: string;
  email: string;
  role: 'admin' | 'analyst';
}

const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

export function getToken(): string | null {
  return localStorage.getItem('yubi_jwt');
}

export function setAuthSession(token: string, user: UserInfo): void {
  localStorage.setItem('yubi_jwt', token);
  localStorage.setItem('yubi_user', JSON.stringify(user));
}

export function getStoredUser(): UserInfo | null {
  const raw = localStorage.getItem('yubi_user');
  if (!raw) return null;
  try {
    return JSON.parse(raw) as UserInfo;
  } catch {
    return null;
  }
}

export function clearAuthSession(): void {
  localStorage.removeItem('yubi_jwt');
  localStorage.removeItem('yubi_user');
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (resp.status === 401) {
    clearAuthSession();
    window.dispatchEvent(new Event('yubi-auth-expired'));
    throw new Error('Authentication required or expired');
  }
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      msg = errBody.detail || msg;
    } catch {
      // ignore non-json error
    }
    throw new Error(msg);
  }
  return (await resp.json()) as T;
}

export const api = {
  login: (username: string, password: string) =>
    request<{ access_token: string; user: UserInfo }>('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),

  getExecutiveSummary: () => request<any>('/api/v1/analytics/executive'),
  getViolationAnalytics: () => request<any>('/api/v1/analytics/violations'),
  getAgentHealth: () => request<{ agents: any[] }>('/api/v1/analytics/agents'),

  getConversations: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') qs.set(k, String(v));
    });
    return request<any>(`/api/v1/conversations?${qs.toString()}`);
  },

  getConversationDetail: (id: string) => request<any>(`/api/v1/conversations/${id}`),

  ingestConversation: (payload: any) =>
    request<any>('/api/v1/conversations/ingest', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  reviewConversation: (id: string, review_status: string, mark_violations_false_positive: boolean) =>
    request<any>(`/api/v1/conversations/${id}/review`, {
      method: 'POST',
      body: JSON.stringify({ review_status, mark_violations_false_positive }),
    }),

  getInvariants: () => request<{ invariants: any[] }>('/api/v1/invariants'),
  getInvariantHistory: (invariantId?: string) =>
    request<{ history: any[] }>(
      `/api/v1/invariants/history?limit=60${invariantId ? `&invariant_id=${invariantId}` : ''}`
    ),
  runInvariantAudit: () => request<any>('/api/v1/invariants/audit-run', { method: 'POST' }),

  getIncidents: (status?: string) =>
    request<{ incidents: any[] }>(`/api/v1/incidents${status ? `?status=${status}` : ''}`),
  getAlerts: () => request<{ alerts: any[] }>('/api/v1/alerts'),
  acknowledgeIncident: (id: string, notes?: string) =>
    request<any>(`/api/v1/incidents/${id}/acknowledge`, {
      method: 'POST',
      body: JSON.stringify({ notes }),
    }),
  resolveIncident: (id: string, notes?: string) =>
    request<any>(`/api/v1/incidents/${id}/resolve`, {
      method: 'POST',
      body: JSON.stringify({ notes }),
    }),

  getSystemMetrics: () => request<any>('/api/v1/system/metrics'),
  getSystemHealth: () => request<any>('/api/v1/system/health'),
  getSystemConfig: () => request<any>('/api/v1/system/config'),
  updateSystemConfig: (payload: any) =>
    request<any>('/api/v1/system/config', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  getDlq: () => request<{ items: any[] }>('/api/v1/system/dlq'),
};
