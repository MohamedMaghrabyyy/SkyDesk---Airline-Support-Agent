import { useEffect, useRef, useState } from 'react'
import { callApi } from './api.js'
import BookingsPanel from './BookingsPanel.jsx'
import formatText from './formatText.jsx'

// One chat = one conversation_id. The server keeps the chat's memory under
// (customer from the token, conversation_id), so a new ID starts a fresh chat.
const newChatId = () => crypto.randomUUID()

// Same as MAX_MESSAGE_CHARS in api.py. The box stops at this length; the count shows near it.
const MAX_CHARS = 1000
const SHOW_COUNT_FROM = 800

const DECLINE_TEXT = "No, don't make that change."
const CARD_STATUS = {
  confirmed: 'Confirmed.',
  declined: 'Not confirmed.',
  expired: 'This confirmation has expired. Ask SkyDesk again if you still want it.',
}

// A SkyDesk reply that previewed changes comes with a card: the change's exact numbers (from
// the code, not SkyDesk's words) and a Confirm button. Only a click makes the change.
function ConfirmCard({ card, state, busy, onConfirm, onDecline }) {
  return (
    <div className={`confirm-card ${state}`} data-testid="confirm-card" data-state={state}>
      {card.items.map((item, i) => (
        <div key={i} className="confirm-item">
          <p className="confirm-title">{item.title}</p>
          <ul>{item.lines.map((line, j) => <li key={j}>{line}</li>)}</ul>
        </div>
      ))}
      {state === 'open' ? (
        <div className="confirm-actions">
          <button onClick={onConfirm} disabled={busy} data-testid="confirm-button">Confirm</button>
          <button className="secondary" onClick={onDecline} disabled={busy}
                  data-testid="decline-button">No, don&apos;t</button>
        </div>
      ) : (
        <p className="confirm-status" data-testid="confirm-status">{CARD_STATUS[state]}</p>
      )}
    </div>
  )
}

export default function ChatPage({ session, onLogout }) {
  const [chatId, setChatId] = useState(newChatId)
  // [{role: 'customer' | 'skydesk', text, confirmation?, cardState?: open|confirmed|declined|expired}]
  const [messages, setMessages] = useState([])
  const [draft, setDraft] = useState('')
  const [thinking, setThinking] = useState(false)
  const [error, setError] = useState('')
  const [bookings, setBookings] = useState(null)  // {reservations, payment_methods}
  const [changedIds, setChangedIds] = useState(new Set())
  const [bookingsError, setBookingsError] = useState('')
  const [loadingBookings, setLoadingBookings] = useState(true)  // the first load starts at once
  const endRef = useRef(null)
  const inputRef = useRef(null)
  const lastBookings = useRef(null)  // reservation_id -> JSON text, to spot what changed

  // The bookings panel: loaded once at the start and again after every reply, so you can
  // watch a booking change while you chat. Bookings that differ from last time get a badge.
  async function refreshBookings() {
    try {
      const data = await callApi('/reservations', { token: session.token })
      const now = new Map(data.reservations.map((b) => [b.reservation_id, JSON.stringify(b)]))
      const before = lastBookings.current
      setChangedIds(new Set(before
        ? [...now].filter(([id, text]) => before.get(id) !== text).map(([id]) => id)
        : []))
      lastBookings.current = now
      setBookings(data)
      setBookingsError('')
    } catch (e) {
      if (e.status === 401) onLogout('Your login has expired. Please log in again.')
      else setBookingsError('Could not load your bookings.')
    } finally {
      setLoadingBookings(false)
    }
  }

  useEffect(() => {
    refreshBookings()
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages, thinking, error])

  // SkyDesk's reply, with its Confirm card if it previewed a change
  const skydeskMessage = ({ answer, confirmation }) => (
    { role: 'skydesk', text: answer, confirmation, cardState: confirmation ? 'open' : undefined })

  function setCardState(index, cardState) {
    setMessages((old) => old.map((m, i) => (i === index ? { ...m, cardState } : m)))
  }

  function errorText(e) {
    // Our limits (too long, too many messages, chat full, SkyDesk busy) explain themselves;
    // anything else is a bug on our side.
    const explained = [409, 422, 429, 503].includes(e.status) || !e.status
    return explained ? e.message : 'Something went wrong on our side. Please send that again.'
  }

  async function send(event, preset) {
    event?.preventDefault()
    const text = (preset ?? draft).trim()
    if (!text || thinking) return
    // a new message makes any open Confirm card expire (the server forgets it too)
    setMessages((old) => [
      ...old.map((m) => (m.cardState === 'open' ? { ...m, cardState: 'expired' } : m)),
      { role: 'customer', text },
    ])
    if (preset === undefined) setDraft('')
    setError('')
    setThinking(true)
    try {
      const reply = await callApi('/chat', {
        method: 'POST', token: session.token, body: { conversation_id: chatId, message: text },
      })
      setMessages((old) => [...old, skydeskMessage(reply)])
    } catch (e) {
      if (e.status === 401) {
        onLogout('Your login has expired. Please log in again.')  // back to the login page
        return
      }
      setError(errorText(e))
      if (preset === undefined) setDraft((typed) => typed || text)  // give the message back
    } finally {
      setThinking(false)
      inputRef.current?.focus()
    }
    setLoadingBookings(true)
    refreshBookings()  // also after an error: a change may have gone through before it
  }

  async function confirmCard(index, card) {
    if (thinking) return
    setCardState(index, 'confirmed')
    setError('')
    setThinking(true)
    try {
      const reply = await callApi('/confirm', {
        method: 'POST', token: session.token,
        body: { conversation_id: chatId, confirmation_id: card.id },
      })
      setMessages((old) => [...old, skydeskMessage(reply)])
    } catch (e) {
      if (e.status === 401) {
        onLogout('Your login has expired. Please log in again.')
        return
      }
      setCardState(index, e.status === 409 ? 'expired' : 'open')  // 409: nothing was changed
      setError(errorText(e))
    } finally {
      setThinking(false)
      inputRef.current?.focus()
    }
    setLoadingBookings(true)
    refreshBookings()
  }

  function declineCard(index) {
    setCardState(index, 'declined')
    send(null, DECLINE_TEXT)
  }

  function startNewChat() {
    setChatId(newChatId())
    setMessages([])
    setDraft('')
    setError('')
  }

  function onKeyDown(event) {
    // Enter sends, Shift+Enter makes a new line.
    if (event.key === 'Enter' && !event.shiftKey) send(event)
  }

  return (
    <main className="chat-page">
      <header className="topbar">
        <span className="brand"><span className="logo">✈</span> SkyDesk</span>
        <span className="topbar-actions">
          <span className="muted small" data-testid="customer-name">{session.name}</span>
          <button className="secondary" onClick={startNewChat} disabled={thinking}
                  data-testid="new-chat">New chat</button>
          <button className="secondary" onClick={() => onLogout()} data-testid="logout">
            Log out
          </button>
        </span>
      </header>

      <div className="workspace">
      <section className="chat card" aria-label="Chat with SkyDesk">
        <div className="messages" data-testid="chat-messages" aria-live="polite">
          <div className="message skydesk">
            <p>Hi {session.name}, I'm SkyDesk. I can look up, book, change or cancel your
              flights, add bags, and help when a flight went wrong. How can I help?</p>
          </div>
          {messages.map((message, i) => (
            <div key={i} className={`message ${message.role}`} data-testid="message"
                 data-role={message.role}>
              {message.role === 'skydesk' ? formatText(message.text) : <p>{message.text}</p>}
              {message.confirmation && (
                <ConfirmCard card={message.confirmation} state={message.cardState} busy={thinking}
                             onConfirm={() => confirmCard(i, message.confirmation)}
                             onDecline={() => declineCard(i)} />
              )}
            </div>
          ))}
          {thinking && (
            <div className="message skydesk thinking" data-testid="thinking">
              <p>SkyDesk is thinking<span className="dots" aria-hidden="true" /></p>
            </div>
          )}
          {error && <p className="error" role="alert" data-testid="chat-error">{error}</p>}
          <div ref={endRef} />
        </div>

        <form className="composer" onSubmit={send}>
          <textarea
            ref={inputRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value.slice(0, MAX_CHARS))}
            maxLength={MAX_CHARS}
            onKeyDown={onKeyDown}
            placeholder="Type your message…"
            rows={2}
            autoFocus
            aria-label="Your message"
            data-testid="chat-input"
            aria-describedby="char-count"
          />
          {draft.length >= SHOW_COUNT_FROM && (
            <span id="char-count" data-testid="char-count" aria-live="polite"
                  className={`char-count${draft.length >= MAX_CHARS ? ' full' : ''}`}>
              {draft.length}/{MAX_CHARS}
            </span>
          )}
          <button type="submit" disabled={thinking || !draft.trim()} data-testid="send">
            Send
          </button>
        </form>
      </section>
      <BookingsPanel data={bookings} changedIds={changedIds} error={bookingsError}
                     loading={loadingBookings} />
      </div>
    </main>
  )
}
