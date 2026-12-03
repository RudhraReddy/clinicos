
from flask import Blueprint, request, jsonify, send_file, g
from extensions import db, get_ist_now
from models import ProductMaster, InventoryBatch, InventoryHistory, PurchaseInvoice, BillItem, User, StockTransferItem, Vendor
from sqlalchemy import func, case
import io
import csv
import os

from utils import parse_expiry_date, normalize_pack_size, pack_multiplier
from .auth import require_auth, require_admin, require_doctor, log_activity
from .vendors import get_or_create_vendor
from .racks import racks_by_product, rack_label, set_rack, active_locations, rack_header, rack_header_clinic

inventory = Blueprint('inventory', __name__)

@inventory.route('/inventory', methods=['GET'])
@require_auth
def get_inventory():
    """
    Returns Master ProductMaster Items + Aggregated Stock
    """
    try:
        expiry_months = max(1, min(int(request.args.get('expiry_months', 6)), 24))
    except (ValueError, TypeError):
        expiry_months = 6
    location_id_param = request.args.get('location_id')
    filter_location_id = None
    if location_id_param and location_id_param.isdigit():
        filter_location_id = int(location_id_param)
    today = get_ist_now().date()
    items = ProductMaster.query.order_by(ProductMaster.item_name.asc()).all()
    if not items:
        return jsonify([]), 200

    product_ids = [item.id for item in items]
    rack_map = racks_by_product(product_ids)
    rack_locs = active_locations()

    # ── Query 1: batch aggregates (replaces 5 per-product queries) ─────────
    batch_q1 = db.session.query(
        InventoryBatch.product_id,
        func.sum(InventoryBatch.quantity).label('total_qty'),
        func.max(InventoryBatch.mrp).label('max_mrp'),
        func.min(InventoryBatch.mrp).label('min_mrp'),
        func.sum(InventoryBatch.mrp * InventoryBatch.quantity).label('total_value'),
        func.min(
            case(
                (InventoryBatch.quantity > 0, InventoryBatch.expiry_date),
                else_=None
            )
        ).label('earliest_expiry'),
    ).filter(InventoryBatch.product_id.in_(product_ids))
    if filter_location_id is not None:
        batch_q1 = batch_q1.filter(InventoryBatch.location_id == filter_location_id)
    batch_stats_rows = batch_q1.group_by(InventoryBatch.product_id).all()

    stats_map = {
        r.product_id: {
            'total_qty': float(r.total_qty or 0),
            'max_mrp': float(r.max_mrp or 0),
            'min_mrp': float(r.min_mrp or 0),
            'total_value': float(r.total_value or 0),
            'earliest_expiry': r.earliest_expiry,
        }
        for r in batch_stats_rows
    }

    # ── Query 2: current MRP = first active batch FIFO per product ─────────
    # Only considers batches that have an actual price (mrp > 0).
    # Zero-MRP batches (old unpriced stock) are skipped so they don't shadow
    # newer properly-priced batches. Falls back to max_mrp if nothing priced exists.
    batch_q2_filters = [
        InventoryBatch.product_id.in_(product_ids),
        InventoryBatch.quantity > 0,
        InventoryBatch.mrp > 0,
    ]
    if filter_location_id is not None:
        batch_q2_filters.append(InventoryBatch.location_id == filter_location_id)
    ranked_sq = db.session.query(
        InventoryBatch.product_id,
        InventoryBatch.mrp,
        func.row_number().over(
            partition_by=InventoryBatch.product_id,
            order_by=InventoryBatch.expiry_date.asc()
        ).label('rn')
    ).filter(*batch_q2_filters).subquery()

    current_mrp_rows = db.session.query(
        ranked_sq.c.product_id,
        ranked_sq.c.mrp
    ).filter(ranked_sq.c.rn == 1).all()

    current_mrp_map = {r.product_id: float(r.mrp) for r in current_mrp_rows}

    # ── Query 3: vendor names for active stock ─────────────────────────────
    batch_q3_filters = [
        InventoryBatch.product_id.in_(product_ids),
        InventoryBatch.quantity > 0,
        PurchaseInvoice.vendor_name.isnot(None),
    ]
    if filter_location_id is not None:
        batch_q3_filters.append(InventoryBatch.location_id == filter_location_id)
    vendor_rows = db.session.query(
        InventoryBatch.product_id,
        PurchaseInvoice.vendor_name
    ).join(
        PurchaseInvoice,
        InventoryBatch.purchase_invoice_number == PurchaseInvoice.invoice_number
    ).filter(*batch_q3_filters).distinct().all()

    vendors_map: dict = {}
    for pid, vname in vendor_rows:
        if pid not in vendors_map:
            vendors_map[pid] = []
        if vname and vname not in vendors_map[pid]:
            vendors_map[pid].append(vname)

    # ── Build results ──────────────────────────────────────────────────────
    empty_stats = {
        'total_qty': 0.0, 'max_mrp': 0.0, 'min_mrp': 0.0,
        'total_value': 0.0, 'earliest_expiry': None
    }
    results = []

    for item in items:
        stats = stats_map.get(item.id, empty_stats)
        total_qty       = stats['total_qty']
        max_mrp         = stats['max_mrp']
        min_mrp         = stats['min_mrp']
        total_value     = stats['total_value']
        earliest_expiry = stats['earliest_expiry']
        current_mrp     = current_mrp_map.get(item.id, max_mrp)
        vendor_list     = vendors_map.get(item.id, [])

        status_tags = []
        if total_qty <= 0:
            status_tags.append('OUT OF STOCK')
        elif total_qty < item.min_stock_level:
            status_tags.append('LOW STOCK')

        if earliest_expiry:
            is_expired = (today.year > earliest_expiry.year) or (
                today.year == earliest_expiry.year and today.month > earliest_expiry.month
            )
            if is_expired:
                status_tags.append('EXPIRED')
            else:
                days_until_expiry = (earliest_expiry - today).days
                if days_until_expiry <= expiry_months * 30:
                    status_tags.append('EXPIRES SOON')

        if not status_tags:
            status_tags.append('OK')

        results.append({
            'id': item.id,
            'item_name': item.item_name,
            'quantity': total_qty,
            'min_stock_level': item.min_stock_level,
            'category': item.category,
            'manufacturer': item.manufacturer,
            'vendors': vendor_list,
            'price': current_mrp,
            'min_price': min_mrp,
            'max_price': max_mrp,
            'total_value': total_value,
            'expiry_date': earliest_expiry.strftime('%m/%y') if earliest_expiry else None,
            'status': status_tags,
            'pack_size': item.pack_size,
            'hsn_code': item.hsn_code,
            'gst_rate': float(item.gst_rate) if item.gst_rate else 0.0,
            'formula': item.formula,
            # This clinic's rack when the list is filtered to one clinic,
            # otherwise every clinic's (see rack_label).
            'rack_location': rack_label(rack_map.get(item.id, {}), rack_locs, filter_location_id),
            'racks': {str(k): v for k, v in rack_map.get(item.id, {}).items()},
            'min_stock_override': item.min_stock_override if item.min_stock_override is not None else False,
        })

    return jsonify(results), 200

@inventory.route('/inventory_analytics', methods=['GET'])
@require_auth
def get_inventory_analytics():
    from models import PurchaseInvoice, BillItem, ProductMaster, InventoryBatch, Visit, Bill, ExpenseLedger
    from datetime import date, timedelta, datetime
    from sqlalchemy import extract, desc

    loc = request.args.get('location')

    location_id_param = request.args.get('location_id')
    filter_location_id = None
    if location_id_param and location_id_param.isdigit():
        filter_location_id = int(location_id_param)

    today = get_ist_now().date()

    # Support optional custom date range (YYYY-MM-DD format)
    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')

    custom_date_from = None
    custom_date_to = None
    if date_from and date_to:
        try:
            custom_date_from = datetime.strptime(date_from, '%Y-%m-%d').date()
            custom_date_to = datetime.strptime(date_to, '%Y-%m-%d').date()
        except ValueError:
            pass

    # Default ranges
    month_start = today.replace(day=1)
    year_start = today.replace(month=1, day=1)

    # Helper to inject location filter uniformly if provided
    def loc_f(q, model):
        if filter_location_id is not None:
            if hasattr(model, 'location_id'):
                return q.filter(model.location_id == filter_location_id)
        elif loc and loc != 'all':
            # Ensure model actually has location column attribute to be safe
            if hasattr(model, 'location'):
                return q.filter(model.location == loc)
        return q

    # ── Ledger Aggregations (The NEW Pie & Expense Feed) ──────────────────
    ledger_base = ExpenseLedger.query
    if filter_location_id is not None:
        ledger_base = ledger_base.filter(ExpenseLedger.location_id == filter_location_id)
    elif loc and loc != 'all':
        ledger_base = ledger_base.filter(ExpenseLedger.location == loc)
        
    total_ledger_cost = float(db.session.query(func.sum(ExpenseLedger.amount)).filter(ExpenseLedger.id.in_([x.id for x in ledger_base])).scalar() or 0)
    
    month_ledger_q = ledger_base.filter(func.date(ExpenseLedger.date) >= month_start)
    month_ledger_cost = float(db.session.query(func.sum(ExpenseLedger.amount)).filter(ExpenseLedger.id.in_([x.id for x in month_ledger_q])).scalar() or 0)
    
    year_ledger_q = ledger_base.filter(func.date(ExpenseLedger.date) >= year_start)
    year_ledger_cost = float(db.session.query(func.sum(ExpenseLedger.amount)).filter(ExpenseLedger.id.in_([x.id for x in year_ledger_q])).scalar() or 0)

    # Ledger Category Breakdown (For Pie Chart)
    ledger_cats = db.session.query(
        ExpenseLedger.category,
        func.sum(ExpenseLedger.amount)
    ).filter(ExpenseLedger.id.in_([x.id for x in ledger_base])).group_by(ExpenseLedger.category).all()
    
    ledger_distribution = [{"label": c or "Generic", "value": float(v)} for c, v in ledger_cats if v]

    # ── Raw Purchase Invoice Costs (Physical Stock Inflow) ─────────────────
    # Only count PAID invoices in outcome (actual spending, not invoiced amount)
    pi_q = loc_f(PurchaseInvoice.query, PurchaseInvoice)
    total_pi_cost = float(db.session.query(func.sum(PurchaseInvoice.total_amount)).filter(
        PurchaseInvoice.invoice_number.in_([p.invoice_number for p in pi_q]),
        PurchaseInvoice.paid_date.isnot(None)
    ).scalar() or 0)

    # COMBINED OUTCOMES (Per User Brief: Only PAID Invoices + Manual Ledger)
    total_outcome = total_pi_cost + total_ledger_cost

    month_pi_cost = float(db.session.query(func.sum(PurchaseInvoice.total_amount)).filter(
        PurchaseInvoice.invoice_number.in_([p.invoice_number for p in pi_q]),
        func.date(PurchaseInvoice.invoice_date) >= month_start,
        PurchaseInvoice.paid_date.isnot(None)
    ).scalar() or 0)
    month_outcome = month_pi_cost + month_ledger_cost

    year_pi_cost = float(db.session.query(func.sum(PurchaseInvoice.total_amount)).filter(
        PurchaseInvoice.invoice_number.in_([p.invoice_number for p in pi_q]),
        func.date(PurchaseInvoice.invoice_date) >= year_start,
        PurchaseInvoice.paid_date.isnot(None)
    ).scalar() or 0)
    year_outcome = year_pi_cost + year_ledger_cost

    # ── Medicine Revenue (Pharmacy Income) ────────────────────────────────
    bill_base = loc_f(Bill.query, Bill)
    bill_ids = [b.invoice_id for b in bill_base]
    
    total_med_rev = 0
    month_med_rev = 0
    year_med_rev = 0
    today_med_rev = 0

    if bill_ids:
        total_med_rev = float(db.session.query(func.sum(BillItem.total_value)).filter(BillItem.bill_id.in_(bill_ids)).scalar() or 0)
        month_med_rev = float(db.session.query(func.sum(BillItem.total_value)).join(Bill).filter(
            Bill.invoice_id.in_(bill_ids), func.date(Bill.created_at) >= month_start
        ).scalar() or 0)
        year_med_rev = float(db.session.query(func.sum(BillItem.total_value)).join(Bill).filter(
            Bill.invoice_id.in_(bill_ids), func.date(Bill.created_at) >= year_start
        ).scalar() or 0)
        today_med_rev = float(db.session.query(func.sum(BillItem.total_value)).join(Bill).filter(
            Bill.invoice_id.in_(bill_ids), func.date(Bill.created_at) == today
        ).scalar() or 0)

    # ── Visit Fees (Consultation Income) ───────────────────────────────────
    v_q = loc_f(Visit.query, Visit)
    v_ids = [v.visit_id for v in v_q]
    
    total_visit_fees = 0
    month_visit_fees = 0
    year_visit_fees = 0
    today_visit_fees = 0
    total_visits_count = 0

    if v_ids:
        total_visit_fees = float(db.session.query(func.sum(Visit.amount_paid)).filter(Visit.visit_id.in_(v_ids)).scalar() or 0)
        month_visit_fees = float(db.session.query(func.sum(Visit.amount_paid)).filter(Visit.visit_id.in_(v_ids), func.date(Visit.created_at) >= month_start).scalar() or 0)
        year_visit_fees = float(db.session.query(func.sum(Visit.amount_paid)).filter(Visit.visit_id.in_(v_ids), func.date(Visit.created_at) >= year_start).scalar() or 0)
        today_visit_fees = float(db.session.query(func.sum(Visit.amount_paid)).filter(Visit.visit_id.in_(v_ids), func.date(Visit.created_at) == today).scalar() or 0)
        total_visits_count = Visit.query.filter(Visit.visit_id.in_(v_ids), Visit.status != 'deleted').count()

    # Total Income = Medicine + Consult
    total_income = total_med_rev + total_visit_fees
    month_income = month_med_rev + month_visit_fees
    year_income = year_med_rev + year_visit_fees
    today_income = today_med_rev + today_visit_fees

    # ── Today breakdown by payment type (Dimensionalized) ────────────────
    today_payment_q = []
    if bill_ids:
        today_payment_q = db.session.query(
            Bill.payment_type,
            func.sum(Bill.total_amount)
        ).filter(Bill.invoice_id.in_(bill_ids), func.date(Bill.created_at) == today).group_by(Bill.payment_type).all()
    
    today_by_payment = [{'type': (t or 'Other').upper(), 'value': float(v)} for t, v in today_payment_q if v]

    # ── Stock Current Total Asset Value ──────────────────────────────────
    _inv_value_q = db.session.query(func.sum(InventoryBatch.mrp * InventoryBatch.quantity)).filter(InventoryBatch.quantity > 0)
    if filter_location_id is not None:
        _inv_value_q = _inv_value_q.filter(InventoryBatch.location_id == filter_location_id)
    total_current_value = float(_inv_value_q.scalar() or 0)

    # ── Weekly and Daily distributions for "Busy Matrix" ────────────────
    # Query counts grouped by DOW (Day of Week) for overall traffic
    busy_dow_q = db.session.query(
        extract('dow', Visit.created_at).label('dow'),
        func.count(Visit.visit_id)
    ).filter(Visit.status != 'deleted')
    if v_ids:
        busy_dow_q = busy_dow_q.filter(Visit.visit_id.in_(v_ids))
    busy_dow = busy_dow_q.group_by('dow').all()
    
    # Map PostgreSQL DOW (0=Sun, 1=Mon...)
    dow_map = {1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 0: "Sun"}
    dow_data = [{"d": dow_map.get(int(d), str(d)), "c": c} for d, c in busy_dow]

    # ── 🟢 NEW INVENTORY SPECIFIC QUERIES ─────────────────────────────────
    # 1. Top Selling Products
    top_items_q = db.session.query(
        ProductMaster.item_name,
        func.sum(BillItem.quantity).label('qty'),
        func.sum(BillItem.total_value).label('rev')
    ).join(BillItem, ProductMaster.id == BillItem.product_id)\
    .group_by(ProductMaster.item_name)\
    .order_by(desc('qty'))\
    .limit(8).all()
    
    top_items = [{'name': t[0], 'qty_sold': float(t[1] or 0), 'revenue': float(t[2] or 0)} for t in top_items_q]

    # 2. Low Stock Warning
    low_stock_q = db.session.query(
        ProductMaster.item_name,
        func.sum(InventoryBatch.quantity).label('qty'),
        ProductMaster.min_stock_level
    ).join(InventoryBatch, ProductMaster.id == InventoryBatch.product_id)
    if filter_location_id is not None:
        low_stock_q = low_stock_q.filter(InventoryBatch.location_id == filter_location_id)
    low_stock_q = low_stock_q\
    .group_by(ProductMaster.id, ProductMaster.item_name, ProductMaster.min_stock_level)\
    .having(func.sum(InventoryBatch.quantity) <= ProductMaster.min_stock_level)\
    .order_by('qty').all()
    
    raw_stock_list = [{'name': l[0], 'qty': float(l[1] or 0), 'threshold': l[2]} for l in low_stock_q]
    out_of_stock = [s for s in raw_stock_list if s['qty'] <= 0]
    low_stock = [s for s in raw_stock_list if s['qty'] > 0]

    # 3. Expiring (Configurable horizon) - Partitioned into Expired vs Expiring Soon
    try:
        expiry_months = max(1, min(int(request.args.get('expiry_months', 6)), 24))
    except (ValueError, TypeError):
        expiry_months = 6
    expiry_horizon = today + timedelta(days=expiry_months * 30)
    expiring_q = db.session.query(
        ProductMaster.item_name,
        InventoryBatch.expiry_date,
        InventoryBatch.quantity
    ).join(InventoryBatch, ProductMaster.id == InventoryBatch.product_id)\
    .filter(InventoryBatch.quantity > 0, InventoryBatch.expiry_date <= expiry_horizon)
    if filter_location_id is not None:
        expiring_q = expiring_q.filter(InventoryBatch.location_id == filter_location_id)
    expiring_q = expiring_q.order_by(InventoryBatch.expiry_date).all()
    
    raw_expiring = []
    for e in expiring_q:
        raw_expiring.append({
            'name': e[0],
            'dt': e[1],
            'expiry': e[1].strftime('%Y-%m-%d') if e[1] else 'N/A',
            'qty': float(e[2] or 0)
        })
        
    expired = [{ 'name': x['name'], 'expiry': x['expiry'], 'qty': x['qty'] } for x in raw_expiring if x['dt'] and x['dt'] < today]
    expiring_soon = [{ 'name': x['name'], 'expiry': x['expiry'], 'qty': x['qty'] } for x in raw_expiring if x['dt'] and x['dt'] >= today]


    # Calculate custom date range if provided
    custom_data = None
    if custom_date_from and custom_date_to:
        # Invoices
        custom_pi_cost = float(db.session.query(func.sum(PurchaseInvoice.total_amount)).filter(
            PurchaseInvoice.invoice_number.in_([p.invoice_number for p in pi_q]),
            func.date(PurchaseInvoice.invoice_date) >= custom_date_from,
            func.date(PurchaseInvoice.invoice_date) <= custom_date_to,
            PurchaseInvoice.paid_date.isnot(None)
        ).scalar() or 0)

        # Ledger
        custom_ledger_base = db.session.query(ExpenseLedger).filter(
            ExpenseLedger.id.in_([x.id for x in ledger_base]),
            func.date(ExpenseLedger.created_at) >= custom_date_from,
            func.date(ExpenseLedger.created_at) <= custom_date_to
        ).all()
        custom_ledger_cost = sum(e.amount or 0 for e in custom_ledger_base)
        custom_outcome = custom_pi_cost + custom_ledger_cost

        # Medicine revenue
        custom_med_rev = float(db.session.query(func.sum(BillItem.total_value)).join(Bill).filter(
            Bill.invoice_id.in_(bill_ids),
            func.date(Bill.created_at) >= custom_date_from,
            func.date(Bill.created_at) <= custom_date_to
        ).scalar() or 0)

        # Visit fees
        custom_visit_fees = float(db.session.query(func.sum(Visit.amount_paid)).filter(
            Visit.visit_id.in_(v_ids),
            func.date(Visit.created_at) >= custom_date_from,
            func.date(Visit.created_at) <= custom_date_to
        ).scalar() or 0)

        custom_income = custom_med_rev + custom_visit_fees
        custom_data = {
            'income': custom_income,
            'outcome': custom_outcome,
            'net': custom_income - custom_outcome,
            'pharmRev': custom_med_rev,
            'consultRev': custom_visit_fees,
        }

    response_data = {
        # Master Dimension Splits ready for direct frontend feeding
        'all': {
            'income': total_income,
            'outcome': total_outcome,
            'net': total_income - total_outcome,
            'pharmRev': total_med_rev,
            'consultRev': total_visit_fees,
            'visits': total_visits_count
        },
        'year': {
            'income': year_income,
            'outcome': year_outcome,
            'net': year_income - year_outcome,
            'pharmRev': year_med_rev,
            'consultRev': year_visit_fees,
        },
        'month': {
            'income': month_income,
            'outcome': month_outcome,
            'net': month_income - month_outcome,
            'pharmRev': month_med_rev,
            'consultRev': month_visit_fees,
        },
        'today': {
            'income': today_income,
            'outcome': 0, # Ledger logic for single day outcomes usually zero unless explicitly logged today
            'net': today_income,
            'pharmRev': today_med_rev,
            'consultRev': today_visit_fees,
        },

        # Specific Detailed Breakdowns
        'ledger_expense_pie': ledger_distribution,
        'sitting_inventory_value': total_current_value,
        'busy_day_matrix': dow_data,
        'today_by_payment': today_by_payment,

        # Extended Inventory Data Modules for Dashboard
        'top_items': top_items,
        'low_stock': low_stock,
        'out_of_stock': out_of_stock,
        'expiring_soon': expiring_soon,
        'expired': expired,

        # Backwards compatibility hooks (legacy items just in case other pages read them)
        'total_purchase_cost': total_pi_cost,
        'medicine_revenue': total_med_rev,
        'total_visits': total_visits_count,
        'visit_fees_collected': total_visit_fees,
    }

    # Add custom date range data if provided
    if custom_data:
        response_data['custom'] = custom_data

    return jsonify(response_data), 200

@inventory.route('/inventory/<string:product_id>/history', methods=['GET'])
@require_auth
def get_inventory_history(product_id):
    """Returns paginated movement history for a specific inventory item"""
    product = ProductMaster.query.get(product_id)
    if not product:
        return jsonify({'error': 'Product not found'}), 404

    try:
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 50))
    except ValueError:
        return jsonify({'error': 'Invalid page or limit parameter'}), 400

    records = (
        InventoryHistory.query
        .filter_by(product_id=product_id)
        .order_by(InventoryHistory.timestamp.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )

    history = []
    for r in records:
        history.append({
            'id': r.id,
            'type': r.type,
            'change_amount': r.change_amount,
            'batch_id': r.batch_id,
            'bill_id': r.bill_id,
            'timestamp': r.timestamp.isoformat() if r.timestamp else None,
        })

    return jsonify({
        'product_id': product_id,
        'history': history,
        'page': page,
        'limit': limit,
    }), 200

@inventory.route('/inventory/<string:id>/batches', methods=['GET'])
@require_auth
def get_inventory_batches(id):
    """Returns all active batches for a specific inventory item"""
    batches = InventoryBatch.query.filter_by(product_id=id).filter(InventoryBatch.quantity > 0).all()
    
    results = []
    for b in batches:
        vendor_name = None
        if b.purchase_invoice_number:
            inv = PurchaseInvoice.query.get(b.purchase_invoice_number)
            if inv: vendor_name = inv.vendor_name
            
        results.append({
            'id': b.id,
            'quantity': b.quantity,
            'expiry_date': b.expiry_date.strftime('%m/%y') if b.expiry_date else None,
            'mrp': float(b.mrp) if b.mrp else 0.0,
            'purchase_rate': float(b.purchase_rate) if b.purchase_rate else 0.0,
            'vendor': vendor_name,
            'invoice_number': b.purchase_invoice_number,
            'batch_number': b.batch_number
        })
        
    return jsonify(results), 200

@inventory.route('/inventory', methods=['POST'])
@require_auth
def add_inventory_item():
    """Creates a new Master Item (No stock initially)"""
    data = request.get_json()
    new_item = ProductMaster(
        id=ProductMaster.generate_item_id(),
        item_name=data['item_name'],
        min_stock_level=data.get('min_stock_level', 10),
        min_stock_override='min_stock_level' in data,
        manufacturer=data.get('supplier', ''),
        category=data.get('category', ''),
        pack_size=normalize_pack_size(data.get('pack_size', '')),
        hsn_code=data.get('hsn_code', ''),
        created_by_user_id=g.current_user.get('user_id'),
    )
    db.session.add(new_item)
    db.session.commit()

    log_activity(
        action='CREATE',
        resource_type='inventory_product',
        resource_id=new_item.id,
        resource_label=data['item_name'],
        user_id=g.current_user.get('user_id'),
        username=g.current_user.get('username'),
        ip_address=request.remote_addr,
    )

    return jsonify({'message': 'Master Item added', 'id': new_item.id}), 201

@inventory.route('/inventory/<string:id>', methods=['PUT'])
@require_auth
def update_inventory_item(id):
    item = ProductMaster.query.get_or_404(id)
    data = request.get_json()

    changed_fields = []

    if 'item_name' in data:
        if item.item_name != data['item_name']:
            changed_fields.append('item_name')
        item.item_name = data['item_name']
    if 'category' in data:
        if item.category != data['category']:
            changed_fields.append('category')
        item.category = data['category']
    if 'min_stock_level' in data:
        try:
            new_val = int(float(data['min_stock_level']))
        except (ValueError, TypeError):
            new_val = item.min_stock_level
        if item.min_stock_level != new_val:
            changed_fields.append('min_stock_level')
        item.min_stock_level = new_val
        # If caller explicitly resets override to False, honour it; otherwise mark as custom
        if 'min_stock_override' in data and data['min_stock_override'] is False:
            item.min_stock_override = False
        else:
            item.min_stock_override = True
            changed_fields.append('min_stock_override')
    elif 'min_stock_override' in data and data['min_stock_override'] is False:
        # Allow resetting to default without changing the value
        item.min_stock_override = False
        if 'min_stock_override' not in changed_fields:
            changed_fields.append('min_stock_override')
    if 'pack_size' in data:
        if item.pack_size != normalize_pack_size(data['pack_size']):
            changed_fields.append('pack_size')
        item.pack_size = normalize_pack_size(data['pack_size'])
    if 'hsn_code' in data:
        if item.hsn_code != data['hsn_code']:
            changed_fields.append('hsn_code')
        item.hsn_code = data['hsn_code']
    if 'formula' in data:
        new_formula = data['formula']
        if item.formula != new_formula:
            changed_fields.append('formula')
        item.formula = new_formula
    if 'manufacturer' in data:
        if item.manufacturer != data['manufacturer']:
            changed_fields.append('manufacturer')
        item.manufacturer = data['manufacturer']
    if isinstance(data.get('racks'), dict):
        # {location_id: rack} -- per-clinic racks; a blank value clears that clinic's.
        current = racks_by_product([item.id]).get(item.id, {})
        for loc_key, new_rack in data['racks'].items():
            try:
                loc_id = int(loc_key)
            except (ValueError, TypeError):
                continue
            new_rack = (new_rack or '').strip()
            if (current.get(loc_id) or '') != new_rack:
                if 'rack_location' not in changed_fields:
                    changed_fields.append('rack_location')
                set_rack(item.id, loc_id, new_rack)
    if 'gst_rate' in data:
        new_gst = float(data['gst_rate']) if data['gst_rate'] is not None else 0.0
        if item.gst_rate != new_gst:
            changed_fields.append('gst_rate')
        item.gst_rate = new_gst

    if changed_fields:
        hist = InventoryHistory(
            product_id=id,
            change_amount=0,
            type='ADJUSTMENT',
            notes=f"Item fields updated: {', '.join(changed_fields)}",
            user_id=g.current_user.get('user_id'),
            username=g.current_user.get('username'),
        )
        db.session.add(hist)

    db.session.commit()

    log_activity(
        action='UPDATE',
        resource_type='inventory_product',
        resource_id=id,
        resource_label=item.item_name,
        details=f"Fields: {', '.join(changed_fields)}" if changed_fields else None,
        user_id=g.current_user.get('user_id'),
        username=g.current_user.get('username'),
        ip_address=request.remote_addr,
    )

    return jsonify({'message': 'Item updated successfully'}), 200

@inventory.route('/inventory/products/apply_default_min_stock', methods=['PATCH'])
@require_auth
@require_admin
def apply_default_min_stock():
    data = request.get_json() or {}
    try:
        default_val = int(data.get('default_min_stock', 10))
        if default_val < 1:
            return jsonify({'error': 'default_min_stock must be >= 1'}), 400
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid default_min_stock value'}), 400

    updated = ProductMaster.query.filter_by(min_stock_override=False).update(
        {'min_stock_level': default_val},
        synchronize_session=False,
    )
    db.session.commit()
    log_activity(
        action='UPDATE',
        resource_type='inventory_product',
        resource_id='BULK',
        resource_label=f'Default min stock set to {default_val} ({updated} products)',
        user_id=g.current_user.get('user_id'),
        username=g.current_user.get('username'),
        ip_address=request.remote_addr,
    )
    return jsonify({'updated': updated}), 200

@inventory.route('/inventory/<string:id>', methods=['DELETE'])
@require_auth
@require_admin
def delete_inventory_item(id):
    """
    Restricted physical deletion of a Product from Master Inventory.
    Safeguards historical billing snapshots while purging active stock data.
    """
    item = ProductMaster.query.get_or_404(id)
    item_name = item.item_name
    
    try:
        # Step 1: Maintain transactional context by nullifying the FK link in Bills rather than cascading deletion
        BillItem.query.filter_by(product_id=id).update({"product_id": None}, synchronize_session=False)
        
        # Step 2: Hard purge active operational records tying storage to the product ID
        InventoryHistory.query.filter_by(product_id=id).delete(synchronize_session=False)
        # Transfer lines reference this product's batches (the slip header stays).
        StockTransferItem.query.filter_by(product_id=id).delete(synchronize_session=False)
        InventoryBatch.query.filter_by(product_id=id).delete(synchronize_session=False)
        
        # Step 3: Finalize master table deletion
        db.session.delete(item)
        db.session.commit()
        
        log_activity(
            action='DELETE',
            resource_type='inventory_product',
            resource_id=id,
            resource_label=item_name,
            details='Full inventory node purge executed',
            user_id=g.current_user.get('user_id'),
            username=g.current_user.get('username'),
            ip_address=request.remote_addr,
        )
        return jsonify({'message': f'Product {item_name} has been permanently expunged.'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'Database rollback executed due to constraint fault: {str(e)}'}), 500

@inventory.route('/inventory/batch/<int:id>', methods=['PUT'])
@require_auth
def update_inventory_batch(id):
    batch = InventoryBatch.query.get_or_404(id)
    data = request.get_json()
    
    changes = []
    
    if 'expiry_date' in data:
        try:
            new_exp = parse_expiry_date(data['expiry_date'])
            if new_exp and batch.expiry_date != new_exp:
                changes.append(f"Expiry: {batch.expiry_date} -> {new_exp}")
                batch.expiry_date = new_exp
        except ValueError:
            pass 
            
    if 'quantity' in data:
        try:
            new_qty = int(data['quantity'])
            if batch.quantity != new_qty:
                diff = new_qty - batch.quantity
                changes.append(f"Qty: {batch.quantity} -> {new_qty}")
                batch.quantity = new_qty
                
                hist = InventoryHistory(
                    product_id=batch.product_id,
                    batch_id=batch.id,
                    change_amount=diff,
                    type='ADJUSTMENT',
                    notes='Manual Batch Update',
                    user_id=g.current_user.get('user_id'),
                    username=g.current_user.get('username'),
                )
                db.session.add(hist)
        except: pass
        
    if 'mrp' in data:
        try:
            batch.mrp = float(data['mrp'])
        except: pass

    if 'purchase_rate' in data:
        try:
            batch.purchase_rate = float(data['purchase_rate'])
        except: pass

    if 'gst_rate' in data:
        try:
            batch.gst_rate = float(data['gst_rate'])
        except: pass

    if changes:
        db.session.commit()
        log_activity(
            action='UPDATE',
            resource_type='inventory_batch',
            resource_id=str(id),
            resource_label=f"Batch {id} ({batch.product_id})",
            details='; '.join(changes),
            user_id=g.current_user.get('user_id'),
            username=g.current_user.get('username'),
            ip_address=request.remote_addr,
        )
        return jsonify({'message': 'Batch updated', 'changes': changes}), 200
    else:
        db.session.commit()
        return jsonify({'message': 'No significant changes or just price updated'}), 200

@inventory.route('/inventory/search', methods=['GET'])
@require_auth
def search_inventory():
    query = request.args.get('q', '').lower().strip()
    if not query: return jsonify([])

    # Billing passes the bill's clinic: in-stock counts then cover only that
    # clinic's batches plus legacy batches with no clinic -- exactly what
    # create_bill is allowed to consume. Without it: all clinics (old behavior).
    loc_param = request.args.get('location_id')
    stock_location_id = int(loc_param) if loc_param and loc_param.isdigit() else None

    base_q = ProductMaster.query
    
    found_items = base_q.filter(
        (func.lower(ProductMaster.item_name).contains(query)) |
        (func.lower(ProductMaster.manufacturer).contains(query)) |
        (func.lower(ProductMaster.generic_tags).contains(query)) |
        (func.lower(ProductMaster.formula).contains(query)) |
        (func.lower(ProductMaster.id).contains(query))
    ).limit(20).all()

    # Vendor names for active stock, scoped to just the matched products
    product_ids = [item.id for item in found_items]
    vendors_map: dict = {}
    if product_ids:
        vendor_rows = db.session.query(
            InventoryBatch.product_id,
            PurchaseInvoice.vendor_name
        ).join(
            PurchaseInvoice,
            InventoryBatch.purchase_invoice_number == PurchaseInvoice.invoice_number
        ).filter(
            InventoryBatch.product_id.in_(product_ids),
            InventoryBatch.quantity > 0,
            PurchaseInvoice.vendor_name.isnot(None),
        ).distinct().all()
        for pid, vname in vendor_rows:
            if pid not in vendors_map:
                vendors_map[pid] = []
            if vname and vname not in vendors_map[pid]:
                vendors_map[pid].append(vname)

    rack_map = racks_by_product(product_ids)
    rack_locs = active_locations()

    results = []
    for item in found_items:
        qty_q = db.session.query(func.sum(InventoryBatch.quantity)).filter(
            InventoryBatch.product_id == item.id,
            InventoryBatch.quantity > 0
        )
        if stock_location_id is not None:
            qty_q = qty_q.filter(
                (InventoryBatch.location_id == stock_location_id) | InventoryBatch.location_id.is_(None)
            )
        total_qty = qty_q.scalar() or 0

        max_mrp = db.session.query(func.max(InventoryBatch.mrp)).filter(
            InventoryBatch.product_id == item.id
        ).scalar() or 0.0

        results.append({
            'id': item.id,
            'item_name': item.item_name,
            'manufacturer': item.manufacturer,
            'gst_rate': float(item.gst_rate) if item.gst_rate else 0,
            'vendors': vendors_map.get(item.id, []),
            'formula': item.formula,
            # Billing passes the bill's clinic, so staff see their own shelf.
            'rack_location': rack_label(rack_map.get(item.id, {}), rack_locs, stock_location_id),
            'racks': {str(k): v for k, v in rack_map.get(item.id, {}).items()},
            'total_qty': total_qty,
            'price': float(max_mrp),
            'pack_size': item.pack_size,
            'substitutes': []
        })

    return jsonify(results), 200

@inventory.route('/inventory/export', methods=['GET'])
@require_auth
@require_doctor
def export_inventory():
    output = io.StringIO()
    writer = csv.writer(output)
    rack_locs = active_locations()
    rack_map = racks_by_product()

    writer.writerow([
        'Product ID', 'Item Name', 'Pack Size', 'Category', 'HSN Code',
        'Min Stock', 'Manufacturer', 'Product GST Rate', 'Generic Tags', 'Formula',
    ] + [rack_header(l.name) for l in rack_locs] + [
        'Batch Number', 'Expiry Date', 'MRP', 'Purchase Rate',
        'Batch GST Rate', 'GST Amount', 'Quantity', 'Initial Quantity', 'Free Quantity',
    ])

    products = ProductMaster.query.order_by(ProductMaster.item_name).all()

    for product in products:
        batches = InventoryBatch.query.filter_by(product_id=product.id).order_by(InventoryBatch.expiry_date.asc()).all()
        product_row = [
            product.id,
            product.item_name,
            product.pack_size or '',
            product.category or '',
            product.hsn_code or '',
            product.min_stock_level,
            product.manufacturer or '',
            f"{float(product.gst_rate or 0):.2f}",
            product.generic_tags or '',
            product.formula or '',
        ] + [rack_map.get(product.id, {}).get(l.id, '') for l in rack_locs]
        # Quantities are written in tablets (stock is stored in packs), the
        # same unit the import reads. MRP stays per pack.
        upp = pack_multiplier(product.pack_size)
        if batches:
            for batch in batches:
                writer.writerow(product_row + [
                    batch.batch_number or '',
                    batch.expiry_date.strftime('%m/%y') if batch.expiry_date else '',
                    f"{float(batch.mrp or 0):.2f}",
                    f"{float(batch.purchase_rate or 0):.2f}",
                    f"{float(batch.gst_rate or 0):.2f}",
                    f"{float(batch.gst_amount or 0):.2f}",
                    round(float(batch.quantity or 0) * upp),
                    round(float(batch.initial_quantity or 0) * upp),
                    round(float(batch.free_quantity or 0) * upp),
                ])
        else:
            writer.writerow(product_row + ['', '', '', '', '', '', '', '', ''])

    output.seek(0)

    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'inventory_export_{get_ist_now().strftime("%Y%m%d")}.csv'
    )

@inventory.route('/inventory/export/edit', methods=['GET'])
@require_auth
@require_doctor
def export_inventory_edit():
    from models import Location
    scope = request.args.get('scope', 'all')  # 'all' or a location_id integer string

    if scope == 'all':
        active_locs = Location.query.filter_by(is_active=True).order_by(Location.name).all()
    else:
        try:
            loc = db.session.get(Location, int(scope))
        except (ValueError, TypeError):
            return jsonify({'error': 'Invalid scope'}), 400
        if not loc:
            return jsonify({'error': 'Location not found'}), 404
        active_locs = [loc]

    output = io.StringIO()
    writer = csv.writer(output)

    # Per clinic: "<Clinic>" (quantity) then "<Clinic> Rack".
    loc_headers = []
    for l in active_locs:
        loc_headers += [l.name, rack_header(l.name)]
    writer.writerow([
        'Product ID', 'Item Name', 'Pack Size', 'Formula',
        'Category', 'Manufacturer', 'Min Stock', 'MRP', 'Expiry Date',
    ] + loc_headers)
    rack_map = racks_by_product()

    products = ProductMaster.query.order_by(ProductMaster.item_name).all()

    for product in products:
        overall_mrp = 0.0
        earliest_expiry = None
        loc_qtys = []

        for loc in active_locs:
            batches = InventoryBatch.query.filter_by(
                product_id=product.id,
                location_id=loc.id,
            ).filter(InventoryBatch.quantity > 0).all()

            loc_qty = sum(float(b.quantity or 0) for b in batches)
            # In tablets, the unit the import reads (stock is stored in packs).
            loc_qtys.append(round(loc_qty * pack_multiplier(product.pack_size)))
            loc_qtys.append(rack_map.get(product.id, {}).get(loc.id, ''))

            for b in batches:
                if b.mrp and float(b.mrp) > overall_mrp:
                    overall_mrp = float(b.mrp)
                if b.expiry_date:
                    if earliest_expiry is None or b.expiry_date < earliest_expiry:
                        earliest_expiry = b.expiry_date

        expiry_str = earliest_expiry.strftime('%m/%y') if earliest_expiry else ''
        mrp_str = f"{overall_mrp:.2f}" if overall_mrp else ''

        writer.writerow([
            product.id,
            product.item_name,
            product.pack_size or '',
            product.formula or '',
            product.category or '',
            product.manufacturer or '',
            product.min_stock_level if product.min_stock_level is not None else '',
            mrp_str,
            expiry_str,
        ] + loc_qtys)

    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'inventory_edit_{get_ist_now().strftime("%Y%m%d")}.csv'
    )

KNOWN_IMPORT_FIELDS = {
    'product id', 'item name', 'pack size', 'formula', 'category',
    'manufacturer', 'mrp', 'expiry date', 'manufacture date',
    'quantity', 'batch number', 'purchase rate', 'batch gst rate',
    'product gst rate', 'hsn code', 'min stock', 'generic tags',
    'initial quantity', 'free quantity', 'gst amount', 'rack location',
}

@inventory.route('/inventory/import/parse-headers', methods=['POST'])
@require_auth
@require_doctor
def parse_import_headers():
    from models import Location
    if 'file' not in request.files:
        return jsonify({'error': 'No file'}), 400
    file = request.files['file']
    try:
        stream = io.StringIO(file.stream.read().decode('UTF8'), newline=None)
        reader = csv.DictReader(stream)
        headers = list(reader.fieldnames or [])
    except Exception as e:
        return jsonify({'error': f'Could not read file: {e}'}), 400

    if not headers:
        return jsonify({'error': 'Empty or unreadable CSV'}), 400

    location_names = {l.name.lower(): l.name for l in Location.query.filter_by(is_active=True).all()}

    known_fields = []
    known_clinics = []
    known_clinic_racks = []
    unknown = []

    for h in headers:
        h_lower = h.strip().lower()
        rack_clinic = rack_header_clinic(h, location_names.values())
        if h_lower in KNOWN_IMPORT_FIELDS:
            known_fields.append(h)
        elif h_lower in location_names:
            known_clinics.append({'header': h, 'location_name': location_names[h_lower]})
        elif rack_clinic:
            known_clinic_racks.append({'header': h, 'location_name': rack_clinic})
        else:
            unknown.append(h)

    return jsonify({
        'headers': headers,
        'known_fields': known_fields,
        'known_clinics': known_clinics,
        'known_clinic_racks': known_clinic_racks,
        'unknown': unknown,
        'needs_mapping': len(unknown) > 0,
    })

@inventory.route('/inventory/invoices/<invoice_number>/export', methods=['GET'])
@require_auth
def export_invoice(invoice_number):
    batches = InventoryBatch.query.filter_by(purchase_invoice_number=invoice_number).all()
    
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Product Name', 'Batch', 'Pack', 'GST', 'Quantity', 'MRP', 'Rate', 'Expiry', 'Total Amount'])
    
    for b in batches:
        product = ProductMaster.query.get(b.product_id)
        p_name = product.item_name if product else 'Unknown'
        p_pack = product.pack_size if product else ''
        
        writer.writerow([
            p_name,
            b.batch_number or '',
            p_pack,
            f"{float(b.gst_rate)}%" if b.gst_rate else '',
            b.quantity,
            b.mrp,
            b.purchase_rate,
            b.expiry_date,
            (float(b.quantity) * float(b.purchase_rate or 0))
        ])
        
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name=f'invoice_{invoice_number}.csv'
    )

def _set_in_stock_expiry(product_id, expiry_date, location_id=None):
    """Give every in-stock batch of an item one expiry date: only the batches
    at location_id when given, else at all locations. Sold-out (qty 0)
    batches keep theirs.

    For Overwrite-mode CSV rows with no batch number (the Edit Inventory
    export): such a row has one Expiry Date per item and can't be matched to
    a single batch, so it applies to all the item's stock. Caller commits."""
    q = InventoryBatch.query.filter(
        InventoryBatch.product_id == product_id,
        InventoryBatch.quantity > 0,
    )
    if location_id is not None:
        q = q.filter(InventoryBatch.location_id == location_id)
    for b in q.all():
        b.expiry_date = expiry_date


@inventory.route('/inventory/import', methods=['POST'])
@require_auth
@require_doctor
def import_inventory():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400
    file = request.files['file']
    mode = request.form.get('mode', 'update')

    try:
        default_min_stock = int(request.args.get('default_min_stock', 10))
        if default_min_stock < 1:
            default_min_stock = 10
    except (ValueError, TypeError):
        default_min_stock = 10

    import json as _json
    try:
        field_mapping = _json.loads(request.form.get('field_mapping', '{}') or '{}')
    except Exception:
        field_mapping = {}
    try:
        clinic_mapping = _json.loads(request.form.get('clinic_mapping', '{}') or '{}')
        clinic_mapping = {k: int(v) for k, v in clinic_mapping.items()}
    except Exception:
        clinic_mapping = {}
    # Columns the user mapped to a clinic's rack: {"<header>": location_id}.
    try:
        rack_mapping = {k: int(v) for k, v in
                        (_json.loads(request.form.get('rack_mapping', '{}') or '{}')).items()}
    except Exception:
        rack_mapping = {}
    # Per-row choices from the duplicate review step
    # (POST /inventory/import/check-duplicates): {"<row index>":
    # "existing:<product id>" | "row:<earlier row index>" | "new"}.
    try:
        row_decisions = {str(k): str(v) for k, v in
                         (_json.loads(request.form.get('row_decisions', '{}') or '{}')).items()}
    except Exception:
        row_decisions = {}
    product_for_row = {}   # row index -> product used, for "row:<k>" decisions

    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400
        
    try:
        import_id = f"IMPORT-{get_ist_now().strftime('%Y%m%d-%H%M%S')}"
        source_type = f"CSV_{mode.upper()}"
        
        # PRE-FLUSH PARENT INVOICE: To satisfy Foreign Key constraints on Batch Inserts inside the loop
        sys_invoice = PurchaseInvoice(
            invoice_number=import_id,
            vendor_name="System Import",
            total_amount=0,
            source=source_type,
            image_path=""
        )
        db.session.add(sys_invoice)
        db.session.flush()

        total_import_value = 0
        warnings_list = []

        stream = io.StringIO(file.stream.read().decode("UTF8"), newline=None)
        csv_input = csv.DictReader(stream)

        if field_mapping and csv_input.fieldnames:
            csv_input.fieldnames = [
                field_mapping.get(h, h) for h in csv_input.fieldnames
            ]

        if not csv_input.fieldnames:
             return jsonify({'error': 'Empty CSV'}), 400
             
        processed_count = 0

        from models import Location as _Location
        loc_name_to_id = {l.name: l.id for l in _Location.query.filter_by(is_active=True).all()}
        clinic_cols = {}
        if csv_input.fieldnames:
            for h in csv_input.fieldnames:
                if h in clinic_mapping:
                    clinic_cols[h] = clinic_mapping[h]
                elif h in loc_name_to_id:
                    clinic_cols[h] = loc_name_to_id[h]
        # "<Clinic> Rack" columns -> that clinic's rack.
        rack_cols = {}
        for h in csv_input.fieldnames or []:
            if h in rack_mapping:
                rack_cols[h] = rack_mapping[h]
            else:
                rack_clinic = rack_header_clinic(h, loc_name_to_id.keys())
                if rack_clinic:
                    rack_cols[h] = loc_name_to_id[rack_clinic]
        # A file with only the old single "Rack Location" column: that rack
        # goes to the clinics whose quantity columns are in the file, or to
        # every clinic when it has none (same meaning as before: one rack).
        legacy_rack_clinics = sorted(set(clinic_cols.values())) or list(loc_name_to_id.values())
        # Clinic quantity/rack columns are never read as a named field (a
        # clinic called e.g. "Rack Road" must not be taken for the rack).
        clinic_headers = set(clinic_cols) | set(rack_cols)

        for row_idx, row in enumerate(csv_input):
            def get_val(keys):
                for k in keys:
                    for exist_k in row.keys():
                        if exist_k in clinic_headers:
                            continue
                        if exist_k and k.lower() in exist_k.lower(): return row[exist_k]
                return None

            # ── Field extraction (supports both old and new header names) ──
            name = get_val(['Item Name', 'name', 'item', 'Item'])
            if not name:
                continue

            # A bare number ("20") means a strip/pack of 20 -> "20's pack".
            pack_size = normalize_pack_size(get_val(['Pack Size', 'pack', 'packs', 'Pack']) or '')
            product_id_csv = (get_val(['Product ID']) or '').strip()

            # Product lookup: a duplicate-review decision wins; otherwise by
            # ID first (if provided), then by name+pack.
            decision = row_decisions.get(str(row_idx), '')
            if decision.startswith('existing:'):
                item = db.session.get(ProductMaster, decision.split(':', 1)[1])
            elif decision.startswith('row:'):
                item = product_for_row.get(decision.split(':', 1)[1])
            elif decision == 'new':
                item = None
            elif product_id_csv:
                item = ProductMaster.query.get(product_id_csv)
            else:
                name_q = ProductMaster.query.filter(func.lower(ProductMaster.item_name) == name.strip().lower())
                if pack_size:
                    name_q = name_q.filter(ProductMaster.pack_size == pack_size.strip())
                item = name_q.first()

            raw_min_stock = get_val(['Min Stock', 'min', 'Min Stock Level'])
            if raw_min_stock is not None and str(raw_min_stock).strip() != '':
                try:
                    min_stock_val = int(float(raw_min_stock))
                    if min_stock_val < 1:
                        min_stock_val = default_min_stock
                        min_stock_is_custom = False
                    else:
                        min_stock_is_custom = True
                except (ValueError, TypeError):
                    min_stock_val = default_min_stock
                    min_stock_is_custom = False
            else:
                min_stock_val = default_min_stock
                min_stock_is_custom = False

            if not item:
                new_id = product_id_csv if product_id_csv else ProductMaster.generate_item_id()
                item = ProductMaster(
                    id=new_id,
                    item_name=name.strip(),
                    pack_size=pack_size.strip(),
                    category=get_val(['Category', 'cat']) or '',
                    min_stock_level=min_stock_val,
                    min_stock_override=min_stock_is_custom,
                    manufacturer=get_val(['Manufacturer', 'mfg', 'manufacturer']) or '',
                    hsn_code=get_val(['HSN Code', 'hsn']) or '',
                    generic_tags=get_val(['Generic Tags', 'tags']) or '',
                    formula=get_val(['Formula', 'formula']) or '',
                )
                try:
                    item.gst_rate = float(str(get_val(['Product GST Rate', 'Product GST', 'gst_rate']) or '0').replace('%', ''))
                except (ValueError, TypeError):
                    pass
                db.session.add(item)
                db.session.flush()
                product_for_row[str(row_idx)] = item
            else:
                product_for_row[str(row_idx)] = item
                # Update product master fields if provided in CSV
                cat = get_val(['Category', 'cat'])
                if cat: item.category = cat
                if raw_min_stock is not None and str(raw_min_stock).strip() != '':
                    item.min_stock_level = min_stock_val
                    item.min_stock_override = min_stock_is_custom
                mfg = get_val(['Manufacturer', 'mfg', 'manufacturer'])
                if mfg: item.manufacturer = mfg
                hsn = get_val(['HSN Code', 'hsn'])
                if hsn: item.hsn_code = hsn
                tags = get_val(['Generic Tags', 'tags'])
                if tags: item.generic_tags = tags
                formula = get_val(['Formula', 'formula'])
                if formula: item.formula = formula
                # Pack size edited in the spreadsheet (item matched by ID).
                if pack_size and item.pack_size != pack_size:
                    item.pack_size = pack_size
                pgst = get_val(['Product GST Rate', 'Product GST', 'gst_rate'])
                if pgst:
                    try:
                        item.gst_rate = float(str(pgst).replace('%', ''))
                    except (ValueError, TypeError):
                        pass

            # ── Racks: "<Clinic> Rack" columns, else the old single column.
            # A blank cell leaves that clinic's rack as it is. ────────────────
            legacy_rack = (get_val(['Rack Location', 'rack']) or '').strip()
            if legacy_rack:
                for loc_id in legacy_rack_clinics:
                    set_rack(item.id, loc_id, legacy_rack)
            for col_header, loc_id in rack_cols.items():
                rack_val = (row.get(col_header) or '').strip()
                if rack_val:
                    set_rack(item.id, loc_id, rack_val)
            db.session.flush()

            # ── Quantities in the file are TABLETS (single units); stock is
            # stored in packs, so divide by tablets-per-pack ("15's pack" ->
            # 15; ml/gm items -> 1). MRP stays per pack. ────────────────────
            units_per_pack = pack_multiplier(item.pack_size)

            def to_packs(raw):
                try:
                    return round(float(raw or 0) / units_per_pack, 2)
                except (ValueError, TypeError):
                    return 0.0

            # ── Per-clinic qty columns ──────────────────────────────────────────
            has_clinic_cols = bool(clinic_cols) and any(h in row for h in clinic_cols)

            if has_clinic_cols:
                for col_header, location_id in clinic_cols.items():
                    if col_header not in row:
                        continue
                    col_qty = to_packs(row[col_header])

                    if col_qty <= 0 and mode == 'update':
                        continue

                    mrp_str = get_val(['MRP', 'price', 'Max MRP']) or '0'
                    try:
                        mrp = float(mrp_str)
                    except (ValueError, TypeError):
                        mrp = 0.0

                    rate_str = get_val(['Purchase Rate', 'rate', 'Avg Purchase Rate']) or '0'
                    try:
                        rate = float(rate_str)
                    except (ValueError, TypeError):
                        rate = 0.0

                    gst_str = get_val(['Batch GST Rate', 'GST', 'tax', 'GST Rate']) or '0'
                    try:
                        gst_rate = float(str(gst_str).replace('%', ''))
                    except (ValueError, TypeError):
                        gst_rate = 0.0

                    batch_num = get_val(['Batch Number', 'Batch', 'batch no', 'Batch No']) or ''

                    exp_str = get_val(['Expiry Date', 'Expiry', 'exp', 'Earliest Expiry'])
                    expiry_date = parse_expiry_date(exp_str)

                    existing_batch = None
                    if batch_num and expiry_date:
                        existing_batch = InventoryBatch.query.filter_by(
                            product_id=item.id,
                            batch_number=batch_num,
                            expiry_date=expiry_date,
                            location_id=location_id,
                        ).first()
                    elif batch_num:
                        existing_batch = InventoryBatch.query.filter_by(
                            product_id=item.id,
                            batch_number=batch_num,
                            location_id=location_id,
                        ).first()

                    if existing_batch:
                        diff = col_qty - float(existing_batch.quantity)
                        if abs(diff) >= 0.005:
                            existing_batch.quantity = col_qty
                            db.session.add(InventoryHistory(
                                product_id=item.id,
                                batch_id=existing_batch.id,
                                change_amount=diff,
                                type='ADJUSTMENT',
                                notes=f'CSV Import {mode.capitalize()} — location batch update',
                                purchase_invoice_number=import_id,
                                user_id=g.current_user.get('user_id'),
                                username=g.current_user.get('username'),
                            ))
                            total_import_value += abs(diff) * mrp
                    elif mode == 'overwrite':
                        current_loc_qty = float(
                            db.session.query(func.sum(InventoryBatch.quantity))
                            .filter_by(product_id=item.id, location_id=location_id)
                            .scalar() or 0
                        )
                        diff = col_qty - current_loc_qty
                        if diff > 0:
                            batch = InventoryBatch(
                                product_id=item.id,
                                quantity=diff,
                                initial_quantity=diff,
                                mrp=mrp,
                                purchase_rate=rate,
                                gst_rate=gst_rate,
                                expiry_date=expiry_date,
                                purchase_invoice_number=import_id,
                                batch_number=batch_num or 'ADJUST',
                                location_id=location_id,
                            )
                            db.session.add(batch)
                            db.session.flush()
                            db.session.add(InventoryHistory(
                                product_id=item.id,
                                batch_id=batch.id,
                                change_amount=diff,
                                type='PURCHASE',
                                notes=f'CSV Import Overwrite — location {location_id}',
                                purchase_invoice_number=import_id,
                                user_id=g.current_user.get('user_id'),
                                username=g.current_user.get('username'),
                            ))
                            total_import_value += diff * mrp
                        elif diff < 0:
                            to_remove = abs(diff)
                            fifo_batches = InventoryBatch.query.filter_by(
                                product_id=item.id, location_id=location_id
                            ).filter(InventoryBatch.quantity > 0).order_by(
                                InventoryBatch.expiry_date.asc().nullslast()
                            ).all()
                            for fb in fifo_batches:
                                if to_remove <= 0:
                                    break
                                deduct = min(float(fb.quantity), to_remove)
                                fb.quantity = float(fb.quantity) - deduct
                                to_remove -= deduct
                    else:
                        batch = InventoryBatch(
                            product_id=item.id,
                            quantity=col_qty,
                            initial_quantity=col_qty,
                            mrp=mrp,
                            purchase_rate=rate,
                            gst_rate=gst_rate,
                            expiry_date=expiry_date,
                            purchase_invoice_number=import_id,
                            batch_number=batch_num or '',
                            location_id=location_id,
                        )
                        db.session.add(batch)
                        db.session.flush()
                        db.session.add(InventoryHistory(
                            product_id=item.id,
                            batch_id=batch.id,
                            change_amount=col_qty,
                            type='PURCHASE',
                            notes=f'CSV Import Update — location {location_id}',
                            purchase_invoice_number=import_id,
                            user_id=g.current_user.get('user_id'),
                            username=g.current_user.get('username'),
                        ))
                        total_import_value += col_qty * mrp
                    # The row's Expiry Date is the expiry of all the item's
                    # stock at this clinic, whether or not the quantity moved
                    # (above, it only reached a newly created batch).
                    if mode == 'overwrite' and expiry_date and not batch_num:
                        _set_in_stock_expiry(item.id, expiry_date, location_id)
                    processed_count += 1
                continue  # Skip the generic single-batch logic below

            qty_str = get_val(['Quantity', 'qty', 'Total Quantity']) or '0'
            qty = to_packs(qty_str)

            # Skip zero-qty rows in update mode ONLY if the CSV actually has a Quantity column.
            # If there is no Quantity column (e.g. Edit Inventory format without clinic cols),
            # still process the row so MRP/Expiry can be written to existing batches.
            has_qty_col = any('quantity' in (k or '').lower() for k in (csv_input.fieldnames or []))
            if qty <= 0 and mode == 'update' and has_qty_col:
                continue

            mrp_str = get_val(['MRP', 'price', 'Max MRP']) or '0'
            try:
                mrp = float(mrp_str)
            except (ValueError, TypeError):
                mrp = 0.0

            rate_str = get_val(['Purchase Rate', 'rate', 'Avg Purchase Rate']) or '0'
            try:
                rate = float(rate_str)
            except (ValueError, TypeError):
                rate = 0.0

            gst_str = get_val(['Batch GST Rate', 'GST', 'tax', 'GST Rate']) or '0'
            try:
                gst_rate = float(str(gst_str).replace('%', ''))
            except (ValueError, TypeError):
                gst_rate = 0.0

            batch_num = get_val(['Batch Number', 'Batch', 'batch no', 'Batch No']) or ''

            exp_str = get_val(['Expiry Date', 'Expiry', 'exp', 'Earliest Expiry'])
            expiry_date = parse_expiry_date(exp_str)

            initial_raw = get_val(['Initial Quantity', 'initial_qty'])
            initial_qty = to_packs(initial_raw) if (initial_raw or '').strip() else qty
            free_qty = to_packs(get_val(['Free Quantity', 'free_qty']))
            
            # Try to find an existing batch to update in place (match by batch_number + expiry_date)
            existing_batch = None
            if batch_num and expiry_date:
                existing_batch = InventoryBatch.query.filter_by(
                    product_id=item.id,
                    batch_number=batch_num,
                    expiry_date=expiry_date,
                ).first()
            elif batch_num:
                existing_batch = InventoryBatch.query.filter_by(
                    product_id=item.id,
                    batch_number=batch_num,
                ).first()

            if existing_batch:
                # Update batch-level fields in place
                existing_batch.mrp = mrp
                existing_batch.purchase_rate = rate
                existing_batch.gst_rate = gst_rate
                if expiry_date:
                    existing_batch.expiry_date = expiry_date

                diff = qty - float(existing_batch.quantity)
                if abs(diff) >= 0.005:
                    existing_batch.quantity = qty
                    hist = InventoryHistory(
                        product_id=item.id,
                        batch_id=existing_batch.id,
                        change_amount=diff,
                        type='ADJUSTMENT',
                        notes=f'CSV Import {mode.capitalize()} — batch update',
                        purchase_invoice_number=import_id,
                        user_id=g.current_user.get('user_id'),
                        username=g.current_user.get('username'),
                    )
                    db.session.add(hist)
                    total_import_value += abs(diff) * mrp

            elif mode == 'overwrite':
                # No matching batch found — diff against total product qty
                db.session.flush()
                current_qty = float(db.session.query(func.sum(InventoryBatch.quantity)).filter(InventoryBatch.product_id == item.id).scalar() or 0)
                diff = qty - current_qty

                if abs(diff) < 0.005:
                    pass  # no change needed
                elif diff > 0:
                    batch = InventoryBatch(
                        product_id=item.id,
                        quantity=diff,
                        initial_quantity=diff,
                        mrp=mrp,
                        purchase_rate=rate,
                        gst_rate=gst_rate,
                        expiry_date=expiry_date,
                        purchase_invoice_number=import_id,
                        batch_number=batch_num or 'ADJUST'
                    )
                    db.session.add(batch)
                    db.session.flush()
                    hist = InventoryHistory(
                        product_id=item.id,
                        batch_id=batch.id,
                        change_amount=diff,
                        type='ADJUSTMENT',
                        notes='CSV Import Overwrite — stock increase',
                        purchase_invoice_number=import_id,
                        user_id=g.current_user.get('user_id'),
                        username=g.current_user.get('username'),
                    )
                    db.session.add(hist)
                    total_import_value += diff * mrp
                else:
                    to_reduce = abs(diff)
                    fifo_batches = InventoryBatch.query.filter(
                        InventoryBatch.product_id == item.id,
                        InventoryBatch.quantity > 0
                    ).order_by(InventoryBatch.expiry_date.asc()).all()

                    for fb in fifo_batches:
                        if to_reduce <= 0:
                            break
                        take = min(float(fb.quantity), to_reduce)
                        fb.quantity = float(fb.quantity) - take
                        to_reduce -= take

                    if to_reduce > 0.005:
                        warnings_list.append(
                            f"{name}: insufficient stock — could only reduce by "
                            f"{(abs(diff) - to_reduce) * units_per_pack:.0f} of {abs(diff) * units_per_pack:.0f} tablets requested"
                        )

                    hist = InventoryHistory(
                        product_id=item.id,
                        batch_id=None,
                        change_amount=diff,
                        type='ADJUSTMENT',
                        notes='CSV Import Overwrite — stock reduction (FIFO)',
                        purchase_invoice_number=import_id,
                        user_id=g.current_user.get('user_id'),
                        username=g.current_user.get('username'),
                    )
                    db.session.add(hist)

            elif mode == 'update':
                # No matching batch — create a new one
                batch = InventoryBatch(
                    product_id=item.id,
                    quantity=qty,
                    initial_quantity=initial_qty,
                    free_quantity=free_qty,
                    mrp=mrp,
                    purchase_rate=rate,
                    gst_rate=gst_rate,
                    expiry_date=expiry_date,
                    purchase_invoice_number=import_id,
                    batch_number=batch_num
                )
                db.session.add(batch)
                total_import_value += (qty * mrp)
                db.session.flush()
                hist = InventoryHistory(
                    product_id=item.id,
                    batch_id=batch.id,
                    change_amount=qty,
                    type='PURCHASE',
                    notes='CSV Import Update',
                    purchase_invoice_number=import_id
                )
                db.session.add(hist)

            # As in the per-clinic branch, but this path isn't per clinic:
            # the expiry goes on the item's stock at every location.
            if mode == 'overwrite' and expiry_date and not batch_num:
                _set_in_stock_expiry(item.id, expiry_date)
                
            processed_count += 1
            
        # Finalize parent summation
        sys_invoice.total_amount = total_import_value
            
        db.session.commit()
        return jsonify({
            'message': f'Processed {processed_count} items',
            'warnings': warnings_list,
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@inventory.route('/inventory/vendors', methods=['GET'])
@require_auth
def get_vendors():
    """Vendor names for the invoice entry form's type-ahead, from the
    Vendors list (every invoice's vendor is in it -- see routes/vendors.py)."""
    rows = Vendor.query.order_by(func.lower(Vendor.name)).all()
    return jsonify([{'vendor_name': v.name, 'gst_number': v.gst_number or ''} for v in rows]), 200

@inventory.route('/inventory/invoices', methods=['GET'])
@require_auth
def get_invoices():
    from models import Location

    location_id_param = request.args.get('location_id')
    filter_location_id = None
    if location_id_param and location_id_param.isdigit():
        filter_location_id = int(location_id_param)

    query = PurchaseInvoice.query.order_by(PurchaseInvoice.upload_date.desc())
    if filter_location_id is not None:
        query = query.filter(PurchaseInvoice.location_id == filter_location_id)
    invoices = query.all()

    locations_map = {loc.id: loc.name for loc in Location.query.all()}

    results = []
    for inv in invoices:
        results.append({
            'invoice_number': inv.invoice_number,
            'gst_number': inv.gst_number,
            'total_amount': float(inv.total_amount) if inv.total_amount else 0,
            'vendor_name': inv.vendor_name,
            'source': inv.source,
            'invoice_date': inv.invoice_date.isoformat() if inv.invoice_date else None,
            'upload_date': inv.upload_date.isoformat(),
            'paid_date': inv.paid_date.isoformat() if inv.paid_date else None,
            'payment_mode': inv.payment_mode,
            'location_id': inv.location_id,
            'location_name': locations_map.get(inv.location_id),
            'has_image': bool(inv.image_path)
        })
    return jsonify(results), 200

def _transfer_copy_ids(batches):
    """IDs among `batches` that were created at a receiving clinic by a stock
    transfer (initial_quantity 0, recorded as a transfer destination) rather
    than bought on their purchase invoice."""
    ids = [b.id for b in batches if not b.initial_quantity]
    if not ids:
        return set()
    return {bid for (bid,) in db.session.query(StockTransferItem.to_batch_id)
            .filter(StockTransferItem.to_batch_id.in_(ids)).distinct()}


@inventory.route('/inventory/invoices/<invoice_number>', methods=['GET'])
@require_auth
def get_invoice_detail(invoice_number):
    inv = PurchaseInvoice.query.get_or_404(invoice_number)
    batches = InventoryBatch.query.filter_by(purchase_invoice_number=invoice_number).all()
    copies = _transfer_copy_ids(batches)

    items = []
    for b in batches:
        # A stock transfer copies a batch to the receiving clinic, keeping its
        # invoice number for traceability. That copy was not bought on this
        # invoice, so it must not show up as an extra invoice line.
        if b.id in copies:
            continue
        product = ProductMaster.query.get(b.product_id)
        initial = b.initial_quantity if b.initial_quantity else b.quantity
        items.append({
            'product_name': product.item_name if product else 'Unknown',
            'product_id': b.product_id,
            'batch_id': b.id,
            # How much of this line is still in stock / already sold or moved
            # out -- the invoice editor can't take the quantity below `used`.
            'remaining': float(b.quantity or 0),
            'used': max(0.0, float(initial or 0) - float(b.quantity or 0)),
            'batch_number': b.batch_number,
            'quantity': float(initial or 0),
            'free_quantity': float(b.free_quantity or 0),
            'mrp': float(b.mrp) if b.mrp else 0,
            'purchase_rate': float(b.purchase_rate) if b.purchase_rate else 0,
            'expiry_date': b.expiry_date.strftime('%m/%y') if b.expiry_date else None,
            'pack_size': product.pack_size if product else '',
            'gst_rate': float(b.gst_rate) if b.gst_rate else 0,
            'hsn_code': product.hsn_code if product else '',
            'manufacturer': product.manufacturer if product else ''
        })
        
    return jsonify({
        'invoice': {
            'invoice_number': inv.invoice_number,
            'gst_number': inv.gst_number,
            'total_amount': float(inv.total_amount) if inv.total_amount else 0,
            'vendor_name': inv.vendor_name,
            'invoice_date': inv.invoice_date.isoformat() if inv.invoice_date else None,
            'upload_date': inv.upload_date.isoformat(),
            'paid_date': inv.paid_date.isoformat() if inv.paid_date else None,
            'payment_mode': inv.payment_mode,
            'has_image': bool(inv.image_path),
            'vendor_id': inv.vendor_id,
            'location_id': inv.location_id,
        },
        'items': items
    }), 200

@inventory.route('/inventory/invoices/<invoice_number>', methods=['PATCH'])
@require_auth
def update_invoice(invoice_number):
    inv = PurchaseInvoice.query.get_or_404(invoice_number)
    data = request.get_json()

    from datetime import datetime as _datetime
    if 'paid_date' in data:
        if data['paid_date']:
            try:
                inv.paid_date = _datetime.strptime(data['paid_date'], '%Y-%m-%d').date()
            except (ValueError, TypeError):
                return jsonify({'error': 'Invalid paid_date format, expected YYYY-MM-DD'}), 400
        else:
            inv.paid_date = None
    if 'payment_mode' in data:
        inv.payment_mode = data['payment_mode'] or None

    if 'image_path' in data:
        if g.current_user.get('role') != 'admin':
            return jsonify({'error': 'Only admins can change the attached invoice image'}), 403
        inv.image_path = data['image_path'] or None

    db.session.commit()

    log_activity(
        action='UPDATE',
        resource_type='purchase_invoice',
        resource_id=invoice_number,
        resource_label=f"{inv.vendor_name or 'Unknown Vendor'} — {invoice_number}",
        user_id=g.current_user.get('user_id'),
        username=g.current_user.get('username'),
        ip_address=request.remote_addr,
    )

    return jsonify({'message': 'Invoice updated'}), 200

@inventory.route('/inventory/invoices/<invoice_number>/image', methods=['GET'])
@require_auth
def get_invoice_image(invoice_number):
    inv = PurchaseInvoice.query.get_or_404(invoice_number)
    if inv.image_path and os.path.exists(inv.image_path):
        return send_file(inv.image_path)
    return jsonify({'error': 'Image not found'}), 404

@inventory.route('/inventory/upload', methods=['POST'])
@require_auth
def upload_inventory_report():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400

    upload_folder = os.path.join(os.environ.get('UPLOAD_BASE_DIR', '/tmp/clinic_uploads'), 'invoices')
    try:
        if not os.path.exists(upload_folder):
            os.makedirs(upload_folder)

        timestamp = int(get_ist_now().timestamp())
        filename = f"{timestamp}_{file.filename}"
        filepath = os.path.join(upload_folder, filename)
        file.save(filepath)

        return jsonify({
            'message': 'File uploaded successfully',
            'path': filepath,
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@inventory.route('/inventory/save_invoice', methods=['POST'])
@require_auth
def save_invoice():
    data = request.get_json()
    
    invoice_no = data.get('invoice_number')
    if not invoice_no:
        return jsonify({'error': 'Invoice Number is required'}), 400
        
    gst_no = data.get('gst_number', '')
    image_path = data.get('image_path', '')

    from datetime import datetime as _datetime
    invoice_date = get_ist_now().date()
    if data.get('invoice_date'):
        try:
            invoice_date = _datetime.strptime(data['invoice_date'], '%Y-%m-%d').date()
        except (ValueError, TypeError):
            pass

    warnings: list = []
    existing = PurchaseInvoice.query.get(invoice_no)
    is_duplicate_invoice = existing is not None

    creator = db.session.get(User, g.current_user.get('user_id'))

    if not existing:
        products_early = data.get('product_details', [])
        if not products_early:
            return jsonify({'error': 'No product details provided'}), 400

        new_inv = PurchaseInvoice(
            invoice_number=invoice_no,
            gst_number=gst_no,
            total_amount=data.get('total_amount', 0),
            vendor_name=data.get('vendor_name', ''),
            invoice_date=invoice_date,
            image_path=image_path,
            source='MANUAL',
            upload_date=get_ist_now(),
            created_by_user_id=g.current_user.get('user_id'),
        )
        vendor = get_or_create_vendor(new_inv.vendor_name, gst_no)
        if vendor:
            new_inv.vendor_id = vendor.id
        selected_location_id = data.get('location_id')
        if selected_location_id:
            try:
                new_inv.location_id = int(selected_location_id)
            except (ValueError, TypeError):
                pass
        elif creator and creator.location_id:
            new_inv.location_id = creator.location_id
        db.session.add(new_inv)

    products = data.get('product_details', [])
    # Racks typed on the invoice are this invoice's clinic's racks (all
    # clinics for an invoice with no clinic, as before).
    inv_location_id = existing.location_id if existing else new_inv.location_id
    rack_location_ids = [inv_location_id] if inv_location_id else [l.id for l in active_locations()]

    try:
        for p in products:
            p_name = p.get('product_name')
            if not p_name: continue

            p_mfg    = p.get('mfg', '').strip()
            p_pack   = normalize_pack_size(p.get('packs') or p.get('pack') or '')
            p_batch  = (p.get('batch') or p.get('batch_number') or '').strip() or None
            p_hsn    = p.get('hsn') or p.get('hsn_code') or ''
            p_formula = (p.get('formula') or '').strip()
            p_rack   = (p.get('rack_location') or '').strip()

            try:
                p_gst = float(str(p.get('gst', 0) or 0))
                if p_gst >= 100:
                    p_gst = 0.0
            except (ValueError, TypeError):
                p_gst = 0.0

            matched_id = p.get('matched_id')
            item = None
            if matched_id:
                item = ProductMaster.query.get(matched_id)

            if not item:
                query = ProductMaster.query.filter(func.lower(ProductMaster.item_name) == p_name.lower())
                if p_pack:
                    query = query.filter(ProductMaster.pack_size == str(p_pack))
                item = query.first()

            if not item:
                item = ProductMaster(
                    id=ProductMaster.generate_item_id(),
                    item_name=p_name,
                    category='',
                    manufacturer=p_mfg,
                    pack_size=str(p_pack),
                    hsn_code=str(p_hsn),
                    formula=p_formula if p_formula else None,
                    min_stock_override=False,
                )
                db.session.add(item)
                db.session.flush()
            else:
                if p_mfg and not item.manufacturer:
                    item.manufacturer = p_mfg
                if p_hsn and not item.hsn_code:
                    item.hsn_code = p_hsn
                if p_formula:
                    item.formula = p_formula
            if p_rack:
                for loc_id in rack_location_ids:
                    set_rack(item.id, loc_id, p_rack)

            qty = 0
            try: qty = int(float(str(p.get('qty', 0))))
            except (ValueError, TypeError): qty = 0

            free_qty = 0
            try: free_qty = int(float(str(p.get('free', 0))))
            except (ValueError, TypeError): free_qty = 0

            total_stock_qty = qty + free_qty

            mrp = 0.0
            try: mrp = float(str(p.get('mrp', 0)))
            except (ValueError, TypeError): mrp = 0.0

            rate = 0.0
            try: rate = float(str(p.get('rate', 0)))
            except (ValueError, TypeError): rate = 0.0

            expiry = parse_expiry_date(p.get('expiry'))

            if is_duplicate_invoice:
                # Find existing batch for this product+batch_number under the same invoice
                _batch_filter = (
                    InventoryBatch.batch_number == p_batch
                    if p_batch is not None
                    else InventoryBatch.batch_number.is_(None)
                )
                # Match the batch actually bought on this invoice, never a
                # stock-transfer copy of it at another clinic.
                candidates = InventoryBatch.query.filter(
                    InventoryBatch.purchase_invoice_number == invoice_no,
                    InventoryBatch.product_id == item.id,
                    _batch_filter,
                ).order_by(InventoryBatch.id).all()
                _copies = _transfer_copy_ids(candidates)
                existing_batch = next((b for b in candidates if b.id not in _copies), None)

                if existing_batch:
                    existing_qty = float(existing_batch.initial_quantity or existing_batch.quantity)
                    qty_diff = total_stock_qty - existing_qty
                    mrp_diff = abs(float(existing_batch.mrp or 0) - mrp)

                    if abs(qty_diff) < 0.01 and mrp_diff < 0.01:
                        # Identical — log history, skip
                        history = InventoryHistory(
                            product_id=item.id,
                            batch_id=existing_batch.id,
                            purchase_invoice_number=invoice_no,
                            change_amount=0,
                            type='ADJUSTMENT',
                            notes='Duplicate invoice entry — no change made',
                            user_id=g.current_user.get('user_id'),
                            username=g.current_user.get('username'),
                        )
                        db.session.add(history)
                        warnings.append(f'{p_name}: duplicate entry — skipped (identical)')
                    elif qty_diff < 0:
                        # Stock reduction: deduct from existing batch, floor at zero
                        reduce_by = abs(qty_diff)
                        existing_batch.quantity = max(0, float(existing_batch.quantity) - reduce_by)
                        db.session.flush()
                        history = InventoryHistory(
                            product_id=item.id,
                            batch_id=existing_batch.id,
                            purchase_invoice_number=invoice_no,
                            change_amount=qty_diff,
                            type='ADJUSTMENT',
                            notes=f'Duplicate invoice — qty reduced: {existing_qty:.0f} → {total_stock_qty:.0f}',
                            user_id=g.current_user.get('user_id'),
                            username=g.current_user.get('username'),
                        )
                        db.session.add(history)
                        warnings.append(f'{p_name}: qty reduced by {qty_diff:+.0f}')
                    else:
                        # qty_diff > 0: add adjustment batch (positive quantity only)
                        adj_batch_number = (
                            f'{p_batch}-ADJ' if p_batch is not None else 'ADJ'
                        )
                        adj_batch = InventoryBatch(
                            product_id=item.id,
                            purchase_invoice_number=invoice_no,
                            batch_number=adj_batch_number,
                            quantity=qty_diff,
                            initial_quantity=qty_diff,
                            free_quantity=0,
                            mrp=mrp,
                            purchase_rate=rate,
                            gst_rate=p_gst,
                            expiry_date=expiry,
                            created_by_user_id=g.current_user.get('user_id'),
                        )
                        if creator and creator.location_id:
                            adj_batch.location_id = creator.location_id
                        db.session.add(adj_batch)
                        db.session.flush()
                        history = InventoryHistory(
                            product_id=item.id,
                            batch_id=adj_batch.id,
                            purchase_invoice_number=invoice_no,
                            change_amount=qty_diff,
                            type='ADJUSTMENT',
                            notes=f'Duplicate invoice — qty reconciled: {existing_qty:.0f} → {total_stock_qty:.0f}',
                            user_id=g.current_user.get('user_id'),
                            username=g.current_user.get('username'),
                        )
                        db.session.add(history)
                        warnings.append(f'{p_name}: qty adjusted by {qty_diff:+.0f}')
                else:
                    # New row not in original invoice — add normally
                    new_batch = InventoryBatch(
                        product_id=item.id,
                        purchase_invoice_number=invoice_no,
                        batch_number=p_batch,
                        quantity=total_stock_qty,
                        initial_quantity=total_stock_qty,
                        free_quantity=free_qty,
                        mrp=mrp,
                        purchase_rate=rate,
                        gst_rate=p_gst,
                        expiry_date=expiry,
                        created_by_user_id=g.current_user.get('user_id'),
                    )
                    if creator and creator.location_id:
                        new_batch.location_id = creator.location_id
                    db.session.add(new_batch)
                    db.session.flush()
                    history = InventoryHistory(
                        product_id=item.id,
                        batch_id=new_batch.id,
                        purchase_invoice_number=invoice_no,
                        change_amount=total_stock_qty,
                        type='PURCHASE',
                        notes=f'Duplicate invoice — new line item: {invoice_no}, Batch: {p_batch}',
                        user_id=g.current_user.get('user_id'),
                        username=g.current_user.get('username'),
                    )
                    db.session.add(history)

            else:
                # First-time save — normal path
                new_batch = InventoryBatch(
                    product_id=item.id,
                    purchase_invoice_number=invoice_no,
                    batch_number=p_batch,
                    quantity=total_stock_qty,
                    initial_quantity=total_stock_qty,
                    free_quantity=free_qty,
                    mrp=mrp,
                    purchase_rate=rate,
                    gst_rate=p_gst,
                    expiry_date=expiry,
                    created_by_user_id=g.current_user.get('user_id'),
                )
                if creator and creator.location_id:
                    new_batch.location_id = creator.location_id
                db.session.add(new_batch)
                db.session.flush()

                history = InventoryHistory(
                    product_id=item.id,
                    batch_id=new_batch.id,
                    purchase_invoice_number=invoice_no,
                    change_amount=total_stock_qty,
                    type='PURCHASE',
                    notes=f'Invoice: {invoice_no}, Batch: {p_batch}',
                    user_id=g.current_user.get('user_id'),
                    username=g.current_user.get('username'),
                )
                db.session.add(history)

        db.session.commit()

        log_activity(
            action='CREATE' if not is_duplicate_invoice else 'UPDATE',
            resource_type='purchase_invoice',
            resource_id=invoice_no,
            resource_label=f"{data.get('vendor_name', 'Unknown Vendor')} — {invoice_no}",
            details='Duplicate invoice reconciliation' if is_duplicate_invoice else None,
            user_id=g.current_user.get('user_id'),
            username=g.current_user.get('username'),
            ip_address=request.remote_addr,
        )

        msg = 'Duplicate invoice reconciled' if is_duplicate_invoice else 'Invoice Saved'
        return jsonify({
            'message': msg,
            'invoice_number': invoice_no,
            'warnings': warnings,
        }), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@inventory.route('/inventory/all-changes', methods=['GET'])
@require_auth
def get_all_inventory_changes():
    """Returns all inventory history grouped by date, split into MANUAL and SALES"""
    from collections import defaultdict

    date_from = request.args.get('date_from')
    date_to = request.args.get('date_to')

    query = InventoryHistory.query.order_by(InventoryHistory.timestamp.desc())

    if date_from:
        try:
            query = query.filter(func.date(InventoryHistory.timestamp) >= date_from)
        except Exception:
            pass
    if date_to:
        try:
            query = query.filter(func.date(InventoryHistory.timestamp) <= date_to)
        except Exception:
            pass

    records = query.all()

    product_ids = list({r.product_id for r in records})
    products = {}
    if product_ids:
        products = {p.id: p.item_name for p in ProductMaster.query.filter(ProductMaster.id.in_(product_ids)).all()}

    days: dict = defaultdict(lambda: {'manual': [], 'sales': []})

    for r in records:
        date_key = r.timestamp.strftime('%Y-%m-%d') if r.timestamp else 'unknown'
        entry = {
            'id': r.id,
            'product_id': r.product_id,
            'product_name': products.get(r.product_id, 'Unknown'),
            'type': r.type,
            'change_amount': r.change_amount,
            'timestamp': r.timestamp.isoformat() if r.timestamp else None,
            'notes': r.notes,
            'bill_id': r.bill_id,
        }
        if r.type == 'SALE':
            days[date_key]['sales'].append(entry)
        else:
            days[date_key]['manual'].append(entry)

    result = []
    for date_key in sorted(days.keys(), reverse=True):
        result.append({
            'date': date_key,
            'manual': days[date_key]['manual'],
            'sales': days[date_key]['sales'],
        })

    return jsonify({'days': result}), 200
