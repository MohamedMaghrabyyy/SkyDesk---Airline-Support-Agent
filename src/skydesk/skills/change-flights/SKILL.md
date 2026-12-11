---
name: change-flights
description: Steps for changing an existing booking's flights, dates or cabin (upgrade or downgrade), including moving a flight earlier or later. Load it whenever the customer wants different flights, another date, a nonstop instead of a stopover, or a different cabin, because change_flights refuses to run until this skill is loaded.
---

# Change flights, dates or cabin

Most mistakes in changes come from the wrong date direction, the wrong payment method or
changing something that isn't allowed. Check those before showing the customer anything.

## Steps

1. Find the booking with get_reservation. If they don't know the ID, look through the
   bookings in get_my_profile, compare their dates, and ask if it's still unclear.
2. Check the change is allowed before you search:
   - basic economy flights can't be changed (its cabin can)
   - origin, destination and trip type stay the same
   - the cabin can't change if any flight was already flown
   - one cabin for the whole booking: upgrading just one flight isn't possible, so refuse it
     (a human can't do it either, so don't transfer)
3. Find the new flights with search_flights, for each part of the trip that changes, with any
   time limit in departs_after / departs_before. "Push back", "move back", "delay" and
   "postpone" mean a later date. For "cheapest" or "fastest", take
   cheapest_option_per_cabin or fastest_option. Keep the flights that don't change.
4. Payment: one gift card or credit card, never a certificate. Tell them which method paid
   for the booking (original_payment_method); if they want the original one, use it.
5. Preview: call change_flights with confirm=false, with every flight of the booking in order
   and the cabin (even if it stays the same). Read date_changes first: each "later" or
   "earlier" must match what they asked. If one doesn't, fix the flights and preview again
   before showing anything. Then tell them the flights, dates, cabin and price_difference
   (above 0: charged to the card; below 0: refunded to it).
6. Ask for a clear yes. Then make the same call with confirm=true.
7. If they also want bags, finish this change first and then load add-bags: the free bag
   allowance depends on the cabin, so the order changes what they pay.
