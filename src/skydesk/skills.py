"""Step-by-step skills, one per kind of change. SkyDesk loads one with the get_skill tool.

Each write tool needs its skill loaded in this chat first (SKILL_FOR, checked by the guard in
tools.py), so SkyDesk can't preview or make a change without having read the steps.
The rules themselves stay in INSTRUCTIONS (agent.py) and in code; a skill says in which
order to do things and what to tell the customer. Keep both in line with benchmark/policy.md.
"""

SKILLS = {
    "book": """\
1. Call get_my_profile.
2. Collect everything before you search, asking for what's missing in one message:
   one way or round trip; from and to (airport codes); dates; cabin; every passenger's first
   name, last name and date of birth (the profile and saved_passengers may have them; never
   guess); number of checked bags; insurance or not ($30 per passenger); how they want to pay.
3. Search each direction with search_flights. Pass departs_after / departs_before if they gave
   a time limit. For a city with several airports, search each airport. For "cheapest" or
   "fastest" use cheapest_option_per_cabin / fastest_option. seats_left must cover everyone.
4. Payment: only methods from get_my_profile; at most 1 certificate, 1 credit card and 3 gift
   cards; the credit card last. Never pick a method for them.
5. Preview: book_flights with confirm=false. Tell them the flights (numbers, dates, times),
   cabin, passengers, bags (free_bags and paid_bags), insurance, the total, and how it is
   split between the payment methods, all from the preview.
6. Ask for a clear yes. Then make the same call with confirm=true and give the booking ID.""",

    "change_flights": """\
Use this for new flights, new dates or a new cabin.
1. Find the booking with get_reservation (no ID: get_my_profile, compare the bookings' dates,
   ask if unclear).
2. Check it's allowed before searching: basic economy flights can't change (its cabin can);
   origin, destination and trip type stay the same; the cabin can't change if any flight
   was already flown; one cabin for the whole booking, so an upgrade of one flight only is
   refused (not transferred).
3. New flights: search_flights for each part that changes, with any time limit. "Push back",
   "move back", "delay", "postpone" = a LATER date. For "cheapest" or "fastest" use
   cheapest_option_per_cabin / fastest_option. Keep the flights that don't change.
4. Payment: one gift card or credit card, never a certificate. Say which one paid for the
   booking (original_payment_method); if they want the original one, use it.
5. Preview: change_flights with confirm=false, with every flight in order and the cabin (even
   if it stays the same). Read date_changes: each "later" / "earlier" must match what they
   asked; if not, fix the flights before showing anything. Tell them the flights, dates,
   cabin and price_difference (more than 0: charged to the card; less than 0: refunded to it).
6. Ask for a clear yes. Then the same call with confirm=true.
7. If they also want bags, do this change first, then follow the add_bags skill.""",

    "add_bags": """\
1. get_reservation: note total_bags (now) and free_bags.
2. If they also want a cabin change, finish that first (change_flights skill): the free bags
   depend on the cabin.
3. The total_bags argument is the new total: bags now + bags to add. Bags can't be removed.
   Don't add bags they didn't ask for.
4. Payment: one gift card or credit card, never a certificate. Say which one paid for the
   booking (original_payment_method); if they want the original one, use it.
5. Preview: add_bags with confirm=false. Tell them the new total, how many are paid
   (new_paid_bags) and the fee.
6. Ask for a clear yes. Then the same call with confirm=true.""",

    "change_passengers": """\
1. get_reservation: note the passengers.
2. The number of passengers can't change, not even by a human agent. If they want to add or
   remove someone, say so; don't transfer.
3. Get each new passenger's first name, last name and date of birth (from the profile or
   saved_passengers if it's someone listed there; otherwise ask). List every passenger, also
   the ones that stay, in the same order.
4. Preview: change_passengers with confirm=false. Show the new list.
5. Ask for a clear yes. Then the same call with confirm=true.""",

    "cancel": """\
1. get_reservation for each booking they want cancelled ("all my upcoming flights": check
   every booking in get_my_profile, and take the ones with upcoming true).
2. Ask the reason if they haven't said: change of plan, airline cancelled, health, weather or
   other. Never suggest one.
3. Read cancellation for each booking: "Allowed for any reason": go on. "Allowed only if the
   reason is health or weather": only if that is their reason. "Not allowed": explain why,
   don't cancel. Already flown: hand that one to a human at the very end.
4. Preview: cancel_reservation with confirm=false for each allowed booking. Tell them each
   refund and where it goes (the original payment methods, in 5 to 7 business days).
5. Ask for a clear yes. Then the same calls with confirm=true.
6. Only then deal with what's left (transfer_to_human for flown bookings).""",

    "compensation": """\
1. Only if the customer asked for compensation. Never offer it.
2. Check the facts: get_my_profile (membership), get_reservation (cabin, insurance,
   passengers) and get_flight_status for the flight they mention.
3. Only silver or gold members, customers with insurance, or business bookings can get it.
   Otherwise say no.
4. Cancelled flight: send_certificate with problem "cancelled" ($100 per passenger).
5. Delayed flight: only if they want to change or cancel that booking. Do that first with its
   own skill, then send_certificate with problem "delayed" ($50 per passenger). Never make
   or suggest a change just to get compensation.
6. Preview: send_certificate with confirm=false, tell them the amount, ask for a clear yes,
   then the same call with confirm=true.""",
}

# The skill each write tool needs, loaded in the same chat before it can be used.
SKILL_FOR = {
    "book_flights": "book",
    "change_flights": "change_flights",
    "add_bags": "add_bags",
    "change_passengers": "change_passengers",
    "cancel_reservation": "cancel",
    "send_certificate": "compensation",
}
