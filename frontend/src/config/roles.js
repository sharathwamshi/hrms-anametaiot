
export const ROLES = {
  SUPER_ADMIN: "super_admin",
  ADMIN: "admin",
  MANAGER: "manager",
  TEAM_LEAD: "team_lead",
  DEVELOPER: "developer",
  TESTER_QA: "tester_qa",
  SCRUM_MASTER: "scrum_master",
  BUSINESS_ANALYST: "business_analyst",
  HR: "hr",
  HR_EXECUTIVE: "hr_executive",
  HR_RECRUITER: "hr_recruiter",
  EMPLOYEE: "employee",
  CONTRACT_EMPLOYEE: "contract_employee",
  HR_OPERATIONS: "hr_operations",
  FINANCE_ACCOUNTS: "finance_accounts",
  OPERATIONS: "operations",
};
export const ALL_ROLES = Object.values(ROLES);
export const RESIGNATION_POLICY_ROLES = ALL_ROLES.filter(
  (role) => ![ROLES.EMPLOYEE, ROLES.CONTRACT_EMPLOYEE].includes(role),
);
export const CTC_MANAGEMENT_ROLES = [
  ROLES.HR_OPERATIONS,
  ROLES.SUPER_ADMIN,
  ROLES.MANAGER,
  ROLES.FINANCE_ACCOUNTS,
  ROLES.OPERATIONS,
  ROLES.HR,
  ROLES.HR_EXECUTIVE,
];
export const CTC_HIGHER_OFFICIAL_ROLES = [
  ROLES.MANAGER,
  ROLES.FINANCE_ACCOUNTS,
  ROLES.HR_OPERATIONS,
  ROLES.OPERATIONS,
  ROLES.HR,
  ROLES.HR_EXECUTIVE,
  ROLES.SUPER_ADMIN,
];
export const PAYROLL_MANAGEMENT_ROLES = [ROLES.FINANCE_ACCOUNTS, ROLES.OPERATIONS, ROLES.SUPER_ADMIN];
// Contract Payroll (days → draft payslips → manual publish). Managers see only their own contract users.
export const CONTRACT_PAYROLL_ROLES = [ROLES.FINANCE_ACCOUNTS, ROLES.OPERATIONS, ROLES.MANAGER, ROLES.SUPER_ADMIN];

// Super Admin passes every role check in the app (mirrors the backend).
export const isSuperAdmin = (user) => user?.role === ROLES.SUPER_ADMIN;
export const hasRole = (user, roles) => isSuperAdmin(user) || roles.includes(user?.role);

export const ROLE_LABELS = {
  [ROLES.SUPER_ADMIN]: "Super Admin",
  [ROLES.ADMIN]: "Admin",
  [ROLES.MANAGER]: "Manager",
  [ROLES.TEAM_LEAD]: "Team Lead",
  [ROLES.DEVELOPER]: "Developer",
  [ROLES.TESTER_QA]: "Tester / QA",
  [ROLES.SCRUM_MASTER]: "Scrum Master",
  [ROLES.BUSINESS_ANALYST]: "Business Analyst",
  [ROLES.HR]: "HR",
  [ROLES.HR_RECRUITER]: "HR Recruiter",
  [ROLES.HR_EXECUTIVE]: "HR Executive",
  [ROLES.EMPLOYEE]: "Employee",
  [ROLES.CONTRACT_EMPLOYEE]: "Contract Employee",
  [ROLES.HR_OPERATIONS]: "HR Operations",
  [ROLES.FINANCE_ACCOUNTS]: "Finance & Accounts",
  [ROLES.OPERATIONS]: "Operations",
};

// Which nav items each role sees. Every role gets Dashboard + Profile.
export const NAV_BY_ROLE = {
  [ROLES.SUPER_ADMIN]: [
    "admin", "dashboard", "employees", "attendance", "leave", "payslips", "recruitment", "allCandidates",
    "recruiters", "vendors", "allPlacements", "announcements", "resignation", "assets", "insurance", "profile",
  ],
  [ROLES.HR_OPERATIONS]: [
    "dashboard", "employees", "attendance", "leave", "payslips", "recruitment",
    "allCandidates", "recruiters", "vendors", "allPlacements", "announcements",
    "assets", "insurance", "resignation", "profile",
  ],
  [ROLES.MANAGER]: [
    "dashboard", "employees", "attendance", "leave", "payslips", "recruitment",
    "allCandidates", "recruiters", "vendors", "allPlacements", "announcements", "insurance", "resignation", "profile",
  ],
  [ROLES.FINANCE_ACCOUNTS]: [
    "dashboard", "employees", "attendance", "leave", "payslips", "allCandidates", "recruiters",
    "vendors", "allPlacements", "announcements", "insurance", "resignation", "profile",
  ],
  [ROLES.OPERATIONS]: [
    "dashboard", "attendance", "assets", "employees", "vendors", "payslips", "announcements", "resignation", "profile",
  ],
  [ROLES.HR_RECRUITER]: [
    "dashboard", "attendance", "leave", "payslips", "recruitment", "allCandidates", "announcements", "resignation", "profile",
  ],
  [ROLES.EMPLOYEE]: [
    "home", "myAttendance", "leave", "announcements", "resignation", "payslips", "insurance", "profile",
  ],
  [ROLES.CONTRACT_EMPLOYEE]: [
    "dashboard", "payslips", "announcements", "insurance", "engagement", "profile",
  ],
  [ROLES.ADMIN]: ["dashboard", "announcements", "profile"],
  [ROLES.TEAM_LEAD]: ["dashboard", "announcements", "profile"],
  [ROLES.DEVELOPER]: ["dashboard", "announcements", "profile"],
  [ROLES.TESTER_QA]: ["dashboard", "announcements", "profile"],
  [ROLES.SCRUM_MASTER]: ["dashboard", "announcements", "profile"],
  [ROLES.BUSINESS_ANALYST]: ["dashboard", "announcements", "profile"],
  [ROLES.HR]: ["dashboard", "employees", "announcements", "profile"],
  [ROLES.HR_EXECUTIVE]: ["dashboard", "employees", "announcements", "profile"],
};

export const NAV_ITEMS = {
  admin: { path: "/admin", label: "Admin Console", icon: "\u2699" },
  dashboard: { path: "/", label: "Dashboard", icon: "\u25A6" },
  home: { path: "/", label: "Home", icon: "\u25A6" },
  employees: { path: "/employees", label: "Employees", icon: "\u25A5" },
  attendance: { path: "/attendance", label: "Attendance", icon: "\u23F1" },
  myAttendance: { path: "/attendance", label: "My Attendance", icon: "\u23F1" },
  team: { path: "/attendance?tab=team", label: "Team", icon: "\u25A5" },
  reports: { path: "/attendance?tab=reports", label: "Reports", icon: "\u25A4" },
  leave: { path: "/leave", label: "Leave", icon: "\u2708" },
  resignation: { path: "/resignation", label: "Resignation", icon: "\u21AA" },
  engagement: { path: "/resignation", label: "End of Engagement", icon: "\u21AA" },
  payslips: { path: "/payroll", label: "Payslips", icon: "\u20B9" },
  insurance: { path: "/insurance", label: "Insurance", icon: "\u2665" },
  recruitment: { path: "/recruitment", label: "Recruitment", icon: "\u2605" },
  allCandidates: { path: "/all-candidates", label: "All Candidates", icon: "\u25A4" },
  recruiters: { path: "/recruiters", label: "Recruiters", icon: "\u2691" },
  allPlacements: { path: "/all-placements", label: "All Placements", icon: "\u{1F517}" },
  vendors: { path: "/vendors", label: "Vendors", icon: "\u{1F3E2}" },
  announcements: { path: "/announcements", label: "Announcements", icon: "\u266A" },
  assets: { path: "/assets", label: "Assets", icon: "\u2726" },
  profile: { path: "/profile", label: "My Profile", icon: "\u25CF" },
};
