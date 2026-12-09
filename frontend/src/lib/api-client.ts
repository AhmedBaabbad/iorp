import { getStoredAccessToken, removeStoredAccessToken, storeAccessToken } from "./auth";
import { getStoredPlatformToken, removeStoredPlatformToken, storePlatformToken } from "./platform-auth";
import { actionOf, pushAction } from "./notify-store";

type ApiClientOptions = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  token?: string | null;
  headers?: HeadersInit;
  skipRefresh?: boolean;
  // Return the Response itself (PDF, HTML) once it succeeds; errors and session refresh work as for JSON.
  raw?: boolean;
  // false: no automatic message after a successful change (the screen says nothing, or something of its own later).
  notify?: boolean;
};

export class ApiClientError extends Error {
  status: number;
  details: unknown;

  constructor(message: string, status: number, details?: unknown) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.details = details;
  }
}

// SEC-001: same origin by default — the site forwards /api/v1 to the backend (next.config rewrites, or the reverse proxy in
// production), so the session cookie is first-party. Set NEXT_PUBLIC_API_BASE_URL only for a deliberately separate API host.
export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";

const ORGANIZATION_STATUS_BY_CODE = {
  ORGANIZATION_SUSPENDED: "suspended",
  ORGANIZATION_INACTIVE: "inactive",
  ORGANIZATION_ARCHIVED: "archived",
} as const;

type OrganizationStatus = (typeof ORGANIZATION_STATUS_BY_CODE)[keyof typeof ORGANIZATION_STATUS_BY_CODE];

function buildUrl(path: string) {
  const baseUrl = API_BASE_URL.replace(/\/$/, "");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;

  return `${baseUrl}/api/v1${normalizedPath}`;
}

function extractDetailMessage(detail: unknown): string | null {
  if (typeof detail === "string") {
    return detail;
  }

  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => (item && typeof item === "object" && "msg" in item ? String(item.msg) : null))
      .filter((msg): msg is string => Boolean(msg));
    return messages.length > 0 ? messages.join("; ") : null;
  }

  return null;
}

async function readResponse(response: Response) {
  if (response.status === 204) {
    return null;
  }

  const contentType = response.headers.get("content-type") ?? "";

  if (!contentType.includes("application/json")) {
    return null;
  }

  const text = await response.text();
  if (!text) {
    return null;
  }

  return normalizeDecimals(JSON.parse(text));
}

/** Numbers are shown as they were entered: the server sends decimals at their column scale ("5.000", "120.50"), so a
 *  trailing-zero decimal is trimmed ("5", "120.5") on the way in. Only numeric fields are touched (by key), and only
 *  strings that are a plain decimal, so codes, references, phones and other typed text keep every character. */
const NUMERIC_KEY = /(quantity|qty|weight|_kg$|_mm$|width|thickness|length|diameter|percent|percentage|_pct$|price|amount|total|cost|rate$|value|^min$|^max$|target|good|scrap|rework|samples|hours|net|gross|difference|tolerance|factor|capacity|speed|output|waste|loss|yield|density|gsm|micron|core|roll)/i;
const TEXT_KEY = /(_no$|number|code|reference|phone|iban|swift|plate|_id$|^id$|name|label|note|remark|description|address|email|text|token|key$)/i;
const TRAILING_ZERO_DECIMAL = /^-?\d+\.\d*0$/;

export function trimDecimal(value: string): string {
  return TRAILING_ZERO_DECIMAL.test(value) ? value.replace(/0+$/, "").replace(/\.$/, "") : value;
}

export function normalizeDecimals<T>(data: T, key = ""): T {
  if (typeof data === "string") {
    return (key && NUMERIC_KEY.test(key) && !TEXT_KEY.test(key) ? trimDecimal(data) : data) as T;
  }
  if (Array.isArray(data)) return data.map(item => normalizeDecimals(item, key)) as T;
  if (data && typeof data === "object") {
    return Object.fromEntries(Object.entries(data).map(([name, item]) => [name, normalizeDecimals(item, name)])) as T;
  }
  return data;
}

function getOrganizationStatus(data: unknown): OrganizationStatus | null {
  if (!data || typeof data !== "object" || !("code" in data)) {
    return null;
  }

  const code = String(data.code) as keyof typeof ORGANIZATION_STATUS_BY_CODE;
  return ORGANIZATION_STATUS_BY_CODE[code] ?? null;
}

function redirectForOrganizationStatus(
  path: string,
  response: Response,
  data: unknown,
  sentTenantToken: boolean,
): Promise<never> | null {
  const status = getOrganizationStatus(data);
  const shouldSkip =
    path.includes("/auth/login") ||
    path.includes("/platform/") ||
    path.includes("/system/bootstrap/") ||
    !sentTenantToken;

  if (response.status !== 403 || !status || shouldSkip || typeof window === "undefined") {
    return null;
  }

  removeStoredAccessToken();
  window.location.href = `/org-suspended?status=${status}`;
  return new Promise<never>(() => undefined);
}

function redirectForAccountStatus(path: string, response: Response, data: unknown, sentTenantToken: boolean): Promise<never> | null {
  if (!data || typeof data !== "object" || !("code" in data)) return null;
  const code = String(data.code);
  const account = code === "ACCOUNT_LOCKED" ? "locked" : code === "ACCOUNT_INACTIVE" ? "inactive" : null;
  if (response.status !== 403 || !account || !sentTenantToken || path.includes("/auth/login") || typeof window === "undefined") return null;
  removeStoredAccessToken();
  window.location.href = `/login?account=${account}`;
  return new Promise<never>(() => undefined);
}

let sessionRedirectInProgress = false;
let tenantRefreshPromise: Promise<string> | null = null;
let platformRefreshPromise: Promise<string> | null = null;

async function refreshAccessToken(isPlatform: boolean): Promise<string> {
  const current = isPlatform ? platformRefreshPromise : tenantRefreshPromise;
  if (current) return current;
  const readToken = () => isPlatform ? getStoredPlatformToken() : getStoredAccessToken();
  const before = readToken();
  const renew = async () => {
    // Another tab may have rotated the shared refresh cookie while we waited.
    const latest = readToken();
    if (latest && latest !== before) return latest;
    const response = await fetch(buildUrl(isPlatform ? "/platform/refresh" : "/auth/refresh"), {
      method: "POST",
      credentials: "include",
      cache: "no-store",
      headers: {"X-IORP-Language": typeof document !== "undefined" && document.documentElement.lang === "en" ? "en" : "ar"},
    });
    const data = await readResponse(response);
    if (!response.ok || !data || typeof data !== "object" || !("access_token" in data)) {
      throw new ApiClientError("Session refresh failed.", response.status, data);
    }
    const token = String(data.access_token);
    if (isPlatform) storePlatformToken(token); else storeAccessToken(token);
    return token;
  };
  const promise = Promise.resolve(typeof navigator !== 'undefined' && navigator.locks
    ? navigator.locks.request(isPlatform ? 'iorp-platform-refresh' : 'iorp-tenant-refresh', renew)
    : renew());
  if (isPlatform) platformRefreshPromise = promise; else tenantRefreshPromise = promise;
  try { return await promise; }
  finally {
    if (isPlatform) platformRefreshPromise = null; else tenantRefreshPromise = null;
  }
}

/** Renew the tenant access token now (used by the session guard for active users). */
export function refreshSession(): Promise<string> {
  return refreshAccessToken(false);
}

/** Network failures, rate limits and server outages do not prove that a session is invalid. */
export function isSessionRejected(error: unknown): boolean {
  return error instanceof ApiClientError && (error.status === 401 || error.status === 403);
}

function redirectForInvalidSession(path: string, response: Response, sentToken: boolean): Promise<never> | null {
  if (response.status !== 401 || !sentToken || typeof window === "undefined" || path.includes("/login") || sessionRedirectInProgress) return null;
  sessionRedirectInProgress = true;
  const isPlatform = path.startsWith("/platform/");
  if (isPlatform) removeStoredPlatformToken();
  else removeStoredAccessToken();
  window.location.replace(isPlatform ? "/platform/login?session=expired" : "/login?session=expired");
  return new Promise<never>(() => undefined);
}

/** Every successful change tells the user what happened (PROJECT-UX-NOTIFY); signing in, previews and downloads do not. */
function announce(path: string, options: ApiClientOptions) {
  const method = options.method ?? "GET";
  if (method === "GET" || options.raw || options.notify === false || options.token === null || typeof window === "undefined") return;
  const action = actionOf(method, path);
  if (action) pushAction(action, true);
}

export async function apiClient<TResponse>(
  path: string,
  options: ApiClientOptions = {},
): Promise<TResponse> {
  const isPlatform = path.startsWith("/platform/");
  const token = options.token !== undefined ? options.token : isPlatform ? getStoredPlatformToken() : getStoredAccessToken();
  const headers = new Headers(options.headers);
  headers.set("X-IORP-Language", typeof document !== "undefined" && document.documentElement.lang === "en" ? "en" : "ar");
  // A FormData body (file upload) sets its own multipart content type.
  const isForm = typeof FormData !== "undefined" && options.body instanceof FormData;

  if (options.body !== undefined && !isForm) {
    headers.set("Content-Type", "application/json");
  }

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(buildUrl(path), {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : isForm ? (options.body as FormData) : JSON.stringify(options.body),
    cache: "no-store",
    credentials: "include",
  });

  const data = await readResponse(response);

  if (!response.ok) {
    const canRefresh = response.status === 401 && Boolean(token) && !options.skipRefresh && !path.endsWith("/login") && !path.endsWith("/refresh") && !path.endsWith("/logout");
    if (canRefresh) {
      try {
        const refreshedToken = await refreshAccessToken(isPlatform);
        return apiClient<TResponse>(path, { ...options, token: refreshedToken, skipRefresh: true });
      } catch (error) {
        if (!isSessionRejected(error)) throw error;
        // Continue into the centralized cleanup and redirect below.
      }
    }
    const redirect = redirectForOrganizationStatus(path, response, data, Boolean(token));
    if (redirect) {
      return redirect;
    }
    const accountRedirect = redirectForAccountStatus(path, response, data, Boolean(token));
    if (accountRedirect) return accountRedirect;
    const sessionRedirect = redirectForInvalidSession(path, response, Boolean(token));
    if (sessionRedirect) return sessionRedirect;
    const detail =
      data && typeof data === "object" && "detail" in data ? extractDetailMessage(data.detail) : null;
    const message =
      data && typeof data === "object" && "message" in data ? String(data.message) : null;
    throw new ApiClientError(detail ?? message ?? "Request failed.", response.status, data);
  }

  // A previous expired-session redirect must not leak into a newly
  // authenticated session and suppress later session handling.
  sessionRedirectInProgress = false;
  announce(path, options);
  if (options.raw) return response as unknown as TResponse;
  return data as TResponse;
}
