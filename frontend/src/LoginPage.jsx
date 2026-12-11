import { useEffect, useState } from 'react'
import { callApi } from './api.js'

const EMPTY_FORM = { first_name: '', last_name: '', email: '', dob: '', password: '' }

export default function LoginPage({ onLogin, notice }) {
  const [demos, setDemos] = useState([])
  const [mode, setMode] = useState('signup')  // 'signup' or 'login'
  const [form, setForm] = useState(EMPTY_FORM)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    callApi('/demo-customers').then(setDemos).catch((e) => setError(e.message))
  }, [])

  async function run(path, body) {
    setBusy(true)
    setError('')
    try {
      const { token, name } = await callApi(path, { method: 'POST', body })
      onLogin({ token, name })
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  function submit(event) {
    event.preventDefault()
    if (mode === 'login') run('/login', { email: form.email, password: form.password })
    else run('/signup', form)
  }

  const field = (name) => ({
    name, value: form[name], required: true, disabled: busy,
    onChange: (e) => setForm({ ...form, [name]: e.target.value }),
  })

  return (
    <main className="page">
      <header className="brand"><span className="logo">✈</span> SkyDesk</header>
      <p className="intro">
        Chat with SkyDesk, the support agent of a made-up airline. It can look up, book, change
        and cancel flights, and it follows the airline's rules.
      </p>

      {notice && <p className="notice" role="status" data-testid="login-notice">{notice}</p>}

      <div className="columns">
        <section className="card">
          <h2>Try a demo customer</h2>
          <p className="muted">No password needed. They already have bookings.</p>
          <ul className="demos">
            {demos.map((demo) => (
              <li key={demo.user_id}>
                <button
                  className="demo"
                  disabled={busy}
                  onClick={() => run('/demo-login', { user_id: demo.user_id })}
                  data-testid={`demo-${demo.user_id}`}
                >
                  <span className="demo-name">{demo.name}</span>
                  <span className="badge">{demo.membership}</span>
                </button>
                <p className="hint"><strong>Try:</strong> {demo.try}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="card">
          <div className="tabs" role="tablist">
            <button role="tab" aria-selected={mode === 'signup'}
                    onClick={() => { setMode('signup'); setError('') }}
                    data-testid="tab-signup">Sign up</button>
            <button role="tab" aria-selected={mode === 'login'}
                    onClick={() => { setMode('login'); setError('') }}
                    data-testid="tab-login">Log in</button>
          </div>
          <p className="notice">
            Demo only: use a made-up email and password. Accounts are deleted every day.
          </p>
          <form onSubmit={submit} data-testid={`${mode}-form`}>
            {mode === 'signup' && (
              <div className="row">
                <label>First name<input {...field('first_name')} autoComplete="off" /></label>
                <label>Last name<input {...field('last_name')} autoComplete="off" /></label>
              </div>
            )}
            <label>Email<input type="email" {...field('email')} autoComplete="off" /></label>
            {mode === 'signup' && (
              <label>Date of birth<input type="date" {...field('dob')} /></label>
            )}
            <label>
              Password
              <input type="password" minLength={mode === 'signup' ? 8 : undefined}
                     maxLength={100} {...field('password')}
                     autoComplete={mode === 'signup' ? 'new-password' : 'current-password'} />
            </label>
            {mode === 'signup' && <p className="muted small">8 to 100 characters.</p>}
            <button type="submit" disabled={busy} data-testid="submit">
              {busy ? 'One moment…' : mode === 'signup' ? 'Create account' : 'Log in'}
            </button>
          </form>
          {mode === 'signup' && (
            <p className="muted small">New accounts start with no bookings, a fake credit card
              and a $500 gift card, so you can book a flight.</p>
          )}
        </section>
      </div>

      {error && <p className="error" role="alert" data-testid="error">{error}</p>}
    </main>
  )
}
