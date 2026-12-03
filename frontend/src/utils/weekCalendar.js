// Ta'lim → Kalendar: haftalik vaqt shkalasi uchun sof (DOM'siz) funksiyalar.
// Ustunlar — hafta kunlari (Du..Yak), qatorlar — 09:00..19:00 vaqt shkalasi.

export const DAY_START_MIN = 9 * 60
export const DAY_END_MIN = 19 * 60
export const SLOT_MINUTES = 30

export const WEEKDAYS = [
  { dow: 1, short: 'Du', label: 'Dushanba' },
  { dow: 2, short: 'Se', label: 'Seshanba' },
  { dow: 3, short: 'Chor', label: 'Chorshanba' },
  { dow: 4, short: 'Pay', label: 'Payshanba' },
  { dow: 5, short: 'Ju', label: 'Juma' },
  { dow: 6, short: 'Shan', label: 'Shanba' },
  { dow: 7, short: 'Yak', label: 'Yakshanba' },
]

const MONTHS_SHORT = ['yan', 'fev', 'mar', 'apr', 'may', 'iyn', 'iyl', 'avg', 'sen', 'okt', 'noy', 'dek']

export function toMinutes(hhmm) {
  const m = /^(\d{1,2})[:.](\d{2})$/.exec((hhmm || '').trim())
  if (!m) return null
  const h = Number(m[1]), mi = Number(m[2])
  return h > 23 || mi > 59 ? null : h * 60 + mi
}

export function formatMinutes(total) {
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}

/** Shkala belgilari: 09:00, 10:00 ... 19:00 */
export function hourMarks(start = DAY_START_MIN, end = DAY_END_MIN) {
  const marks = []
  for (let t = start; t <= end; t += 60) marks.push(t)
  return marks
}

// Sanalar faqat sana (UTC'da hisoblanadi) — brauzer vaqt zonasi kunni surmaydi.
function utcDate(key) { return new Date(`${key}T00:00:00Z`) }
function dateKey(d) { return d.toISOString().slice(0, 10) }

/** todayKey ('2026-12-03') joylashgan haftaning (offset hafta siljitilgan) Du..Yak sanalari. */
export function weekDates(todayKey, offset = 0) {
  const today = utcDate(todayKey)
  const dow = today.getUTCDay() || 7
  const monday = new Date(today)
  monday.setUTCDate(today.getUTCDate() - (dow - 1) + offset * 7)
  return WEEKDAYS.map((day, i) => {
    const d = new Date(monday)
    d.setUTCDate(monday.getUTCDate() + i)
    return { ...day, key: dateKey(d), day: d.getUTCDate(), month: d.getUTCMonth() }
  })
}

export function weekRangeLabel(days) {
  const a = days[0], b = days[days.length - 1]
  const year = b.key.slice(0, 4)
  return a.month === b.month
    ? `${a.day}–${b.day} ${MONTHS_SHORT[b.month]} ${year}`
    : `${a.day} ${MONTHS_SHORT[a.month]} – ${b.day} ${MONTHS_SHORT[b.month]} ${year}`
}

/**
 * Bir kunning bloklari. Guruh `start_date`dan oldingi sanalarda ko'rinmaydi.
 * Shkaladan qisman chiqqan dars kesib ko'rsatiladi (clippedStart/End),
 * butunlay tashqaridagisi `outside` ro'yxatiga tushadi.
 */
export function blocksForDay(groups, day, { start = DAY_START_MIN, end = DAY_END_MIN } = {}) {
  const blocks = [], outside = []
  for (const group of groups) {
    if (group.start_date && day.key && group.start_date.slice(0, 10) > day.key) continue
    for (const s of group.sessions || []) {
      if (s.day_of_week !== day.dow) continue
      const from = toMinutes(s.start_time), to = toMinutes(s.end_time)
      if (from == null || to == null || to <= from) continue
      const item = { group, session: s, from, to, id: `${group.id}-${s.day_of_week}-${s.start_time}` }
      if (to <= start || from >= end) { outside.push(item); continue }
      blocks.push({
        ...item,
        top: Math.max(from, start), bottom: Math.min(to, end),
        clippedStart: from < start, clippedEnd: to > end,
      })
    }
  }
  return { blocks: layoutLanes(blocks), outside }
}

/**
 * Ustma-ust tushgan bloklarni yonma-yon ustunchalarga (lane) joylaydi.
 * Bir-biriga zanjir bo'lib tegib turgan bloklar bitta klaster; klasterdagi
 * lane soni — kenglik bo'luvchisi. Har blokka `lane` va `lanes` qo'shiladi.
 */
export function layoutLanes(blocks) {
  const sorted = [...blocks].sort((a, b) => a.top - b.top || b.bottom - a.bottom || String(a.group.name).localeCompare(String(b.group.name)))
  const out = []
  let cluster = [], laneEnds = [], clusterEnd = -1
  const flush = () => {
    for (const b of cluster) out.push({ ...b, lanes: laneEnds.length })
    cluster = []; laneEnds = []
  }
  for (const b of sorted) {
    if (cluster.length && b.top >= clusterEnd) flush()
    let lane = laneEnds.findIndex(endAt => endAt <= b.top)
    if (lane === -1) { lane = laneEnds.length; laneEnds.push(b.bottom) } else laneEnds[lane] = b.bottom
    cluster.push({ ...b, lane })
    clusterEnd = cluster.length === 1 ? b.bottom : Math.max(clusterEnd, b.bottom)
  }
  flush()
  return out
}

/** Barqaror rang indeksi (0..5) — bitta guruh haftaning har kunida bir xil rangda. */
export function colorIndex(group, palette = 6) {
  const key = String(group.teacher_id ?? group.id ?? group.name ?? '')
  let h = 0
  for (const ch of key) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return h % palette
}
