from datetime import datetime
from extensions import db, get_ist_now
import secrets

class Patient(db.Model):
    __tablename__ = 'patients'

    patient_id = db.Column(db.String(10), primary_key=True)
    phone_number = db.Column(db.String(20), nullable=False, index=True)
    name = db.Column(db.String(100), nullable=False)
    dob = db.Column(db.Date, nullable=True)
    age = db.Column(db.Integer)
    sex = db.Column(db.String(10))
    address = db.Column(db.Text)
    reference_patient_id = db.Column(db.String(8), db.ForeignKey('patients.patient_id', ondelete='SET NULL'), nullable=True)
    created_at = db.Column(db.DateTime, default=get_ist_now)
    created_by_user_id = db.Column(db.String(36), nullable=True)
    # Next follow-up/review date, set from the "Mark Visit as Done" popup.
    # Always just the most recently entered value — overwritten each time,
    # no history of past review dates is kept.
    next_review_date = db.Column(db.Date, nullable=True)

    # Def to generate unique patient_id
    @staticmethod
    def generate_patient_id():
        return secrets.token_hex(4).upper()

# --- New Inventory System ---

class Location(db.Model):
    __tablename__ = 'locations'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=get_ist_now)

class Vendor(db.Model):
    """A supplier that purchase invoices come from. `name_key` is the
    normalised name (lowercase, letters/digits only) used to match an
    invoice's typed vendor name to its vendor, so "S.S. Pharma" and
    "ss pharma" are the same vendor."""
    __tablename__ = 'vendors'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    name_key = db.Column(db.String(100), nullable=False, unique=True, index=True)
    dl_number = db.Column(db.String(100))
    gst_number = db.Column(db.String(50))
    contact = db.Column(db.String(200))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=get_ist_now)

class VendorAlias(db.Model):
    """Another spelling that means an existing vendor -- the name of a vendor
    merged into it, or its own name before a rename. New invoices typed with
    an alias link to that vendor instead of creating a new one."""
    __tablename__ = 'vendor_aliases'

    id = db.Column(db.Integer, primary_key=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey('vendors.id', ondelete='CASCADE'), nullable=False, index=True)
    name = db.Column(db.String(100))
    name_key = db.Column(db.String(100), nullable=False, unique=True, index=True)

class PurchaseInvoice(db.Model):
    """
    Tracks the source of inventory.
    Unique constraint on invoice_number.
    """
    __tablename__ = 'purchase_invoices'

    invoice_number = db.Column(db.String(50), primary_key=True) # User/OCR provided unique ID
    gst_number = db.Column(db.String(50))
    total_amount = db.Column(db.Numeric(10, 2))
    vendor_name = db.Column(db.String(100))
    invoice_date = db.Column(db.Date) # From Invoice
    upload_date = db.Column(db.DateTime, default=get_ist_now)
    image_path = db.Column(db.String(255)) # Path to saved image
    source = db.Column(db.String(50)) # 'OCR', 'MANUAL', 'CSV_UPDATE', 'CSV_OVERWRITE'
    location = db.Column(db.String(50), nullable=True, default='Main') # For Dimensionality
    created_by_user_id = db.Column(db.String(36), nullable=True)
    location_id = db.Column(db.Integer, db.ForeignKey('locations.id'), nullable=True)
    paid_date = db.Column(db.Date, nullable=True) # When this invoice was paid to the vendor
    payment_mode = db.Column(db.String(20), nullable=True) # cash, upi
    # Vendor this invoice is from. vendor_name above stays as typed on the
    # invoice; renaming the vendor doesn't rewrite past invoices.
    vendor_id = db.Column(db.Integer, db.ForeignKey('vendors.id'), nullable=True, index=True)

class ProductMaster(db.Model):
    """
    Master Product Table.
    Does NOT store quantity or price directly anymore.
    """
    __tablename__ = 'product_master'

    # Changed from Integer to String to support custom "Product Code"
    id = db.Column(db.String(10), primary_key=True) 
    item_name = db.Column(db.String(100), nullable=False, index=True)
    # dosage removed
    category = db.Column(db.String(50))
    pack_size = db.Column(db.String(50)) # "Packs" - e.g., "10's pack", '100ml' (bare "10" is saved as "10's pack")
    hsn_code = db.Column(db.String(20))
    # min_stock_level kept for alert logic
    min_stock_level = db.Column(db.Integer, default=10)
    min_stock_override = db.Column(db.Boolean, default=False, nullable=False)
    manufacturer = db.Column(db.String(100))
    
    # New Fields for Billing/Product Master
    gst_rate = db.Column(db.Numeric(5, 2), default=0.0)
    generic_tags = db.Column(db.Text) # Comma Separated
    # NOTE: New column — run ALTER TABLE product_master ADD COLUMN formula TEXT; in production
    formula = db.Column(db.Text, nullable=True)
    # LEGACY single rack for all clinics. Racks are now per clinic in
    # ProductRack; this is copied there on startup and then cleared.
    rack_location = db.Column(db.String(50), nullable=True)
    created_by_user_id = db.Column(db.String(36), nullable=True)

    # Relationships
    batches = db.relationship('InventoryBatch', backref='product', lazy=True)

    @staticmethod
    def generate_item_id():
        """Generates a unique 6-char hex ID for the product (e.g. A1B2C3)"""
        return secrets.token_hex(3).upper()

class ProductRack(db.Model):
    """Where an item sits on the shelf at one clinic (e.g. "C2"). One row per
    item per clinic; each clinic keeps its own rack. Replaces the single
    ProductMaster.rack_location, which is now only a legacy value copied here
    on startup (see backfill_product_racks in utils.py)."""
    __tablename__ = 'product_racks'
    __table_args__ = (db.UniqueConstraint('product_id', 'location_id', name='uq_product_rack'),)

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.String(10), db.ForeignKey('product_master.id', ondelete='CASCADE'),
                           nullable=False, index=True)
    location_id = db.Column(db.Integer, db.ForeignKey('locations.id', ondelete='CASCADE'), nullable=False)
    rack_location = db.Column(db.String(50), nullable=False)

class InventoryBatch(db.Model):
    """
    Stores actual stock.
    Separated by Expiry Date, MRP, and Batch Number.
    """
    __tablename__ = 'inventory_batches'

    id = db.Column(db.Integer, primary_key=True)
    # FK matches ProductMaster.id type (String 10)
    product_id = db.Column(db.String(10), db.ForeignKey('product_master.id'), nullable=False)
    
    # Origins
    purchase_invoice_number = db.Column(db.String(50), db.ForeignKey('purchase_invoices.invoice_number'), nullable=True)
    batch_number = db.Column(db.String(50)) # Vendor Batch Number
    
    # differentiating factors
    expiry_date = db.Column(db.Date)
    mrp = db.Column(db.Numeric(10, 2)) # Retail Price
    purchase_rate = db.Column(db.Numeric(10, 2)) # Cost Price
    
    # Taxes
    gst_rate = db.Column(db.Numeric(10, 2), default=0.0) # e.g., 12.00, 18.00
    gst_amount = db.Column(db.Numeric(10, 2), default=0.0) # Total tax amount for this batch qty (optional use)

    # Current Stock
    quantity = db.Column(db.Numeric(10, 2), default=0.0)

    # Original Invoice Details (For History)
    initial_quantity = db.Column(db.Numeric(10, 2), default=0.0) # Qty at time of purchase (Paid + Free)
    free_quantity = db.Column(db.Numeric(10, 2), default=0.0) # Free Qty included in initial
    created_by_user_id = db.Column(db.String(36), nullable=True)
    location_id = db.Column(db.Integer, db.ForeignKey('locations.id'), nullable=True)


class InventoryHistory(db.Model):
    __tablename__ = 'inventory_history'

    id = db.Column(db.Integer, primary_key=True)
    
    # Links
    product_id = db.Column(db.String(10), db.ForeignKey('product_master.id'), nullable=False)
    batch_id = db.Column(db.Integer, db.ForeignKey('inventory_batches.id'), nullable=True) # Specific batch
    
    # Document Links
    bill_id = db.Column(db.String(50), db.ForeignKey('bills.invoice_id'), nullable=True) # Sales
    purchase_invoice_number = db.Column(db.String(50), db.ForeignKey('purchase_invoices.invoice_number'), nullable=True) # Stock In
    
    change_amount = db.Column(db.Numeric(10, 2), nullable=False)
    # Type: PURCHASE, SALE, EXPIRED, RETURN, ADJUSTMENT
    type = db.Column(db.String(50), nullable=False)
    timestamp = db.Column(db.DateTime, default=get_ist_now)
    notes = db.Column(db.Text)
    user_id = db.Column(db.String(36), nullable=True)
    username = db.Column(db.String(100), nullable=True)

class StockTransfer(db.Model):
    """A stock transfer slip: one or more items moved from one clinic to
    another. The actual stock movement is batch-level (see
    StockTransferItem / InventoryHistory TRANSFER_OUT + TRANSFER_IN rows);
    this header just groups them for display. from_location_id is NULL when
    moving legacy stock that was never assigned to a clinic."""
    __tablename__ = 'stock_transfers'

    id = db.Column(db.Integer, primary_key=True)
    transfer_number = db.Column(db.String(30), unique=True, nullable=False)  # TR-DDMMYY-XXXX
    from_location_id = db.Column(db.Integer, db.ForeignKey('locations.id'), nullable=True)
    to_location_id = db.Column(db.Integer, db.ForeignKey('locations.id'), nullable=False)
    total_value = db.Column(db.Numeric(12, 2), default=0)  # sum of qty × MRP moved
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=get_ist_now)
    user_id = db.Column(db.String(36), nullable=True)
    username = db.Column(db.String(100), nullable=True)

    items = db.relationship('StockTransferItem', backref='transfer', lazy=True,
                            cascade='all, delete-orphan')


class StockTransferItem(db.Model):
    """One batch-portion moved by a transfer: `quantity` taken from
    from_batch_id and added to to_batch_id (an existing matching batch at the
    destination, or a new copy of the source batch)."""
    __tablename__ = 'stock_transfer_items'

    id = db.Column(db.Integer, primary_key=True)
    transfer_id = db.Column(db.Integer, db.ForeignKey('stock_transfers.id'), nullable=False)
    product_id = db.Column(db.String(10), db.ForeignKey('product_master.id'), nullable=False)
    item_name = db.Column(db.String(100))
    from_batch_id = db.Column(db.Integer, db.ForeignKey('inventory_batches.id'), nullable=True)
    to_batch_id = db.Column(db.Integer, db.ForeignKey('inventory_batches.id'), nullable=True)
    batch_number = db.Column(db.String(50))
    expiry_date = db.Column(db.Date)
    mrp = db.Column(db.Numeric(10, 2))
    quantity = db.Column(db.Numeric(10, 2), nullable=False)  # stored (pack) units, same as InventoryBatch.quantity
    value = db.Column(db.Numeric(12, 2))  # quantity × mrp

# --- Visits & Billing ---

class Visit(db.Model):
    __tablename__ = 'visits'

    visit_id = db.Column(db.String(50), primary_key=True) # format: patient_id-DDMMYY-XXX-XXX
    patient_id = db.Column(db.String(10), db.ForeignKey('patients.patient_id'), nullable=False)
    invoice_id = db.Column(db.String(50)) 
    reason = db.Column(db.Text)
    visit_date = db.Column(db.Date)
    visit_time = db.Column(db.Time)
    status = db.Column(db.String(20), default='in_progress') # in_progress, Done, cancelled
    doctor_id = db.Column(db.String(50)) # User ID of doctor (deprecated)
    created_by_user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=True)

    # Financials
    visiting_fee = db.Column(db.Integer, default=0)
    amount_paid = db.Column(db.Integer, default=0)
    refund_amount = db.Column(db.Integer, default=0) # cumulative amount refunded against amount_paid
    # Mode of the most recent refund event (see routes/visits.py REFUND_MODES:
    # visit_upi, billing_upi, cash) — display-only, not authoritative for
    # behavior. Each event's own VisitRefund row (when it produced a real
    # payout) carries its own mode; a visit can be refunded via different
    # modes across separate events over its life.
    refund_mode = db.Column(db.String(20), nullable=True)
    payment_status = db.Column(db.String(20), default='unpaid') # full, partial, unpaid, refunded
    payment_mode = db.Column(db.String(20), nullable=True) # cash, upi
    
    location = db.Column(db.String(50), nullable=True, default='Main')
    location_id = db.Column(db.Integer, db.ForeignKey('locations.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=get_ist_now)
    updated_at = db.Column(db.DateTime, default=get_ist_now, onupdate=get_ist_now)
    # Invoice number for the standalone Visit Fee Receipt (Dashboard's "Print
    # Visit Receipt" action) -- generated once on first print and reused on
    # every re-print after that. Deliberately separate from Visit.invoice_id
    # above, which already means something else (the most-recently-created
    # PHARMACY bill's invoice_id) and can't be repurposed without breaking
    # that field's existing meaning.
    visit_fee_invoice_id = db.Column(db.String(50), nullable=True)

class Bill(db.Model):
    __tablename__ = 'bills'

    invoice_id = db.Column(db.String(50), primary_key=True) # format: DDMMYY-XXX-XXX
    patient_id = db.Column(db.String(10), db.ForeignKey('patients.patient_id'), nullable=True)
    walk_in_name = db.Column(db.String(100), nullable=True) # set instead of patient_id for standalone walk-in bills
    walk_in_age = db.Column(db.Integer, nullable=True)
    walk_in_sex = db.Column(db.String(10), nullable=True)
    visit_id = db.Column(db.String(50), db.ForeignKey('visits.visit_id'), nullable=True)
    subtotal_amount = db.Column(db.Numeric(10, 2), nullable=True) # item total before discount; null on bills predating discounts
    discount_type = db.Column(db.String(10), nullable=True) # 'percent' | 'flat' | null
    discount_value = db.Column(db.Numeric(10, 2), nullable=True) # raw entered number (e.g. 10 for 10%, or 50 for a flat ₹50)
    total_amount = db.Column(db.Numeric(10, 2), nullable=False) # final payable amount (post-discount, post-refund)
    # Derived display label — 'CASH' if upi_amount==0, 'UPI' if cash_amount==0,
    # else 'SPLIT'. Legacy rows may still hold 'CARD'. Anything that needs the
    # real cash/UPI breakdown should read cash_amount/upi_amount directly.
    payment_type = db.Column(db.String(50))
    cash_amount = db.Column(db.Numeric(10, 2), nullable=True) # portion of total_amount paid via Billing Cash
    upi_amount = db.Column(db.Numeric(10, 2), nullable=True) # portion of total_amount paid via Billing UPI
    # How much of a refund was folded into this bill's total at creation time
    # — only ever set on a visit's first bill (see routes/billing.py).
    # total_amount already has this subtracted; this column exists purely so
    # the invoice print and Daily Summary know it happened and can annotate it.
    visit_refund_applied = db.Column(db.Numeric(10, 2), nullable=True)
    created_at = db.Column(db.DateTime, default=get_ist_now)

    created_by_user_id = db.Column(db.String(50), db.ForeignKey('users.id'), nullable=True) # Admin/Staff ID
    location = db.Column(db.String(50), nullable=True, default='Main')
    location_id = db.Column(db.Integer, db.ForeignKey('locations.id'), nullable=True)


class VisitRefund(db.Model):
    """One row per refund event on a visit — Visit.refund_amount/refund_mode only
    track the cumulative total and most-recent mode, which isn't enough to report
    "how much was refunded on day X" when refunds happen days after the visit
    itself. Purely an append-only log, mirroring InventoryHistory's role for stock."""
    __tablename__ = 'visit_refunds'

    id = db.Column(db.Integer, primary_key=True)
    visit_id = db.Column(db.String(50), db.ForeignKey('visits.visit_id'), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    mode = db.Column(db.String(20), nullable=False) # visit_upi, billing_upi, cash — only ever the portion of a refund that was an actual payout (see routes/billing.py)
    created_at = db.Column(db.DateTime, default=get_ist_now)



class BillItem(db.Model):
    __tablename__ = 'bill_items'

    id = db.Column(db.Integer, primary_key=True)
    bill_id = db.Column(db.String(50), db.ForeignKey('bills.invoice_id'), nullable=False)
    product_id = db.Column(db.String(10), db.ForeignKey('product_master.id'), nullable=True) # Link to master for reference
    batch_id = db.Column(db.Integer, nullable=True) # Link to batch if needed
    
    # Snapshot Details
    item_name = db.Column(db.String(100))
    batch_number = db.Column(db.String(50))
    expiry_date = db.Column(db.Date)
    quantity = db.Column(db.Numeric(10, 2))
    mrp = db.Column(db.Numeric(10, 2)) # Unit MRP at sale
    gst_rate = db.Column(db.Numeric(5, 2))
    total_value = db.Column(db.Numeric(10, 2)) # qty * mrp

class PatientImage(db.Model):
    __tablename__ = 'patient_images'

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.String(10), db.ForeignKey('patients.patient_id'), nullable=False)
    visit_id = db.Column(db.String(50), db.ForeignKey('visits.visit_id'), nullable=True) # Optional link to visit
    invoice_id = db.Column(db.String(50), nullable=True) # Link to bill

    image_path = db.Column(db.String(255), nullable=False)
    notes = db.Column(db.Text)
    tag = db.Column(db.String(50)) # e.g., 'Prescription', 'Lab', 'X-Ray'
    timestamp = db.Column(db.DateTime, default=get_ist_now)
    deleted_at = db.Column(db.DateTime, nullable=True, default=None)
    created_by_user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=True)

class UploadSession(db.Model):
    """
    Temporary session for QR code uploads.
    """
    __tablename__ = 'upload_sessions'

    session_id = db.Column(db.String(36), primary_key=True) # UUID
    context_type = db.Column(db.String(50)) # 'patient', 'inventory'
    context_id = db.Column(db.String(50)) # patient_id or invoice_id (if applicable)
    status = db.Column(db.String(20), default='WAITING') # WAITING, UPLOADED, COMPLETED
    created_at = db.Column(db.DateTime, default=get_ist_now)
    files = db.Column(db.Text) # JSON string of uploaded files info: [{path, tag, notes}]

class ExpenseLedger(db.Model):
    __tablename__ = 'expense_ledger'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    category = db.Column(db.String(50), default='Generic') # Utility, Rent, Staffing, Other
    frequency = db.Column(db.String(20), default='one-time') # one-time, daily, weekly, monthly, yearly
    date = db.Column(db.Date, default=datetime.now().date)
    location = db.Column(db.String(50), default='Main')
    location_id = db.Column(db.Integer, db.ForeignKey('locations.id'), nullable=True)
    receipt_path = db.Column(db.String(255))
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=get_ist_now)

# --- Auth ---

class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.String(36), primary_key=True)  # UUID4
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # 'staff' | 'doctor' | 'admin'
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=get_ist_now)
    location_label = db.Column(db.String(100), nullable=True)
    location_id = db.Column(db.Integer, db.ForeignKey('locations.id'), nullable=True)

class DoctorStaffAssignment(db.Model):
    __tablename__ = 'doctor_staff_assignments'

    id = db.Column(db.Integer, primary_key=True)
    doctor_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False)
    staff_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=get_ist_now)
    __table_args__ = (db.UniqueConstraint('doctor_id', 'staff_id'),)


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.String(36), nullable=True)
    username = db.Column(db.String(100), nullable=True)
    action = db.Column(db.String(20), nullable=False)
    resource_type = db.Column(db.String(50), nullable=True)
    resource_id = db.Column(db.String(100), nullable=True)
    resource_label = db.Column(db.String(200), nullable=True)
    details = db.Column(db.Text, nullable=True)
    timestamp = db.Column(db.DateTime, default=get_ist_now, index=True)
    ip_address = db.Column(db.String(45), nullable=True)
