// The login token lives in sessionStorage: it survives a page refresh but is gone when the
// tab is closed, so a shared computer doesn't stay logged in.
const KEY = 'skydesk-session'

export function loadSession() {
  try {
    return JSON.parse(sessionStorage.getItem(KEY))
  } catch {
    return null
  }
}

export function saveSession(session) {
  sessionStorage.setItem(KEY, JSON.stringify(session))
}

export function clearSession() {
  sessionStorage.removeItem(KEY)
}
