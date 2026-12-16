import {changeControl} from "./record-test-helpers";
import { render, screen, fireEvent, cleanup, waitFor, act } from '@testing-library/react';
import { it, expect, vi, afterEach } from 'vitest';
import { NextIntlClientProvider } from 'next-intl';
import en from '@/i18n/locales/en/platform.json';
import ar from '@/i18n/locales/ar/platform.json';
import commonEn from '@/i18n/locales/en/common.json';
import commonAr from '@/i18n/locales/ar/common.json';
const mocks = vi.hoisted(() => ({ api: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => ({ ...await importOriginal<typeof import('@/lib/api-client')>(), apiClient: mocks.api }));
import { PlatformStepUpDialog } from '@/features/platform/PlatformStepUpDialog';
import { requestStepUp } from '@/features/platform/platform-step-up';
vi.mock('@/features/platform/platform-auth-context', () => ({ usePlatformAuth: () => ({ token: 'session', logout: vi.fn() }) }));
vi.mock('@/features/platform/platform-protected-route', () => ({ PlatformProtectedRoute: ({ children }: { children: React.ReactNode }) => children }));
import { PlatformSecurityPage } from '@/features/platform/PlatformSecurityPage';
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it.each(['en', 'ar'])('verifies exact action without persisting credentials in %s', async locale => {
  const labels = locale === 'ar' ? ar : en;
  mocks.api.mockResolvedValue({ authorization: 'single-use-proof' });
  render(<NextIntlClientProvider locale={locale} messages={{ platform: labels, common: locale === 'ar' ? commonAr : commonEn }}><PlatformStepUpDialog /></NextIntlClientProvider>);
  let promise: Promise<string>;
  act(() => { promise = requestStepUp({ method: 'PUT', path: '/platform/organizations/id/storage', body: { quota_bytes: 12345 }, token: 'session' }); });
  changeControl(screen.getByLabelText(labels.security.password), { target: { value: 'password' } });
  changeControl(screen.getByLabelText(labels.security.code), { target: { value: locale === 'ar' ? '١٢٣٤٥٦' : '123456' } });
  fireEvent.click(screen.getByRole('button', { name: labels.security.verify }));
  await expect(promise!).resolves.toBe('single-use-proof');
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  expect(mocks.api).toHaveBeenCalledWith('/platform/mfa/step-up', expect.objectContaining({ body: {
    password: 'password', code: '123456', method: 'PUT', path: '/platform/organizations/id/storage', body: { quota_bytes: 12345 },
  } }));
});

it('keeps organization verification open when the code has the wrong format', async () => {
  mocks.api.mockResolvedValue({ authorization: 'organization-proof' });
  render(<NextIntlClientProvider locale="en" messages={{ platform: en, common: commonEn }}><PlatformStepUpDialog /></NextIntlClientProvider>);
  let promise: Promise<string>;
  const body = { name: 'Example organization' };
  act(() => { promise = requestStepUp({ method: 'POST', path: '/platform/organizations', body, token: 'session' }); });
  changeControl(screen.getByLabelText(en.security.password), { target: { value: 'password' } });
  const codeInput = screen.getByLabelText(en.security.code);
  changeControl(codeInput, { target: { value: 'invalid-code' } });
  fireEvent.click(screen.getByRole('button', { name: en.security.verify }));
  expect(screen.getByRole('alert').textContent).toBe(en.security.invalidCodeFormat);
  expect(mocks.api).not.toHaveBeenCalled();

  changeControl(codeInput, { target: { value: '123456' } });
  fireEvent.click(screen.getByRole('button', { name: en.security.verify }));
  await expect(promise!).resolves.toBe('organization-proof');
  expect(mocks.api).toHaveBeenCalledWith('/platform/mfa/step-up', expect.objectContaining({ body: {
    password: 'password', code: '123456', method: 'POST', path: '/platform/organizations', body,
  } }));
});

it('does not authorize when verification fails and supports cancellation', async () => {
  mocks.api.mockRejectedValue(new Error('Expired session'));
  render(<NextIntlClientProvider locale="en" messages={{ platform: en, common: commonEn }}><PlatformStepUpDialog /></NextIntlClientProvider>);
  let promise: Promise<string>;
  act(() => { promise = requestStepUp({ method: 'DELETE', path: '/platform/administrators/id' }); });
  const rejected = expect(promise!).rejects.toThrow();
  changeControl(screen.getByLabelText(en.security.password), { target: { value: 'password' } });
  fireEvent.click(screen.getByRole('button', { name: en.security.verify }));
  expect(await screen.findByRole('alert')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: en.security.cancel }));
  await rejected;
  expect(screen.queryByRole('dialog')).toBeNull();
});

it.each(['en', 'ar'])('requires saved recovery codes before enrollment confirmation in %s', async locale => {
  const labels=locale==='ar'?ar:en;
  mocks.api.mockImplementation((path: string) => Promise.resolve(path.endsWith('/enroll') ? {
    secret:'SYNTHETIC-SETUP-KEY', recovery_codes:['synthetic-recovery-code'],
  } : path.endsWith('/confirm') ? { login_required:true } : {enabled:false}));
  render(<NextIntlClientProvider locale={locale} messages={{platform:labels}}><PlatformSecurityPage /></NextIntlClientProvider>);
  changeControl(screen.getByLabelText(labels.security.password),{target:{value:'password'}});
  fireEvent.click(screen.getByRole('button',{name:labels.security.enroll}));
  expect(await screen.findByText('SYNTHETIC-SETUP-KEY')).toBeTruthy();
  expect((screen.getByRole('button',{name:labels.security.verify}) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText(labels.security.saved));
  changeControl(screen.getByLabelText(labels.security.code),{target:{value:'123456'}});
  fireEvent.click(screen.getByRole('button',{name:labels.security.verify}));
  await screen.findByText(labels.security.loginAgain);
  expect(screen.queryByText('SYNTHETIC-SETUP-KEY')).toBeNull();
  expect(screen.queryByText('synthetic-recovery-code')).toBeNull();
  expect(mocks.api).toHaveBeenCalledWith('/platform/mfa/confirm',expect.objectContaining({body:{code:'123456',saved_recovery_codes:true}}));
});
