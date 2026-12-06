import { useState, useEffect } from 'react'
import { Routes, Route, useNavigate, useLocation } from 'react-router-dom'
import { motion, AnimatePresence } from 'motion/react'
import {
  Upload, FileText, Brain, Database, CheckCircle2, AlertTriangle,
  XCircle, ArrowRight, Loader2, Clock, Zap, AlertCircle,
  Check, X, Pencil, ThumbsUp, ThumbsDown, Play, User, Search,
  Building2, Receipt, ArrowLeftRight, Landmark, RotateCcw
} from 'lucide-react'

type PostingMode = 'charge' | 'invoice' | 'bank_transfer'

interface ErpPartner {
  id: number | null
  name: string
  code: string
  is_customer: boolean
  is_vendor: boolean
}

interface ErpInvoice {
  invoice_id: number
  invoice_no: string
  bp_id: number | null
  bp_name: string
  is_sotrx: boolean
  type: 'AR' | 'AP'
  open_amt: number
  grand_total: number
  date_invoiced: string
  due_date: string
  kode_akun: string
}

interface ErpBankAccount {
  id: number
  name: string
  account_no: string
  label: string
}

interface ActionSubmitPayload {
  kode_akun_baru?: string
  catatan?: string
  posting_mode?: PostingMode
  bp_id?: number
  bp_name?: string
  invoice_id?: number
  invoice_no?: string
  from_bank_id?: number
  to_bank_id?: number
}

interface TransactionResult {
  id: string
  tanggal: string
  keterangan: string
  teks_bersih?: string
  kategori_nlp?: string
  jenis: 'DB' | 'CR' | string
  debit: number
  kredit: number
  saldo: number
  mutasi: number
  kode_akun: string
  nama_akun: string
  kandidat_kode_akun?: string
  kandidat_nama_akun?: string
  status: 'auto_match' | 'suggestion' | 'not_found' | 'confirmed' | 'rejected'
  metode: string
  conf: number
  confidence_tinggi: boolean
  threshold: number
  pool?: string
  nama_pihak?: string
  invoice_no?: string
  invoice_id?: number
  invoice_status?: string
  erp_posted?: boolean
  erp_payment_id?: string | null
}

interface CoaItem {
  kode: string
  nama: string
  label: string
  account_type?: string
}

interface Stats {
  total: number
  auto_match: number
  suggestion: number
  not_found: number
  manual: number
  confirmed: number
  rejected: number
  coverage: number
}

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000/api'
const NLP_THRESHOLD = 0.72

function formatCurrency(val: number) {
  return new Intl.NumberFormat('id-ID').format(val)
}

function mapStatus(s: string): TransactionResult['status'] {
  if (s === 'auto_match' || s === 'auto') return 'auto_match'
  if (s === 'suggestion' || s === 'review') return 'suggestion'
  if (s === 'confirmed') return 'confirmed'
  if (s === 'rejected') return 'rejected'
  return 'not_found'
}

function mapRawToTransaction(r: Record<string, unknown>): TransactionResult {
  const jenis = String(r.jenis || 'DB').toUpperCase()
  const mutasi = Number(r.mutasi) || 0
  const debit = Number(r.debit) || (jenis === 'DB' ? mutasi : 0)
  const kredit = Number(r.kredit) || (jenis === 'CR' ? mutasi : 0)
  const saldo = Number(r.saldo) || 0
  const conf = Number(r.conf) || 0
  const threshold = Number(r.threshold) || NLP_THRESHOLD
  const confidence_tinggi =
    typeof r.confidence_tinggi === 'boolean' ? r.confidence_tinggi : conf >= threshold

  return {
    id: String(r.id || crypto.randomUUID()),
    tanggal: String(r.tanggal || r.tgl || '-'),
    keterangan: String(r.keterangan || r.ket || ''),
    teks_bersih: r.teks_bersih ? String(r.teks_bersih) : undefined,
    kategori_nlp: r.kategori_nlp ? String(r.kategori_nlp) : undefined,
    jenis,
    debit,
    kredit,
    saldo,
    mutasi: mutasi || debit || kredit,
    kode_akun: String(r.kode_akun || r.akun || 'NOT_FOUND'),
    nama_akun: String(r.nama_akun || r.nama || '-'),
    kandidat_kode_akun: r.kandidat_kode_akun ? String(r.kandidat_kode_akun) : undefined,
    kandidat_nama_akun: r.kandidat_nama_akun ? String(r.kandidat_nama_akun) : undefined,
    status: mapStatus(String(r.status || '')),
    metode: String(r.metode || '-'),
    conf,
    confidence_tinggi,
    threshold,
    pool: r.pool ? String(r.pool) : undefined,
    nama_pihak: r.nama_pihak as string | undefined,
    invoice_no: r.invoice_no as string | undefined,
    invoice_id: typeof r.invoice_id === 'number' ? r.invoice_id : undefined,
    invoice_status: r.invoice_status as string | undefined,
    erp_posted: Boolean(r.erp_posted),
    erp_payment_id: r.erp_payment_id ? String(r.erp_payment_id) : null,
  }
}

function StatusBadge({ status }: { status: string }) {
  const config: Record<string, { label: string; icon: typeof CheckCircle2; bg: string; text: string; border: string }> = {
    auto_match: { label: 'Auto Match', icon: CheckCircle2, bg: 'bg-emerald-50', text: 'text-emerald-700', border: 'border-emerald-200' },
    suggestion: { label: 'Suggestion', icon: AlertTriangle, bg: 'bg-amber-50', text: 'text-amber-700', border: 'border-amber-200' },
    not_found: { label: 'Not Found', icon: XCircle, bg: 'bg-red-50', text: 'text-red-700', border: 'border-red-200' },
    confirmed: { label: 'Dikonfirmasi', icon: ThumbsUp, bg: 'bg-blue-50', text: 'text-blue-700', border: 'border-blue-200' },
    rejected: { label: 'Dikoreksi', icon: ThumbsDown, bg: 'bg-gray-50', text: 'text-gray-600', border: 'border-gray-200' },
  }
  const c = config[status] || config.not_found
  return (
    <span className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold rounded-full border whitespace-nowrap ${c.bg} ${c.text} ${c.border}`}>
      <c.icon size={13} />
      {c.label}
    </span>
  )
}

function ConfidenceBadge({ conf, threshold = NLP_THRESHOLD }: { conf: number; threshold?: number }) {
  const isHigh = conf >= threshold
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-mono font-semibold rounded-md border ${
        isHigh
          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
          : 'bg-amber-50 text-amber-700 border-amber-200'
      }`}
      title={isHigh ? `Confidence >= ${threshold} (Valid)` : `Confidence < ${threshold} (Ragu-ragu / Perlu Review)`}
    >
      {conf.toFixed(2)} {isHigh ? '≥ 0.72' : '< 0.72'}
    </span>
  )
}

type StepKey = 'upload' | 'processing' | 'preview_nlp' | 'result'

function StepIndicator({ currentStep }: { currentStep: StepKey }) {
  const steps = [
    { key: 'upload' as const, label: '1. Upload PDF', icon: Upload },
    { key: 'preview_nlp' as const, label: '2. Ekstraksi & NLP', icon: Brain },
    { key: 'result' as const, label: '3. Rekonsiliasi ERP', icon: Database },
  ]
  const currentIdx =
    currentStep === 'upload' ? 0 :
    currentStep === 'processing' || currentStep === 'preview_nlp' ? 1 :
    2

  return (
    <div className="flex items-center justify-center gap-2 py-1 shrink-0">
      {steps.map((s, i) => (
        <div key={s.key} className="flex items-center gap-2 shrink-0">
          <div className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium whitespace-nowrap transition-all duration-300 ${
            i === currentIdx
              ? 'bg-blue-600 text-white shadow-md shadow-blue-200'
              : i < currentIdx
                ? 'bg-blue-100 text-blue-700'
                : 'bg-gray-100 text-gray-400'
          }`}>
            <s.icon size={14} className="shrink-0" />
            <span className="hidden md:inline">{s.label}</span>
          </div>
          {i < steps.length - 1 && (
            <ArrowRight size={14} className={`shrink-0 ${i < currentIdx ? 'text-blue-400' : 'text-gray-300'}`} />
          )}
        </div>
      ))}
    </div>
  )
}

// ---- Modal Validasi Suggestion & Pencocokan Manual ERP (3 Pola: CoA/Charge, Rekanan+Invoice, Transfer Bank) ----
function ActionModal({
  isOpen,
  mode,
  transaction,
  coaList,
  bankAccounts,
  onClose,
  onSwitchToCorrect,
  onSubmit,
}: {
  isOpen: boolean
  mode: 'konfirmasi' | 'tolak'
  transaction: TransactionResult | null
  coaList: CoaItem[]
  bankAccounts: ErpBankAccount[]
  onClose: () => void
  onSwitchToCorrect?: () => void
  onSubmit: (payload: ActionSubmitPayload) => Promise<void> | void
}) {
  const [postingMode, setPostingMode] = useState<PostingMode>('charge')
  const [kodeAkunBaru, setKodeAkunBaru] = useState('')
  const [searchCoa, setSearchCoa] = useState('')
  const [catatan, setCatatan] = useState('')
  const [loading, setLoading] = useState(false)

  // State untuk Pola 2: Rekanan & Open Invoice
  const [partnerFilter, setPartnerFilter] = useState<'all' | 'customer' | 'vendor'>('all')
  const [searchPartner, setSearchPartner] = useState('')
  const [partners, setPartners] = useState<ErpPartner[]>([])
  const [loadingPartners, setLoadingPartners] = useState(false)
  const [erpModeInfo, setErpModeInfo] = useState<string>('')
  const [selectedPartner, setSelectedPartner] = useState<ErpPartner | null>(null)

  const [invoices, setInvoices] = useState<ErpInvoice[]>([])
  const [loadingInvoices, setLoadingInvoices] = useState(false)
  const [selectedInvoice, setSelectedInvoice] = useState<ErpInvoice | null>(null)
  const [useUnapplied, setUseUnapplied] = useState(false)

  // State untuk Pola 3: Transfer Bank
  const [fromBankId, setFromBankId] = useState<number>(1000002)
  const [toBankId, setToBankId] = useState<number>(1000003)

  useEffect(() => {
    if (isOpen && transaction) {
      const initialCode =
        transaction.kode_akun && transaction.kode_akun !== 'NOT_FOUND' && transaction.kode_akun !== 'UNKNOWN' && transaction.kode_akun !== 'PERLU_REVIEW'
          ? transaction.kode_akun
          : ''
      setKodeAkunBaru(mode === 'konfirmasi' ? initialCode : '')
      setSearchCoa('')
      setCatatan('')

      // Deteksi otomatis pola awal yang paling relevan saat mode konfirmasi
      const katNlp = (transaction.kategori_nlp || '').toUpperCase()
      let defaultMode: PostingMode = 'charge'
      if (mode === 'konfirmasi') {
        if (
          initialCode === '1.1.02.98' ||
          initialCode === '1.1.1.99' ||
          katNlp === 'INTERNAL_TRANSFER' ||
          katNlp === 'CASH_DEPOSIT'
        ) {
          defaultMode = 'bank_transfer'
        } else if (
          transaction.invoice_no ||
          initialCode.startsWith('1.1.04') ||
          initialCode.startsWith('1.1.05') ||
          initialCode.startsWith('2.1.01') ||
          katNlp === 'RECEIVABLE_CUSTOMER' ||
          katNlp === 'PAYABLE_VENDOR'
        ) {
          defaultMode = 'invoice'
        }
      }
      setPostingMode(defaultMode)

      // Reset state partner & invoice
      setPartnerFilter(transaction.jenis === 'CR' ? 'customer' : 'vendor')
      setSearchPartner(transaction.nama_pihak || '')
      setSelectedPartner(null)
      setInvoices([])
      setSelectedInvoice(null)
      setUseUnapplied(false)

      // Default rekening transfer
      const bca = bankAccounts.find(b => b.name.toUpperCase().includes('BCA'))?.id ?? bankAccounts[0]?.id ?? 1000002
      const mandiri = bankAccounts.find(b => b.name.toUpperCase().includes('MANDIRI'))?.id ?? bankAccounts[1]?.id ?? 1000003
      const kas = bankAccounts.find(b => b.name.toUpperCase().includes('KAS'))?.id ?? 1000001
      if (katNlp === 'CASH_DEPOSIT') {
        setFromBankId(kas)
        setToBankId(bca)
      } else {
        setFromBankId(bca)
        setToBankId(mandiri !== bca ? mandiri : kas)
      }
    }
  }, [isOpen, transaction, mode, bankAccounts])

  // Ambil daftar Business Partner saat tab 'invoice' aktif
  useEffect(() => {
    if (!isOpen || mode !== 'konfirmasi' || postingMode !== 'invoice') return
    let active = true
    setLoadingPartners(true)
    const params = new URLSearchParams()
    if (partnerFilter !== 'all') params.set('partner_type', partnerFilter)

    fetch(`${API_BASE}/erp/partners?${params.toString()}`)
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (!active || !data) return
        setPartners(Array.isArray(data.partners) ? data.partners : [])
        setErpModeInfo(data.erp_mode || '')
      })
      .catch(() => {
        if (active) setPartners([])
      })
      .finally(() => {
        if (active) setLoadingPartners(false)
      })

    return () => { active = false }
  }, [isOpen, mode, postingMode, partnerFilter])

  // Ambil Open Invoice dari ERP saat rekanan dipilih
  useEffect(() => {
    if (!isOpen || mode !== 'konfirmasi' || postingMode !== 'invoice' || !selectedPartner) {
      setInvoices([])
      return
    }
    let active = true
    setLoadingInvoices(true)
    setSelectedInvoice(null)
    setUseUnapplied(false)

    const params = new URLSearchParams()
    params.set('bp_name', selectedPartner.name)
    if (selectedPartner.id != null) params.set('bp_id', String(selectedPartner.id))

    fetch(`${API_BASE}/erp/invoices?${params.toString()}`)
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (!active || !data) return
        const list: ErpInvoice[] = Array.isArray(data.invoices) ? data.invoices : []
        setInvoices(list)
        // Auto-select jika ada invoice yang nominalnya persis cocok
        if (transaction) {
          const exact = list.find(inv => Math.abs(inv.open_amt - transaction.mutasi) < 1)
          if (exact) setSelectedInvoice(exact)
        }
      })
      .catch(() => {
        if (active) setInvoices([])
      })
      .finally(() => {
        if (active) setLoadingInvoices(false)
      })

    return () => { active = false }
  }, [isOpen, mode, postingMode, selectedPartner, transaction])

  if (!isOpen || !transaction) return null

  const isNotFound = transaction.status === 'not_found'
  const isKonfirmasi = mode === 'konfirmasi'
  const isCredit = transaction.jenis === 'CR'

  const filteredCoa = coaList.filter(item => {
    if (!searchCoa.trim()) return true
    const q = searchCoa.toLowerCase()
    return item.kode.toLowerCase().includes(q) || item.nama.toLowerCase().includes(q)
  })

  const filteredPartners = partners.filter(p => {
    if (!searchPartner.trim()) return true
    const q = searchPartner.toLowerCase()
    return p.name.toLowerCase().includes(q) || (p.code || '').toLowerCase().includes(q)
  })

  // Validasi tombol simpan sesuai mode aktif
  const requireAccountSelection = isNotFound || !isKonfirmasi
  let canSubmit = true
  if (!isKonfirmasi) {
    canSubmit = Boolean(kodeAkunBaru.trim())
  } else if (postingMode === 'charge') {
    canSubmit = !requireAccountSelection || Boolean(kodeAkunBaru.trim())
  } else if (postingMode === 'invoice') {
    if (!selectedPartner) {
      canSubmit = false
    } else if (selectedInvoice || useUnapplied || invoices.length === 0) {
      canSubmit = true
    } else {
      canSubmit = false
    }
  } else if (postingMode === 'bank_transfer') {
    canSubmit = Boolean(fromBankId && toBankId && fromBankId !== toBankId)
  }

  const handleSubmit = async () => {
    setLoading(true)
    const payload: ActionSubmitPayload = {
      catatan: catatan || undefined,
    }

    if (!isKonfirmasi || postingMode === 'charge') {
      payload.posting_mode = 'charge'
      payload.kode_akun_baru = kodeAkunBaru || undefined
    } else if (postingMode === 'invoice') {
      payload.posting_mode = 'invoice'
      payload.bp_id = selectedPartner?.id ?? undefined
      payload.bp_name = selectedPartner?.name
      if (selectedInvoice) {
        payload.invoice_id = selectedInvoice.invoice_id
        payload.invoice_no = selectedInvoice.invoice_no
        payload.kode_akun_baru = selectedInvoice.kode_akun
      } else {
        payload.kode_akun_baru = isCredit ? '1.1.05.01' : '2.1.01.01'
      }
    } else if (postingMode === 'bank_transfer') {
      payload.posting_mode = 'bank_transfer'
      payload.from_bank_id = fromBankId
      payload.to_bank_id = toBankId
      const isKasSource = bankAccounts.find(b => b.id === fromBankId)?.name.toUpperCase().includes('KAS')
      payload.kode_akun_baru = isKasSource ? '1.1.1.99' : '1.1.02.98'
    }

    await onSubmit(payload)
    setLoading(false)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4" onClick={onClose}>
      <motion.div
        initial={{ opacity: 0, scale: 0.95 }}
        animate={{ opacity: 1, scale: 1 }}
        exit={{ opacity: 0, scale: 0.95 }}
        className="bg-white rounded-2xl shadow-2xl w-full max-w-xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className={`px-6 py-4 flex items-center gap-3 ${
          isNotFound
            ? 'bg-indigo-50 border-b border-indigo-100'
            : isKonfirmasi
              ? 'bg-emerald-50 border-b border-emerald-100'
              : 'bg-amber-50 border-b border-amber-100'
        }`}>
          <div className={`w-10 h-10 rounded-xl flex items-center justify-center ${
            isNotFound
              ? 'bg-indigo-100 text-indigo-600'
              : isKonfirmasi
                ? 'bg-emerald-100 text-emerald-600'
                : 'bg-amber-100 text-amber-600'
          }`}>
            {isNotFound ? <Search size={20} /> : isKonfirmasi ? <Check size={20} /> : <Pencil size={20} />}
          </div>
          <div>
            <h3 className="font-semibold text-gray-900">
              {isNotFound
                ? 'Pencocokan Manual ke Sistem ERP (Not Found)'
                : isKonfirmasi
                  ? 'Validasi & Posting ke Sistem ERP'
                  : 'Koreksi Pemetaan Akun ERP'}
            </h3>
            <p className="text-xs text-gray-500 mt-0.5">
              {isNotFound
                ? 'Pilih pola pencocokan ERP: Akun CoA/Charge, Rekanan & Open Invoice, atau Transfer Antar Rekening'
                : isKonfirmasi
                  ? 'Setujui rekomendasi akun sistem dan lengkapi detail posting ke ERP iDempiere'
                  : 'Tolak rekomendasi sistem & pilih akun ERP yang benar untuk melatih ulang KB & NLP'}
            </p>
          </div>
        </div>

        {/* Body */}
        <div className="px-6 py-5 space-y-4 max-h-[75vh] overflow-y-auto">
          {/* Ringkasan Fakta Transaksi & Output NLP */}
          <div className="bg-slate-50 rounded-xl p-4 space-y-2 border border-slate-200/70">
            <div className="flex justify-between text-xs gap-4">
              <span className="text-gray-500 shrink-0">Keterangan Rekening Koran</span>
              <span className="font-mono font-medium text-gray-900 text-right">{transaction.keterangan}</span>
            </div>
            {transaction.teks_bersih && (
              <div className="flex justify-between text-xs gap-4">
                <span className="text-gray-500 shrink-0">Teks Bersih Kamus NLP</span>
                <span className="font-mono text-indigo-700 text-right">{transaction.teks_bersih}</span>
              </div>
            )}
            <div className="flex justify-between items-center text-xs">
              <span className="text-gray-500">Confidence Score NLP</span>
              <div className="flex items-center gap-2">
                {transaction.kategori_nlp && (
                  <span className="text-[11px] px-2 py-0.5 bg-purple-50 text-purple-700 rounded border border-purple-200 font-medium">
                    NLP: {transaction.kategori_nlp}
                  </span>
                )}
                <ConfidenceBadge conf={transaction.conf} threshold={transaction.threshold} />
              </div>
            </div>
            <div className="flex justify-between text-xs">
              <span className="text-gray-500">Nominal ({isCredit ? 'Kredit / Masuk' : 'Debit / Keluar'})</span>
              <span className={`font-mono font-semibold ${isCredit ? 'text-emerald-600' : 'text-red-600'}`}>
                Rp {formatCurrency(transaction.mutasi)}
              </span>
            </div>
            <div className="flex justify-between text-xs pt-1 border-t border-slate-200/70">
              <span className="text-gray-500">Hasil Forward Chaining KB</span>
              <span className="font-semibold text-gray-900 text-right">{transaction.nama_akun}</span>
            </div>
            {transaction.invoice_no && (
              <div className="flex justify-between text-xs pt-1 border-t border-slate-200/70">
                <span className="text-emerald-600 font-medium">Faktur ERP Terdeteksi</span>
                <span className="font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                  🧾 {transaction.invoice_no}
                </span>
              </div>
            )}
          </div>

          {/* Pemilih 3 Pola ERP (hanya untuk Not Found — pada Validasi, pola mengikuti rekomendasi sistem) */}
          {isKonfirmasi && isNotFound && (
            <div>
              <label className="block text-xs font-semibold text-gray-800 mb-2">
                Pola Pencocokan & Posting ERP
              </label>
              <div className="grid grid-cols-3 gap-2">
                {[
                  { id: 'charge' as const, label: 'Akun CoA / Charge', sub: 'Biaya & Pendapatan', icon: Receipt },
                  { id: 'invoice' as const, label: 'Rekanan & Invoice', sub: isCredit ? 'Customer / AR' : 'Vendor / AP', icon: Building2 },
                  { id: 'bank_transfer' as const, label: 'Transfer Bank', sub: 'Antar Rekening / Kas', icon: ArrowLeftRight },
                ].map((tab) => {
                  const active = postingMode === tab.id
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setPostingMode(tab.id)}
                      className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
                        active
                          ? 'bg-blue-50 border-blue-500 ring-1 ring-blue-500/30 text-blue-800'
                          : 'bg-white border-gray-200 text-gray-600 hover:bg-gray-50'
                      }`}
                    >
                      <div className="flex items-center gap-1.5 font-semibold text-xs">
                        <tab.icon size={14} className={active ? 'text-blue-600' : 'text-gray-400'} />
                        <span className="truncate">{tab.label}</span>
                      </div>
                      <p className="text-[10px] text-gray-400 mt-0.5 truncate">{tab.sub}</p>
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          {/* Mode Validasi (Auto Match / Suggestion) pada pola Charge: tampilkan rekomendasi read-only agar murni sinyal konfirmasi positif */}
          {isKonfirmasi && !isNotFound && postingMode === 'charge' && (
            <div className="bg-emerald-50/60 border border-emerald-200/80 rounded-xl p-4 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-emerald-900 flex items-center gap-1.5">
                  <CheckCircle2 size={15} className="text-emerald-600" />
                  Rekomendasi Akun ERP yang Disetujui
                </span>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-700">
                  Pola: Akun CoA / Charge
                </span>
              </div>
              <div className="bg-white rounded-lg border border-emerald-200/70 px-3 py-2.5 flex items-center justify-between gap-3">
                <div>
                  <div className="font-mono text-xs font-bold text-gray-900">{transaction.kode_akun}</div>
                  <div className="text-xs text-gray-600">{transaction.nama_akun}</div>
                </div>
                <Check size={16} className="text-emerald-600 shrink-0" />
              </div>
              {onSwitchToCorrect && (
                <div className="flex items-center justify-between pt-1 text-[11px] text-gray-500">
                  <span>Rekomendasi akun dari sistem ternyata keliru?</span>
                  <button
                    type="button"
                    onClick={onSwitchToCorrect}
                    className="font-semibold text-amber-700 hover:text-amber-800 hover:underline inline-flex items-center gap-1 cursor-pointer"
                  >
                    <Pencil size={11} />
                    Pindah ke Koreksi Akun
                  </button>
                </div>
              )}
            </div>
          )}

          {/* POLA 1: Picker Akun CoA / Charge (khusus Not Found atau mode Tolak/Koreksi) */}
          {(!isKonfirmasi || (isNotFound && postingMode === 'charge')) && (
            <div>
              <label className="block text-xs font-semibold text-gray-800 mb-1.5">
                {!isKonfirmasi
                  ? 'Pilih Akun CoA ERP Pengganti yang Benar (Wajib)'
                  : 'Pilih / Cari Akun CoA dari Sistem ERP Perusahaan (Wajib)'}
              </label>

              <div className="relative mb-2">
                <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
                <input
                  type="text"
                  value={searchCoa}
                  onChange={(e) => setSearchCoa(e.target.value)}
                  placeholder="Cari kode atau nama akun di ERP (misal: Listrik, Gaji, Sewa, 7.1...)"
                  className="w-full pl-9 pr-3 py-2 text-xs border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-400"
                />
              </div>

              <div className="border border-gray-200 rounded-xl max-h-40 overflow-y-auto divide-y divide-gray-100 bg-white">
                {filteredCoa.length > 0 ? (
                  filteredCoa.map((item) => {
                    const selected = kodeAkunBaru === item.kode
                    return (
                      <button
                        key={item.kode}
                        type="button"
                        onClick={() => setKodeAkunBaru(item.kode)}
                        className={`w-full px-3 py-2 text-left text-xs flex items-center justify-between transition-colors ${
                          selected
                            ? 'bg-blue-50 text-blue-800 font-semibold'
                            : 'hover:bg-gray-50 text-gray-700'
                        }`}
                      >
                        <div>
                          <span className="font-mono font-semibold text-blue-700 mr-2">{item.kode}</span>
                          <span>{item.nama}</span>
                        </div>
                        {selected && <Check size={14} className="text-blue-600 shrink-0" />}
                      </button>
                    )
                  })
                ) : (
                  <div className="p-3 text-center text-xs text-gray-400">
                    Tidak ada akun ERP yang cocok dengan kata kunci "{searchCoa}"
                  </div>
                )}
              </div>

              <div className="mt-2 flex items-center gap-2">
                <span className="text-xs text-gray-500 shrink-0">Kode Akun ERP:</span>
                <input
                  type="text"
                  value={kodeAkunBaru}
                  onChange={(e) => setKodeAkunBaru(e.target.value)}
                  placeholder="Pilih dari daftar di atas atau ketik kode akun (cth: 7.1.05.01)"
                  className="flex-1 px-3 py-1.5 text-xs font-mono border border-gray-200 rounded-lg focus:outline-none focus:border-blue-400"
                />
              </div>
            </div>
          )}

          {/* POLA 2: Business Partner (Vendor/Customer) & Open Invoice */}
          {isKonfirmasi && postingMode === 'invoice' && (
            <div className="space-y-3">
              {/* Step 2a: Pilih Business Partner */}
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="text-xs font-semibold text-gray-800">
                    1. Pilih Rekanan / Business Partner ERP (Wajib)
                  </label>
                  <div className="flex items-center gap-1">
                    {(['all', 'customer', 'vendor'] as const).map((ft) => (
                      <button
                        key={ft}
                        type="button"
                        onClick={() => setPartnerFilter(ft)}
                        className={`px-2 py-0.5 text-[10px] font-semibold rounded-md border transition-colors ${
                          partnerFilter === ft
                            ? 'bg-indigo-600 text-white border-indigo-600'
                            : 'bg-white text-gray-500 border-gray-200 hover:bg-gray-50'
                        }`}
                      >
                        {ft === 'all' ? 'Semua' : ft === 'customer' ? 'Customer' : 'Vendor'}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="relative mb-2">
                  <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
                  <input
                    type="text"
                    value={searchPartner}
                    onChange={(e) => setSearchPartner(e.target.value)}
                    placeholder="Cari nama Vendor / Customer di ERP..."
                    className="w-full pl-9 pr-3 py-2 text-xs border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-400"
                  />
                </div>

                <div className="border border-gray-200 rounded-xl max-h-36 overflow-y-auto divide-y divide-gray-100 bg-white">
                  {loadingPartners ? (
                    <div className="p-4 flex items-center justify-center gap-2 text-xs text-gray-400">
                      <Loader2 size={14} className="animate-spin" />
                      Memuat daftar Business Partner dari ERP...
                    </div>
                  ) : filteredPartners.length > 0 ? (
                    filteredPartners.map((p, idx) => {
                      const isSel = selectedPartner?.name === p.name && selectedPartner?.id === p.id
                      return (
                        <button
                          key={`${p.id ?? p.name}-${idx}`}
                          type="button"
                          onClick={() => setSelectedPartner(p)}
                          className={`w-full px-3 py-2 text-left text-xs flex items-center justify-between gap-2 transition-colors ${
                            isSel ? 'bg-indigo-50 text-indigo-800 font-semibold' : 'hover:bg-gray-50 text-gray-700'
                          }`}
                        >
                          <div className="truncate">
                            <span>{p.name}</span>
                            {p.code && <span className="ml-1.5 text-[10px] font-mono text-gray-400">({p.code})</span>}
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            {p.is_customer && (
                              <span className="px-1.5 py-0.5 text-[10px] rounded bg-emerald-50 text-emerald-700 border border-emerald-200">
                                Customer
                              </span>
                            )}
                            {p.is_vendor && (
                              <span className="px-1.5 py-0.5 text-[10px] rounded bg-amber-50 text-amber-700 border border-amber-200">
                                Vendor
                              </span>
                            )}
                            {isSel && <Check size={14} className="text-indigo-600" />}
                          </div>
                        </button>
                      )
                    })
                  ) : (
                    <div className="p-3 text-center text-xs text-gray-400">
                      Rekanan tidak ditemukan untuk kata kunci "{searchPartner}"
                    </div>
                  )}
                </div>
              </div>

              {/* Step 2b: Pilih Open Invoice milik rekanan */}
              {selectedPartner && (
                <div>
                  <div className="flex items-center justify-between mb-1.5">
                    <label className="text-xs font-semibold text-gray-800">
                      2. Pilih Open Invoice ({selectedPartner.name})
                    </label>
                    {erpModeInfo && (
                      <span className={`text-[10px] px-2 py-0.5 rounded-full font-semibold ${
                        erpModeInfo === 'LIVE'
                          ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                          : 'bg-gray-100 text-gray-500'
                      }`}>
                        ERP: {erpModeInfo}
                      </span>
                    )}
                  </div>

                  <div className="border border-gray-200 rounded-xl max-h-40 overflow-y-auto divide-y divide-gray-100 bg-white">
                    {loadingInvoices ? (
                      <div className="p-4 flex items-center justify-center gap-2 text-xs text-gray-400">
                        <Loader2 size={14} className="animate-spin" />
                        Mencari Open Invoice di ERP...
                      </div>
                    ) : (
                      <>
                        {invoices.map((inv) => {
                          const isSel = selectedInvoice?.invoice_id === inv.invoice_id && !useUnapplied
                          const exactNominal = Math.abs(inv.open_amt - transaction.mutasi) < 1
                          return (
                            <button
                              key={inv.invoice_id}
                              type="button"
                              onClick={() => { setSelectedInvoice(inv); setUseUnapplied(false) }}
                              className={`w-full px-3 py-2.5 text-left text-xs flex items-center justify-between gap-2 transition-colors ${
                                isSel ? 'bg-emerald-50 text-emerald-900 font-semibold' : 'hover:bg-gray-50 text-gray-700'
                              }`}
                            >
                              <div>
                                <div className="flex items-center gap-1.5">
                                  <span className="font-mono font-semibold">{inv.invoice_no}</span>
                                  <span className={`px-1.5 py-0.2 rounded text-[10px] font-bold ${
                                    inv.type === 'AR' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'
                                  }`}>
                                    {inv.type}
                                  </span>
                                  {exactNominal && (
                                    <span className="px-1.5 py-0.2 rounded text-[10px] font-semibold bg-blue-100 text-blue-700">
                                      Nominal Cocok!
                                    </span>
                                  )}
                                </div>
                                <div className="text-[10px] text-gray-400 mt-0.5">
                                  {inv.date_invoiced ? `Tgl: ${inv.date_invoiced}` : ''}
                                  {inv.due_date ? ` • Jatuh Tempo: ${inv.due_date}` : ''}
                                </div>
                              </div>
                              <div className="text-right shrink-0 flex items-center gap-2">
                                <span className="font-mono font-semibold text-gray-900">
                                  Rp {formatCurrency(inv.open_amt)}
                                </span>
                                {isSel && <Check size={14} className="text-emerald-600" />}
                              </div>
                            </button>
                          )
                        })}

                        {isCredit && (
                          <button
                            type="button"
                            onClick={() => { setSelectedInvoice(null); setUseUnapplied(true) }}
                            className={`w-full px-3 py-2 text-left text-xs flex items-center justify-between transition-colors ${
                              useUnapplied ? 'bg-indigo-50 text-indigo-800 font-semibold' : 'hover:bg-gray-50 text-gray-600'
                            }`}
                          >
                            <div>
                              <span>Tanpa Invoice (Customer Unapplied Receipt)</span>
                              <span className="block text-[10px] text-gray-400">
                                Akun CoA 1.1.05.01 — dialokasikan ke invoice belakangan di ERP
                              </span>
                            </div>
                            {useUnapplied && <Check size={14} className="text-indigo-600 shrink-0" />}
                          </button>
                        )}

                        {invoices.length === 0 && (
                          <div className="p-3 text-center text-xs text-gray-500 bg-slate-50/70">
                            Tidak ada Open Invoice ditemukan untuk <strong>{selectedPartner.name}</strong>
                            {erpModeInfo !== 'LIVE' ? ' (ERP offline).' : '.'}{' '}
                            Anda tetap dapat menyimpan pencocokan rekanan ini ke akun{' '}
                            <span className="font-mono font-semibold">{isCredit ? '1.1.05.01' : '2.1.01.01'}</span>.
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* POLA 3: Transfer Antar Rekening / Bank Transfer */}
          {isKonfirmasi && postingMode === 'bank_transfer' && (
            <div className="space-y-3 bg-blue-50/40 border border-blue-100 rounded-xl p-4">
              <div className="flex items-center gap-2 text-xs font-semibold text-blue-900">
                <Landmark size={15} className="text-blue-600" />
                <span>Detail Transfer Antar Rekening / Setor Tunai</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-gray-700 mb-1">Rekening Asal</label>
                  <select
                    value={fromBankId}
                    onChange={(e) => setFromBankId(Number(e.target.value))}
                    className="w-full px-3 py-2 text-xs bg-white border border-gray-200 rounded-lg focus:outline-none focus:border-blue-400"
                  >
                    {bankAccounts.map((b) => (
                      <option key={b.id} value={b.id}>{b.label}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-gray-700 mb-1">Rekening Tujuan</label>
                  <select
                    value={toBankId}
                    onChange={(e) => setToBankId(Number(e.target.value))}
                    className="w-full px-3 py-2 text-xs bg-white border border-gray-200 rounded-lg focus:outline-none focus:border-blue-400"
                  >
                    {bankAccounts.map((b) => (
                      <option key={b.id} value={b.id}>{b.label}</option>
                    ))}
                  </select>
                </div>
              </div>

              {fromBankId === toBankId && (
                <p className="text-[11px] text-red-600 font-medium">
                  Rekening asal dan rekening tujuan tidak boleh sama.
                </p>
              )}

              <p className="text-[11px] text-gray-500">
                Akan dipetakan ke akun <span className="font-mono font-semibold text-gray-700">1.1.02.98 - Cross Account Bank</span> dan dipost via proses Bank Transfer di ERP iDempiere.
              </p>
            </div>
          )}

          {/* Link cepat pindah ke Koreksi jika mode Validasi pada pola Invoice / Transfer Bank */}
          {isKonfirmasi && !isNotFound && postingMode !== 'charge' && onSwitchToCorrect && (
            <div className="flex items-center justify-between px-3 py-2 bg-amber-50/60 border border-amber-200/70 rounded-xl text-[11px] text-amber-900">
              <span>Rekomendasi pola / akun sistem keliru?</span>
              <button
                type="button"
                onClick={onSwitchToCorrect}
                className="font-semibold text-amber-700 hover:text-amber-800 hover:underline inline-flex items-center gap-1 cursor-pointer"
              >
                <Pencil size={11} />
                Pindah ke Koreksi Akun
              </button>
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-gray-700 mb-1.5">Catatan Audit / Referensi Rekening Koran (opsional)</label>
            <textarea
              value={catatan}
              onChange={(e) => setCatatan(e.target.value)}
              placeholder="Catatan verifikasi manual..."
              rows={2}
              className="w-full px-3 py-2 text-xs border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-400 transition-all resize-none"
            />
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-4 bg-gray-50 border-t border-gray-100 flex items-center justify-end gap-3">
          <button
            onClick={onClose}
            className="px-4 py-2 text-xs font-medium text-gray-600 hover:text-gray-900 hover:bg-gray-200/60 rounded-lg transition-all"
          >
            Batal
          </button>
          <button
            onClick={handleSubmit}
            disabled={loading || !canSubmit}
            className={`px-5 py-2 text-xs font-semibold text-white rounded-lg transition-all flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed ${
              isNotFound
                ? 'bg-indigo-600 hover:bg-indigo-700'
                : isKonfirmasi
                  ? 'bg-emerald-600 hover:bg-emerald-700'
                  : 'bg-amber-600 hover:bg-amber-700'
            }`}
          >
            {loading && <Loader2 size={14} className="animate-spin" />}
            {!isKonfirmasi
              ? 'Simpan Koreksi'
              : postingMode === 'invoice'
                ? 'Simpan & Lunasi di ERP'
                : postingMode === 'bank_transfer'
                  ? 'Simpan & Post Transfer Bank'
                  : isNotFound
                    ? 'Simpan Pencocokan ke ERP'
                    : 'Validasi & Konfirmasi'}
          </button>
        </div>
      </motion.div>
    </div>
  )
}


// ---- Modal Konfirmasi Revisi (Void ERP & Buka Kembali Status) ----
function ReviseModal({
  transaction,
  onClose,
  onConfirmRevise,
}: {
  transaction: TransactionResult | null
  onClose: () => void
  onConfirmRevise: (catatan?: string) => Promise<void> | void
}) {
  const [catatan, setCatatan] = useState('')
  const [loading, setLoading] = useState(false)

  if (!transaction) return null

  const handleSubmit = async () => {
    setLoading(true)
    await onConfirmRevise(catatan.trim() || undefined)
    setLoading(false)
    setCatatan('')
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4" onClick={onClose}>
      <motion.div
        initial={{ opacity: 0, scale: 0.95 }}
        animate={{ opacity: 1, scale: 1 }}
        exit={{ opacity: 0, scale: 0.95 }}
        className="bg-white rounded-2xl shadow-2xl w-full max-w-md overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-6 py-4 bg-rose-50 border-b border-rose-100 flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-rose-100 text-rose-600 flex items-center justify-center shrink-0">
            <RotateCcw size={20} />
          </div>
          <div>
            <h3 className="font-semibold text-gray-900">Revisi Transaksi</h3>
            <p className="text-xs text-gray-500 mt-0.5">
              Batalkan status final transaksi agar dapat dipilih & diposting ulang
            </p>
          </div>
        </div>

        <div className="px-6 py-5 space-y-4">
          <div className="bg-slate-50 rounded-xl p-3.5 space-y-1.5 border border-slate-200/70 text-xs">
            <div className="flex justify-between gap-3">
              <span className="text-gray-500 shrink-0">Keterangan</span>
              <span className="font-mono font-medium text-gray-900 text-right">{transaction.keterangan}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-gray-500 shrink-0">Akun Saat Ini</span>
              <span className="font-mono font-semibold text-gray-800 text-right">{transaction.kode_akun}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-gray-500 shrink-0">Nominal</span>
              <span className="font-mono font-semibold text-gray-900">Rp {formatCurrency(transaction.mutasi)}</span>
            </div>
          </div>

          {transaction.erp_payment_id && (
            <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2">
              <AlertTriangle size={16} className="text-amber-600 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">Void Otomatis di ERP iDempiere</p>
                <p className="text-[11px] text-amber-800 mt-0.5">
                  Payment <span className="font-mono font-semibold">ERP #{transaction.erp_payment_id}</span> akan dibatalkan (<em>Void</em>) secara resmi di ERP agar tidak terjadi duplikasi jurnal saat diposting ulang.
                </p>
              </div>
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-gray-700 mb-1.5">Alasan Revisi (opsional, dicatat ke audit log)</label>
            <textarea
              value={catatan}
              onChange={(e) => setCatatan(e.target.value)}
              placeholder="Misal: Salah pilih akun biaya / perlu ganti nomor invoice..."
              rows={2}
              className="w-full px-3 py-2 text-xs border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-rose-500/20 focus:border-rose-400 resize-none"
            />
          </div>
        </div>

        <div className="px-6 py-4 bg-gray-50 border-t border-gray-100 flex items-center justify-end gap-3">
          <button
            onClick={onClose}
            className="px-4 py-2 text-xs font-medium text-gray-600 hover:text-gray-900 hover:bg-gray-200/60 rounded-lg transition-all cursor-pointer"
          >
            Batal
          </button>
          <button
            onClick={handleSubmit}
            disabled={loading}
            className="px-5 py-2 text-xs font-semibold text-white bg-rose-600 hover:bg-rose-700 rounded-lg transition-all flex items-center gap-2 disabled:opacity-50 cursor-pointer"
          >
            {loading && <Loader2 size={14} className="animate-spin" />}
            <span>{transaction.erp_payment_id ? 'Void ERP & Buka Revisi' : 'Buka Kembali untuk Revisi'}</span>
          </button>
        </div>
      </motion.div>
    </div>
  )
}


// ---- Page 1: Upload PDF ----

function UploadPage({
  onProcess,
  onDemo,
  errorMsg,
}: {
  onProcess: (file: File) => void
  onDemo: () => void
  errorMsg: string | null
}) {
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [fileName, setFileName] = useState('')
  const [dragActive, setDragActive] = useState(false)

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      setSelectedFile(file)
      setFileName(file.name)
    }
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragActive(false)
    const file = e.dataTransfer.files?.[0]
    if (file && file.type === 'application/pdf') {
      setSelectedFile(file)
      setFileName(file.name)
    }
  }

  return (
    <motion.div
      key="upload"
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -20 }}
      transition={{ duration: 0.3 }}
      className="max-w-2xl mx-auto"
    >
      <div className="text-center mb-8">
        <h2 className="text-2xl font-bold text-gray-900 mb-2">Upload PDF Rekening Koran</h2>
        <p className="text-gray-500 text-sm">
          Unggah rekening koran PDF untuk mengekstrak mutasi, mengklasifikasikan kategori akun, dan mencocokkannya ke sistem ERP
        </p>
      </div>

      {errorMsg && (
        <motion.div
          initial={{ opacity: 0, y: -10 }}
          animate={{ opacity: 1, y: 0 }}
          className="mb-6 p-4 rounded-xl bg-amber-50 border border-amber-200 flex items-start gap-3 shadow-sm"
        >
          <AlertCircle size={20} className="text-amber-600 shrink-0 mt-0.5" />
          <div className="text-sm text-amber-800">
            <p className="font-semibold">Perhatian</p>
            <p className="mt-0.5">{errorMsg}</p>
          </div>
        </motion.div>
      )}

      <div className="bg-white rounded-2xl border border-gray-200/80 shadow-xl shadow-gray-100/50 p-8">
        <label
          className={`flex flex-col items-center justify-center w-full h-56 border-2 border-dashed rounded-xl cursor-pointer transition-all duration-300 ${
            dragActive
              ? 'border-blue-500 bg-blue-50 scale-[1.02]'
              : fileName
                ? 'border-emerald-300 bg-emerald-50/50'
                : 'border-gray-200 hover:border-blue-400 hover:bg-blue-50/30'
          }`}
          onDragOver={(e) => { e.preventDefault(); setDragActive(true) }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
        >
          <div className="flex flex-col items-center">
            {fileName ? (
              <motion.div
                initial={{ scale: 0.8 }}
                animate={{ scale: 1 }}
                className="flex flex-col items-center"
              >
                <div className="w-14 h-14 bg-emerald-100 rounded-2xl flex items-center justify-center mb-3 shadow-sm">
                  <FileText size={28} className="text-emerald-600" />
                </div>
                <p className="text-sm font-semibold text-emerald-700">{fileName}</p>
                <p className="text-xs text-emerald-500 mt-1">File siap diproses</p>
              </motion.div>
            ) : (
              <>
                <div className="w-14 h-14 bg-gray-100 rounded-2xl flex items-center justify-center mb-3">
                  <Upload size={28} className="text-gray-400" />
                </div>
                <p className="text-sm font-medium text-gray-700">
                  Drag & drop file PDF rekening koran di sini
                </p>
                <p className="text-xs text-gray-400 mt-1">atau klik untuk memilih file PDF</p>
              </>
            )}
          </div>
          <input type="file" accept=".pdf" className="hidden" onChange={handleFileChange} />
        </label>

        <div className="mt-6 space-y-3">
          <motion.button
            onClick={() => selectedFile && onProcess(selectedFile)}
            disabled={!selectedFile}
            whileHover={selectedFile ? { scale: 1.01 } : {}}
            whileTap={selectedFile ? { scale: 0.99 } : {}}
            className="w-full py-3.5 bg-gradient-to-r from-blue-600 to-indigo-600 text-white text-sm font-semibold rounded-xl hover:shadow-lg hover:shadow-blue-200/50 disabled:from-gray-200 disabled:to-gray-300 disabled:text-gray-400 disabled:shadow-none disabled:cursor-not-allowed transition-all duration-300 flex items-center justify-center gap-2"
          >
            <FileText size={18} />
            Ekstrak & Analisis Rekening Koran
          </motion.button>

          <div className="relative flex items-center gap-3">
            <div className="flex-1 h-px bg-gray-200" />
            <span className="text-xs text-gray-400 font-medium">atau</span>
            <div className="flex-1 h-px bg-gray-200" />
          </div>

          <motion.button
            onClick={onDemo}
            whileHover={{ scale: 1.01 }}
            whileTap={{ scale: 0.99 }}
            className="w-full py-3 bg-white border-2 border-dashed border-indigo-300 text-indigo-600 text-sm font-semibold rounded-xl hover:bg-indigo-50 hover:border-indigo-400 transition-all duration-300 flex items-center justify-center gap-2"
          >
            <Play size={16} />
            Coba Simulasi Data Rekening Koran (Demo Lengkap)
          </motion.button>
        </div>
      </div>

      {/* Pipeline Info */}
      <div className="mt-8 grid grid-cols-1 sm:grid-cols-3 gap-4">
        {[
          { num: 1, icon: FileText, title: '1. Ekstraksi Tabel', desc: 'Membaca mutasi dari PDF rekening koran (Tanggal, Keterangan, Debit, Kredit, Saldo)', color: 'blue' },
          { num: 2, icon: Brain, title: '2. Klasifikasi NLP', desc: 'Normalisasi keterangan mutasi & prediksi kategori akun dengan ambang batas 0,72', color: 'purple' },
          { num: 3, icon: Database, title: '3. Rekonsiliasi ERP', desc: 'Pencocokan otomatis ke akun, rekanan, dan faktur ERP (Auto Match, Suggestion, Not Found)', color: 'emerald' },
        ].map((item, i) => (
          <motion.div
            key={item.num}
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.1 * i, duration: 0.4 }}
            className="group bg-white rounded-xl border border-gray-200/80 p-5 hover:shadow-lg hover:shadow-gray-100/80 hover:-translate-y-0.5 transition-all duration-300"
          >
            <div className={`w-10 h-10 rounded-xl flex items-center justify-center mb-3 ${
              item.color === 'blue' ? 'bg-blue-100 text-blue-600' :
              item.color === 'purple' ? 'bg-purple-100 text-purple-600' :
              'bg-emerald-100 text-emerald-600'
            }`}>
              <item.icon size={20} />
            </div>
            <p className="text-sm font-semibold text-gray-900">{item.title}</p>
            <p className="text-xs text-gray-500 mt-1">{item.desc}</p>
          </motion.div>
        ))}
      </div>
    </motion.div>
  )
}

function ProcessingPage({ fileName, stageText }: { fileName: string; stageText?: string }) {
  return (
    <motion.div
      key="processing"
      initial={{ opacity: 0, scale: 0.95 }}
      animate={{ opacity: 1, scale: 1 }}
      exit={{ opacity: 0, scale: 0.95 }}
      transition={{ duration: 0.3 }}
      className="max-w-md mx-auto text-center py-24"
    >
      <div className="relative w-20 h-20 mx-auto mb-8">
        <motion.div
          className="absolute inset-0 rounded-full border-4 border-blue-100"
          animate={{ scale: [1, 1.2, 1] }}
          transition={{ duration: 2, repeat: Infinity }}
        />
        <div className="absolute inset-0 rounded-full border-4 border-transparent border-t-blue-600 animate-spin" />
        <div className="absolute inset-3 bg-gradient-to-br from-blue-600 to-indigo-600 rounded-full flex items-center justify-center shadow-md">
          <Zap size={24} className="text-white" />
        </div>
      </div>
      <h2 className="text-xl font-bold text-gray-900 mb-2">{stageText || 'Memproses Dokumen Rekening Koran'}</h2>
      <p className="text-sm text-gray-500 mb-6 font-medium">{fileName}</p>
      <div className="flex items-center justify-center gap-6 text-xs text-gray-400">
        <span className="flex items-center gap-1 font-medium"><FileText size={14} /> Ekstraksi Tabel</span>
        <ArrowRight size={12} />
        <span className="flex items-center gap-1 font-medium"><Brain size={14} /> Skor NLP (0,72)</span>
        <ArrowRight size={12} />
        <span className="flex items-center gap-1 font-medium"><Database size={14} /> Forward Chaining KB</span>
      </div>
    </motion.div>
  )
}

// ---- Page 2: Preview Hasil Ekstraksi Tabel & Confidence Score NLP + Tombol "Lanjutkan" ----

function NlpPreviewPage({
  results,
  fileName,
  onUpdateKeterangan,
  onContinueToErp,
  isReprocessing,
}: {
  results: TransactionResult[]
  fileName: string
  onUpdateKeterangan: (id: string, newKet: string) => void
  onContinueToErp: () => void
  isReprocessing: boolean
}) {
  const navigate = useNavigate()
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editValue, setEditValue] = useState('')

  useEffect(() => {
    if (results.length === 0) {
      navigate('/', { replace: true })
    }
  }, [results, navigate])

  const highConfCount = results.filter(r => r.conf >= NLP_THRESHOLD).length
  const lowConfCount = results.length - highConfCount

  const startEdit = (row: TransactionResult) => {
    setEditingId(row.id)
    setEditValue(row.keterangan)
  }

  const saveEdit = (id: string) => {
    if (editValue.trim()) {
      onUpdateKeterangan(id, editValue.trim())
    }
    setEditingId(null)
  }

  return (
    <motion.div
      key="preview_nlp"
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -20 }}
      transition={{ duration: 0.3 }}
    >
      {/* Notification Banner + Tombol Lanjutkan */}
      <div className="mb-6 bg-gradient-to-r from-blue-600 to-indigo-700 rounded-2xl p-6 text-white shadow-xl shadow-blue-200/50 flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/15 text-xs font-semibold backdrop-blur-sm">
            <Brain size={14} />
            Ekstraksi & Klasifikasi Selesai
          </div>
          <h2 className="text-xl font-bold pt-1">
            {results.length} Baris Transaksi Berhasil Diekstrak dari {fileName}
          </h2>
          <div className="text-xs text-blue-100 space-y-0.5 leading-relaxed">
            <p>
              Terdapat <strong>{highConfCount} transaksi</strong> dengan tingkat keyakinan tinggi dan{' '}
              <strong>{lowConfCount} transaksi</strong> yang memerlukan peninjauan lanjutan.
            </p>
            <p>
              Periksa keterangan transaksi di bawah jika perlu diperbaiki, lalu klik{' '}
              <strong>Lanjutkan</strong> untuk mencocokkan ke sistem ERP.
            </p>
          </div>
        </div>

        <button
          onClick={onContinueToErp}
          disabled={isReprocessing}
          className="shrink-0 px-6 py-3.5 bg-white text-blue-700 hover:bg-blue-50 font-bold text-sm rounded-xl shadow-lg transition-all flex items-center gap-2 cursor-pointer disabled:opacity-60"
        >
          {isReprocessing ? (
            <>
              <Loader2 size={18} className="animate-spin" />
              Menjalankan Forward Chaining...
            </>
          ) : (
            <>
              <span>Lanjutkan ke Pencocokan ERP</span>
              <ArrowRight size={18} />
            </>
          )}
        </button>
      </div>

      {/* Ringkasan Threshold NLP 0.72 */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
        <div className="bg-white rounded-xl border border-gray-200/80 p-4 flex items-center justify-between">
          <div>
            <p className="text-xs text-gray-500 font-medium">Total Baris Tabel Standar</p>
            <p className="text-2xl font-bold text-gray-900 mt-0.5">{results.length}</p>
            <p className="text-[11px] text-gray-400 mt-0.5">Tanggal, Keterangan, Debit, Kredit, Saldo</p>
          </div>
          <div className="w-10 h-10 rounded-xl bg-blue-50 text-blue-600 flex items-center justify-center">
            <FileText size={20} />
          </div>
        </div>

        <div className="bg-white rounded-xl border border-emerald-200/80 p-4 flex items-center justify-between">
          <div>
            <p className="text-xs text-emerald-700 font-semibold">Confidence NLP ≥ 0,72 (Valid)</p>
            <p className="text-2xl font-bold text-emerald-700 mt-0.5">{highConfCount}</p>
            <p className="text-[11px] text-gray-500 mt-0.5">Siap dicocokkan otomatis ke ERP (Auto Match / Not Found)</p>
          </div>
          <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center">
            <CheckCircle2 size={20} />
          </div>
        </div>

        <div className="bg-white rounded-xl border border-amber-200/80 p-4 flex items-center justify-between">
          <div>
            <p className="text-xs text-amber-700 font-semibold">Confidence NLP &lt; 0,72 (Ragu-ragu)</p>
            <p className="text-2xl font-bold text-amber-700 mt-0.5">{lowConfCount}</p>
            <p className="text-[11px] text-gray-500 mt-0.5">Akan ditelusuri dengan Forward Chaining KB (Suggestion / Not Found)</p>
          </div>
          <div className="w-10 h-10 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center">
            <AlertTriangle size={20} />
          </div>
        </div>
      </div>

      {/* Tabel 5 Kolom Standar + Skor NLP */}
      <div className="bg-white rounded-2xl border border-gray-200/80 shadow-xl shadow-gray-100/50 overflow-hidden">
        <div className="px-6 py-4 border-b border-gray-100 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-gray-900">
              Hasil Ekstraksi Transaksi & Klasifikasi NLP
            </h3>
            <p className="text-xs text-gray-400">
              Anda dapat meninjau atau memperbaiki keterangan transaksi sebelum melanjutkan ke tahap pencocokan ERP
            </p>
          </div>
          <span className="text-xs font-medium text-indigo-600 bg-indigo-50 px-3 py-1 rounded-full">
            Ambang Batas (Threshold): 0,72
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-gray-50/80">
                <th className="px-4 py-3 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">Tanggal</th>
                <th className="px-4 py-3 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">Keterangan</th>
                <th className="px-4 py-3 text-right text-xs font-semibold text-gray-500 uppercase tracking-wider">Debit</th>
                <th className="px-4 py-3 text-right text-xs font-semibold text-gray-500 uppercase tracking-wider">Kredit</th>
                <th className="px-4 py-3 text-right text-xs font-semibold text-gray-500 uppercase tracking-wider">Saldo</th>
                <th className="px-4 py-3 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">Prediksi Kategori NLP</th>
                <th className="px-4 py-3 text-center text-xs font-semibold text-gray-500 uppercase tracking-wider">Confidence NLP</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {results.map((row) => (
                <tr key={row.id} className={row.conf < NLP_THRESHOLD ? 'bg-amber-50/20 hover:bg-amber-50/40' : 'hover:bg-blue-50/20'}>
                  <td className="px-4 py-3 text-xs text-gray-600 whitespace-nowrap font-mono">{row.tanggal}</td>
                  <td className="px-4 py-3 max-w-[340px]">
                    {editingId === row.id ? (
                      <div className="flex items-center gap-1.5">
                        <input
                          type="text"
                          value={editValue}
                          onChange={(e) => setEditValue(e.target.value)}
                          className="w-full px-2.5 py-1 text-xs font-mono border border-blue-400 rounded-lg focus:outline-none"
                          autoFocus
                        />
                        <button
                          onClick={() => saveEdit(row.id)}
                          className="p-1 bg-emerald-600 text-white rounded-md hover:bg-emerald-700"
                          title="Simpan"
                        >
                          <Check size={14} />
                        </button>
                        <button
                          onClick={() => setEditingId(null)}
                          className="p-1 bg-gray-200 text-gray-600 rounded-md hover:bg-gray-300"
                          title="Batal"
                        >
                          <X size={14} />
                        </button>
                      </div>
                    ) : (
                      <div className="group flex items-start justify-between gap-2">
                        <div>
                          <div className="font-mono text-xs text-gray-900">{row.keterangan}</div>
                          {row.teks_bersih && (
                            <div className="text-[11px] text-gray-400 mt-0.5">
                              Kamus: <span className="font-mono text-gray-600">{row.teks_bersih}</span>
                            </div>
                          )}
                        </div>
                        <button
                          onClick={() => startEdit(row)}
                          className="opacity-0 group-hover:opacity-100 p-1 text-gray-400 hover:text-blue-600 rounded transition-opacity shrink-0"
                          title="Koreksi teks keterangan mengacu Rekening Koran asli"
                        >
                          <Pencil size={13} />
                        </button>
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-xs whitespace-nowrap text-red-600">
                    {row.debit > 0 ? formatCurrency(row.debit) : '-'}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-xs whitespace-nowrap text-emerald-600">
                    {row.kredit > 0 ? formatCurrency(row.kredit) : '-'}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-xs whitespace-nowrap text-gray-700">
                    {row.saldo > 0 ? formatCurrency(row.saldo) : '-'}
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <span className="px-2 py-0.5 rounded bg-purple-50 text-purple-700 border border-purple-200/70 font-medium text-[11px]">
                      {row.kategori_nlp || '-'}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-center whitespace-nowrap">
                    <ConfidenceBadge conf={row.conf} threshold={row.threshold} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </motion.div>
  )
}

// ---- Page 3: Dashboard Hasil Pencocokan Forward Chaining ERP (3 Status: Auto Match, Suggestion, Not Found) ----

function ResultPage({
  results,
  fileName,
  liveStats,
  actionNotice,
  onClearNotice,
  onConfirm,
  onReject,
  onRevise,
  onRefreshStats,
  onBackToPreview,
}: {
  results: TransactionResult[]
  fileName: string
  liveStats: Stats | null
  actionNotice: { type: 'success' | 'info'; message: string } | null
  onClearNotice: () => void
  onConfirm: (trx: TransactionResult) => void
  onReject: (trx: TransactionResult) => void
  onRevise: (trx: TransactionResult) => void
  onRefreshStats: () => void
  onBackToPreview: () => void
}) {
  const navigate = useNavigate()
  const [filterStatus, setFilterStatus] = useState<'all' | 'auto_match' | 'suggestion' | 'not_found' | 'confirmed' | 'rejected'>('all')

  useEffect(() => {
    if (results.length === 0) {
      navigate('/', { replace: true })
      return
    }
    onRefreshStats()
  }, [])

  const localStats = {
    auto_match: results.filter(r => r.status === 'auto_match').length,
    suggestion: results.filter(r => r.status === 'suggestion').length,
    not_found: results.filter(r => r.status === 'not_found').length,
    confirmed: results.filter(r => r.status === 'confirmed').length,
    rejected: results.filter(r => r.status === 'rejected').length,
  }

  const coverageRatio = results.length > 0
    ? (localStats.auto_match + localStats.confirmed) / results.length
    : (liveStats?.coverage || 0)

  const filteredResults = filterStatus === 'all'
    ? results
    : results.filter(r => r.status === filterStatus)

  const canAct = (status: string) => !['confirmed', 'rejected'].includes(status)

  return (
    <motion.div
      key="result"
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -20 }}
      transition={{ duration: 0.3 }}
    >
      {/* Header + Stats */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
        <div>
          <h2 className="text-2xl font-bold text-gray-900">Dashboard Rekonsiliasi ERP</h2>
          <p className="text-sm text-gray-500 mt-1 flex flex-wrap items-center gap-2">
            <FileText size={14} />
            <span>{fileName}</span>
            <span className="text-gray-300">|</span>
            <Clock size={14} />
            <span>{results.length} transaksi</span>
            <span className="text-gray-300">|</span>
            <span className="font-semibold text-emerald-600">
              Coverage Tervalidasi: {(coverageRatio * 100).toFixed(1)}%
            </span>
          </p>
        </div>
        <button
          onClick={onBackToPreview}
          className="self-start sm:self-auto px-3.5 py-2 text-xs font-medium text-indigo-600 bg-indigo-50 hover:bg-indigo-100 rounded-xl transition-colors"
        >
          ← Lihat Hasil Ekstraksi & NLP
        </button>
      </div>

      {/* Notifikasi hasil konfirmasi / posting ERP */}
      {actionNotice && (
        <motion.div
          initial={{ opacity: 0, y: -8 }}
          animate={{ opacity: 1, y: 0 }}
          className={`mb-5 px-4 py-3 rounded-xl border flex items-center justify-between gap-3 text-xs ${
            actionNotice.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-blue-50 border-blue-200 text-blue-800'
          }`}
        >
          <div className="flex items-center gap-2 font-medium">
            {actionNotice.type === 'success' ? <CheckCircle2 size={16} className="text-emerald-600 shrink-0" /> : <AlertCircle size={16} className="text-blue-600 shrink-0" />}
            <span>{actionNotice.message}</span>
          </div>
          <button onClick={onClearNotice} className="p-1 hover:bg-black/5 rounded-md">
            <X size={14} />
          </button>
        </motion.div>
      )}

      {/* 3 Main Status Cards + 2 Feedback Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 mb-6">
        {[
          {
            key: 'auto_match' as const,
            label: 'Auto Match',
            sub: 'NLP ≥ 0,72 & Cocok di ERP',
            count: localStats.auto_match,
            color: 'emerald',
            icon: CheckCircle2,
          },
          {
            key: 'suggestion' as const,
            label: 'Suggestion',
            sub: 'NLP < 0,72 & Cocok via KB',
            count: localStats.suggestion,
            color: 'amber',
            icon: AlertTriangle,
          },
          {
            key: 'not_found' as const,
            label: 'Not Found',
            sub: 'Belum Ditemukan di ERP',
            count: localStats.not_found,
            color: 'red',
            icon: XCircle,
          },
          {
            key: 'confirmed' as const,
            label: 'Dikonfirmasi',
            sub: 'Validasi Manual Selesai',
            count: localStats.confirmed,
            color: 'blue',
            icon: ThumbsUp,
          },
          {
            key: 'rejected' as const,
            label: 'Dikoreksi',
            sub: 'Feedback Loop KB',
            count: localStats.rejected,
            color: 'gray',
            icon: ThumbsDown,
          },
        ].map((s, i) => {
          const active = filterStatus === s.key
          return (
            <motion.button
              key={s.key}
              type="button"
              onClick={() => setFilterStatus(active ? 'all' : s.key)}
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.05 * i }}
              className={`text-left bg-white rounded-xl border p-4 transition-all cursor-pointer ${
                active ? 'ring-2 ring-blue-500 shadow-md' : 'hover:shadow-sm'
              } ${
                s.color === 'emerald' ? 'border-emerald-200/80' :
                s.color === 'amber' ? 'border-amber-200/80' :
                s.color === 'red' ? 'border-red-200/80' :
                s.color === 'blue' ? 'border-blue-200/80' :
                'border-gray-200/80'
              }`}
            >
              <div className="flex items-center justify-between mb-2">
                <div className={`w-8 h-8 rounded-lg flex items-center justify-center ${
                  s.color === 'emerald' ? 'bg-emerald-100 text-emerald-600' :
                  s.color === 'amber' ? 'bg-amber-100 text-amber-600' :
                  s.color === 'red' ? 'bg-red-100 text-red-600' :
                  s.color === 'blue' ? 'bg-blue-100 text-blue-600' :
                  'bg-gray-100 text-gray-500'
                }`}>
                  <s.icon size={16} />
                </div>
                <span className="text-xl font-bold text-gray-900">{s.count}</span>
              </div>
              <p className="text-xs font-bold text-gray-800">{s.label}</p>
              <p className="text-[10px] text-gray-400 mt-0.5">{s.sub}</p>
            </motion.button>
          )
        })}
      </div>

      {/* Table */}
      <div className="bg-white rounded-2xl border border-gray-200/80 shadow-xl shadow-gray-100/50 overflow-hidden">
        <div className="px-6 py-4 border-b border-gray-100 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-semibold text-gray-900">Detail Transaksi & Pemetaan CoA ERP</h3>
            {filterStatus !== 'all' && (
              <button
                onClick={() => setFilterStatus('all')}
                className="text-xs px-2.5 py-0.5 rounded-full bg-blue-50 text-blue-600 hover:bg-blue-100 font-medium"
              >
                Reset Filter ({filteredResults.length}/{results.length}) ✕
              </button>
            )}
          </div>
          <span className="text-xs text-gray-400">Menampilkan {filteredResults.length} dari {results.length} baris transaksi</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-gray-50/80">
                <th className="px-3 py-3 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">Tanggal</th>
                <th className="px-3 py-3 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">Keterangan</th>
                <th className="px-3 py-3 text-right text-xs font-semibold text-gray-500 uppercase tracking-wider">Debit</th>
                <th className="px-3 py-3 text-right text-xs font-semibold text-gray-500 uppercase tracking-wider">Kredit</th>
                <th className="px-3 py-3 text-right text-xs font-semibold text-gray-500 uppercase tracking-wider">Saldo</th>
                <th className="px-3 py-3 text-center text-xs font-semibold text-gray-500 uppercase tracking-wider">Skor NLP</th>
                <th className="px-3 py-3 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">Akun CoA ERP</th>
                <th className="px-3 py-3 text-center text-xs font-semibold text-gray-500 uppercase tracking-wider">Status</th>
                <th className="px-3 py-3 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">Metode Forward Chaining</th>
                <th className="px-3 py-3 text-center text-xs font-semibold text-gray-500 uppercase tracking-wider">Aksi</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {filteredResults.map((row, i) => (
                <motion.tr
                  key={row.id || i}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  transition={{ delay: 0.02 * Math.min(i, 20) }}
                  className={`transition-colors ${
                    row.status === 'confirmed' ? 'bg-emerald-50/30' :
                    row.status === 'rejected' ? 'bg-gray-50/50' :
                    row.status === 'not_found' ? 'bg-red-50/10 hover:bg-red-50/30' :
                    row.status === 'suggestion' ? 'bg-amber-50/10 hover:bg-amber-50/30' :
                    'hover:bg-blue-50/30'
                  }`}
                >
                  <td className="px-3 py-3 text-gray-500 whitespace-nowrap text-xs font-mono">{row.tanggal}</td>
                  <td className="px-3 py-3 max-w-[260px]">
                    <span className="font-mono text-xs text-gray-800 line-clamp-2">{row.keterangan}</span>
                    <div className="flex flex-wrap items-center gap-1.5 mt-0.5">
                      {row.nama_pihak && (
                        <span className="text-[10px] text-indigo-600 font-medium">{row.nama_pihak}</span>
                      )}
                      {row.invoice_no && (
                        <span className="inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded text-[10px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                          🧾 {row.invoice_no} (Lunas)
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-3 py-3 text-right font-mono text-xs whitespace-nowrap text-red-600">
                    {row.debit > 0 ? formatCurrency(row.debit) : '-'}
                  </td>
                  <td className="px-3 py-3 text-right font-mono text-xs whitespace-nowrap text-emerald-600">
                    {row.kredit > 0 ? formatCurrency(row.kredit) : '-'}
                  </td>
                  <td className="px-3 py-3 text-right font-mono text-xs whitespace-nowrap text-gray-600">
                    {row.saldo > 0 ? formatCurrency(row.saldo) : '-'}
                  </td>
                  <td className="px-3 py-3 text-center whitespace-nowrap">
                    <ConfidenceBadge conf={row.conf} threshold={row.threshold} />
                  </td>
                  <td className="px-3 py-3">
                    {row.status === 'not_found' ? (
                      <div>
                        <div className="text-xs font-semibold text-red-600">Belum Ada di ERP</div>
                        <div className="text-[11px] text-gray-400">
                          {row.kategori_nlp ? `Prediksi NLP: ${row.kategori_nlp}` : 'Perlu pencocokan manual'}
                        </div>
                      </div>
                    ) : (
                      <div>
                        <div className="text-xs font-semibold text-gray-900 font-mono">{row.kode_akun}</div>
                        <div className="text-[11px] text-gray-500">{row.nama_akun}</div>
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-3 text-center">
                    <StatusBadge status={row.status} />
                  </td>
                  <td className="px-3 py-3 text-xs text-gray-500 max-w-[190px] truncate" title={row.metode}>
                    {row.metode}
                  </td>
                  <td className="px-3 py-3 text-center whitespace-nowrap">
                    {canAct(row.status) ? (
                      row.status === 'not_found' ? (
                        <button
                          onClick={() => onConfirm(row)}
                          title="Cari & Cocokkan Manual dengan Sistem ERP"
                          className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-indigo-50 text-indigo-700 hover:bg-indigo-100 border border-indigo-200 transition-all inline-flex items-center gap-1"
                        >
                          <Search size={13} />
                          <span>Cocokkan ERP</span>
                        </button>
                      ) : (
                        <div className="flex items-center justify-center gap-1">
                          <button
                            onClick={() => onConfirm(row)}
                            title="Validasi / Konfirmasi"
                            className="p-1.5 rounded-lg text-emerald-600 hover:bg-emerald-50 hover:text-emerald-700 transition-all"
                          >
                            <Check size={16} />
                          </button>
                          <button
                            onClick={() => onReject(row)}
                            title="Koreksi Akun ERP"
                            className="p-1.5 rounded-lg text-amber-600 hover:bg-amber-50 hover:text-amber-700 transition-all"
                          >
                            <Pencil size={16} />
                          </button>
                        </div>
                      )
                    ) : (
                      <div className="flex flex-col items-center gap-1">
                        <div className="flex items-center gap-1.5">
                          <span className="text-[11px] font-medium text-gray-500">
                            {row.status === 'confirmed' ? 'Tervalidasi' : 'Dikoreksi'}
                          </span>
                          <button
                            type="button"
                            onClick={() => onRevise(row)}
                            title="Revisi / Batalkan (Void ERP jika sudah terposting)"
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold text-rose-600 bg-rose-50 hover:bg-rose-100 border border-rose-200/80 transition-colors cursor-pointer"
                          >
                            <RotateCcw size={11} />
                            <span>Revisi</span>
                          </button>
                        </div>
                        {row.erp_payment_id && (
                          <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-emerald-50 text-emerald-700 border border-emerald-200">
                            ERP #{row.erp_payment_id}
                          </span>
                        )}
                      </div>
                    )}
                  </td>
                </motion.tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </motion.div>
  )
}


// ---- Main App ----

function App() {
  const navigate = useNavigate()
  const location = useLocation()
  const [fileName, setFileName] = useState('')
  const [results, setResults] = useState<TransactionResult[]>([])
  const [coaList, setCoaList] = useState<CoaItem[]>([])
  const [bankAccounts, setBankAccounts] = useState<ErpBankAccount[]>([
    { id: 1000002, name: 'BCA', account_no: 'BCA', label: 'BCA' },
    { id: 1000003, name: 'MANDIRI', account_no: 'MANDIRI', label: 'MANDIRI' },
    { id: 1000001, name: 'KAS', account_no: 'KAS', label: 'KAS' },
  ])
  const [hasEditedKeterangan, setHasEditedKeterangan] = useState(false)
  const [isReprocessing, setIsReprocessing] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [actionNotice, setActionNotice] = useState<{ type: 'success' | 'info'; message: string } | null>(null)
  const [liveStats, setLiveStats] = useState<Stats | null>(null)

  // Modal state
  const [modalOpen, setModalOpen] = useState(false)
  const [modalMode, setModalMode] = useState<'konfirmasi' | 'tolak'>('konfirmasi')
  const [modalTransaction, setModalTransaction] = useState<TransactionResult | null>(null)
  const [reviseTransaction, setReviseTransaction] = useState<TransactionResult | null>(null)

  const currentStep: StepKey =
    location.pathname === '/proses' ? 'processing' :
    location.pathname === '/preview-nlp' ? 'preview_nlp' :
    location.pathname === '/hasil' ? 'result' :
    'upload'

  useEffect(() => {
    // Muat daftar CoA ERP & Bank Accounts saat aplikasi dibuka agar siap dipakai untuk pencocokan manual
    fetch(`${API_BASE}/coa`)
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data && Array.isArray(data.coa)) {
          setCoaList(data.coa)
        }
      })
      .catch(() => {})

    fetch(`${API_BASE}/erp/bank-accounts`)
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data && Array.isArray(data.bank_accounts) && data.bank_accounts.length > 0) {
          setBankAccounts(data.bank_accounts)
        }
      })
      .catch(() => {})
  }, [])

  const fetchStats = async () => {
    try {
      const resp = await fetch(`${API_BASE}/stats`)
      if (resp.ok) {
        const data = await resp.json()
        setLiveStats(data)
      }
    } catch {
      // Gunakan hitungan lokal jika gagal
    }
  }

  const handleProcess = async (file: File) => {
    setErrorMsg(null)
    setFileName(file.name)
    setHasEditedKeterangan(false)
    navigate('/proses')

    const formData = new FormData()
    formData.append('file', file)

    try {
      const resp = await fetch(`${API_BASE}/reconcile-pdf`, {
        method: 'POST',
        body: formData,
      })

      if (!resp.ok) {
        let errorText = `Server error: ${resp.status}`
        try {
          const errJson = await resp.json()
          errorText = errJson.detail || JSON.stringify(errJson)
        } catch {
          errorText = await resp.text() || errorText
        }
        throw new Error(errorText)
      }

      const json = await resp.json()
      const items = json.hasil || json.data || []
      if (items.length > 0) {
        const mapped: TransactionResult[] = items.map((r: Record<string, unknown>) => mapRawToTransaction(r))
        setResults(mapped)
        navigate('/preview-nlp', { replace: true })
      } else {
        setErrorMsg(json.message || 'Tidak ada baris transaksi yang berhasil diekstrak dari PDF ini.')
        navigate('/', { replace: true })
      }
    } catch (err: unknown) {
      console.error('Error saat rekonsiliasi PDF:', err)
      const message = err instanceof Error ? err.message : 'Pastikan backend FastAPI sudah berjalan di port 8000.'
      setErrorMsg(`Gagal memproses file: ${message}`)
      navigate('/', { replace: true })
    }
  }

  const handleDemo = async () => {
    setErrorMsg(null)
    setFileName('Rekening_Koran_BCA_2023.pdf (Simulasi)')
    setHasEditedKeterangan(false)
    navigate('/proses')

    try {
      const resp = await fetch(`${API_BASE}/demo-data`)
      if (!resp.ok) throw new Error(`Server error: ${resp.status}`)

      const json = await resp.json()
      const items = json.hasil || json.data || []
      if (items.length > 0) {
        const mapped: TransactionResult[] = items.map((r: Record<string, unknown>) => mapRawToTransaction(r))
        setResults(mapped)
        navigate('/preview-nlp', { replace: true })
      } else {
        setErrorMsg('Tidak ada data demo dari server. Pastikan backend berjalan.')
        navigate('/', { replace: true })
      }
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Pastikan backend FastAPI sudah berjalan di port 8000.'
      setErrorMsg(`Gagal mengambil data demo: ${message}`)
      navigate('/', { replace: true })
    }
  }

  const handleUpdateKeterangan = (id: string, newKet: string) => {
    setHasEditedKeterangan(true)
    setResults(prev =>
      prev.map(r => (r.id === id ? { ...r, keterangan: newKet } : r))
    )
  }

  const handleContinueToErp = async () => {
    if (hasEditedKeterangan) {
      setIsReprocessing(true)
      try {
        const payload = {
          transaksi: results.map(r => ({
            tanggal: r.tanggal,
            keterangan: r.keterangan,
            jenis: r.jenis,
            debit: r.debit,
            kredit: r.kredit,
            saldo: r.saldo,
            mutasi: r.mutasi,
            sumber_file: fileName,
          })),
        }
        const resp = await fetch(`${API_BASE}/rekonsiliasi`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        })
        if (resp.ok) {
          const json = await resp.json()
          const items = json.hasil || json.data || []
          if (items.length > 0) {
            setResults(items.map((r: Record<string, unknown>) => mapRawToTransaction(r)))
          }
        }
      } catch (e) {
        console.error('Gagal memproses ulang:', e)
      } finally {
        setIsReprocessing(false)
        setHasEditedKeterangan(false)
      }
    }
    navigate('/hasil')
  }

  // ---- Aksi konfirmasi / pencocokan manual / koreksi ----
  const openModal = (mode: 'konfirmasi' | 'tolak', trx: TransactionResult) => {
    setModalMode(mode)
    setModalTransaction(trx)
    setModalOpen(true)
  }

  const handleAction = async (payload: ActionSubmitPayload) => {
    if (!modalTransaction) return

    const endpoint = modalMode === 'konfirmasi' ? 'konfirmasi' : 'tolak'
    try {
      const resp = await fetch(`${API_BASE}/transaksi/${modalTransaction.id}/${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...payload,
          dikonfirmasi_oleh: 'user',
        }),
      })

      if (resp.ok) {
        const data = await resp.json()
        setResults(prev => prev.map(r => {
          if (r.id === modalTransaction.id) {
            return {
              ...r,
              status: data.status as TransactionResult['status'],
              kode_akun: data.kode_akun || payload.kode_akun_baru || r.kode_akun,
              nama_akun: data.nama_akun || r.nama_akun,
              nama_pihak: data.nama_pihak || payload.bp_name || r.nama_pihak,
              invoice_no: data.invoice_no || payload.invoice_no || r.invoice_no,
              erp_posted: Boolean(data.erp_posted),
              erp_payment_id: data.erp_payment_id || r.erp_payment_id,
            }
          }
          return r
        }))
        if (endpoint === 'konfirmasi') {
          if (data.erp_posted && data.erp_payment_id) {
            setActionNotice({
              type: 'success',
              message: `Transaksi dikonfirmasi (${data.kode_akun}) & berhasil diposting ke ERP iDempiere (Payment ID #${data.erp_payment_id}).`,
            })
          } else if (data.erp_error) {
            setActionNotice({
              type: 'info',
              message: `Tersimpan di database (${data.kode_akun}), namun posting ERP dilewati: ${data.erp_error}`,
            })
          } else {
            setActionNotice({
              type: 'success',
              message: `Pencocokan manual tersimpan (${data.kode_akun}${data.invoice_no ? ` • Faktur ${data.invoice_no}` : ''}).`,
            })
          }
        } else {
          setActionNotice({
            type: 'info',
            message: `Koreksi akun (${data.kode_akun}) dicatat ke Feedback Loop KB & NLP.`,
          })
        }
        fetchStats()
      }
    } catch (err) {
      console.error('Gagal:', err)
    }

    setModalOpen(false)
  }

  const handleRevise = async (catatan?: string) => {
    if (!reviseTransaction) return
    try {
      const resp = await fetch(`${API_BASE}/transaksi/${reviseTransaction.id}/revisi`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          catatan,
          direvisi_oleh: 'user',
        }),
      })
      if (resp.ok) {
        const data = await resp.json()
        setResults(prev => prev.map(r => {
          if (r.id === reviseTransaction.id) {
            return {
              ...r,
              status: mapStatus(String(data.status || 'suggestion')),
              erp_posted: false,
              erp_payment_id: null,
            }
          }
          return r
        }))
        if (data.voided_payment_id && data.erp_voided) {
          setActionNotice({
            type: 'info',
            message: `Transaksi dibuka kembali untuk revisi & ERP Payment #${data.voided_payment_id} berhasil dibatalkan (Void) di ERP.`,
          })
        } else if (data.voided_payment_id && data.erp_void_error) {
          setActionNotice({
            type: 'info',
            message: `Transaksi dibuka kembali untuk revisi di database, namun Void ERP #${data.voided_payment_id} perlu dicek manual: ${data.erp_void_error}`,
          })
        } else {
          setActionNotice({
            type: 'info',
            message: 'Transaksi dibuka kembali untuk revisi dan dicatat ke audit log.',
          })
        }
        fetchStats()
      }
    } catch (err) {
      console.error('Gagal revisi:', err)
    }
    setReviseTransaction(null)
  }

  const handleReset = () => {
    setFileName('')
    setResults([])
    setErrorMsg(null)
    setActionNotice(null)
    setLiveStats(null)
    setHasEditedKeterangan(false)
    navigate('/')
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-white to-blue-50/30">
      {/* Header */}
      <header className="sticky top-0 z-40 bg-white/80 backdrop-blur-xl border-b border-gray-200/60">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 shrink-0 cursor-pointer" onClick={handleReset}>
            <div className="h-9 w-auto bg-gradient-to-br from-blue-600 to-indigo-600 rounded-xl flex items-center justify-center shadow-lg shadow-blue-200/50 px-2 py-1.5">
              <img src="/logo-sirekon.png" alt="SiRekon" className="h-full w-auto object-contain" />
            </div>
            <div className="hidden sm:block">
              <h1 className="text-lg font-bold text-gray-900 tracking-tight leading-tight">SiRekon</h1>
              <p className="text-[11px] text-gray-400 whitespace-nowrap">Sistem Rekonsiliasi Bank</p>
            </div>
          </div>
          <StepIndicator currentStep={currentStep} />
          <div className="flex items-center gap-2.5 shrink-0">
            <div className="hidden lg:flex items-center gap-1.5 px-3 py-1.5 bg-slate-100 border border-slate-200/80 rounded-full text-xs font-medium text-slate-700 whitespace-nowrap">
              <span className="w-2 h-2 rounded-full bg-emerald-500" />
              <User size={13} className="text-slate-500" />
              <span>Staf Keuangan</span>
            </div>
            {(currentStep === 'result' || currentStep === 'preview_nlp') && (
              <button
                onClick={handleReset}
                className="px-3.5 py-1.5 rounded-lg text-xs font-semibold text-gray-700 bg-white border border-gray-200 hover:text-gray-900 hover:bg-gray-50 hover:border-gray-300 whitespace-nowrap transition-all duration-200 cursor-pointer"
              >
                Upload PDF Baru
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-8">
        <AnimatePresence mode="wait">
          <Routes location={location} key={location.pathname}>
            <Route path="/" element={
              <UploadPage
                onProcess={handleProcess}
                onDemo={handleDemo}
                errorMsg={errorMsg}
              />
            } />
            <Route path="/proses" element={
              <ProcessingPage fileName={fileName} />
            } />
            <Route path="/preview-nlp" element={
              <NlpPreviewPage
                results={results}
                fileName={fileName}
                onUpdateKeterangan={handleUpdateKeterangan}
                onContinueToErp={handleContinueToErp}
                isReprocessing={isReprocessing}
              />
            } />
            <Route path="/hasil" element={
              <ResultPage
                results={results}
                fileName={fileName}
                liveStats={liveStats}
                actionNotice={actionNotice}
                onClearNotice={() => setActionNotice(null)}
                onConfirm={(trx) => openModal('konfirmasi', trx)}
                onReject={(trx) => openModal('tolak', trx)}
                onRevise={(trx) => setReviseTransaction(trx)}
                onRefreshStats={fetchStats}
                onBackToPreview={() => navigate('/preview-nlp')}
              />
            } />
          </Routes>
        </AnimatePresence>
      </main>

      {/* Modal */}
      <AnimatePresence>
        {modalOpen && (
          <ActionModal
            isOpen={modalOpen}
            mode={modalMode}
            transaction={modalTransaction}
            coaList={coaList}
            bankAccounts={bankAccounts}
            onClose={() => setModalOpen(false)}
            onSwitchToCorrect={() => setModalMode('tolak')}
            onSubmit={handleAction}
          />
        )}
        {reviseTransaction && (
          <ReviseModal
            transaction={reviseTransaction}
            onClose={() => setReviseTransaction(null)}
            onConfirmRevise={handleRevise}
          />
        )}
      </AnimatePresence>
    </div>
  )
}

export default App
