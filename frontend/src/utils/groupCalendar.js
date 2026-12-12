export const CALENDAR_MONTHS = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul', 'Avgust', 'Sentyabr', 'Oktyabr', 'Noyabr', 'Dekabr']
export const CALENDAR_WEEKDAYS = ['Dushanba', 'Seshanba', 'Chorshanba', 'Payshanba', 'Juma', 'Shanba', 'Yakshanba']

const DAY_WORDS = {
  du: 1, dush: 1, dushanba: 1,
  se: 2, sesh: 2, seshanba: 2,
  ch: 3, chor: 3, chorshanba: 3,
  pa: 4, pay: 4, payshanba: 4,
  ju: 5, jum: 5, juma: 5,
  sh: 6, shan: 6, shanba: 6,
  ya: 0, yak: 0, yakshanba: 0,
}

export function scheduledWeekdays(schedule) {
  const value = (schedule || '').trim().toLowerCase()
  if (/\btoq\b/.test(value)) return [1, 3, 5]
  if (/\bjuft\b/.test(value)) return [2, 4, 6]
  return [...new Set(value.split(/[\s,;\-/–—]+/).flatMap(word => DAY_WORDS[word] == null ? [] : [DAY_WORDS[word]]))]
}

// Calendar dates are date-only values, so browser timezone/DST cannot shift a cell.
export function calendarDateKey(date) {
  return date.toISOString().slice(0, 10)
}

export function shiftCalendarMonth(month, offset) {
  const [year, number] = month.split('-').map(Number)
  return calendarDateKey(new Date(Date.UTC(year, number - 1 + offset, 1))).slice(0, 7)
}

export function monthDates(month) {
  const [year, number] = month.split('-').map(Number)
  const first = new Date(Date.UTC(year, number - 1, 1))
  const leading = (first.getUTCDay() + 6) % 7
  const length = new Date(Date.UTC(year, number, 0)).getUTCDate()
  const cellCount = Math.ceil((leading + length) / 7) * 7
  return Array.from({ length: cellCount }, (_, index) => {
    const date = new Date(Date.UTC(year, number - 1, 1 - leading + index))
    const key = calendarDateKey(date)
    return { key, day: date.getUTCDate(), weekday: date.getUTCDay(), inMonth: key.startsWith(month) }
  })
}

export function groupsOnDate(groups, dateKey) {
  const weekday = new Date(`${dateKey}T00:00:00Z`).getUTCDay()
  return groups.filter(group => (
    group.is_active
    && (!group.start_date || group.start_date.slice(0, 10) <= dateKey)
    && scheduledWeekdays(group.schedule).includes(weekday)
  )).sort((a, b) => (
    (a.lesson_time || '99:99').localeCompare(b.lesson_time || '99:99')
    || a.name.localeCompare(b.name)
  ))
}

export function calendarDateLabel(dateKey) {
  const [year, month, day] = dateKey.split('-').map(Number)
  const weekday = new Date(`${dateKey}T00:00:00Z`).getUTCDay()
  return `${day}-${CALENDAR_MONTHS[month - 1].toLowerCase()} ${year}, ${CALENDAR_WEEKDAYS[(weekday + 6) % 7].toLowerCase()}`
}
