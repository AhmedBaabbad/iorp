"use client";
import { customerDisplayName } from "@/lib/customer-name";
import { localName } from "@/lib/local-name";
import { BackLink } from "@/components/ui/RecordLayout";

import Link from "next/link";
import { SamplePropertyValues } from "./SampleProperties";
import { useLocale, useTranslations } from "next-intl";
import type { CSSProperties, ReactNode } from "react";
import { useCallback, useEffect, useState } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { Tabs } from "@/components/ui/Tabs";
import { RecordHistory } from "@/components/RecordHistory";
import { getCustomer } from "@/features/customers";
import { SampleEvaluationsList } from "@/features/sample-evaluations";
import { useFormatter } from "@/hooks/useFormatter";
import { getApiErrorMessage } from "@/lib/api-error-handler";
import { ApiClientError } from "@/lib/api-client";
import { displayValue } from "@/lib/utils";
import { sharedStyles } from "@/styles/shared-styles";
import { getSampleById } from "../api/samples-api";
import type { SampleData } from "../types";
import { FinalOutcomeBadge, ItemOutcomeBadge, OutcomeSummary, useItemLabels } from "./SampleOutcome";
import { SampleStatusBadge } from "./SampleStatusBadge";

const styles: Record<string, CSSProperties> = {
  detailGrid: {
    display: "grid",
    gap: "1px",
    gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
    background: "var(--border)",
    borderRadius: "8px",
    overflow: "hidden",
  },
  detailItem: {
    background: "var(--surface)",
    padding: "18px",
  },
  detailLabel: {
    color: "var(--text-muted)",
    fontSize: "13px",
    fontWeight: 700,
    margin: "0 0 8px",
  },
  detailValue: {
    margin: 0,
    overflowWrap: "anywhere",
  },
  sections: {
    display: "grid",
    gap: "24px",
  },
};

type SampleDetailProps = {
  sampleId: string;
};

export function SampleDetail({ sampleId }: SampleDetailProps) {
  const messages = useTranslations("messages");
  const t = useTranslations("commercial.samples");
  const h = useTranslations("common.recordHistory");
  const locale = useLocale();
  const fmt = useFormatter();
  const [sample, setSample] = useState<SampleData | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isNotFound, setIsNotFound] = useState(false);
  const [customerName, setCustomerName] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  // An evaluation changes the items' outcomes and the final outcome: the sample is read again.
  const reload = useCallback(() => setVersion(n => n + 1), []);

  useEffect(() => {
    let isMounted = true;

    async function loadSample() {
      try {
        if (version === 0) setIsLoading(true);
        setError(null);
        setIsNotFound(false);
        const response = await getSampleById(sampleId);

        if (isMounted) {
          setSample(response);
        }

        try {
          const customer = await getCustomer(response.customer_id);
          if (isMounted) {
            setCustomerName(customerDisplayName(customer, locale));
          }
        } catch {
          // Non-critical: the customer UUID fallback is already shown.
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
  }, [sampleId, messages, locale, version]);

  return (
    <PageFrame
      title={sample?.sample_code ?? t("detailTitle")}
      subtitle={t("detailSubtitle")}
      action={
        <BackLink href="/samples">{t("backToList")}</BackLink>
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
            {t("returnToList")}
          </Link>
        </section>
      ) : null}

      {!isLoading && error ? (
        <div style={sharedStyles.error} role="alert">
          {error}
        </div>
      ) : null}

      {!isLoading && !error && !isNotFound && sample ? (
        <Tabs label={sample.sample_code} items={[{ id: "data", label: h("data"), content: <div style={styles.sections}>
          <section style={styles.detailGrid} aria-label={t("detailsAria")}>
            <DetailItem label={t("fields.sampleCode")} value={sample.sample_code} />
            <DetailItem
              label={t("fields.customer")}
              value={
                <Link href={`/customers/${sample.customer_id}`} style={{ color: "var(--accent-strong)" }}>
                  {customerName ?? sample.customer_id}
                </Link>
              }
            />
            <DetailItem
              label={t("fields.status")}
              value={<SampleStatusBadge status={sample.status} />}
            />
            <DetailItem
              label={t("fields.finalOutcome")}
              value={<><FinalOutcomeBadge outcome={sample.final_outcome} /><OutcomeSummary items={sample.items} /></>}
            />
            <DetailItem
              label={t("fields.sampleRequested")}
              value={sample.is_sample_requested ? t("labels.yes") : t("labels.no")}
            />
            <DetailItem label={t("fields.requestDate")} value={fmt.dateTime(sample.request_date)} />
            <DetailItem label={t("fields.created")} value={fmt.dateTime(sample.created_at)} />
            <DetailItem label={t("fields.updated")} value={fmt.dateTime(sample.updated_at)} />
            <DetailItem label={t("fields.notes")} value={sample.notes} />
          </section>

          <SampleItemsTable sample={sample} />

          <SampleEvaluationsList sampleId={sampleId} items={sample.items} cancelled={sample.status === "cancelled"} onChanged={reload} />
        </div> }, { id: "history", label: h("title"), lazy: true, content: <RecordHistory entityType="sample" entityId={sample.id} /> }]} />
      ) : null}
    </PageFrame>
  );
}

/** Each item with its specification, quantity and own outcome (SAMPLES-002). */
function SampleItemsTable({ sample }: { sample: SampleData }) {
  const t = useTranslations("commercial.samples");
  const locale = useLocale();
  const fmt = useFormatter();
  const labels = useItemLabels()(sample.items);
  const lines = new Map(sample.items.map(item => [item.id, item.line_no]));
  return <section aria-label={t("items.title")} style={{ display: "grid", gap: 12 }}>
    <h2 style={{ fontSize: "18px", margin: 0 }}>{t("items.title")}</h2>
    {sample.items.map(item => <article key={item.id} style={{ ...styles.detailItem, border: "1px solid var(--border)", borderRadius: 8, display: "grid", gap: 10,
      opacity: item.outcome === "cancelled" || item.outcome === "revised" ? 0.7 : 1 }}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", justifyContent: "space-between" }}>
        <strong>{t("items.lineWith", { line: item.line_no, label: labels.get(item.id) ?? "" })}</strong>
        <span style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <ItemOutcomeBadge outcome={item.outcome} />
          {item.evaluated_at ? <span style={sharedStyles.meta}>{t("items.evaluatedOn", { date: fmt.date(item.evaluated_at) })}</span> : null}
        </span>
      </div>
      <p style={styles.detailValue}>
        {item.product_definition ? localName(item.product_definition, locale) : item.product_type}
        {sample.is_sample_requested && item.quantity ? <> — {fmt.quantity(item.quantity, item.unit)}</> : null}
        {item.revises_item_id ? <> — {t("items.revisesLine", { line: lines.get(item.revises_item_id) ?? "—" })}</> : null}
      </p>
      <SamplePropertyValues values={item.property_values ?? item.requested_spec_json} definition={item.product_definition} />
    </article>)}
  </section>;
}

function DetailItem({
  label,
  value,
}: {
  label: string;
  value: string | number | null | ReactNode;
}) {
  return (
    <div style={styles.detailItem}>
      <p style={styles.detailLabel}>{label}</p>
      <p style={styles.detailValue}>
        {typeof value === "string" || typeof value === "number" || value === null
          ? displayValue(value)
          : value}
      </p>
    </div>
  );
}
