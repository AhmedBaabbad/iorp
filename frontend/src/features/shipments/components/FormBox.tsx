"use client";
/** One independent box of a shipment page (SHIP-PR1b): a numbered heading, what it still needs, and its content. */
import { useId, type ReactNode } from "react";
import { useTranslations } from "next-intl";
import css from "./form-box.module.css";

export type BoxNeed = "save" | "ready" | null;

export function FormBox({ number, title, need = null, children }: { number?: number; title: string; need?: BoxNeed; children: ReactNode }) {
  const t = useTranslations("shipping");
  const id = useId();
  return <section className={css.box} aria-labelledby={id}>
    <header className={css.head}>
      {number !== undefined && <span className={css.number} aria-hidden="true">{number}</span>}
      <h2 id={id}>{title}</h2>
      {need && <span className={`${css.mark} ${need === "save" ? css.save : css.ready}`}>{t(need === "save" ? "boxNeeds.save" : "boxNeeds.ready")}</span>}
    </header>
    <div className={css.body}>{children}</div>
  </section>;
}

export { css as boxStyles };
