// Every call to the SkyDesk API goes through here.
// The API address comes from VITE_API_URL (set it when deploying); locally it's port 8000.
const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

export async function callApi(path, { method = 'GET', body, token } = {}) {
  const headers = {}
  if (body) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`
  let response
  try {
    response = await fetch(API_URL + path, {
      method, headers, body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new Error('Could not reach SkyDesk. Please try again in a moment.')
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    // FastAPI sends {detail: "text"} for our own errors and {detail: [...]} when a field
    // has the wrong format (e.g. no date of birth).
    const message = typeof data.detail === 'string' ? data.detail : 'Please check the form.'
    const error = new Error(message)
    error.status = response.status
    throw error
  }
  return data
}
