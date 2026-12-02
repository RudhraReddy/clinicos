import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from dotenv import load_dotenv
from extensions import db

# Load environment variables
load_dotenv()

# Initialize extensions
# db is imported from extensions


def _apply_migrations(db):
    """
    Idempotent column-addition migrations.
    db.create_all() only creates missing tables; it never adds columns to
    existing tables. Add each new column here with IF NOT EXISTS so the
    statement is safe to run on every startup.
    """
    from sqlalchemy import text
    stmts = [
        # 2026-05-08: formula column added to product_master
        "ALTER TABLE product_master ADD COLUMN IF NOT EXISTS formula TEXT",
        # 2026-05-09: updated_at column added to visits
        "ALTER TABLE visits ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP",
        # Auth: created_by_user_id columns on visits, patient_images, and bills
        "ALTER TABLE visits ADD COLUMN IF NOT EXISTS created_by_user_id VARCHAR(36)",
        "ALTER TABLE patient_images ADD COLUMN IF NOT EXISTS created_by_user_id VARCHAR(36)",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS created_by_user_id VARCHAR(50)",
        # 2026-05-09: Audit system — user tagging on remaining tables
        "ALTER TABLE patients ADD COLUMN IF NOT EXISTS created_by_user_id VARCHAR(36)",
        "ALTER TABLE purchase_invoices ADD COLUMN IF NOT EXISTS created_by_user_id VARCHAR(36)",
        "ALTER TABLE product_master ADD COLUMN IF NOT EXISTS created_by_user_id VARCHAR(36)",
        "ALTER TABLE inventory_batches ADD COLUMN IF NOT EXISTS created_by_user_id VARCHAR(36)",
        "ALTER TABLE inventory_history ADD COLUMN IF NOT EXISTS user_id VARCHAR(36)",
        "ALTER TABLE inventory_history ADD COLUMN IF NOT EXISTS username VARCHAR(100)",
        # 2026-05-11: location dimension columns added to bills, purchase_invoices, visits
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS location VARCHAR(50) DEFAULT 'Main'",
        "ALTER TABLE purchase_invoices ADD COLUMN IF NOT EXISTS location VARCHAR(50) DEFAULT 'Main'",
        "ALTER TABLE visits ADD COLUMN IF NOT EXISTS location VARCHAR(50) DEFAULT 'Main'",
        "ALTER TABLE expense_ledger ADD COLUMN IF NOT EXISTS location VARCHAR(50) DEFAULT 'Main'",
        # SP1: location_id FK columns on existing tables (locations table created by db.create_all())
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS location_id INTEGER REFERENCES locations(id)",
        "ALTER TABLE visits ADD COLUMN IF NOT EXISTS location_id INTEGER REFERENCES locations(id)",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS location_id INTEGER REFERENCES locations(id)",
        "ALTER TABLE purchase_invoices ADD COLUMN IF NOT EXISTS location_id INTEGER REFERENCES locations(id)",
        "ALTER TABLE expense_ledger ADD COLUMN IF NOT EXISTS location_id INTEGER REFERENCES locations(id)",
        "ALTER TABLE inventory_batches ADD COLUMN IF NOT EXISTS location_id INTEGER REFERENCES locations(id)",
        # 2026-06-15: min_stock_override flag for default vs custom min stock tracking
        "ALTER TABLE product_master ADD COLUMN IF NOT EXISTS min_stock_override BOOLEAN DEFAULT FALSE",
        "UPDATE product_master SET min_stock_override = (min_stock_level != 10) WHERE min_stock_override = FALSE",
        # Task 1: replace free-text reference string with FK to self
        "ALTER TABLE patients ADD COLUMN IF NOT EXISTS reference_patient_id VARCHAR(8) REFERENCES patients(patient_id) ON DELETE SET NULL",
        "ALTER TABLE patients DROP COLUMN IF EXISTS reference",
        # 2026-08-06: cash/UPI payment mode on visits (replaces full/partial/unpaid picker on booking)
        "ALTER TABLE visits ADD COLUMN IF NOT EXISTS payment_mode VARCHAR(20)",
        # 2026-08-08: paid_date/payment_mode on purchase invoices (vendor payment tracking)
        "ALTER TABLE purchase_invoices ADD COLUMN IF NOT EXISTS paid_date DATE",
        "ALTER TABLE purchase_invoices ADD COLUMN IF NOT EXISTS payment_mode VARCHAR(20)",
        # 2026-08-08: standalone walk-in bills — not linked to any patient/visit
        "ALTER TABLE bills ALTER COLUMN patient_id DROP NOT NULL",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS walk_in_name VARCHAR(100)",
        # 2026-08-08: rack/shelf location string on product_master (distinct from clinic Location)
        "ALTER TABLE product_master ADD COLUMN IF NOT EXISTS rack_location VARCHAR(50)",
        # 2026-08-08: optional age/sex on walk-in bills, printed on the invoice when present
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS walk_in_age INTEGER",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS walk_in_sex VARCHAR(10)",
        # 2026-08-09: visit fee refund tracking
        "ALTER TABLE visits ADD COLUMN IF NOT EXISTS refund_amount INTEGER DEFAULT 0",
        # 2026-08-09: mode (cash/upi) of the most recent refund on a visit
        "ALTER TABLE visits ADD COLUMN IF NOT EXISTS refund_mode VARCHAR(10)",
        # 2026-08-09: bill-level discount (percent or flat), applied at creation time only
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS subtotal_amount NUMERIC(10, 2)",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS discount_type VARCHAR(10)",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS discount_value NUMERIC(10, 2)",
        # 2026-08-10: 5-way refund settlement (visit/billing x cash/upi, + apply_to_bill) —
        # widen the mode columns (old 'cash'/'upi' values still fit) and add the column
        # that records how much of a pending refund a given bill absorbed.
        "ALTER TABLE visits ALTER COLUMN refund_mode TYPE VARCHAR(20)",
        "ALTER TABLE visit_refunds ALTER COLUMN mode TYPE VARCHAR(20)",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS visit_refund_applied NUMERIC(10, 2)",
        # Pre-existing refunds were always visit-side payouts (billing/apply_to_bill
        # didn't exist yet) — remap their old generic 'upi' value onto the new
        # explicit code. Idempotent: matches nothing once already remapped. The
        # 'cash' -> 'visit_cash' remaps that used to live here were removed
        # (2026-08-14): 'cash' is now itself a live, actively-written mode (see
        # routes/visits.py and routes/billing.py) — remapping it on every boot
        # would silently corrupt freshly written refund data back to a mode
        # Daily Summary no longer recognizes.
        "UPDATE visits SET refund_mode = 'visit_upi' WHERE refund_mode = 'upi'",
        "UPDATE visit_refunds SET mode = 'visit_upi' WHERE mode = 'upi'",
        # 2026-08-14: refund redesign — 5 modes collapse to 3 (visit_upi,
        # billing_upi, cash). Historical visit_refunds.mode only ever held
        # the 4 old payout codes (apply_to_bill was deliberately never
        # logged there), so merging the two cash variants is a full
        # backfill. visits.refund_mode is a live "most recent mode" display
        # column and can hold 'apply_to_bill' historically — remapped to
        # 'billing_upi' as the closest equivalent (display-only, nothing
        # financial reads this column for old visits). Both idempotent.
        "UPDATE visit_refunds SET mode = 'cash' WHERE mode IN ('visit_cash', 'billing_cash')",
        "UPDATE visits SET refund_mode = 'billing_upi' WHERE refund_mode = 'apply_to_bill'",
        # 2026-08-18: split payment (Cash + UPI on one bill) — payment_type
        # becomes a derived display label; cash_amount/upi_amount hold the
        # real breakdown. Backfill existing rows from their old single-mode
        # payment_type (idempotent: only touches rows where both are still
        # NULL, i.e. runs exactly once). 'UPI' rows backfill to upi_amount;
        # everything else ('CASH', legacy 'CARD', or NULL) backfills to
        # cash_amount — a judgment call for the ambiguous legacy CARD rows,
        # since there's no real cash/UPI split to recover for those.
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS cash_amount NUMERIC(10, 2)",
        "ALTER TABLE bills ADD COLUMN IF NOT EXISTS upi_amount NUMERIC(10, 2)",
        "UPDATE bills SET cash_amount = 0, upi_amount = total_amount "
        "WHERE cash_amount IS NULL AND upi_amount IS NULL AND payment_type = 'UPI'",
        "UPDATE bills SET cash_amount = total_amount, upi_amount = 0 "
        "WHERE cash_amount IS NULL AND upi_amount IS NULL AND COALESCE(payment_type, 'CASH') != 'UPI'",
        # 2026-08-23: next follow-up/review date, entered from the "Mark
        # Visit as Done" popup, shown on the patient card header.
        "ALTER TABLE patients ADD COLUMN IF NOT EXISTS next_review_date DATE",
        # 2026-09-14: invoice number for the standalone Visit Fee Receipt.
        "ALTER TABLE visits ADD COLUMN IF NOT EXISTS visit_fee_invoice_id VARCHAR(50)",
        # 2026-11-22: a bare-number pack size means a strip/pack of N --
        # "10" -> "10's pack" (same rule as utils.normalize_pack_size), so
        # older items count tablets the same way as new entries. Idempotent:
        # only rows that are still digits-only match.
        "UPDATE product_master SET pack_size = (TRIM(pack_size)::int)::text || '''s pack' "
        "WHERE pack_size ~ '^\\s*[0-9]+\\s*$' AND LENGTH(TRIM(pack_size)) <= 6",
        # 2026-11-22: vendors -- each purchase invoice links to its vendor
        # (vendors table itself is created by db.create_all()). Existing
        # invoices are linked by routes.vendors.backfill_vendors().
        "ALTER TABLE purchase_invoices ADD COLUMN IF NOT EXISTS vendor_id INTEGER REFERENCES vendors(id)",
        "CREATE INDEX IF NOT EXISTS ix_purchase_invoices_vendor_id ON purchase_invoices (vendor_id)",
    ]
    with db.engine.connect() as conn:
        for stmt in stmts:
            conn.execute(text(stmt))
        conn.commit()


def create_app():
    app = Flask(__name__)

    allowed_origins = os.environ.get('CORS_ORIGINS', '*').split(',')
    CORS(app, origins=allowed_origins, supports_credentials=True)

    app.config['JWT_SECRET_KEY'] = os.environ.get('JWT_SECRET_KEY', 'dev-secret-change-in-prod')

    db_url = os.environ.get('DATABASE_URL')
    if not db_url:
        raise RuntimeError("DATABASE_URL environment variable is not set")
    # Render injects "postgres://" but SQLAlchemy 2.0 requires "postgresql://"
    if db_url.startswith('postgres://'):
        db_url = db_url.replace('postgres://', 'postgresql://', 1)
    app.config['SQLALCHEMY_DATABASE_URI'] = db_url
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    db.init_app(app)

    with app.app_context():
        from routes import blueprints
        for bp in blueprints:
             app.register_blueprint(bp, url_prefix='/api')
        db.create_all()
        _apply_migrations(db)
        from routes.vendors import backfill_vendors
        backfill_vendors()
        from routes.racks import backfill_product_racks
        backfill_product_racks()

    return app

if __name__ == '__main__':
    app = create_app()
    debug = os.environ.get('FLASK_DEBUG', 'False') == 'True'
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=debug, host='0.0.0.0', port=port)
