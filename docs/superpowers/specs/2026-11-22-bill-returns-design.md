# Bill Returns (Return / Exchange) — Design

**Date:** 2026-11-22
**Status:** Draft, awaiting approval

## Intent

A patient sometimes buys medicine and later brings some of it back. Staff need to take the item back
into stock, give the money back (Cash or UPI), and do it in a way that every place that counts money
or stock — the bill itself, stock per clinic, Daily Summary, Status reports — stays correct per
clinic. Often the patient returns one item and buys others in the same trip; then it must be one bill
that clearly shows what came back, what was bought, and the balance: **we pay them** or **they pay
us**, and in which mode.

## Goals

- **Returns tab** on the Billing page: search a patient by name or phone (walk-in bills by walk-in
  name), see their bills and the items on each, select items still inside the return window, pick how
  many, press **Return**.
- **Return opens the New Bill tab** pre-filled with those items as return lines. Staff can create the
  bill as a pure refund, or add new purchases and create one combined bill.
- **Return window setting** (e.g. 10 or 20 days), changeable any time; items bought longer ago can't
  be returned.
- **Return anywhere:** a return can be made at any clinic, not only where the item was bought.
- **Clear printed bill:** returned items, new items, and the balance with direction and mode.
- **Correct numbers everywhere,** per clinic: stock quantities, Daily Summary, Status revenue, bill
  history.

## Non-goals

- Returning things that were never billed (no free-form returns — every return starts from a bill line).
- Returning visit fees (already handled by the existing visit refund flow).
- Changing the original bill. It stays exactly as it was printed.
- Credit notes / store credit carried to a later visit.

## Anti-goals (failure even if it "works")

- Refunding more than was paid for an item, or returning more units than were sold (including across
  several partial returns).
- Revenue or till totals that silently ignore returns (overstated money), or stock that comes back at
  the wrong clinic.
- A refund that doesn't show up on the day and clinic it was paid out.

## Decisions made with the user

1. **Every return starts from the original bill** (approach A in conversation). Refund price = what
   was actually paid for that line.
2. **Returns are negative lines on a normal bill** (storage approach A). One transaction = one bill:
   its total is purchases − returns, and may be negative (we pay out).
3. **Return anywhere** (stock option 2): returned stock goes **straight into the stock of the clinic
   doing the return**, as the same batch (same batch no / expiry / MRP / purchase rate / purchase
   invoice) — merged into an identical batch already there, else a new copy of the batch, like a
   stock transfer creates. **No transfer slip** is recorded (nothing travelled). When returned at the
   clinic that sold it, stock goes back into the original batch(es).
4. **Money follows the till:** the refund is paid from the clinic doing the return (the new bill's
   clinic). Clinic A keeps its sale; Clinic B shows the refund.
5. **Return window** in settings, changeable (example values 10 / 20 days).

## Approaches considered

- **Returns stored as negative lines on a normal bill (chosen).** One bill per transaction; existing
  reports that sum bill totals / line values net out returns automatically. Cost: everything that
  assumes positive bill lines/totals (print, history, Daily Summary, payment validation) must handle
  negatives.
- **Separate return-note record.** Bills untouched, but an exchange becomes two documents, and every
  report must learn to read and subtract a second source or it overstates revenue. Rejected.
- **Edit the original bill.** Loses what was actually sold/printed. Rejected.
- **Stock via automatic transfer A→B.** Reuses transfer code but records transfers nobody made and
  makes A's history show stock in-and-out. Rejected in favour of decision 3.

## Design

### Data

- **`BillItem`** gains `returned_from_item_id` (nullable FK → `bill_items.id`). A return line has
  **negative** `quantity` and **negative** `total_value`, in the **same unit as the original sale**
  (tablets stay tablets, packs stay packs — the existing `|ea` / `|packs` unit suffix is kept), and
  copies the original line's snapshot (name, batch no, expiry, MRP, GST).
  - Already returned for an original line = −Σ quantity of lines pointing to it.
  - Returnable = original quantity − already returned.
- **`Bill`**: `total_amount`, `cash_amount`, `upi_amount` may be **negative** (money paid out). No new
  required columns; the builder may add a convenience column (e.g. returns total) if it simplifies
  print/summary, as long as it's derived at creation.
- **Server-side setting `return_window_days`** (builder's call: small key/value settings table, since
  existing clinic settings live in browser localStorage and can't be enforced). Default **10**. Edited
  by admin in Admin → Settings. Readable by all logged-in users (the Returns tab shows it).

### Refund price per returned unit

Line's paid price = `total_value / quantity` of the original line, minus that line's share of the
original bill's discount:
- percent discount → same %;
- flat discount → share proportional to `line total_value / bill subtotal`.
A visit-fee refund folded into the original bill (`visit_refund_applied`) is **not** a discount and
does not reduce item refund prices.

### Returns tab (Billing page)

- Third tab next to **New Bill** / **History**: **Returns**.
- Search by patient name or phone; walk-in bills match on walk-in name. Results grouped by bill: date,
  invoice no, clinic, total, days since purchase.
- Each item shows sold qty + unit, already returned, returnable qty. Selectable only when inside the
  window and returnable qty > 0; otherwise greyed with the reason ("Return window over — bought 14
  days ago", "Already returned").
- Pick quantity (1 … returnable) per selected item. Items from several bills **of the same patient**
  can be combined; selecting items from different patients is not allowed.
- **Return** → switches to **New Bill** with the patient pre-selected (or walk-in name) and the
  selected items as return lines.

### New Bill tab with return lines

- Return lines appear in their own "Returned" group in the items table: name, original invoice no,
  qty (editable down, never above returnable), amount shown negative. Removable.
- Staff may add new purchases as usual.
- **Bill discount applies to new purchases only**, never to return lines (builder's default; return
  lines already carry their own net price).
- Right panel totals: Purchases subtotal, Returns −X, Discount, **Total**.
  - Total ≥ 0 → existing **Cash paid / UPI paid** fields ("Patient pays ₹X").
  - Total < 0 → fields become **Refund cash / Refund UPI** ("Refund to patient ₹X"), same ±₹1 match
    rule, split allowed.
- Clinic = the existing clinic selector on the bill; returned stock lands there (decision 3).
- **Create Bill** creates one bill.

### Backend: creating a bill with return lines

`POST /api/billing` accepts return lines (e.g. `{returned_from_item_id, quantity}`), and validates
server-side, inside the same transaction:
- original line exists, belongs to a bill of the same patient/walk-in as the new bill;
- original bill's date is within `return_window_days` (IST dates);
- quantity ≤ returnable (lock the original line's returns to prevent double-returning in parallel);
- refund amount is computed on the server from the original line (client value ignored).

Stock restore:
- Use the original sale's per-batch takes (the `InventoryHistory` SALE rows with `bill_id` = original
  bill and that product) to know which batches the units came from. Restore in reverse order of
  taking (last batch taken first) — builder's call.
- Convert to stored units (packs) using the shared pack multiplier when the sale was in tablets.
- Same clinic → add back to those original batches. Different clinic → merge into an identical batch
  at the returning clinic or create a copy (`initial_quantity = 0`, like a transfer copy), never a
  transfer record.
- One `InventoryHistory` row per batch credited: type **RETURN** (already a documented type), linked
  to the new bill, note e.g. "Returned on bill X (sold on bill Y at Clinic A)".

Payment validation: `|cash + upi − total| ≤ 1`; when total < 0 both amounts must be ≤ 0, when total
≥ 0 both ≥ 0 (no mixing pay-in and pay-out on one bill). `payment_type` label still derived from which
amounts are non-zero.

### Printed bill (InvoicePrint, 80mm receipt)

Same receipt style. Additions:

```
------------------------------------------
QTY × MRP                           AMOUNT
------------------------------------------
1. DOLO 650
   ...                     2 × 30.00   60.00
------------------------------------------
RETURNED (BILL 201126-ABC-123)
1. CROCIN ADVANCE
   ...                    -1 × 45.00  -45.00
------------------------------------------
SUBTOTAL                             60.00
RETURNS                             -45.00
------------------------------------------
NET TOTAL                          ₹ 15.00
------------------------------------------
```

and for a refund:

```
NET TOTAL                         ₹ -45.00
REFUNDED TO PATIENT : ₹45.00 (CASH)
```

- `PAYMENT MODE` stays for pay-in bills; refund bills print the refund line instead (split shows both
  parts).
- "PAID IN FULL" logic must handle negative totals (e.g. "REFUNDED IN FULL").
- Discount line (unlabelled `-amount`, per clinic policy) still only reflects the purchase discount.

### Daily Summary

- Bills count on **the day and clinic they were created**.
- Fix: patient bills **not linked to any of that day's visits** (returns, and any other unlinked
  patient bill) are listed as their own rows (like walk-in rows) so nothing is dropped.
- Negative cash/UPI amounts net out of Billing Cash / Billing UPI and Total automatically via the
  existing `add()`; rows show refunds in red with a "Return" tag.
- Summary card gains an informational **Returns** line (refunded per mode) for reconciliation, not
  added to Total twice.

### Status / reports

- Medicine revenue sums `BillItem.total_value` → nets out returns already; verify per location and per
  period (returns count in the period they happened).
- "Today by payment type" sums `Bill.total_amount` → nets already; verify.
- Stock value is computed from batches → correct once stock is restored.

### Bill History

- Negative totals display correctly (red, "Return" / "Exchange" tag).
- Payment-type filter changes from `> 0` to `!= 0` so refund bills appear under CASH/UPI.
- Bill detail / reprint shows return lines and the original invoice numbers.

### Deleting bills (admin)

- An original bill that has returns against it **cannot be deleted** (clear error) until those return
  bills are deleted.
- Deleting a bill that contains return lines reverses its stock effects exactly (take the returned
  units back out of the batches its RETURN history rows credited), and frees the returned quantity
  again.

## Constraints

- Stock is stored per pack (`InventoryBatch.quantity`); bill lines are in the billed unit.
- IST for all dates (`get_ist_now()`); window measured in IST calendar days.
- All money/stock records stay clinic-scoped (`location_id`).
- Existing receipt rules (inline CSS, Roboto Mono, 80mm) unchanged.

## Calls made in the design (not discussed — check these)

- **Who can do returns:** everyone who can bill (frontdesk, doctor, admin). Only **admin** changes the
  return window.
- **Window boundary:** inclusive — with 10 days, a bill from 10 days ago (IST date) can still be
  returned; 11 days can't.
- **Default window:** 10 days.
- **Walk-in bills:** a walk-in's items are returned on a walk-in bill with the same walk-in name; a
  registered patient's items on a bill for that patient.
- **Expired items** can still be returned (inside the window); they go back to stock as the same
  batch, so the existing expiry alerts flag them.
- **Old bills** (created before this feature) can be returned if inside the window — their per-batch
  sale history already exists.
- **Visit-fee refund block** on the New Bill tab keeps working alongside return lines; the two don't
  interact (visit refunds are not item returns).

## Left to the builder

- Exact settings storage table/endpoint shape.
- Exact API shapes for the Returns search (e.g. `GET /api/billing/returnable?q=`).
- Order of batch restoration for partial returns (proposed: reverse of taking order).
- Whether to add a derived returns-total column on `Bill`.
- UI details within the tab, following existing Billing page patterns.
