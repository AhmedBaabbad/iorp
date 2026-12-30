import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactNode } from 'react';
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';
import { loadMessages } from '@/i18n/messages';

const api = vi.hoisted(() => ({ get: vi.fn() }));
const nav = vi.hoisted(() => ({ query: '', replace: vi.fn() }));
const identity = vi.hoisted(() => ({ id: 'one', permissions: ['quality:quality_checks:read'] }));
vi.mock('@/features/auth', () => ({ useAuth: () => ({ user: { id: identity.id, full_name: 'Reviewer' }, permissions: identity.permissions, hasPermission: (code: string) => identity.permissions.includes(code) }) }));
vi.mock('@/lib/api-client', () => ({ apiClient: api.get }));
vi.mock('next/navigation', () => ({ useSearchParams: () => new URLSearchParams(nav.query), usePathname: () => '/dashboard', useRouter: () => ({ replace: nav.replace }) }));
vi.mock('@/components/layout/page-frame', () => ({ PageFrame: ({ children, title, action }: { children: ReactNode; title: string; action: ReactNode }) => <main><h1>{title}</h1>{action}{children}</main> }));
import { DashboardWorkspace } from '@/features/dashboard/DashboardWorkspace';
let en: Awaited<ReturnType<typeof loadMessages>>, ar: Awaited<ReturnType<typeof loadMessages>>;
beforeAll(async () => { en = await loadMessages('en'); ar = await loadMessages('ar'); });
beforeEach(() => { api.get.mockReset(); nav.query = ''; nav.replace.mockReset(); identity.id = 'one'; identity.permissions = ['quality:quality_checks:read']; });
afterEach(cleanup);

it.each(['ar', 'en'])('ranks shipping customers by descending positive weight and explains the criterion in %s', async locale => {
  identity.permissions = ['shipping:shipments:read'];
  api.get.mockResolvedValue({ ...board, module: 'shipping', cards: [], rankings: [{ key: 'top_customers', unit: 'kg', items: [
    { label: 'Zero customer', value: '0' }, { label: 'Small customer', value: '5' },
    { label: 'Largest customer', value: '1250', href: '/customers/top' }, { label: 'Second customer', value: '800' },
    { label: 'Fractional customer', value: '0.001' },
  ] }] });
  render(ui(locale, 'shipping'));
  const ranking = await screen.findByRole('article', { name: locale === 'ar' ? 'أبرز العملاء' : 'Leading customers' });
  expect(within(ranking).queryByText('Zero customer')).toBeNull();
  expect(within(ranking).getByText(/وزن البوابة|gate weight/)).toBeTruthy();
  expect(within(ranking).getByRole('link', { name: 'Largest customer' }).getAttribute('href')).toBe('/customers/top');
  const rows = ranking.querySelectorAll('.rankRow');
  expect(Array.from(rows).map(row => row.textContent)).toEqual([
    expect.stringContaining('Largest customer'), expect.stringContaining('Second customer'),
    expect.stringContaining('Small customer'), expect.stringContaining('Fractional customer'),
  ]);
  expect(within(ranking).getByText('0.001')).toBeTruthy();
});

it('shows a specific empty state when all shipping ranking weights are zero', async () => {
  identity.permissions = ['shipping:shipments:read'];
  api.get.mockResolvedValue({ ...board, module: 'shipping', cards: [], rankings: [{ key: 'top_customers', unit: 'kg', items: [{ label: 'Zero customer', value: '0' }] }] });
  render(ui('en', 'shipping'));
  expect(await screen.findByText('No customers with a positive recorded dispatched weight in this period.')).toBeTruthy();
  expect(screen.queryByText('Zero customer')).toBeNull();
});

it('keeps commercial follow-ups and sample decisions visible beyond the first four overview cards', async () => {
  identity.permissions = ['commercial:samples:read', 'commercial:follow_ups:read'];
  api.get.mockResolvedValue({ ...board, module: 'commercial', cards: [
    ...['new_customers', 'quotes_issued', 'orders_confirmed', 'samples_requested'].map(key => ({ key, value: '1' })),
    ...['overdue_follow_ups', 'due_today_follow_ups', 'upcoming_follow_ups', 'samples_accepted', 'samples_rejected', 'samples_pending_decision', 'samples_awaiting_evaluation']
      .map(key => ({ key, style: 'count', value: '2', href: '/samples' })),
  ] });
  render(ui());
  expect(await screen.findByText('Finally accepted samples')).toBeTruthy();
  expect(screen.getByText('Finally rejected samples')).toBeTruthy();
  expect(screen.getByText('Follow-ups remaining today')).toBeTruthy();
  expect(screen.getByRole('region', { name: 'Follow-ups and deadlines' })).toBeTruthy();
  expect(screen.getByRole('region', { name: 'Samples and customer decisions' })).toBeTruthy();
});
const board = { module: 'quality', period: '3m', start: '2026-07-01', end: '2026-10-01', cards: [
  { key: 'checks_closed', value: '123', previous: '100', spark: ['10','15','12'], href: '/quality-checks' },
  { key: 'acceptance_rate', value: '95', unit: '%', style: 'gauge', href: '/quality-checks' },
  { key: 'open_checks', value: '7', style: 'count', href: '/quality-checks' },
], series: [], breakdowns: [], rankings: [], attention: [], attention_total: 0 };
const ui = (locale = 'en', department?: 'quality' | 'shipping' | 'production') => <NextIntlClientProvider locale={locale} messages={locale === 'ar' ? ar : en} timeZone="UTC"><DashboardWorkspace department={department} /></NextIntlClientProvider>;

it.each(['ar', 'en'])('groups quality decisions and corrective actions without hiding period indicators in %s', async locale => {
  api.get.mockResolvedValue({ ...board, cards: [
    ...board.cards,
    { key: 'pending_rejections', value: '3', style: 'count', href: '/quality-rejections' },
    { key: 'ncrs_opened', value: '4', previous: '2' },
    { key: 'open_ncrs', value: '5', style: 'count' },
    { key: 'overdue_actions', value: '6', style: 'count', href: '/corrective-actions' },
    { key: 'certificates', value: '8' }, { key: 'defects', value: '9' },
  ] });
  render(ui(locale, 'quality'));
  const performance = await screen.findByRole('region', { name: locale === 'ar' ? 'أداء الفحص والجودة' : 'Inspection performance' });
  expect(within(performance).getByText('123')).toBeTruthy();
  expect(within(performance).getByText('8')).toBeTruthy();
  expect(within(performance).getByText('95.0%')).toBeTruthy();
  const decisions = screen.getByRole('region', { name: locale === 'ar' ? 'الفحوص وقرارات الرفض المعلّقة' : 'Inspections and rejection decisions' });
  expect(within(decisions).getByRole('link', { name: /3/ }).getAttribute('href')).toBe('/quality-rejections');
  const corrective = screen.getByRole('region', { name: locale === 'ar' ? 'عدم المطابقة والإجراءات التصحيحية' : 'Non-conformances and corrective actions' });
  expect(within(corrective).getByText('4')).toBeTruthy();
  expect(within(corrective).getByRole('link', { name: /6/ }).getAttribute('href')).toBe('/corrective-actions');
});

it.each(['ar', 'en'])('renders all shipping statuses and return reasons with localized performance groups in %s', async locale => {
  identity.permissions = ['shipping:shipments:read', 'shipping:returns:read'];
  const enums = (locale === 'ar' ? ar : en).sharedEnums as Record<string, Record<string, Record<string, string>>>;
  const shipping = { ...board, module: 'shipping', cards: [
    { key: 'dispatched', value: '11' }, { key: 'delivered', value: '10' },
    { key: 'delivery_rate', value: '80', previous: '75', style: 'gauge', unit: '%' },
    { key: 'shipped_weight', value: '200', unit: 'kg' },
    { key: 'ready', value: '2', style: 'count' }, { key: 'in_transit', value: '3', style: 'count' },
    { key: 'failed', value: '1' }, { key: 'returns', value: '4' },
  ], breakdowns: [
    { key: 'open_by_status', style: 'funnel', items: ['draft', 'ready', 'dispatched', 'not_delivered'].map(key => ({ key, value: '1' })) },
    { key: 'returns_by_reason', style: 'donut', items: Object.keys(enums.shipping.returnReason).map(key => ({ key, value: '1' })) },
    { key: 'deliveries_by_city', style: 'bars', items: [{ key: 'city-1', label: 'مدينة الاختبار', value: '2' }] },
  ] };
  api.get.mockResolvedValue(shipping);
  const view = render(ui(locale, 'shipping'));
  const performance = await screen.findByRole('region', { name: locale === 'ar' ? 'أداء الشحن والتسليم' : 'Dispatch and delivery performance' });
  expect(within(performance).getByText('80.0%')).toBeTruthy();
  expect(within(performance).getByText('75.0%')).toBeTruthy();
  for (const label of Object.values(enums.shipping.returnReason)) expect(screen.getByText(label)).toBeTruthy();
  for (const key of ['draft', 'ready', 'dispatched', 'not_delivered']) expect(screen.getByText(enums.shipping.status[key])).toBeTruthy();
  expect(screen.getByText('مدينة الاختبار')).toBeTruthy();
  const exceptions = screen.getByRole('region', { name: locale === 'ar' ? 'تعثر التسليم والمرتجعات' : 'Delivery failures and returns' });
  expect(within(exceptions).getByText('4')).toBeTruthy();
  expect(api.get).toHaveBeenCalledWith('/shipping/dashboard?period=3m');
  api.get.mockResolvedValue({ ...shipping, cards: shipping.cards.map(card => card.key === 'dispatched' ? { ...card, value: '12' } : card) });
  fireEvent.click(screen.getByRole('button', { name: /6M|٦ش|6ش|٦ أشهر|6 أشهر/ }));
  expect(nav.replace).toHaveBeenCalledWith('/dashboard?period=6m', { scroll: false });
  nav.query = 'period=6m';
  view.rerender(ui(locale, 'shipping'));
  await waitFor(() => expect(api.get).toHaveBeenCalledWith('/shipping/dashboard?period=6m'));
  expect(await screen.findByText('12')).toBeTruthy();
});

it.each(['ar', 'en'])('renders every quality breakdown value without a missing enum in %s', async locale => {
  const enums = (locale === 'ar' ? ar : en).sharedEnums as Record<string, Record<string, Record<string, string>>>;
  const fields = { checks_by_result: 'qualityCheckResult', checks_by_type: 'qualityCheckCheckType', defects_by_category: 'qualityDefectDefectCategory', rejections_by_reason: 'qualityRejectionRejectionReason', ncrs_by_stage: 'Stages' };
  api.get.mockResolvedValue({ ...board, breakdowns: Object.entries(fields).map(([key, field]) => ({ key, style: 'bars', items: Object.keys(enums.quality[field]).map(key => ({ key, value: '1' })) })) });
  render(ui(locale, 'quality'));
  await screen.findByText('123');
  for (const field of Object.values(fields)) for (const label of Object.values(enums.quality[field])) expect(screen.getAllByText(label).length).toBeGreaterThan(0);
});

it('shows only server-authorized groups for returns-only access', async () => {
  identity.permissions = ['shipping:returns:read'];
  api.get.mockResolvedValue({ ...board, module: 'shipping', cards: [{ key: 'returns', value: '4' }] });
  render(ui('en', 'shipping'));
  expect(await screen.findByRole('region', { name: 'Delivery failures and returns' })).toBeTruthy();
  expect(screen.queryByRole('region', { name: 'Dispatch and delivery performance' })).toBeNull();
  expect(screen.queryByRole('region', { name: 'At the gate and on the road' })).toBeNull();
});

it('loads only authorized departments and groups workload separately from period indicators', async () => {
  api.get.mockResolvedValue(board);
  render(ui());
  expect(await screen.findByText('123')).toBeTruthy();
  expect(screen.getByText('Current workload')).toBeTruthy();
  expect(screen.getByText('95.0%')).toBeTruthy();
  expect(api.get.mock.calls.every(([path]) => path === '/quality/dashboard?period=3m' || path === '/dashboard/summary')).toBe(true);
  expect(screen.queryByRole('link', { name: 'Shipping & delivery' })).toBeNull();
});

it('clears the previous identity data immediately while the new request is pending', async () => {
  api.get.mockResolvedValue(board);
  const view = render(ui('en', 'quality'));
  await screen.findByText('123');
  identity.id = 'two';
  api.get.mockImplementation(() => new Promise(() => {}));
  view.rerender(ui('en', 'quality'));
  expect(screen.queryByText('123')).toBeNull();
});

it('shows a localized Arabic department and a recoverable load error', async () => {
  api.get.mockRejectedValue(new Error('Offline'));
  render(ui('ar', 'quality'));
  expect(await screen.findByRole('alert')).toBeTruthy();
  api.get.mockResolvedValue(board);
  fireEvent.click(screen.getByRole('button', { name: /تحديث البيانات/ }));
  await waitFor(() => expect(screen.queryByRole('alert')).toBeNull());
  expect(screen.getByText('الفحوص المكتملة')).toBeTruthy();
});

it.each(['ar','en'])('localizes units in breakdowns and rankings in %s',async locale=>{
 api.get.mockResolvedValue({...board,breakdowns:[{key:'checks_by_result',style:'bar',unit:'roll',items:[{key:'machine',label:'Machine_PP',value:'185'}]}],rankings:[{key:'top_customers',unit:'roll',items:[{label:'Stretch Film',value:'113'}]}]});
 render(ui(locale as 'ar'|'en','quality'));
 expect(await screen.findByText(locale==='ar'?'185 لفة':'185 roll')).toBeTruthy();
 expect(screen.getByText(locale==='ar'?'113 لفة':'113 roll')).toBeTruthy();
});

it.each(['ar', 'en'])('renders production scrap dispositions and literal user reasons in %s without a translation error', async locale => {
  identity.permissions = ['production:results:read'];
  api.get.mockResolvedValue({ ...board, module: 'production', cards: [], breakdowns: [{
    key: 'scrap_by_reason', style: 'bars', unit: 'kg', items: [
      { key: 'scrap', value: '100', label: null },
      { key: 'custom-trim', value: '20', label: 'قص الحواف' },
      { key: 'process', value: '10', label: 'process' },
    ],
  }] });
  render(ui(locale, 'production'));
  expect(await screen.findByText(locale === 'ar' ? 'هالك / تالف' : 'Scrap / damaged')).toBeTruthy();
  expect(screen.getByText('قص الحواف')).toBeTruthy();
  expect(screen.getByText('process')).toBeTruthy();
});
