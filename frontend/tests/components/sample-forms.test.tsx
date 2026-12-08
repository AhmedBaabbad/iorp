import {recordOptions} from "./record-test-helpers";
import {changeControl,findRecordOption} from "./record-test-helpers";
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactNode } from 'react';
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';
import { loadMessages } from '@/i18n/messages';

const api = vi.hoisted(() => ({ products: vi.fn(), create: vi.fn(), get: vi.fn(), update: vi.fn() }));
const access = vi.hoisted(() => ({ allowed: true }));
vi.mock('@/features/auth/permission-hooks',()=>({usePermission:()=>false}));
vi.mock('@/features/auth', () => ({ useAuth: () => ({ hasPermission: () => access.allowed }) }));
vi.mock('@/features/samples/api/samples-api', () => ({ getSampleProducts: api.products, createSample: api.create, getSampleById: api.get, updateSample: api.update }));
// ARCH-PAGE-001: the customer is chosen with the picker (a server search); here it chooses the one customer.
vi.mock('@/features/customers', async () => {
  const { useEffect } = await import('react');
  return { CustomerPicker: ({ value, onChange }: { value: string; onChange: (id: string) => void }) => {
    useEffect(() => { if (!value) onChange('c1'); }, [value, onChange]);
    return <select aria-label="Customer" value={value} onChange={(e) => onChange(e.target.value)}><option value="c1">Customer (C1)</option></select>;
  } };
});
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn() }), useParams: () => ({ id: 's1' }) }));
vi.mock('@/components/layout/page-frame', () => ({ PageFrame: ({ children }: { children: ReactNode }) => <main>{children}</main> }));
import { SampleForm } from '@/features/samples/components/SampleForm';
import { SampleEditForm } from '@/features/samples/components/SampleEditForm';

let messages: Awaited<ReturnType<typeof loadMessages>>;
beforeAll(async () => { messages = await loadMessages('en'); });
afterEach(cleanup);
const definition = { key: 'generic', name_ar: 'منتج', name_en: 'Generic product', active: true, default_unit: 'kg', properties: [
  { key: 'dimension', name_ar: 'المقاس', name_en: 'Dimension', kind: 'number', required: true, unit: 'mm', options: [] },
] };
const item = { id: 'i1', line_no: 1, product_type: 'generic', requested_spec_json: { dimension: 9 }, property_values: { dimension: 9 },
  quantity: null, unit: null, revises_item_id: null, cancelled_at: null, outcome: 'pending', evaluated_at: null, product_definition: definition };
const saved = { id: 's1', sample_code: 'RFS-001', status: 'requested', is_sample_requested: false, final_outcome: 'pending',
  request_date: '2026-10-06T10:00:00Z', notes: 'Original', items: [item] };
beforeEach(() => { access.allowed = true; vi.clearAllMocks(); api.products.mockResolvedValue([definition]); api.get.mockResolvedValue(saved); api.create.mockResolvedValue(saved); api.update.mockResolvedValue(saved); });
function ui(node: ReactNode) { return render(<NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">{node}</NextIntlClientProvider>); }

it('restricts lifecycle choices and offers no hand-chosen decision', async () => {
  access.allowed = false;
  ui(<SampleEditForm />);
  await screen.findByLabelText('Dimension');
  const status = screen.getByRole('combobox', {name: 'Status'}) as HTMLInputElement;
  expect(recordOptions(status).map(option => option.value)).toEqual(['requested']);
  expect(recordOptions(status).some(option => option.value === 'accepted')).toBe(false); // the final outcome is worked out from the items
  expect(screen.queryByRole('button', { name: 'Cancel item' })).toBeNull();
});

it('submits typed property values from the creation screen without a JSON editor', async () => {
  const { container } = ui(<SampleForm />);
  const option = await findRecordOption('Generic product');
  fireEvent.click(option);
  changeControl(screen.getByLabelText('Dimension'), { target: { value: '14.25' } });
  fireEvent.submit(container.querySelector('form')!);
  await waitFor(() => expect(api.create).toHaveBeenCalled());
  const body = api.create.mock.calls[0][0];
  expect(body).toMatchObject({ customer_id: 'c1', items: [{ product_type: 'generic', property_values: { dimension: 14.25 } }] });
  expect(body.items[0]).not.toHaveProperty('requested_spec_json');
  expect(container.querySelectorAll('textarea')).toHaveLength(1); // notes only
});

it('requests two sizes of one product in a single sample', async () => {
  const { container } = ui(<SampleForm />);
  fireEvent.click(await findRecordOption('Generic product'));
  changeControl(screen.getByLabelText('Dimension'), { target: { value: '5' } });
  fireEvent.click(screen.getByRole('button', { name: '+ Add item' }));
  await waitFor(() => expect(screen.getAllByLabelText('Dimension')).toHaveLength(2)); // the new item starts from the same product
  changeControl(screen.getAllByLabelText('Dimension')[1], { target: { value: '12' } });
  fireEvent.submit(container.querySelector('form')!);
  await waitFor(() => expect(api.create).toHaveBeenCalled());
  expect(api.create.mock.calls[0][0].items.map((i: { product_type: string; property_values: unknown }) => [i.product_type, i.property_values]))
    .toEqual([['generic', { dimension: 5 }], ['generic', { dimension: 12 }]]);
});

it('preserves each typed zero and saves an opted-in range from the sample form',async()=>{
  api.products.mockResolvedValue([{...definition,properties:[{...definition.properties[0],allows_range:true}]}]);
  const {container}=ui(<SampleForm/>);
  fireEvent.click(await findRecordOption('Generic product'));
  const field=screen.getByLabelText('Dimension') as HTMLInputElement;
  let text='';for(const char of '0.70-0.75'){text+=char;changeControl(field,{target:{value:text}});expect(field.value).toBe(text);}
  fireEvent.submit(container.querySelector('form')!);
  await waitFor(()=>expect(api.create).toHaveBeenCalled());
  expect(api.create.mock.calls[0][0].items[0].property_values).toEqual({dimension:{min:.7,max:.75}});
});

it('loads saved values and sends changed specifications on edit', async () => {
  const { container } = ui(<SampleEditForm />);
  const field = await screen.findByLabelText('Dimension');
  expect((field as HTMLInputElement).value).toBe('9');
  changeControl(field, { target: { value: '10' } });
  fireEvent.submit(container.querySelector('form')!);
  await waitFor(() => expect(api.update).toHaveBeenCalled());
  expect(api.update.mock.calls[0][1].items).toEqual([expect.objectContaining({ id: 'i1', product_type: 'generic', property_values: { dimension: 10 } })]);
});

it('sends an unchanged item back exactly as it was saved', async () => {
  api.get.mockResolvedValue({ ...saved, items: [{ ...item, product_type: 'Old label', product_definition: null, property_values: { old: 'Historical value' },
    requested_spec_json: { old: 'Historical value' } }] });
  const { container } = ui(<SampleEditForm />);
  await screen.findByText('Historical value');
  changeControl(container.querySelector('textarea')!, { target: { value: 'New notes' } });
  fireEvent.submit(container.querySelector('form')!);
  await waitFor(() => expect(api.update).toHaveBeenCalled());
  const body = api.update.mock.calls[0][1];
  expect(body.notes).toBe('New notes');
  expect(body.items).toEqual([expect.objectContaining({ id: 'i1', product_type: 'Old label', property_values: { old: 'Historical value' } })]);
});

it('keeps an evaluated item\'s product and specification and lets it be cancelled', async () => {
  api.get.mockResolvedValue({ ...saved, items: [{ ...item, outcome: 'accepted', evaluated_at: '2026-10-07T10:00:00Z' },
    { ...item, id: 'i2', line_no: 2, property_values: { dimension: 12 }, requested_spec_json: { dimension: 12 } }] });
  const { container } = ui(<SampleEditForm />);
  await waitFor(() => expect(screen.getAllByLabelText('Dimension')).toHaveLength(2));
  await waitFor(() => expect(screen.getAllByLabelText('Dimension')[1].matches(':disabled')).toBe(false)); // once the products are read
  expect(screen.getAllByLabelText('Dimension')[0].matches(':disabled')).toBe(true);
  expect(screen.getByText(/This item has been evaluated/)).toBeTruthy();
  fireEvent.click(screen.getAllByRole('button', { name: 'Cancel item' })[1]);
  fireEvent.submit(container.querySelector('form')!);
  await waitFor(() => expect(api.update).toHaveBeenCalled());
  expect(api.update.mock.calls[0][1].items.map((i: { id: string; cancelled: boolean }) => [i.id, i.cancelled])).toEqual([['i1', false], ['i2', true]]);
});

it('loads the saved template for an inactive product absent from the choices', async () => {
  api.products.mockResolvedValue([]);
  api.get.mockResolvedValue({ ...saved, items: [{ ...item, product_definition: { ...definition, active: false } }] });
  ui(<SampleEditForm />);
  expect((await screen.findByLabelText('Dimension') as HTMLInputElement).value).toBe('9');
});

it('uses the shared unit choices when requesting a physical sample', async () => {
  const { container } = ui(<SampleForm />);
  const option = await findRecordOption('Generic product');
  fireEvent.click(option);
  fireEvent.click(screen.getByRole('checkbox'));
  const unit = screen.getByRole('combobox', {name: 'Unit'}) as HTMLInputElement;
  expect(unit).toBeTruthy();
  expect(unit.value).toMatch(/kilogram/i);
  expect(recordOptions(unit).some(option => option.value === 'mm')).toBeTruthy();
  changeControl(unit, { target: { value: 'mm' } });
  changeControl(screen.getByLabelText('Requested Sample Quantity 1'), { target: { value: '3' } });
  fireEvent.submit(container.querySelector('form')!);
  await waitFor(() => expect(api.create).toHaveBeenCalled());
  expect(api.create.mock.calls[0][0].items[0]).toMatchObject({ unit: 'mm', quantity: 3 });
});

it('preserves an older unit while offering shared choices on edit', async () => {
  api.get.mockResolvedValue({ ...saved, is_sample_requested: true, items: [{ ...item, quantity: '2', unit: 'Legacy unit' }] });
  ui(<SampleEditForm />);
  await screen.findByLabelText('Dimension');
  const unit = screen.getByRole('combobox', {name: 'Unit'}) as HTMLInputElement;
  expect(unit.value).toBe('Legacy unit');
  expect(recordOptions(unit).some(option => option.value === 'kg')).toBeTruthy();
});
