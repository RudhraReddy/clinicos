# Bill Returns Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let staff take items back from an earlier bill (at any clinic), restock them, refund or settle the balance on one bill, and have stock, prints, Daily Summary and reports reflect it per clinic.

**Architecture:** Return lines are negative `BillItem`s on an ordinary `Bill`, each pointing at the original line via `returned_from_item_id`. A server-side `return_window_days` setting gates eligibility. A new `routes/returns.py` holds the return rules (paid price, returnable qty, stock restore) and the Returns search endpoint; `create_bill` calls it. Frontend adds a Returns tab that hands selected lines to the New Bill tab.

**Tech Stack:** Flask + SQLAlchemy 2 (PostgreSQL), Next.js 16 / React / Tailwind / shadcn.

**Spec:** `docs/superpowers/specs/2026-11-22-bill-returns-design.md`

## Global Constraints

- Project rule: **do not `git commit`** at the end of tasks — leave changes in the working tree; the user says "commit" when ready (then bump `frontend/package.json` minor version, no Co-Authored-By line).
- Timestamps/dates in IST via `get_ist_now()`; never `datetime.utcnow()`.
- Stock (`InventoryBatch.quantity`) is in packs; bill lines are in the billed unit (`|ea` tablets or `|packs` suffix on `BillItem.batch_number`); convert with `utils.pack_multiplier(pack_size)`.
- Schema changes go in `_apply_migrations` (`Backend_db/app.py`) as idempotent SQL; new tables via `db.create_all()`.
- All API calls from the frontend go through `frontend/lib/api.ts`; money shown with `formatINR` (`frontend/lib/utils.ts`).
- Receipt (`InvoicePrint.tsx`) stays 100% inline CSS, Roboto Mono, 80mm.
- Return window default **10** days, **inclusive** (bill dated exactly N IST days ago is returnable).
- Refund price per unit = original line `total_value / quantity`, reduced by the original bill's discount share (percent → same %, flat → `line total / bill subtotal × flat`). `visit_refund_applied` does not reduce it.
- New bill's discount applies to purchases only, never to return lines.
- Payment: `|cash + upi − total| ≤ 1`; total < 0 ⇒ cash ≤ 0 and upi ≤ 0; total ≥ 0 ⇒ both ≥ 0.
- Returned stock lands at the **new bill's clinic**; same clinic → original batch(es); other clinic → identical batch there or a copy with `initial_quantity = 0`. Never a `StockTransfer`.
- Every stock credit writes `InventoryHistory(type='RETURN', bill_id=<new bill>)`.

## Review Focus

- Two return bills racing for the same original line (double return) — second must fail with "only N left to return". Test in Task 3 (`returnable_respects_earlier_returns`).
- Return in tablets of an item sold in tablets with pack size "10's pack" restores `qty/10` packs, not `qty`. Test in Task 3 (`tablet_return_restores_fraction_of_pack`).
- Mixing return lines from two different patients' bills, or a patient's line on a walk-in bill — rejected. Test in Task 3 (`rejects_other_patients_line`).
- Pure refund bill (no purchases) with UPI refund: `items_used` empty must be accepted, totals negative. Test in Task 3 (`pure_refund_bill`).
- Daily Summary for a return bill whose patient has no visit that day — must appear as a row and net the till. Test in Task 6 (`unlinked_patient_bill_row`).

---

### Task 1: Server-side return window setting

**Files:**
- Modify: `Backend_db/models.py` (new `AppSetting`)
- Create: `Backend_db/routes/app_settings.py`; register in `Backend_db/routes/__init__.py`
- Modify: `frontend/lib/api.ts`, `frontend/app/admin/page.tsx` (Settings tab, next to "Expiry Reminder (months)" ~line 912)
- Test: `Backend_db/scripts/test_returns.py` (new; plain `requests` + `jwt` script with a `check(cond, msg)` helper and minted JWTs like CLAUDE.md "Manual / Browser Testing"; runs against `http://127.0.0.1:5000`)

**Interfaces:**
- Produces: model `AppSetting(key: str PK(50), value: str)`; `get_return_window_days() -> int` in `routes/app_settings.py` (default 10); `GET /api/settings/app` → `{return_window_days: int}` (`@require_auth`); `PATCH /api/settings/app` body `{return_window_days: int 1..365}` (`@require_auth` + `@require_admin`) → same shape. `api.getAppSettings()`, `api.updateAppSettings({return_window_days})`.

- [ ] **Step 1: Write tests** `window_default_is_10` (GET → 10), `admin_can_set_window` (PATCH 20 → GET 20, then restore 10), `frontdesk_cannot_set_window` (403), `window_rejects_out_of_range` (0 and 366 → 400).
- [ ] **Step 2: Run** `cd Backend_db && source venv/bin/activate && python scripts/test_returns.py` — expect FAILs (404).
- [ ] **Step 3: Implement** model, helper, routes; Admin Settings card "Return window (days)" number input saving via `updateAppSettings`.
- [ ] **Step 4: Run** the script — Task 1 checks PASS.

### Task 2: Return rules + Returns search endpoint

**Files:**
- Modify: `Backend_db/models.py` (`BillItem.returned_from_item_id`), `Backend_db/app.py` migration
- Create: `Backend_db/routes/returns.py` (blueprint `returns`, registered)
- Test: `Backend_db/scripts/test_returns.py`

**Interfaces:**
- Consumes: `get_return_window_days()`.
- Produces (in `routes/returns.py`):
  - `bill_item_unit(item: BillItem) -> str` — `'ea'` or `'packs'` from the batch_number suffix (default `'ea'`).
  - `paid_unit_price(item: BillItem, bill: Bill) -> Decimal` — per spec formula, rounded to 2dp.
  - `returned_quantity(item_id: int) -> Decimal` — positive sum of `-quantity` over lines with `returned_from_item_id == item_id`.
  - `bill_age_days(bill: Bill, today: date) -> int` — IST date difference.
  - `GET /api/billing/returnable?q=<text>` (`@require_auth`), q ≥ 2 chars; matches patient name/phone (ILIKE) and walk-in name; bills newest first, max 50 → `{window_days, bills: [{invoice_id, created_at, days_ago, within_window, location_id, location_name, patient_id, patient_name, phone_number, walk_in_name, items: [{bill_item_id, product_id, item_name, unit, pack_size, sold_qty, returned_qty, returnable_qty, unit_price, mrp}]}]}`. Return lines themselves (negative) are excluded from `items`; bills consisting only of return lines are excluded.
- Migration: `ALTER TABLE bill_items ADD COLUMN IF NOT EXISTS returned_from_item_id INTEGER REFERENCES bill_items(id)`.

- [ ] **Step 1: Write tests** (create fixture bills through `POST /api/billing` at a known clinic): `search_by_phone_finds_bill`, `paid_price_percent_discount` (MRP 100 ×2, 10% off → unit_price 90), `paid_price_flat_discount` (lines 100+300, flat 40 → unit prices 90 and 270 per unit for qty 1 each), `old_bill_outside_window` (backdate a bill's `created_at` 11 days via DB → `within_window` false; 10 days → true).
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** migration, model column, helpers, endpoint.
- [ ] **Step 4: Run** — PASS.

### Task 3: Creating a bill with return lines (stock + money)

**Files:**
- Modify: `Backend_db/routes/billing.py` (`create_bill`), `Backend_db/routes/returns.py`
- Test: `Backend_db/scripts/test_returns.py`

**Interfaces:**
- Consumes: Task 2 helpers.
- Produces:
  - `POST /api/billing` accepts `return_items: [{bill_item_id: int, qty: number}]` (qty in the original line's unit, > 0). `items_used` may be empty when `return_items` is non-empty. Response unchanged plus `returns_total: number` (positive amount refunded for return lines).
  - `restore_returned_stock(original: BillItem, original_bill: Bill, stock_qty: Decimal, to_location_id: int, new_bill_id: str, user: dict) -> int` in `returns.py` — returns the batch id credited first (stored as the return line's `batch_id`).
- Rules (all inside the existing transaction; any failure → rollback + 400 with a clear message):
  - original line exists, is not itself a return line, its bill belongs to the same `patient_id` as the new bill (or, for walk-ins, same `walk_in_name` case-insensitive and both walk-in);
  - `bill_age_days ≤ window`;
  - lock the original `BillItem` row (`with_for_update`) then `qty ≤ sold − returned_quantity` (message: "`<item>`: only N left to return");
  - return line: `quantity = -qty`, `total_value = -(qty × paid_unit_price)`, copy `item_name/mrp/gst_rate/expiry_date/product_id/batch_number` from original, `returned_from_item_id = original.id`;
  - subtotal/discount computed over purchase lines only; `total = purchases − discount − returns_total (− visit refund applied as today)`;
  - payment sign rule from Global Constraints (replace the current "cannot be negative" check);
  - stock: `stock_qty = qty / pack_multiplier(pack)` for `ea`, `qty` for `packs`. Source batches = original bill's `InventoryHistory` SALE rows for that product, ordered by id **descending** (last taken first). Same clinic as new bill → credit those batches in that order, each up to its original take, remainder onto the last one considered. Different clinic → credit one batch at the new clinic matching the most recently taken source batch on product/batch_number/expiry/mrp/purchase_rate/purchase_invoice_number (create copy with `initial_quantity=0, free_quantity=0, quantity=0` if none). History note: `Returned on bill <new> (sold on bill <orig> at <clinic name>)`.

- [ ] **Step 1: Write tests**: `same_clinic_return_restores_original_batch` (sell 3 packs, return 1 → batch +1, RETURN history row with new bill id), `cross_clinic_return_creates_copy_batch` (sold at A, returned on a bill at B → B gets batch with same batch_number/expiry/mrp, `initial_quantity` 0; A unchanged; no new `stock_transfers` row), `tablet_return_restores_fraction_of_pack` (10's pack, sold 5 ea, return 5 → +0.5 pack), `returnable_respects_earlier_returns` (sold 2, return 1 then 2 → second 400 "only 1 left"), `rejects_other_patients_line`, `outside_window_rejected`, `exchange_positive_balance` (return ₹45 + buy ₹60 → total 15, cash 15 accepted), `pure_refund_bill` (no items_used, return ₹90 → total −90, upi −90 accepted; upi +90 rejected), `discount_not_applied_to_returns` (new bill 10% discount: purchase 100, return 50 → total 40).
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** in `create_bill` (parse/validate `return_items` before creating the `Bill`; reuse helpers).
- [ ] **Step 4: Run** — all Task 1–3 checks PASS.

### Task 4: Deleting bills with returns

**Files:** Modify `Backend_db/routes/billing.py` (`delete_bill`); Test `scripts/test_returns.py`

**Interfaces:** none new.

- Deleting a bill whose lines have any `returned_from_item_id` pointing at them → 400 "Bill <id> has returns on bill(s) X — delete those first".
- Deleting a bill containing return lines: for each `InventoryHistory` row `type='RETURN', bill_id=<this bill>` subtract `change_amount` from that batch (floor 0 is an error → 400 "returned stock already sold"); purchase lines keep the existing restore logic; then delete history/items/bill as today.

- [ ] **Step 1: Write tests** `cannot_delete_original_with_returns`, `deleting_return_bill_takes_stock_back_out` (batch back to pre-return qty; original line returnable again).
- [ ] **Step 2: Run** — FAIL. **Step 3: Implement.** **Step 4: Run** — PASS.

### Task 5: Bill detail and history API

**Files:** Modify `Backend_db/routes/billing.py` (`get_bill_details`, `get_billing_history`); Test `scripts/test_returns.py`

**Interfaces:**
- `GET /api/billing/<id>` items gain `is_return: bool`, `returned_from_invoice_id: str | null`; response gains `returns_total: number` (positive) and `purchases_subtotal: number`.
- `GET /api/billing/history` rows gain `has_returns: bool`; payment filter uses `!= 0` instead of `> 0` (SPLIT: both `!= 0`).

- [ ] **Step 1: Write tests** `detail_marks_return_lines`, `history_cash_filter_includes_refund_bill`.
- [ ] **Step 2–4:** run FAIL → implement → run PASS.

### Task 6: Daily Summary and Status

**Files:** Modify `Backend_db/routes/daily_summary.py`; verify `Backend_db/routes/inventory.py` analytics (no change expected); Test `scripts/test_returns.py`

**Interfaces:**
- Patient bills created that day (and clinic) whose `visit_id` is not among that day's listed visits become rows `{type: 'bill', invoice_id, patient_id, patient_name, phone_number, time, billing_fees, has_returns}`; their cash/upi go through `add('billing_fee', …)` (negatives net out).
- Visit/walk-in/bill rows gain `has_returns: bool`.
- Summary gains info bucket `returns` (`add_info`, positive refunded amounts by mode from bills with total < 0) — not added to Total.

- [ ] **Step 1: Write tests** `unlinked_patient_bill_row` (return bill, patient has no visit today → row present, Billing Cash/UPI reduced), `returns_bucket_counts_refund`, `status_revenue_nets_returns` (`GET /api/inventory_analytics?location_id=` today medicine revenue drops by the refunded line value).
- [ ] **Step 2–4:** run FAIL → implement → run PASS.

### Task 7: Returns tab (frontend)

**Files:**
- Create: `frontend/components/ReturnsTab.tsx`
- Modify: `frontend/lib/api.ts`, `frontend/app/billing/page.tsx` (third `TabsTrigger value="returns"`, ~line 556)

**Interfaces:**
- Produces: types `ReturnableBill`, `ReturnableItem` (fields as Task 2 endpoint), `api.searchReturnable(q: string): Promise<{window_days: number; bills: ReturnableBill[]}>`; exported `interface ReturnSelection { bill_item_id: number; invoice_id: string; item_name: string; unit: 'ea' | 'packs'; pack_size?: string | null; qty: number; max_qty: number; unit_price: number; patient_id: string | null; patient_name: string; walk_in_name: string | null }`; `<ReturnsTab onReturn={(sel: ReturnSelection[]) => void} />`.
- Behaviour: debounced search (≥ 2 chars), results grouped by bill (date, invoice no, clinic, total, "N days ago"); per item checkbox + qty input (1..returnable) enabled only when `within_window && returnable_qty > 0`, else greyed with reason; selecting an item from a different patient than the current selection clears the old selection with a toast; **Return (n)** button calls `onReturn`.

- [ ] **Step 1:** Implement; `npx tsc --noEmit` and `npx eslint components/ReturnsTab.tsx` clean.
- [ ] **Step 2:** Browser check (Playwright, minted JWT): search the Task 3 fixture patient's phone, see bills, out-of-window item greyed.

### Task 8: New Bill with return lines (frontend)

**Files:** Modify `frontend/app/billing/page.tsx`

**Interfaces:**
- Consumes: `ReturnSelection[]` from Task 7.
- State `returnLines: ReturnSelection[]`; `onReturn` sets patient (`patientId` or walk-in mode + `walkInName`), sets `returnLines`, switches `activeTab` to `"new"`.
- Items table: "Returned" group below purchases — name, `from <invoice_id>`, qty input (1..max_qty), amount `-qty × unit_price` in red, remove button. Empty-state message suppressed when return lines exist.
- Totals panel: Purchases subtotal, discount (purchases only), `Returns −X`, **Total** = purchases − discount − returns (− visit refund as today). When Total < 0: payment labels become "Refund cash" / "Refund UPI", hint "Refund to patient ₹X", "Full amount" buttons fill the positive amount; values sent negative. Create Bill enabled when the ±₹1 rule holds and (items or return lines exist).
- Payload adds `return_items: returnLines.map(r => ({bill_item_id: r.bill_item_id, qty: r.qty}))` and sends `cash_amount`/`upi_amount` negative for refunds. Clear `returnLines` after a successful bill and on patient change.

- [ ] **Step 1:** Implement; tsc/eslint clean (no new errors vs HEAD in this file).
- [ ] **Step 2:** Browser: return 1 item + add 1 purchase → balance shown; create; bill appears in History.

### Task 9: Printed receipt and print dialogs

**Files:** Modify `frontend/components/InvoicePrint.tsx`, `frontend/components/PrintInvoiceDialog.tsx`, `frontend/components/DraftInvoicePreviewDialog.tsx`

**Interfaces:**
- `InvoicePrint` props gain `returnItems?: { item_name: string; qty: number; unit_price: number; from_invoice_id?: string | null; pack_size?: string | null }[]` (qty positive) and `returnsTotal?: number | null`.
- Layout per spec sketch: after purchase items, a `RETURNED (BILL <id>)` heading per original bill, lines `-qty × price` / `-amount`; totals: SUBTOTAL (purchases), discount (unlabelled, purchases only), `RETURNS  -X` when present, NET TOTAL (may be negative). For total < 0 replace `PAYMENT MODE` with `REFUND MODE` and add `REFUNDED TO PATIENT : ₹X (CASH|UPI|CASH ₹a + UPI ₹b)` under NET TOTAL. `paid` line reads `REFUNDED IN FULL` when total < 0.
- `PrintInvoiceDialog` splits `items` by `is_return`, passes `returnItems`/`returnsTotal`; paid = `|cash+upi| ≥ |total| − 1`.
- Draft preview passes current `returnLines`.

- [ ] **Step 1:** Implement; tsc/eslint clean.
- [ ] **Step 2:** Browser: open print preview of the Task 8 exchange bill and a pure refund bill; screenshot both.

### Task 10: History list and Daily Summary UI

**Files:** Modify `frontend/app/billing/page.tsx` (history table), `frontend/app/daily-summary/page.tsx`, `frontend/lib/api.ts` (types)

- History rows with `has_returns` show a "Return" badge; negative totals in red with a leading "−".
- Daily Summary renders `type: 'bill'` rows like walk-in rows (patient name + phone), a "Return" badge when `has_returns`, negative fee badges in red; summary card shows a "Returns (refunded)" info line from the `returns` bucket.

- [ ] **Step 1:** Implement; tsc/eslint clean.
- [ ] **Step 2:** Browser: Daily Summary for today at the returning clinic shows the return row and reduced Billing Cash/UPI; `npm run build` passes; full `scripts/test_returns.py` passes; remove fixture data.
