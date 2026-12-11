---
name: cancel-booking
description: Steps for cancelling one or more whole bookings, with the cancellation rule and refund worked out by code. Load it whenever the customer wants to cancel a booking or all their upcoming flights, or asks whether they can get a refund for cancelling, because cancel_reservation refuses to run until this skill is loaded.
---

# Cancel a booking

Whether a booking can be cancelled depends on its reason, cabin, insurance and age; the code
has already worked that out in the cancellation field, so read it rather than deciding
yourself.

## Steps

1. Call get_reservation for each booking they want cancelled. For "all my upcoming flights",
   check every booking in get_my_profile and take the ones with upcoming true.
2. Ask for the reason if they haven't given one: change of plan, airline cancelled, health,
   weather or other. Use their own words; never suggest a reason, because the reason decides
   whether they get a refund.
3. Read cancellation for each booking:
   - "Allowed for any reason": go on.
   - "Allowed only if the reason is health or weather": go on only if that is their reason.
   - "Not allowed": explain why in plain words and don't cancel it.
   - "Not possible here: part of this trip was already flown": keep it for a human agent at
     the very end.
4. Preview: call cancel_reservation with confirm=false for each allowed booking. Tell them
   each refund and where it goes: the original payment methods, in 5 to 7 business days.
5. Ask for a clear yes. Then make the same calls with confirm=true.
6. Only after that, hand anything left (flown bookings) to a human with transfer_to_human, so
   the transfer doesn't cut off the cancellations they asked for.
