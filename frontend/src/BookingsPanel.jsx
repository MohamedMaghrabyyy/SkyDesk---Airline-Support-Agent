const CABINS = { basic_economy: 'Basic economy', economy: 'Economy', business: 'Business' }
const SOURCES = { gift_card: 'Gift card', certificate: 'Certificate', credit_card: 'Credit card' }

const money = (amount) => `$${Number(amount).toLocaleString('en-US', { maximumFractionDigits: 2 })}`

// "2024-05-16" -> "May 16". Read as UTC so the visitor's time zone can't shift the day.
const day = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-US',
  { month: 'short', day: 'numeric', timeZone: 'UTC' })

function Booking({ booking, changed }) {
  const state = booking.status === 'cancelled' ? 'Cancelled' : booking.upcoming ? 'Upcoming' : 'Past'
  const people = booking.passengers.length
  return (
    <li className={`booking ${state.toLowerCase()}${changed ? ' changed' : ''}`}
        data-testid={`booking-${booking.reservation_id}`} data-status={booking.status}>
      <div className="booking-top">
        <span className="route">
          {booking.origin} → {booking.destination}
          {booking.trip_type === 'round_trip' && <span className="muted small"> round trip</span>}
        </span>
        <span className="badges">
          {changed && <span className="badge changed-badge">Just changed</span>}
          <span className={`badge state-${state.toLowerCase()}`}>{state}</span>
        </span>
      </div>
      {booking.origin_city && (
        <p className="muted small cities">{booking.origin_city} to {booking.destination_city}</p>
      )}
      <ul className="flights small">
        {booking.flights.map((flight, i) => (
          <li key={i}>
            {day(flight.date)} · {flight.flight_number} · {flight.origin}→{flight.destination}
          </li>
        ))}
      </ul>
      <p className="details small">
        <span className="mono">{booking.reservation_id}</span> · {CABINS[booking.cabin]}
        {' · '}{people} passenger{people === 1 ? '' : 's'}
        {' · '}{booking.total_bags} bag{booking.total_bags === 1 ? '' : 's'}
        {booking.insurance && ' · insured'}
        {' · '}paid <span data-testid="total-paid">{money(booking.total_paid)}</span>
      </p>
    </li>
  )
}

export default function BookingsPanel({ data, changedIds, error, loading }) {
  return (
    <aside className="panel card" aria-label="Your bookings" data-testid="bookings-panel">
      <h2>Your bookings {loading && <span className="muted small">updating…</span>}</h2>
      {error && <p className="error small">{error}</p>}
      {data && data.reservations.length === 0 && (
        <p className="muted small">No bookings yet. Ask SkyDesk to book a flight.</p>
      )}
      {data && (
        <ul className="bookings">
          {data.reservations.map((booking) => (
            <Booking key={booking.reservation_id} booking={booking}
                     changed={changedIds.has(booking.reservation_id)} />
          ))}
        </ul>
      )}
      {data && data.payment_methods.length > 0 && (
        <>
          <h3>Payment methods</h3>
          <ul className="payments small" data-testid="payment-methods">
            {data.payment_methods.map((method) => (
              <li key={method.payment_id} data-testid={`payment-${method.payment_id}`}>
                <span>
                  {SOURCES[method.source] || method.source}
                  {method.last_four && ` ${method.brand ? `(${method.brand}) ` : ''}…${method.last_four}`}
                </span>
                {method.balance != null && <span className="mono">{money(method.balance)}</span>}
              </li>
            ))}
          </ul>
        </>
      )}
    </aside>
  )
}
