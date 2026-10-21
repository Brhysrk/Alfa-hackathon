const BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export async function request(path, { token, body, method = 'GET' } = {}) {
  const response = await fetch(`${BASE}${path}`, {
    method,
    headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(body ? { 'Content-Type': 'application/json' } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    const message = Array.isArray(detail) ? detail.map(e => `${e.loc.at(-1)}: ${e.msg}`).join('; ') : detail;
    throw Object.assign(new Error(message || 'Не удалось выполнить запрос'), { status: response.status });
  }
  return data;
}
