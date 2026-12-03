import { useEffect, useMemo, useState } from 'react'
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome'
import {
  faChevronLeft, faChevronRight, faUsers, faClock, faDoorOpen, faCalendarXmark, faRotateRight,
} from '@fortawesome/free-solid-svg-icons'
import { PageIntro } from './ui/Workspace'
import { fetchWeekCalendar, tashkentToday } from '../api'
import {
  DAY_START_MIN, DAY_END_MIN, hourMarks, formatMinutes, weekDates, weekRangeLabel,
  blocksForDay, colorIndex,
} from '../utils/weekCalendar'
import './WeekCalendar.css'

const PX_PER_MIN = 1.2                     // 1 soat = 72px → 09:00–19:00 = 720px
const GRID_HEIGHT = (DAY_END_MIN - DAY_START_MIN) * PX_PER_MIN

function tashkentNowMinutes() {
  const [h, m] = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Tashkent', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
    .format(new Date()).split(':').map(Number)
  return h * 60 + m
}

export default function WeekCalendar({ currentUser, onOpenGroup }) {
  const [groups, setGroups] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [weekOffset, setWeekOffset] = useState(0)
  const [teacherFilter, setTeacherFilter] = useState('all')
  const [today, setToday] = useState(tashkentToday)
  const [nowMin, setNowMin] = useState(tashkentNowMinutes)
  const isTeacher = currentUser?.role === 'teacher'

  async function load() {
    setLoading(true); setError('')
    try {
      const res = await fetchWeekCalendar()
      setGroups(res.groups || [])
    } catch (e) { setError(e.message || "Yuklab bo'lmadi") }
    finally { setLoading(false) }
  }

  useEffect(() => { load() }, [])
  useEffect(() => {
    const t = setInterval(() => { setNowMin(tashkentNowMinutes()); setToday(tashkentToday()) }, 60_000)
    return () => clearInterval(t)
  }, [])

  const teachers = useMemo(() => {
    const map = new Map()
    for (const g of groups) if (g.teacher_id) map.set(g.teacher_id, g.teacher_name || `#${g.teacher_id}`)
    return [...map].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name))
  }, [groups])

  const visibleGroups = useMemo(() => (
    teacherFilter === 'all' ? groups
      : teacherFilter === 'none' ? groups.filter(g => !g.teacher_id)
        : groups.filter(g => String(g.teacher_id) === teacherFilter)
  ), [groups, teacherFilter])

  const days = useMemo(() => weekDates(today, weekOffset).map(day => ({
    ...day, ...blocksForDay(visibleGroups, day),
  })), [today, weekOffset, visibleGroups])

  const unscheduled = visibleGroups.filter(g => !g.sessions?.length)
  const outside = days.flatMap(d => d.outside.map(o => ({ ...o, day: d })))
  const lessonCount = days.reduce((n, d) => n + d.blocks.length, 0)
  const groupCount = new Set(days.flatMap(d => d.blocks.map(b => b.group.id))).size
  const marks = hourMarks()
  // Bir vaqtda ko'p guruh bo'lgan kun kengroq ustun oladi (bloklar o'qiladigan bo'lsin).
  const columns = '64px ' + days.map(d => {
    const lanes = Math.max(1, ...d.blocks.map(b => b.lanes))
    return `minmax(${Math.max(lanes > 1 ? 130 : 110, lanes * 64)}px, ${(1 + (lanes - 1) * 0.75).toFixed(2)}fr)`
  }).join(' ')
  const showNow = nowMin >= DAY_START_MIN && nowMin <= DAY_END_MIN

  return (
    <div className="page week-cal-page">
      <PageIntro
        eyebrow="Ta’lim jarayoni"
        title="Kalendar"
        description={isTeacher ? 'Guruhlaringizning haftalik dars jadvali' : 'Guruhlarning haftalik dars jadvali · 09:00 – 19:00'}
        actions={
          <div className="week-cal-nav" role="group" aria-label="Haftani tanlash">
            <button className="btn-icon" aria-label="Oldingi hafta" onClick={() => setWeekOffset(w => w - 1)}><FontAwesomeIcon icon={faChevronLeft} /></button>
            <strong aria-live="polite">{weekRangeLabel(days)}</strong>
            <button className="btn-icon" aria-label="Keyingi hafta" onClick={() => setWeekOffset(w => w + 1)}><FontAwesomeIcon icon={faChevronRight} /></button>
            <button className="button secondary small" disabled={weekOffset === 0} onClick={() => setWeekOffset(0)}>Bu hafta</button>
          </div>
        }
      />

      <div className="toolbar week-cal-toolbar">
        {!isTeacher && teachers.length > 1 && (
          <select className="field-sm" value={teacherFilter} aria-label="O‘qituvchi bo‘yicha filtr" onChange={e => setTeacherFilter(e.target.value)}>
            <option value="all">Barcha o‘qituvchilar</option>
            {teachers.map(t => <option key={t.id} value={String(t.id)}>{t.name}</option>)}
            {groups.some(g => !g.teacher_id) && <option value="none">Ustoz biriktirilmagan</option>}
          </select>
        )}
        {!loading && !error && <span className="table-count"><strong>{groupCount}</strong> ta guruh · <strong>{lessonCount}</strong> ta dars shu haftada</span>}
        <span className="week-cal-hint">Guruh ustiga bosing — guruh sahifasi ochiladi</span>
      </div>

      {error && (
        <div className="week-cal-error" role="alert">
          <span>Kalendarni yuklab bo‘lmadi: {error}</span>
          <button className="button secondary small" onClick={load}><FontAwesomeIcon icon={faRotateRight} /> Qayta urinish</button>
        </div>
      )}

      {!error && (
        <section className="week-cal" aria-label="Haftalik dars jadvali" aria-busy={loading}>
          <div className="week-cal-scroll" tabIndex={0} role="region" aria-label="Kalendar, gorizontal aylantirish mumkin">
            <div className="week-cal-grid" style={{ '--grid-h': `${GRID_HEIGHT}px`, gridTemplateColumns: columns }}>
              <div className="week-cal-corner"><FontAwesomeIcon icon={faClock} /></div>
              {days.map(d => (
                <div key={d.key} className={'week-cal-dayhead' + (d.key === today ? ' is-today' : '') + (d.dow === 7 ? ' is-sunday' : '')}>
                  <span>{d.label}</span>
                  <strong>{d.day}</strong>
                  <small>{d.blocks.length ? `${d.blocks.length} ta dars` : 'Dars yo‘q'}</small>
                </div>
              ))}

              <div className="week-cal-gutter" aria-hidden="true">
                {marks.map(m => (
                  <span key={m} style={{ top: (m - DAY_START_MIN) * PX_PER_MIN }}>{formatMinutes(m)}</span>
                ))}
              </div>

              {days.map(d => (
                <div key={d.key} className={'week-cal-col' + (d.key === today ? ' is-today' : '')} aria-label={`${d.label}, ${d.blocks.length} ta dars`}>
                  {d.key === today && showNow && (
                    <div className="week-cal-now" style={{ top: (nowMin - DAY_START_MIN) * PX_PER_MIN }} aria-hidden="true"><i /></div>
                  )}
                  {d.blocks.map(b => {
                    const height = (b.bottom - b.top) * PX_PER_MIN
                    const timeLabel = `${b.session.start_time} – ${b.session.end_time}`
                    const title = [
                      b.group.name, `${d.label}, ${timeLabel}${b.session.estimated ? ' (tugash vaqti taxminiy)' : ''}`,
                      b.group.teacher_name || 'Ustoz biriktirilmagan', `${b.group.student_count} ta talaba`,
                      b.session.room && `Xona: ${b.session.room}`,
                    ].filter(Boolean).join('\n')
                    return (
                      <button
                        key={b.id}
                        type="button"
                        className={[
                          'week-cal-block', `c${colorIndex(b.group)}`,
                          b.lanes >= 3 && 'is-narrow', height < 46 ? 'is-tiny' : height < 92 && 'is-short',
                          b.clippedStart && 'clip-start', b.clippedEnd && 'clip-end',
                          b.session.estimated && 'is-estimated',
                        ].filter(Boolean).join(' ')}
                        style={{
                          top: (b.top - DAY_START_MIN) * PX_PER_MIN,
                          height,
                          left: `calc(${(b.lane / b.lanes) * 100}% + 3px)`,
                          width: `calc(${100 / b.lanes}% - 6px)`,
                        }}
                        title={title}
                        aria-label={`${b.group.name}, ${d.label} ${timeLabel}, ${b.group.teacher_name || 'ustoz biriktirilmagan'}. Guruhni ochish`}
                        onClick={() => onOpenGroup?.(b.group)}
                      >
                        <span className="wcb-time">{b.session.start_time}<span className="wcb-end"> – {b.session.end_time}</span></span>
                        <strong className="wcb-name">{b.group.name}</strong>
                        <span className="wcb-teacher">{b.group.teacher_name || 'Ustoz biriktirilmagan'}</span>
                        <span className="wcb-meta">
                          <span><FontAwesomeIcon icon={faUsers} /> {b.group.student_count}</span>
                          {b.session.room && <span><FontAwesomeIcon icon={faDoorOpen} /> {b.session.room}</span>}
                        </span>
                      </button>
                    )
                  })}
                </div>
              ))}
            </div>
          </div>
          {loading && <div className="week-cal-loading" role="status">Jadval yuklanmoqda…</div>}
          <footer className="week-cal-foot">
            <span><i className="dot-solid" /> Aniq vaqt (dars jadvali slotidan)</span>
            <span><i className="dot-dashed" /> Tugash vaqti taxminiy — boshlanishdan 2 soat</span>
            <span>Toshkent vaqti</span>
          </footer>
        </section>
      )}

      {!loading && !error && outside.length > 0 && (
        <section className="week-cal-extra">
          <h3>09:00 – 19:00 dan tashqaridagi darslar</h3>
          <div className="week-cal-chips">
            {outside.map(o => (
              <button key={`${o.day.key}-${o.id}`} className="week-cal-chip" onClick={() => onOpenGroup?.(o.group)}>
                <strong>{o.group.name}</strong><span>{o.day.short}, {o.session.start_time} – {o.session.end_time}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      {!loading && !error && unscheduled.length > 0 && (
        <section className="week-cal-extra">
          <h3><FontAwesomeIcon icon={faCalendarXmark} /> Jadvali to‘liq belgilanmagan guruhlar</h3>
          <p>Guruhga dars kunlari va vaqtini kiritsangiz, u kalendarda ko‘rinadi.</p>
          <div className="week-cal-chips">
            {unscheduled.map(g => (
              <button key={g.id} className="week-cal-chip" onClick={() => onOpenGroup?.(g)}>
                <strong>{g.name}</strong>
                <span>{[g.schedule || 'kunlar yo‘q', g.lesson_time || 'vaqt yo‘q'].join(' · ')}</span>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
