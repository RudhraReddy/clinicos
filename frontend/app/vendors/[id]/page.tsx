"use client"

import { useEffect, useState } from "react"
import { useParams, useRouter } from "next/navigation"
import { toast } from "sonner"
import { ArrowLeft, Loader2, Menu, Pencil, Trash2, ChevronLeft, ChevronRight, Check } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useMenu } from "@/components/layout/AppShell"
import { VendorFormDialog, apiErrorMessage } from "@/components/VendorFormDialog"
import { useAuth } from "@/lib/auth_context"
import { api, type VendorDetail } from "@/lib/api"
import { formatINR } from "@/lib/utils"

// "YYYY-MM-DD" → "22 Nov 2026" without the UTC-midnight off-by-one shift.
function formatDate(d?: string | null) {
    if (!d) return "—"
    const date = new Date(d.includes("T") ? d : `${d}T00:00:00`)
    return date.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" })
}

// Calculate days since invoice date
function invoiceAgeDays(invoiceDate?: string | null): number | null {
    if (!invoiceDate) return null
    const invDate = new Date(invoiceDate.includes("T") ? invoiceDate : `${invoiceDate}T00:00:00`)
    const today = new Date()
    const days = Math.floor((today.getTime() - invDate.getTime()) / (1000 * 60 * 60 * 24))
    return days >= 0 ? days : null
}

function formatQty(n: number) {
    return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/0+$/, "").replace(/\.$/, "")
}

function Detail({ label, value }: { label: string; value?: string | null }) {
    return (
        <div className="min-w-0">
            <p className="text-xs uppercase tracking-wider text-muted-foreground font-semibold">{label}</p>
            <p className="text-sm break-words whitespace-pre-wrap">{value || <span className="text-muted-foreground">—</span>}</p>
        </div>
    )
}

// Check if invoice belongs to a specific month
function isInMonth(invoiceDate: string | undefined | null, monthDate: Date): boolean {
    if (!invoiceDate) return false
    const invDate = new Date(invoiceDate.includes("T") ? invoiceDate : `${invoiceDate}T00:00:00`)
    return invDate.getFullYear() === monthDate.getFullYear() && invDate.getMonth() === monthDate.getMonth()
}

export default function VendorDetailPage() {
    const router = useRouter()
    const params = useParams()
    const vendorId = params.id as string
    const { openMenu } = useMenu()
    const { role } = useAuth()

    const [data, setData] = useState<VendorDetail | null>(null)
    const [loading, setLoading] = useState(true)
    const [editing, setEditing] = useState(false)
    const [confirmDelete, setConfirmDelete] = useState(false)
    const [deleting, setDeleting] = useState(false)

    // Month filter state - null means show all invoices
    const today = new Date()
    const [selectedMonth, setSelectedMonth] = useState<Date | null>(null)

    // Payment modal state
    const [paymentOpen, setPaymentOpen] = useState(false)
    const [selectedInvoices, setSelectedInvoices] = useState<Set<string>>(new Set())
    const [amountPaid, setAmountPaid] = useState("")
    const [paidDate, setPaidDate] = useState(today.toISOString().split('T')[0])
    const [balanceUnpaid, setBalanceUnpaid] = useState(false)
    const [pendingInvoiceId, setPendingInvoiceId] = useState("")
    const [submitting, setSubmitting] = useState(false)

    const load = async () => {
        try {
            setData(await api.getVendor(vendorId))
        } catch (err) {
            toast.error(apiErrorMessage(err, "Could not load vendor"))
        } finally {
            setLoading(false)
        }
    }

    useEffect(() => { load() }, [vendorId]) // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        if (!confirmDelete) return
        const t = setTimeout(() => setConfirmDelete(false), 4000)
        return () => clearTimeout(t)
    }, [confirmDelete])

    const handleDelete = async () => {
        if (!data) return
        if (!confirmDelete) { setConfirmDelete(true); return }
        setDeleting(true)
        try {
            const res = await api.deleteVendor(data.vendor.id)
            toast.success(res.message)
            router.push("/vendors")
        } catch (err) {
            toast.error(apiErrorMessage(err, "Could not delete vendor"))
            setDeleting(false)
            setConfirmDelete(false)
        }
    }

    const header = (title: string) => (
        <div className="flex items-center gap-3 flex-wrap">
            <button
                type="button"
                onClick={openMenu}
                className="shrink-0 rounded-md p-1 text-foreground hover:bg-accent transition-colors"
            >
                <Menu className="h-6 w-6" />
                <span className="sr-only">Toggle Menu</span>
            </button>
            <Button variant="ghost" onClick={() => router.push("/vendors")}>
                <ArrowLeft className="h-4 w-4 mr-2" /> Vendors
            </Button>
            <h1 className="text-2xl font-bold tracking-tight min-w-0 break-words">{title}</h1>
            {data && (
                <div className="ml-auto flex items-center gap-2">
                    {role === "admin" && data.summary.invoice_count === 0 && (
                        <Button variant={confirmDelete ? "destructive" : "outline"} size="sm" onClick={handleDelete} disabled={deleting}>
                            {deleting ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Trash2 className="mr-1.5 h-3.5 w-3.5" />}
                            {confirmDelete ? "Click again to delete" : "Delete"}
                        </Button>
                    )}
                    <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
                        <Pencil className="mr-1.5 h-3.5 w-3.5" /> Edit
                    </Button>
                </div>
            )}
        </div>
    )

    if (loading) {
        return <div className="space-y-6">{header("Vendor")}<div className="flex justify-center py-16"><Loader2 className="h-8 w-8 animate-spin text-muted-foreground" /></div></div>
    }
    if (!data) {
        return <div className="space-y-6">{header("Vendor")}<p className="text-center text-muted-foreground py-16">Vendor not found.</p></div>
    }

    const { vendor, summary, invoices, items } = data

    // Filter invoices by selected month (or show all if null)
    const monthInvoices = selectedMonth
        ? invoices.filter(inv => isInMonth(inv.invoice_date || inv.upload_date, selectedMonth))
        : invoices

    // Calculate month-specific metrics
    const monthMetrics = {
        totalAmount: monthInvoices.reduce((sum, inv) => sum + (inv.total_amount || 0), 0),
        unpaidAmount: monthInvoices
            .filter(inv => !inv.paid_date)
            .reduce((sum, inv) => sum + (inv.total_amount || 0), 0),
        paidAmount: monthInvoices
            .filter(inv => inv.paid_date)
            .reduce((sum, inv) => sum + (inv.total_amount || 0), 0),
    }

    // Format month display
    const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    const monthDisplay = selectedMonth ? `${monthNames[selectedMonth.getMonth()]} ${selectedMonth.getFullYear()}` : "All Invoices"

    // Navigation handlers
    const prevMonth = () => {
        if (!selectedMonth) {
            setSelectedMonth(new Date(today.getFullYear(), today.getMonth()))
        } else {
            const newDate = new Date(selectedMonth)
            newDate.setMonth(newDate.getMonth() - 1)
            setSelectedMonth(newDate)
        }
    }
    const nextMonth = () => {
        if (!selectedMonth) {
            setSelectedMonth(new Date(today.getFullYear(), today.getMonth()))
        } else {
            const newDate = new Date(selectedMonth)
            newDate.setMonth(newDate.getMonth() + 1)
            setSelectedMonth(newDate)
        }
    }
    const clearMonth = () => {
        setSelectedMonth(null)
    }

    return (
        <div className="space-y-6">
            {header(vendor.name)}

            <Card>
                <CardContent className="pt-6 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                    <Detail label="DL number" value={vendor.dl_number} />
                    <Detail label="GST number" value={vendor.gst_number} />
                    <Detail label="Contact" value={vendor.contact} />
                    <Detail label="Notes" value={vendor.notes} />
                    {vendor.aliases?.length > 0 && (
                        <div className="sm:col-span-2 lg:col-span-4">
                            <Detail label="Also invoiced as" value={vendor.aliases.join(", ")} />
                        </div>
                    )}
                </CardContent>
            </Card>

            {/* KPI Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <Card>
                    <CardHeader className="pb-2"><CardTitle className="text-sm font-medium text-muted-foreground">Total</CardTitle></CardHeader>
                    <CardContent>
                        <p className="text-2xl font-bold tabular-nums">{formatINR(monthMetrics.totalAmount)}</p>
                        <p className="text-xs text-muted-foreground">{monthInvoices.length} invoice{monthInvoices.length !== 1 ? "s" : ""}</p>
                    </CardContent>
                </Card>
                <Card className={monthMetrics.unpaidAmount > 0 ? "border-red-300 dark:border-red-900" : undefined}>
                    <CardHeader className="pb-2"><CardTitle className="text-sm font-medium text-muted-foreground">Unpaid</CardTitle></CardHeader>
                    <CardContent>
                        <p className={`text-2xl font-bold tabular-nums ${monthMetrics.unpaidAmount > 0 ? "text-red-600 dark:text-red-400" : ""}`}>
                            {formatINR(monthMetrics.unpaidAmount)}
                        </p>
                        <p className="text-xs text-muted-foreground">
                            {monthInvoices.filter(inv => !inv.paid_date).length} unpaid invoice{monthInvoices.filter(inv => !inv.paid_date).length !== 1 ? "s" : ""}
                        </p>
                    </CardContent>
                </Card>
                <Card>
                    <CardHeader className="pb-2"><CardTitle className="text-sm font-medium text-muted-foreground">Paid</CardTitle></CardHeader>
                    <CardContent>
                        <p className="text-2xl font-bold tabular-nums">{formatINR(monthMetrics.paidAmount)}</p>
                        <p className="text-xs text-muted-foreground">
                            {monthInvoices.filter(inv => inv.paid_date).length} paid invoice{monthInvoices.filter(inv => inv.paid_date).length !== 1 ? "s" : ""}
                        </p>
                    </CardContent>
                </Card>
            </div>

            {/* Tabs with Month Picker */}
            <Tabs defaultValue="invoices">
                <div className="flex items-center gap-4">
                    <TabsList>
                        <TabsTrigger value="invoices">Invoices ({monthInvoices.length})</TabsTrigger>
                        <TabsTrigger value="items">Items ({items.length})</TabsTrigger>
                    </TabsList>

                    {/* Paid Button + Month/Year Picker */}
                    <div className="flex items-center gap-3 ml-auto">
                        <Button
                            size="sm"
                            onClick={() => {
                                if (selectedInvoices.size === 0) {
                                    toast.error("Please select at least one invoice")
                                    return
                                }
                                setPaymentOpen(true)
                            }}
                            disabled={selectedInvoices.size === 0}
                        >
                            <Check className="h-4 w-4 mr-1" />
                            Mark Paid ({selectedInvoices.size})
                        </Button>

                        <div className="flex items-center gap-2">
                            {selectedMonth ? (
                                <>
                                    <Button variant="ghost" size="sm" onClick={prevMonth}>
                                        <ChevronLeft className="h-4 w-4" />
                                    </Button>

                                    <Select
                                        value={selectedMonth.getMonth().toString()}
                                        onValueChange={(m) => {
                                            const newDate = new Date(selectedMonth)
                                            newDate.setMonth(parseInt(m))
                                            setSelectedMonth(newDate)
                                        }}
                                    >
                                        <SelectTrigger className="w-[110px] h-9">
                                            <SelectValue />
                                        </SelectTrigger>
                                        <SelectContent>
                                            {monthNames.map((name, idx) => (
                                                <SelectItem key={idx} value={idx.toString()}>
                                                    {name}
                                                </SelectItem>
                                            ))}
                                        </SelectContent>
                                    </Select>

                                    <Select
                                        value={selectedMonth.getFullYear().toString()}
                                        onValueChange={(y) => {
                                            const newDate = new Date(selectedMonth)
                                            newDate.setFullYear(parseInt(y))
                                            setSelectedMonth(newDate)
                                        }}
                                    >
                                        <SelectTrigger className="w-[90px] h-9">
                                            <SelectValue />
                                        </SelectTrigger>
                                        <SelectContent>
                                            {Array.from({length: 5}, (_, i) => {
                                                const year = new Date().getFullYear() - 2 + i
                                                return (
                                                    <SelectItem key={year} value={year.toString()}>
                                                        {year}
                                                    </SelectItem>
                                                )
                                            })}
                                        </SelectContent>
                                    </Select>

                                    <Button variant="ghost" size="sm" onClick={nextMonth}>
                                        <ChevronRight className="h-4 w-4" />
                                    </Button>

                                    <Button variant="outline" size="sm" onClick={clearMonth} className="text-xs">
                                        Clear
                                    </Button>
                                </>
                            ) : (
                                <>
                                    <span className="text-sm font-semibold text-muted-foreground">All Invoices</span>
                                    <Button variant="outline" size="sm" onClick={() => setSelectedMonth(new Date(today.getFullYear(), today.getMonth()))} className="text-xs">
                                        Select Month
                                    </Button>
                                </>
                            )}
                        </div>
                    </div>
                </div>

                <TabsContent value="invoices">
                    <Card>
                        <CardContent className="p-0">
                            {monthInvoices.length === 0 ? (
                                <p className="text-center text-muted-foreground py-12">No invoices from this vendor in {monthDisplay}.</p>
                            ) : (
                                <div className="overflow-x-auto">
                                    <Table>
                                        <TableHeader>
                                            <TableRow>
                                                <TableHead className="w-10">
                                                    <input
                                                        type="checkbox"
                                                        checked={monthInvoices.filter(inv => !inv.paid_date).length > 0 && monthInvoices.filter(inv => !inv.paid_date).every(inv => selectedInvoices.has(inv.invoice_number))}
                                                        disabled={monthInvoices.every(inv => inv.paid_date)}
                                                        onChange={(e) => {
                                                            const unpaidInvoices = monthInvoices.filter(inv => !inv.paid_date)
                                                            if (e.target.checked) {
                                                                setSelectedInvoices(new Set(unpaidInvoices.map(inv => inv.invoice_number)))
                                                            } else {
                                                                setSelectedInvoices(new Set())
                                                            }
                                                        }}
                                                        aria-label="Select all unpaid invoices"
                                                    />
                                                </TableHead>
                                                <TableHead>Invoice no</TableHead>
                                                <TableHead>Date</TableHead>
                                                <TableHead>Clinic</TableHead>
                                                <TableHead className="text-right">Amount</TableHead>
                                                <TableHead>Age</TableHead>
                                                <TableHead>Paid date</TableHead>
                                                <TableHead>Type</TableHead>
                                                <TableHead>Status</TableHead>
                                            </TableRow>
                                        </TableHeader>
                                        <TableBody>
                                            {monthInvoices.map(inv => {
                                                const age = invoiceAgeDays(inv.invoice_date)
                                                return (
                                                <TableRow
                                                    key={inv.invoice_number}
                                                    className={selectedInvoices.has(inv.invoice_number) ? "bg-primary/5" : "cursor-pointer hover:bg-muted/50"}
                                                    onClick={() => router.push(`/inventory/history/${encodeURIComponent(inv.invoice_number)}`)}
                                                >
                                                    <TableCell className="w-10" onClick={(e) => e.stopPropagation()}>
                                                        <input
                                                            type="checkbox"
                                                            checked={selectedInvoices.has(inv.invoice_number)}
                                                            disabled={!!inv.paid_date}
                                                            onChange={(e) => {
                                                                e.stopPropagation()
                                                                const next = new Set(selectedInvoices)
                                                                if (e.target.checked) next.add(inv.invoice_number)
                                                                else next.delete(inv.invoice_number)
                                                                setSelectedInvoices(next)
                                                            }}
                                                            aria-label={`Select ${inv.invoice_number}`}
                                                        />
                                                    </TableCell>
                                                    <TableCell className="font-medium">{inv.invoice_number}</TableCell>
                                                    <TableCell>{formatDate(inv.invoice_date || inv.upload_date)}</TableCell>
                                                    <TableCell className="text-muted-foreground">{inv.location_name || "—"}</TableCell>
                                                    <TableCell className="text-right tabular-nums">{formatINR(inv.total_amount)}</TableCell>
                                                    <TableCell className="text-muted-foreground">{age != null ? `${age}d` : "—"}</TableCell>
                                                    <TableCell>{formatDate(inv.paid_date)}</TableCell>
                                                    <TableCell>
                                                        {inv.payment_mode ? (
                                                            <span className="inline-flex items-center rounded-full px-2 py-1 text-xs font-medium ring-1 ring-inset bg-green-50 text-green-700 ring-green-600/20 dark:bg-green-900/20 dark:text-green-400">
                                                                {inv.payment_mode.toUpperCase()}
                                                            </span>
                                                        ) : "—"}
                                                    </TableCell>
                                                    <TableCell>
                                                        {inv.paid_date ? (
                                                            <Badge className="bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400 hover:bg-green-100">Paid</Badge>
                                                        ) : (
                                                            <Badge className="bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400 hover:bg-red-100">Unpaid</Badge>
                                                        )}
                                                    </TableCell>
                                                </TableRow>
                                                )
                                            })}
                                        </TableBody>
                                    </Table>
                                </div>
                            )}
                        </CardContent>
                    </Card>
                    {monthInvoices.length > 0 && (
                        <p className="text-xs text-muted-foreground mt-2">Select invoices with checkboxes and click "Mark Paid" to record payment.</p>
                    )}
                </TabsContent>

                <TabsContent value="items">
                    <Card>
                        <CardContent className="p-0">
                            {items.length === 0 ? (
                                <p className="text-center text-muted-foreground py-12">No items bought from this vendor yet.</p>
                            ) : (
                                <div className="overflow-x-auto">
                                    <Table>
                                        <TableHeader>
                                            <TableRow>
                                                <TableHead>Item</TableHead>
                                                <TableHead>Manufacturer</TableHead>
                                                <TableHead className="text-right">Qty bought</TableHead>
                                                <TableHead className="text-right">Invoices</TableHead>
                                                <TableHead>Last bought</TableHead>
                                                <TableHead className="text-right">Last rate</TableHead>
                                                <TableHead className="text-right">MRP</TableHead>
                                            </TableRow>
                                        </TableHeader>
                                        <TableBody>
                                            {items.map(it => (
                                                <TableRow key={it.product_id}>
                                                    <TableCell className="font-medium">
                                                        {it.item_name}
                                                        {it.pack_size && <span className="text-muted-foreground font-normal"> · {it.pack_size}</span>}
                                                    </TableCell>
                                                    <TableCell className="text-muted-foreground">{it.manufacturer || "—"}</TableCell>
                                                    <TableCell className="text-right tabular-nums">
                                                        {formatQty(it.quantity)}
                                                        {it.free_quantity > 0 && <span className="text-xs text-muted-foreground"> (incl. {formatQty(it.free_quantity)} free)</span>}
                                                    </TableCell>
                                                    <TableCell className="text-right tabular-nums">{it.invoice_count}</TableCell>
                                                    <TableCell>{formatDate(it.last_date)}</TableCell>
                                                    <TableCell className="text-right tabular-nums">{it.last_rate != null ? formatINR(it.last_rate) : "—"}</TableCell>
                                                    <TableCell className="text-right tabular-nums">{it.last_mrp != null ? formatINR(it.last_mrp) : "—"}</TableCell>
                                                </TableRow>
                                            ))}
                                        </TableBody>
                                    </Table>
                                </div>
                            )}
                        </CardContent>
                    </Card>
                    {items.length > 0 && (
                        <p className="text-xs text-muted-foreground mt-2">Quantities are in packs, as entered on the invoices.</p>
                    )}
                </TabsContent>
            </Tabs>

            {/* Payment Modal */}
            <Dialog open={paymentOpen} onOpenChange={setPaymentOpen}>
                <DialogContent className="max-w-2xl">
                    <DialogHeader>
                        <DialogTitle>Mark Invoices as Paid</DialogTitle>
                    </DialogHeader>

                    <div className="space-y-4">
                        {/* Selected Invoices Summary */}
                        <div>
                            <Label className="text-sm font-medium mb-2 block">Selected Invoices ({selectedInvoices.size})</Label>
                            <div className="border rounded-lg p-3 max-h-[200px] overflow-y-auto space-y-2">
                                {Array.from(selectedInvoices).map(invNum => {
                                    const inv = monthInvoices.find(i => i.invoice_number === invNum)
                                    return inv ? (
                                        <div key={inv.invoice_number} className="flex items-center gap-3 p-2 bg-muted rounded">
                                            <span className="text-sm flex-1 font-medium">{inv.invoice_number}</span>
                                            <span className="text-sm text-muted-foreground">{formatINR(inv.total_amount)}</span>
                                        </div>
                                    ) : null
                                })}
                                {selectedInvoices.size === 0 && (
                                    <p className="text-sm text-muted-foreground">No invoices selected</p>
                                )}
                            </div>
                        </div>

                        {/* Summary */}
                        {selectedInvoices.size > 0 && (
                            <div className="bg-muted p-3 rounded-lg space-y-2">
                                <div className="flex justify-between text-sm">
                                    <span>Total Amount:</span>
                                    <span className="font-medium">
                                        {formatINR(Array.from(selectedInvoices).reduce((sum, id) => {
                                            const inv = monthInvoices.find(i => i.invoice_number === id)
                                            return sum + (inv?.total_amount || 0)
                                        }, 0))}
                                    </span>
                                </div>
                                <div className="flex justify-between text-sm">
                                    <span>Amount Paid:</span>
                                    <span className="font-medium">{formatINR(parseFloat(amountPaid) || 0)}</span>
                                </div>
                                <div className="flex justify-between text-sm border-t pt-2">
                                    <span>Balance/Discount:</span>
                                    <span className={`font-medium ${(Array.from(selectedInvoices).reduce((sum, id) => {
                                        const inv = monthInvoices.find(i => i.invoice_number === id)
                                        return sum + (inv?.total_amount || 0)
                                    }, 0) - (parseFloat(amountPaid) || 0)) > 0 ? 'text-red-600' : 'text-green-600'}`}>
                                        {formatINR(Array.from(selectedInvoices).reduce((sum, id) => {
                                            const inv = monthInvoices.find(i => i.invoice_number === id)
                                            return sum + (inv?.total_amount || 0)
                                        }, 0) - (parseFloat(amountPaid) || 0))}
                                    </span>
                                </div>
                            </div>
                        )}

                        {/* Payment Details */}
                        <div className="grid grid-cols-2 gap-4">
                            <div>
                                <Label htmlFor="paidDate">Paid Date</Label>
                                <Input
                                    id="paidDate"
                                    type="date"
                                    value={paidDate}
                                    onChange={(e) => setPaidDate(e.target.value)}
                                />
                            </div>
                            <div>
                                <Label htmlFor="amountPaid">Amount Paid</Label>
                                <Input
                                    id="amountPaid"
                                    type="number"
                                    step="0.01"
                                    value={amountPaid}
                                    onChange={(e) => setAmountPaid(e.target.value)}
                                    placeholder="0.00"
                                />
                            </div>
                        </div>

                        {/* Balance Option */}
                        {selectedInvoices.size > 0 && (Array.from(selectedInvoices).reduce((sum, id) => {
                            const inv = monthInvoices.find(i => i.invoice_number === id)
                            return sum + (inv?.total_amount || 0)
                        }, 0) - (parseFloat(amountPaid) || 0)) !== 0 && (
                            <div className="border rounded-lg p-3 space-y-3">
                                <label className="flex items-center gap-3 cursor-pointer">
                                    <input
                                        type="checkbox"
                                        checked={balanceUnpaid}
                                        onChange={(e) => setBalanceUnpaid(e.target.checked)}
                                        className="h-4 w-4"
                                    />
                                    <span className="text-sm font-medium">Balance is Unpaid (Need to pay later)</span>
                                </label>

                                {balanceUnpaid && (
                                    <div>
                                        <Label htmlFor="pendingInvoice">Which invoice does the balance apply to?</Label>
                                        <Select value={pendingInvoiceId} onValueChange={setPendingInvoiceId}>
                                            <SelectTrigger>
                                                <SelectValue placeholder="Select invoice..." />
                                            </SelectTrigger>
                                            <SelectContent>
                                                {Array.from(selectedInvoices).map(id => (
                                                    <SelectItem key={id} value={id}>{id}</SelectItem>
                                                ))}
                                            </SelectContent>
                                        </Select>
                                    </div>
                                )}

                                {!balanceUnpaid && (
                                    <p className="text-sm text-green-700 dark:text-green-400">
                                        ✓ Balance will be treated as discount. All invoices will be marked as fully paid.
                                    </p>
                                )}
                            </div>
                        )}
                    </div>

                    <DialogFooter>
                        <Button variant="outline" onClick={() => {
                            setPaymentOpen(false)
                            setSelectedInvoices(new Set())
                            setAmountPaid("")
                            setPaidDate(today.toISOString().split('T')[0])
                            setBalanceUnpaid(false)
                            setPendingInvoiceId("")
                        }}>
                            Cancel
                        </Button>
                        <Button
                            onClick={async () => {
                                setSubmitting(true)
                                try {
                                    await api.markInvoicesPaid({
                                        invoice_numbers: Array.from(selectedInvoices),
                                        paid_date: paidDate,
                                        amount_paid: parseFloat(amountPaid),
                                        payment_mode: 'cash',
                                        balance_unpaid: balanceUnpaid,
                                        pending_invoice_number: pendingInvoiceId || undefined,
                                    })
                                    toast.success(`Marked ${selectedInvoices.size} invoice(s) as paid`)
                                    setPaymentOpen(false)
                                    setSelectedInvoices(new Set())
                                    setAmountPaid("")
                                    setPaidDate(today.toISOString().split('T')[0])
                                    setBalanceUnpaid(false)
                                    setPendingInvoiceId("")
                                    load()
                                } catch (err) {
                                    toast.error(apiErrorMessage(err, "Could not mark invoices as paid"))
                                } finally {
                                    setSubmitting(false)
                                }
                            }}
                            disabled={selectedInvoices.size === 0 || !amountPaid || submitting}
                        >
                            {submitting && <Loader2 className="h-4 w-4 mr-1 animate-spin" />}
                            Mark as Paid
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>

            <VendorFormDialog
                open={editing}
                onOpenChange={setEditing}
                vendor={vendor}
                onSaved={() => load()}
            />
        </div>
    )
}
