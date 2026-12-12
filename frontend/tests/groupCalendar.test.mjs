import test from 'node:test'
import assert from 'node:assert/strict'
import { groupsOnDate, monthDates, scheduledWeekdays, shiftCalendarMonth } from '../src/utils/groupCalendar.js'

test('month grid includes full Monday–Sunday weeks across year boundaries', () => {
  const november = monthDates('2026-11')
  assert.equal(november.length, 42)
  assert.deepEqual(november[0], { key: '2026-10-26', day: 26, weekday: 1, inMonth: false })
  assert.equal(november.at(-1).key, '2026-12-06')
  assert.equal(november.filter(day => day.inMonth).length, 30)
  assert.equal(monthDates('2028-02').filter(day => day.inMonth).length, 29)
  assert.equal(monthDates('2027-02').length, 28)
  assert.equal(shiftCalendarMonth('2026-12', 1), '2027-01')
  assert.equal(shiftCalendarMonth('2027-01', -1), '2026-12')
})

test('recurrence uses weekdays, not odd/even calendar dates', () => {
  const groups = [
    { id: 1, name: 'Toq', schedule: 'Toq kunlar', is_active: true },
    { id: 2, name: 'Juft', schedule: 'Juft kunlar', is_active: true },
  ]
  assert.deepEqual(groupsOnDate(groups, '2026-11-02').map(g => g.id), [1])
  assert.deepEqual(groupsOnDate(groups, '2026-11-03').map(g => g.id), [2])
  assert.deepEqual(groupsOnDate(groups, '2026-11-09').map(g => g.id), [1])
  assert.deepEqual(groupsOnDate(groups, '2026-11-08'), [])
})

test('custom weekday names work; missing or unknown schedules do not create lessons', () => {
  assert.deepEqual(scheduledWeekdays('Dushanba, Chorshanba / Juma'), [1, 3, 5])
  assert.deepEqual(scheduledWeekdays('Pay–Shan'), [4, 6])
  assert.deepEqual(scheduledWeekdays('yak yakshanba'), [0])
  assert.deepEqual(scheduledWeekdays(null), [])
  assert.deepEqual(scheduledWeekdays('keyin belgilanadi'), [])
})

test('calendar respects group start dates and excludes archived/unscheduled groups', () => {
  const base = { schedule: 'Toq kunlar', is_active: true, name: 'Guruh' }
  const groups = [
    { ...base, id: 1, lesson_time: '14:00', start_date: '2026-11-04T05:00:00+05:00' },
    { ...base, id: 2, lesson_time: '09:00' },
    { ...base, id: 3, is_active: false },
    { ...base, id: 4, schedule: null },
    { ...base, id: 5, lesson_time: null },
  ]
  assert.deepEqual(groupsOnDate(groups, '2026-11-02').map(g => g.id), [2, 5])
  assert.deepEqual(groupsOnDate(groups, '2026-11-04').map(g => g.id), [2, 1, 5])
})
