import {changeControl} from "./record-test-helpers";
vi.mock("next/navigation",async()=> (await import("./list-navigation")).listNavigation);
/** SAMPLES-002: the final outcome with each item's own outcome, and one evaluation sitting for several items. */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { NextIntlClientProvider } from 'next-intl';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { loadMessages } from '@/i18n/messages';
import { FinalOutcomeBadge, ItemOutcomeChips, OutcomeSummary } from '@/features/samples/components/SampleOutcome';
import { SampleEvaluationsList } from '@/features/sample-evaluations/components/SampleEvaluationsList';
import type { SampleItem, SampleProductDefinition } from '@/features/samples/types';

const api = vi.hoisted(() => ({ list: vi.fn(), batch: vi.fn() }));
vi.mock('@/hooks/useFormatter', () => ({ useFormatter: () => ({ date: () => '06/10/2026' }) }));
vi.mock('@/features/auth/permission-hooks', () => ({ usePermission: () => true, useHasAnyPermission: () => true }));
vi.mock('@/features/sample-evaluations/api/sample-evaluations-api', () => ({
  listSampleEvaluations: api.list, createSampleEvaluations: api.batch, updateSampleEvaluation: vi.fn(), deleteSampleEvaluation: vi.fn() }));

const definition: SampleProductDefinition = { key: 'sheet', name_ar: 'لوح', name_en: 'Sheet', active: true, default_unit: 'kg', properties: [
  { key: 'thickness', name_ar: 'السماكة', name_en: 'Thickness', kind: 'number', required: true, unit: 'mm', options: [] },
  { key: 'colour', name_ar: 'اللون', name_en: 'Colour', kind: 'text', required: false, unit: null, options: [] },
] };
function item(line: number, thickness: number, outcome: SampleItem['outcome']): SampleItem {
  const values = { thickness, colour: 'Blue' };
  return { id: `i${line}`, line_no: line, product_type: 'sheet', requested_spec_json: values, property_values: values, quantity: '2', unit: 'kg',
    revises_item_id: null, cancelled_at: null, outcome, evaluated_at: null, product_definition: definition };
}
beforeEach(() => { vi.clearAllMocks(); api.list.mockResolvedValue([]); api.batch.mockResolvedValue([]); });
afterEach(cleanup);
async function ui(node: ReactNode, locale: 'ar' | 'en' = 'en') {
  const messages = await loadMessages(locale);
  return render(<NextIntlClientProvider locale={locale} messages={messages} timeZone="UTC">{node}</NextIntlClientProvider>);
}

it('names each item by what tells the sizes apart and marks which one was accepted', async () => {
  const items = [item(1, 5, 'accepted'), item(2, 12, 'rejected')];
  await ui(<><FinalOutcomeBadge outcome="partially_accepted" /><ItemOutcomeChips items={items} /><OutcomeSummary items={items} /></>);
  expect(screen.getByText('Partially accepted')).toBeTruthy();
  expect(screen.getByText('5 mm')).toBeTruthy();
  expect(screen.getByText('12 mm')).toBeTruthy();
  expect(screen.getByText(/Accepted: Line 1 \(5 mm\)/)).toBeTruthy();
  expect(screen.getByText(/Rejected: Line 2 \(12 mm\)/)).toBeTruthy();
  expect(screen.queryByText(/Blue/)).toBeNull(); // the colour is the same on both: it does not tell them apart
});

it('shows the final outcome in Arabic and leaves a modified item out of the chips', async () => {
  const items = [item(1, 5, 'accepted'), item(2, 12, 'revised'), item(3, 11, 'accepted')];
  await ui(<><FinalOutcomeBadge outcome="accepted" /><ItemOutcomeChips items={items} /></>, 'ar');
  expect(screen.getByText('مقبولة')).toBeTruthy();
  expect(screen.queryByText(/12/)).toBeNull();
  expect(screen.getByText(/11/)).toBeTruthy();
});

it('gives each open item its own result in one evaluation sitting', async () => {
  const items = [item(1, 5, 'pending'), item(2, 12, 'pending'), item(3, 20, 'cancelled')];
  const changed = vi.fn();
  await ui(<SampleEvaluationsList sampleId="s1" items={items} onChanged={changed} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Add Evaluation' }));
  expect(screen.queryByText(/Line 3/)).toBeNull(); // a cancelled item takes no result
  changeControl(screen.getByLabelText('Evaluation Result — Line 2 (12 mm)'), { target: { value: 'rejected' } });
  changeControl(screen.getByLabelText('Next Action — Line 2 (12 mm)'), { target: { value: 'close_request' } });
  changeControl(screen.getByLabelText('Comments — Line 1 (5 mm)'), { target: { value: 'Fits' } });
  changeControl(screen.getByLabelText('Comments — Line 2 (12 mm)'), { target: { value: 'Too thick' } });
  fireEvent.submit(screen.getByLabelText('Comments — Line 1 (5 mm)').closest('form')!);
  await waitFor(() => expect(api.batch).toHaveBeenCalled());
  expect(api.batch.mock.calls[0][0]).toBe('s1');
  expect(api.batch.mock.calls[0][1].items).toEqual([
    { sample_item_id: 'i1', result_status: 'accepted', next_action: 'proceed_to_quote', comments: 'Fits' },
    { sample_item_id: 'i2', result_status: 'rejected', next_action: 'close_request', comments: 'Too thick' },
  ]);
  await waitFor(() => expect(changed).toHaveBeenCalled()); // the sample is read again: its outcomes changed
});
