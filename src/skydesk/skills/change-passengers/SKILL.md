---
name: change-passengers
description: Steps for changing who flies on an existing booking (names and dates of birth), keeping the same number of passengers. Load it whenever the customer wants to replace, rename or correct a passenger, or asks to add or remove one, because change_passengers refuses to run until this skill is loaded.
---

# Change passengers

Only the details of the passengers can change, never how many there are.

## Steps

1. Call get_reservation and note the passengers, in order.
2. If they want to add or remove a passenger, say that the number of passengers can't
   change, not even by a human agent, so don't transfer. Only offer another option if they
   ask for one.
3. Get each new passenger's first name, last name and date of birth. If it's the customer
   or someone in saved_passengers, take the details from get_my_profile; otherwise ask.
   Build the full list: every passenger, including the ones that stay, in the same order.
4. Preview: call change_passengers with confirm=false and show them the new list.
5. Ask for a clear yes. Then make the same call with confirm=true.
