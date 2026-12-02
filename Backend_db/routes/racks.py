"""Per-clinic rack locations (ProductRack): one shelf position per item per
clinic. Shared helpers for inventory list/search/edit, invoice entry, CSV
export/import and duplicate merge."""
from extensions import db
from models import ProductMaster, ProductRack, Location


def active_locations():
    return Location.query.filter_by(is_active=True).order_by(Location.name).all()


RACK_SUFFIX = ' rack'


def rack_header(clinic_name):
    """CSV column for a clinic's rack, next to its quantity column "<Clinic>"."""
    return f'{clinic_name} Rack'


def rack_header_clinic(header, clinic_names):
    """If `header` is "<Clinic> Rack" for one of `clinic_names` (case and
    surrounding spaces ignored), return that clinic name, else None."""
    h = (header or '').strip().lower()
    if not h.endswith(RACK_SUFFIX):
        return None
    base = h[:-len(RACK_SUFFIX)].strip()
    for name in clinic_names:
        if name.strip().lower() == base:
            return name
    return None


def racks_by_product(product_ids=None):
    """{product_id: {location_id: rack}} for the given products (all if None)."""
    q = ProductRack.query
    if product_ids is not None:
        if not product_ids:
            return {}
        q = q.filter(ProductRack.product_id.in_(list(product_ids)))
    out = {}
    for r in q.all():
        out.setdefault(r.product_id, {})[r.location_id] = r.rack_location
    return out


def rack_label(racks, locations, location_id=None):
    """Text shown for an item's rack. With a clinic: that clinic's rack (or
    None). Without: the rack if every clinic that has one agrees, else
    "Bus Stand: C2 · Main: H1" across the given (active) clinics."""
    if location_id is not None:
        return racks.get(location_id)
    parts = [(l.name, racks[l.id]) for l in locations if racks.get(l.id)]
    if not parts:
        return None
    values = {v for _, v in parts}
    if len(values) == 1:
        return parts[0][1]
    return ' · '.join(f'{name}: {v}' for name, v in parts)


def set_rack(product_id, location_id, value):
    """Set (or clear, when blank) one clinic's rack for an item. Caller commits."""
    value = (value or '').strip()[:50]
    row = ProductRack.query.filter_by(product_id=product_id, location_id=location_id).first()
    if not value:
        if row:
            db.session.delete(row)
        return
    if row:
        row.rack_location = value
    else:
        db.session.add(ProductRack(product_id=product_id, location_id=location_id, rack_location=value))


def move_racks(from_product_id, to_product_id):
    """Duplicate merge: the kept item takes the merged item's rack at each
    clinic where it has none of its own. Caller commits."""
    kept = racks_by_product([to_product_id]).get(to_product_id, {})
    for r in ProductRack.query.filter_by(product_id=from_product_id).all():
        if r.location_id not in kept:
            db.session.add(ProductRack(product_id=to_product_id, location_id=r.location_id,
                                       rack_location=r.rack_location))
        db.session.delete(r)


def backfill_product_racks():
    """One-time move from the old single rack to per-clinic racks: an item's
    legacy ProductMaster.rack_location is copied to every clinic (active or
    not) that doesn't already have a rack for it, then cleared -- so this is
    a no-op on later startups."""
    try:
        items = ProductMaster.query.filter(
            ProductMaster.rack_location.isnot(None), ProductMaster.rack_location != ''
        ).all()
        if not items:
            return
        loc_ids = [l.id for l in Location.query.all()]
        if not loc_ids:
            return  # no clinics yet: keep the legacy value until there are
        existing = racks_by_product([i.id for i in items])
        for item in items:
            have = existing.get(item.id, {})
            for loc_id in loc_ids:
                if loc_id not in have:
                    db.session.add(ProductRack(product_id=item.id, location_id=loc_id,
                                               rack_location=item.rack_location.strip()[:50]))
            item.rack_location = None
        db.session.commit()
        print(f'Rack backfill: copied {len(items)} item rack(s) to {len(loc_ids)} clinic(s)')
    except Exception as e:
        db.session.rollback()
        print(f'Warning: rack backfill failed: {e}')
