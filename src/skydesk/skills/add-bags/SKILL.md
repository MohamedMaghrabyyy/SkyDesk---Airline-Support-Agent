---
name: add-bags
description: Steps for adding checked bags to an existing booking, with the free allowance and fee worked out by code. Load it whenever the customer wants more checked bags or asks what extra bags would cost, because add_bags refuses to run until this skill is loaded.
---

# Add checked bags

The fee depends on the membership and the cabin, so the code works it out; your job is the
right total, the right order and the right payment method.

## Steps

1. Call get_reservation and note total_bags (bags now) and free_bags (the allowance).
2. If they also want a cabin change, finish that first with change-flights. The allowance
   depends on the cabin, so adding bags before an upgrade can charge for bags that would
   have been free.
3. Work out the total_bags argument: the new total, which is the bags now plus the bags to
   add. Bags can only be added, never removed. Add only what they asked for.
4. Payment: one gift card or credit card, never a certificate. Tell them which method paid
   for the booking (original_payment_method); if they want the original one, use it.
5. Preview: call add_bags with confirm=false. Tell them the new total, how many bags are paid
   (new_paid_bags) and the fee.
6. Ask for a clear yes. Then make the same call with confirm=true.
