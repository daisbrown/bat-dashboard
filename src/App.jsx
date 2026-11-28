import { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle, ArrowDownLeft, ArrowUpRight, Bell, CalendarDays, Check,
  ChevronDown, ChevronLeft, ChevronRight, CircleHelp, Clock3, CreditCard,
  EyeOff, FileText, Filter, Inbox, LockKeyhole, Mail, MoreHorizontal,
  Plus, Search, Settings2, ShieldCheck, Sparkles, WalletCards, X,
} from 'lucide-react';

const DEFAULT_DEAL_SEARCH = '{\n  "schema_version": 1,\n  "name": "75-inch 120Hz TV, $500–$1,000",\n  "enabled": true,\n  "match": {\n    "product_type": "television",\n    "attributes": {\n      "screen_size_inches": {"equals": 75},\n      "refresh_rate_hz": {"min": 120},\n      "display_technology": {"any_of": ["mini_led", "oled"]}\n    },\n    "price": {"currency": "USD", "min": 500, "max": 1000}\n  }\n}';

const initialItems = [
  { id: 1, kind: 'bill', merchant: 'Northstar Energy', sender: 'billing@northstar.example', title: 'Your December electric statement is ready', amount: 86.42, due: '2026-12-02', date: '2026-11-25', status: 'upcoming', account: 'Personal', reason: 'Message says payment is due December 2.' },
  { id: 2, kind: 'bill', merchant: 'Harbor Internet', sender: 'notices@harbor.example', title: 'Internet service payment reminder', amount: 64.99, due: '2026-12-04', date: '2026-11-26', status: 'upcoming', account: 'Personal', reason: 'Reminder includes an explicit due date and amount.' },
  { id: 3, kind: 'notice', merchant: 'CloudBox', sender: 'team@cloudbox.example', title: 'Your storage plan renews next week', amount: 2.99, due: '2026-12-08', date: '2026-11-24', status: 'upcoming', account: 'Other', reason: 'Renewal notice; confirm the date and amount.' },
  { id: 4, kind: 'charge', merchant: 'Amazon Marketplace', sender: 'auto-confirm@amazon.example', title: 'Order confirmation · 3 items', amount: 34.17, due: null, date: '2026-11-24', status: 'observed', account: 'Personal', reason: 'Order confirmation contains an explicit total.' },
  { id: 5, kind: 'notice', merchant: 'Metro Water', sender: 'service@metrowater.example', title: 'Scheduled maintenance in your area', amount: null, due: '2026-12-05', date: '2026-11-23', status: 'upcoming', account: 'Other', reason: 'Service notice includes a scheduled date.' },
];

const nav = [
  { id: 'overview', label: 'Overview', icon: Inbox },
  { id: 'calendar', label: 'Calendar', icon: CalendarDays },
  { id: 'bills', label: 'Bills & notices', icon: FileText },
  { id: 'charges', label: 'Purchases', icon: CreditCard },
  { id: 'offers', label: 'Deals', icon: Sparkles },
  { id: 'lookout', label: 'Email Lookout', icon: Search },
];

const money = (n) => n == null ? '—' : new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(n);
const shortDate = (s) => s ? new Date(`${s}T12:00:00`).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) : '';
const dayNumber = (s) => s ? String(new Date(`${s}T12:00:00`).getDate()).padStart(2, '0') : '';

function App() {
  const [page, setPage] = useState('overview');
  const [items, setItems] = useState(initialItems);
  const [hidden, setHidden] = useState([]);
  const [month, setMonth] = useState(new Date(2026, 11, 1));
  const [selected, setSelected] = useState('');
  const [query, setQuery] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
  const [modal, setModal] = useState('');
  const [detailItem, setDetailItem] = useState(null);
  const [toast, setToast] = useState('');
  const [setup, setSetup] = useState(null);
  const [liveData, setLiveData] = useState(false);
  const [dealItems, setDealItems] = useState([]);
  const [dealSearches, setDealSearches] = useState([]);

  const refreshServerState = async () => {
    try {
      const response = await fetch('/api/setup');
      if (!response.ok) return;
      const state = await response.json();
      setSetup(state);
      const [dealRows, searchRows] = await Promise.all([fetch('/api/deals').then((r) => r.ok ? r.json() : []), fetch('/api/deal-searches').then((r) => r.ok ? r.json() : [])]);
      setDealItems(dealRows); setDealSearches(searchRows);
      const connected = state.accounts?.some((account) => account.connected);
      const hasLocalHistory = connected || Boolean(state.last_scan);
      if (hasLocalHistory) {
        const result = await fetch('/api/items');
        if (result.ok) {
          const records = await result.json();
          setItems(records.map((item) => ({ ...item, title: item.subject, due: item.due_date, date: item.message_date, account: item.account_email || item.account_key })));
          setLiveData(true);
        }
      } else {
        setLiveData(false);
      }
      if (hasLocalHistory) {
        const hiddenResponse = await fetch('/api/hidden-senders');
        if (hiddenResponse.ok) setHidden(await hiddenResponse.json());
      }
    } catch { /* The design preview remains usable while the local service is stopped. */ }
  };

  useEffect(() => {
    refreshServerState();
    const timer = window.setInterval(refreshServerState, 2500);
    return () => window.clearInterval(timer);
  }, []);

  const shownItems = items.filter((item) => !hidden.includes(item.sender) && item.status !== 'dismissed');
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    let list = page === 'charges' ? shownItems.filter((i) => i.kind === 'charge')
      : page === 'bills' ? shownItems.filter((i) => i.kind === 'bill' || i.kind === 'notice')
        : page === 'offers' ? shownItems.filter((i) => i.kind === 'offer')
          : shownItems;
    if (q) list = list.filter((i) => `${i.merchant} ${i.title} ${i.sender}`.toLowerCase().includes(q));
    return list;
  }, [items, hidden, page, query]);

  const upcoming = shownItems.filter((i) => ['bill', 'notice'].includes(i.kind) && i.status === 'upcoming' && i.due).sort((a, b) => a.due.localeCompare(b.due));
  const dateKey = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const localToday = dateKey(new Date());
  const sevenDays = new Date(); sevenDays.setDate(sevenDays.getDate() + 7);
  const soonBills = upcoming.filter((i) => i.kind === 'bill' && i.due >= localToday && i.due <= dateKey(sevenDays));
  const overdueBills = upcoming.filter((i) => i.kind === 'bill' && i.due < localToday);
  const dueTotal = soonBills.reduce((sum, i) => sum + (i.amount || 0), 0);
  const threeDays = new Date(); threeDays.setDate(threeDays.getDate() + 3);
  const billReminders = shownItems.filter((item) => item.kind === 'bill' && item.status === 'upcoming' && item.due && item.due <= dateKey(threeDays)).sort((a, b) => a.due.localeCompare(b.due));
  const billsToReview = shownItems.filter((item) => item.kind === 'bill' && item.status === 'upcoming' && item.confidence === 'needs-review' && (!item.due || item.amount == null));
  const paymentConflicts = shownItems.filter((item) => item.kind === 'bill' && item.status === 'upcoming' && item.confidence === 'payment-conflict');
  const monthTitle = month.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
  const firstWeekday = new Date(month.getFullYear(), month.getMonth(), 1).getDay();
  const daysInMonth = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const calendarCells = [...Array(firstWeekday).fill(null), ...Array.from({ length: daysInMonth }, (_, i) => i + 1)];
  while (calendarCells.length % 7) calendarCells.push(null);
  const eventsByDay = new Map();
  upcoming.forEach((item) => eventsByDay.set(item.due, [...(eventsByDay.get(item.due) || []), item]));
  const selectedEvents = eventsByDay.get(selected) || [];

  const flash = (message) => { setToast(message); window.setTimeout(() => setToast(''), 3000); };
  const updateStatus = async (id, status) => {
    if (typeof id !== 'string') { setItems((list) => list.map((i) => i.id === id ? { ...i, status } : i)); return; }
    try {
      const response = await fetch(`/api/items/${encodeURIComponent(id)}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }) });
      if (!response.ok) throw new Error();
      setItems((list) => list.map((i) => i.id === id ? { ...i, status } : i));
      flash('Saved. Similar messages can be flagged in future scans.');
      refreshServerState();
    } catch { flash('Could not save your decision. Please try again.'); }
  };
  const setAutoPay = async (item, enabled) => {
    try {
      const res = await fetch(`/api/items/${encodeURIComponent(item.id)}/autopay`, {method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify({enabled})});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not save AutoPay.');
      const updated = {...item, autopay:enabled, autopay_user_confirmed:enabled, autopay_evidence:enabled ? 'AutoPay confirmed by you.' : 'AutoPay removed by you.'};
      setItems(list => list.map(i => i.id === item.id ? {...i,...updated} : i));
      setDetailItem(current => current?.id === item.id ? {...current,...updated} : current);
      flash(enabled ? 'AutoPay saved for similar bills.' : 'AutoPay and matching pattern removed.');
      refreshServerState();
    } catch (error) { flash(error.message || 'Could not save AutoPay.'); }
  };
  const startDeepScan = async () => {
    try {
      const res = await fetch('/api/scan/deep-15', {method:'POST'});
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not start the deep scan.');
      flash(data.message || '15-day deep scan started.');
      refreshServerState();
    } catch (error) { flash(error.message || 'Could not start the deep scan.'); }
  };
  const hideSender = (item) => {
    setHidden((list) => list.includes(item.sender) ? list : [...list, item.sender]);
    if (typeof item.id === 'string') fetch(`/api/items/${encodeURIComponent(item.id)}/hide-sender`, { method: 'POST' });
    flash(`${item.merchant} hidden from the dashboard`);
  };
  const moveMonth = (delta) => setMonth((m) => new Date(m.getFullYear(), m.getMonth() + delta, 1));

  const pageTitle = nav.find((n) => n.id === page)?.label || 'Overview';

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand-lockup"><span className="brand-mark"><span /></span><span>Bills <i>&</i> Notices</span></div>
      <button className="account-switch" onClick={() => setPage('settings')}>
        <span className="account-avatar">G</span><span className="account-copy"><b>My inboxes</b><small>{setup?.accounts?.filter((a) => a.connected).length || 0} accounts connected</small></span><ChevronDown size={16} />
      </button>
      <div className="nav-label">YOUR SPACE</div>
      <nav className="nav-list" aria-label="Main navigation">
        {nav.map(({ id, label, icon: Icon }) => <button key={id} className={`nav-item ${page === id ? 'active' : ''}`} onClick={() => setPage(id)}>
          <Icon size={18} strokeWidth={1.8} /><span>{label}</span>
          {id === 'bills' && <span className="nav-count">{upcoming.length}</span>}
        </button>)}
      </nav>
      <div className="sidebar-spacer" />
      <div className="privacy-note"><ShieldCheck size={16} /><span><b>Your inbox stays yours</b><small>Messages are processed on this Mac.</small></span></div>
      <button className={`nav-item settings-link ${page === 'settings' ? 'active' : ''}`} onClick={() => setPage('settings')}><Settings2 size={18} /><span>Settings</span></button>
      <div className="sidebar-foot">LOCAL DASHBOARD <span>·</span> V1</div>
    </aside>

    <main className="main-area">
      <header className="topbar">
        <div className="crumb"><span>DASHBOARD</span><ChevronRight size={14} /><b>{pageTitle}</b></div>
        <div className="top-actions">
          {searchOpen && <label className="searchbox"><Search size={16} /><input autoFocus placeholder="Search bills, senders…" value={query} onChange={(e) => setQuery(e.target.value)} /><button onClick={() => { setQuery(''); setSearchOpen(false); }} aria-label="Close search"><X size={15} /></button></label>}
          {!searchOpen && <button className="icon-button" aria-label="Search" onClick={() => setSearchOpen(true)}><Search size={18} /></button>}
          <button className="icon-button notification-button" aria-label="Notifications" onClick={() => flash('No new alerts in this sample view.')}><Bell size={18} /><span /></button>
          <button className="profile-button" onClick={() => setPage('settings')}>GB</button>
        </div>
      </header>

      <div className="content-wrap">
        <div className={`preview-banner ${liveData ? 'live-banner' : ''}`}><span className="preview-dot" /><b>{liveData ? 'LOCAL GMAIL DATA' : 'PREVIEW DATA'}</b><span>{liveData ? setup?.jev?.enabled ? 'Email records stay here; selected excerpts may go to Jev for AI checks.' : 'Read-only email scan. Extracted records stay on this Mac.' : 'These are examples only. Connect Gmail to see your own bills and notices.'}</span><button onClick={() => setPage('settings')}>{liveData ? 'Connection settings' : 'Set up inboxes'} <ArrowUpRight size={14} /></button></div>

        {page === 'overview' && <>
          <section className="welcome-row">
            <div><div className="date-kicker">FRIDAY, NOVEMBER 27</div><h1>Keep the important<br /><em>things in view.</em></h1><p>Your next bills, notices, and charges—together in one private place.</p></div>
            <div className="welcome-actions"><button className="primary-button" onClick={() => setPage('settings')}><Plus size={17} /> {setup?.accounts?.some((account) => account.connected) ? 'Manage Gmail accounts' : 'Connect Gmail'}</button><button className="secondary-button" onClick={startDeepScan} disabled={!setup?.accounts?.some((account) => account.connected) || setup?.scan?.state === 'running'} title={setup?.scan?.state === 'running' ? 'An inbox scan is already running.' : 'Recheck the past 15 days in connected inboxes.'}><Search size={16} /> {setup?.scan?.state === 'running' ? 'Scan in progress' : 'Deep scan: last 15 days'}</button></div>
          </section>

          <section className="summary-row" aria-label="Bill summary">
            <div className="summary-lead"><div className="summary-orb"><span /></div><div><span className="summary-eyebrow">COMING UP</span><strong>{soonBills.length} bills</strong><small>due in the next 7 days{overdueBills.length ? ' · ' + overdueBills.length + ' past due to review' : ''}</small></div></div>
            <div className="summary-stat"><span>AMOUNT DUE SOON</span><strong>{money(dueTotal)}</strong><small>{liveData ? 'Due in the next 7 days' : 'From example messages'}</small></div>
            <div className="summary-stat"><span>IMPORTANT NOTICES</span><strong>{upcoming.filter((i) => i.kind === 'notice').length}</strong><small>Need a quick look</small></div>
            <button className="summary-link" onClick={() => setPage('calendar')}>Open calendar <ArrowUpRight size={15} /></button>
          </section>

          {(billReminders.length > 0 || billsToReview.length > 0 || paymentConflicts.length > 0) && <section className="bill-reminder-strip" aria-live="polite"><div className="bill-reminder-head"><div><span className="date-kicker">BILL CHECK-IN</span><h2>Make sure nothing slipped through.</h2><p>Past-due and near-due bills, payment conflicts, and uncertain bills that need your review.</p></div><button className="text-link" onClick={() => setPage('bills')}>Review all <ArrowUpRight size={14} /></button></div><div className="bill-reminder-list">{billReminders.slice(0, 3).map((item) => <div className="bill-reminder-row" key={item.id}><div><button className="reminder-detail-trigger" onClick={() => setDetailItem(item)} title={reminderPreview(item)}><b>{item.merchant}</b>{item.autopay && <span className="autopay-tag">AutoPay indicated</span>}<small>Hover for details · Click for more</small></button><span>{item.due < localToday ? 'Past due · Due ' + new Date(item.due + 'T12:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : item.due === localToday ? 'Due today · ' + new Date(item.due + 'T12:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : 'Due ' + new Date(item.due + 'T12:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}{item.amount != null ? ' · ' + money(item.amount) : ''}{item.autopay ? ' · Payment not confirmed' : ''}{item.date ? ' · Email ' + new Date(item.date + 'T12:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : ' · Email date unavailable'}</span></div><div className="reminder-actions"><button className="secondary-button" onClick={() => setAutoPay(item, !item.autopay_user_confirmed)}>{item.autopay_user_confirmed ? 'Remove AutoPay' : 'Remember AutoPay'}</button><button className="secondary-button" onClick={() => updateStatus(item.id, 'dismissed')}>Not a bill</button><button className="secondary-button" onClick={() => updateStatus(item.id, 'paid')}>Mark paid</button></div></div>)}{paymentConflicts.slice(0, 3).map((item) => <div className="bill-reminder-row review conflict" key={'conflict-' + item.id}><div><button className="reminder-detail-trigger" onClick={() => setDetailItem(item)} title={reminderPreview(item)}><b>{item.merchant}{item.autopay ? ' · AutoPay' : ''} · Payment conflict</b><small>Hover for details · Click for more</small></button><span>{item.evidence}{item.date ? ' · Email ' + new Date(item.date + 'T12:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : ' · Email date unavailable'}</span></div><div className="reminder-actions"><button className="secondary-button" onClick={() => setAutoPay(item, !item.autopay_user_confirmed)}>{item.autopay_user_confirmed ? 'Remove AutoPay' : 'Remember AutoPay'}</button><button className="secondary-button" onClick={() => updateStatus(item.id, 'dismissed')}>Not a bill</button><button className="secondary-button" onClick={() => setDetailItem(item)}>Review</button></div></div>)}{billsToReview.slice(0, 3).map((item) => <div className="bill-reminder-row review" key={'review-' + item.id}><div><button className="reminder-detail-trigger" onClick={() => setDetailItem(item)} title={reminderPreview(item)}><b>{item.merchant}{item.autopay ? ' · AutoPay' : ''} · Needs review</b><small>Hover for details · Click for more</small></button><span>{item.title} · {item.evidence || 'Amount or due date not clear'}{item.date ? ' · Email ' + new Date(item.date + 'T12:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : ' · Email date unavailable'}</span></div><div className="reminder-actions"><button className="secondary-button" onClick={() => setAutoPay(item, !item.autopay_user_confirmed)}>{item.autopay_user_confirmed ? 'Remove AutoPay' : 'Remember AutoPay'}</button><button className="secondary-button" onClick={() => updateStatus(item.id, 'dismissed')}>Not a bill</button><button className="secondary-button" onClick={() => setDetailItem(item)}>Review</button></div></div>)}</div></section>}
          <section className="dashboard-grid">
            <div className="panel calendar-panel">
              <div className="panel-heading"><div><h2>Your calendar</h2><p>Due dates and reminders in one place</p></div><div className="month-controls"><button onClick={() => moveMonth(-1)} aria-label="Previous month"><ChevronLeft size={17} /></button><b>{monthTitle}</b><button onClick={() => moveMonth(1)} aria-label="Next month"><ChevronRight size={17} /></button></div></div>
              <div className="calendar-grid">
                {['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'].map((d) => <span key={d} className="weekday">{d}</span>)}
                {calendarCells.map((day, index) => {
                  if (!day) return <span key={`blank-${index}`} className="calendar-cell empty" />;
                  const key = dateKey(new Date(month.getFullYear(), month.getMonth(), day));
                  const events = eventsByDay.get(key) || [];
                  return <button key={key} className={`calendar-cell ${selected === key ? 'selected' : ''} ${events.length ? 'has-event' : ''}`} onClick={() => setSelected(key)}>
                    <span>{day}</span>{events.length > 0 && <i className={events.some((e) => e.kind === 'bill') ? 'bill-dot' : 'notice-dot'} />}
                  </button>;
                })}
              </div>
              <div className="calendar-legend"><span><i className="bill-dot" /> Bill due</span><span><i className="notice-dot" /> Notice</span></div>
            </div>

            <div className="panel due-panel">
              <div className="panel-heading due-heading"><div><h2>Next on your list</h2><p>Upcoming and worth a look</p></div><button className="text-link" onClick={() => setPage('bills')}>See all <ArrowUpRight size={14} /></button></div>
              {selectedEvents.length > 0 && <div className="selected-day-label">ON {new Date(`${selected}T12:00:00`).toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' })}</div>}
              <div className="due-list">
                {(selectedEvents.length ? selectedEvents : upcoming.slice(0, 3)).map((item) => <ItemRow key={item.id} item={item} onAutoPay={() => setAutoPay(item, !item.autopay_user_confirmed)} onPaid={() => updateStatus(item.id, 'paid')} onHide={() => hideSender(item)} />)}
              </div>
              {upcoming.length === 0 && <div className="empty-note">Your upcoming items will appear here after a scan.</div>}
              <div className="due-foot"><Clock3 size={15} /><span>Inbox scans <b>{setup?.schedule_enabled ? `Daily at ${setup.schedule.join(" and ")}` : "Not scheduled yet"}</b></span><button onClick={() => setPage('settings')}>Set up</button></div>
            </div>
          </section>

          <section className="activity-section">
            <div className="section-title"><div><h2>Recent activity</h2><p>Purchases and payments spotted in email</p></div><button className="text-link" onClick={() => setPage('charges')}>View purchases <ArrowUpRight size={14} /></button></div>
            <div className="activity-table">
              <div className="table-head"><span>MERCHANT</span><span>MESSAGE</span><span>TYPE</span><span>AMOUNT</span><span>DATE</span><span /></div>
              {shownItems.filter((i) => i.kind === 'charge' || i.status === 'paid').slice(0, 3).map((item) => <ActivityRow key={item.id} item={item} />)}
              {shownItems.filter((i) => i.kind === 'charge' || i.status === 'paid').length === 0 && <div className="empty-note">No charges found yet.</div>}
            </div>
          </section>
        </>}

        {page === 'lookout' && <LookoutView onScan={async () => { try { const res = await fetch('/api/scan', {method:'POST'}); const data = await res.json(); flash(data.message || 'Scan started.'); } catch { flash('Could not start scan.'); } }} />}
        {page === 'calendar' && <section className="page-view"><div className="page-heading"><div><div className="date-kicker">PLAN AHEAD</div><h1>Your calendar</h1><p>Every due date and important notice, lined up.</p></div><button className="primary-button" onClick={() => setPage('settings')}><Plus size={17} /> {setup?.accounts?.some((account) => account.connected) ? 'Manage Gmail accounts' : 'Connect Gmail'}</button></div>
          <div className="calendar-page-grid"><div className="panel calendar-panel calendar-large"><div className="panel-heading"><div><h2>{monthTitle}</h2><p>Example schedule</p></div><div className="month-controls"><button onClick={() => moveMonth(-1)} aria-label="Previous month"><ChevronLeft size={17} /></button><button onClick={() => moveMonth(1)} aria-label="Next month"><ChevronRight size={17} /></button></div></div><div className="calendar-grid">{['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'].map((d) => <span key={d} className="weekday">{d}</span>)}{calendarCells.map((day, index) => { if (!day) return <span key={`blank-${index}`} className="calendar-cell empty" />; const key = dateKey(new Date(month.getFullYear(), month.getMonth(), day)); const ev = eventsByDay.get(key) || []; return <button key={key} className={`calendar-cell ${selected === key ? 'selected' : ''} ${ev.length ? 'has-event' : ''}`} onClick={() => setSelected(key)}><span>{day}</span>{ev.map((e) => <small key={e.id} className={`calendar-event ${e.kind}`}>{e.merchant}</small>)}</button>; })}</div></div>
            <aside className="panel agenda-panel"><div className="agenda-date"><span>SELECTED DAY</span><b>{selected ? new Date(`${selected}T12:00:00`).toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' }) : 'Choose a date'}</b></div><h2>Agenda</h2>{selectedEvents.length ? selectedEvents.map((item) => <ItemRow key={item.id} item={item} onAutoPay={() => setAutoPay(item, !item.autopay_user_confirmed)} onPaid={() => updateStatus(item.id, 'paid')} onHide={() => hideSender(item)} />) : <p className="empty-note">Nothing scheduled on this day.</p>}</aside></div>
        </section>}

        {(page === 'bills' || page === 'charges' || page === 'offers' || page === 'hidden') && <section className="page-view list-page"><div className="page-heading"><div><div className="date-kicker">YOUR INBOX, ORGANIZED</div><h1>{page === 'bills' ? 'Bills & notices' : page === 'charges' ? 'Purchases & charges' : page === 'offers' ? 'Deal alerts' : 'Hidden senders'}</h1><p>{page === 'bills' ? 'What needs attention, with the email source close by.' : page === 'charges' ? 'Receipts and payment emails found across your inboxes—not a complete bank ledger.' : page === 'offers' ? 'Slickdeals messages that match your saved product searches.' : 'Messages from these senders stay out of your dashboard.'}</p></div><button className="secondary-button" onClick={() => setSearchOpen(true)}><Search size={16} /> Search</button></div>
          {page === 'offers' ? <div className="deals-view"><div className="panel deals-status"><div><span className="date-kicker">SLICKDEALS EMAILS</span><h2>Deal searches</h2><p>Only messages with the configured Gmail label are checked. Bills keep their separate 9 AM and 3 PM schedule.</p></div><span className={'status-pill ' + (setup?.deals?.enabled ? 'connected' : '')}><i />{setup?.deals?.enabled ? 'Checks every ' + setup.deals.interval_hours + 'h' : 'Paused'}</span><p className="schedule-install">{setup?.deal_scan?.last_scan ? 'Last check ' + new Date(setup.deal_scan.last_scan).toLocaleString() + ' · ' + setup.deal_scan.checked + ' messages checked · ' + setup.deal_scan.matched + ' matches' : 'No deal-label scan has run.'}</p><div className="deal-search-status-list">{dealSearches.map((search) => <div key={search.id}><b>Searching for: {search.name}</b><span>{setup?.deal_scan?.last_scan ? dealItems.filter((deal) => deal.profile_id === search.id).length + ' matching deals' : 'Waiting for first check'}</span></div>)}</div></div><div className="panel list-panel">{dealItems.length ? dealItems.map((deal) => <article className="deal-card" key={deal.id}><div className="deal-card-icon">✨</div><div className="deal-card-main"><span className="date-kicker">{deal.profile_name}</span><h3>{deal.title}</h3><p>{deal.merchant} · {shortDate(deal.received_date)}</p></div><b>{deal.price == null ? '—' : money(deal.price)}</b>{deal.source_url && <a className="secondary-button" href={deal.source_url} target="_blank" rel="noreferrer">View deal</a>}</article>) : <div className="empty-state"><Sparkles size={23} /><h2>No matching deals yet.</h2><p>{dealSearches.length ? 'Searches are saved. Matching messages will appear after Gmail is connected and deal scanning is enabled.' : 'Add a named structured search in Settings, then the app will check the labeled deal emails.'}</p><button className="secondary-button" onClick={() => setPage('settings')}>Configure deal searches <ArrowUpRight size={14} /></button></div>}</div></div>
            : page === 'hidden' ? <div className="panel list-panel">{hidden.length ? hidden.map((sender) => <div className="hidden-row" key={sender}><span><EyeOff size={16} />{sender}</span><button onClick={() => setHidden((list) => list.filter((s) => s !== sender))}>Restore</button></div>) : <div className="empty-note">You haven't hidden any senders.</div>}</div>
              : <div className="panel list-panel">{visible.length ? visible.map((item) => <ItemRow key={item.id} item={item} expanded onAutoPay={() => setAutoPay(item, !item.autopay_user_confirmed)} onPaid={() => updateStatus(item.id, item.status === 'paid' ? 'upcoming' : 'paid')} onHide={() => hideSender(item)} onDismiss={() => updateStatus(item.id, 'dismissed')} />) : <div className="empty-state"><Inbox size={22} /><h2>{query ? 'No matches found' : page === 'charges' ? 'No purchases found' : 'Nothing to review'}</h2><p>{query ? 'Try another merchant or sender.' : 'Connect Gmail to look for new items.'}</p><button className="secondary-button" onClick={() => setPage('settings')}>Connect Gmail <ArrowUpRight size={14} /></button></div>}</div>}
        </section>}

        {page === 'settings' && <SettingsView setup={setup} refresh={refreshServerState} onConnect={() => setModal('accounts')} onDeepScan={startDeepScan} onScan={async () => {
          try { const res = await fetch('/api/scan', { method: 'POST' }); const data = await res.json(); if (!res.ok) throw new Error(data.detail || 'Could not start scan.'); flash(data.message || 'Scan started.'); refreshServerState(); }
          catch (error) { flash(error.message || 'Start the local service to scan.'); }
        }} />}
      </div>
    </main>

    {modal === 'accounts' && <div className="modal-scrim" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) setModal(''); }}><section className="connect-modal" role="dialog" aria-modal="true" aria-labelledby="connect-title"><button className="modal-close" onClick={() => setModal('')} aria-label="Close"><X size={18} /></button><div className="modal-icon"><Mail size={21} /></div><div className="date-kicker">PRIVATE BY DESIGN</div><h2 id="connect-title">Connect your inboxes</h2><p>You can connect up to three Gmail accounts separately using App Passwords saved in this Mac’s Keychain.</p><div className="account-card"><div className="account-avatar">1</div><div><b>Personal inbox</b><small>Connect in Settings</small></div><button onClick={() => { setModal(''); setPage('settings'); }}>Set up</button></div><div className="account-card"><div className="account-avatar second">2</div><div><b>Other inbox</b><small>Connect in Settings</small></div><button onClick={() => { setModal(''); setPage('settings'); }}>Set up</button></div><div className="account-card"><div className="account-avatar">3</div><div><b>Third inbox</b><small>Connect in Settings</small></div><button onClick={() => { setModal(''); setPage('settings'); }}>Set up</button></div><div className="modal-security"><LockKeyhole size={15} /><span>Gmail messages are processed locally. If Jev is enabled, selected summaries or excerpts may be sent to Jev.</span></div><button className="primary-button modal-primary" onClick={() => { setModal(''); setPage('settings'); }}>Continue to setup <ArrowUpRight size={15} /></button></section></div>}
    {detailItem && <div className="modal-scrim" role="presentation" onMouseDown={(e) => { if (e.target === e.currentTarget) setDetailItem(null); }}><section className="connect-modal bill-detail-modal" role="dialog" aria-modal="true" aria-labelledby="bill-detail-title" onKeyDown={(e) => { if (e.key === 'Escape') setDetailItem(null); }}><button className="modal-close" onClick={() => setDetailItem(null)} aria-label="Close details"><X size={18} /></button><div className="date-kicker">BILL DETAILS</div><h2 id="bill-detail-title">{detailItem.merchant}</h2><dl><dt>Email subject</dt><dd>{detailItem.title || 'Unavailable'}</dd><dt>Sender</dt><dd>{detailItem.sender || 'Unavailable'}</dd><dt>Inbox</dt><dd>{detailItem.account || 'Unavailable'}</dd><dt>Email date</dt><dd>{detailItem.date || 'Unavailable'}</dd><dt>Due date</dt><dd>{detailItem.due || 'Not found'}</dd><dt>Amount</dt><dd>{detailItem.amount != null ? money(detailItem.amount) + (detailItem.currency ? ' ' + detailItem.currency : '') : 'Not found'}</dd><dt>Status</dt><dd>{detailItem.status || 'Unknown'}</dd><dt>Automatic payment</dt><dd>{detailItem.autopay ? (detailItem.autopay_user_confirmed ? 'AutoPay confirmed by you; payment not confirmed.' : 'AutoPay indicated in email; payment not confirmed.') : 'Not identified in email'}</dd><dt>Why it was flagged</dt><dd>{detailItem.evidence || detailItem.reason || 'No explanation available.'}</dd></dl><p>The app stores selected email details. Full email content is not shown here.</p>{detailItem.kind === 'bill' && <button className="secondary-button" onClick={() => setAutoPay(detailItem, !detailItem.autopay_user_confirmed)}>{detailItem.autopay_user_confirmed ? 'Remove AutoPay' : 'Remember AutoPay'}</button>} {detailItem.message_id && <a className="secondary-button" href={`/api/items/${encodeURIComponent(detailItem.id)}/open-email`} target="_blank" rel="noreferrer">Open email in Gmail <ArrowUpRight size={14} /></a>} <button className="secondary-button" onClick={() => setDetailItem(null)}>Close</button></section></div>}
    {toast && <div className="toast"><Check size={16} />{toast}</div>}
  </div>;
}

function reminderPreview(item) {
  return [item.title || 'No subject', 'Sender: ' + (item.sender || 'Unavailable'), 'Email date: ' + (item.date || 'Unavailable'), 'Due: ' + (item.due || 'Not found'), 'Inbox: ' + (item.account || 'Unavailable')].join('\n');
}

const LOOKOUT_EXAMPLE = JSON.stringify({
  schema_version: 1,
  name: "Smart home device sale",
  enabled: true,
  intent: "Find emails about smart home devices going on sale, including discounts or price drops.",
  sender_contains: []
}, null, 2);

function LookoutView({onScan}) {
  const [textValue,setTextValue] = useState(LOOKOUT_EXAMPLE);
  const [list,setList] = useState([]);
  const [matches,setMatches] = useState([]);
  const [notice,setNotice] = useState('');
  const [scan,setScan] = useState(null);
  const load = async () => {
    try {
      const [a,b,c] = await Promise.all([fetch('/api/lookouts'),fetch('/api/lookout-matches'),fetch('/api/setup')]);
      if (!a.ok || !b.ok || !c.ok) throw new Error();
      setList(await a.json()); setMatches(await b.json()); setScan((await c.json()).scan);
    } catch { setNotice('Could not load lookouts.'); }
  };
  useEffect(() => { load(); const timer=setInterval(load,10000); return () => clearInterval(timer); },[]);
  const save = async () => {
    try {
      const data=JSON.parse(textValue);
      const response=await fetch('/api/lookouts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
      const result=await response.json();
      if (!response.ok) throw new Error(result.detail || 'Could not save lookout.');
      setNotice('Saved ' + result.name + '. Run an inbox scan to check it.'); load();
    } catch (e) { setNotice(e instanceof SyntaxError ? 'Enter valid JSON.' : e.message || 'Could not save lookout.'); }
  };
  const exportExample=() => {
    const file=new Blob([LOOKOUT_EXAMPLE],{type:'application/json'});
    const url=URL.createObjectURL(file); const link=document.createElement('a');
    link.href=url; link.download='email-lookout-example.json'; link.click(); URL.revokeObjectURL(url);
  };
  const remove=async(id) => {
    if (!window.confirm('Delete this lookout and its saved results?')) return;
    const response=await fetch('/api/lookouts/'+encodeURIComponent(id),{method:'DELETE'});
    if (response.ok) { setNotice('Lookout removed.'); load(); } else setNotice('Could not remove lookout.');
  };
  return <section className="page-view"><div className="page-heading"><div><div className="date-kicker">YOUR PERSONAL WATCHLIST</div><h1>Email Lookout</h1><p>Describe what you want to find across your connected inboxes.</p></div></div>
    <div className="panel settings-section"><h2>Create a lookout</h2><p>Give this example to Gemini or another assistant and ask for JSON in the same format. The intent describes what to find; sender filters are optional.</p>
      <textarea className="deal-json-editor" aria-label="Email Lookout JSON" value={textValue} onChange={(e)=>setTextValue(e.target.value)} spellCheck="false" />
      <div className="sensitivity-footer"><button className="secondary-button" onClick={save}>Save lookout</button><button className="text-link" onClick={()=>{setTextValue(LOOKOUT_EXAMPLE);setNotice('Example loaded. Select and copy it, or export the file.');}}>Load example</button><button className="text-link" onClick={exportExample}>Export example</button><button className="text-link" onClick={onScan}>Scan now</button></div>
      <p className="schedule-install" role="status">{notice || 'The Studio checks email locally for the last 60 days. Jev reviews up to five uncertain candidates per inbox per scan; additional candidates remain queued.'}</p>
    </div>
    <div className="panel settings-section"><h2>Saved lookouts</h2>{list.length ? list.map((entry)=><div className="feedback-pattern-row" key={entry.id}><div><b>{entry.name}</b><small>{entry.enabled ? 'Enabled' : 'Paused'} · {entry.checked} emails checked · {entry.matches} matches</small></div><div className="reminder-actions"><button className="secondary-button" onClick={()=>{setTextValue(JSON.stringify(entry.definition,null,2));setNotice('Loaded ' + entry.name + ' for editing.');}}>Edit</button><button className="secondary-button" onClick={()=>remove(entry.id)}>Delete</button></div></div>) : <p className="schedule-install">No lookouts saved yet.</p>}
      <p className="schedule-install">Scan: {scan?.state === 'running' ? 'Running' : scan?.state === 'complete' ? 'Last scan completed' : scan?.state === 'error' ? 'Needs attention' : 'Not running'}. A completed scan may still have unchecked emails because of the per-scan limit.</p></div>
    <div className="panel settings-section"><h2>Lookout results</h2>{matches.length ? matches.map((m)=><div className="feedback-pattern-row" key={m.id}><div><b>{m.name} · {m.state === 'review' ? 'Needs review' : 'Match'}</b><small>{m.subject} · {m.sender} · {m.account_email}</small>{m.evidence && <small>{m.evidence}</small>}</div><a className="secondary-button" href={'/api/lookout-matches/'+encodeURIComponent(m.id)+'/open-email'} target="_blank" rel="noreferrer">Open email</a></div>) : <p className="schedule-install">No results yet. Save a lookout and scan; some messages may still be unchecked.</p>}</div>
  </section>;
}

function merchantEmoji(item) {
  const text = (String(item.merchant || '') + ' ' + String(item.title || '')).toLowerCase();
  if (text.includes('amazon')) return '📦';
  if (/water|sewer/.test(text)) return '💧';
  if (/electric|energy|power|utility/.test(text)) return '⚡';
  if (/medical|health|hospital|clinic|patient|pharmacy/.test(text)) return '➕';
  if (/purchase|shopping|order|receipt/.test(text) || item.kind === 'charge') return '🛍️';
  return null;
}

function ItemRow({ item, onPaid, onHide, onDismiss, onAutoPay, expanded = false }) {
  const [details, setDetails] = useState(false);
  const Icon = item.kind === 'charge' ? ArrowDownLeft : item.kind === 'notice' ? Bell : WalletCards;
  const emoji = merchantEmoji(item);
  return <article className={`item-row ${expanded ? 'expanded' : ''} ${item.status === 'paid' ? 'is-paid' : ''}`}>
    <div className={`item-icon ${item.kind}`}>{emoji ? <span className="item-emoji">{emoji}</span> : <Icon size={17} />}</div>
    <div className="item-main"><div className="item-title-line"><b>{item.merchant}</b>{item.autopay && <span className="autopay-tag">AutoPay</span>}<span className={`kind-tag ${item.kind}`}>{item.kind === 'bill' ? 'BILL' : item.kind === 'notice' ? 'NOTICE' : item.activity_type === 'payment' ? 'PAYMENT' : 'PURCHASE'}</span></div><p>{item.title}</p>{expanded && <small className="item-meta">{item.account} inbox <span>·</span> {shortDate(item.date)}</small>}{(expanded || details) && <div className="item-reason"><CircleHelp size={13} />{item.reason}{item.message_id && <a href={`/api/items/${encodeURIComponent(item.id)}/open-email`} target="_blank" rel="noreferrer">Open email in Gmail <ArrowUpRight size={12} /></a>}</div>}</div>
    <div className="item-due">{item.amount != null && <b>{money(item.amount)}</b>}{item.status === 'paid' && item.paid_on ? <small>{item.paid_date_basis === 'email_received' ? 'Confirmed' : 'Paid'} {shortDate(item.paid_on)}</small> : item.due ? <small>Due {shortDate(item.due)}</small> : <small>{shortDate(item.date)}</small>}</div>
    <div className="item-actions"><button className="mini-action" onClick={() => setDetails(!details)} aria-label="Show details"><MoreHorizontal size={17} /></button><div className="action-menu"><button onClick={onPaid} aria-label={item.status === 'paid' ? 'Unmark paid' : 'Mark as paid'}>{item.status === 'paid' ? 'Undo paid' : 'Mark paid'}</button>{item.kind === 'bill' && <button onClick={onAutoPay}>{item.autopay_user_confirmed ? 'Remove AutoPay' : 'Remember AutoPay'}</button>}<button onClick={onHide}>Hide sender</button>{onDismiss && <button onClick={onDismiss}>Dismiss item</button>}</div></div>
  </article>;
}

function ActivityRow({ item }) {
  return <div className="activity-row"><span className="merchant-cell"><span className={`activity-icon ${item.kind}`}><ArrowDownLeft size={15} /></span><b>{item.merchant}</b></span><span className="message-cell">{item.title}</span><span><i className="table-type">{item.kind === 'charge' ? item.activity_type === 'payment' ? 'Payment' : 'Purchase' : 'Payment'}</i></span><b>{money(item.amount)}</b><span>{shortDate(item.date)}</span><button className="icon-button tiny" aria-label="More details"><MoreHorizontal size={16} /></button></div>;
}

function SettingsView({ setup, refresh, onConnect, onScan, onDeepScan }) {
  const [accounts, setAccounts] = useState([
    { key: 'personal', label: 'Personal', email: '' },
    { key: 'other', label: 'Other', email: '' },
    { key: 'third', label: 'Third', email: '' },
  ]);
  const [saving, setSaving] = useState(false);
  const [accountNotice, setAccountNotice] = useState('');
  const [busyAccount, setBusyAccount] = useState('');
  const [feedbackPatterns, setFeedbackPatterns] = useState([]);
  const [autoPayPatterns, setAutoPayPatterns] = useState([]);
  const loadAutoPayPatterns = async () => { try { const r=await fetch('/api/autopay-patterns'); if(r.ok) setAutoPayPatterns(await r.json()); } catch {} };
  useEffect(() => { loadAutoPayPatterns(); }, []);
  const forgetAutoPayPattern = async (p) => {
    try { const r=await fetch('/api/autopay-patterns/remove',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({account_key:p.account_key,sender:p.sender,subject_pattern:p.subject_pattern})}); if(!r.ok) throw new Error(); setFeedbackNotice('AutoPay pattern removed for future scans.'); loadAutoPayPatterns(); }
    catch { setFeedbackNotice('Could not remove AutoPay pattern.'); }
  };
  const [feedbackNotice, setFeedbackNotice] = useState('');
  const loadFeedbackPatterns = async () => {
    try { const res = await fetch('/api/feedback-patterns'); if (res.ok) setFeedbackPatterns(await res.json()); }
    catch { setFeedbackNotice('Could not load saved patterns.'); }
  };
  useEffect(() => { loadFeedbackPatterns(); }, []);
  const removeFeedbackPattern = async (pattern) => {
    try {
      const res = await fetch('/api/feedback-patterns/remove', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({sender:pattern.sender, subject_pattern:pattern.subject_pattern, decision:pattern.decision})});
      if (!res.ok) throw new Error();
      setFeedbackNotice('Pattern removed.'); loadFeedbackPatterns();
    } catch { setFeedbackNotice('Could not remove pattern.'); }
  };
  const [appPasswords, setAppPasswords] = useState({});
  const [sensitivity, setSensitivity] = useState(setup?.detection?.sensitivity ?? 3);
  const [sensitivityNotice, setSensitivityNotice] = useState('');
  const [jevKey, setJevKey] = useState('');
  const [jevNotice, setJevNotice] = useState('');
  const [jevBusy, setJevBusy] = useState(false);
  useEffect(() => { if (setup?.detection?.sensitivity) setSensitivity(setup.detection.sensitivity); }, [setup?.detection?.sensitivity]);
  const saveSensitivity = async () => {
    setSensitivityNotice('Saving…');
    try {
      const response = await fetch('/api/detection', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sensitivity: Number(sensitivity) }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Could not save detection sensitivity.');
      setSensitivityNotice('Detection sensitivity saved on this Mac.'); refresh();
    } catch (error) { setSensitivityNotice(error.message || 'Start the local service to save this setting.'); }
  };
  const [localAIEnabled, setLocalAIEnabled] = useState(Boolean(setup?.local_ai?.enabled ?? true));
  const [localAINotice, setLocalAINotice] = useState('');
  useEffect(() => { if (setup?.local_ai) setLocalAIEnabled(Boolean(setup.local_ai.enabled)); }, [setup?.local_ai?.enabled]);
  const saveLocalAI = async (enabled) => {
    setLocalAINotice('Saving…');
    try {
      const response = await fetch('/api/local-ai/config', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Could not save local AI settings.');
      setLocalAIEnabled(data.enabled); setLocalAINotice(data.enabled ? 'Local model enabled for bounded deal parsing.' : 'Local model assistance paused.');
      refresh();
    } catch (error) { setLocalAINotice(error.message || 'Could not save local AI settings.'); }
  };
  const [dealSearchText, setDealSearchText] = useState(DEFAULT_DEAL_SEARCH);
  const [dealSearchNotice, setDealSearchNotice] = useState('');
  const [dealEnabled, setDealEnabled] = useState(Boolean(setup?.deals?.enabled));
  const [dealInterval, setDealInterval] = useState(setup?.deals?.interval_hours ?? 2);
  const [dealLabel, setDealLabel] = useState(setup?.deals?.label ?? 'SlickDeals');
  const [dealNotice, setDealNotice] = useState('');
  useEffect(() => { if (setup?.deals) { setDealEnabled(Boolean(setup.deals.enabled)); setDealInterval(setup.deals.interval_hours ?? 2); setDealLabel(setup.deals.label ?? 'SlickDeals'); } }, [setup?.deals?.enabled, setup?.deals?.interval_hours, setup?.deals?.label]);
  const saveDealSearch = async () => {
    setDealSearchNotice('Saving…');
    try {
      const definition = JSON.parse(dealSearchText);
      const response = await fetch('/api/deal-searches', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(definition) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Could not save this search.');
      setDealSearchNotice('Saved: ' + data.name + '.'); refresh();
    } catch (error) { setDealSearchNotice(error instanceof SyntaxError ? 'Enter valid JSON first.' : error.message || 'Could not save this search.'); }
  };
  const exportDealSearch = () => {
    try {
      const definition = JSON.parse(dealSearchText);
      const file = new Blob([JSON.stringify(definition, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(file); const link = document.createElement('a');
      link.href = url; link.download = 'deal-search.json'; link.click(); URL.revokeObjectURL(url);
    } catch { setDealSearchNotice('Enter valid JSON before exporting.'); }
  };
  const saveDealConfig = async (enabled = dealEnabled) => {
    setDealNotice('Saving…');
    try {
      const response = await fetch('/api/deals/config', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled, interval_hours: Number(dealInterval), label: dealLabel.trim() }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Could not save deal scan settings.');
      setDealNotice('Deal scan settings saved.'); refresh();
    } catch (error) { setDealEnabled(false); setDealNotice(error.message || 'Could not save deal scan settings.'); }
  };
  const [notificationBusy, setNotificationBusy] = useState(false);
  const [notificationNotice, setNotificationNotice] = useState('');
  const saveReminderNotifications = async (enabled) => {
    setNotificationBusy(true); setNotificationNotice('');
    try {
      const response = await fetch('/api/reminders/config', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ macos_notifications_enabled: enabled }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Could not save reminder notifications.');
      setNotificationNotice(enabled ? 'Mac notifications enabled for scheduled scans.' : 'Mac notifications paused.'); refresh();
    } catch (error) { setNotificationNotice(error.message || 'Start the local service to change notifications.'); }
    finally { setNotificationBusy(false); }
  };
  const accountConfigKey = setup?.accounts?.map((a) => `${a.key}:${a.label}:${a.email}`).join('|');

  useEffect(() => {
    if (setup?.accounts) setAccounts(setup.accounts.map(({ key, label, email }) => ({ key, label, email: email || '' })));
  }, [accountConfigKey]);

  const editEmail = (key, email) => setAccounts((list) => list.map((item) => item.key === key ? { ...item, email } : item));
  const saveAccounts = async () => {
    setSaving(true); setAccountNotice('');
    try {
      const response = await fetch('/api/accounts', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ accounts }) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Could not save accounts.');
      setAccountNotice('Account addresses saved on this Mac.'); refresh();
    } catch (error) { setAccountNotice(error.message || 'Start the local service to save account settings.'); }
    finally { setSaving(false); }
  };
  const connect = async (key) => {
    setBusyAccount(key); setAccountNotice('');
    try {
      const response = await fetch(`/api/accounts/${key}/app-password`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({password: appPasswords[key] || ''}) });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Could not start Google sign-in.');
      setAppPasswords((values) => ({ ...values, [key]: '' })); setAccountNotice('Gmail connected.'); refresh();
    } catch (error) { setAccountNotice(error.message || 'Start the local service to connect Gmail.'); }
    finally { setBusyAccount(''); }
  };
  const disconnect = async (key) => {
    if (!window.confirm('Disconnect this Gmail account from the dashboard?')) return;
    await fetch(`/api/accounts/${key}/disconnect`, { method: 'POST' });
    refresh();
  };
  const saveJev = async (enabled, remove = false) => {
    setJevBusy(true); setJevNotice('');
    try {
      const response = await fetch(remove ? '/api/jev/key' : '/api/jev/config', {
        method: remove ? 'DELETE' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        ...(remove ? {} : { body: JSON.stringify({ enabled, api_key: jevKey || null }) }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'Could not save Jev settings.');
      setJevKey(''); setJevNotice(remove ? 'Jev key removed from this Mac.' : enabled ? 'Jev enabled for eligible payment checks.' : 'Jev disabled.');
      refresh();
    } catch (error) { setJevNotice(error.message || 'Could not save Jev settings.'); }
    finally { setJevBusy(false); }
  };

  return <section className="page-view settings-page"><div className="page-heading"><div><div className="date-kicker">YOUR DATA, YOUR CHOICE</div><h1>Settings</h1><p>Connect inboxes and choose how this Mac handles your mail.</p></div></div>
    <div className="settings-layout"><div className="settings-main">
      <div className="panel settings-section"><div className="settings-section-head"><div><h2>Gmail accounts</h2><p>Connect up to three inboxes. Save the addresses, then enter an App Password for each account on the Studio.</p></div><span className={`status-pill ${setup?.accounts?.some((a) => a.connected) ? 'connected' : 'disconnected'}`}><i />{setup?.accounts?.some((a) => a.connected) ? 'Connected' : 'Not connected'}</span></div>
        <div className="setup-callout"><div className="callout-icon"><LockKeyhole size={17} /></div><div><b>Read-only access</b><p>App Passwords grant broader Gmail access. The scanner opens mail in read-only mode.</p></div></div>
        <div className="account-config-list">{accounts.map((account, index) => {
          const liveAccount = setup?.accounts?.find((a) => a.key === account.key);
          const connected = liveAccount?.connected;
          return <div className="account-config" key={account.key}><div className={`account-avatar ${index ? 'second' : ''}`}>{index + 1}</div><div className="account-config-main"><b>{account.label} inbox</b><input type="email" aria-label={`${account.label} Gmail address`} placeholder="name@gmail.com" value={account.email} onChange={(e) => editEmail(account.key, e.target.value)} />{!connected && <input type="password" aria-label={`${account.label} Gmail App Password`} placeholder="Google App Password" autoComplete="off" value={appPasswords[account.key] || ""} onChange={(e) => setAppPasswords((v) => ({...v, [account.key]: e.target.value}))} />}</div><span className={`account-state ${connected ? 'connected' : ''}`}><i />{liveAccount?.connection_state === 'connecting' ? 'Signing in' : connected ? 'Connected' : 'Not connected'}</span><button className="account-connect" disabled={!setup?.gmail_enabled || connected || busyAccount === account.key || !appPasswords[account.key]} title={!setup?.gmail_enabled ? 'Gmail opens after Version 1 verification' : !setup?.credentials_ready ? 'Add credentials.json first' : ''} onClick={() => connect(account.key)}>{connected ? <Check size={14} /> : busyAccount === account.key ? <Clock3 size={14} /> : <ArrowUpRight size={14} />}{connected ? 'Connected' : busyAccount === account.key ? 'Opening…' : setup?.gmail_enabled ? 'Connect' : 'Available after V1'}</button>{connected && <button className="disconnect-link" onClick={() => disconnect(account.key)}>Disconnect</button>}</div>;
        })}</div>
        <div className="account-form-footer"><span>{accountNotice || (!setup?.gmail_enabled ? 'Gmail connection is locked until Version 1 is verified. No inbox scans run during setup.' : setup?.credentials_ready ? 'Save your email addresses, then connect each account.' : 'Save email addresses first. Google OAuth setup is needed before sign-in.')}</span><button className="secondary-button" disabled={saving} onClick={saveAccounts}>{saving ? 'Saving…' : 'Save addresses'}</button></div>
        {!setup && <p className="service-offline">Start the local app with <code>./start-local.sh</code> to save addresses and connect Gmail.</p>}
        {setup && !setup.credentials_ready && <div className="credentials-hint"><CircleHelp size={15} /><span><b>Google credentials are not added yet.</b> Follow the setup steps in README.md, then save the Desktop OAuth file as <code>credentials.json</code> in this project.</span></div>}
      </div>
      <div className="panel settings-section"><div className="settings-section-head"><div><h2>Inbox scan</h2><p>Scan twice a day while you’re signed in and your Mac is awake.</p></div><span className="muted-label">{setup?.scan?.state === 'running' ? 'Scanning…' : setup?.last_scan ? `Last scan ${new Date(setup.last_scan).toLocaleString()}` : 'Not scanned'}</span></div><div className="schedule-lines"><div><Clock3 size={17} /><span>Morning scan</span><b>9:00 AM</b></div><div><Clock3 size={17} /><span>Afternoon scan</span><b>3:00 PM</b></div></div><button className="secondary-button" disabled={!setup?.gmail_enabled} title={!setup?.gmail_enabled ? "Gmail scans are paused until Version 1 is verified" : ""} onClick={onScan}>Scan now <ArrowUpRight size={14} /></button> <button className="secondary-button" disabled={!setup?.gmail_enabled || setup?.scan?.state === 'running'} onClick={onDeepScan}>Deep scan: last 15 days</button><p className="schedule-install">The 15-day scan rereads recent messages in each connected inbox, including already scanned mail. It uses the existing bill rules and does not change the scheduled scan.</p><p className="schedule-install">To enable automatic scans, run <code>python install_schedule.py install</code> from this project folder.</p></div>
      <div className="panel settings-section"><div className="settings-section-head"><div><h2>Learned patterns</h2><p>Choices you made for similar sender and subject combinations. New bills are never marked paid automatically from a pattern.</p></div></div>{feedbackPatterns.length ? <div className="feedback-pattern-list">{feedbackPatterns.map((pattern) => <div className="feedback-pattern-row" key={pattern.sender + pattern.subject_pattern + pattern.decision}><div><b>{pattern.sender}</b><small>{pattern.subject_pattern} · {pattern.decision === 'paid' ? 'Previously marked paid' : 'Previously dismissed'} · {pattern.examples} example{pattern.examples === 1 ? '' : 's'}</small></div><button className="secondary-button" onClick={() => removeFeedbackPattern(pattern)}>Forget</button></div>)}</div> : <p className="schedule-install">No patterns saved yet. Mark a bill paid or dismiss an item to save one.</p>}{feedbackNotice && <p role="status">{feedbackNotice}</p>}</div>
      <div className="panel settings-section"><div className="settings-section-head"><div><h2>AutoPay patterns</h2><p>Future matching bills in this inbox will be labeled AutoPay. A scheduled payment is not automatically marked paid.</p></div></div>{autoPayPatterns.length ? autoPayPatterns.map((p)=><div className="feedback-pattern-row" key={p.account_key+p.sender+p.subject_pattern}><div><b>{p.sender}</b><small>{p.example_subject} · {p.account_key} inbox</small></div><button className="secondary-button" onClick={()=>forgetAutoPayPattern(p)}>Forget</button></div>) : <p className="schedule-install">No AutoPay patterns saved yet.</p>}</div>
      <div className="panel settings-section"><div className="settings-section-head"><div><h2>Bill detection sensitivity</h2><p>Choose how broadly the app flags possible bills for review.</p></div><span className="muted-label">Level {sensitivity} of 5</span></div><div className="sensitivity-control"><div className="sensitivity-labels"><span>Fewer false alarms</span><b>{sensitivity <= 2 ? 'Focused' : sensitivity === 3 ? 'Balanced' : 'Catch more'}</b><span>Catch more</span></div><input type="range" min="1" max="5" step="1" value={sensitivity} onChange={(event) => { setSensitivity(Number(event.target.value)); setSensitivityNotice(''); }} aria-label="Bill detection sensitivity" aria-valuetext={String(sensitivity) + ' of 5'} /><div className="sensitivity-scale"><span>1</span><span>2</span><span>3</span><span>4</span><span>5</span></div></div><p className="schedule-install">Higher levels include broader medical and billing signals. Messages without a clear amount or due date stay visible as possible bills for review; they are not treated as overdue. This setting changes local matching only. Jev remains separately enabled and bounded.</p><div className="sensitivity-footer"><button className="secondary-button" onClick={saveSensitivity}>Save sensitivity</button>{sensitivityNotice && <span className="schedule-install" role="status">{sensitivityNotice}</span>}</div></div>
<div className="panel settings-section"><div className="settings-section-head"><div><h2>Jev payment checks</h2><p>Jev can help review payment matches, uncertain bills, and Email Lookout results. It receives selected summaries or email excerpts.</p></div><span className={`status-pill ${setup?.jev?.enabled ? 'connected' : ''}`}><i />{setup?.jev?.enabled ? 'Enabled' : 'Off'}</span></div>
        <div className="setup-callout"><div className="callout-icon"><Sparkles size={17} /></div><div><b>Token-conscious by design</b><p>Local checks run first. Jev requests are bounded and results are cached. Some email excerpts may be included when resolving uncertain results.</p></div></div>
        <div className="jev-key-row"><input type="password" autoComplete="new-password" placeholder={setup?.jev?.has_api_key ? 'Key saved in macOS Keychain' : 'Paste Jev API key'} aria-label="Jev API key" value={jevKey} onChange={(e) => setJevKey(e.target.value)} /><button className="secondary-button" disabled={jevBusy || (!jevKey && !setup?.jev?.has_api_key)} onClick={() => saveJev(true)}>{jevBusy ? 'Saving…' : setup?.jev?.enabled ? 'Save & enable' : 'Save & enable Jev'}</button></div>
        {(setup?.jev?.enabled || setup?.jev?.has_api_key) && <div className="jev-actions">{setup?.jev?.enabled && <button className="text-link" onClick={() => saveJev(false)} disabled={jevBusy}>Disable Jev</button>}{setup?.jev?.has_api_key && <button className="text-link" onClick={() => saveJev(false, true)} disabled={jevBusy}>Remove saved key</button>}</div>}
        {jevNotice && <p className="schedule-install">{jevNotice}</p>}
        <p className="schedule-install">Only a compact candidate summary is sent to TypeSafe AI when enabled. No full message body or attachments. Jev can only approve a match after local hard checks pass.</p>
      </div>
      <div className="panel settings-section"><div className="settings-section-head"><div><h2>Bill reminders</h2><p>Use the due dates and unpaid status stored in PostgreSQL.</p></div></div><label className="reminder-toggle"><input type="checkbox" checked={Boolean(setup?.reminders?.macos_notifications_enabled)} disabled={notificationBusy} onChange={(event) => saveReminderNotifications(event.target.checked)} /><span><b>Send macOS notifications</b><small>At scheduled scans: 7 days before, 2 days before, on the due date, and daily while overdue. Each bill is only notified once per day.</small></span></label>{notificationNotice && <p className="schedule-install" role="status">{notificationNotice}</p>}<p className="schedule-install">Marking a bill paid removes it from future reminders. Messages without a clear due date stay in the dashboard for review and do not trigger overdue alerts.</p></div>
<div className="panel settings-section"><div className="settings-section-head"><div><h2>Offer senders</h2><p>Offers stay separate and quiet until you add senders.</p></div></div><div className="allowlist-input"><input placeholder="Add a sender or domain" aria-label="Offer sender or domain" /><button className="secondary-button" onClick={() => setAccountNotice('Offer sender settings are coming next.')}>Add sender <Plus size={14} /></button></div></div>
      <div className="panel settings-section"><div className="settings-section-head"><div><h2>Local AI assistance</h2><p>Use the Studio’s on-demand Ollama model only when a labeled deal email has unclear technical details.</p></div><span className={'status-pill ' + (localAIEnabled ? 'connected' : '')}><i />{localAIEnabled ? 'On' : 'Paused'}</span></div><label className="reminder-toggle"><input type="checkbox" checked={localAIEnabled} onChange={(event) => saveLocalAI(event.target.checked)} /><span><b>Use local model for ambiguous deal parsing</b><small>Qwen 3.5 4B runs on this Studio. At most 5 calls per scan; extracted facts are cached and checked against quoted email evidence. Raw message text is not stored or sent to Jev.</small></span></label>{localAINotice && <p className="schedule-install" role="status">{localAINotice}</p>}</div>
      <div className="panel settings-section"><div className="settings-section-head"><div><h2>Deal email checks</h2><p>Separate from bill scans. Checks only the Gmail label you choose.</p></div><span className={'status-pill ' + (dealEnabled ? 'connected' : '')}><i />{dealEnabled ? 'On' : 'Paused'}</span></div><label className="reminder-toggle"><input type="checkbox" checked={dealEnabled} disabled={!setup?.gmail_enabled} onChange={(event) => { setDealEnabled(event.target.checked); saveDealConfig(event.target.checked); }} /><span><b>Enable deal checks</b><small>Gmail connection unlocks after Version 1 verification; until then this stays paused.</small></span></label><div className="deal-config-row"><label>Check interval<select value={dealInterval} onChange={(event) => setDealInterval(Number(event.target.value))}><option value={1}>Every hour</option><option value={2}>Every 2 hours</option><option value={3}>Every 3 hours</option><option value={4}>Every 4 hours</option></select></label><label>Gmail label<input value={dealLabel} onChange={(event) => setDealLabel(event.target.value)} maxLength={60} /></label><button className="secondary-button" onClick={() => saveDealConfig(false)}>Save paused schedule</button></div><p className="schedule-install">{dealNotice || 'The hourly schedule checks this setting and only reads mail carrying this label. Pause deal checks without changing bill reminders.'}</p></div>
      <div className="panel settings-section"><div className="settings-section-head"><div><h2>Structured deal search</h2><p>Copy this example to Gemini or another assistant and ask it to create a search using the same format. This version supports television deal emails and price targets.</p></div></div><textarea className="deal-json-editor" aria-label="Deal search JSON" value={dealSearchText} onChange={(event) => setDealSearchText(event.target.value)} spellCheck="false" /><div className="sensitivity-footer"><button className="secondary-button" onClick={saveDealSearch}>Save search</button><button className="text-link" onClick={() => { setDealSearchText(DEFAULT_DEAL_SEARCH); setDealSearchNotice('Example loaded. Select and copy it, or export it.'); }}>Load example</button><button className="text-link" onClick={exportDealSearch}>Export JSON</button>{dealSearchNotice && <span className="schedule-install" role="status">{dealSearchNotice}</span>}</div><p className="schedule-install">Example file: deal-search-example.json. Field details: deal-search.schema.json.</p></div>
    </div><aside className="settings-aside"><div className="privacy-card"><ShieldCheck size={19} /><h3>Local by design</h3><p>The dashboard and database run on this Mac. Gmail access is read-only. {setup?.jev?.enabled ? 'Jev receives only compact payment-match summaries.' : 'Email content stays on this Mac unless you enable Jev.'}</p><ul><li><Check size={14} />Local PostgreSQL storage</li><li><Check size={14} />Read-only Gmail access</li><li><Check size={14} />Disconnect and delete anytime</li></ul></div><div className="security-note"><AlertCircle size={16} /><p><b>First setup needs Google credentials.</b> Create a Desktop OAuth client in Google Cloud and add its downloaded file to this project.</p></div></aside></div>
  </section>;
}

export default App;
