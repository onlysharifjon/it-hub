import { lazy, Suspense, useEffect, useState } from 'react'
import { Toaster } from 'react-hot-toast'
import Sidebar from './components/Sidebar'
import Topbar from './components/Topbar'
import Login from './components/Login'
const Lessons = lazy(() => import('./components/Lessons'))
const Students = lazy(() => import('./components/Students'))
const StudentDetail = lazy(() => import('./components/StudentDetail'))
const Groups = lazy(() => import('./components/Groups'))
const GroupDetail = lazy(() => import('./components/GroupDetail'))
const Payments = lazy(() => import('./components/Payments'))
const Dashboard = lazy(() => import('./components/Dashboard'))
const Tariffs = lazy(() => import('./components/Tariffs'))
const Courses = lazy(() => import('./components/Courses'))
const Branches = lazy(() => import('./components/Branches'))
const Finance = lazy(() => import('./components/Finance'))
const TodayAttendance = lazy(() => import('./components/TodayAttendance'))
const Users = lazy(() => import('./components/Users'))
const TeacherSalaries = lazy(() => import('./components/TeacherSalaries'))
const Salary = lazy(() => import('./components/Salary'))
const TeacherDashboard = lazy(() => import('./components/TeacherDashboard'))
const Expenses = lazy(() => import('./components/Expenses'))
const Cashbox = lazy(() => import('./components/Cashbox'))
const Computers = lazy(() => import('./components/Computers'))
const Leads = lazy(() => import('./components/Leads'))
const Tree = lazy(() => import('./components/Tree'))
const WorkCenter = lazy(() => import('./components/WorkCenter'))
const TeamActivity = lazy(() => import('./components/TeamActivity'))
const Special = lazy(() => import('./components/Special'))
const Academic = lazy(() => import('./components/Academic'))
const FeedbackInbox = lazy(() => import('./components/FeedbackInbox'))
const Notifications = lazy(() => import('./components/Notifications'))
const ChatBot = lazy(() => import('./components/ChatBot'))
const Parents = lazy(() => import('./components/Parents'))
const ParentEngagement = lazy(() => import('./components/ParentEngagement'))
const SpaceWorkflows = lazy(() => import('./components/SpaceWorkflows'))
const SpaceOrders = lazy(() => import('./components/SpaceWorkflows').then(m=>({default:m.SpaceOrders})))
const SpaceGuides = lazy(() => import('./components/SpaceGuides'))
const MinarAccounts = lazy(() => import('./components/MinarAccounts'))
import PublicIntake from './components/PublicIntake'
const WeekCalendar = lazy(() => import('./components/WeekCalendar'))
const Employees = lazy(() => import('./components/Employees'))
const AuditWarnings = lazy(() => import('./components/AuditWarnings'))
const MyWarnings = lazy(() => import('./components/MyWarnings'))
const BotAdmin = lazy(() => import('./components/BotAdmin'))
const ParentReleaseControl = lazy(() => import('./components/ParentReleaseControl'))
const FinOverview = lazy(() => import('./components/finance/FinOverview'))
const FinIncome = lazy(() => import('./components/finance/FinIncome'))
const FinExpenses = lazy(() => import('./components/finance/FinExpenses'))
const FinDebts = lazy(() => import('./components/finance/FinDebts'))
const FinAccounts = lazy(() => import('./components/finance/FinAccounts'))
const FinReports = lazy(() => import('./components/finance/FinReports'))
const FinHistory = lazy(() => import('./components/finance/FinHistory'))
import { fetchMe, login as apiLogin, setToken, getBranchId, setBranchId } from './api'
import { BOT_PAGES, NAV_GROUPS, flatNav, hasPerm } from './constants/nav'

function readHash() {
  const raw = window.location.hash.replace('#', '').trim()
  if (raw.startsWith('space_guides/')) return 'space_guides'
  return raw || 'lessons'
}

// Har bir sahifa qaysi rollar uchun ochiq — Sidebar.jsx dagi navigatsiya
// tugmalarining ko'rinish shartlariga mos (bir joyda saqlanadi). Bu yerda
// yo'q sahifa — cheklovsiz (masalan profil/parol o'zgartirish kabi umumiy
// sahifalar bo'lsa). Maqsad: ruxsati yo'q sahifaga hash orqali (eski link,
// bookmark, qo'lda yozish) kirib, backend 403 "Ruxsat yo'q" bilan urilib
// qolishning oldini olish — buning o'rniga rolga mos boshlang'ich sahifaga
// qaytariladi.
const PAGE_ACCESS = {
  space_study: ['admin','support_teacher','teacher'],
  space_orders: ['admin','support_teacher'],
  space_guides: ['admin'],
  lessons:          ['admin', 'support_teacher', 'teacher'],
  students:         ['admin', 'support_teacher', 'hunter', 'sales', 'call_center'],
  student_detail:   ['admin', 'support_teacher', 'hunter', 'sales', 'call_center'],
  groups:           ['admin', 'support_teacher', 'hunter', 'sales', 'call_center'],
  // group_detail — LMS rollariga QO'SHIMCHA teacher ham kiradi (o'z guruhi, GroupDetail/backend o'zi tekshiradi)
  group_detail:     ['admin', 'support_teacher', 'hunter', 'sales', 'call_center', 'teacher'],
  payments:         ['admin', 'hunter'],
  dashboard:        ['admin'],
  teacher_salaries: ['admin'],
  salary:           ['admin'],
  expenses:         ['admin', 'hunter'],
  cashbox:          ['admin'],
  tariffs:          ['admin'],
  courses:          ['admin'],
  finance:          ['admin'],
  special:          ['admin'],
  users:            ['admin'],
  bot_admin:        ['admin'],
  parent_release:   ['admin'],
  teacher_dashboard: ['teacher'],
  group_calendar:   ['admin', 'support_teacher', 'hunter', 'sales', 'call_center', 'teacher'],
  today_attendance: ['admin', 'support_teacher', 'teacher', 'hunter', 'sales', 'call_center'],
  leads:            ['admin', 'hunter', 'sales', 'call_center'],
  tree:             ['admin', 'hunter', 'sales', 'call_center'],
  work_center:      ['admin', 'hunter', 'call_center'],
  team_activity:    ['admin'],
  notifications:    ['admin', 'hunter', 'sales', 'call_center'],
  chatbot:          ['admin', 'hunter'],
  parents:          ['admin', 'hunter'],
  parent_engagement: ['admin', 'support_teacher', 'teacher', 'hunter'],
  minar_accounts:   ['admin', 'support_teacher', 'teacher'],
  computers:        ['admin', 'hunter'],
  feedbacks:        ['admin', 'call_center'],
  academic:         ['admin', 'support_teacher', 'teacher'],
  employees:        ['admin', 'audit'],
  audit_warnings:   ['admin', 'audit'],
  my_warnings:      ['support_teacher', 'teacher', 'hunter', 'sales', 'call_center', 'finance'],
  fin_overview:     ['admin', 'finance'],
  fin_income:       ['admin', 'finance'],
  fin_expenses:     ['admin', 'finance'],
  fin_debts:        ['admin', 'finance'],
  fin_accounts:     ['admin', 'finance'],
  fin_reports:      ['admin', 'finance'],
  fin_history:      ['admin', 'finance'],
}

const DEFAULT_PAGE_BY_ROLE = {
  admin:           'lessons',
  support_teacher: 'lessons',
  teacher:         'teacher_dashboard',
  hunter:          'payments',
  sales:           'leads',
  call_center:     'leads',
  audit:           'employees',
  finance:         'fin_overview',
}

// Moliya sahifalari qo'shimcha ravishda huquq talab qiladi (nav.js dagi `perm`).
const PAGE_PERM = Object.fromEntries(NAV_GROUPS.flatMap(g => g.items).filter(i => i.perm).map(i => [i.key, i.perm]))

function pageAllowedForRole(page, role, perms) {
  const allowed = PAGE_ACCESS[page]
  if (!allowed) return true   // ro'yxatda yo'q sahifa — cheklanmagan
  return allowed.includes(role) && hasPerm(perms, PAGE_PERM[page])
}

function defaultPage(user) {
  const preferred = DEFAULT_PAGE_BY_ROLE[user.role] || 'lessons'
  if (pageAllowedForRole(preferred, user.role, user.finance_permissions)) return preferred
  return flatNav(user.role, user.finance_permissions)[0]?.key || preferred
}

// Ommaviy (auth talab qilmaydigan) qabul formasi: #intake/<slug>
function readIntakeSlug() {
  const raw = window.location.hash.replace('#', '').trim()
  const m = raw.match(/^intake\/([A-Za-z0-9_-]+)$/)
  return m ? m[1] : null
}

function ScrollToTop() {
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    const el = document.querySelector('.content')
    if (!el) return
    const onScroll = () => setVisible(el.scrollTop > 50)
    el.addEventListener('scroll', onScroll)
    return () => el.removeEventListener('scroll', onScroll)
  }, [])
  if (!visible) return null
  return (
    <button
      className="scroll-top-btn"
      onClick={() => document.querySelector('.content')?.scrollTo({ top: 0, behavior: 'smooth' })}
      title="Tepaga"
    >
      ↑
    </button>
  )
}

function App() {
  const [currentUser, setCurrentUser] = useState(null)
  const [isAuthed, setIsAuthed] = useState(Boolean(localStorage.getItem('token')))
  const [activePage, setActivePage] = useState(readHash)
  const [selectedCategory, setSelectedCategory] = useState('foundation')
  const [selectedGroup, setSelectedGroup] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem('selectedGroup')) || null } catch { return null }
  })
  // Guruh qaysi sahifadan ochilgani — "Orqaga" o'sha sahifaga qaytarishi uchun
  // (masalan o'qituvchi "Mening guruhlarim"dan ochsa, admin-only "Guruhlar"ga
  // emas, "Mening guruhlarim"ga qaytishi kerak).
  const [groupDetailOrigin, setGroupDetailOrigin] = useState(() => sessionStorage.getItem('groupDetailOrigin') || 'groups')
  const [selectedStudent, setSelectedStudent] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem('selectedStudent')) || null } catch { return null }
  })
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [intakeSlug, setIntakeSlug] = useState(readIntakeSlug)
  // Tanlangan filial — o'zgarganda joriy sahifa qayta yuklanadi (key orqali)
  const [branchKey, setBranchKey] = useState(getBranchId())

  useEffect(() => {
    function onBranch(e) {
      setBranchKey(e.detail || '')
      // Ochiq talaba/guruh boshqa filialniki bo'lishi mumkin — ro'yxatga qaytamiz
      const page = readHash()
      if (page === 'student_detail') { setSelectedStudent(null); handleNavigate('students') }
      if (page === 'group_detail') { setSelectedGroup(null); handleNavigate('groups') }
    }
    window.addEventListener('branch-change', onBranch)
    return () => window.removeEventListener('branch-change', onBranch)
  }, [])

  // Sync state when user navigates with browser back/forward
  useEffect(() => {
    function onHashChange() {
      setIntakeSlug(readIntakeSlug())
      const page = readHash()
      setActivePage(page)
      if (page !== 'group_detail') setSelectedGroup(null)
      if (page !== 'student_detail') setSelectedStudent(null)
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  useEffect(() => {
    if (isAuthed) {
      fetchMe().then(setCurrentUser).catch(() => handleLogout())
    }
  }, [isAuthed])

  // Rolga ruxsat etilmagan sahifaga (eski hash/bookmark, qo'lda yozilgan
  // link) tushib qolinsa — backend 403 "Ruxsat yo'q" bilan urilib, bo'sh/
  // xato holatda qolish o'rniga, rolga mos boshlang'ich sahifaga qaytaradi.
  useEffect(() => {
    if (!currentUser) return
    if (!pageAllowedForRole(activePage, currentUser.role, currentUser.finance_permissions)
        || (currentUser.branch_is_default === false && BOT_PAGES.includes(activePage))) {
      handleNavigate(defaultPage(currentUser))
    }
  }, [currentUser, activePage])

  async function handleLogin({ username, password }) {
    try {
      await apiLogin(username, password)
      setIsAuthed(true)
    } catch (err) {
      setIsAuthed(false)
      throw err  // let Login.jsx inspect err.detail for block/expiry
    }
  }

  function handleLogout() {
    setToken(null)
    setBranchId('')
    setIsAuthed(false)
    setCurrentUser(null)
    sessionStorage.removeItem('selectedGroup')
    sessionStorage.removeItem('selectedStudent')
    window.location.hash = 'lessons'
    setActivePage('lessons')
  }

  function handleNavigate(page) {
    window.location.hash = page
    setActivePage(page)
    setSidebarOpen(false)
  }

  useEffect(() => {
    const content = document.querySelector('.content')
    if (content) content.scrollTop = 0
  }, [activePage])

  // Ommaviy qabul formasi — auth talab qilinmaydi
  if (intakeSlug) {
    return (
      <>
        <Toaster position="top-right" />
        <PublicIntake slug={intakeSlug} />
      </>
    )
  }

  if (!isAuthed) {
    return (
      <div className="app-shell login-mode">
        <Toaster position="top-right" />
        <Login onSuccess={handleLogin} />
      </div>
    )
  }

  return (
    <div className="app-shell" data-role={currentUser?.role}>
      <a href="#main-content" className="skip-link" onClick={e => { e.preventDefault(); document.getElementById('main-content')?.focus() }}>Asosiy kontentga o'tish</a>
      <Toaster position="top-right" />

      {sidebarOpen && <div className="sidebar-overlay" onClick={() => setSidebarOpen(false)} />}

      <Sidebar
        selectedCategory={selectedCategory}
        onSelectCategory={setSelectedCategory}
        currentUser={currentUser}
        activePage={activePage}
        onNavigate={handleNavigate}
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
      />

      <ScrollToTop />
      <main className="content" id="main-content" tabIndex={-1}>
        <Topbar
          activePage={activePage}
          currentUser={currentUser}
          onNavigate={handleNavigate}
          onAvatarUpdate={setCurrentUser}
          onLogout={handleLogout}
          onToggleMenu={() => setSidebarOpen(o => !o)}
        />

        {/* `data-module` — sahifaning semantik rangini beradi (styles.css
            dagi [data-module] qoidalari). Sarlavha ikonkasi va sahifaga xos
            urg'ular shu bitta atributdan rang oladi; hech bir sahifa o'z
            rangini qo'lda yozmaydi. */}
        <Suspense fallback={<div className="workspace-route-loading" role="status"><span /><p>Sahifa yuklanmoqda…</p></div>}>
        <div className="page-anim" data-module={activePage} key={`${activePage}:${branchKey}`}>
          {activePage === 'lessons' && (
            <Lessons category={selectedCategory} onSelectCategory={setSelectedCategory} currentUser={currentUser} />
          )}
          {activePage === 'students' && (
            <Students currentUser={currentUser} onOpenStudent={s => {
              sessionStorage.setItem('selectedStudent', JSON.stringify(s))
              setSelectedStudent(s)
              window.location.hash = 'student_detail'
              setActivePage('student_detail')
            }} />
          )}
          {activePage === 'student_detail' && selectedStudent && (
            <StudentDetail
              student={selectedStudent}
              onBack={() => handleNavigate('students')}
              currentUser={currentUser}
              onChanged={s => { setSelectedStudent(s); sessionStorage.setItem('selectedStudent', JSON.stringify(s)) }}
            />
          )}
          {activePage === 'student_detail' && !selectedStudent && (
            <Students currentUser={currentUser} onOpenStudent={s => {
              sessionStorage.setItem('selectedStudent', JSON.stringify(s))
              setSelectedStudent(s)
              window.location.hash = 'student_detail'
              setActivePage('student_detail')
            }} />
          )}
          {activePage === 'groups' && (
            <Groups onOpenGroup={g => {
              sessionStorage.setItem('selectedGroup', JSON.stringify(g))
              sessionStorage.setItem('groupDetailOrigin', 'groups')
              setSelectedGroup(g)
              setGroupDetailOrigin('groups')
              window.location.hash = 'group_detail'
              setActivePage('group_detail')
            }} />
          )}
          {activePage === 'group_detail' && selectedGroup && (
            <GroupDetail group={selectedGroup} onBack={() => handleNavigate(groupDetailOrigin)} currentUser={currentUser} />
          )}
          {activePage === 'group_detail' && !selectedGroup && (
            <Groups onOpenGroup={g => {
              sessionStorage.setItem('selectedGroup', JSON.stringify(g))
              sessionStorage.setItem('groupDetailOrigin', 'groups')
              setSelectedGroup(g)
              setGroupDetailOrigin('groups')
              window.location.hash = 'group_detail'
              setActivePage('group_detail')
            }} />
          )}
          {activePage === 'payments' && <Payments currentUser={currentUser} />}
          {activePage === 'dashboard' && <Dashboard onNavigate={handleNavigate} />}
          {activePage === 'teacher_salaries' && <TeacherSalaries />}
          {activePage === 'salary' && <Salary />}
          {activePage === 'expenses' && <Expenses currentUser={currentUser} />}
          {activePage === 'cashbox' && <Cashbox onNavigate={handleNavigate} />}
          {activePage === 'computers' && <Computers />}
          {activePage === 'tariffs' && <Tariffs />}
          {activePage === 'courses' && <Courses />}
          {activePage === 'finance' && <Finance onNavigate={handleNavigate} />}
          {activePage === 'teacher_dashboard' && (
            <TeacherDashboard currentUser={currentUser} onNavigate={handleNavigate} onOpenGroup={g => {
              sessionStorage.setItem('selectedGroup', JSON.stringify(g))
              sessionStorage.setItem('groupDetailOrigin', 'teacher_dashboard')
              setSelectedGroup(g)
              setGroupDetailOrigin('teacher_dashboard')
              window.location.hash = 'group_detail'
              setActivePage('group_detail')
            }} />
          )}
          {activePage === 'group_calendar' && (
            <WeekCalendar currentUser={currentUser} onOpenGroup={g => {
              sessionStorage.setItem('selectedGroup', JSON.stringify(g))
              sessionStorage.setItem('groupDetailOrigin', 'group_calendar')
              setSelectedGroup(g)
              setGroupDetailOrigin('group_calendar')
              window.location.hash = 'group_detail'
              setActivePage('group_detail')
            }} />
          )}
          {activePage === 'today_attendance' && (
            <TodayAttendance currentUser={currentUser} onOpenGroup={g => {
              sessionStorage.setItem('selectedGroup', JSON.stringify(g))
              sessionStorage.setItem('groupDetailOrigin', 'today_attendance')
              setSelectedGroup(g)
              setGroupDetailOrigin('today_attendance')
              window.location.hash = 'group_detail'
              setActivePage('group_detail')
            }} />
          )}
          {activePage === 'leads' && <Leads currentUser={currentUser} />}
          {activePage === 'tree' && <Tree currentUser={currentUser} />}
          {activePage === 'work_center' && <WorkCenter currentUser={currentUser} />}
          {activePage === 'team_activity' && <TeamActivity />}
          {activePage === 'special' && <Special />}
          {activePage === 'academic' && <Academic currentUser={currentUser} />}
          {activePage === 'feedbacks' && <FeedbackInbox currentUser={currentUser} />}
          {activePage === 'notifications' && <Notifications />}
          {activePage === 'chatbot' && <ChatBot currentUser={currentUser} />}
          {activePage === 'parents' && <Parents currentUser={currentUser} />}
          {activePage === 'parent_engagement' && <ParentEngagement />}
          {activePage === 'space_study' && <SpaceWorkflows currentUser={currentUser}/>}
          {activePage === 'space_orders' && <SpaceOrders/>}
          {activePage === 'space_guides' && <SpaceGuides/>}
          {activePage === 'minar_accounts' && <MinarAccounts currentUser={currentUser} />}
          {activePage === 'users' && <Users currentUser={currentUser} />}
          {activePage === 'employees' && <Employees currentUser={currentUser} />}
          {activePage === 'audit_warnings' && <AuditWarnings currentUser={currentUser} />}
          {activePage === 'my_warnings' && <MyWarnings />}
          {activePage === 'bot_admin' && <BotAdmin />}
          {activePage === 'branches' && <Branches currentUser={currentUser} />}
          {activePage === 'parent_release' && <ParentReleaseControl />}
          {activePage === 'fin_overview' && <FinOverview currentUser={currentUser} onNavigate={handleNavigate} />}
          {activePage === 'fin_income' && <FinIncome currentUser={currentUser} />}
          {activePage === 'fin_expenses' && <FinExpenses currentUser={currentUser} />}
          {activePage === 'fin_debts' && <FinDebts currentUser={currentUser} />}
          {activePage === 'fin_accounts' && <FinAccounts currentUser={currentUser} />}
          {activePage === 'fin_reports' && <FinReports currentUser={currentUser} />}
          {activePage === 'fin_history' && <FinHistory currentUser={currentUser} />}
        </div>
        </Suspense>
      </main>
    </div>
  )
}

export default App
