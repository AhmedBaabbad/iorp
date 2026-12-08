"use client";
/** UI-UNIFIED: the shared building blocks of every record page and list, so all modules look and behave the same:
 *  - RecordHeader: the record's badges, then ONE primary action, secondary actions, a print menu and danger actions last;
 *  - SummaryCards: the key figures of the record;
 *  - StatusBadge / Notice: one colour per meaning (Tone) everywhere;
 *  - ListPanel: filters, the table and a clear empty state;
 *  - DialogFooter: cancel, then the confirm button (red when it is destructive);
 *  - Details / Timeline: read-only fields and a history list. */
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslations } from "next-intl";
import css from "./record-layout.module.css";

export type Tone = "neutral" | "info" | "progress" | "success" | "warning" | "danger" | "muted";
const TONE: Record<Tone, string> = { neutral: css.neutral, info: css.info, progress: css.progress, success: css.success,
  warning: css.warning, danger: css.dangerTone, muted: css.muted };

export type RecordAction = { key: string; label: string; onClick?: () => void; href?: string; disabled?: boolean };

export const buttonStyles = css;
export const buttonClass = (kind: "primary" | "secondary" | "danger" | "dangerSolid" = "secondary") =>
  `${css.button} ${kind === "secondary" ? "" : css[kind]}`;

export function ActionButton({ action, kind = "secondary" }: { action: RecordAction; kind?: "primary" | "secondary" | "danger" }) {
  const className = buttonClass(kind);
  if (action.href && !action.disabled) return <Link href={action.href} className={className}>{action.label}</Link>;
  return <button type="button" className={className} disabled={action.disabled} onClick={action.onClick}>{action.label}</button>;
}

/** A button that opens a short list of choices (e.g. print in Arabic or in English); closes on choice, outside click or Escape. */
export function MenuButton({ label, items, disabled }: { label: string; items: RecordAction[]; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", outside); document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);
  return <div ref={root} className={css.menu}>
    <button type="button" className={css.button} aria-haspopup="menu" aria-expanded={open} disabled={disabled} onClick={() => setOpen(value => !value)}>
      {label} <span aria-hidden="true">▾</span></button>
    {open && <ul role="menu" className={css.menuList}>{items.map(item => <li key={item.key} role="none">
      <button type="button" role="menuitem" className={css.button} disabled={item.disabled}
        onClick={() => { setOpen(false); item.onClick?.(); }}>{item.label}</button></li>)}</ul>}
  </div>;
}

export function RecordHeader({ badges, primary, secondary = [], print = [], danger = [], label }: {
  badges?: ReactNode; primary?: RecordAction | null; secondary?: RecordAction[]; print?: RecordAction[]; danger?: RecordAction[]; label?: string;
}) {
  const t = useTranslations("common");
  const hasActions = Boolean(primary) || secondary.length > 0 || print.length > 0 || danger.length > 0;
  return <section className={css.header} aria-label={label}>
    {badges && <div className={css.badges}>{badges}</div>}
    {hasActions && <div className={css.bar}>
      {primary && <ActionButton action={primary} kind="primary" />}
      {secondary.map(action => <ActionButton key={action.key} action={action} />)}
      {print.length > 0 && <MenuButton label={t("actions.print")} items={print} />}
      {danger.length > 0 && <><span className={css.spacer} /><span className={css.separator} aria-hidden="true" />
        {danger.map(action => <ActionButton key={action.key} action={action} kind="danger" />)}</>}
    </div>}
  </section>;
}

export function StatusBadge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`${css.badge} ${TONE[tone]}`}>{children}</span>;
}

export function Notice({ tone = "neutral", role = "status", children }: { tone?: "neutral" | "danger" | "warning" | "success"; role?: "status" | "alert"; children: ReactNode }) {
  const extra = tone === "danger" ? css.noticeDanger : tone === "warning" ? css.noticeWarning : tone === "success" ? css.noticeSuccess : "";
  return <p role={role} className={`${css.notice} ${extra}`}>{children}</p>;
}

export function SummaryCards({ items }: { items: { key: string; label: string; value: ReactNode; hint?: ReactNode; danger?: boolean }[] }) {
  return <dl className={css.cards}>{items.map(item => <div key={item.key} className={`${css.card} ${item.danger ? css.cardDanger : ""}`}>
    <dt><span>{item.label}</span></dt><dd className={css.cardValue}><strong>{item.value}</strong>{item.hint && <small>{item.hint}</small>}</dd>
  </div>)}</dl>;
}

export function ListPanel({ label, filters, empty, emptyHint, isEmpty, footer, children }: {
  label?: string; filters?: ReactNode; empty?: string; emptyHint?: string; isEmpty?: boolean; footer?: ReactNode; children?: ReactNode;
}) {
  return <section className={css.list} aria-label={label}>
    {filters && <div className={css.filters}>{filters}</div>}
    {isEmpty ? <div className={css.empty}><strong>{empty}</strong>{emptyHint && <span>{emptyHint}</span>}</div>
      : <div className={css.listBody}>{children}</div>}
    {footer && <div className={css.listFooter}>{footer}</div>}
  </section>;
}

/** The standard footer of a form dialog: cancel, then confirm. `danger` makes the confirm button red. */
export function DialogFooter({ submitLabel, onCancel, busy = false, disabled = false, danger = false, onSubmit }: {
  submitLabel: string; onCancel: () => void; busy?: boolean; disabled?: boolean; danger?: boolean; onSubmit?: () => void;
}) {
  const t = useTranslations("common");
  return <div className={css.footer}>
    <button type="button" className={css.button} disabled={busy} onClick={onCancel}>{t("actions.cancel")}</button>
    <button type={onSubmit ? "button" : "submit"} className={buttonClass(danger ? "dangerSolid" : "primary")} disabled={busy || disabled}
      onClick={onSubmit}>{submitLabel}</button>
  </div>;
}

export function Details({ children }: { children: ReactNode }) {
  return <dl className={css.details}>{children}</dl>;
}

export function Detail({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt>{label}</dt><dd>{children}</dd></div>;
}

export function Timeline({ items }: { items: { key: string; title: ReactNode; meta?: ReactNode; text?: ReactNode }[] }) {
  return <ol className={css.timeline}>{items.map(item => <li key={item.key}><strong>{item.title}</strong>
    {item.meta && <small>{item.meta}</small>}{item.text && <span>{item.text}</span>}</li>)}</ol>;
}
