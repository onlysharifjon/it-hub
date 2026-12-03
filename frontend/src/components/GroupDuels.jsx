import { useEffect, useRef, useState } from 'react'
import { spaceStaff } from '../api'
import useConfirm from './ui/useConfirm'
import './GroupDuels.css'

// Guruh sahifasidagi "Ustoz dueli": ustoz guruh uchun bitta kodli bellashuv ochadi,
// o'quvchilar Space'da kod bilan qo'shiladi, natija shu yerda kuzatiladi.
const BASE = '/arena/classrooms'

export default function GroupDuels({ group }) {
  const [data, setData] = useState(null)          // { topics, rooms }
  const [roomCode, setRoomCode] = useState('')
  const [report, setReport] = useState(null)
  const [contentId, setContentId] = useState('')
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const [reload, setReload] = useState(0)
  const [confirmUI, ask] = useConfirm()
  const inFlight = useRef(false)

  useEffect(() => {
    let alive = true
    spaceStaff.get(BASE + '/group/' + group.id).then(res => {
      if (!alive) return
      setData(res)
      setContentId(prev => (res.topics.some(t => String(t.id) === prev) ? prev : String(res.topics[0]?.id || '')))
      setRoomCode(prev => prev || res.rooms[0]?.code || '')
    }).catch(e => { if (alive) setError(e.message) })
    return () => { alive = false }
  }, [group.id, reload])

  useEffect(() => {
    if (!roomCode) return
    let alive = true, timer
    setReport(null)
    setCopied(false)
    async function poll() {
      try {
        const res = await spaceStaff.get(BASE + '/' + roomCode)
        if (!alive) return
        setReport(res)
        setError('')
        if (res.closedAt) return
      } catch (e) { if (alive) setError(e.message) }
      if (alive) timer = setTimeout(poll, 4500)
    }
    poll()
    return () => { alive = false; clearTimeout(timer) }
  }, [roomCode, reload])

  async function run(action) {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError('')
    try {
      const res = await action()
      setRoomCode(res.code)
      setReload(n => n + 1)
    } catch (e) { setError(e.message) }
    finally { inFlight.current = false; setBusy(false) }
  }

  const activeRoom = data?.rooms.find(r => r.active)

  async function closeDuel() {
    const ok = await ask({
      title: 'Duelni yakunlaysizmi?',
      message: 'Tugallangan juftliklarning natijasi saqlanadi. Davom etayotgan bellashuvlar to‘xtaydi.',
      confirmLabel: 'Yakunlash',
    })
    if (ok) await run(() => spaceStaff.save(BASE + '/' + roomCode + '/close', {}))
  }

  return (
    <section className="crm-duels">
      {confirmUI}
      <header>
        <span className="crm-duels-symbol" aria-hidden="true">VS</span>
        <div>
          <h3>Ustoz dueli</h3>
          <p>{group.name} · bitta kod bilan guruh bellashuvi</p>
        </div>
      </header>

      {error && (
        <p className="crm-duels-error" role="alert">
          {error}{' '}
          <button type="button" className="button small secondary" onClick={() => setReload(n => n + 1)}>Yangilash</button>
        </p>
      )}
      {!data && !error && <p role="status">Mavzular yuklanmoqda…</p>}

      {data && !activeRoom && (
        <form className="crm-duels-create" onSubmit={e => {
          e.preventDefault()
          run(() => spaceStaff.save(BASE + '/group/' + group.id, { title: title.trim(), contentId: Number(contentId) }))
        }}>
          <label>
            Duel nomi
            <input value={title} required maxLength={120} placeholder="Masalan, juma kungi bellashuv"
              onChange={e => setTitle(e.target.value)} />
          </label>
          <label>
            Dars mavzusi
            <select required value={contentId} onChange={e => setContentId(e.target.value)}>
              {!data.topics.length && <option value="">Savollar hali nashr qilinmagan</option>}
              {data.topics.map(t => <option key={t.id} value={t.id}>{t.title} · {t.count} savol</option>)}
            </select>
          </label>
          {!data.topics.length && <p>Guruhning joriy yoki o‘tilgan darsiga savollar biriktirib, Space uchun nashr qiling.</p>}
          <button type="submit" className="button primary" disabled={busy || !title.trim() || !contentId}>Duel ochish</button>
        </form>
      )}

      {data?.rooms.length > 0 && (
        <label className="crm-duels-select">
          Bellashuvlar
          <select value={roomCode} onChange={e => setRoomCode(e.target.value)}>
            {data.rooms.map(r => <option key={r.code} value={r.code}>{r.title} · {r.active ? 'Ochiq' : 'Yakunlangan'}</option>)}
          </select>
        </label>
      )}

      {report?.code === roomCode && (
        <div className="crm-duels-report">
          <div className="crm-duels-heading">
            <div>
              <h4>{report.title}</h4>
              <p>{report.topic}</p>
            </div>
            {!report.closedAt && (
              <button type="button" className="button secondary small" disabled={busy} onClick={closeDuel}>Duelni yakunlash</button>
            )}
          </div>

          {!report.closedAt && (
            <div className="crm-duels-code">
              <div>
                <small>O‘quvchilar uchun kod</small>
                <strong>{roomCode}</strong>
              </div>
              <button className="button secondary small" type="button" onClick={async () => {
                try { await navigator.clipboard.writeText(roomCode); setCopied(true) }
                catch { setError('Kodni qo‘lda nusxalashingiz mumkin.') }
              }}>{copied ? 'Nusxalandi' : 'Nusxalash'}</button>
            </div>
          )}

          <dl className="crm-duels-stats">
            {[[report.waiting, 'Navbatda'], [report.playing, 'Faol juftlik'], [report.completed, 'Tugagan duel']].map(([value, label]) => (
              <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
            ))}
          </dl>

          <h4>Guruhga qiyin bo‘lgan savollar</h4>
          {report.completed ? (
            <ol className="crm-duels-breakdown">
              {report.questions.map(q => (
                <li key={q.question}>
                  <div>
                    <strong>{q.question}</strong>
                    <small>{q.correct} to‘g‘ri · {q.wrong} xato · {q.unanswered} javobsiz</small>
                  </div>
                  <meter min="0" max={q.total || 1} value={q.wrong + q.unanswered} aria-label="Xato yoki javobsiz javoblar" />
                </li>
              ))}
            </ol>
          ) : (
            <p>Juftliklar bellashuvni tugatgach natijalar shu yerda ko‘rinadi.</p>
          )}
        </div>
      )}
    </section>
  )
}
