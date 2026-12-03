import test from 'node:test'
import assert from 'node:assert/strict'
import { blocksForDay, hourMarks, layoutLanes, toMinutes, weekDates, weekRangeLabel } from '../src/utils/weekCalendar.js'

const g = (id, sessions, extra = {}) => ({ id, name: `G${id}`, sessions, ...extra })
const s = (day_of_week, start_time, end_time) => ({ day_of_week, start_time, end_time })

test('scale is 09:00..19:00 hourly', () => {
  assert.deepEqual(hourMarks().map(m => m / 60), [9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19])
  assert.equal(toMinutes('9:30'), 570)
  assert.equal(toMinutes('25:00'), null)
})

test('week starts on Monday, crosses months/years', () => {
  const w = weekDates('2026-12-03')
  assert.equal(w[0].key, '2026-11-30'); assert.equal(w[0].label, 'Dushanba')
  assert.equal(w[6].key, '2026-12-06')
  assert.equal(weekRangeLabel(w), '30 noy – 6 dek 2026')
  assert.equal(weekDates('2026-12-06')[0].key, '2026-11-30')  // Yakshanba ham shu hafta
  assert.equal(weekDates('2026-12-03', 4)[6].key, '2027-01-03')
})

test('blocks are filtered by weekday and start_date, clipped to scale', () => {
  const groups = [
    g(1, [s(1, '14:00', '16:00'), s(3, '14:00', '16:00')]),
    g(2, [s(1, '08:00', '10:00')]),
    g(3, [s(1, '19:00', '21:00')]),
    g(4, [s(1, '10:00', '12:00')], { start_date: '2026-12-10' }),
  ]
  const { blocks, outside } = blocksForDay(groups, { dow: 1, key: '2026-11-30' })
  assert.deepEqual(blocks.map(b => b.group.id).sort(), [1, 2])
  const early = blocks.find(b => b.group.id === 2)
  assert.equal(early.top, 540); assert.equal(early.clippedStart, true)
  assert.deepEqual(outside.map(o => o.group.id), [3])
  assert.equal(blocksForDay(groups, { dow: 1, key: '2026-12-14' }).blocks.length, 3)
})

test('overlapping groups share the column side by side; back-to-back do not', () => {
  const mk = (id, top, bottom) => ({ group: { id, name: `G${id}` }, top, bottom })
  const laid = layoutLanes([mk(1, 600, 720), mk(2, 660, 780), mk(3, 720, 840), mk(4, 840, 960)])
  const by = Object.fromEntries(laid.map(b => [b.group.id, b]))
  assert.equal(by[1].lanes, 2); assert.equal(by[2].lanes, 2); assert.equal(by[3].lanes, 2)
  assert.equal(by[1].lane, 0); assert.equal(by[2].lane, 1); assert.equal(by[3].lane, 0)
  assert.equal(by[4].lanes, 1); assert.equal(by[4].lane, 0)
})
