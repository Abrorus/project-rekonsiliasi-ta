import { useState, useEffect, useMemo } from 'react'
import { Routes, Route, useNavigate, useLocation } from 'react-router-dom'
import {
  Upload, FileText, CheckCircle2, AlertTriangle,
  ArrowRight, ArrowLeft, Loader2, AlertCircle,
  Check, X, Pencil, User, Search,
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

function formatFileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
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
    metode: String(r.metode || '-').replace(/,\s*conf=0(?:\.0+)?\b/gi, ''),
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
  const config: Record<string, { label: string; bg: string; text: string; border: string }> = {
    auto_match: {
      label: 'Auto Match',
      bg: 'bg-[#ECF7F2]',
      text: 'text-[#0F6E4A]',
      border: 'border-[#BFE5D4]',
    },
    suggestion: {
      label: 'Suggestion',
      bg: 'bg-[#FEF9EC]',
      text: 'text-[#9A5B13]',
      border: 'border-[#F4D9A0]',
    },
    not_found: {
      label: 'Not Found',
      bg: 'bg-[#FEF3F2]',
      text: 'text-[#B42318]',
      border: 'border-[#FECDCA]',
    },
    confirmed: {
      label: 'Dikonfirmasi',
      bg: 'bg-[#EFF5FC]',
      text: 'text-[#1D4E89]',
      border: 'border-[#C5DCF5]',
    },
    rejected: {
      label: 'Dikoreksi',
      bg: 'bg-[#F3F4F6]',
      text: 'text-[#374151]',
      border: 'border-[#D1D5DB]',
    },
  }
  const c = config[status] || config.not_found
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 text-[11px] font-medium rounded border whitespace-nowrap ${c.bg} ${c.text} ${c.border}`}
    >
      {c.label}
    </span>
  )
}

function ConfidenceBadge({ conf, threshold = NLP_THRESHOLD }: { conf: number; threshold?: number }) {
  const isHigh = conf >= threshold
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-mono font-medium tabular-nums rounded border ${isHigh
        ? 'bg-[#ECF7F2] text-[#0F6E4A] border-[#BFE5D4]'
        : 'bg-[#FEF9EC] text-[#9A5B13] border-[#F4D9A0]'
        }`}
      title={
        isHigh
          ? `Confidence ${conf.toFixed(2)} ≥ ${threshold} (Valid)`
          : `Confidence ${conf.toFixed(2)} < ${threshold} (Perlu Tinjauan)`
      }
    >
      {conf.toFixed(2)}
    </span>
  )
}

type StepKey = 'upload' | 'processing' | 'preview_nlp' | 'result'

function StepIndicator({ currentStep }: { currentStep: StepKey }) {
  const steps = [
    { key: 'upload' as const, num: '01', label: 'Upload Dokumen' },
    { key: 'preview_nlp' as const, num: '02', label: 'Ekstraksi & NLP' },
    { key: 'result' as const, num: '03', label: 'Rekonsiliasi ERP' },
  ]
  const currentIdx =
    currentStep === 'upload' ? 0 :
      currentStep === 'processing' || currentStep === 'preview_nlp' ? 1 :
        2

  return (
    <nav aria-label="Tahapan Rekonsiliasi" className="flex items-center gap-2 sm:gap-3 shrink-0">
      {steps.map((s, i) => {
        const isActive = i === currentIdx
        const isDone = i < currentIdx
        return (
          <div key={s.key} className="flex items-center gap-2 sm:gap-3 shrink-0">
            <div className="flex items-center gap-2">
              <span
                className={`w-5 h-5 rounded text-[11px] font-mono font-semibold flex items-center justify-center border transition-colors ${isActive
                  ? 'bg-[#13294B] text-white border-[#13294B]'
                  : isDone
                    ? 'bg-[#ECF7F2] text-[#0F6E4A] border-[#BFE5D4]'
                    : 'bg-[#F8F9FA] text-[#9CA3AF] border-[#DCDFE4]'
                  }`}
              >
                {isDone ? <Check size={11} strokeWidth={2.5} /> : s.num}
              </span>
              <span
                className={`hidden md:inline text-xs whitespace-nowrap ${isActive
                  ? 'font-semibold text-[#111827]'
                  : isDone
                    ? 'font-medium text-[#374151]'
                    : 'font-normal text-[#9CA3AF]'
                  }`}
              >
                {s.label}
              </span>
            </div>
            {i < steps.length - 1 && (
              <div className={`w-4 sm:w-7 h-px ${isDone ? 'bg-[#0F6E4A]/40' : 'bg-[#DCDFE4]'}`} />
            )}
          </div>
        )
      })}
    </nav>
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
        transaction.kode_akun &&
          transaction.kode_akun !== 'NOT_FOUND' &&
          transaction.kode_akun !== 'UNKNOWN' &&
          transaction.kode_akun !== 'PERLU_REVIEW'
          ? transaction.kode_akun
          : ''
      setKodeAkunBaru(mode === 'konfirmasi' ? initialCode : '')
      setSearchCoa('')
      setCatatan('')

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

      setPartnerFilter(transaction.jenis === 'CR' ? 'customer' : 'vendor')
      setSearchPartner(transaction.nama_pihak || '')
      setSelectedPartner(null)
      setInvoices([])
      setSelectedInvoice(null)
      setUseUnapplied(false)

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

  useEffect(() => {
    if (!isOpen || mode !== 'konfirmasi' || postingMode !== 'invoice') return
    let active = true
    setLoadingPartners(true)
    const params = new URLSearchParams()
    if (partnerFilter !== 'all') params.set('partner_type', partnerFilter)

    fetch(`${API_BASE}/erp/partners?${params.toString()}`)
      .then(r => (r.ok ? r.json() : null))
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
      .then(r => (r.ok ? r.json() : null))
      .then(data => {
        if (!active || !data) return
        const list: ErpInvoice[] = Array.isArray(data.invoices) ? data.invoices : []
        setInvoices(list)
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
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#111827]/45 p-4"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-lg border border-[#DCDFE4] shadow-xl w-full max-w-xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-5 py-4 bg-white border-b border-[#EAECF0] flex items-start justify-between gap-4">
          <div>
            <h3 className="text-[15px] font-semibold text-[#111827]">
              {isNotFound
                ? 'Pencocokan Manual ke Sistem ERP'
                : isKonfirmasi
                  ? 'Validasi & Posting ke ERP iDempiere'
                  : 'Koreksi Pemetaan Akun ERP'}
            </h3>
            <p className="text-xs text-[#6B7280] mt-0.5">
              {isNotFound
                ? 'Pilih pola pencocokan: Akun CoA/Charge, Rekanan & Open Invoice, atau Transfer Antar Rekening.'
                : isKonfirmasi
                  ? 'Tinjau kembali rekomendasi akun sebelum melakukan konfirmasi dan posting ke ERP.'
                  : 'Pilih akun pengganti yang benar untuk disimpan ke Feedback Loop KB & NLP.'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#6B7280] hover:text-[#111827] hover:bg-[#F3F4F6] rounded transition-colors"
            aria-label="Tutup dialog"
          >
            <X size={16} />
          </button>
        </div>

        {/* Body */}
        <div className="px-5 py-4 space-y-4 max-h-[75vh] overflow-y-auto">
          {/* Ringkasan Fakta Transaksi */}
          <div className="bg-[#F8F9FA] rounded-md border border-[#EAECF0] p-3.5 space-y-2 text-xs">
            <div className="flex justify-between gap-4">
              <span className="text-[#6B7280] shrink-0">Keterangan Mutasi</span>
              <span className="font-mono font-medium text-[#111827] text-right">{transaction.keterangan}</span>
            </div>
            {transaction.teks_bersih && (
              <div className="flex justify-between gap-4">
                <span className="text-[#6B7280] shrink-0">Normalisasi Kamus</span>
                <span className="font-mono text-[#374151] text-right">{transaction.teks_bersih}</span>
              </div>
            )}
            <div className="flex justify-between items-center gap-4">
              <span className="text-[#6B7280] shrink-0">Klasifikasi & Skor NLP</span>
              <div className="flex items-center gap-1.5">
                {transaction.kategori_nlp && (
                  <span className="text-[11px] font-mono px-1.5 py-0.5 bg-white text-[#374151] rounded border border-[#DCDFE4]">
                    {transaction.kategori_nlp}
                  </span>
                )}
                <ConfidenceBadge conf={transaction.conf} threshold={transaction.threshold} />
              </div>
            </div>
            <div className="flex justify-between gap-4">
              <span className="text-[#6B7280] shrink-0">Nominal ({isCredit ? 'Kredit / Masuk' : 'Debit / Keluar'})</span>
              <span className={`font-mono font-semibold tabular-nums ${isCredit ? 'text-[#0F6E4A]' : 'text-[#B42318]'}`}>
                Rp {formatCurrency(transaction.mutasi)}
              </span>
            </div>
            <div className="flex justify-between gap-4 pt-2 border-t border-[#EAECF0]">
              <span className="text-[#6B7280] shrink-0">Hasil Forward Chaining KB</span>
              <span className="font-semibold text-[#111827] text-right">{transaction.nama_akun}</span>
            </div>
            {transaction.invoice_no && (
              <div className="flex justify-between items-center gap-4 pt-2 border-t border-[#EAECF0]">
                <span className="text-[#0F6E4A] font-medium">Faktur ERP Terdeteksi</span>
                <span className="inline-flex items-center gap-1 font-mono font-medium text-[#0F6E4A] bg-[#ECF7F2] px-2 py-0.5 rounded border border-[#BFE5D4]">
                  <Receipt size={12} />
                  {transaction.invoice_no}
                </span>
              </div>
            )}
          </div>

          {/* Pemilih 3 Pola ERP (hanya untuk Not Found) */}
          {isKonfirmasi && isNotFound && (
            <div>
              <label className="block text-xs font-semibold text-[#111827] mb-2">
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
                      className={`p-2.5 rounded-md border text-left transition-colors ${active
                        ? 'bg-[#EFF5FC] border-[#13294B] text-[#13294B]'
                        : 'bg-white border-[#DCDFE4] text-[#4B5563] hover:bg-[#F9FAFB]'
                        }`}
                    >
                      <div className="flex items-center gap-1.5 font-semibold text-xs">
                        <tab.icon size={13} className={active ? 'text-[#13294B]' : 'text-[#6B7280]'} />
                        <span className="truncate">{tab.label}</span>
                      </div>
                      <p className="text-[11px] text-[#6B7280] mt-0.5 truncate">{tab.sub}</p>
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          {/* Mode Validasi (Auto Match / Suggestion) pada pola Charge */}
          {isKonfirmasi && !isNotFound && postingMode === 'charge' && (
            <div className="bg-[#ECF7F2]/60 border border-[#BFE5D4] rounded-md p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-[#0F6E4A] flex items-center gap-1.5">
                  <CheckCircle2 size={14} />
                  Rekomendasi Akun ERP yang Disetujui
                </span>
                <span className="text-[11px] font-medium px-2 py-0.5 rounded bg-white border border-[#BFE5D4] text-[#0F6E4A]">
                  Akun CoA / Charge
                </span>
              </div>
              <div className="bg-white rounded border border-[#BFE5D4] px-3 py-2.5 flex items-center justify-between gap-3">
                <div>
                  <div className="font-mono text-xs font-semibold text-[#111827]">{transaction.kode_akun}</div>
                  <div className="text-xs text-[#4B5563]">{transaction.nama_akun}</div>
                </div>
                <Check size={15} className="text-[#0F6E4A] shrink-0" />
              </div>
              {onSwitchToCorrect && (
                <div className="flex items-center justify-between pt-0.5 text-[11px] text-[#4B5563]">
                  <span>Rekomendasi akun sistem kurang sesuai?</span>
                  <button
                    type="button"
                    onClick={onSwitchToCorrect}
                    className="font-semibold text-[#9A5B13] hover:underline inline-flex items-center gap-1"
                  >
                    <Pencil size={11} />
                    Pindah ke Koreksi Akun
                  </button>
                </div>
              )}
            </div>
          )}

          {/* POLA 1: Picker Akun CoA / Charge */}
          {(!isKonfirmasi || (isNotFound && postingMode === 'charge')) && (
            <div>
              <label className="block text-xs font-semibold text-[#111827] mb-1.5">
                {!isKonfirmasi
                  ? 'Pilih Akun CoA ERP Pengganti (Wajib)'
                  : 'Pilih Akun CoA dari Sistem ERP (Wajib)'}
              </label>

              <div className="relative mb-2">
                <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#9CA3AF]" />
                <input
                  type="text"
                  value={searchCoa}
                  onChange={(e) => setSearchCoa(e.target.value)}
                  placeholder="Cari kode atau nama akun (misal: Listrik, Gaji, 7.1...)"
                  className="w-full pl-8 pr-3 py-2 text-xs bg-white border border-[#D1D5DB] rounded-md focus:outline-none focus:border-[#13294B]"
                />
              </div>

              <div className="border border-[#DCDFE4] rounded-md max-h-40 overflow-y-auto divide-y divide-[#F1F3F5] bg-white">
                {filteredCoa.length > 0 ? (
                  filteredCoa.map((item) => {
                    const selected = kodeAkunBaru === item.kode
                    return (
                      <button
                        key={item.kode}
                        type="button"
                        onClick={() => setKodeAkunBaru(item.kode)}
                        className={`w-full px-3 py-2 text-left text-xs flex items-center justify-between transition-colors ${selected
                          ? 'bg-[#EFF5FC] text-[#13294B] font-semibold'
                          : 'hover:bg-[#F9FAFB] text-[#374151]'
                          }`}
                      >
                        <div>
                          <span className="font-mono font-semibold text-[#13294B] mr-2 tabular-nums">{item.kode}</span>
                          <span>{item.nama}</span>
                        </div>
                        {selected && <Check size={14} className="text-[#13294B] shrink-0" />}
                      </button>
                    )
                  })
                ) : (
                  <div className="p-3 text-center text-xs text-[#6B7280]">
                    Tidak ada akun ERP yang cocok dengan kata kunci &ldquo;{searchCoa}&rdquo;
                  </div>
                )}
              </div>

              <div className="mt-2 flex items-center gap-2">
                <span className="text-xs text-[#6B7280] shrink-0">Kode Akun ERP:</span>
                <input
                  type="text"
                  value={kodeAkunBaru}
                  onChange={(e) => setKodeAkunBaru(e.target.value)}
                  placeholder="Pilih dari daftar atau ketik kode akun (cth: 7.1.05.01)"
                  className="flex-1 px-2.5 py-1.5 text-xs font-mono border border-[#D1D5DB] rounded-md focus:outline-none focus:border-[#13294B]"
                />
              </div>
            </div>
          )}

          {/* POLA 2: Business Partner (Vendor/Customer) & Open Invoice */}
          {isKonfirmasi && postingMode === 'invoice' && (
            <div className="space-y-3">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="text-xs font-semibold text-[#111827]">
                    1. Pilih Rekanan / Business Partner (Wajib)
                  </label>
                  <div className="inline-flex rounded border border-[#DCDFE4] bg-[#F8F9FA] p-0.5">
                    {(['all', 'customer', 'vendor'] as const).map((ft) => (
                      <button
                        key={ft}
                        type="button"
                        onClick={() => setPartnerFilter(ft)}
                        className={`px-2 py-0.5 text-[11px] font-medium rounded transition-colors ${partnerFilter === ft
                          ? 'bg-white text-[#111827] shadow-xs'
                          : 'text-[#6B7280] hover:text-[#111827]'
                          }`}
                      >
                        {ft === 'all' ? 'Semua' : ft === 'customer' ? 'Customer' : 'Vendor'}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="relative mb-2">
                  <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#9CA3AF]" />
                  <input
                    type="text"
                    value={searchPartner}
                    onChange={(e) => setSearchPartner(e.target.value)}
                    placeholder="Cari nama Vendor / Customer di ERP..."
                    className="w-full pl-8 pr-3 py-2 text-xs bg-white border border-[#D1D5DB] rounded-md focus:outline-none focus:border-[#13294B]"
                  />
                </div>

                <div className="border border-[#DCDFE4] rounded-md max-h-36 overflow-y-auto divide-y divide-[#F1F3F5] bg-white">
                  {loadingPartners ? (
                    <div className="p-4 flex items-center justify-center gap-2 text-xs text-[#6B7280]">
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
                          className={`w-full px-3 py-2 text-left text-xs flex items-center justify-between gap-2 transition-colors ${isSel ? 'bg-[#EFF5FC] text-[#13294B] font-semibold' : 'hover:bg-[#F9FAFB] text-[#374151]'
                            }`}
                        >
                          <div className="truncate">
                            <span>{p.name}</span>
                            {p.code && <span className="ml-1.5 text-[11px] font-mono text-[#6B7280]">({p.code})</span>}
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            {p.is_customer && (
                              <span className="px-1.5 py-0.5 text-[10px] font-medium rounded bg-[#ECF7F2] text-[#0F6E4A] border border-[#BFE5D4]">
                                Customer
                              </span>
                            )}
                            {p.is_vendor && (
                              <span className="px-1.5 py-0.5 text-[10px] font-medium rounded bg-[#FEF9EC] text-[#9A5B13] border border-[#F4D9A0]">
                                Vendor
                              </span>
                            )}
                            {isSel && <Check size={14} className="text-[#13294B]" />}
                          </div>
                        </button>
                      )
                    })
                  ) : (
                    <div className="p-3 text-center text-xs text-[#6B7280]">
                      Rekanan tidak ditemukan untuk kata kunci &ldquo;{searchPartner}&rdquo;
                    </div>
                  )}
                </div>
              </div>

              {selectedPartner && (
                <div>
                  <div className="flex items-center justify-between mb-1.5">
                    <label className="text-xs font-semibold text-[#111827]">
                      2. Pilih Open Invoice ({selectedPartner.name})
                    </label>
                    {erpModeInfo && (
                      <span
                        className={`text-[10px] font-mono px-2 py-0.5 rounded border font-medium ${erpModeInfo === 'LIVE'
                          ? 'bg-[#ECF7F2] text-[#0F6E4A] border-[#BFE5D4]'
                          : 'bg-[#F3F4F6] text-[#6B7280] border-[#D1D5DB]'
                          }`}
                      >
                        ERP: {erpModeInfo}
                      </span>
                    )}
                  </div>

                  <div className="border border-[#DCDFE4] rounded-md max-h-40 overflow-y-auto divide-y divide-[#F1F3F5] bg-white">
                    {loadingInvoices ? (
                      <div className="p-4 flex items-center justify-center gap-2 text-xs text-[#6B7280]">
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
                              onClick={() => {
                                setSelectedInvoice(inv)
                                setUseUnapplied(false)
                              }}
                              className={`w-full px-3 py-2.5 text-left text-xs flex items-center justify-between gap-2 transition-colors ${isSel ? 'bg-[#ECF7F2] text-[#0F6E4A] font-semibold' : 'hover:bg-[#F9FAFB] text-[#374151]'
                                }`}
                            >
                              <div>
                                <div className="flex items-center gap-1.5">
                                  <span className="font-mono font-semibold">{inv.invoice_no}</span>
                                  <span
                                    className={`px-1.5 py-0.2 rounded text-[10px] font-semibold border ${inv.type === 'AR'
                                      ? 'bg-[#ECF7F2] text-[#0F6E4A] border-[#BFE5D4]'
                                      : 'bg-[#FEF9EC] text-[#9A5B13] border-[#F4D9A0]'
                                      }`}
                                  >
                                    {inv.type}
                                  </span>
                                  {exactNominal && (
                                    <span className="px-1.5 py-0.2 rounded text-[10px] font-medium bg-[#EFF5FC] text-[#1D4E89] border border-[#C5DCF5]">
                                      Nominal Cocok
                                    </span>
                                  )}
                                </div>
                                <div className="text-[11px] text-[#6B7280] mt-0.5 font-mono">
                                  {inv.date_invoiced ? `Tgl: ${inv.date_invoiced}` : ''}
                                  {inv.due_date ? ` • Jatuh Tempo: ${inv.due_date}` : ''}
                                </div>
                              </div>
                              <div className="text-right shrink-0 flex items-center gap-2">
                                <span className="font-mono font-semibold tabular-nums text-[#111827]">
                                  Rp {formatCurrency(inv.open_amt)}
                                </span>
                                {isSel && <Check size={14} className="text-[#0F6E4A]" />}
                              </div>
                            </button>
                          )
                        })}

                        {isCredit && (
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedInvoice(null)
                              setUseUnapplied(true)
                            }}
                            className={`w-full px-3 py-2 text-left text-xs flex items-center justify-between transition-colors ${useUnapplied ? 'bg-[#EFF5FC] text-[#13294B] font-semibold' : 'hover:bg-[#F9FAFB] text-[#4B5563]'
                              }`}
                          >
                            <div>
                              <span>Tanpa Invoice (Customer Unapplied Receipt)</span>
                              <span className="block text-[11px] text-[#6B7280] font-normal">
                                Akun CoA 1.1.05.01 — dialokasikan ke invoice belakangan di ERP
                              </span>
                            </div>
                            {useUnapplied && <Check size={14} className="text-[#13294B] shrink-0" />}
                          </button>
                        )}

                        {invoices.length === 0 && (
                          <div className="p-3 text-center text-xs text-[#6B7280] bg-[#F8F9FA]">
                            Tidak ada Open Invoice untuk <strong className="text-[#111827]">{selectedPartner.name}</strong>
                            {erpModeInfo !== 'LIVE' ? ' (ERP offline).' : '.'}{' '}
                            Pencocokan rekanan tetap dapat disimpan ke akun{' '}
                            <span className="font-mono font-semibold text-[#111827]">{isCredit ? '1.1.05.01' : '2.1.01.01'}</span>.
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
            <div className="space-y-3 bg-[#F8F9FA] border border-[#DCDFE4] rounded-md p-3.5">
              <div className="flex items-center gap-2 text-xs font-semibold text-[#111827]">
                <Landmark size={14} className="text-[#13294B]" />
                <span>Detail Transfer Antar Rekening / Setor Tunai</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[11px] font-semibold text-[#374151] mb-1">Rekening Asal</label>
                  <select
                    value={fromBankId}
                    onChange={(e) => setFromBankId(Number(e.target.value))}
                    className="w-full px-2.5 py-2 text-xs bg-white border border-[#D1D5DB] rounded-md focus:outline-none focus:border-[#13294B]"
                  >
                    {bankAccounts.map((b) => (
                      <option key={b.id} value={b.id}>{b.label}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold text-[#374151] mb-1">Rekening Tujuan</label>
                  <select
                    value={toBankId}
                    onChange={(e) => setToBankId(Number(e.target.value))}
                    className="w-full px-2.5 py-2 text-xs bg-white border border-[#D1D5DB] rounded-md focus:outline-none focus:border-[#13294B]"
                  >
                    {bankAccounts.map((b) => (
                      <option key={b.id} value={b.id}>{b.label}</option>
                    ))}
                  </select>
                </div>
              </div>

              {fromBankId === toBankId && (
                <p className="text-[11px] text-[#B42318] font-medium">
                  Rekening asal dan rekening tujuan tidak boleh sama.
                </p>
              )}

              <p className="text-[11px] text-[#6B7280]">
                Dipetakan ke akun <span className="font-mono font-semibold text-[#374151]">1.1.02.98 - Cross Account Bank</span> dan dipost melalui Bank Transfer di ERP iDempiere.
              </p>
            </div>
          )}

          {/* Link cepat pindah ke Koreksi jika mode Validasi pada pola Invoice / Transfer Bank */}
          {isKonfirmasi && !isNotFound && postingMode !== 'charge' && onSwitchToCorrect && (
            <div className="flex items-center justify-between px-3 py-2 bg-[#FEF9EC] border border-[#F4D9A0] rounded-md text-[11px] text-[#9A5B13]">
              <span>Rekomendasi pola atau akun sistem kurang sesuai?</span>
              <button
                type="button"
                onClick={onSwitchToCorrect}
                className="font-semibold hover:underline inline-flex items-center gap-1"
              >
                <Pencil size={11} />
                Pindah ke Koreksi Akun
              </button>
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-[#374151] mb-1.5">
              Catatan Audit / Referensi (opsional)
            </label>
            <textarea
              value={catatan}
              onChange={(e) => setCatatan(e.target.value)}
              placeholder="Catatan verifikasi manual..."
              rows={2}
              className="w-full px-3 py-2 text-xs bg-white border border-[#D1D5DB] rounded-md focus:outline-none focus:border-[#13294B] resize-none"
            />
          </div>
        </div>

        {/* Footer */}
        <div className="px-5 py-3.5 bg-[#F8F9FA] border-t border-[#EAECF0] flex items-center justify-end gap-2.5">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-2 text-xs font-medium text-[#374151] bg-white border border-[#D1D5DB] hover:bg-[#F3F4F6] rounded-md transition-colors"
          >
            Batal
          </button>
          <button
            type="button"
            onClick={handleSubmit}
            disabled={loading || !canSubmit}
            className={`px-4 py-2 text-xs font-medium text-white rounded-md transition-colors flex items-center gap-2 disabled:opacity-45 disabled:cursor-not-allowed ${!isKonfirmasi
              ? 'bg-[#B46914] hover:bg-[#9A5B13]'
              : isNotFound
                ? 'bg-[#13294B] hover:bg-[#0D1E38]'
                : 'bg-[#0F6E4A] hover:bg-[#0B5539]'
              }`}
          >
            {loading && <Loader2 size={13} className="animate-spin" />}
            {!isKonfirmasi
              ? 'Simpan Koreksi'
              : postingMode === 'invoice'
                ? 'Simpan & Lunasi di ERP'
                : postingMode === 'bank_transfer'
                  ? 'Simpan & Post Transfer Bank'
                  : isNotFound
                    ? 'Simpan Pencocokan ERP'
                    : 'Validasi & Konfirmasi'}
          </button>
        </div>
      </div>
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
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#111827]/45 p-4"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-lg border border-[#DCDFE4] shadow-xl w-full max-w-md overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 bg-white border-b border-[#EAECF0] flex items-start justify-between gap-4">
          <div>
            <h3 className="text-[15px] font-semibold text-[#111827]">Revisi Transaksi</h3>
            <p className="text-xs text-[#6B7280] mt-0.5">
              Buka kembali status final transaksi agar dapat dipilih dan diposting ulang.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#6B7280] hover:text-[#111827] hover:bg-[#F3F4F6] rounded transition-colors"
            aria-label="Tutup dialog"
          >
            <X size={16} />
          </button>
        </div>

        <div className="px-5 py-4 space-y-4">
          <div className="bg-[#F8F9FA] rounded-md p-3.5 space-y-1.5 border border-[#EAECF0] text-xs">
            <div className="flex justify-between gap-3">
              <span className="text-[#6B7280] shrink-0">Keterangan</span>
              <span className="font-mono font-medium text-[#111827] text-right">{transaction.keterangan}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-[#6B7280] shrink-0">Akun Saat Ini</span>
              <span className="font-mono font-semibold text-[#111827] text-right">{transaction.kode_akun}</span>
            </div>
            <div className="flex justify-between gap-3">
              <span className="text-[#6B7280] shrink-0">Nominal</span>
              <span className="font-mono font-semibold tabular-nums text-[#111827]">
                Rp {formatCurrency(transaction.mutasi)}
              </span>
            </div>
          </div>

          {transaction.erp_payment_id && (
            <div className="p-3 rounded-md bg-[#FEF9EC] border border-[#F4D9A0] border-l-4 border-l-[#B46914] text-xs text-[#9A5B13] flex items-start gap-2">
              <AlertTriangle size={15} className="shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">Void Otomatis di ERP iDempiere</p>
                <p className="text-[11px] mt-0.5 leading-relaxed">
                  Payment <span className="font-mono font-semibold">ERP #{transaction.erp_payment_id}</span> akan dibatalkan (<em>Void</em>) di ERP untuk mencegah duplikasi jurnal saat diposting ulang.
                </p>
              </div>
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-[#374151] mb-1.5">
              Alasan Revisi (opsional, dicatat ke audit log)
            </label>
            <textarea
              value={catatan}
              onChange={(e) => setCatatan(e.target.value)}
              placeholder="Misal: Salah pilih akun biaya atau perlu mengganti nomor invoice..."
              rows={2}
              className="w-full px-3 py-2 text-xs bg-white border border-[#D1D5DB] rounded-md focus:outline-none focus:border-[#13294B] resize-none"
            />
          </div>
        </div>

        <div className="px-5 py-3.5 bg-[#F8F9FA] border-t border-[#EAECF0] flex items-center justify-end gap-2.5">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-2 text-xs font-medium text-[#374151] bg-white border border-[#D1D5DB] hover:bg-[#F3F4F6] rounded-md transition-colors"
          >
            Batal
          </button>
          <button
            type="button"
            onClick={handleSubmit}
            disabled={loading}
            className="px-4 py-2 text-xs font-medium text-white bg-[#B42318] hover:bg-[#911C13] rounded-md transition-colors flex items-center gap-2 disabled:opacity-45"
          >
            {loading && <Loader2 size={13} className="animate-spin" />}
            <span>{transaction.erp_payment_id ? 'Void ERP & Buka Revisi' : 'Buka Kembali untuk Revisi'}</span>
          </button>
        </div>
      </div>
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
  const [dragActive, setDragActive] = useState(false)

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      setSelectedFile(file)
    }
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragActive(false)
    const file = e.dataTransfer.files?.[0]
    if (file && file.type === 'application/pdf') {
      setSelectedFile(file)
    }
  }

  return (
    <div className="max-w-2xl mx-auto">
      {/* Page Title */}
      <div className="pb-5 mb-6 border-b border-[#DCDFE4]">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6B7280]">
          Tahap 01 / Unggah Dokumen Bank
        </p>
        <h2 className="text-xl font-semibold text-[#111827] tracking-tight mt-1">
          Rekonsiliasi Rekening Koran
        </h2>
        <p className="text-sm text-[#4B5563] mt-1">
          Unggah berkas PDF rekening koran untuk membaca mutasi transaksi dan mencocokkannya dengan ERP.
        </p>
      </div>

      {errorMsg && (
        <div className="mb-6 p-3.5 rounded-md bg-[#FEF9EC] border border-[#F4D9A0] border-l-4 border-l-[#B46914] flex items-start gap-3">
          <AlertCircle size={17} className="text-[#9A5B13] shrink-0 mt-0.5" />
          <div className="text-xs text-[#9A5B13] leading-relaxed">
            <p className="font-semibold">Gagal Memproses Dokumen</p>
            <p className="mt-0.5">{errorMsg}</p>
          </div>
        </div>
      )}

      {/* Upload Card */}
      <div className="bg-white rounded-md border border-[#DCDFE4] overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#EAECF0] flex items-center justify-between">
          <h3 className="text-sm font-semibold text-[#111827]">Berkas Rekening Koran</h3>
          <span className="text-[11px] font-mono text-[#6B7280] bg-[#F8F9FA] px-2 py-0.5 rounded border border-[#EAECF0]">
            PDF • Digital / Scan
          </span>
        </div>

        <div className="p-5">
          <label
            className={`flex flex-col items-center justify-center w-full min-h-[220px] px-6 py-8 border border-dashed rounded-md cursor-pointer transition-colors ${dragActive
              ? 'border-[#13294B] bg-[#EFF5FC]/60'
              : selectedFile
                ? 'border-[#0F6E4A] bg-[#ECF7F2]/40'
                : 'border-[#CBD5E1] bg-[#F9FAFB] hover:border-[#94A3B8] hover:bg-[#F3F4F6]/70'
              }`}
            onDragOver={(e) => {
              e.preventDefault()
              setDragActive(true)
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={handleDrop}
          >
            {selectedFile ? (
              <div className="flex flex-col items-center text-center">
                <div className="w-11 h-11 rounded-md bg-[#ECF7F2] border border-[#BFE5D4] flex items-center justify-center mb-3 text-[#0F6E4A]">
                  <FileText size={20} />
                </div>
                <p className="text-sm font-semibold text-[#111827] break-all">{selectedFile.name}</p>
                <p className="text-xs text-[#6B7280] font-mono tabular-nums mt-1">
                  {formatFileSize(selectedFile.size)} • Siap diproses
                </p>
                <span className="mt-3 text-xs font-medium text-[#13294B] underline underline-offset-2">
                  Klik untuk mengganti berkas
                </span>
              </div>
            ) : (
              <div className="flex flex-col items-center text-center">
                <div className="w-11 h-11 rounded-md bg-white border border-[#DCDFE4] flex items-center justify-center mb-3 text-[#4B5563]">
                  <Upload size={19} />
                </div>
                <p className="text-sm font-medium text-[#111827]">
                  Pilih berkas PDF atau seret ke area ini
                </p>
                <p className="text-xs text-[#6B7280] mt-1">
                  Mendukung rekening koran bank (BCA, Mandiri, dan format tabel standar)
                </p>
              </div>
            )}
            <input type="file" accept=".pdf" className="hidden" onChange={handleFileChange} />
          </label>

          <div className="mt-5 flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
            <button
              type="button"
              onClick={() => selectedFile && onProcess(selectedFile)}
              disabled={!selectedFile}
              className="flex-1 py-2.5 px-4 bg-[#13294B] hover:bg-[#0D1E38] text-white text-sm font-medium rounded-md disabled:bg-[#E5E7EB] disabled:text-[#9CA3AF] disabled:cursor-not-allowed transition-colors flex items-center justify-center gap-2"
            >
              <span>Ekstrak & Analisis Dokumen</span>
              <ArrowRight size={15} />
            </button>

            <button
              type="button"
              onClick={onDemo}
              className="py-2.5 px-4 bg-white border border-[#D1D5DB] hover:bg-[#F9FAFB] hover:border-[#9CA3AF] text-[#374151] text-sm font-medium rounded-md transition-colors flex items-center justify-center gap-2 whitespace-nowrap"
            >
              <span>Gunakan Data Simulasi</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

// ---- Processing View ----
function ProcessingPage({ fileName, stageText }: { fileName: string; stageText?: string }) {
  return (
    <div className="max-w-lg mx-auto mt-10 bg-white rounded-md border border-[#DCDFE4] overflow-hidden">
      <div className="px-5 py-4 border-b border-[#EAECF0] flex items-center gap-3">
        <Loader2 size={18} className="text-[#13294B] animate-spin shrink-0" />
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-[#111827]">
            {stageText || 'Memproses Dokumen Rekening Koran'}
          </h2>
          <p className="text-xs font-mono text-[#6B7280] truncate mt-0.5">{fileName}</p>
        </div>
      </div>

      <div className="p-5 space-y-3 text-xs">
        {[
          { step: '01', label: 'Ekstraksi struktur tabel transaksi PDF' },
          { step: '02', label: 'Normalisasi keterangan & kalkulasi skor NLP (0,72)' },
          { step: '03', label: 'Evaluasi aturan Forward Chaining & pencocokan ERP' },
        ].map((item) => (
          <div
            key={item.step}
            className="flex items-center justify-between py-2 px-3 rounded bg-[#F8F9FA] border border-[#EAECF0]"
          >
            <div className="flex items-center gap-2.5">
              <span className="font-mono text-[11px] font-semibold text-[#6B7280]">{item.step}</span>
              <span className="text-[#374151] font-medium">{item.label}</span>
            </div>
            <span className="text-[11px] text-[#6B7280]">Berjalan...</span>
          </div>
        ))}
        <p className="text-[11px] text-[#6B7280] pt-1">
          Mohon tunggu hingga seluruh baris mutasi selesai diekstrak dan diklasifikasikan.
        </p>
      </div>
    </div>
  )
}

// ---- Page 2: Preview Hasil Ekstraksi Tabel & Confidence Score NLP ----
function NlpPreviewPage({
  results,
  fileName,
  hasEditedKeterangan,
  onUpdateKeterangan,
  onContinueToErp,
  isReprocessing,
}: {
  results: TransactionResult[]
  fileName: string
  hasEditedKeterangan: boolean
  onUpdateKeterangan: (id: string, newKet: string) => void
  onContinueToErp: () => void
  isReprocessing: boolean
}) {
  const navigate = useNavigate()
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editValue, setEditValue] = useState('')
  const [confFilter, setConfFilter] = useState<'all' | 'high' | 'low'>('all')
  const [searchQuery, setSearchQuery] = useState('')

  useEffect(() => {
    if (results.length === 0) {
      navigate('/', { replace: true })
    }
  }, [results, navigate])

  const highConfCount = results.filter(r => r.conf >= NLP_THRESHOLD).length
  const lowConfCount = results.length - highConfCount
  const highPct = results.length > 0 ? Math.round((highConfCount / results.length) * 100) : 0
  const lowPct = results.length > 0 ? 100 - highPct : 0

  const filteredRows = useMemo(() => {
    return results.filter((row) => {
      if (confFilter === 'high' && row.conf < NLP_THRESHOLD) return false
      if (confFilter === 'low' && row.conf >= NLP_THRESHOLD) return false
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase()
        const matchKet = row.keterangan.toLowerCase().includes(q)
        const matchClean = (row.teks_bersih || '').toLowerCase().includes(q)
        const matchKat = (row.kategori_nlp || '').toLowerCase().includes(q)
        return matchKet || matchClean || matchKat
      }
      return true
    })
  }, [results, confFilter, searchQuery])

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
    <div>
      {/* Page Header + Primary Action */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 pb-5 mb-5 border-b border-[#DCDFE4]">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6B7280]">
            Tahap 02 / Verifikasi Ekstraksi & NLP
          </p>
          <h2 className="text-xl font-semibold text-[#111827] tracking-tight mt-1">
            Hasil Ekstraksi Tabel & Klasifikasi NLP
          </h2>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[#6B7280] mt-1.5">
            <span className="inline-flex items-center gap-1.5 font-mono text-[#374151]">
              <FileText size={13} />
              {fileName}
            </span>
            <span className="text-[#D1D5DB]">|</span>
            <span className="tabular-nums">{results.length} baris transaksi</span>
            <span className="text-[#D1D5DB]">|</span>
            <span>Ambang batas confidence: <strong className="font-mono text-[#374151]">0,72</strong></span>
          </div>
        </div>

        <div className="flex flex-col items-start md:items-end gap-1.5 shrink-0">
          <button
            type="button"
            onClick={onContinueToErp}
            disabled={isReprocessing}
            className="px-4 py-2.5 bg-[#13294B] hover:bg-[#0D1E38] text-white text-sm font-medium rounded-md transition-colors flex items-center gap-2 disabled:opacity-60"
          >
            {isReprocessing ? (
              <>
                <Loader2 size={15} className="animate-spin" />
                <span>Menjalankan Forward Chaining...</span>
              </>
            ) : (
              <>
                <span>Lanjutkan ke Rekonsiliasi ERP</span>
              </>
            )}
          </button>
          {hasEditedKeterangan && (
            <span className="text-[11px] text-[#9A5B13]">
              Terdapat perubahan keterangan — akan diklasifikasi ulang saat melanjutkan.
            </span>
          )}
        </div>
      </div>

      {/* Unified Summary Strip */}
      <div className="bg-white rounded-md border border-[#DCDFE4] mb-5 overflow-hidden">
        <div className="grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-[#EAECF0]">
          <div className="p-4">
            <p className="text-xs font-medium text-[#6B7280]">Total Transaksi Terekstrak</p>
            <p className="text-2xl font-semibold text-[#111827] tabular-nums mt-1">{results.length}</p>
            <p className="text-[11px] text-[#6B7280] mt-0.5">Kolom standar: Tanggal, Keterangan, Debit, Kredit, Saldo</p>
          </div>

          <div className="p-4">
            <div className="flex items-center justify-between">
              <p className="text-xs font-medium text-[#0F6E4A]">Confidence ≥ 0,72 (Valid)</p>
              <span className="text-xs font-mono tabular-nums text-[#0F6E4A]">{highPct}%</span>
            </div>
            <p className="text-2xl font-semibold text-[#0F6E4A] tabular-nums mt-1">{highConfCount}</p>
            <p className="text-[11px] text-[#6B7280] mt-0.5">Siap dicocokkan otomatis ke ERP (Auto Match / Not Found)</p>
          </div>

          <div className="p-4">
            <div className="flex items-center justify-between">
              <p className="text-xs font-medium text-[#9A5B13]">Confidence &lt; 0,72 (Perlu Tinjauan)</p>
              <span className="text-xs font-mono tabular-nums text-[#9A5B13]">{lowPct}%</span>
            </div>
            <p className="text-2xl font-semibold text-[#9A5B13] tabular-nums mt-1">{lowConfCount}</p>
            <p className="text-[11px] text-[#6B7280] mt-0.5">Ditelusuri melalui Forward Chaining KB (Suggestion / Not Found)</p>
          </div>
        </div>
      </div>

      {/* Table Card */}
      <div className="bg-white rounded-md border border-[#DCDFE4] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#EAECF0] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3 flex-wrap">
            <div className="inline-flex items-center gap-1 rounded-md border border-[#D1D5DB] bg-[#F3F4F6] p-1">
              {[
                {
                  id: 'all' as const,
                  label: `Semua (${results.length})`,
                  activeClass: 'bg-[#13294B] text-white shadow-xs',
                },
                {
                  id: 'high' as const,
                  label: `Valid (${highConfCount})`,
                  activeClass: 'bg-[#0F6E4A] text-white shadow-xs',
                },
                {
                  id: 'low' as const,
                  label: `Ragu (${lowConfCount})`,
                  activeClass: 'bg-[#9A5B13] text-white shadow-xs',
                },
              ].map((tab) => {
                const isActive = confFilter === tab.id
                return (
                  <button
                    key={tab.id}
                    type="button"
                    aria-pressed={isActive}
                    onClick={() => setConfFilter(tab.id)}
                    className={`px-3 py-1 text-xs rounded transition-colors ${isActive
                      ? `${tab.activeClass} font-semibold`
                      : 'font-medium text-[#4B5563] hover:text-[#111827] hover:bg-white/70'
                      }`}
                  >
                    {tab.label}
                  </button>
                )
              })}
            </div>
            <span className="text-[11px] text-[#6B7280] hidden lg:inline">
              Klik ikon pensil pada baris untuk memperbaiki teks keterangan sebelum pencocokan ERP.
            </span>
          </div>

          <div className="relative w-full sm:w-64">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#9CA3AF]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Cari keterangan atau kategori..."
              className="w-full pl-8 pr-3 py-1.5 text-xs bg-white border border-[#D1D5DB] rounded-md focus:outline-none focus:border-[#13294B]"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-[#F8F9FA] border-b border-[#DCDFE4]">
                <th className="px-3.5 py-2.5 text-left text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Tanggal</th>
                <th className="px-3.5 py-2.5 text-left text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Keterangan</th>
                <th className="px-3.5 py-2.5 text-right text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Debit (Rp)</th>
                <th className="px-3.5 py-2.5 text-right text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Kredit (Rp)</th>
                <th className="px-3.5 py-2.5 text-right text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Saldo (Rp)</th>
                <th className="px-3.5 py-2.5 text-center text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Prediksi Kategori NLP</th>
                <th className="px-3.5 py-2.5 text-center text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider whitespace-nowrap">Skor (≥0,72)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EAECF0]">
              {filteredRows.map((row) => (
                <tr
                  key={row.id}
                  className="transition-colors hover:bg-[#F9FAFB]"
                >
                  <td className="px-3.5 py-2.5 text-[#4B5563] whitespace-nowrap font-mono tabular-nums">
                    {row.tanggal}
                  </td>
                  <td className="px-3.5 py-2.5 max-w-[360px]">
                    {editingId === row.id ? (
                      <div className="flex items-center gap-1.5">
                        <input
                          type="text"
                          value={editValue}
                          onChange={(e) => setEditValue(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') saveEdit(row.id)
                            if (e.key === 'Escape') setEditingId(null)
                          }}
                          className="w-full px-2 py-1 text-xs font-mono border border-[#13294B] rounded focus:outline-none"
                          autoFocus
                        />
                        <button
                          type="button"
                          onClick={() => saveEdit(row.id)}
                          className="p-1 bg-[#0F6E4A] text-white rounded hover:bg-[#0B5539]"
                          title="Simpan"
                        >
                          <Check size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="p-1 bg-[#E5E7EB] text-[#374151] rounded hover:bg-[#D1D5DB]"
                          title="Batal"
                        >
                          <X size={13} />
                        </button>
                      </div>
                    ) : (
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="font-mono text-[#111827] leading-snug">{row.keterangan}</div>
                          {row.teks_bersih && (
                            <div className="text-[11px] text-[#6B7280] mt-0.5">
                              Kamus: <span className="font-mono text-[#4B5563]">{row.teks_bersih}</span>
                            </div>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => startEdit(row)}
                          className="p-1 text-[#9CA3AF] hover:text-[#13294B] hover:bg-[#EFF5FC] rounded transition-colors shrink-0"
                          title="Perbaiki teks keterangan mengacu rekening koran asli"
                        >
                          <Pencil size={12} />
                        </button>
                      </div>
                    )}
                  </td>
                  <td className="px-3.5 py-2.5 text-right font-mono tabular-nums whitespace-nowrap text-[#B42318]">
                    {row.debit > 0 ? formatCurrency(row.debit) : '—'}
                  </td>
                  <td className="px-3.5 py-2.5 text-right font-mono tabular-nums whitespace-nowrap text-[#0F6E4A]">
                    {row.kredit > 0 ? formatCurrency(row.kredit) : '—'}
                  </td>
                  <td className="px-3.5 py-2.5 text-right font-mono tabular-nums whitespace-nowrap text-[#374151]">
                    {row.saldo > 0 ? formatCurrency(row.saldo) : '—'}
                  </td>
                  <td className="px-3.5 py-2.5 text-center">
                    <span className="inline-block px-2 py-0.5 rounded bg-[#F3F4F6] text-[#374151] border border-[#E5E7EB] font-mono text-[11px]">
                      {row.kategori_nlp || '—'}
                    </span>
                  </td>
                  <td className="px-3.5 py-2.5 text-center whitespace-nowrap">
                    <ConfidenceBadge conf={row.conf} threshold={row.threshold} />
                  </td>
                </tr>
              ))}
              {filteredRows.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-xs text-[#6B7280]">
                    Tidak ada transaksi yang sesuai dengan filter saat ini.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

// ---- Page 3: Dashboard Hasil Pencocokan Forward Chaining ERP ----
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
  const [searchQuery, setSearchQuery] = useState('')

  useEffect(() => {
    if (results.length === 0) {
      navigate('/', { replace: true })
      return
    }
    onRefreshStats()
  }, [])

  const localStats = useMemo(() => ({
    auto_match: results.filter(r => r.status === 'auto_match').length,
    suggestion: results.filter(r => r.status === 'suggestion').length,
    not_found: results.filter(r => r.status === 'not_found').length,
    confirmed: results.filter(r => r.status === 'confirmed').length,
    rejected: results.filter(r => r.status === 'rejected').length,
    totalDebit: results.reduce((acc, r) => acc + (r.debit || 0), 0),
    totalKredit: results.reduce((acc, r) => acc + (r.kredit || 0), 0),
  }), [results])

  const coverageRatio = results.length > 0
    ? (localStats.auto_match + localStats.confirmed) / results.length
    : (liveStats?.coverage || 0)

  const filteredResults = useMemo(() => {
    return results.filter((r) => {
      if (filterStatus !== 'all' && r.status !== filterStatus) return false
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase()
        return (
          r.keterangan.toLowerCase().includes(q) ||
          r.kode_akun.toLowerCase().includes(q) ||
          r.nama_akun.toLowerCase().includes(q) ||
          (r.nama_pihak || '').toLowerCase().includes(q) ||
          (r.invoice_no || '').toLowerCase().includes(q)
        )
      }
      return true
    })
  }, [results, filterStatus, searchQuery])

  const canAct = (status: string) => !['confirmed', 'rejected'].includes(status)

  const statusMetrics = [
    {
      key: 'auto_match' as const,
      label: 'Auto Match',
      sub: 'NLP ≥ 0,72 & Cocok ERP',
      count: localStats.auto_match,
      accent: 'border-t-[#0F6E4A]',
      numColor: 'text-[#0F6E4A]',
    },
    {
      key: 'suggestion' as const,
      label: 'Suggestion',
      sub: 'NLP < 0,72 & Cocok KB',
      count: localStats.suggestion,
      accent: 'border-t-[#B46914]',
      numColor: 'text-[#9A5B13]',
    },
    {
      key: 'not_found' as const,
      label: 'Not Found',
      sub: 'Belum Ditemukan di ERP',
      count: localStats.not_found,
      accent: 'border-t-[#C42B1C]',
      numColor: 'text-[#B42318]',
    },
    {
      key: 'confirmed' as const,
      label: 'Dikonfirmasi',
      sub: 'Validasi Manual Selesai',
      count: localStats.confirmed,
      accent: 'border-t-[#1D4E89]',
      numColor: 'text-[#1D4E89]',
    },
    {
      key: 'rejected' as const,
      label: 'Dikoreksi',
      sub: 'Feedback Loop KB',
      count: localStats.rejected,
      accent: 'border-t-[#6B7280]',
      numColor: 'text-[#374151]',
    },
  ]

  return (
    <div>
      {/* Page Header */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 pb-5 mb-5 border-b border-[#DCDFE4]">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6B7280]">
            Tahap 03 / Rekonsiliasi ERP iDempiere
          </p>
          <h2 className="text-xl font-semibold text-[#111827] tracking-tight mt-1">
            Dashboard Rekonsiliasi Transaksi
          </h2>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[#6B7280] mt-1.5">
            <span className="inline-flex items-center gap-1.5 font-mono text-[#374151]">
              <FileText size={13} />
              {fileName}
            </span>
            <span className="text-[#D1D5DB]">|</span>
            <span className="tabular-nums">{results.length} transaksi</span>
            <span className="text-[#D1D5DB]">|</span>
            <span className="tabular-nums">
              Debit: <strong className="font-mono text-[#B42318]">Rp {formatCurrency(localStats.totalDebit)}</strong>
            </span>
            <span className="text-[#D1D5DB]">|</span>
            <span className="tabular-nums">
              Kredit: <strong className="font-mono text-[#0F6E4A]">Rp {formatCurrency(localStats.totalKredit)}</strong>
            </span>
          </div>
        </div>

        <button
          type="button"
          onClick={onBackToPreview}
          className="self-start md:self-auto px-3.5 py-2 text-xs font-medium text-[#374151] bg-white border border-[#D1D5DB] hover:bg-[#F9FAFB] rounded-md transition-colors inline-flex items-center gap-1.5"
        >
          <ArrowLeft size={13} />
          <span>Kembali ke Ekstraksi & NLP</span>
        </button>
      </div>

      {/* Notifikasi hasil konfirmasi / posting ERP */}
      {actionNotice && (
        <div
          className={`mb-5 px-4 py-3 rounded-md border border-l-4 flex items-center justify-between gap-3 text-xs ${actionNotice.type === 'success'
            ? 'bg-[#ECF7F2] border-[#BFE5D4] border-l-[#0F6E4A] text-[#0F6E4A]'
            : 'bg-[#EFF5FC] border-[#C5DCF5] border-l-[#1D4E89] text-[#1D4E89]'
            }`}
        >
          <div className="flex items-center gap-2 font-medium">
            {actionNotice.type === 'success' ? (
              <CheckCircle2 size={15} className="shrink-0" />
            ) : (
              <AlertCircle size={15} className="shrink-0" />
            )}
            <span>{actionNotice.message}</span>
          </div>
          <button
            type="button"
            onClick={onClearNotice}
            className="p-1 hover:bg-black/5 rounded"
            aria-label="Tutup notifikasi"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {/* Unified KPI Strip + Coverage Bar */}
      <div className="bg-white rounded-md border border-[#DCDFE4] mb-5 overflow-hidden">
        <div className="px-4 py-2.5 bg-[#F8F9FA] border-b border-[#EAECF0] flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <span className="text-xs font-semibold text-[#374151]">
            Ringkasan Status Rekonsiliasi <span className="font-normal text-[#6B7280]">(klik kategori untuk menyaring tabel)</span>
          </span>
          <div className="flex items-center gap-2.5 text-xs">
            <span className="text-[#6B7280]">Coverage Tervalidasi</span>
            <div className="w-28 h-1.5 bg-[#E5E7EB] rounded-full overflow-hidden">
              <div
                className="h-full bg-[#0F6E4A] transition-all duration-300"
                style={{ width: `${Math.min(100, coverageRatio * 100)}%` }}
              />
            </div>
            <span className="font-mono font-semibold tabular-nums text-[#0F6E4A]">
              {(coverageRatio * 100).toFixed(1)}%
            </span>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-[#EAECF0]">
          {statusMetrics.map((s) => {
            const active = filterStatus === s.key
            return (
              <button
                key={s.key}
                type="button"
                onClick={() => setFilterStatus(active ? 'all' : s.key)}
                className={`text-left px-4 py-3.5 transition-colors border-t-2 ${active
                  ? `${s.accent} bg-[#F8FAFC]`
                  : 'border-t-transparent hover:bg-[#F9FAFB]'
                  }`}
              >
                <div className="text-xs font-semibold text-[#374151]">{s.label}</div>
                <p className={`text-2xl font-semibold tabular-nums mt-1 ${s.numColor}`}>{s.count}</p>
                <p className="text-[11px] text-[#6B7280] mt-0.5 truncate">{s.sub}</p>
              </button>
            )
          })}
        </div>
      </div>

      {/* Main Reconciliation Table */}
      <div className="bg-white rounded-md border border-[#DCDFE4] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#EAECF0] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 flex-wrap">
            <h3 className="text-sm font-semibold text-[#111827]">Detail Transaksi & Pemetaan CoA ERP</h3>
            {filterStatus !== 'all' && (
              <button
                type="button"
                onClick={() => setFilterStatus('all')}
                className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded bg-[#EFF5FC] text-[#1D4E89] border border-[#C5DCF5] hover:bg-[#E0ECF9] font-medium"
              >
                <span>Filter: {filterStatus.replace('_', ' ')}</span>
                <X size={11} />
              </button>
            )}
          </div>

          <div className="flex items-center gap-3">
            <div className="relative w-full sm:w-64">
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[#9CA3AF]" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Cari keterangan, CoA, pihak, faktur..."
                className="w-full pl-8 pr-3 py-1.5 text-xs bg-white border border-[#D1D5DB] rounded-md focus:outline-none focus:border-[#13294B]"
              />
            </div>
            <span className="text-[11px] text-[#6B7280] whitespace-nowrap tabular-nums hidden md:inline">
              {filteredResults.length} / {results.length} baris
            </span>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-[#F8F9FA] border-b border-[#DCDFE4]">
                <th className="px-3 py-2.5 text-left text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Tanggal</th>
                <th className="px-3 py-2.5 text-left text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Keterangan & Pihak</th>
                <th className="px-3 py-2.5 text-right text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Debit (Rp)</th>
                <th className="px-3 py-2.5 text-right text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Kredit (Rp)</th>
                <th className="px-3 py-2.5 text-right text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Saldo (Rp)</th>
                <th className="px-3 py-2.5 text-center text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">NLP</th>
                <th className="px-3 py-2.5 text-left text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Akun CoA ERP</th>
                <th className="px-3 py-2.5 text-center text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Status</th>
                <th className="px-3 py-2.5 text-left text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Metode</th>
                <th className="px-3 py-2.5 text-center text-[11px] font-semibold text-[#4B5563] uppercase tracking-wider">Aksi</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EAECF0]">
              {filteredResults.map((row, i) => (
                <tr
                  key={row.id || i}
                  className="transition-colors hover:bg-[#F9FAFB]"
                >
                  <td className="px-3 py-2.5 text-[#4B5563] whitespace-nowrap font-mono tabular-nums">
                    {row.tanggal}
                  </td>
                  <td className="px-3 py-2.5 max-w-[260px]">
                    <span className="font-mono text-[#111827] line-clamp-2 leading-snug">{row.keterangan}</span>
                    {(row.nama_pihak || row.invoice_no) && (
                      <div className="flex flex-wrap items-center gap-1.5 mt-1">
                        {row.nama_pihak && (
                          <span className="text-[11px] text-[#1D4E89] font-medium">{row.nama_pihak}</span>
                        )}
                        {row.invoice_no && (
                          <span className="inline-flex items-center gap-1 px-1.5 py-0.2 rounded text-[10px] font-mono font-medium bg-[#ECF7F2] text-[#0F6E4A] border border-[#BFE5D4]">
                            <Receipt size={10} />
                            {row.invoice_no} (Lunas)
                          </span>
                        )}
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums whitespace-nowrap text-[#B42318]">
                    {row.debit > 0 ? formatCurrency(row.debit) : '—'}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums whitespace-nowrap text-[#0F6E4A]">
                    {row.kredit > 0 ? formatCurrency(row.kredit) : '—'}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono tabular-nums whitespace-nowrap text-[#4B5563]">
                    {row.saldo > 0 ? formatCurrency(row.saldo) : '—'}
                  </td>
                  <td className="px-3 py-2.5 text-center whitespace-nowrap">
                    <ConfidenceBadge conf={row.conf} threshold={row.threshold} />
                  </td>
                  <td className="px-3 py-2.5">
                    {row.status === 'not_found' ? (
                      <div>
                        <div className="font-medium text-[#B42318]">Belum Ada di ERP</div>
                        <div className="text-[11px] text-[#6B7280]">
                          {row.kategori_nlp ? `NLP: ${row.kategori_nlp}` : 'Perlu pencocokan manual'}
                        </div>
                      </div>
                    ) : (
                      <div>
                        <div className="font-semibold text-[#111827] font-mono tabular-nums">{row.kode_akun}</div>
                        <div className="text-[11px] text-[#6B7280]">{row.nama_akun}</div>
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-center whitespace-nowrap">
                    <StatusBadge status={row.status} />
                  </td>
                  <td className="px-3 py-2.5 text-[#6B7280] max-w-[170px] truncate" title={row.metode}>
                    {row.metode}
                  </td>
                  <td className="px-3 py-2.5 text-center whitespace-nowrap">
                    {canAct(row.status) ? (
                      row.status === 'not_found' ? (
                        <button
                          type="button"
                          onClick={() => onConfirm(row)}
                          title="Cari & Cocokkan Manual dengan Sistem ERP"
                          className="px-2.5 py-1 rounded text-[11px] font-medium bg-white text-[#13294B] border border-[#13294B] hover:bg-[#13294B] hover:text-white transition-colors inline-flex items-center gap-1"
                        >
                          <Search size={11} />
                          <span>Cocokkan</span>
                        </button>
                      ) : (
                        <div className="inline-flex items-center justify-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => onConfirm(row)}
                            title="Validasi / Konfirmasi ke ERP"
                            className="px-2 py-1 rounded text-[11px] font-medium text-[#0F6E4A] bg-[#ECF7F2] hover:bg-[#DCF0E6] border border-[#BFE5D4] transition-colors inline-flex items-center gap-1"
                          >
                            <Check size={12} />
                            <span>Validasi</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => onReject(row)}
                            title="Koreksi Akun ERP"
                            className="p-1.5 rounded text-[#6B7280] bg-white hover:bg-[#F3F4F6] hover:text-[#111827] border border-[#D1D5DB] transition-colors"
                          >
                            <Pencil size={12} />
                          </button>
                        </div>
                      )
                    ) : (
                      <div className="inline-flex flex-col items-center gap-1">
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => onRevise(row)}
                            title="Revisi / Batalkan (Void ERP jika sudah terposting)"
                            className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium text-[#B42318] bg-white hover:bg-[#FEF3F2] border border-[#FECDCA] transition-colors"
                          >
                            <RotateCcw size={11} />
                            <span>Revisi</span>
                          </button>
                        </div>
                        {row.erp_payment_id && (
                          <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-[#F8F9FA] text-[#374151] border border-[#DCDFE4]">
                            ERP #{row.erp_payment_id}
                          </span>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
              {filteredResults.length === 0 && (
                <tr>
                  <td colSpan={10} className="px-4 py-8 text-center text-xs text-[#6B7280]">
                    Tidak ada transaksi yang sesuai dengan filter atau kata kunci pencarian.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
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
    fetch(`${API_BASE}/coa`)
      .then(r => (r.ok ? r.json() : null))
      .then(data => {
        if (data && Array.isArray(data.coa)) {
          setCoaList(data.coa)
        }
      })
      .catch(() => { })

    fetch(`${API_BASE}/erp/bank-accounts`)
      .then(r => (r.ok ? r.json() : null))
      .then(data => {
        if (data && Array.isArray(data.bank_accounts) && data.bank_accounts.length > 0) {
          setBankAccounts(data.bank_accounts)
        }
      })
      .catch(() => { })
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
          errorText = (await resp.text()) || errorText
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
    setResults(prev => prev.map(r => (r.id === id ? { ...r, keterangan: newKet } : r)))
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
        setResults(prev =>
          prev.map(r => {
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
          })
        )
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
        setResults(prev =>
          prev.map(r => {
            if (r.id === reviseTransaction.id) {
              return {
                ...r,
                status: mapStatus(String(data.status || 'suggestion')),
                erp_posted: false,
                erp_payment_id: null,
              }
            }
            return r
          })
        )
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
    <div className="min-h-screen bg-[#F4F5F7] text-[#111827] flex flex-col">
      {/* Top Application Bar */}
      <header className="sticky top-0 z-40 bg-white border-b border-[#DCDFE4]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-14 flex items-center justify-between gap-4">
          {/* Brand */}
          <button
            type="button"
            onClick={handleReset}
            className="flex items-center gap-2.5 shrink-0 text-left focus:outline-none"
          >
            <span className="text-[16px] font-bold text-[#13294B] tracking-tight">SiRekon</span>
            <span className="hidden sm:block h-4 w-px bg-[#DCDFE4]" />
            <span className="hidden sm:inline text-xs text-[#6B7280] whitespace-nowrap">Rekonsiliasi Bank</span>
          </button>

          {/* Workflow Steps */}
          <StepIndicator currentStep={currentStep} />

          {/* Right Actions */}
          <div className="flex items-center gap-3 shrink-0">
            <div className="hidden lg:flex items-center gap-1.5 text-xs text-[#4B5563]">
              <User size={14} className="text-[#6B7280]" />
              <span>Staf Keuangan</span>
            </div>
            {(currentStep === 'result' || currentStep === 'preview_nlp') && (
              <button
                type="button"
                onClick={handleReset}
                className="px-3 py-1.5 rounded-md text-xs font-medium text-[#374151] bg-white border border-[#D1D5DB] hover:bg-[#F9FAFB] hover:border-[#9CA3AF] whitespace-nowrap transition-colors"
              >
                Unggah PDF Baru
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-6 py-7">
        <Routes location={location}>
          <Route
            path="/"
            element={
              <UploadPage
                onProcess={handleProcess}
                onDemo={handleDemo}
                errorMsg={errorMsg}
              />
            }
          />
          <Route path="/proses" element={<ProcessingPage fileName={fileName} />} />
          <Route
            path="/preview-nlp"
            element={
              <NlpPreviewPage
                results={results}
                fileName={fileName}
                hasEditedKeterangan={hasEditedKeterangan}
                onUpdateKeterangan={handleUpdateKeterangan}
                onContinueToErp={handleContinueToErp}
                isReprocessing={isReprocessing}
              />
            }
          />
          <Route
            path="/hasil"
            element={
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
            }
          />
        </Routes>
      </main>

      {/* Modals */}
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
    </div>
  )
}

export default App
