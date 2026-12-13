import {
  faBook, faUserGraduate, faUsers, faCreditCard,
  faChartBar, faCalendarCheck, faTag, faWallet, faUserShield,
  faChalkboardTeacher, faHeadset, faBullseye,
  faRightLeft, faBookOpen, faGraduationCap, faCommentDots, faPeopleRoof,
  faTriangleExclamation, faRobot, faBuilding, faComments, faMoneyBillWave,
  faSitemap, faListCheck, faUsersGear, faCashRegister, faDesktop,
  faRocket, faChartPie, faArrowDownLong, faFileInvoiceDollar, faBuildingColumns,
  faFileLines, faClockRotateLeft, faHandHoldingDollar, faMobileScreen, faCalendarDays,
  faHouse, faAddressBook, faSackDollar, faTags, faGear, faEnvelopeOpenText, faIdBadge,
  faCircleExclamation, faMoneyBillTransfer, faLayerGroup, faBookBookmark,
  faMoneyCheckDollar, faCartShopping, faPercent,
} from '@fortawesome/free-solid-svg-icons'

/**
 * Navigatsiya — YAGONA manba.
 *
 * Ilgari har bir tugma Sidebar.jsx ichida qo'lda `{isHunter && ...}` kabi
 * shartlar bilan o'ralgan edi: "kim nimani ko'radi" degan savolga javob berish
 * uchun 500 qatorli JSX'ni o'qib chiqish kerak edi va yangi sahifa qo'shilganda
 * shartni unutish oson edi. Endi ro'yxat ma'lumot sifatida shu yerda.
 *
 * MUHIM: bu yerdagi `roles` ro'yxatlari eski JSX shartlarining aynan
 * ko'chirmasi — hech kimning ruxsati kengaymagan yoki toraymagan.
 * Backend baribir har bir endpoint'ni mustaqil tekshiradi (asosiy himoya shu).
 */

const ALL = ['admin', 'support_teacher', 'teacher', 'hunter', 'sales', 'call_center', 'audit', 'finance']
const EXCEPT = (...roles) => ALL.filter(r => !roles.includes(r))

/**
 * Modul rangi — har bir bo'limning semantik ohangi.
 *
 * Bu rang yon panelda DOIM ko'rinmaydi: tinch holatda barcha ikonkalar
 * neytral kulrang (#667085). Rang faqat sichqoncha element ustida bo'lganda
 * paydo bo'ladi. Sabab oddiy: agar 19 ta navigatsiya elementi bir vaqtda
 * rang-barang bo'lsa, rang hech narsani anglatmay qoladi va ko'z charchaydi.
 * Faol element esa brend binafshasida — "siz shu yerdasiz" bitta ma'noda.
 *
 * Qiymatlar `styles.css` dagi `--mod-*` token'lariga mos.
 */
const TONE = {
  dashboard: 'var(--mod-dashboard)', leads: 'var(--mod-leads)',
  students: 'var(--mod-students)',   groups: 'var(--mod-groups)',
  attendance: 'var(--mod-attendance)', payments: 'var(--mod-payments)',
  finance: 'var(--mod-finance)',     salary: 'var(--mod-salary)',
  expenses: 'var(--mod-expenses)',   academic: 'var(--mod-academic)',
  notifications: 'var(--mod-notifications)', chatbot: 'var(--mod-chatbot)',
  users: 'var(--mod-users)',         audit: 'var(--mod-audit)',
  settings: 'var(--mod-settings)',
}

export const NAV_GROUPS = [
  {
    id: 'home',
    label: 'Bosh sahifa',
    icon: faHouse,
    items: [
      { key: 'teacher_dashboard', label: 'Mening guruhlarim', icon: faChalkboardTeacher, tone: TONE.dashboard, roles: ['teacher'] },
      { key: 'dashboard',         label: 'Dashboard',         icon: faChartBar,          tone: TONE.dashboard, roles: ['admin'] },
    ],
  },
  {
    id: 'crm',
    label: 'CRM',
    icon: faAddressBook,
    items: [
      { key: 'work_center',   label: 'Ishlarim',      icon: faListCheck,   tone: TONE.attendance,    roles: ['hunter', 'call_center', 'admin'] },
      { key: 'team_activity', label: 'Jamoa faoliyati', icon: faUsersGear, tone: TONE.users,         roles: ['admin'] },
      { key: 'leads',         label: 'Lidlar',        icon: faBullseye,    tone: TONE.leads,         roles: ['hunter', 'sales', 'call_center', 'admin'] },
      // "Notifications" ilgari ikki xil narsani anglatardi (bu sahifa + Leads
      // ichidagi qo'ng'iroq menyusi). Bu sahifa aslida kelish-ketish jurnali.
      { key: 'tree',          label: 'Tree',          icon: faSitemap,     tone: TONE.leads,         roles: ['hunter', 'sales', 'call_center', 'admin'] },
      { key: 'notifications', label: 'Kelish-ketish', icon: faRightLeft,   tone: TONE.attendance,    roles: ['hunter', 'sales', 'call_center', 'admin'] },
      { key: 'chatbot',       label: 'Chatbot',       icon: faComments,    tone: TONE.chatbot,       roles: ['hunter', 'admin'] },
      { key: 'feedbacks',     label: 'Izohlar',       icon: faCommentDots, tone: TONE.notifications, roles: ['call_center', 'admin'], badge: 'feedback' },
      { key: 'parents',       label: 'Ota-onalar',    icon: faPeopleRoof,  tone: TONE.students,      roles: ['hunter', 'admin'] },
      { key: 'parent_engagement', label: 'Ota-ona murojaatlari', icon: faEnvelopeOpenText,
        tone: TONE.notifications, roles: ['admin', 'support_teacher', 'teacher', 'hunter'] },
      { key: 'computers',     label: 'Kompyuterlar',  icon: faDesktop,     tone: TONE.groups,        roles: ['hunter', 'admin'] },
    ],
  },
  {
    id: 'education',
    label: "Ta'lim",
    icon: faGraduationCap,
    items: [
      { key: 'students',         label: 'Talabalar',      icon: faUserGraduate,     tone: TONE.students,   roles: ['admin', 'support_teacher', 'hunter', 'sales', 'call_center'] },
      { key: 'groups',           label: 'Guruhlar',       icon: faUsers,            tone: TONE.groups,     roles: ['admin', 'support_teacher', 'hunter', 'sales', 'call_center'], alsoActiveOn: ['group_detail'] },
      { key: 'group_calendar',   label: 'Kalendar',       icon: faCalendarDays,     tone: TONE.groups,     roles: ['admin', 'support_teacher', 'hunter', 'sales', 'call_center', 'teacher'] },
      { key: 'today_attendance', label: 'Bugungi darslar', icon: faCalendarCheck,   tone: TONE.attendance, roles: EXCEPT('audit', 'finance') },
      { key: 'academic',         label: 'Baholar va izohlar', icon: faGraduationCap, tone: TONE.academic,   roles: ['admin', 'support_teacher', 'teacher'] },
      { key: 'lessons',          label: 'Dars rejalari',  icon: faBook,             tone: TONE.academic,   roles: ['admin', 'support_teacher', 'teacher'], expandable: 'categories' },
      { key:'space_study',label:'SPACE ta’lim',icon:faBookOpen,tone:TONE.academic,roles:['admin','support_teacher','teacher'] },
      { key:'space_orders',label:'SPACE buyurtmalari',icon:faCartShopping,tone:TONE.students,roles:['admin','support_teacher'] },
      { key: 'minar_accounts',   label: 'Minar Space',    icon: faRocket,           tone: TONE.students,   roles: ['admin', 'support_teacher', 'teacher'] },
    ],
  },
  {
    // Moliya bo'limi (Finans roli). `perm` — qo'shimcha ravishda shu huquq
    // ham bo'lishi kerak (backend/finance/permissions.py; admin — hammasi).
    id: 'fin',
    label: 'Moliya',
    icon: faSackDollar,
    items: [
      { key: 'fin_overview', label: "Umumiy ko'rinish",    icon: faChartPie,          tone: TONE.finance,  roles: ['admin', 'finance'], perm: 'finance.dashboard' },
      { key: 'fin_income',   label: 'Kirimlar',            icon: faArrowDownLong,     tone: TONE.payments, roles: ['admin', 'finance'], perm: ['finance.clients', 'finance.income'] },
      { key: 'fin_expenses', label: 'Xarajatlar',          icon: faHandHoldingDollar, tone: TONE.expenses, roles: ['admin', 'finance'], perm: 'finance.expense' },
      { key: 'fin_debts',    label: 'Qarzdorlik',          icon: faFileInvoiceDollar, tone: TONE.finance,  roles: ['admin', 'finance'], perm: 'finance.debts' },
      { key: 'fin_accounts', label: 'Kassa va hisoblar',   icon: faBuildingColumns,   tone: TONE.payments, roles: ['admin', 'finance'] },
      { key: 'fin_reports',  label: 'Hisobotlar',          icon: faFileLines,         tone: TONE.finance,  roles: ['admin', 'finance'], perm: 'finance.reports' },
      { key: 'fin_history',  label: 'Operatsiyalar tarixi', icon: faClockRotateLeft,  tone: TONE.audit,    roles: ['admin', 'finance'], perm: 'finance.audit' },
    ],
  },
  {
    id: 'finance',
    label: "To'lov va tariflar",
    icon: faTags,
    items: [
      { key: 'payments',         label: "To'lovlar",         icon: faCreditCard,     tone: TONE.payments, roles: ['admin', 'hunter'] },
      { key: 'expenses',         label: 'Xarajatlar',        icon: faMoneyBillTransfer,        tone: TONE.expenses, roles: ['admin', 'hunter'] },
      { key: 'cashbox',          label: 'Kassa',             icon: faCashRegister,   tone: TONE.payments, roles: ['admin'] },
      { key: 'finance',          label: 'Moliya hisoboti',   icon: faWallet,         tone: TONE.finance,  roles: ['admin'] },
      { key: 'tariffs',          label: 'Tariflar',          icon: faTag,            tone: TONE.finance,  roles: ['admin'] },
      { key: 'courses',          label: 'Kurslar',           icon: faLayerGroup,       tone: TONE.finance,  roles: ['admin'] },
      { key: 'special',          label: 'Special chegirma',  icon: faPercent,           tone: TONE.finance,  roles: ['admin'] },
      { key: 'teacher_salaries', label: "O'qituvchi maoshi", icon: faMoneyCheckDollar, tone: TONE.salary, roles: ['admin'] },
      { key: 'salary',           label: 'Ish haqi',          icon: faMoneyBillWave,  tone: TONE.salary,   roles: ['admin'] },
    ],
  },
  {
    id: 'people',
    label: 'Xodimlar',
    icon: faIdBadge,
    items: [
      { key: 'employees',      label: 'Xodimlar',           icon: faIdBadge,               tone: TONE.audit, roles: ['audit', 'admin'] },
      { key: 'audit_warnings', label: 'Ogohlantirishlar',   icon: faTriangleExclamation, tone: TONE.audit, roles: ['audit', 'admin'] },
      { key: 'my_warnings',    label: 'Ogohlantirishlarim', icon: faCircleExclamation, tone: TONE.audit, roles: EXCEPT('audit', 'admin') },
      { key: 'users',          label: 'Foydalanuvchilar',   icon: faUserShield,          tone: TONE.users, roles: ['admin'] },
    ],
  },
  {
    id: 'system',
    label: 'Tizim',
    icon: faGear,
    items: [
      { key: 'branches', label: 'Filiallar', icon: faBuilding, tone: TONE.settings, roles: ['admin'] },
      { key: 'bot_admin', label: 'Bot boshqaruvi', icon: faRobot, tone: TONE.settings, roles: ['admin'] },
      { key:'space_guides',label:'Yo‘riqnomalar',icon:faBookBookmark,tone:TONE.settings,roles:['admin'] },
      { key: 'parent_release', label: 'Mobil ilova', icon: faMobileScreen, tone: TONE.settings, roles: ['admin'] },
    ],
  },
]

/** `perm` — bitta huquq yoki ro'yxat (kamida bittasi bo'lsa yetarli). */
export function hasPerm(perms, perm) {
  if (!perm) return true
  const need = Array.isArray(perm) ? perm : [perm]
  return need.some(p => (perms || []).includes(p))
}

/** Rolga (va moliya huquqlariga) ko'rinadigan guruh/elementlar (bo'sh guruhlar tushib qoladi). */
/** Telegram bot boshqaruvi — bot xodimlari/sozlamalari faqat asosiy filialniki.
 *  Chatbot inbox esa har filialda ochiladi (faqat o'z filiali suhbatlari). */
export const BOT_PAGES = ['bot_admin']

/** Asosiy bo'lmagan filial xodimi (branch_is_default === false) bot sahifalarini ko'rmaydi. */
export function hideBotPages(groups, user) {
  if (user?.branch_is_default !== false) return groups
  return groups
    .map(g => ({ ...g, items: g.items.filter(i => !BOT_PAGES.includes(i.key)) }))
    .filter(g => g.items.length > 0)
}

export function navForRole(role, perms = []) {
  return NAV_GROUPS
    .map(g => ({ ...g, items: g.items.filter(i => i.roles.includes(role) && hasPerm(perms, i.perm)) }))
    .filter(g => g.items.length > 0)
}

/** Sahifa kaliti bo'yicha uni o'z ichiga olgan guruh id'sini topadi. */
export function groupIdForPage(role, page, perms = []) {
  for (const g of navForRole(role, perms)) {
    if (g.items.some(i => i.key === page || i.alsoActiveOn?.includes(page))) return g.id
  }
  return null
}

/** Global qidiruv / command palette uchun tekis ro'yxat. */
export function flatNav(role, perms = []) {
  return navForRole(role, perms).flatMap(g => g.items.map(i => ({ ...i, group: g.label })))
}
