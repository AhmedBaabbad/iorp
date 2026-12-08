"use client";
import { RecordCombobox } from "@/components/ui/RecordCombobox";
import {useUnsavedFormChanges} from "@/hooks/useUnsavedChangesGuard";

import Link from "next/link";
import { useAuth } from '@/features/auth';
import { SAMPLE_STATUS_PERMISSION } from '../permissions';
import { useParams, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import type { CSSProperties } from "react";
import { useCallback, useEffect, useState } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { SuccessModal } from "@/components/ui/SuccessModal";
import { getEnumLabel } from "@/i18n/enum-helpers";
import { ApiClientError } from "@/lib/api-client";
import { getApiErrorMessage } from "@/lib/api-error-handler";
import { optionalText, toDatetimeLocalValue } from "@/lib/utils";
import { sampleError } from "./sample-errors";
import { SampleItemsEditor, itemInputs, savedItemDraft, type SampleItemDraft } from "./SampleItemsEditor";
import { sharedStyles } from "@/styles/shared-styles";
import { getSampleById, updateSample } from "../api/samples-api";
import type { SampleStatus, UpdateSampleRequest } from "../types";

type SampleEditValues = {
  status: SampleStatus;
  is_sample_requested: boolean;
  request_date: string;
  notes: string;
  items: SampleItemDraft[];
};

const sampleStatusEditOptions: SampleStatus[] = [
  "requested",
  "in_preparation",
  "delivered",
  "evaluated",
  "cancelled",
];

const styles: Record<string, CSSProperties> = {
  panel: {
    background: "var(--surface)",
    border: "1px solid var(--border-strong)",
    borderRadius: "8px",
    boxShadow: "0 16px 40px rgba(31, 41, 51, 0.06)",
  },
  form: {
    display: "grid",
    gap: "18px",
    padding: "24px",
  },
  formGrid: {
    display: "grid",
    gap: "18px",
    gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
  },
  actions: {
    display: "flex",
    flexWrap: "wrap",
    gap: "12px",
    alignItems: "center",
  },
  required: {
    color: "var(--danger)",
    marginLeft: "2px",
  },
  codeNote: {
    background: "var(--surface-muted)",
    border: "1px solid var(--border)",
    borderRadius: "6px",
    color: "var(--text-muted)",
    fontSize: "13px",
    padding: "10px 14px",
  },
  helper: {
    color: "var(--text-muted)",
    fontSize: "13px",
    margin: 0,
  },
};

const defaultValues: SampleEditValues = {
  status: "requested",
  is_sample_requested: false,
  request_date: toDatetimeLocalValue(new Date()),
  notes: "",
  items: [],
};


export function SampleEditForm() {
  const { hasPermission } = useAuth();
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const t = useTranslations("commercial.samples");
  const common = useTranslations("common");
  const messages = useTranslations("messages");
  const tEnums = useTranslations();
  const sampleId = params.id;
  const [values, setValues] = useState<SampleEditValues>(defaultValues);
  const [initialStatus, setInitialStatus] = useState<SampleStatus | null>(null);
  const [sampleCode, setSampleCode] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [specReady, setSpecReady] = useState(false);
  const changeItems = useCallback((update: (items: SampleItemDraft[]) => SampleItemDraft[]) =>
    setValues(current => ({ ...current, items: update(current.items) })), []);
  const [error, setError] = useState<string | null>(null);
  const [isNotFound, setIsNotFound] = useState(false);
  const [successRedirect, setSuccessRedirect] = useState<string | null>(null);
  const unsaved=useUnsavedFormChanges(values,!isLoading);


  useEffect(() => {
    let isMounted = true;

    async function loadSample() {
      try {
        setIsLoading(true);
        setError(null);
        setIsNotFound(false);
        const sample = await getSampleById(sampleId);

        if (isMounted) {
          setSampleCode(sample.sample_code);
          setInitialStatus(sample.status);
          setValues({
            status: sample.status,
            is_sample_requested: sample.is_sample_requested,
            request_date: toDatetimeLocalValue(new Date(sample.request_date)),
            notes: sample.notes ?? "",
            items: sample.items.map(savedItemDraft),
          });
        }
      } catch (caughtError) {
        if (!isMounted) {
          return;
        }
        if (caughtError instanceof ApiClientError && caughtError.status === 404) {
          setIsNotFound(true);
          return;
        }
        setError(getApiErrorMessage(caughtError, messages));
      } finally {
        if (isMounted) {
          setIsLoading(false);
        }
      }
    }

    void loadSample();
    return () => {
      isMounted = false;
    };
  }, [sampleId, messages]);

  function updateField<TField extends keyof SampleEditValues>(
    field: TField,
    value: SampleEditValues[TField],
  ) {
    setValues((current) => ({ ...current, [field]: value }));
  }

  async function handleSubmit(event: { preventDefault(): void }) {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);

    try {
      const payload: UpdateSampleRequest = {
        is_sample_requested: values.is_sample_requested,
        request_date: new Date(values.request_date).toISOString(),
        notes: optionalText(values.notes) ?? null,
        items: itemInputs(values.items, values.is_sample_requested),
      };

      if (values.status !== initialStatus) {
        payload.status = values.status;
      }

      await updateSample(sampleId, payload);
      unsaved.markSaved(); setSuccessRedirect(`/samples/${sampleId}`);
    } catch (caughtError) {
      setError(
        sampleError(caughtError, t, messages),
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <>
    {successRedirect ? (
      <SuccessModal
        message={t("updateSuccess")}
        okLabel={common("actions.ok")}
        onOk={() => router.replace(successRedirect)}
      />
    ) : null}
    <PageFrame
      title={t("editTitle")}
      subtitle={sampleCode ?? t("detailSubtitle")}
      action={
        <Link href={`/samples/${sampleId}`} style={sharedStyles.secondaryButton}>
          {t("backToDetail")}
        </Link>
      }
    >
      {isLoading ? (
        <div style={{ ...sharedStyles.state, background: "var(--surface)" }}>{messages("loading.default")}</div>
      ) : null}

      {!isLoading && isNotFound ? (
        <section style={{ ...sharedStyles.state, background: "var(--surface)" }}>
          <h2 style={{ margin: "0 0 8px", fontSize: "20px" }}>{t("notFound")}</h2>
          <p style={{ margin: "0 0 18px" }}>{t("notFoundDescription")}</p>
          <Link href="/samples" style={sharedStyles.button}>
            {t("backToList")}
          </Link>
        </section>
      ) : null}

      {!isLoading && !isNotFound ? (
        <section style={styles.panel}>
          <form onKeyDownCapture={unsaved.onKeyboardInteraction} onChangeCapture={unsaved.onInteraction} onClickCapture={unsaved.onInteraction} style={styles.form} onSubmit={handleSubmit}>{unsaved.confirmation}
            <p style={styles.codeNote}>
              {t("fields.sampleCode")}: <strong>{sampleCode}</strong>
            </p>

            <div style={styles.formGrid}>

              <label style={sharedStyles.field}>
                <span style={sharedStyles.label}>{t("fields.status")}</span>
                <RecordCombobox aria-label={t("fields.status")}
                  style={sharedStyles.input}
                  value={values.status}
                  onChange={selectedValue => updateField("status", selectedValue as SampleStatus)
                  }
                  disabled={isSubmitting}
                >
                  {sampleStatusEditOptions.filter(s => s === initialStatus || hasPermission(SAMPLE_STATUS_PERMISSION[s])).map((s) => (
                    <option
                      key={s}
                      value={s}
                      disabled={s === "evaluated" && values.status !== "evaluated"}
                    >
                      {getEnumLabel("sample", "status", s, tEnums)}
                    </option>
                  ))}
                </RecordCombobox>
              </label>

              <label style={{ ...sharedStyles.field, alignSelf: "end" }}>
                <span style={sharedStyles.label}>{t("fields.isSampleRequested")}</span>
                <label style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                  <input
                    type="checkbox"
                    checked={values.is_sample_requested}
                    onChange={(event) => updateField("is_sample_requested", event.target.checked)}
                    disabled={isSubmitting}
                  />
                  <span>{t("labels.sampleRequested")}</span>
                </label>
              </label>

              <label style={sharedStyles.field}>
                <span style={sharedStyles.label}>
                  {t("fields.requestDate")}
                  <span style={styles.required} aria-hidden="true"> *</span>
                </span>
                <input
                  style={sharedStyles.input}
                  type="datetime-local"
                  value={values.request_date}
                  onChange={(event) => updateField("request_date", event.target.value)}
                  disabled={isSubmitting}
                  required
                />
              </label>
            </div>
          <SampleItemsEditor drafts={values.items} onChange={changeItems} onReady={setSpecReady} requested={values.is_sample_requested}
            disabled={isSubmitting} canCancel={hasPermission(SAMPLE_STATUS_PERMISSION.cancelled)} />


            <label style={sharedStyles.field}>
              <span style={sharedStyles.label}>{t("fields.notes")}</span>
              <textarea
                style={{ ...sharedStyles.textarea, minHeight: "110px" }}
                value={values.notes}
                onChange={(event) => updateField("notes", event.target.value)}
                disabled={isSubmitting}
              />
            </label>

            {error ? (
              <div style={sharedStyles.error} role="alert">
                {error}
              </div>
            ) : null}

            <div style={styles.actions}>
              <button style={sharedStyles.button} type="submit" disabled={isSubmitting || !specReady}>
                {isSubmitting ? messages("loading.saving") : t("updateButton")}
              </button>
              <Link href={`/samples/${sampleId}`} style={sharedStyles.secondaryButton}>
                {common("actions.cancel")}
              </Link>
            </div>
          </form>
        </section>
      ) : null}
    </PageFrame>
    </>
  );
}
