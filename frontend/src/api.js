export const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000'

// Dev'da qaysi backend bilan gaplashayotganini konsolda ko'rsatamiz — lokalda
// "Login yoki parol xato" ko'pincha noto'g'ri (bo'sh bazali) backendga urilishdan
// kelib chiqadi. '/api' bo'lsa vite proxy ishlayapti (vite.config.js).
if (import.meta.env.DEV) console.info('[api] API_BASE =', API_BASE)

// "Bugun" — Toshkent (+05:00) taqvim sanasi, brauzer/server UTC bo'lsa ham
// yarim tundan ertalab 5 gachagi oraliqda noto'g'ri kunni ko'rsatmasligi uchun.
export function tashkentToday() {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Tashkent' }).format(new Date())
}

let token = localStorage.getItem('token') || ''

export function setToken(newToken) {
  token = newToken
  if (newToken) localStorage.setItem('token', newToken)
  else localStorage.removeItem('token')
}

// ── Filial ──────────────────────────────────────────────────────────────────
// Bosh admin (barcha filiallar) tanlagan filial — har so'rovga `X-Branch-Id`
// sarlavhasi bilan yuboriladi. Bo'sh — "Barcha filiallar". Filialga biriktirilgan
// xodim uchun backend sarlavhani e'tiborsiz qoldiradi.
let branchId = localStorage.getItem('branchId') || ''

export function getBranchId() { return branchId }

export function setBranchId(id) {
  branchId = id ? String(id) : ''
  if (branchId) localStorage.setItem('branchId', branchId)
  else localStorage.removeItem('branchId')
  window.dispatchEvent(new CustomEvent('branch-change', { detail: branchId }))
}

function bareAuth() {
  const h = token ? { Authorization: `Bearer ${token}` } : {}
  if (branchId) h['X-Branch-Id'] = branchId
  return h
}

// Yuklab olish havolalariga filial query-parametr sifatida qo'shiladi
function withBranch(url) {
  if (!branchId) return url
  return url + (url.includes('?') ? '&' : '?') + `_branch=${encodeURIComponent(branchId)}`
}

function authHeaders() {
  return { ...bareAuth(), 'Content-Type': 'application/json' }
}

// FastAPI validatsiya xatosi (422) `detail`ni ro'yxat qilib qaytaradi
// ({loc, msg, type}[]) — buni o'qiladigan matnga aylantiradi, aks holda
// "Server xatosi" bilan haqiqiy sababi (masalan parol uzunligi) yashiringan bo'lardi.
function formatValidationDetail(detail) {
  if (!Array.isArray(detail)) return null
  return detail.map(d => {
    const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : null
    return field && typeof field === 'string' ? `${field}: ${d.msg}` : d.msg
  }).join('; ')
}

async function request(path, options = {}) {
  // Backendga umuman ulanib bo'lmasa fetch TypeError ("Failed to fetch")
  // beradi — uni "Login yoki parol xato" kabi mazmunsiz xabarga aylanib
  // ketmasligi uchun aniq matn va status 0 bilan qayta uloqtiramiz.
  let res
  try {
    res = await fetch(`${API_BASE}${path}`, { headers: authHeaders(), ...options })
  } catch {
    throw Object.assign(
      new Error(`Serverga ulanib bo'lmadi (${API_BASE}${path}). Backend ishlayaptimi?`),
      { status: 0 },
    )
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    const msg = typeof err.detail === 'string'
      ? err.detail
      : formatValidationDetail(err.detail) || (typeof err.message === 'string' && err.message) || 'Server xatosi'
    const error = Object.assign(new Error(msg), { status: res.status })
    if (err.detail && typeof err.detail === 'object') error.detail = err.detail
    throw error
  }
  if (res.status === 204) return null
  return res.json()
}

// ── Auth ──────────────────────────────────────────────────────────────────────

export async function login(username, password) {
  const data = await request('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) })
  setToken(data.access_token)
  return data
}

export async function fetchMe() { return request('/auth/me') }

// Filiallar
export async function fetchBranches() { return request('/branches') }
export async function createBranch(payload) {
  return request('/branches', { method: 'POST', body: JSON.stringify(payload) })
}
export async function updateBranch(id, payload) {
  return request(`/branches/${id}`, { method: 'PUT', body: JSON.stringify(payload) })
}
export async function moveLeadBranch(leadId, branchId) {
  return request(`/leads/${leadId}/branch`, { method: 'POST', body: JSON.stringify({ branch_id: branchId }) })
}
export async function fetchServerTime() { return request('/server-time') }

// Parent iOS release controls (CRM admin only)
export async function fetchParentReleaseConfig() { return request('/admin/parent-release-config') }
export async function updateParentReleaseConfig(payload) {
  return request('/admin/parent-release-config', { method: 'PUT', body: JSON.stringify(payload) })
}

export async function uploadAvatar(file) {
  const form = new FormData()
  form.append('file', file)
  const res = await fetch(`${API_BASE}/me/avatar`, {
    method: 'POST',
    headers: bareAuth(),
    body: form,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Yuklash xatosi')
  }
  return res.json()
}

// ── Lessons ───────────────────────────────────────────────────────────────────

export async function fetchLessons(category) {
  const q = category ? `?category=${category}` : ''
  return request(`/lessons${q}`)
}
export async function createLesson(p)        { return request('/lessons', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateLesson(id, p)    { return request(`/lessons/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function deleteLesson(id)       { return request(`/lessons/${id}`, { method: 'DELETE' }) }
export async function reorderLessons(items)  { return request('/lessons/reorder', { method: 'PUT', body: JSON.stringify({ items }) }) }

// ── Leads ─────────────────────────────────────────────────────────────────────

export async function fetchLeads(params = {}) {
  const q = new URLSearchParams()
  if (params.search)    q.set('search', params.search)
  if (params.status)    q.set('status', params.status)
  if (params.stage)     q.set('stage', params.stage)
  if (params.source_id) q.set('source_id', params.source_id)
  if (params.referred_by_id) q.set('referred_by_id', params.referred_by_id)
  if (params.bucket)    q.set('bucket', params.bucket)
  if (params.pool)      q.set('pool', 'true')
  if (params.today)     q.set('today', 'true')
  if (params.overdue)   q.set('overdue', 'true')
  if (params.limit)     q.set('limit', params.limit)
  if (params.offset)    q.set('offset', params.offset)
  return request(`/leads${q.toString() ? '?' + q : ''}`)
}
export async function createLead(p)                    { return request('/leads', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateLead(id, p)                { return request(`/leads/${id}`, { method: 'PATCH', body: JSON.stringify(p) }) }
// Raqam bazada bormi — formani yuborishdan oldin ogohlantirish uchun
export async function checkLeadPhone(phone, excludeId) {
  const q = new URLSearchParams({ phone })
  if (excludeId) q.set('exclude_id', excludeId)
  return request(`/leads/check-phone?${q}`)
}
// ── Ish markazi / qo'ng'iroq faoliyati ──
export async function fetchWorkCenter(userId)         { return request(`/work-center${userId ? `?user_id=${userId}` : ''}`) }
export async function createWorkTask(body)            { return request('/work-center/tasks', { method: 'POST', body: JSON.stringify(body) }) }
export async function updateWorkTask(sourceKey, body) { return request(`/work-center/tasks?source_key=${encodeURIComponent(sourceKey)}`, { method: 'PATCH', body: JSON.stringify(body) }) }
export async function logCall(body)                   { return request('/activities/call', { method: 'POST', body: JSON.stringify(body) }) }
export async function fetchTeamActivity(from, to)     { return request(`/activities/stats?date_from=${from}&date_to=${to}`) }
export async function fetchOperatorActivity(id, from, to) { return request(`/activities/operators/${id}?date_from=${from}&date_to=${to}`) }
export async function fetchCallActivities(params = {}) {
  const qs = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '')
    .map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')
  return request(`/activities${qs ? '?' + qs : ''}`)
}
export async function fetchConversionTree(month, year) { return request(`/leads/conversion-tree?month=${month}&year=${year}`) }
export async function fetchLeadsByIds(ids)            { return request(`/leads/by-ids?ids=${ids.join(',')}`) }
export async function addLeadNote(id, body)            { return request(`/leads/${id}/notes`, { method: 'POST', body: JSON.stringify({ body }) }) }
export async function convertLead(id, p = {})          { return request(`/leads/${id}/convert`, { method: 'POST', body: JSON.stringify(p) }) }
export async function updateLeadStatus(id, p)          { return request(`/leads/${id}/status`, { method: 'PATCH', body: JSON.stringify(p) }) }
export async function moveLeadStage(id, p)             { return request(`/leads/${id}/stage`, { method: 'PATCH', body: JSON.stringify(p) }) }
export async function deleteLead(id)                   { return request(`/leads/${id}`, { method: 'DELETE' }) }
export async function fetchLeadStats()                 { return request('/leads/stats') }
export async function fetchLeadActivities(id)          { return request(`/leads/${id}/activities`) }

// Lead stages (pipeline)
export async function fetchLeadStages()                { return request('/lead-stages') }
export async function createLeadStage(p)               { return request('/lead-stages', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateLeadStage(id, p)           { return request(`/lead-stages/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function reorderLeadStages(ordered_ids)   { return request('/lead-stages/reorder', { method: 'PUT', body: JSON.stringify({ ordered_ids }) }) }
export async function deleteLeadStage(id)              { return request(`/lead-stages/${id}`, { method: 'DELETE' }) }

// Lead sources
export async function fetchLeadSources()               { return request('/lead-sources') }
export async function createLeadSource(p)              { return request('/lead-sources', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateLeadSource(id, p)          { return request(`/lead-sources/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function deleteLeadSource(id)             { return request(`/lead-sources/${id}`, { method: 'DELETE' }) }

// Lead analytics
export async function fetchLeadAnalytics()             { return request('/leads/analytics') }

// Reminders
export async function fetchReminders(params = {}) {
  const q = new URLSearchParams()
  if (params.status)  q.set('status', params.status)
  if (params.lead_id) q.set('lead_id', params.lead_id)
  if (params.mine === false) q.set('mine', 'false')
  return request(`/reminders${q.toString() ? '?' + q : ''}`)
}
export async function createReminder(p)                { return request('/reminders', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateReminder(id, p)            { return request(`/reminders/${id}`, { method: 'PATCH', body: JSON.stringify(p) }) }
export async function deleteReminder(id)               { return request(`/reminders/${id}`, { method: 'DELETE' }) }
export async function fetchCommentStats()              { return request('/leads/comment-stats') }

// Notifications
export async function fetchNotifications(unreadOnly = false) { return request(`/notifications${unreadOnly ? '?unread_only=true' : ''}`) }
export async function fetchUnreadCount()               { return request('/notifications/unread-count') }
export async function markNotificationRead(id)         { return request(`/notifications/${id}/read`, { method: 'POST' }) }
export async function markAllNotificationsRead()       { return request('/notifications/read-all', { method: 'POST' }) }

// Shared pool / claim
export async function claimLead(id)                    { return request(`/leads/${id}/claim`, { method: 'POST' }) }
export async function releaseLead(id)                  { return request(`/leads/${id}/release`, { method: 'POST' }) }
export async function shareLead(id)                    { return request(`/leads/${id}/share`, { method: 'POST' }) }

// Intake forms (admin)
export async function fetchIntakeForms()               { return request('/intake-forms') }
export async function createIntakeForm(p)              { return request('/intake-forms', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateIntakeForm(id, p)          { return request(`/intake-forms/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function deleteIntakeForm(id)             { return request(`/intake-forms/${id}`, { method: 'DELETE' }) }

// Public intake (no auth)
export async function fetchPublicIntake(slug)          { return request(`/public/intake/${slug}`) }
export async function submitPublicIntake(slug, p)      { return request(`/public/intake/${slug}`, { method: 'POST', body: JSON.stringify(p) }) }

// ── Users ─────────────────────────────────────────────────────────────────────

export async function fetchUsers(params = {}) {
  const q = new URLSearchParams()
  if (params.search)    q.set('search', params.search)
  if (params.page)      q.set('page', params.page)
  if (params.page_size) q.set('page_size', params.page_size)
  return request(`/users${q.toString() ? '?' + q : ''}`)
}
export async function fetchTeachers()     { return request('/teachers') }
export async function updateProfile(p)    { return request('/me', { method: 'PUT', body: JSON.stringify(p) }) }
export async function createUser(p)       { return request('/users', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateUser(id, p)   { return request(`/users/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function blockUser(id, p)    { return request(`/users/${id}/block`, { method: 'POST', body: JSON.stringify(p) }) }
export async function unblockUser(id)     { return request(`/users/${id}/unblock`, { method: 'POST' }) }
export async function deleteUserPermanent(id) { return request(`/users/${id}/permanent`, { method: 'DELETE' }) }

// ── Audit logs ────────────────────────────────────────────────────────────────

export async function fetchAuditLogs(params = {}) {
  const q = new URLSearchParams()
  if (params.page)      q.set('page', params.page)
  if (params.page_size) q.set('page_size', params.page_size)
  if (params.date_from) q.set('date_from', params.date_from)
  if (params.date_to)   q.set('date_to', params.date_to)
  return request(`/audit-logs${q.toString() ? '?' + q : ''}`)
}
export async function fetchLessonAuditLogs(id) { return request(`/audit-logs/lesson/${id}`) }

// ── Students ──────────────────────────────────────────────────────────────────

export async function fetchStudents(params = {}) {
  const q = new URLSearchParams()
  if (params.search)              q.set('search', params.search)
  if (params.is_active !== undefined)   q.set('is_active', params.is_active)
  if (params.is_archived !== undefined) q.set('is_archived', params.is_archived)
  if (params.is_demo !== undefined)     q.set('is_demo', params.is_demo)
  if (params.no_group)            q.set('no_group', 'true')
  if (params.date_from)           q.set('date_from', params.date_from)
  if (params.date_to)             q.set('date_to', params.date_to)
  if (params.payment)             q.set('payment', params.payment)
  if (params.month)               q.set('month', params.month)
  if (params.year)                q.set('year', params.year)
  if (params.page)                q.set('page', params.page)
  if (params.page_size)           q.set('page_size', params.page_size)
  return request(`/students${q.toString() ? '?' + q : ''}`)
}

export async function getStudent(id)          { return request(`/students/${id}`) }
export async function createStudent(p)        { return request('/students', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateStudent(id, p)    { return request(`/students/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function archiveStudent(id)      { return request(`/students/${id}/archive`, { method: 'POST' }) }
export async function unarchiveStudent(id)    { return request(`/students/${id}/unarchive`, { method: 'POST' }) }
export async function checkStudentTelegram(id) { return request(`/students/${id}/telegram-check`, { method: 'POST' }) }

// ── Groups ────────────────────────────────────────────────────────────────────

export async function fetchGroups(params = {}) {
  const q = new URLSearchParams()
  if (params.is_active !== undefined) q.set('is_active', params.is_active)
  if (params.search)    q.set('search', params.search)
  if (params.schedule)  q.set('schedule', params.schedule)
  if (params.date_from) q.set('date_from', params.date_from)
  if (params.date_to)   q.set('date_to', params.date_to)
  if (params.page)      q.set('page', params.page)
  if (params.page_size) q.set('page_size', params.page_size)
  return request(`/groups${q.toString() ? '?' + q : ''}`)
}

export async function fetchWeekCalendar()   { return request('/groups/week-calendar') }
export async function getGroup(id)          { return request(`/groups/${id}`) }
export async function createGroup(p)        { return request('/groups', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateGroup(id, p)    { return request(`/groups/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function deleteGroup(id)       { return request(`/groups/${id}`, { method: 'DELETE' }) }
export async function addStudentToGroup(groupId, studentId, tariffId = null) {
  return request(`/groups/${groupId}/students`, {
    method: 'POST',
    body: JSON.stringify({ student_id: studentId, tariff_id: tariffId }),
  })
}
export async function updateMemberTariff(groupId, studentId, tariffId) {
  return request(`/groups/${groupId}/students/${studentId}/tariff`, {
    method: 'PUT',
    body: JSON.stringify({ tariff_id: tariffId }),
  })
}
export async function removeStudentFromGroup(groupId, studentId) {
  return request(`/groups/${groupId}/students/${studentId}`, { method: 'DELETE' })
}

// ── Payments ──────────────────────────────────────────────────────────────────

export async function fetchPayments(params = {}) {
  const q = new URLSearchParams()
  if (params.student_id) q.set('student_id', params.student_id)
  if (params.group_id)   q.set('group_id', params.group_id)
  if (params.month)      q.set('month', params.month)
  if (params.year)       q.set('year', params.year)
  if (params.date_from)  q.set('date_from', params.date_from)
  if (params.date_to)    q.set('date_to', params.date_to)
  if (params.page)       q.set('page', params.page)
  if (params.page_size)  q.set('page_size', params.page_size)
  return request(`/payments${q.toString() ? '?' + q : ''}`)
}

export async function fetchPaymentExpected({ student_id, group_id, month, year }) {
  const q = new URLSearchParams({ student_id, group_id, month, year })
  return request(`/payments/expected?${q}`)
}

export async function fetchStudentPaymentSummary(id, { month, year } = {}) {
  const q = new URLSearchParams()
  if (month) q.set('month', month)
  if (year)  q.set('year', year)
  return request(`/students/${id}/payments/summary${q.toString() ? '?' + q : ''}`)
}
export async function createPayment(p)       { return request('/payments', { method: 'POST', body: JSON.stringify(p) }) }
export async function updatePayment(id, p)   { return request(`/payments/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function deletePayment(id)      { return request(`/payments/${id}`, { method: 'DELETE' }) }

export async function fetchStudentVacations(studentId)       { return request(`/students/${studentId}/vacations`) }
export async function createStudentVacation(studentId, p)    { return request(`/students/${studentId}/vacations`, { method: 'POST', body: JSON.stringify(p) }) }
export async function deleteStudentVacation(studentId, id)   { return request(`/students/${studentId}/vacations/${id}`, { method: 'DELETE' }) }

// ── Attendance ────────────────────────────────────────────────────────────────

export async function fetchAttendance(groupId, month, year) {
  return request(`/groups/${groupId}/attendance?month=${month}&year=${year}`)
}
export async function saveAttendance(groupId, lessonDate, records) {
  return request(`/groups/${groupId}/attendance/${lessonDate}`, { method: 'POST', body: JSON.stringify(records) })
}
export async function deleteAttendanceDate(groupId, lessonDate) {
  return request(`/groups/${groupId}/attendance/${lessonDate}`, { method: 'DELETE' })
}

// ── Courses ───────────────────────────────────────────────────────────────────

export async function fetchStudentCameraAttendance(studentId, days = 30) {
  return request(`/students/${studentId}/camera-attendance?days=${days}`)
}

export async function fetchGroupCameraAttendance(groupId, days = 7) {
  return request(`/groups/${groupId}/camera-attendance?days=${days}`)
}

export async function fetchCourses()        { return request('/courses') }
export async function createCourse(p)       { return request('/courses', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateCourse(id, p)   { return request(`/courses/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function deleteCourse(id)      { return request(`/courses/${id}`, { method: 'DELETE' }) }

export async function uploadStudentPhoto(studentId, file) {
  const form = new FormData()
  form.append('file', file)
  const res = await fetch(`${API_BASE}/students/${studentId}/photo`, {
    method: 'POST',
    headers: bareAuth(),
    body: form,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Yuklash xatosi')
  }
  return res.json()
}

// ── Tariffs ───────────────────────────────────────────────────────────────────

export async function fetchTariffs()        { return request('/tariffs') }
export async function createTariff(p)       { return request('/tariffs', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateTariff(id, p)   { return request(`/tariffs/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function deleteTariff(id)      { return request(`/tariffs/${id}`, { method: 'DELETE' }) }
export async function fetchTariffChanges(params = {}) {
  const q = new URLSearchParams(params)
  return request(`/tariff-changes${q.toString() ? '?' + q : ''}`)
}

// ── Finance ───────────────────────────────────────────────────────────────────

export async function fetchFinanceMonthly(month, year) {
  return request(`/finance/monthly?month=${month}&year=${year}`)
}
export async function fetchFinanceTrend(month, year, months = 6) {
  return request(`/finance/trend?month=${month}&year=${year}&months=${months}`)
}

// ── Kassa (kun kesimidagi naqd oqim) ─────────────────────────────────────────

export async function fetchCashbox(month, year) {
  return request(`/cashbox?month=${month}&year=${year}`)
}
export async function fetchCashboxDay(day) {
  return request(`/cashbox/day?date=${day}`)
}

// ── Kompyuter berish (bron) ───────────────────────────────────────────────────

export async function fetchComputers() { return request('/computers') }
export async function createComputer(data) {
  return request('/computers', { method: 'POST', body: JSON.stringify(data) })
}
export async function createComputersBulk(data) {
  return request('/computers/bulk', { method: 'POST', body: JSON.stringify(data) })
}
export async function updateComputer(id, data) {
  return request(`/computers/${id}`, { method: 'PATCH', body: JSON.stringify(data) })
}
export async function deleteComputer(id) {
  return request(`/computers/${id}`, { method: 'DELETE' })
}
export async function searchComputerStudents(q) {
  return request(`/computers/students?q=${encodeURIComponent(q || '')}`)
}
export async function giveComputer(id, data) {
  return request(`/computers/${id}/give`, { method: 'POST', body: JSON.stringify(data) })
}
export async function returnComputer(rentalId, data = {}) {
  return request(`/computer-rentals/${rentalId}/return`, { method: 'POST', body: JSON.stringify(data) })
}
export async function fetchComputerRentals(params = {}) {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v)
  return request(`/computer-rentals?${q}`)
}

// ── Today Attendance ──────────────────────────────────────────────────────────

export async function fetchTodayGroups(targetDate) {
  const q = targetDate ? `?target_date=${targetDate}` : ''
  return request(`/attendance/today${q}`)
}

// ── Expenses ──────────────────────────────────────────────────────────────────

export async function fetchExpenses(month, year) {
  const q = new URLSearchParams()
  if (month) q.set('month', month)
  if (year)  q.set('year', year)
  return request(`/expenses${q.toString() ? '?' + q : ''}`)
}
export async function fetchExpenseStaffOptions() { return request('/expenses/staff-options') }
export async function createExpense(p)      { return request('/expenses', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateExpense(id, p)  { return request(`/expenses/${id}`, { method: 'PUT', body: JSON.stringify(p) }) }
export async function deleteExpense(id)     { return request(`/expenses/${id}`, { method: 'DELETE' }) }

// ── Salary (xodimlar oyligi) ────────────────────────────────────────────────────

export async function fetchSalaryOverview(month, year) {
  return request(`/salary?month=${month}&year=${year}`)
}
export async function fetchMySalary(month, year) {
  return request(`/salary/me?month=${month}&year=${year}`)
}
export async function fetchMySalaryAnalytics(month, year, months = 6) {
  return request(`/salary/me/analytics?month=${month}&year=${year}&months=${months}`)
}
export async function setStaffSalary(userId, salary, month, year) {
  const q = (month && year) ? `?month=${month}&year=${year}` : ''
  return request(`/salary/${userId}${q}`, { method: 'PUT', body: JSON.stringify({ salary }) })
}
export async function setStaffInternship(userId, month, year) {
  return request(`/salary/${userId}?month=${month}&year=${year}`, {
    method: 'PUT', body: JSON.stringify({ salary: 0, is_internship: true }),
  })
}
export async function clearSalaryOverride(userId, month, year) {
  return request(`/salary/${userId}/override?month=${month}&year=${year}`, { method: 'DELETE' })
}
export async function fetchSalaryBreakdown(userId, month, year) {
  return request(`/salary/${userId}/breakdown?month=${month}&year=${year}`)
}

// ── Group certificates (dizaynli sertifikat) ────────────────────────────────

export async function fetchGroupCertificates(groupId) {
  return request(`/groups/${groupId}/certificates`)
}
export async function fetchMyCertificateGroups() {
  return request(`/teacher/certificates`)
}
export async function generateGroupCertificates(groupId, payload) {
  return request(`/groups/${groupId}/certificates/generate`, { method: 'POST', body: JSON.stringify(payload) })
}
export async function saveGroupCertificates(groupId, items) {
  return request(`/groups/${groupId}/certificates`, { method: 'PUT', body: JSON.stringify({ items }) })
}

// ── Stats ─────────────────────────────────────────────────────────────────────

export async function fetchTeacherSalaries(month, year) {
  return request(`/stats/teacher-salaries?month=${month}&year=${year}`)
}

export async function fetchTeacherDashboard(month, year) {
  const q = new URLSearchParams()
  if (month) q.set('month', month)
  if (year)  q.set('year', year)
  return request(`/teacher/dashboard${q.toString() ? '?' + q : ''}`)
}

export async function fetchStatsOverview(year) {
  const q = year ? `?year=${year}` : ''
  return request(`/stats/overview${q}`)
}

// Oylik o'quvchi o'sishi — dashboard'dagi "o'sish" bloki uchun.
export async function fetchStudentGrowth(year) {
  const q = year ? `?year=${year}` : ''
  return request(`/stats/student-growth${q}`)
}

// Yuklab-olish URL'lari uzoq muddatli kirish tokenini emas, har safar olinadigan qisqa
// muddatli (2 daqiqa) `download` tokenini query-parametrda ishlatadi — token sizib chiqsa ham
// deyarli darhol yaroqsiz bo'ladi. Shu sababli bu funksiyalar async.
async function downloadToken() {
  const { token: t } = await request('/auth/download-token')
  return t
}

export async function exportExcelUrl(month, year) {
  const q = new URLSearchParams()
  if (month) q.set('month', month)
  if (year)  q.set('year', year)
  q.set('_token', await downloadToken())
  return withBranch(`${API_BASE}/stats/export/excel?${q}`)
}

// Tashqi xarajatlar — to'lovlar eksportidan alohida fayl. category: '' | 'other' | 'salary'.
export async function exportExpensesExcelUrl(month, year, category) {
  const q = new URLSearchParams()
  if (month) q.set('month', month)
  if (year)  q.set('year', year)
  if (category) q.set('category', category)
  q.set('_token', await downloadToken())
  return withBranch(`${API_BASE}/expenses/export/excel?${q}`)
}

export async function receiptUrl(paymentId) {
  return withBranch(`${API_BASE}/payments/${paymentId}/receipt?_token=${await downloadToken()}`)
}

// URL async yasalgani uchun oynani avval (foydalanuvchi bosishida) ochamiz — popup-blocker
// aks holda keyinchalik ochilgan oynani bloklardi — keyin URL tayyor bo'lgach yo'naltiramiz.
export async function openDownload(urlPromise) {
  const w = window.open('', '_blank')
  try {
    const url = await urlPromise
    if (w) w.location = url
    else window.location = url
  } catch (e) {
    if (w) w.close()
    throw e
  }
}

// ── Student visits — Notifications (keldi/ketdi) ──────────────────────────────

export async function fetchVisits({ visit_date, student_id } = {}) {
  const q = new URLSearchParams()
  if (visit_date) q.set('visit_date', visit_date)
  if (student_id) q.set('student_id', student_id)
  return request(`/visits${q.toString() ? '?' + q : ''}`)
}
export async function createVisit(p) { return request('/visits', { method: 'POST', body: JSON.stringify(p) }) }

export async function uploadStudentFacePhoto(studentId, file) {
  const form = new FormData()
  form.append('file', file)
  const res = await fetch(`${API_BASE}/students/${studentId}/face-photo`, {
    method: 'POST',
    headers: bareAuth(),
    body: form,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Yuklash xatosi')
  }
  return res.json()
}

// ── Special chegirmalar ───────────────────────────────────────────────────────

export async function fetchSpecialDiscounts(studentId) {
  const q = studentId ? `?student_id=${studentId}` : ''
  return request(`/special-discounts${q}`)
}
export async function createSpecialDiscount(p)     { return request('/special-discounts', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateSpecialDiscount(id, p) { return request(`/special-discounts/${id}`, { method: 'PATCH', body: JSON.stringify(p) }) }
export async function deleteSpecialDiscount(id)    { return request(`/special-discounts/${id}`, { method: 'DELETE' }) }

// ── Holidays (dam olish kunlari) ──────────────────────────────────────────────

export async function fetchHolidays(year) {
  const q = year ? `?year=${year}` : ''
  return request(`/holidays${q}`)
}
export async function createHoliday(p)  { return request('/holidays', { method: 'POST', body: JSON.stringify(p) }) }
export async function deleteHoliday(id) { return request(`/holidays/${id}`, { method: 'DELETE' }) }

// ── Akademik: baholar / izohlar / sertifikatlar / tadbirlar ──────────────────

export async function fetchAcademicOptions() { return request('/academic/options') }

export async function fetchGrades(params = {}) {
  const q = new URLSearchParams()
  if (params.student_id) q.set('student_id', params.student_id)
  if (params.group_id)   q.set('group_id', params.group_id)
  return request(`/grades${q.toString() ? '?' + q : ''}`)
}
export async function createGrade(p)     { return request('/grades', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateGrade(id, p) { return request(`/grades/${id}`, { method: 'PATCH', body: JSON.stringify(p) }) }
export async function deleteGrade(id)    { return request(`/grades/${id}`, { method: 'DELETE' }) }

export async function fetchFeedbacks(studentId, status) {
  const params = new URLSearchParams()
  if (studentId) params.set('student_id', studentId)
  if (status) params.set('status', status)
  const q = params.toString()
  return request(`/teacher-feedbacks${q ? `?${q}` : ''}`)
}
export async function updateFeedbackStatus(id, status) {
  return request(`/teacher-feedbacks/${id}/status`, { method: 'PATCH', body: JSON.stringify({ status }) })
}
export async function fetchFeedbackNewCount() { return request('/teacher-feedbacks/new-count') }
export async function createFeedback(p)     { return request('/teacher-feedbacks', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateFeedback(id, p) { return request(`/teacher-feedbacks/${id}`, { method: 'PATCH', body: JSON.stringify(p) }) }
export async function deleteFeedback(id)    { return request(`/teacher-feedbacks/${id}`, { method: 'DELETE' }) }

export async function fetchPaymentNotes(studentId) {
  const q = studentId ? `?student_id=${studentId}` : ''
  return request(`/payment-notes${q}`)
}
export async function createPaymentNote(p)  { return request('/payment-notes', { method: 'POST', body: JSON.stringify(p) }) }
export async function deletePaymentNote(id) { return request(`/payment-notes/${id}`, { method: 'DELETE' }) }

export async function uploadCertificatePdf(file) {
  const form = new FormData()
  form.append('file', file)
  const res = await fetch(`${API_BASE}/certificates/upload`, {
    method: 'POST',
    headers: bareAuth(),
    body: form,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Yuklash xatosi')
  }
  return res.json()   // { file_url }
}

export async function fetchCertificates(studentId) {
  const q = studentId ? `?student_id=${studentId}` : ''
  return request(`/certificates${q}`)
}
export async function createCertificate(p)     { return request('/certificates', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateCertificate(id, p) { return request(`/certificates/${id}`, { method: 'PATCH', body: JSON.stringify(p) }) }
export async function deleteCertificate(id)    { return request(`/certificates/${id}`, { method: 'DELETE' }) }

export async function fetchEvents()        { return request('/events') }
export async function createEvent(p)       { return request('/events', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateEvent(id, p)   { return request(`/events/${id}`, { method: 'PATCH', body: JSON.stringify(p) }) }
export async function deleteEvent(id)      { return request(`/events/${id}`, { method: 'DELETE' }) }

// ── Coinlar ──────────────────────────────────────────────────────────────────

export async function fetchCoinSummary()      { return request('/coins/summary') }
export async function giveCoins(p)            { return request('/coins/give', { method: 'POST', body: JSON.stringify(p) }) }
export async function giveCoinsGroup(p)       { return request('/coins/give-group', { method: 'POST', body: JSON.stringify(p) }) }
export async function deductCoins(p)          { return request('/coins/deduct', { method: 'POST', body: JSON.stringify(p) }) }
export async function fetchCoinTransactions(studentId) {
  const q = studentId ? `?student_id=${studentId}` : ''
  return request(`/coins/transactions${q}`)
}
export async function fetchCoinTotals()       { return request('/coins/totals') }
export async function cancelCoinTransaction(id) { return request(`/coins/transactions/${id}`, { method: 'DELETE' }) }

// ── Homework (uy vazifasi) ────────────────────────────────────────────────────

export async function fetchNextLesson(groupId) { return request(`/groups/${groupId}/next-lesson`) }
export async function fetchHomeworks(groupId)  { return request(`/groups/${groupId}/homeworks`) }
export async function createHomework(groupId, p) {
  return request(`/groups/${groupId}/homeworks`, { method: 'POST', body: JSON.stringify(p) })
}
export async function fetchHomeworkSubmissions(homeworkId) { return request(`/homeworks/${homeworkId}/submissions`) }
export async function gradeHomeworkSubmission(homeworkId, studentId, p) {
  return request(`/homeworks/${homeworkId}/submissions/${studentId}`, { method: 'PATCH', body: JSON.stringify(p) })
}

// ── Minar Space (space.minaracademy.uz o'quvchi ilovasi) hisoblari ──────────

export async function fetchMinarAccountGroups() {
  // SPACE staff selector returns all active groups, without CRM list pagination.
  return request('/space/admin/account-groups')
}
export async function fetchMinarAccounts(params = {}) {
  const q = new URLSearchParams()
  if (params.group_id) q.set('group_id', params.group_id)
  if (params.q)         q.set('q', params.q)
  if (params.active !== undefined) q.set('active', params.active)
  return request(`/space/admin/accounts${q.toString() ? '?' + q : ''}`)
}
export async function createMinarAccount(p) {
  return request('/space/admin/accounts', { method: 'POST', body: JSON.stringify(p) })
}
export async function createMinarAccountsBulk(p) {
  return request('/space/admin/accounts/bulk', { method: 'POST', body: JSON.stringify(p) })
}
export async function resetMinarPassword(studentId) {
  return request(`/space/admin/accounts/${studentId}/reset-password`, { method: 'POST' })
}
export async function issueMinarQrCards(p) {
  return request('/space/admin/accounts/qr', { method: 'POST', body: JSON.stringify(p) })
}
export async function patchMinarAccount(studentId, p) {
  return request(`/space/admin/accounts/${studentId}`, { method: 'PATCH', body: JSON.stringify(p) })
}

// Space kirishini ommaviy o'chirish/yoqish: group_id yo'q — barcha akkauntlar
export async function fetchSpaceLock() {
  return request('/space/admin/space-lock')
}
export async function setSpaceLock(p) {
  return request('/space/admin/space-lock', { method: 'POST', body: JSON.stringify(p) })
}

// ── Ota-ona akkauntlari (mobil ilova uchun) ──────────────────────────────────

export async function fetchParents(search) {
  const q = search ? `?search=${encodeURIComponent(search)}` : ''
  return request(`/parents${q}`)
}
export async function createParent(p)            { return request('/parents', { method: 'POST', body: JSON.stringify(p) }) }
export async function updateParent(id, p)        { return request(`/parents/${id}`, { method: 'PATCH', body: JSON.stringify(p) }) }
export async function resetParentPassword(id, p) { return request(`/parents/${id}/reset-password`, { method: 'POST', body: JSON.stringify(p || {}) }) }
export async function linkParentChild(id, studentId) {
  return request(`/parents/${id}/children`, { method: 'POST', body: JSON.stringify({ student_id: studentId }) })
}
export async function unlinkParentChild(id, studentId) {
  return request(`/parents/${id}/children/${studentId}`, { method: 'DELETE' })
}
// Akkauntni o'chirish: login/parol darhol ishlamaydi (qaytarib bo'lmaydi)
export async function deleteParent(id) { return request(`/parents/${id}`, { method: 'DELETE' }) }
export async function bulkCreateParents(items) {
  return request('/parents/bulk', { method: 'POST', body: JSON.stringify({ items }) })
}
// Login/parollar faylini serverda yasatib (xlsx | pdf), brauzerda yuklab olish. Fayl hech qayerda saqlanmaydi.
export async function downloadParentCredentials(format, rows) {
  let res
  try {
    res = await fetch(`${API_BASE}/parents/credentials-export`, {
      method: 'POST', headers: authHeaders(), body: JSON.stringify({ format, rows }),
    })
  } catch { throw new Error("Serverga ulanib bo'lmadi") }
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(typeof err.detail === 'string' ? err.detail : (formatValidationDetail(err.detail) || "Fayl yaratib bo'lmadi"))
  }
  const blob = await res.blob()
  const name = (res.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || `ota-ona-login-parollar.${format}`
  const url = URL.createObjectURL(blob)
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}
export async function broadcastToParents(text) {
  return request('/parents/broadcast', { method: 'POST', body: JSON.stringify({ text }) })
}
export async function fetchParentAbsences() { return request('/parent-engagement/absence-explanations') }
export async function reviewParentAbsence(id, payload) {
  return request(`/parent-engagement/absence-explanations/${id}`, { method: 'PATCH', body: JSON.stringify(payload) })
}
export async function fetchParentQuestions() { return request('/parent-engagement/teacher-questions') }
export async function replyParentQuestion(id, body) {
  return request(`/parent-engagement/teacher-questions/${id}/replies`, { method: 'POST', body: JSON.stringify({ body }) })
}
export async function fetchParentEngagementStudents() { return request('/parent-engagement/students') }
export async function fetchStudentWeeklySummary(studentId, weekStart) {
  return request(`/parent-engagement/students/${studentId}/weekly-summary?week_start=${encodeURIComponent(weekStart)}`)
}
export async function saveStudentWeeklyRecommendation(studentId, weekStart, text) {
  return request(`/parent-engagement/students/${studentId}/weekly-recommendations/${encodeURIComponent(weekStart)}`,
    { method: 'PUT', body: JSON.stringify({ text }) })
}
export async function broadcastToStaff(text) {
  return request('/users/broadcast', { method: 'POST', body: JSON.stringify({ text }) })
}

// ── Audit ogohlantirishlar ────────────────────────────────────────────────────

export async function fetchStaffOptions()    { return request('/staff-options') }
export async function setStaffTelegramChatId(id, telegram_chat_id) {
  return request(`/staff-options/${id}/telegram`, { method: 'PATCH', body: JSON.stringify({ telegram_chat_id }) })
}
export async function promoteStaffToTeacher(id) {
  return request(`/staff-options/${id}/promote-to-teacher`, { method: 'POST' })
}
export async function fetchDisciplineCodes() { return request('/discipline-codes') }
export async function fetchStaffWarnings(staffId) {
  const q = staffId ? `?staff_id=${staffId}` : ''
  return request(`/staff-warnings${q}`)
}
export async function createStaffWarning(p)   { return request('/staff-warnings', { method: 'POST', body: JSON.stringify(p) }) }
export async function resendStaffWarning(id)  { return request(`/staff-warnings/${id}/resend`, { method: 'POST' }) }
export async function cancelStaffWarning(id)  { return request(`/staff-warnings/${id}/cancel`, { method: 'POST' }) }
export async function fetchMyWarnings()       { return request('/staff-warnings/mine') }

// ── Bot boshqaruvi (Xodimlar/Rollar/Sozlamalar/Admin-CEO — bot.db'dan) ──────────

export async function fetchBotEmployees()  { return request('/bot/employees') }
export async function fetchBotRoles()      { return request('/bot/roles') }
export async function createBotRole(p)     { return request('/bot/roles', { method: 'POST', body: JSON.stringify(p) }) }
export async function toggleBotRole(id)    { return request(`/bot/roles/${id}/toggle`, { method: 'PATCH' }) }
export async function setBotEmployeeRole(employeeId, roleId) {
  return request(`/bot/employees/${employeeId}/role`, { method: 'POST', body: JSON.stringify({ role_id: roleId }) })
}
export async function setBotEmployeeAdmin(employeeId, tier) {
  return request(`/bot/employees/${employeeId}/admin`, { method: 'POST', body: JSON.stringify({ tier }) })
}
export async function fetchBotSetting(key)      { return request(`/bot/settings/${key}`) }
export async function setBotSetting(key, value) {
  return request(`/bot/settings/${key}`, { method: 'PUT', body: JSON.stringify({ value }) })
}
export async function sendInvestorStatsNow() {
  return request('/bot/investor/send-now', { method: 'POST' })
}
export async function createBotInviteLink(tier) {
  return request('/bot/invite-links', { method: 'POST', body: JSON.stringify({ tier }) })
}

// ── Chatbot inbox (bot orqali kelgan/yuborilgan xabarlar) ───────────────────────
export async function fetchBotChats(search) {
  const q = search ? `?search=${encodeURIComponent(search)}` : ''
  return request(`/bot/chats${q}`)
}
export async function fetchBotChatMessages(chatId, { page = 1, page_size = 50 } = {}) {
  return request(`/bot/chats/${chatId}/messages?page=${page}&page_size=${page_size}`)
}


// ── Moliya bo'limi (Finans roli) ─────────────────────────────────────────────

function qs(params = {}) {
  const q = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => { if (v !== '' && v != null) q.set(k, v) })
  const s = q.toString()
  return s ? `?${s}` : ''
}

export const finance = {
  me:              ()          => request('/finance/me'),
  dashboard:       (p)         => request(`/finance/dashboard${qs(p)}`),
  accounts:        ()          => request('/finance/accounts'),
  createAccount:   (b)         => request('/finance/accounts', { method: 'POST', body: JSON.stringify(b) }),
  updateAccount:   (id, b)     => request(`/finance/accounts/${id}`, { method: 'PATCH', body: JSON.stringify(b) }),
  categories:      ()          => request('/finance/categories'),
  createCategory:  (b)         => request('/finance/categories', { method: 'POST', body: JSON.stringify(b) }),
  updateCategory:  (id, b)     => request(`/finance/categories/${id}`, { method: 'PATCH', body: JSON.stringify(b) }),
  staff:           ()          => request('/finance/staff'),
  groups:          ()          => request('/finance/groups'),
  students:        (search)    => request(`/finance/students${qs({ search })}`),
  student:         (id)        => request(`/finance/students/${id}`),
  expected:        (p)         => request(`/finance/expected${qs(p)}`),
  transactions:    (p)         => request(`/finance/transactions${qs(p)}`),
  transaction:     (id)        => request(`/finance/transactions/${id}`),
  createIncome:    (b)         => request('/finance/income', { method: 'POST', body: JSON.stringify(b) }),
  createExpense:   (b)         => request('/finance/expenses', { method: 'POST', body: JSON.stringify(b) }),
  confirm:         (id)        => request(`/finance/transactions/${id}/confirm`, { method: 'POST' }),
  cancel:          (id, reason) => request(`/finance/transactions/${id}/cancel`, { method: 'POST', body: JSON.stringify({ reason }) }),
  refund:          (id, b)     => request(`/finance/transactions/${id}/refund`, { method: 'POST', body: JSON.stringify(b) }),
  adjust:          (id, b)     => request(`/finance/transactions/${id}/adjust`, { method: 'POST', body: JSON.stringify(b) }),
  transfer:        (b)         => request('/finance/transfers', { method: 'POST', body: JSON.stringify(b) }),
  debts:           (p)         => request(`/finance/debts${qs(p)}`),
  report:          (kind, p)   => request(`/finance/reports/${kind}${qs(p)}`),
  audit:           (p)         => request(`/finance/audit${qs(p)}`),
  reconcile:       ()          => request('/finance/reconcile'),
  updateSettings:  (b)         => request('/finance/settings', { method: 'PUT', body: JSON.stringify(b) }),
  userPermissions: (id)        => request(`/finance/users/${id}/permissions`),
  setUserPermissions: (id, permissions) => request(`/finance/users/${id}/permissions`, { method: 'PUT', body: JSON.stringify({ permissions }) }),
  async uploadDocument(file) {
    const fd = new FormData()
    fd.append('file', file)
    const res = await fetch(`${API_BASE}/finance/documents`, {
      method: 'POST', headers: bareAuth(), body: fd,
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) throw Object.assign(new Error(typeof data.detail === 'string' ? data.detail : 'Fayl yuklanmadi'), { status: res.status })
    return data
  },
  // Eksport — token URL'da emas, sarlavhada yuboriladi; fayl blob sifatida saqlanadi.
  async exportReport(kind, params, format) {
    const res = await fetch(`${API_BASE}/finance/reports/${kind}/export${qs({ ...params, format })}`, {
      headers: bareAuth(),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      throw new Error(typeof err.detail === 'string' ? err.detail : "Eksport qilib bo'lmadi")
    }
    const blob = await res.blob()
    const name = (res.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || `moliya-${kind}.${format}`
    const url = URL.createObjectURL(blob)
    const a = Object.assign(document.createElement('a'), { href: url, download: name })
    document.body.appendChild(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 2000)
  },
}

// SPACE workflows: authenticated CRM transport, including protected downloads.
export const spaceStaff = {
  get: path => request('/space/admin'+path),
  save: (path,body,method='POST') => request('/space/admin'+path,{method,body:JSON.stringify(body)}),
  async download(path,name){
    const r=await fetch(API_BASE+'/space/admin'+path,{headers:bareAuth()})
    if(!r.ok){const e=await r.json().catch(()=>({}));throw new Error(e.message||e.detail||'Yuklab bo‘lmadi')}
    const url=URL.createObjectURL(await r.blob());const a=Object.assign(document.createElement('a'),{href:url,download:name});document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000)
  }
}

export async function fetchCoinBudgets() { return request('/coins/budgets') }
