---
name: compensation
description: Steps for giving a travel certificate as compensation for a cancelled or delayed flight, after the customer asks for it and the facts are checked. Load it only when the customer asks for compensation, a certificate or something for their trouble, because send_certificate refuses to run until this skill is loaded.
---

# Compensation for a cancelled or delayed flight

Compensation is a gesture, not a right, so it's only given when the customer asks and the
facts and rules support it.

## Steps

1. Go on only if the customer asked for compensation. Never offer it or hint at it.
2. Check the facts: get_my_profile (membership), get_reservation (cabin, insurance,
   passengers) and get_flight_status for the flight they mention.
3. Check they qualify: silver or gold members, customers with insurance, or business
   bookings. Anyone else gets a polite no.
4. Cancelled flight: send_certificate with problem "cancelled" ($100 per passenger; the code
   works out the amount).
5. Delayed flight: only if they want to change or cancel that booking. Do that first with
   change-flights or cancel-booking, then send_certificate with problem "delayed" ($50 per
   passenger). Never make or suggest a change just to unlock compensation: the code refuses
   a change that changes nothing.
6. Preview: call send_certificate with confirm=false and tell them the amount. Ask for a
   clear yes, then make the same call with confirm=true.
