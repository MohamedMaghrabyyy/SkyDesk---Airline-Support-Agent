import { useState } from 'react'
import LoginPage from './LoginPage.jsx'
import { clearSession, loadSession, saveSession } from './session.js'

export default function App() {
  const [session, setSession] = useState(loadSession)  // {token, name} or null

  function logIn(newSession) {
    saveSession(newSession)
    setSession(newSession)
  }

  function logOut() {
    clearSession()
    setSession(null)
  }

  if (!session) return <LoginPage onLogin={logIn} />

  // The chat page comes in Phase 5 Step 2.
  return (
    <main className="page narrow">
      <header className="brand"><span className="logo">✈</span> SkyDesk</header>
      <section className="card" data-testid="logged-in">
        <h1>Hi {session.name}, you're logged in.</h1>
        <p className="muted">The chat with SkyDesk comes next.</p>
        <button className="secondary" onClick={logOut} data-testid="logout">Log out</button>
      </section>
    </main>
  )
}
