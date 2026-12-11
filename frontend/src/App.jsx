import { useState } from 'react'
import ChatPage from './ChatPage.jsx'
import LoginPage from './LoginPage.jsx'
import { clearSession, loadSession, saveSession } from './session.js'

export default function App() {
  const [session, setSession] = useState(loadSession)  // {token, name} or null
  const [notice, setNotice] = useState('')  // e.g. "Your login has expired"

  function logIn(newSession) {
    saveSession(newSession)
    setSession(newSession)
    setNotice('')
  }

  function logOut(message = '') {
    clearSession()
    setSession(null)
    setNotice(message)
  }

  if (!session) return <LoginPage onLogin={logIn} notice={notice} />
  return <ChatPage session={session} onLogout={logOut} />
}
