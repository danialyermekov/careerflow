const icon = path => <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">{path}</svg>

export const NAV_ICONS = {
  best: icon(<><rect x="3" y="3" width="7" height="9" rx="1" /><rect x="14" y="3" width="7" height="5" rx="1" /><rect x="14" y="12" width="7" height="9" rx="1" /><rect x="3" y="16" width="7" height="5" rx="1" /></>),
  all: icon(<path d="M4 6h10M4 12h16M4 18h7" />),
  roadmap: icon(<><path d="M4 19.5V5a2 2 0 0 1 2-2h14v16H6a2 2 0 0 0-2 2z" /><path d="M8 7h8M8 11h6" /></>),
  history: icon(<><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>),
  start: icon(<><circle cx="12" cy="12" r="9" /><path d="M12 8v8M8 12h8" /></>),
  applications: icon(<><path d="M22 2 11 13" /><path d="M22 2l-7 20-4-9-9-4z" /></>),
  market: icon(<path d="M3 17l6-6 4 4 8-9M15 6h6v6" />),
  professions: icon(<><rect x="3" y="7" width="18" height="13" rx="2" /><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" /></>),
  skills: icon(<path d="M12 3 2 8l10 5 10-5zM2 13l10 5 10-5" />),
  cities: icon(<><path d="M12 21s7-6.2 7-11.5A7 7 0 0 0 5 9.500C5 14.8 12 21 12 21z" /><circle cx="12" cy="9.5" r="2.5" /></>),
  salaries: icon(<><rect x="2.5" y="6" width="19" height="12" rx="2" /><circle cx="12" cy="12" r="2.5" /><path d="M6 12h.01M18 12h.01" /></>),
  juniors: icon(<><path d="M12 21v-9" /><path d="M12 12c0-4 3-6 8-6 0 4-3 6-8 6zM12 15c0-3-2.5-5-7-5 0 3 2.5 5 7 5z" /></>),
  sql: icon(<><ellipse cx="12" cy="5.5" rx="8" ry="2.5" /><path d="M4 5.500v13c0 1.4 3.6 2.5 8 2.500s8-1.1 8-2.500v-13M4 12c0 1.4 3.6 2.5 8 2.500s8-1.1 8-2.5" /></>),
  python: icon(<path d="M8 7l-5 5 5 5M16 7l5 5-5 5" />),
  feedback: icon(<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />),
}
