import { useMemo, useRef, useState } from 'react'
import { FontAwesomeIcon } from '@fortawesome/react-fontawesome'
import { faCalendarDays, faChevronLeft, faChevronRight, faClock } from '@fortawesome/free-solid-svg-icons'
import { tashkentToday } from '../api'
import {
  CALENDAR_MONTHS, CALENDAR_WEEKDAYS, calendarDateLabel,
  groupsOnDate, monthDates, scheduledWeekdays, shiftCalendarMonth,
} from '../utils/groupCalendar'
import './GroupCalendar.css'

export default function GroupCalendar({ groups, onOpenGroup, renderGroups, onShowList }) {
  const today = tashkentToday()
  const [month, setMonth] = useState(() => today.slice(0, 7))
  const [selectedDate, setSelectedDate] = useState(() => today)
  const detailsRef = useRef(null)
  const days = useMemo(() => monthDates(month).map(day => ({
    ...day, groups: groupsOnDate(groups, day.key),
  })), [month, groups])
  const selectedGroups = groupsOnDate(groups, selectedDate)
  const unscheduled = groups.filter(group => group.is_active && !scheduledWeekdays(group.schedule).length)
  const archivedCount = groups.filter(group => !group.is_active).length
  const lessonCount = days.filter(day => day.inMonth).reduce((sum, day) => sum + day.groups.length, 0)
  const scheduledCount = new Set(days.filter(day => day.inMonth).flatMap(day => day.groups.map(group => group.id))).size
  const [year, monthNumber] = month.split('-').map(Number)
  const monthLabel = `${CALENDAR_MONTHS[monthNumber - 1]} ${year}`

  function changeMonth(offset) {
    const next = shiftCalendarMonth(month, offset)
    setMonth(next)
    setSelectedDate(next === today.slice(0, 7) ? today : `${next}-01`)
  }

  function selectDate(date, showDetails = false) {
    setSelectedDate(date)
    setMonth(date.slice(0, 7))
    if (showDetails) {
      detailsRef.current?.scrollIntoView({ block: 'start', behavior: 'instant' })
      detailsRef.current?.focus({ preventScroll: true })
    }
  }

  return (
    <div className="group-calendar-view">
      <section className="group-calendar" aria-label="Guruhlarning oylik dars jadvali">
        <header className="group-calendar-header">
          <div className="group-calendar-heading">
            <span className="group-calendar-icon"><FontAwesomeIcon icon={faCalendarDays} /></span>
            <div>
              <h2 aria-live="polite">{monthLabel}</h2>
              <p>{scheduledCount} ta guruh · {lessonCount} ta rejalashtirilgan dars</p>
            </div>
          </div>
          <div className="group-calendar-navigation">
            <button className="button secondary small" onClick={() => selectDate(today)}>Bugun</button>
            <div>
              <button className="btn-icon" aria-label="Oldingi oy" onClick={() => changeMonth(-1)}><FontAwesomeIcon icon={faChevronLeft} /></button>
              <button className="btn-icon" aria-label="Keyingi oy" onClick={() => changeMonth(1)}><FontAwesomeIcon icon={faChevronRight} /></button>
            </div>
          </div>
        </header>
        <div className="group-calendar-key">
          <span><i className="is-odd" />Toq: Du · Chor · Ju</span>
          <span><i className="is-even" />Juft: Se · Pay · Shan</span>
          <span className="group-calendar-hint">Kun ustiga bosib, guruhlarni boshqaring</span>
        </div>
        <div className="group-calendar-scroll" role="region" aria-label={`${monthLabel} kalendari, gorizontal aylantirish mumkin`} tabIndex={0}>
          <table className="group-calendar-table" aria-label={`${monthLabel} dars jadvali`}>
            <thead><tr>{CALENDAR_WEEKDAYS.map(day => <th key={day} scope="col">{day}</th>)}</tr></thead>
            <tbody>
              {Array.from({ length: days.length / 7 }, (_, week) => (
                <tr key={week}>
                  {days.slice(week * 7, week * 7 + 7).map(day => (
                    <td key={day.key} className={[
                      !day.inMonth && 'is-outside', day.key === today && 'is-today',
                      day.key === selectedDate && 'is-selected', day.weekday === 0 && 'is-sunday',
                    ].filter(Boolean).join(' ')}>
                      <div className="group-calendar-cell">
                        <button className="group-calendar-date" onClick={() => selectDate(day.key)}
                          aria-label={`${calendarDateLabel(day.key)}, ${day.groups.length} ta dars`}
                          aria-pressed={day.key === selectedDate} aria-current={day.key === today ? 'date' : undefined}>
                          <time dateTime={day.key}>{day.day}</time>
                          {day.key === today && <span>Bugun</span>}
                        </button>
                        <div className="group-calendar-events">
                          {day.groups.slice(0, 2).map(group => (
                            <button key={group.id} className={'group-calendar-event' + (group.schedule?.toLowerCase().includes('juft') ? ' is-even' : ' is-odd')}
                              onClick={() => onOpenGroup(group)}
                              title={`${group.name} · ${group.lesson_time || 'Vaqt belgilanmagan'} · ${group.teacher_name || 'Ustoz biriktirilmagan'}`}
                              aria-label={`${group.name}, ${group.lesson_time || 'vaqt belgilanmagan'}, guruhni ochish`}>
                              <span><time>{group.lesson_time || <FontAwesomeIcon icon={faClock} />}</time><strong>{group.name}</strong></span>
                              <small>{group.teacher_name || 'Ustoz biriktirilmagan'}</small>
                            </button>
                          ))}
                          {day.groups.length > 2 && <button className="group-calendar-more" onClick={() => selectDate(day.key, true)} aria-label={`${calendarDateLabel(day.key)}: barcha ${day.groups.length} ta guruhni ko‘rish`}>+{day.groups.length - 2} ta guruh</button>}
                          {day.inMonth && day.groups.length === 0 && <span className="group-calendar-free">Dars yo‘q</span>}
                        </div>
                      </div>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <footer className="group-calendar-footer">
          <span>Jadval har hafta guruhning dars kunlari bo‘yicha takrorlanadi.</span>
          <span>Toshkent vaqti</span>
        </footer>
      </section>

      {archivedCount > 0 && <div className="group-calendar-notice"><span>Arxivdagi {archivedCount} ta guruh kalendarga kiritilmagan.</span><button className="button secondary small" onClick={onShowList}>Ro‘yxatda ko‘rish</button></div>}

      <section className="group-calendar-detail" ref={detailsRef} tabIndex={-1} aria-label="Tanlangan kun guruhlari">
        <div className="group-calendar-detail-heading" aria-live="polite">
          <div><span className="studio-eyebrow">Kunlik jadval</span><h2>{calendarDateLabel(selectedDate)}</h2></div>
          <span>{selectedGroups.length} ta guruh</span>
        </div>
        {selectedGroups.length ? renderGroups(selectedGroups) : (
          <div className="group-calendar-empty"><FontAwesomeIcon icon={faCalendarDays} /><div><h3>Bu kunga dars belgilanmagan</h3><p>Guruhlarni ko‘rish uchun kalendardan boshqa kunni tanlang.</p></div></div>
        )}
      </section>

      {unscheduled.length > 0 && <section className="group-calendar-unscheduled">
        <div className="group-calendar-detail-heading"><div><h2>Jadval belgilanmagan guruhlar</h2><p>Dars kunlarini belgilasangiz, guruh kalendarda ko‘rinadi.</p></div><span>{unscheduled.length} ta guruh</span></div>
        {renderGroups(unscheduled)}
      </section>}
    </div>
  )
}
