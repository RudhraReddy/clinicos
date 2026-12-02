"use client"

import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
    Dialog, DialogContent, DialogDescription,
    DialogFooter, DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Loader2, AlertCircle, CheckCircle2 } from "lucide-react"
import { api, type ImportDuplicateRow } from "@/lib/api"
import { useSettings } from "@/lib/settings_context"

const KNOWN_FIELD_OPTIONS = [
    'Product ID', 'Item Name', 'Pack Size', 'Formula', 'Category',
    'Manufacturer', 'MRP', 'Expiry Date', 'Quantity', 'Batch Number',
    'Purchase Rate', 'Batch GST Rate', 'Product GST Rate', 'HSN Code',
    'Min Stock', 'Generic Tags', 'Initial Quantity', 'Free Quantity', 'Rack Location',
]

interface ImportInventoryDialogProps {
    onSuccess?: () => void
    trigger?: React.ReactNode
}

type Step = 'pick' | 'mapping' | 'import' | 'review' | 'done'

export function ImportInventoryDialog({ onSuccess, trigger }: ImportInventoryDialogProps) {
    const { defaultMinStock } = useSettings()
    const [open, setOpen] = useState(false)
    const [step, setStep] = useState<Step>('pick')
    const [file, setFile] = useState<File | null>(null)
    const [parsing, setParsing] = useState(false)
    const [parseResult, setParseResult] = useState<{
        unknown: string[]
    } | null>(null)
    const [rawMapping, setRawMapping] = useState<Record<string, string>>({})
    const [fieldMapping, setFieldMapping] = useState<Record<string, string>>({})
    const [clinicMapping, setClinicMapping] = useState<Record<string, number>>({})
    const [rackMapping, setRackMapping] = useState<Record<string, number>>({})
    const [locations, setLocations] = useState<{ id: number; name: string }[]>([])
    const [mode, setMode] = useState<'update' | 'overwrite'>('update')
    const [submitting, setSubmitting] = useState(false)
    const [result, setResult] = useState<{ message: string } | null>(null)
    const [errorMsg, setErrorMsg] = useState<string | null>(null)
    // Duplicate review: CSV rows that would create a new item although one
    // that looks the same already exists (or appears earlier in the CSV).
    const [dupRows, setDupRows] = useState<ImportDuplicateRow[]>([])
    const [decisions, setDecisions] = useState<Record<string, string>>({})

    const reset = () => {
        setStep('pick')
        setFile(null)
        setParseResult(null)
        setRawMapping({})
        setFieldMapping({})
        setClinicMapping({})
        setRackMapping({})
        setMode('update')
        setResult(null)
        setErrorMsg(null)
        setDupRows([])
        setDecisions({})
    }

    const handleFilePick = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const f = e.target.files?.[0]
        if (!f) return
        setFile(f)
        setParsing(true)
        setErrorMsg(null)
        try {
            const [parsed, locs] = await Promise.all([
                api.parseImportHeaders(f),
                api.getLocations(),
            ])
            setLocations(locs.filter(l => l.is_active))
            if (parsed.needs_mapping) {
                setParseResult({ unknown: parsed.unknown })
                setStep('mapping')
            } else {
                setStep('import')
            }
        } catch (err: unknown) {
            setErrorMsg(err instanceof Error ? err.message : 'Failed to parse file')
        } finally {
            setParsing(false)
        }
    }

    const handleSubmitMapping = () => {
        const missing = (parseResult?.unknown || []).filter(h => !rawMapping[h])
        if (missing.length > 0) {
            setErrorMsg(`Map all columns before continuing. Unmapped: ${missing.join(', ')}`)
            return
        }
        // Split rawMapping into fieldMapping and clinicMapping
        const fm: Record<string, string> = {}
        const cm: Record<string, number> = {}
        const rm: Record<string, number> = {}
        Object.entries(rawMapping).forEach(([header, val]) => {
            if (val === 'IGNORE') return
            if (val.startsWith('__rack__')) {
                rm[header] = parseInt(val.replace('__rack__', ''))
            } else if (val.startsWith('__clinic__')) {
                cm[header] = parseInt(val.replace('__clinic__', ''))
            } else {
                fm[header] = val
            }
        })
        setFieldMapping(fm)
        setClinicMapping(cm)
        setRackMapping(rm)
        setErrorMsg(null)
        setStep('import')
    }

    // Step 1 of Import: check for duplicates first. If any rows look like an
    // existing item, show the review step; otherwise import straight away.
    const handleImport = async () => {
        if (!file) return
        setSubmitting(true)
        setErrorMsg(null)
        try {
            const check = await api.checkImportDuplicates(file, fieldMapping)
            if (check.rows.length > 0) {
                setDupRows(check.rows)
                setDecisions(Object.fromEntries(check.rows.map(r => [String(r.row), r.suggestion])))
                setStep('review')
                return
            }
            await runImport({})
        } catch (err: unknown) {
            setErrorMsg(err instanceof Error ? err.message : 'Import failed')
        } finally {
            setSubmitting(false)
        }
    }

    const handleConfirmReview = async () => {
        setSubmitting(true)
        setErrorMsg(null)
        try {
            await runImport(decisions)
        } catch (err: unknown) {
            setErrorMsg(err instanceof Error ? err.message : 'Import failed')
        } finally {
            setSubmitting(false)
        }
    }

    const runImport = async (rowDecisions: Record<string, string>) => {
        if (!file) return
        const data = await api.importInventory(file, mode, fieldMapping, clinicMapping, defaultMinStock, rowDecisions, rackMapping)
        setResult({ message: data.message || 'Imported successfully.' })
        setStep('done')
        onSuccess?.()
    }

    return (
        <Dialog open={open} onOpenChange={val => { setOpen(val); if (!val) setTimeout(reset, 300) }}>
            {trigger && <DialogTrigger asChild>{trigger}</DialogTrigger>}
            <DialogContent className={`w-[95vw] max-w-[95vw] rounded-lg ${step === 'review' ? 'sm:max-w-2xl' : 'sm:max-w-[500px]'}`}>

                {step === 'done' && (
                    <div className="flex flex-col items-center justify-center py-6 text-center space-y-4">
                        <div className="rounded-full bg-green-100 p-3 dark:bg-green-900/20">
                            <CheckCircle2 className="h-6 w-6 text-green-600" />
                        </div>
                        <DialogTitle>Import Complete</DialogTitle>
                        <DialogDescription>{result?.message}</DialogDescription>
                        <Button onClick={() => setOpen(false)}>Close</Button>
                    </div>
                )}

                {step === 'pick' && (
                    <>
                        <DialogHeader>
                            <DialogTitle>Import Inventory CSV</DialogTitle>
                            <DialogDescription>
                                Upload a CSV to update or overwrite inventory stock.
                            </DialogDescription>
                        </DialogHeader>
                        <div className="py-4 space-y-4">
                            {errorMsg && (
                                <div className="rounded-md bg-destructive/15 p-3 text-sm text-destructive flex items-center gap-2">
                                    <AlertCircle className="h-4 w-4 shrink-0" />
                                    {errorMsg}
                                </div>
                            )}
                            <div className="space-y-2">
                                <Label>CSV File</Label>
                                <Input type="file" accept=".csv" onChange={handleFilePick} />
                            </div>
                            {parsing && (
                                <div className="flex items-center gap-2 text-sm text-muted-foreground">
                                    <Loader2 className="h-4 w-4 animate-spin" />
                                    Analysing headers…
                                </div>
                            )}
                        </div>
                    </>
                )}

                {step === 'mapping' && parseResult && (
                    <>
                        <DialogHeader>
                            <DialogTitle>Map Columns</DialogTitle>
                            <DialogDescription>
                                Some columns were not recognised. Tell us what each one is.
                            </DialogDescription>
                        </DialogHeader>
                        <div className="py-4 space-y-4 max-h-[60vh] overflow-y-auto">
                            {errorMsg && (
                                <div className="rounded-md bg-destructive/15 p-3 text-sm text-destructive flex items-center gap-2">
                                    <AlertCircle className="h-4 w-4 shrink-0" />
                                    {errorMsg}
                                </div>
                            )}
                            {parseResult.unknown.map(h => (
                                <div key={h} className="flex items-center gap-2">
                                    <span className="text-sm font-mono flex-1 truncate" title={h}>{h}</span>
                                    <span className="text-muted-foreground text-xs shrink-0">→</span>
                                    <Select
                                        value={rawMapping[h] || ''}
                                        onValueChange={val => setRawMapping(prev => ({ ...prev, [h]: val }))}
                                    >
                                        <SelectTrigger className="h-8 w-44 text-sm shrink-0">
                                            <SelectValue placeholder="Select…" />
                                        </SelectTrigger>
                                        <SelectContent>
                                            <SelectItem value="IGNORE">Ignore this column</SelectItem>
                                            {KNOWN_FIELD_OPTIONS.map(o => (
                                                <SelectItem key={o} value={o}>{o}</SelectItem>
                                            ))}
                                            {locations.length > 0 && locations.map(l => (
                                                <SelectItem key={`loc-${l.id}`} value={`__clinic__${l.id}`}>
                                                    📍 {l.name}
                                                </SelectItem>
                                            ))}
                                            {locations.map(l => (
                                                <SelectItem key={`rack-${l.id}`} value={`__rack__${l.id}`}>
                                                    🗄️ {l.name} Rack
                                                </SelectItem>
                                            ))}
                                        </SelectContent>
                                    </Select>
                                </div>
                            ))}
                        </div>
                        <DialogFooter>
                            <Button variant="ghost" onClick={() => setStep('pick')}>Back</Button>
                            <Button onClick={handleSubmitMapping}>Continue</Button>
                        </DialogFooter>
                    </>
                )}

                {step === 'import' && (
                    <>
                        <DialogHeader>
                            <DialogTitle>Import Inventory CSV</DialogTitle>
                            <DialogDescription>Choose how stock quantities are applied.</DialogDescription>
                        </DialogHeader>
                        <div className="py-4 space-y-4">
                            {errorMsg && (
                                <div className="rounded-md bg-destructive/15 p-3 text-sm text-destructive flex items-center gap-2">
                                    <AlertCircle className="h-4 w-4 shrink-0" />
                                    {errorMsg}
                                </div>
                            )}
                            <p className="text-sm text-muted-foreground mb-3 rounded-md bg-muted/50 p-2">
                                Quantities are in <b>tablets</b> (single pieces), not strips. Pack Size is tablets per
                                strip (e.g. 15&apos;s pack) and MRP is the price of one strip.
                            </p>
                            <RadioGroup value={mode} onValueChange={(v: 'update' | 'overwrite') => setMode(v)}>
                                <div className="flex items-start space-x-2">
                                    <RadioGroupItem value="update" id="update" className="mt-1" />
                                    <div className="grid gap-1.5">
                                        <Label htmlFor="update" className="font-medium">Update (Add to Stock)</Label>
                                        <p className="text-sm text-muted-foreground">Adds quantities to existing stock. Use for restocking.</p>
                                    </div>
                                </div>
                                <div className="flex items-start space-x-2">
                                    <RadioGroupItem value="overwrite" id="overwrite" className="mt-1" />
                                    <div className="grid gap-1.5">
                                        <Label htmlFor="overwrite" className="font-medium">Overwrite (Set Stock)</Label>
                                        <p className="text-sm text-muted-foreground">Sets stock to exactly the CSV values. Adjusts automatically.</p>
                                    </div>
                                </div>
                            </RadioGroup>
                        </div>
                        <DialogFooter>
                            <Button variant="ghost" onClick={() => setStep(parseResult ? 'mapping' : 'pick')}>Back</Button>
                            <Button onClick={handleImport} disabled={submitting}>
                                {submitting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                                Import
                            </Button>
                        </DialogFooter>
                    </>
                )}

                {step === 'review' && (
                    <>
                        <DialogHeader>
                            <DialogTitle>Possible duplicate items</DialogTitle>
                            <DialogDescription>
                                {dupRows.length} row{dupRows.length !== 1 ? 's' : ''} in this CSV would create a new item, but a
                                similar item already exists. Choose what each row should do. Nothing is saved until you
                                click Import.
                            </DialogDescription>
                        </DialogHeader>
                        <div className="py-2 space-y-3 max-h-[60vh] overflow-y-auto">
                            {errorMsg && (
                                <div className="rounded-md bg-destructive/15 p-3 text-sm text-destructive flex items-center gap-2">
                                    <AlertCircle className="h-4 w-4 shrink-0" />
                                    {errorMsg}
                                </div>
                            )}
                            {dupRows.map(r => (
                                <div key={r.row} className="border rounded-md p-3 space-y-2">
                                    <p className="text-sm">
                                        <span className="text-muted-foreground">Line {r.line}:</span>{' '}
                                        <span className="font-medium">{r.item_name}</span>
                                        <span className="text-muted-foreground"> · {r.pack_size || 'no pack'}</span>
                                    </p>
                                    <Select
                                        value={decisions[String(r.row)] || 'new'}
                                        onValueChange={v => setDecisions(prev => ({ ...prev, [String(r.row)]: v }))}
                                    >
                                        <SelectTrigger className="h-9 text-sm" aria-label={`Action for line ${r.line}`}>
                                            <SelectValue />
                                        </SelectTrigger>
                                        <SelectContent>
                                            {r.matches.map(m => (
                                                <SelectItem key={m.id} value={`existing:${m.id}`}>
                                                    Add to existing: {m.item_name} · {m.pack_size || 'no pack'}
                                                    {m.match === 'exact' ? ' (same item)' : ' (similar name)'}
                                                </SelectItem>
                                            ))}
                                            {r.same_as_row && (
                                                <SelectItem value={`row:${r.same_as_row.row}`}>
                                                    Same item as line {r.same_as_row.row + 2}: {r.same_as_row.item_name}
                                                    {r.same_as_row.match === 'exact' ? ' (same item)' : ' (similar name)'}
                                                </SelectItem>
                                            )}
                                            <SelectItem value="new">Create as a new item</SelectItem>
                                        </SelectContent>
                                    </Select>
                                </div>
                            ))}
                        </div>
                        <DialogFooter>
                            <Button variant="ghost" onClick={() => { setStep('import'); setErrorMsg(null) }} disabled={submitting}>Back</Button>
                            <Button onClick={handleConfirmReview} disabled={submitting}>
                                {submitting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                                Import
                            </Button>
                        </DialogFooter>
                    </>
                )}

            </DialogContent>
        </Dialog>
    )
}
