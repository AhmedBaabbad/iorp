"use client";
import { RecordCombobox } from "@/components/ui/RecordCombobox";

import { useTranslations } from "next-intl";
import type { CSSProperties, FormEvent } from "react";
import { useState } from "react";

import { SuccessModal } from "@/components/ui/SuccessModal";
import { getEnumLabel } from "@/i18n/enum-helpers";
import { getApiErrorMessage } from "@/lib/api-error-handler";
import { optionalText, toDatetimeLocalValue } from "@/lib/utils";
import { sharedStyles } from "@/styles/shared-styles";
import type { SampleItem } from "@/features/samples/types";
import { useItemLabels } from "@/features/samples/components/SampleOutcome";
import { sampleError } from "@/features/samples/components/sample-errors";
import { createSampleEvaluations, updateSampleEvaluation } from "../api/sample-evaluations-api";
import type {
  CreateSampleEvaluationRequest,
  SampleEvaluationListItem,
  SampleEvaluationNextAction,
  SampleEvaluationResultStatus,
} from "../types";

type SampleEvaluationFormProps = {
  sampleId: string;
  onCreated: () => void | Promise<void>;
  /** Correcting an existing evaluation instead of adding one. */
  evaluation?: SampleEvaluationListItem;
  /** Adding: the sample's items; each item still in play can be given its result in this sitting. */
  items?: SampleItem[];
};

type ItemResult = { selected: boolean; result_status: SampleEvaluationResultStatus; next_action: SampleEvaluationNextAction; comments: string };

const RESULTS: SampleEvaluationResultStatus[] = ["accepted", "rejected", "needs_modification"];
const ACTIONS: SampleEvaluationNextAction[] = ["proceed_to_quote", "revise_sample", "close_request", "further_review"];

type SampleEvaluationFormValues = {
  evaluation_date: string;
  result_status: SampleEvaluationResultStatus;
  next_action: SampleEvaluationNextAction;
  comments: string;
};

const styles: Record<string, CSSProperties> = {
  form: {
    display: "grid",
    gap: "16px",
  },
  formGrid: {
    display: "grid",
    gap: "16px",
    gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
  },
  button: {
    ...sharedStyles.button,
    width: "fit-content",
  },
};

export function SampleEvaluationForm(props: SampleEvaluationFormProps) {
  return props.evaluation ? <EvaluationCorrection {...props} evaluation={props.evaluation} /> : <EvaluationSitting {...props} items={props.items ?? []} />;
}

/** A result for each item evaluated in one sitting (SAMPLES-002). */
function EvaluationSitting({ sampleId, onCreated, items }: SampleEvaluationFormProps & { items: SampleItem[] }) {
  const messages = useTranslations("messages");
  const tEnums = useTranslations();
  const t = useTranslations("commercial.samples.evaluations");
  const samples = useTranslations("commercial.samples");
  const common = useTranslations("common");
  const open = items.filter(item => item.outcome !== "cancelled" && item.outcome !== "revised");
  const labels = useItemLabels()(items);
  const [date, setDate] = useState(() => toDatetimeLocalValue(new Date()));
  const [results, setResults] = useState<Record<string, ItemResult>>(() => Object.fromEntries(open.map(item => [item.id,
    { selected: open.length === 1 || item.outcome === "pending", result_status: "accepted", next_action: "proceed_to_quote", comments: "" }])));
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [formSuccess, setFormSuccess] = useState(false);
  const change = (id: string, patch: Partial<ItemResult>) => setResults(current => ({ ...current, [id]: { ...current[id], ...patch } }));
  const chosen = open.filter(item => results[item.id]?.selected);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (!chosen.length) { setFormError(t("chooseItem")); return; }
    setIsSubmitting(true);
    try {
      await createSampleEvaluations(sampleId, { evaluation_date: new Date(date).toISOString(), items: chosen.map(item => ({
        sample_item_id: item.id, result_status: results[item.id].result_status, next_action: results[item.id].next_action,
        comments: optionalText(results[item.id].comments) ?? null })) });
      setFormSuccess(true);
    } catch (caughtError) {
      setFormError(sampleError(caughtError, samples, messages));
    } finally {
      setIsSubmitting(false);
    }
  }

  if (!open.length) return <div style={sharedStyles.state}>{t("nothingOpen")}</div>;
  return <>
    {formSuccess ? <SuccessModal message={t("createSuccess")} okLabel={common("actions.ok")} onOk={() => { setFormSuccess(false); void onCreated(); }} /> : null}
    <form style={styles.form} onSubmit={handleSubmit}>
      <label style={{ ...sharedStyles.field, maxWidth: 280 }}>
        <span style={sharedStyles.label}>{t("fields.evaluationDate")} <span aria-hidden="true" style={{ color: "var(--danger)" }}>*</span></span>
        <input style={sharedStyles.input} type="datetime-local" value={date} onChange={event => setDate(event.target.value)} disabled={isSubmitting} required />
      </label>
      {open.map(item => {
        const row = results[item.id];
        const name = t("itemLabel", { line: item.line_no, label: labels.get(item.id) ?? "" });
        return <fieldset key={item.id} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 12, display: "grid", gap: 12 }}>
          <legend><label style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <input type="checkbox" checked={row.selected} disabled={isSubmitting} onChange={event => change(item.id, { selected: event.target.checked })} />
            <strong>{name}</strong>
          </label></legend>
          {row.selected ? <>
            <div style={styles.formGrid}>
              <label style={sharedStyles.field}><span style={sharedStyles.label}>{t("fields.resultStatus")}</span>
                <RecordCombobox style={sharedStyles.input} aria-label={`${t("fields.resultStatus")} — ${name}`} value={row.result_status} disabled={isSubmitting} required
                  onChange={selectedValue => change(item.id, { result_status: selectedValue as SampleEvaluationResultStatus })}>
                  {RESULTS.map(value => <option key={value} value={value}>{getEnumLabel("sampleEvaluation", "resultStatus", value, tEnums)}</option>)}
                </RecordCombobox></label>
              <label style={sharedStyles.field}><span style={sharedStyles.label}>{t("fields.nextAction")}</span>
                <RecordCombobox style={sharedStyles.input} aria-label={`${t("fields.nextAction")} — ${name}`} value={row.next_action} disabled={isSubmitting} required
                  onChange={selectedValue => change(item.id, { next_action: selectedValue as SampleEvaluationNextAction })}>
                  {ACTIONS.map(value => <option key={value} value={value}>{getEnumLabel("sampleEvaluation", "nextAction", value, tEnums)}</option>)}
                </RecordCombobox></label>
            </div>
            <label style={sharedStyles.field}><span style={sharedStyles.label}>{t("fields.comments")}</span>
              <textarea style={sharedStyles.textarea} aria-label={`${t("fields.comments")} — ${name}`} value={row.comments} disabled={isSubmitting} required
                onChange={event => change(item.id, { comments: event.target.value })} /></label>
          </> : null}
        </fieldset>;
      })}
      {formError ? <div style={sharedStyles.error} role="alert">{formError}</div> : null}
      <button style={styles.button} type="submit" disabled={isSubmitting}>{isSubmitting ? t("saving") : t("addButton")}</button>
    </form>
  </>;
}

/** Correcting one recorded evaluation. */
function EvaluationCorrection({
  onCreated,
  evaluation,
}: SampleEvaluationFormProps & { evaluation: SampleEvaluationListItem }) {
  const messages = useTranslations("messages");
  const tEnums = useTranslations();
  const t = useTranslations("commercial.samples.evaluations");
  const [values, setValues] = useState<SampleEvaluationFormValues>(() => ({
    evaluation_date: toDatetimeLocalValue(new Date(evaluation.evaluation_date)), result_status: evaluation.result_status,
    next_action: evaluation.next_action, comments: evaluation.comments ?? "",
  }));
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  function updateField<TField extends keyof SampleEvaluationFormValues>(
    field: TField,
    value: SampleEvaluationFormValues[TField],
  ) {
    setValues((current) => ({
      ...current,
      [field]: value,
    }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    setIsSubmitting(true);

    try {
      await updateSampleEvaluation(evaluation.id, toCreateRequest(values));
      await onCreated();
    } catch (caughtError) {
      setFormError(getApiErrorMessage(caughtError, messages));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <>
    <form style={styles.form} onSubmit={handleSubmit}>
      <div style={styles.formGrid}>
        <label style={sharedStyles.field}>
          <span style={sharedStyles.label}>
            {t("fields.evaluationDate")} <span aria-hidden="true" style={{ color: "var(--danger)" }}>*</span>
          </span>
          <input
            style={sharedStyles.input}
            type="datetime-local"
            value={values.evaluation_date}
            onChange={(event) => updateField("evaluation_date", event.target.value)}
            disabled={isSubmitting}
            required
          />
        </label>

        <label style={sharedStyles.field}>
          <span style={sharedStyles.label}>{t("fields.resultStatus")}</span>
          <RecordCombobox aria-label={t("fields.resultStatus")}
            style={sharedStyles.input}
            value={values.result_status}
            onChange={selectedValue => updateField(
                "result_status",
                selectedValue as SampleEvaluationResultStatus,
              )
            }
            disabled={isSubmitting}
            required
          >
            <option value="accepted">
              {getEnumLabel("sampleEvaluation", "resultStatus", "accepted", tEnums)}
            </option>
            <option value="rejected">
              {getEnumLabel("sampleEvaluation", "resultStatus", "rejected", tEnums)}
            </option>
            <option value="needs_modification">
              {getEnumLabel("sampleEvaluation", "resultStatus", "needs_modification", tEnums)}
            </option>
          </RecordCombobox>
        </label>

        <label style={sharedStyles.field}>
          <span style={sharedStyles.label}>{t("fields.nextAction")}</span>
          <RecordCombobox aria-label={t("fields.nextAction")}
            style={sharedStyles.input}
            value={values.next_action}
            onChange={selectedValue => updateField("next_action", selectedValue as SampleEvaluationNextAction)
            }
            disabled={isSubmitting}
            required
          >
            <option value="proceed_to_quote">
              {getEnumLabel("sampleEvaluation", "nextAction", "proceed_to_quote", tEnums)}
            </option>
            <option value="revise_sample">
              {getEnumLabel("sampleEvaluation", "nextAction", "revise_sample", tEnums)}
            </option>
            <option value="close_request">
              {getEnumLabel("sampleEvaluation", "nextAction", "close_request", tEnums)}
            </option>
            <option value="further_review">
              {getEnumLabel("sampleEvaluation", "nextAction", "further_review", tEnums)}
            </option>
          </RecordCombobox>
        </label>
      </div>

      <label style={sharedStyles.field}>
        <span style={sharedStyles.label}>{t("fields.comments")}</span>
        <textarea
          style={sharedStyles.textarea}
          value={values.comments}
          onChange={(event) => updateField("comments", event.target.value)}
          disabled={isSubmitting}
          required
        />
      </label>

      {formError ? (
        <div style={sharedStyles.error} role="alert">
          {formError}
        </div>
      ) : null}

      <button style={styles.button} type="submit" disabled={isSubmitting}>
        {isSubmitting ? t("saving") : t("saveChanges")}
      </button>
    </form>
    </>
  );
}

function toCreateRequest(
  values: SampleEvaluationFormValues,
): CreateSampleEvaluationRequest {
  return {
    evaluation_date: new Date(values.evaluation_date).toISOString(),
    result_status: values.result_status,
    next_action: values.next_action,
    comments: optionalText(values.comments),
  };
}
