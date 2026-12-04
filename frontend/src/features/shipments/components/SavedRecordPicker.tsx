"use client";
/** SHIP-PR1: a customer's saved contact or delivery site for one shipment. Choosing one fills the shipment's fields, which
 * stay editable: an edit is this shipment's own and never changes the saved record. "+ new" saves a record under the
 * customer and chooses it, without leaving the form. */
import { useState } from "react";
import { useTranslations } from "next-intl";
import { RecordDialog } from "@/components/ui/RecordDialog";
import { apiClient } from "@/lib/api-client";
import { apiErrorCode, getApiErrorMessage } from "@/lib/api-error-handler";
import { DirectorySelect, type Option } from "@/features/reference-directory/RecordSelect";
import { ContactFields, SiteFields, type RecordDraft } from "@/features/reference-directory/CustomerRecordFields";
import s from "@/features/production-demands/demands.module.css";

export type SavedKind = "contacts" | "sites";

export function SavedRecordPicker({ kind, customerId, value, row, modified, prefill, onSelect, onUnlink, onRestore }: {
  kind: SavedKind; customerId: string; value: string | null; row?: Option; modified: boolean;
  /** What is typed on the shipment, offered as the new record's starting values. */
  prefill: RecordDraft;
  onSelect: (id: string | null, row?: Option) => void; onUnlink: () => void; onRestore: () => void;
}) {
  const d = useTranslations("directory"), messages = useTranslations("messages");
  const [draft, setDraft] = useState<RecordDraft | null>(null);
  const [error, setError] = useState("");
  const path = `/shipping/directory/customers/${customerId}/${kind}`;
  const label = d(kind === "contacts" ? "savedContact" : "savedSite");

  async function save() {
    if (!draft) return false;
    setError("");
    const body = Object.fromEntries(Object.entries(draft).map(([key, item]) => [key, item === "" ? null : item]));
    try {
      const saved = await apiClient<Option>(path, { method: "POST", body });
      onSelect(saved.id, saved);
      return true;
    } catch (caught) {
      const code = apiErrorCode(caught);
      setError(code && d.has(`errors.${code}`) ? d(`errors.${code}`) : getApiErrorMessage(caught, messages));
      return false;
    }
  }

  const invalid = !String(draft?.name ?? "").trim() || (kind === "sites" && (!String(draft?.address ?? "").trim()
    || (String(draft?.city ?? "").endsWith("_other") && !String(draft?.city_other ?? "").trim())));
  return <div style={{ gridColumn: "1 / -1", display: "grid", gap: 6 }}>
    <div className={s.actions} style={{ alignItems: "flex-end" }}>
      <div style={{ flex: "1 1 260px" }}><DirectorySelect path={path} value={value} label={label} onChange={(id, picked) => onSelect(id || null, picked)} /></div>
      <button type="button" className={s.button} onClick={() => { setError(""); setDraft({ ...prefill }); }}>
        {d(kind === "contacts" ? "newContact" : "newSite")}</button>
      {value && <button type="button" className={s.button} onClick={onUnlink} aria-label={`${d("unlink")} — ${label}`}>{d("unlink")}</button>}
    </div>
    {value && modified && <p role="status" className={s.muted} style={{ margin: 0 }}>{d("modifiedFromSaved")}{" "}
      <button type="button" className={s.button} onClick={onRestore}>{d("restoreSaved")}</button></p>}
    {value && row?.notes && <p className={s.muted} style={{ margin: 0 }}>{d("savedNotes", { notes: row.notes })}</p>}
    {draft && <RecordDialog title={d(kind === "contacts" ? "newContactTitle" : "newSiteTitle")} saveLabel={d("saveSelect")}
      onClose={() => setDraft(null)} onSave={save} disabled={invalid} error={error}>
      <p className={s.muted} style={{ marginTop: 0 }}>{d("quickSavedHint")}</p>
      {kind === "contacts" ? <ContactFields value={draft} onChange={patch => setDraft(old => ({ ...old, ...patch }))} />
        : <SiteFields value={draft} onChange={patch => setDraft(old => ({ ...old, ...patch }))} />}
    </RecordDialog>}
  </div>;
}
