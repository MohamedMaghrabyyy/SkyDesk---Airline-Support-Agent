---
name: book-trip
description: Steps for booking a new trip (one way or round trip) for the logged-in customer, from collecting the details to the confirmed booking ID. Load it whenever the customer wants to book, buy or reserve flights, even if they only ask what a trip would cost, because book_flights refuses to run until this skill is loaded.
---

# Book a trip

A booking can't be undone for free, so get every detail right before the preview, and let the
code do the searching, choosing and money math.

## Steps

1. Call get_my_profile. It has the customer's membership, payment methods and
   saved_passengers, which you'll need below.
2. Collect everything before you search, and ask for whatever is missing in one message:
   - one way or round trip
   - from and to, as airport codes
   - the dates
   - the cabin
   - every passenger's first name, last name and date of birth (take them from the profile or
     saved_passengers when they match; ask for the rest, never guess a date of birth)
   - how many checked bags
   - insurance or not ($30 per passenger; it gives a full refund if they cancel for health or
     weather)
   - how they want to pay
3. Search each direction with search_flights. Pass departs_after / departs_before when they
   gave a time limit, so the code filters by time. For a city with several airports, search each
   airport. For "cheapest" or "fastest", take cheapest_option_per_cabin or fastest_option
   rather than comparing options yourself. Check seats_left covers every passenger.
4. Payment: use only methods from get_my_profile, at most 1 certificate, 1 credit card and
   3 gift cards, with the credit card last so the others are used up first. If they haven't
   said which to use, ask; don't pick for them.
5. Preview: call book_flights with confirm=false. Tell them, from the preview: the flights
   (numbers, dates, times), cabin, passengers, bags (free_bags and paid_bags), insurance, the
   total, and how it is split between the payment methods.
6. Ask for a clear yes. Then make the same call with confirm=true and give them the new
   booking ID. If they change anything instead, preview again with confirm=false.
