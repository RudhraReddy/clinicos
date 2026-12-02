// For Twingate/Remote access to work, we must use relative paths
// so the request goes to Next.js (port 3000) which proxies to Flask (port 5000).
// If we set this to localhost:5000, remote devices will try to hit *their own* localhost.
export const API_BASE_URL = '';

export interface Patient {
    patient_id: string;
    name: string;
    phone_number: string;
    age?: number;
    sex?: string;
    dob?: string | null; // Deprecated but kept for type compat
    address?: string;
    reference_patient_id?: string | null;
    reference_patient_name?: string | null;
    created_at?: string;
    // Next follow-up/review date, set from the "Mark Visit as Done" popup.
    // Always just the most recently entered value.
    next_review_date?: string | null;
}

// --- Editing a saved purchase invoice ---
export interface InvoiceEditLine {
    batch_id?: number            // existing line; omit for a new line
    product_id?: string          // new line: an existing item
    product_name?: string        // new line: item name (new item if no match)
    pack_size?: string
    qty: number | string         // paid qty (packs)
    free: number | string
    mrp: number | string
    rate: number | string
    gst: number | string
    expiry: string               // MM/YY
    batch_number: string
}

export interface InvoiceEditPayload {
    header: {
        invoice_number: string
        vendor_name: string
        gst_number: string
        invoice_date: string | null
        total_amount: number | string
    }
    lines: InvoiceEditLine[]
    deleted_batch_ids: number[]
}

// --- Vendors ---
export interface Vendor {
    id: number
    name: string
    dl_number: string
    gst_number: string
    contact: string
    notes: string
    created_at?: string | null
    aliases: string[]   // other spellings that link here (merged/old names)
}

export interface VendorListItem extends Vendor {
    invoice_count: number
    total_amount: number
    unpaid_count: number
    unpaid_amount: number
    last_invoice_date: string | null
}

export interface VendorInvoice {
    invoice_number: string
    invoice_date: string | null
    upload_date: string | null
    total_amount: number
    paid_date: string | null
    payment_mode: string | null
    location_name: string | null
    vendor_name_on_invoice: string | null
}

export interface VendorItem {
    product_id: string
    item_name: string
    pack_size: string
    manufacturer: string
    quantity: number      // packs bought, incl. free
    free_quantity: number
    invoice_count: number
    last_date: string | null
    last_rate: number | null
    last_mrp: number | null
}

export interface VendorDetail {
    vendor: Vendor
    summary: { invoice_count: number; total_amount: number; unpaid_count: number; unpaid_amount: number; paid_amount: number }
    invoices: VendorInvoice[]
    items: VendorItem[]
}

export interface VendorDuplicateGroup {
    same_gst: boolean
    manual?: boolean   // picked by hand on the list, not a suggestion
    vendors: (Vendor & { invoice_count: number })[]
}

export type VendorFields = Pick<Vendor, 'name' | 'dl_number' | 'gst_number' | 'contact' | 'notes'>

// --- Stock transfers between clinics ---
export interface TransferStockItem {
    product_id: string
    item_name: string
    pack_size?: string | null
    manufacturer?: string | null
    quantity: number // stored units (packs) available at the source clinic
    value: number    // quantity × MRP at the source clinic
}

export interface TransferPayload {
    from_location_id: number | 'unassigned'
    to_location_id: number
    items: { product_id: string; quantity: number }[]
    notes?: string
}

export interface TransferPlanLine {
    product_id: string
    item_name: string
    pack_size?: string | null
    quantity: number
    available: number
    value: number
    portions: { batch_id: number; batch_number?: string | null; expiry_date?: string | null; mrp: number; quantity: number; value: number }[]
}

export interface TransferPlan {
    lines: TransferPlanLine[]
    errors: ({ product_id: string; item_name: string; pack_size?: string | null; requested: number; available: number } | string)[]
    total_value: number
}

export interface StockTransferRecord {
    transfer_number: string
    from_location_id: number | null
    from_location_name: string
    to_location_id: number
    to_location_name: string
    total_value: number
    notes?: string | null
    created_at: string
    username?: string | null
    items: { product_id: string; item_name: string; pack_size?: string | null; quantity: number; value: number;
        batches: { batch_number?: string | null; expiry_date?: string | null; mrp: number; quantity: number }[] }[]
}

// Backs the Dashboard's Review tab — patients grouped by next_review_date.
export interface PatientReviewEntry {
    patient_id: string;
    name: string;
    phone_number: string;
    age?: number;
    sex?: string;
}

export interface PatientReviewDay {
    date: string; // "YYYY-MM-DD"
    patients: PatientReviewEntry[];
}

export interface PatientReviewsResponse {
    days: PatientReviewDay[];
}

// Visit UPI is always a direct payout; Billing UPI and Cash apply to a
// visit's first bill (if one's being created right now) before falling
// back to a direct payout — same rule everywhere this type is used, see
// docs/superpowers/specs/2026-08-14-refund-redesign-design.md. Cash always
// debits Billing Cash, never Visit Cash.
export type RefundMode = 'visit_upi' | 'billing_upi' | 'cash';

export interface Visit {
    visit_id: string;
    patient_id: string;
    patient_name: string;
    visit_date: string;
    visit_time: string;
    status: string;
    reason?: string;
    created_at?: string;
    updated_at?: string;
    phone_number?: string;
    dob?: string;
    visiting_fee?: number;
    amount_paid?: number;
    refund_amount?: number;
    refund_mode?: RefundMode;
    // Whether this visit already has at least one bill — drives the Billing
    // page's "Add Refund" control, which only folds into a bill when it's
    // the visit's first one.
    has_bill?: boolean;
    payment_status?: string;
    payment_mode?: string;
    billed_amount?: number | null;
    bills?: { invoice_id: string; total_amount: number; payment_type: string }[];
    has_prescription?: boolean;
    location_id?: number | null;
}

export interface InventoryBatch {
    id: number
    quantity: number
    initial_quantity?: number
    free_quantity?: number
    expiry_date: string | null
    mrp: number
    purchase_rate: number
    vendor: string | null
    invoice_number: string | null
    batch_number?: string | null
    gst_rate?: number
}

export interface InventoryItem {
    id: string;
    item_name: string;
    // dosage removed
    category: string;
    quantity: number;
    price: number;
    min_price?: number;
    max_price?: number;
    min_stock_level: number;
    min_stock_override: boolean;
    total_value: number;
    manufacturer?: string;
    vendors?: string[];
    expiry_date?: string;
    status: string[]; /* 'OK' | 'LOW STOCK' | 'EXPIRED' | 'EXPIRES SOON' */
    pack_size?: string;
    hsn_code?: string;
    gst_rate?: number;
    formula?: string;
    /** This clinic's rack (list filtered to a clinic), else every clinic's as one label. */
    rack_location?: string;
    /** Rack per clinic: { "<location_id>": "C2" }. */
    racks?: Record<string, string>;
}

export interface CreateVisitData {
    patient_id: string;
    visit_date: string;
    visit_time?: string;
    status?: string;
    reason?: string;
    visiting_fee?: number;
    amount_paid?: number;
    payment_status?: string;
    payment_mode?: string;
    location_id?: number | null;
}

export interface InventorySearchResult {
    id: string;
    item_name: string;
    manufacturer?: string;
    dosage: string;
    gst_rate: number;
    vendors?: string[];
    formula?: string | null;
    rack_location?: string | null;
    total_qty: number;
    price: number;
    pack_size?: string;
    substitutes: any[];
}

export interface InventoryHistoryEntry {
    id: number;
    type: string;
    change_amount: number;
    batch_id: number | null;
    bill_id: string | null;
    timestamp: string;
}

export interface Location {
    id: number;
    name: string;
    is_active: boolean;
}

export interface BillingHistoryEntry {
    invoice_id: string;
    date: string;
    patient_name: string;
    patient_id: string | null;
    is_walk_in?: boolean;
    total_amount: number;
    payment_type: string;
    cash_amount: number;
    upi_amount: number;
    visit_id?: string;
}

export interface BillingHistoryFilters {
    date_from?: string;
    date_to?: string;
    payment_type?: string;
    is_walk_in?: 'true' | 'false';
    page?: number;
    limit?: number;
}

export interface BillingHistoryResponse {
    bills: BillingHistoryEntry[];
    total: number;
    page: number;
    limit: number;
    pages: number;
}

export interface UploadInventoryResponse {
    message: string;
    path: string;
}

export interface DailySummaryRow {
    type: 'visit' | 'walkin';
    visit_id?: string;
    invoice_id?: string;
    patient_id: string | null;
    patient_name: string;
    phone_number: string | null;
    reason: string | null;
    time: string;
    visit_fee: number | null;
    visit_fee_mode: 'cash' | 'upi' | 'other' | null;
    refund_amount: number | null;
    refund_mode: RefundMode | null;
    // One entry per bill against this visit (a visit can have several) — empty
    // if none. Walk-in rows always carry exactly one entry, for their own bill.
    billing_fees: { amount: number; mode: 'cash' | 'upi' | 'other' | null }[];
}

export interface DailySummaryBucket {
    cash: number;
    upi: number;
    total: number;
}

export interface DailySummaryResponse {
    date: string;
    rows: DailySummaryRow[];
    summary: {
        visit_fee: DailySummaryBucket;
        billing_fee: DailySummaryBucket;
        refund: DailySummaryBucket;
        discount: DailySummaryBucket;
        billing_refund: DailySummaryBucket;
        total: DailySummaryBucket;
    };
}

class ApiError extends Error {
    constructor(public status: number, message: string) {
        super(message);
        this.name = 'ApiError';
    }
}

async function fetchApi<T>(endpoint: string, options?: RequestInit): Promise<T> {
    const url = `${API_BASE_URL}${endpoint}`;

    try {
        const response = await fetch(url, {
            ...options,
            headers: {
                'Content-Type': 'application/json',
                ...options?.headers,
            },
        });

        if (!response.ok) {
            const errorText = await response.text();
            throw new ApiError(response.status, errorText || response.statusText);
        }

        return await response.json();
    } catch (error) {
        if (error instanceof ApiError) {
            throw error;
        }
        throw new Error(`Network error: ${error instanceof Error ? error.message : 'Unknown error'}`);
    }
}

// API Functions

export const api = {
    // Test connection
    async testConnection(): Promise<{ status: string; message: string }> {
        return fetchApi('/api/health');
    },

    // Patient APIs
    async getPatients(page = 1, limit = 50): Promise<Patient[]> {
        return fetchApi(`/api/patients?page=${page}&limit=${limit}`);
    },

    // Clears the patient's next_review_date, logging the outcome to the audit log.
    async closePatientReview(patientId: string, outcome: 'reviewed' | 'no_show') {
        return fetchApi(`/api/patients/${patientId}/review/close`, {
            method: 'POST',
            body: JSON.stringify({ outcome }),
        })
    },

    async getPatientReviews(dateFrom?: string, dateTo?: string): Promise<PatientReviewsResponse> {
        const params = new URLSearchParams()
        if (dateFrom) params.set('date_from', dateFrom)
        if (dateTo) params.set('date_to', dateTo)
        const qs = params.toString()
        return fetchApi(`/api/patients/reviews${qs ? `?${qs}` : ''}`)
    },

    async getPatientsByPhone(phone: string): Promise<Patient[]> {
        return fetchApi<Patient[]>(`/api/patients?phone_number=${encodeURIComponent(phone)}`)
    },

    async searchPatients(query: string): Promise<Patient[]> {
        return fetchApi<Patient[]>(`/api/patients?q=${encodeURIComponent(query)}`)
    },

    async getPatient(id: string): Promise<Patient> {
        return fetchApi(`/api/patients/${id}`);
    },

    async createPatient(data: Omit<Patient, 'patient_id' | 'created_at'>): Promise<Patient> {
        return fetchApi('/api/patients', {
            method: 'POST',
            body: JSON.stringify(data),
        });
    },

    async updatePatient(id: string, data: Partial<Patient>): Promise<void> {
        return fetchApi(`/api/patients/${id}`, {
            method: 'PUT',
            body: JSON.stringify(data),
        });
    },

    async exportPatients() {
        window.location.href = `${API_BASE_URL}/api/patients/export`
    },

    async importPatients(file: File) {
        const formData = new FormData()
        formData.append('file', file)
        const res = await fetch(`${API_BASE_URL}/api/patients/import`, {
            method: 'POST',
            body: formData,
            credentials: 'include'
        })
        if (!res.ok) {
            const err = await res.json().catch(() => ({}))
            throw new Error(err.error || 'File verification failed on server')
        }
        return res.json()
    },

    // Inventory APIs
    async getInventory(expiryMonths?: number, locationId?: number): Promise<InventoryItem[]> {
        const params = new URLSearchParams()
        if (expiryMonths) params.set('expiry_months', expiryMonths.toString())
        if (locationId) params.set('location_id', locationId.toString())
        const qs = params.toString() ? `?${params}` : ''
        return fetchApi(`/api/inventory${qs}`)
    },

    async getInventoryBatches(id: string): Promise<InventoryBatch[]> {
        const res = await fetch(`${API_BASE_URL}/api/inventory/${id}/batches`)
        if (!res.ok) throw new Error('Failed to fetch batches')
        return res.json()
    },

    async updateInventoryItem(id: string, data: Partial<InventoryItem>): Promise<void> {
        return fetchApi(`/api/inventory/${id}`, {
            method: 'PUT',
            body: JSON.stringify(data),
        });
    },

    async deleteInventoryItem(id: string): Promise<void> {
        return fetchApi(`/api/inventory/${id}`, {
            method: 'DELETE',
        });
    },

    async applyDefaultMinStock(value: number): Promise<{ updated: number }> {
        return fetchApi('/api/inventory/products/apply_default_min_stock', {
            method: 'PATCH',
            body: JSON.stringify({ default_min_stock: value }),
        });
    },

    async getDataManagementPreview(scope: string, imageScope?: string): Promise<{ counts: DataManagementCounts }> {
        const params = new URLSearchParams({ scope })
        if (imageScope) params.set('image_scope', imageScope)
        return fetchApi(`/api/admin/data_management/preview?${params.toString()}`);
    },

    async executeDataManagement(scope: string, totpCode: string, imageScope?: string): Promise<{ message: string; counts: DataManagementCounts }> {
        return fetchApi('/api/admin/data_management/execute', {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ scope, image_scope: imageScope, totp_code: totpCode }),
        });
    },

    async updateInventoryBatch(id: number, data: { expiry_date?: string, quantity?: number, mrp?: number, purchase_rate?: number }): Promise<void> {
        return fetchApi(`/api/inventory/batch/${id}`, {
            method: 'PUT',
            body: JSON.stringify(data),
        });
    },

    async getInventoryAnalytics(locationId?: number | 'all', params?: { date_from?: string; date_to?: string }): Promise<{
        today: { income: number; outcome: number; net: number; pharmRev: number; consultRev: number; visits: number; pBills: number; paid: number; marginPct: number };
        month: { income: number; outcome: number; net: number; pharmRev: number; consultRev: number; visits: number; pBills: number; paid: number; marginPct: number };
        year: { income: number; outcome: number; net: number; pharmRev: number; consultRev: number; visits: number; pBills: number; paid: number; marginPct: number };
        sitting_inventory_value: number;
        [key: string]: any;
    }> {
        let qs = '';
        const qParams = new URLSearchParams();
        if (locationId && locationId !== 'all') {
            qParams.append('location_id', locationId.toString());
        }
        if (params?.date_from) {
            qParams.append('date_from', params.date_from);
        }
        if (params?.date_to) {
            qParams.append('date_to', params.date_to);
        }
        if (qParams.toString()) {
            qs = `?${qParams.toString()}`;
        }
        return fetchApi(`/api/inventory_analytics${qs}`);
    },

    exportInventory() {
        window.location.href = `${API_BASE_URL}/api/inventory/export`
    },
    exportInventoryEdit(scope: string) {
        window.location.href = `${API_BASE_URL}/api/inventory/export/edit?scope=${encodeURIComponent(scope)}`
    },

    async parseImportHeaders(file: File): Promise<{
        headers: string[];
        known_fields: string[];
        known_clinics: { header: string; location_name: string }[];
        known_clinic_racks: { header: string; location_name: string }[];
        unknown: string[];
        needs_mapping: boolean;
    }> {
        const formData = new FormData()
        formData.append('file', file)
        const res = await fetch(`${API_BASE_URL}/api/inventory/import/parse-headers`, {
            method: 'POST',
            body: formData,
            credentials: 'include',
        })
        if (!res.ok) {
            const err = await res.json().catch(() => ({}))
            throw new Error((err as any).error || 'Failed to parse headers')
        }
        return res.json()
    },

    async importInventory(
        file: File,
        mode: 'update' | 'overwrite',
        fieldMapping?: Record<string, string>,
        clinicMapping?: Record<string, number>,
        defaultMinStock?: number,
        rowDecisions?: Record<string, string>,
        rackMapping?: Record<string, number>,
    ) {
        const formData = new FormData()
        formData.append('file', file)
        formData.append('mode', mode)
        if (rackMapping && Object.keys(rackMapping).length > 0) {
            formData.append('rack_mapping', JSON.stringify(rackMapping))
        }
        if (rowDecisions && Object.keys(rowDecisions).length > 0) {
            formData.append('row_decisions', JSON.stringify(rowDecisions))
        }
        if (fieldMapping && Object.keys(fieldMapping).length > 0) {
            formData.append('field_mapping', JSON.stringify(fieldMapping))
        }
        if (clinicMapping && Object.keys(clinicMapping).length > 0) {
            formData.append('clinic_mapping', JSON.stringify(clinicMapping))
        }
        const qs = defaultMinStock ? `?default_min_stock=${defaultMinStock}` : ''
        const res = await fetch(`${API_BASE_URL}/api/inventory/import${qs}`, {
            method: 'POST',
            body: formData,
            credentials: 'include',
        })
        const data = await res.json().catch(() => ({}))
        if (!res.ok) throw new Error((data as any).error || 'Failed to import')
        return data
    },

    async uploadInventoryReport(file: File): Promise<UploadInventoryResponse> {
        const formData = new FormData();
        formData.append('file', file);

        // We use raw fetch here because fetchApi uses application/json content-type by default
        // which breaks multipart/form-data upload
        const res = await fetch(`${API_BASE_URL}/api/inventory/upload`, {
            method: 'POST',
            body: formData,
        });

        if (!res.ok) {
            const errorText = await res.text();
            throw new Error(errorText || res.statusText);
        }

        return await res.json();
    },

    async saveInvoice(data: any): Promise<{ message: string; invoice_number: string; warnings?: string[] }> {
        return fetchApi('/api/inventory/save_invoice', {
            method: 'POST',
            body: JSON.stringify(data),
        });
    },

    async getVendors(): Promise<{ vendor_name: string; gst_number: string }[]> {
        return fetchApi(`/api/inventory/vendors`);
    },

    // Vendors page
    async listVendors(params?: { date_from?: string; date_to?: string }): Promise<VendorListItem[]> {
        let url = '/api/vendors';
        if (params?.date_from && params?.date_to) {
            const qp = new URLSearchParams();
            qp.append('date_from', params.date_from);
            qp.append('date_to', params.date_to);
            url += `?${qp.toString()}`;
        }
        return fetchApi(url);
    },

    async getVendor(id: number | string): Promise<VendorDetail> {
        return fetchApi(`/api/vendors/${id}`);
    },

    async createVendor(data: VendorFields): Promise<Vendor> {
        return fetchApi('/api/vendors', { method: 'POST', body: JSON.stringify(data) });
    },

    async updateVendor(id: number, data: Partial<VendorFields>): Promise<Vendor> {
        return fetchApi(`/api/vendors/${id}`, { method: 'PATCH', body: JSON.stringify(data) });
    },

    async getVendorDuplicates(): Promise<{ groups: VendorDuplicateGroup[] }> {
        return fetchApi('/api/vendors/duplicates');
    },

    async mergeVendors(keepId: number, mergeIds: number[]): Promise<{ message: string; vendor: Vendor }> {
        return fetchApi('/api/vendors/merge', {
            method: 'POST',
            body: JSON.stringify({ keep_id: keepId, merge_ids: mergeIds }),
        });
    },

    async deleteVendor(id: number): Promise<{ message: string }> {
        return fetchApi(`/api/vendors/${id}`, { method: 'DELETE' });
    },

    async markInvoicesPaid(params: {
        invoice_numbers: string[];
        paid_date: string;
        amount_paid: number;
        payment_mode: 'cash' | 'upi';
        balance_unpaid: boolean;
        pending_invoice_number?: string;
    }): Promise<{ message: string; invoices_updated: number; balance_amount?: number }> {
        return fetchApi('/api/vendors/pay-invoices', {
            method: 'POST',
            body: JSON.stringify(params),
        });
    },

    async getInvoices(locationId?: number): Promise<any[]> {
        const qs = locationId ? `?location_id=${locationId}` : ''
        return fetchApi(`/api/inventory/invoices${qs}`);
    },

    // Edit a saved purchase invoice (doctor/admin): header + lines.
    async editInvoice(id: string, data: InvoiceEditPayload): Promise<{ message: string; invoice_number: string; changes: string[] }> {
        return fetchApi(`/api/inventory/invoices/${encodeURIComponent(id)}/edit`, {
            method: 'PUT',
            body: JSON.stringify(data),
        });
    },

    async getInvoiceDetail(id: string): Promise<{ invoice: any; items: any[] }> {
        return fetchApi(`/api/inventory/invoices/${id}`);
    },

    async updateInvoice(id: string, data: { paid_date?: string | null; payment_mode?: string | null; image_path?: string | null }): Promise<{ message: string }> {
        return fetchApi(`/api/inventory/invoices/${id}`, {
            method: 'PATCH',
            body: JSON.stringify(data),
        });
    },

    async getInventoryHistory(productId: string, page = 1, limit = 50): Promise<{ history: InventoryHistoryEntry[]; page: number; limit: number }> {
        return fetchApi(`/api/inventory/${encodeURIComponent(productId)}/history?page=${page}&limit=${limit}`);
    },

    // Visit APIs
    async getVisits(patientId?: string, filters?: { date_from?: string; date_to?: string }): Promise<Visit[]> {
        if (patientId) {
            return fetchApi(`/api/visits/patient/${patientId}`);
        }
        const params = new URLSearchParams()
        if (filters?.date_from) params.set('date_from', filters.date_from)
        if (filters?.date_to) params.set('date_to', filters.date_to)
        const qs = params.toString()
        return fetchApi(`/api/visits${qs ? `?${qs}` : ''}`);
    },

    async getVisit(id: string): Promise<Visit> {
        return fetchApi(`/api/visits/${id}`);
    },

    async createVisit(data: CreateVisitData): Promise<Visit> {
        return fetchApi('/api/visits', {
            method: 'POST',
            body: JSON.stringify(data),
        });
    },

    async updateVisit(id: string, data: Partial<CreateVisitData>): Promise<Visit> {
        return fetchApi(`/api/visits/${id}`, {
            method: 'PUT',
            body: JSON.stringify(data),
        });
    },

    async getVisitFeeReceipt(visitId: string): Promise<{
        invoice_id: string
        patient_name: string
        phone_number: string | null
        age: number | null
        sex: string | null
        amount: number
        payment_mode: string | null
        visit_date: string | null
        visit_time: string | null
    }> {
        return fetchApi(`/api/visits/${visitId}/fee_receipt`, {
            method: 'POST',
        });
    },

    // `refund` requests a payout of whatever's still unrefunded on the visit
    // fee — mode is picked server-side from the visit's own payment_mode
    // (upi -> Visit UPI, anything else -> Billing Cash), not passed in.
    async deleteVisit(id: string, refund?: boolean): Promise<{ message: string; refunded_amount: number; refund_mode: string | null }> {
        return fetchApi(`/api/visits/${id}`, {
            method: 'DELETE',
            body: JSON.stringify({ refund: !!refund }),
        });
    },

    // `amount` is an increment on top of whatever's already been refunded on
    // this visit, not a new total — call again for a second refund event.
    // `mode` is only required when amount > 0.
    async refundVisit(id: string, amount: number, mode?: RefundMode | ''): Promise<{ refund_amount: number; payment_status: string; refund_mode: string; refund_remaining: number }> {
        return fetchApi(`/api/visits/${id}/refund`, {
            method: 'POST',
            body: JSON.stringify({ amount, mode }),
        });
    },

    // Billing APIs
    async getBillingHistory(filters?: BillingHistoryFilters): Promise<BillingHistoryResponse> {
        const params = new URLSearchParams()
        if (filters?.date_from) params.set('date_from', filters.date_from)
        if (filters?.date_to) params.set('date_to', filters.date_to)
        if (filters?.payment_type) params.set('payment_type', filters.payment_type)
        if (filters?.is_walk_in) params.set('is_walk_in', filters.is_walk_in)
        if (filters?.page != null) params.set('page', String(filters.page))
        if (filters?.limit != null) params.set('limit', String(filters.limit))
        const qs = params.toString()
        return fetchApi(`/api/billing/history${qs ? `?${qs}` : ''}`)
    },

    async getPatientBillingHistory(patientId: string): Promise<any[]> {
        return fetchApi(`/api/billing/patient/${patientId}`);
    },

    async createBill(data: any): Promise<{ invoice_id: string; total: number; visit_refund_applied?: number | null }> {
        return fetchApi('/api/billing', {
            method: 'POST',
            body: JSON.stringify(data),
        });
    },

    async getBillDetails(invoiceId: string): Promise<any> {
        return fetchApi(`/api/billing/${invoiceId}`);
    },

    async deleteBill(invoiceId: string): Promise<void> {
        return fetchApi(`/api/billing/${invoiceId}`, {
            method: 'DELETE',
        });
    },

    async getInventoryAllChanges(dateFrom?: string, dateTo?: string): Promise<any> {
        const params = new URLSearchParams()
        if (dateFrom) params.set('date_from', dateFrom)
        if (dateTo) params.set('date_to', dateTo)
        const qs = params.toString()
        return fetchApi(`/api/inventory/all-changes${qs ? `?${qs}` : ''}`)
    },

    async getLocations(): Promise<Location[]> {
        return fetchApi('/api/admin/locations');
    },
    async createLocation(name: string): Promise<Location> {
        return fetchApi('/api/admin/locations', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name }),
        });
    },
    async updateLocation(id: number, data: { name?: string; is_active?: boolean }): Promise<Location> {
        return fetchApi(`/api/admin/locations/${id}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });
    },
    async deleteLocation(id: number): Promise<{ ok?: boolean; error?: string }> {
        return fetchApi(`/api/admin/locations/${id}`, { method: 'DELETE' });
    },

    // Billing Search
    // locationId (the bill's clinic) scopes in-stock counts to what that bill can use.
    async searchInventory(query: string, locationId?: number | null): Promise<InventorySearchResult[]> {
        if (!query) return []
        const loc = locationId ? `&location_id=${locationId}` : ''
        return fetchApi(`/api/inventory/search?q=${encodeURIComponent(query)}${loc}`)
    },

    // Stock transfers between clinics. Quantities are stored units (packs).
    async searchTransferStock(fromLocationId: number | 'unassigned', query: string): Promise<TransferStockItem[]> {
        return fetchApi(`/api/inventory/transfers/stock?location_id=${fromLocationId}&q=${encodeURIComponent(query)}`)
    },
    async previewTransfer(payload: TransferPayload): Promise<TransferPlan> {
        return fetchApi(`/api/inventory/transfers/preview`, { method: 'POST', body: JSON.stringify(payload) })
    },
    async createTransfer(payload: TransferPayload): Promise<{ transfer_number: string; total_value: number }> {
        return fetchApi(`/api/inventory/transfers`, { method: 'POST', body: JSON.stringify(payload) })
    },
    async getTransfers(locationId?: number): Promise<StockTransferRecord[]> {
        return fetchApi(`/api/inventory/transfers${locationId ? `?location_id=${locationId}` : ''}`)
    },
    async hasUnassignedStock(): Promise<{ has_unassigned: boolean }> {
        return fetchApi(`/api/inventory/transfers/has-unassigned`)
    },

    // ── Duplicate items ──
    async getDuplicateItems(): Promise<{ groups: DuplicateGroup[]; exact_groups: number; similar_groups: number }> {
        return fetchApi(`/api/inventory/duplicates`)
    },
    async mergeDuplicateItems(keepId: string, mergeIds: string[]): Promise<{ message: string }> {
        return fetchApi(`/api/inventory/duplicates/merge`, {
            method: 'POST', body: JSON.stringify({ keep_id: keepId, merge_ids: mergeIds }),
        })
    },
    async checkImportDuplicates(file: File, fieldMapping?: Record<string, string>): Promise<{ rows: ImportDuplicateRow[]; total_rows: number }> {
        const formData = new FormData()
        formData.append('file', file)
        if (fieldMapping && Object.keys(fieldMapping).length > 0) {
            formData.append('field_mapping', JSON.stringify(fieldMapping))
        }
        const res = await fetch(`${API_BASE_URL}/api/inventory/import/check-duplicates`, {
            method: 'POST', body: formData, credentials: 'include',
        })
        const data = await res.json().catch(() => ({}))
        if (!res.ok) throw new Error((data as { error?: string }).error || 'Duplicate check failed')
        return data as { rows: ImportDuplicateRow[]; total_rows: number }
    },

    // Patient Images
    async uploadPatientImage(patientId: string, file: File, visitId?: string, notes?: string) {
        const formData = new FormData()
        formData.append('file', file)
        if (visitId) formData.append('visit_id', visitId)
        if (notes) formData.append('notes', notes)

        const res = await fetch(`${API_BASE_URL}/api/patients/${patientId}/images`, {
            method: 'POST',
            body: formData,
        })
        if (!res.ok) {
            const err = await res.text()
            throw new Error(err || 'Failed to upload image')
        }
        return res.json()
    },

    async updatePatientImage(imageId: number, data: { notes?: string, tag?: string }) {
        return fetchApi(`/api/patients/images/${imageId}`, {
            method: 'PUT',
            body: JSON.stringify(data)
        })
    },

    async getPatientImages(patientId: string): Promise<any[]> {
        return fetchApi(`/api/patients/${patientId}/images`)
    },

    async getAllPatientImages(): Promise<any[]> {
        return fetchApi('/api/patients/images')
    },

    // QR Code Upload
    async createUploadSession(contextType: 'patient' | 'inventory', contextId: string): Promise<{ session_id: string; url_path: string }> {
        return fetchApi('/api/upload/session', {
            method: 'POST',
            body: JSON.stringify({ context_type: contextType, context_id: contextId }),
        })
    },

    async getUploadSession(sessionId: string): Promise<{ status: string; files: any[]; context_type: string; context_id: string }> {
        return fetchApi(`/api/upload/session/${sessionId}`)
    },

    async uploadMobileFiles(sessionId: string, files: FileList | File[], tags: string[], notes: string) {
        const formData = new FormData()
        // Handle FileList or Array
        const fileArray = files instanceof FileList ? Array.from(files) : files
        fileArray.forEach(f => formData.append('file', f))

        tags.forEach(t => formData.append('tags', t))
        formData.append('notes', notes)

        const res = await fetch(`${API_BASE_URL}/api/upload/mobile/${sessionId}`, {
            method: 'POST',
            body: formData
        })
        if (!res.ok) throw new Error('Failed to upload')
        return res.json()
    },

    async finalizeUploadSession(sessionId: string): Promise<any> {
        return fetchApi(`/api/upload/session/${sessionId}/finalize`, {
            method: 'POST'
        })
    },

    // Patient Image Trash
    async deletePatientImage(imageId: number): Promise<void> {
        return fetchApi(`/api/patients/images/${imageId}`, {
            method: 'DELETE',
        })
    },

    async getTrashImages(patientId?: string): Promise<any[]> {
        const qs = patientId ? `?patient_id=${encodeURIComponent(patientId)}` : ''
        return fetchApi(`/api/patients/images/trash${qs}`)
    },

    async restorePatientImage(imageId: number): Promise<void> {
        return fetchApi(`/api/patients/images/${imageId}/restore`, {
            method: 'POST',
        })
    },

    async permanentDeleteImage(imageId: number): Promise<void> {
        const url = `${API_BASE_URL}/api/patients/images/${imageId}/permanent`
        const response = await fetch(url, { method: 'DELETE' })
        if (!response.ok && response.status !== 204) {
            const errorText = await response.text()
            throw new ApiError(response.status, errorText || response.statusText)
        }
    },

    // Ledger APIs
    async getLedger(locationId?: number | 'all', page = 1, limit = 20): Promise<any[]> {
        const params = new URLSearchParams()
        if (locationId && locationId !== 'all') params.set('location_id', locationId.toString())
        params.set('page', page.toString())
        params.set('limit', limit.toString())
        const res = await fetch(`${API_BASE_URL}/api/ledger?${params}`, { credentials: 'include' })
        if (!res.ok) throw new Error('Failed to fetch ledger')
        return res.json()
    },

    async getDailySummary(date: string, locationId?: number | 'all'): Promise<DailySummaryResponse> {
        const params = new URLSearchParams({ date })
        if (locationId && locationId !== 'all') params.set('location_id', locationId.toString())
        return fetchApi(`/api/daily_summary?${params.toString()}`)
    },

    async createLedgerItem(data: { title: string, amount: number, category: string, frequency: string, location: string, notes?: string }): Promise<{ id: number }> {
        return fetchApi('/api/ledger', {
            method: 'POST',
            body: JSON.stringify(data)
        });
    },

    async deleteLedgerItem(id: number): Promise<void> {
        return fetchApi(`/api/ledger/${id}`, {
            method: 'DELETE'
        });
    }
};

// Auth API helpers
export async function login(username: string, password: string) {
  const res = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ username, password }),
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new Error(data.error || 'Login failed')
  }
  return res.json() as Promise<{ user_id: string; username: string; role: string }>
}

export async function logout() {
  await fetch('/api/auth/logout', { method: 'POST', credentials: 'include' })
}

export async function getMe() {
  const res = await fetch('/api/auth/me', { credentials: 'include' })
  if (!res.ok) return null
  return res.json() as Promise<{ user_id: string; username: string; role: string; location_label?: string; location_id?: number | null }>
}

export async function verifyTotp(totp_code: string) {
  const res = await fetch('/api/auth/verify-totp', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify({ totp_code }),
  })
  return { ok: res.ok }
}

export async function register(data: {
  totp_code: string
  username: string
  password: string
  role: 'staff' | 'doctor' | 'admin'
  location_label?: string
}) {
  const res = await fetch('/api/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(data),
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.error || 'Registration failed')
  }
}

export async function getAssignedStaff() {
  const res = await fetch('/api/auth/users/me/assigned-staff', { credentials: 'include' })
  if (!res.ok) return []
  return res.json() as Promise<Array<{ user_id: string; username: string; role: string; location_label?: string }>>
}

// --- Admin APIs ---

export interface AdminUser {
  user_id: string
  username: string
  email: string
  role: 'staff' | 'doctor' | 'admin'
  is_active: boolean
  location_label?: string | null
  location_id?: number | null
  location_name?: string | null
  created_at: string
  assigned_staff_ids?: string[]
}

export interface ActivityEntry {
  id: number
  user_id: string | null
  username: string | null
  action: string
  resource_type: string | null
  resource_id: string | null
  resource_label: string | null
  details: string | null
  timestamp: string
  ip_address: string | null
}

export interface ActivityLogFilters {
  user_id?: string
  action?: string
  resource_type?: string
  date_from?: string
  date_to?: string
  page?: number
  limit?: number
}

export interface DataManagementCounts {
    inventory_batches?: number
    inventory_history?: number
    purchase_invoices?: number
    product_master?: number
    patient_images?: number
    purchase_invoice_images?: number
    patients?: number
    visits?: number
    bills?: number
    bill_items?: number
    visit_refunds?: number
    expense_ledger?: number
    upload_sessions?: number
}

export async function getAdminStats() {
  const res = await fetch('/api/admin/stats', { credentials: 'include' })
  if (!res.ok) throw new Error('Failed to load stats')
  return res.json() as Promise<{
    users_by_role: Record<string, number>
    active_users: number
    inactive_users: number
    logins_today: number
    activities_today: number
    visits_today: number
    bills_today: number
    total_audit_entries: number
    total_patients: number
    recent_activity: ActivityEntry[]
  }>
}

export interface SystemDiagnostics {
  db_size_bytes: number
  media_size_bytes: number
  system_disk: {
    total: number
    used: number
    free: number
  }
  timestamp: string
}

export async function getSystemDiagnostics() {
  const res = await fetch('/api/admin/diagnostics', { credentials: 'include' })
  if (!res.ok) throw new Error('Failed to run diagnostics')
  return res.json() as Promise<SystemDiagnostics>
}

export async function getAdminUsers(role?: string) {
  const qs = role ? `?role=${role}` : ''
  const res = await fetch(`/api/admin/users${qs}`, { credentials: 'include' })
  if (!res.ok) throw new Error('Failed to load users')
  return res.json() as Promise<AdminUser[]>
}

export async function updateAdminUser(userId: string, data: { role?: string; is_active?: boolean; location_label?: string | null }) {
  const res = await fetch(`/api/admin/users/${userId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'include',
    body: JSON.stringify(data),
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.error || 'Update failed')
  }
}

export async function getActivityLog(filters: ActivityLogFilters = {}) {
  const params = new URLSearchParams()
  if (filters.user_id) params.set('user_id', filters.user_id)
  if (filters.action) params.set('action', filters.action)
  if (filters.resource_type) params.set('resource_type', filters.resource_type)
  if (filters.date_from) params.set('date_from', filters.date_from)
  if (filters.date_to) params.set('date_to', filters.date_to)
  if (filters.page) params.set('page', String(filters.page))
  if (filters.limit) params.set('limit', String(filters.limit))
  const qs = params.toString()
  const res = await fetch(`/api/admin/activity-log${qs ? `?${qs}` : ''}`, { credentials: 'include' })
  if (!res.ok) throw new Error('Failed to load activity log')
  return res.json() as Promise<{
    total: number
    page: number
    limit: number
    pages: number
    entries: ActivityEntry[]
  }>
}

export { ApiError };

// ── Duplicate items ──
export interface DuplicateItem {
    id: string
    item_name: string
    pack_size?: string | null
    manufacturer?: string | null
    hsn_code?: string | null
    category?: string | null
    total_qty: number                                   // stored packs
    stock_by_clinic: { location: string; quantity: number }[]
    batch_count: number
    bill_count: number
}
export interface DuplicateGroup {
    match: 'exact' | 'similar'
    items: DuplicateItem[]                              // most stock first
}
export interface ImportDuplicateMatch {
    id: string
    item_name: string
    pack_size?: string | null
    match: 'exact' | 'similar'
}
export interface ImportDuplicateRow {
    row: number                                         // data-row index sent back in row_decisions
    line: number                                        // spreadsheet line number (header = 1)
    item_name: string
    pack_size?: string | null
    matches: ImportDuplicateMatch[]
    same_as_row: { row: number; item_name: string; pack_size?: string | null; match: 'exact' | 'similar' } | null
    suggestion: string                                  // "existing:<id>" | "row:<n>" | "new"
}
