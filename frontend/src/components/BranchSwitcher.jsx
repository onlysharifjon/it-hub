import { useEffect, useState } from 'react'
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome'
import { faBuilding } from '@fortawesome/free-solid-svg-icons'
import { fetchBranches, getBranchId, setBranchId } from '../api'

/**
 * Filial tanlagich (Topbar).
 *  - Bosh admin (branch_id = null): "Barcha filiallar" yoki bitta filial —
 *    tanlov `X-Branch-Id` sarlavhasi bilan har so'rovga yuboriladi.
 *  - Filial xodimi: faqat o'z filiali nomi (o'zgartirib bo'lmaydi).
 * Tizimda bitta filial bo'lsa — umuman ko'rinmaydi.
 */
export default function BranchSwitcher({ currentUser }) {
  const [branches, setBranches] = useState([])
  const [value, setValue] = useState(getBranchId())
  const [reloadTick, setReloadTick] = useState(0)
  const isGlobal = currentUser ? currentUser.branch_id == null : false

  useEffect(() => {
    if (!currentUser) return
    let alive = true
    fetchBranches()
      .then(list => {
        if (!alive) return
        setBranches(list)
        // Saqlangan filial endi yo'q bo'lsa (yoki global emas) — tozalaymiz
        const stored = getBranchId()
        if (stored && (!isGlobal || !list.some(b => String(b.id) === stored))) {
          setBranchId('')
          setValue('')
        }
      })
      .catch(() => alive && setBranches([]))
    return () => { alive = false }
  }, [currentUser?.id, isGlobal, reloadTick])

  // Filiallar sahifasida yangi filial ochilsa/tahrirlansa — ro'yxatni yangilaymiz
  useEffect(() => {
    const onUpdated = () => setReloadTick(t => t + 1)
    window.addEventListener('branches-updated', onUpdated)
    return () => window.removeEventListener('branches-updated', onUpdated)
  }, [])

  useEffect(() => {
    const onChange = e => setValue(e.detail || '')
    window.addEventListener('branch-change', onChange)
    return () => window.removeEventListener('branch-change', onChange)
  }, [])

  if (!currentUser) return null

  if (!isGlobal) {
    if (!currentUser.branch_name) return null
    return (
      <div className="topbar-branch is-static" title="Sizning filialingiz">
        <FontAwesomeIcon icon={faBuilding} />
        <span>{currentUser.branch_name}</span>
      </div>
    )
  }

  if (branches.length <= 1) return null

  return (
    <label className="topbar-branch" title="Filialni tanlang">
      <FontAwesomeIcon icon={faBuilding} />
      <select
        aria-label="Filial"
        value={value}
        onChange={e => { setValue(e.target.value); setBranchId(e.target.value) }}
      >
        <option value="">Barcha filiallar</option>
        {branches.map(b => (
          <option key={b.id} value={String(b.id)}>{b.name}{b.is_active ? '' : ' (nofaol)'}</option>
        ))}
      </select>
    </label>
  )
}
