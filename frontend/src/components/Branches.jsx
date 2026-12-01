import { useEffect, useState } from 'react'
import { toast } from 'react-hot-toast'
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome'
import { faBuilding, faPlus, faPen, faStar, faPowerOff, faArrowRightToBracket } from '@fortawesome/free-solid-svg-icons'
import { fetchBranches, createBranch, updateBranch, getBranchId, setBranchId } from '../api'
import Modal from './ui/Modal'
import { Input } from './ui/Field'
import Badge from './ui/Badge'
import DataTable, { RowActions } from './ui/DataTable'

const emptyForm = { name: '', city: '', address: '', phone: '' }

/** Filiallar — bosh admin yangi filial ochadi, tahrirlaydi, asosiy/nofaol qiladi.
 *  Filial admini faqat o'z filiali ma'lumotini ko'radi. */
export default function Branches({ currentUser }) {
  const isGlobal = currentUser ? currentUser.branch_id == null : false
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [modal, setModal] = useState(null)   // null | 'create' | branch obyekti
  const [form, setForm] = useState(emptyForm)
  const [saving, setSaving] = useState(false)

  async function load() {
    setLoading(true)
    try { setRows(await fetchBranches()) }
    catch (e) { toast.error(e.message || 'Filiallar yuklanmadi') }
    finally { setLoading(false) }
  }
  useEffect(() => { load() }, [])

  function openCreate() { setForm(emptyForm); setModal('create') }
  function openEdit(b) {
    setForm({ name: b.name, city: b.city || '', address: b.address || '', phone: b.phone || '' })
    setModal(b)
  }

  async function save() {
    if (form.name.trim().length < 2) { toast.error('Filial nomini kiriting'); return }
    setSaving(true)
    try {
      if (modal === 'create') {
        const b = await createBranch(form)
        toast.success(`"${b.name}" filiali ochildi — kassa va onlayn hisob avtomatik yaratildi`)
      } else {
        await updateBranch(modal.id, form)
        toast.success('Saqlandi')
      }
      setModal(null)
      load()
      window.dispatchEvent(new CustomEvent('branches-updated'))
    } catch (e) { toast.error(e.message || 'Xato') }
    finally { setSaving(false) }
  }

  async function patch(b, payload, okMsg) {
    try { await updateBranch(b.id, payload); toast.success(okMsg); load(); window.dispatchEvent(new CustomEvent('branches-updated')) }
    catch (e) { toast.error(e.message || 'Xato') }
  }

  const columns = [
    {
      key: 'name', header: 'Filial', sortable: true,
      render: b => (
        <div>
          <strong>{b.name}</strong>{' '}
          {b.is_default && <Badge size="sm" variant="primary" icon={faStar}>Asosiy</Badge>}{' '}
          {!b.is_active && <Badge size="sm" variant="neutral">Nofaol</Badge>}
          {(b.city || b.address) && (
            <div className="muted-sm">{[b.city, b.address].filter(Boolean).join(', ')}</div>
          )}
        </div>
      ),
    },
    { key: 'phone', header: 'Telefon', render: b => <span className="muted-sm">{b.phone || '—'}</span> },
    { key: 'students_count', header: 'Faol talabalar', sortable: true, align: 'right' },
    { key: 'groups_count', header: 'Faol guruhlar', sortable: true, align: 'right' },
    { key: 'staff_count', header: 'Xodimlar', sortable: true, align: 'right' },
    ...(isGlobal ? [{
      key: 'actions', header: '', align: 'right', className: 'actions',
      render: b => (
        <RowActions>
          <button className="btn-icon" title="Shu filialga o'tish" aria-label="Shu filialga o'tish"
            disabled={getBranchId() === String(b.id)}
            onClick={() => { setBranchId(b.id); toast.success(`Joriy filial: ${b.name}`) }}>
            <FontAwesomeIcon icon={faArrowRightToBracket} />
          </button>
          <button className="btn-icon" title="Tahrirlash" aria-label="Tahrirlash" onClick={() => openEdit(b)}>
            <FontAwesomeIcon icon={faPen} />
          </button>
          {!b.is_default && b.is_active && (
            <button className="btn-icon" title="Asosiy filial qilish" aria-label="Asosiy filial qilish"
              onClick={() => patch(b, { is_default: true }, `${b.name} — endi asosiy filial`)}>
              <FontAwesomeIcon icon={faStar} />
            </button>
          )}
          {!b.is_default && (
            <button className={`btn-icon ${b.is_active ? 'danger' : 'success'}`}
              title={b.is_active ? 'Nofaol qilish' : 'Faollashtirish'} aria-label={b.is_active ? 'Nofaol qilish' : 'Faollashtirish'}
              onClick={() => patch(b, { is_active: !b.is_active }, b.is_active ? 'Filial nofaol qilindi' : 'Filial faollashtirildi')}>
              <FontAwesomeIcon icon={faPowerOff} />
            </button>
          )}
        </RowActions>
      ),
    }] : []),
  ]

  return (
    <div className="page">
      <div className="page-header">
        <h1><FontAwesomeIcon icon={faBuilding} className="page-icon" /> Filiallar</h1>
        {isGlobal && (
          <div className="header-actions">
            <button className="button" onClick={openCreate}><FontAwesomeIcon icon={faPlus} /> Yangi filial</button>
          </div>
        )}
      </div>

      <p className="text-muted" style={{ marginTop: 0, maxWidth: 760 }}>
        Har bir filialning talabalari, guruhlari, to'lovlari, xarajatlari, lidlari, kompyuterlari va kassasi alohida
        yuritiladi. Xodimni filialga <strong>Foydalanuvchilar</strong> bo'limida biriktirasiz — biriktirilgan xodim faqat
        o'z filialini ko'radi. Kurslar, tariflar va dars metodikasi barcha filiallar uchun umumiy.
        {isGlobal && <> Yuqoridagi filial tanlagich orqali bitta filialni yoki barcha filiallarni birga ko'rasiz.</>}
      </p>

      <DataTable
        columns={columns}
        rows={rows}
        loading={loading}
        empty={{ icon: faBuilding, title: "Filiallar yo'q", description: 'Birinchi filialni qo\'shing.' }}
      />

      <Modal
        open={!!modal}
        title={modal === 'create' ? 'Yangi filial' : 'Filialni tahrirlash'}
        onClose={() => setModal(null)}
        size="sm"
        footer={
          <>
            <button className="button secondary" onClick={() => setModal(null)}>Bekor</button>
            <button className="button" onClick={save} disabled={saving}>{saving ? 'Saqlanmoqda...' : 'Saqlash'}</button>
          </>
        }
      >
        <Input label="Nomi" required value={form.name} placeholder="Masalan: Toshkent filiali"
          onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
        <Input label="Shahar" value={form.city} placeholder="Toshkent"
          onChange={e => setForm(f => ({ ...f, city: e.target.value }))} />
        <Input label="Manzil" value={form.address}
          onChange={e => setForm(f => ({ ...f, address: e.target.value }))} />
        <Input label="Telefon" value={form.phone} placeholder="+998 ..."
          onChange={e => setForm(f => ({ ...f, phone: e.target.value }))} />
      </Modal>
    </div>
  )
}
