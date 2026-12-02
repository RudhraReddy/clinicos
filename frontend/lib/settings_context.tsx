"use client"

import React, { createContext, useContext, useState, useEffect } from 'react'

export const ALL_INVENTORY_COLUMNS = [
    { id: 'item_name',       label: 'Item Name',   required: true  },
    { id: 'quantity',        label: 'Qty',          required: false },
    { id: 'price',           label: 'MRP',          required: false },
    { id: 'expiry_date',     label: 'Next Expiry',  required: false },
    { id: 'status',          label: 'Status',       required: false },
    { id: 'manufacturer',    label: 'MFG',          required: false },
    { id: 'vendor',          label: 'Vendor',       required: false },
    { id: 'pack_size',       label: 'Pack',         required: false },
    { id: 'category',        label: 'Category',     required: false },
    { id: 'rack_location',   label: 'Rack',         required: false },
    { id: 'total_value',     label: 'Total Value',  required: false },
    { id: 'id',              label: 'ID',           required: false },
    { id: 'hsn_code',        label: 'HSN',          required: false },
    { id: 'gst_rate',        label: 'GST %',        required: false },
    { id: 'min_stock_level', label: 'Min Stock',    required: false },
]

export const DEFAULT_INVENTORY_COLUMNS = [
    'item_name', 'manufacturer', 'vendor', 'pack_size',
    'quantity', 'price', 'expiry_date', 'status',
]

export const ALL_PATIENT_COLUMNS = [
    { id: 'patient_id',   label: 'ID',          required: false },
    { id: 'name',         label: 'Name',         required: true  },
    { id: 'phone_number', label: 'Phone',        required: false },
    { id: 'age',          label: 'Age',          required: false },
    { id: 'sex',          label: 'Sex',          required: false },
    { id: 'address',      label: 'Address',      required: false },
    { id: 'reference_patient_name', label: 'Referred By', required: false },
    { id: 'created_at',   label: 'Joined',       required: false },
] as const

export const DEFAULT_PATIENT_COLUMNS = ['name', 'phone_number', 'age', 'sex']

export const ALL_VENDOR_COLUMNS = [
    { id: 'name',           label: 'Vendor Name',    required: true  },
    { id: 'gst_number',     label: 'GST Number',     required: false },
    { id: 'dl_number',      label: 'DL Number',      required: false },
    { id: 'contact',        label: 'Contact',        required: false },
    { id: 'invoice_count',  label: 'Invoices',       required: false },
    { id: 'total_amount',   label: 'Total Purchases', required: false },
    { id: 'unpaid_amount',  label: 'Unpaid',         required: false },
]

export const DEFAULT_VENDOR_COLUMNS = [
    'name', 'gst_number', 'dl_number', 'contact', 'invoice_count', 'total_amount', 'unpaid_amount',
]

interface SettingsContextType {
    clinicName: string
    // Printed on medicine bills (InvoicePrint). Falls back to clinicName until set.
    pharmacyName: string
    clinicAddress: string
    clinicPhone: string
    clinicLicense: string
    referenceDoctor: string
    consultantName: string
    appFontSize: number
    expiryReminderMonths: number
    defaultMinStock: number
    defaultInventoryColumns: string[]
    defaultPatientColumns: string[]
    defaultVendorColumns: string[]
    setSettings: (settings: Partial<Omit<SettingsContextType, 'setSettings' | 'setPreviewFontSize'>>) => void
    setPreviewFontSize: (size: number | null) => void
}

const SettingsContext = createContext<SettingsContextType | undefined>(undefined)

export function SettingsProvider({ children }: { children: React.ReactNode }) {
    const [clinicName, setClinicName] = useState("Teja Reddy Clinic")
    const [pharmacyName, setPharmacyName] = useState("")
    const [clinicAddress, setClinicAddress] = useState("#3145 Here and there, TS 500081")
    const [clinicPhone, setClinicPhone] = useState("+91 98765 43210")
    const [clinicLicense, setClinicLicense] = useState("TG/WLU/2025-140763")
    const [referenceDoctor, setReferenceDoctor] = useState("")
    const [consultantName, setConsultantName] = useState("")
    const [appFontSize, setAppFontSize] = useState(16)
    const [expiryReminderMonths, setExpiryReminderMonths] = useState(6)
    const [defaultMinStock, setDefaultMinStock] = useState(10)
    const [defaultInventoryColumns, setDefaultInventoryColumns] = useState<string[]>(DEFAULT_INVENTORY_COLUMNS)
    const [defaultPatientColumns, setDefaultPatientColumns] = useState<string[]>(DEFAULT_PATIENT_COLUMNS)
    const [defaultVendorColumns, setDefaultVendorColumns] = useState<string[]>(DEFAULT_VENDOR_COLUMNS)
    const [previewFontSize, setPreviewFontSize] = useState<number | null>(null)

    const currentFontSize = previewFontSize !== null ? previewFontSize : appFontSize

    useEffect(() => {
        const storedName       = localStorage.getItem("clinic_name")
        const storedPharmacy   = localStorage.getItem("pharmacy_name")
        const storedAddress    = localStorage.getItem("clinic_address")
        const storedPhone      = localStorage.getItem("clinic_phone")
        const storedLicense    = localStorage.getItem("clinic_license")
        const storedRefDoc     = localStorage.getItem("clinic_ref_doc")
        const storedConsultant = localStorage.getItem("clinic_consultant_name")
        const storedFontSize   = localStorage.getItem("clinic_font_size")
        const storedExpiry     = localStorage.getItem("expiry_reminder_months")
        const storedDefaultMinStock = localStorage.getItem("inventory_default_min_stock")
        const storedCols       = localStorage.getItem("inventory_default_columns")

        if (storedName)    setClinicName(storedName)
        if (storedPharmacy) setPharmacyName(storedPharmacy)
        if (storedAddress !== null) setClinicAddress(storedAddress)
        if (storedPhone !== null)   setClinicPhone(storedPhone)
        if (storedLicense !== null) setClinicLicense(storedLicense)
        if (storedRefDoc !== null)  setReferenceDoctor(storedRefDoc)
        if (storedConsultant !== null) setConsultantName(storedConsultant)
        if (storedFontSize) {
            const parsed = parseInt(storedFontSize, 10)
            if (!isNaN(parsed) && parsed >= 12 && parsed <= 24) setAppFontSize(parsed)
        }
        if (storedExpiry) {
            const parsed = parseInt(storedExpiry, 10)
            if (!isNaN(parsed) && parsed >= 1 && parsed <= 24) setExpiryReminderMonths(parsed)
        }
        if (storedDefaultMinStock) {
            const parsed = parseInt(storedDefaultMinStock, 10)
            if (!isNaN(parsed) && parsed >= 1 && parsed <= 9999) setDefaultMinStock(parsed)
        }
        if (storedCols) {
            try {
                const parsed = JSON.parse(storedCols)
                if (Array.isArray(parsed) && parsed.length > 0) setDefaultInventoryColumns(parsed)
            } catch { /* ignore corrupt value */ }
        }
        const storedPatientCols = localStorage.getItem("patient_columns")
        if (storedPatientCols) {
            try {
                const parsed = JSON.parse(storedPatientCols)
                if (Array.isArray(parsed) && parsed.length > 0) setDefaultPatientColumns(parsed)
            } catch { /* ignore */ }
        }
        const storedVendorCols = localStorage.getItem("vendor_columns")
        if (storedVendorCols) {
            try {
                const parsed = JSON.parse(storedVendorCols)
                if (Array.isArray(parsed) && parsed.length > 0) setDefaultVendorColumns(parsed)
            } catch { /* ignore */ }
        }
    }, [])

    useEffect(() => {
        document.documentElement.style.fontSize = `${currentFontSize}px`
    }, [currentFontSize])

    const setSettings = (settings: Partial<Omit<SettingsContextType, 'setSettings' | 'setPreviewFontSize'>>) => {
        if (settings.clinicName !== undefined) {
            setClinicName(settings.clinicName)
            localStorage.setItem("clinic_name", settings.clinicName)
        }
        if (settings.pharmacyName !== undefined) {
            setPharmacyName(settings.pharmacyName)
            localStorage.setItem("pharmacy_name", settings.pharmacyName)
        }
        if (settings.clinicAddress !== undefined) {
            setClinicAddress(settings.clinicAddress)
            localStorage.setItem("clinic_address", settings.clinicAddress)
        }
        if (settings.clinicPhone !== undefined) {
            setClinicPhone(settings.clinicPhone)
            localStorage.setItem("clinic_phone", settings.clinicPhone)
        }
        if (settings.clinicLicense !== undefined) {
            setClinicLicense(settings.clinicLicense)
            localStorage.setItem("clinic_license", settings.clinicLicense)
        }
        if (settings.referenceDoctor !== undefined) {
            setReferenceDoctor(settings.referenceDoctor)
            localStorage.setItem("clinic_ref_doc", settings.referenceDoctor)
        }
        if (settings.consultantName !== undefined) {
            setConsultantName(settings.consultantName)
            localStorage.setItem("clinic_consultant_name", settings.consultantName)
        }
        if (settings.appFontSize !== undefined) {
            setAppFontSize(settings.appFontSize)
            localStorage.setItem("clinic_font_size", settings.appFontSize.toString())
        }
        if (settings.expiryReminderMonths !== undefined) {
            setExpiryReminderMonths(settings.expiryReminderMonths)
            localStorage.setItem("expiry_reminder_months", settings.expiryReminderMonths.toString())
        }
        if (settings.defaultMinStock !== undefined) {
            setDefaultMinStock(settings.defaultMinStock)
            localStorage.setItem("inventory_default_min_stock", settings.defaultMinStock.toString())
        }
        if (settings.defaultInventoryColumns !== undefined) {
            const cols = ['item_name', ...settings.defaultInventoryColumns.filter(c => c !== 'item_name')]
            setDefaultInventoryColumns(cols)
            localStorage.setItem("inventory_default_columns", JSON.stringify(cols))
        }
        if (settings.defaultPatientColumns !== undefined) {
            const cols = ['name', ...settings.defaultPatientColumns.filter(c => c !== 'name')]
            setDefaultPatientColumns(cols)
            localStorage.setItem("patient_columns", JSON.stringify(cols))
        }
        if (settings.defaultVendorColumns !== undefined) {
            const cols = ['name', ...settings.defaultVendorColumns.filter(c => c !== 'name')]
            setDefaultVendorColumns(cols)
            localStorage.setItem("vendor_columns", JSON.stringify(cols))
        }
    }

    return (
        <SettingsContext.Provider value={{
            clinicName,
            pharmacyName: pharmacyName || clinicName,
            clinicAddress,
            clinicPhone,
            clinicLicense,
            referenceDoctor,
            consultantName,
            appFontSize: currentFontSize,
            expiryReminderMonths,
            defaultMinStock,
            defaultInventoryColumns,
            defaultPatientColumns,
            defaultVendorColumns,
            setSettings,
            setPreviewFontSize
        }}>
            {children}
        </SettingsContext.Provider>
    )
}

export function useSettings() {
    const context = useContext(SettingsContext)
    if (context === undefined) {
        throw new Error("useSettings must be used within a SettingsProvider")
    }
    return context
}
