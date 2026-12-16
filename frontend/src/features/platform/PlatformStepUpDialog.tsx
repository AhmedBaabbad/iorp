"use client";
import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { apiClient, ApiClientError } from "@/lib/api-client";
import { apiErrorCode } from "@/lib/api-error-handler";
import { Dialog } from "@/components/ui/Dialog";
import { DialogFooter, Notice } from "@/components/ui/RecordLayout";
import styles from "./platform-step-up.module.css";
import type { Pending } from "./platform-step-up";

export function PlatformStepUpDialog() {
  const t = useTranslations("platform.security");
  const [pending, setPending] = useState<Pending | null>(null);
  const current = useRef<Pending | null>(null);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<"failed" | "invalidCodeFormat" | "locked" | "unavailable" | "sessionExpired" | null>(null);
  useEffect(() => {
    const receive = (event: Event) => {
      const next = (event as CustomEvent<Pending>).detail;
      if (current.current) { next.reject(new Error("Verification already pending")); return; }
      current.current = next; setPending(next); setError(null);
    };
    window.addEventListener("iorp-platform-step-up", receive);
    return () => { window.removeEventListener("iorp-platform-step-up", receive); current.current?.reject(new Error("Verification cancelled")); };
  }, []);
  const close = () => { setPending(null); current.current = null; setPassword(""); setCode(""); };
  if (!pending) return null;
  const cancel = () => { pending.reject(new Error(t("cancelled"))); close(); };
  return <Dialog title={t("verifyTitle")} size="sm" overlayClassName={styles.overlay} busy={busy} onClose={cancel}
    footer={<DialogFooter submitLabel={t("verify")} busy={busy} onCancel={cancel} />}
    onSubmit={async e => {
      e.preventDefault();
      if (busy) return;
      const normalized = code.trim().toLowerCase().replace(/[٠-٩۰-۹]/g, digit =>
        String(digit.charCodeAt(0) & 15));
      if (normalized && !/^(?:[0-9]{6}|[a-f0-9]{32})$/.test(normalized)) {
        setError("invalidCodeFormat");
        return;
      }
      setBusy(true); setError(null);
      try {
        const response = await apiClient<{ authorization: string }>("/platform/mfa/step-up", { method: "POST", token: pending.action.token, notify: false,
          body: { password, code: normalized, method: pending.action.method, path: pending.action.path, body: pending.action.body ?? null } });
        pending.resolve(response.authorization); close();
      } catch (caught) {
        const reason = apiErrorCode(caught);
        setError(reason === "VERIFICATION_LOCKED" ? "locked" : reason === "MFA_UNAVAILABLE" ? "unavailable"
          : caught instanceof ApiClientError && caught.status === 401 ? "sessionExpired" : "failed");
      } finally { setBusy(false); }
    }}>
      <div className={styles.fields}>
        <p>{t("verifyHint")}</p>
        <label>{t("password")}<input name="current-password" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required /></label>
        <label>{t("code")}<input name="verification-code" dir="ltr" autoComplete="one-time-code" autoCapitalize="none" spellCheck={false}
          value={code} onChange={e => setCode(e.target.value)} /></label>
        {error && <Notice tone="danger" role="alert">{t(error)}</Notice>}
      </div>
    </Dialog>;
}
