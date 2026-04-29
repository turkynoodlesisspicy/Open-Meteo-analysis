const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

function createUrl(path, query = {}) {
  const url = new URL(path, API_BASE_URL)
  Object.entries(query).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') {
      return
    }
    url.searchParams.set(key, String(value))
  })
  return url.toString()
}

async function request(path, query = {}) {
  const response = await fetch(createUrl(path, query), {
    headers: { Accept: 'application/json' },
  })

  let payload = null
  try {
    payload = await response.json()
  } catch {
    payload = null
  }

  if (!response.ok) {
    const detail = payload?.detail
    const detailText = typeof detail === 'string' ? detail : JSON.stringify(detail || payload || {})
    throw new Error(`API ${response.status}: ${detailText}`)
  }

  return payload
}

export function getHistory(params = {}) {
  return request('/api/history', params)
}

export function getMetrics() {
  return request('/api/metrics')
}

export function getPredict(params = {}) {
  return request('/api/predict', params)
}

export { API_BASE_URL }
