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

  return (
    <div className="app">
      <p className="demo-banner" role="note" data-testid="demo-banner">
        Demo project with a fake airline. It's May 15, 2024 in here, and nothing is real.
      </p>
      {session
        ? <ChatPage session={session} onLogout={logOut} />
        : <LoginPage onLogin={logIn} notice={notice} />}
    </div>
  )
}
