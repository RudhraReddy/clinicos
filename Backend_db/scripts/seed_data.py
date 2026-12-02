import sys
import os
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from app import create_app
from extensions import db
from models import Patient, Visit, Vendor, PurchaseInvoice, ProductMaster, InventoryBatch
import datetime
import random
import secrets
import uuid

def seed_data():
    app = create_app()
    with app.app_context():
        print("Seeding data...")
        
        # Create Patients
        patients = []
        names = ["Alice Smith", "Bob Jones", "Charlie Brown", "Diana Prince", "Evan Wright"]
        for name in names:
            p = Patient(
                patient_id=Patient.generate_patient_id(),
                name=name,
                phone_number=f"555-{random.randint(1000,9999)}",
                dob=datetime.date(1980 + random.randint(0, 20), random.randint(1, 12), random.randint(1, 28))
            )
            db.session.add(p)
            patients.append(p)
        
        try:
            db.session.commit()
            print(f"Created {len(patients)} patients.")
        except Exception as e:
            db.session.rollback()
            print(f"Error creating patients (might already exist): {e}")
            # If failed, try to fetch existing to continue seeding visits
            patients = Patient.query.limit(5).all()

        # Create Visits for Today
        today = datetime.date.today()
        
        statuses = ["done", "done", "in_progress", "scheduled", "scheduled", "cancelled"]
        reasons = ["Checkup", "Fever", "Follow-up", "Consultation", "Vaccination", "Emergency"]
        
        for i, status in enumerate(statuses):
            if not patients:
                break
            patient = patients[i % len(patients)]
            
            # Generate Visit ID
            # Format: patient_id-DDMMYY-XXX-XXX
            date_str = today.strftime("%d%m%y")
            unique_part = secrets.token_hex(3).upper() + "-" + secrets.token_hex(3).upper()
            visit_id = f"{patient.patient_id}-{date_str}-{unique_part}"
            
            # Times: 9:00, 10:00, etc.
            hour = 9 + i
            visit_time = datetime.time(hour, 0)
            
            v = Visit(
                visit_id=visit_id,
                patient_id=patient.patient_id,
                visit_date=today,
                visit_time=visit_time,
                status=status,
                reason=reasons[i],
                notes=None
            )
            db.session.add(v)

        try:
            db.session.commit()
            print("Created visits for today.")
        except Exception as e:
            print(f"Error creating visits: {e}")
            db.session.rollback()

        # Create Example Vendor with Invoices
        try:
            vendor = Vendor(
                id=1,
                name="Apollo Pharmaceuticals",
                dl_number="DL-2024-001",
                gst_number="27AABCU9603R1Z0",
                contact="+91-9999-123-456",
                notes="Primary medicine supplier"
            )
            db.session.add(vendor)
            db.session.flush()

            # Create sample invoices with different dates
            invoice_dates = [
                today - datetime.timedelta(days=15),  # 15 days ago
                today - datetime.timedelta(days=5),   # 5 days ago
                today - datetime.timedelta(days=2),   # 2 days ago
                today,                                # today
            ]

            for i, inv_date in enumerate(invoice_dates):
                invoice_num = f"AP-{inv_date.strftime('%Y%m%d')}-{i+1:03d}"

                # Alternate between paid and unpaid
                paid_date = inv_date + datetime.timedelta(days=1) if i % 2 == 0 else None

                invoice = PurchaseInvoice(
                    invoice_number=invoice_num,
                    vendor_id=vendor.id,
                    vendor_name=vendor.name,
                    invoice_date=inv_date,
                    total_amount=5000.00 + (i * 1000),
                    upload_date=inv_date,
                    paid_date=paid_date,
                    payment_mode="cash" if paid_date else None
                )
                db.session.add(invoice)

            db.session.commit()
            print("Created example vendor 'Apollo Pharmaceuticals' with 4 sample invoices.")
        except Exception as e:
            db.session.rollback()
            print(f"Error creating vendor data: {e}")

        print("Seeding complete!")

if __name__ == "__main__":
    seed_data()
