"use client";
import {normalizeSpecDraft} from "@/lib/spec-rows";
import {RecordCombobox} from "@/components/ui/RecordCombobox";
import {useUnsavedFormChanges} from "@/hooks/useUnsavedChangesGuard";

import { quoteValidUntil, useQuoteValidity, quoteValidityError } from "../quote-validity";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import type { CSSProperties } from "react";
import { useEffect, useMemo, useState } from "react";

import { useRevealNewRow } from "@/hooks/useRevealNewRow";
import { PageFrame } from "@/components/layout/page-frame";
import { SuccessModal } from "@/components/ui/SuccessModal";
import { CustomerPicker } from "@/features/customers";
import { useFormatter } from "@/hooks/useFormatter";
import { getApiErrorMessage } from "@/lib/api-error-handler";
import { optionalText, toDatetimeLocalValue } from "@/lib/utils";
import { sharedStyles } from "@/styles/shared-styles";
import { createQuote, listSamplesForQuoteCustomer } from "../api/quotes-api";
import type { CreateQuoteRequest, QuoteItem, QuoteSampleOption } from "../types";
import { CustomerNameLanguageHint } from "./CustomerNameLanguageHint";
import { QuoteItemsTable } from "./QuoteItemsTable";
import { LineDescriptionFields, QuoteHeadingFields, UnitSelect } from "./QuoteLineFields";
import { SpecEditor } from "@/components/forms/SpecEditor";
import { ProductSelect, useBusinessSettings, useProductName, useProducts } from "@/features/masterdata";
import { QuoteTotals } from "./QuoteTotals";
import { DiscountAllField, LineDiscountField } from "./QuoteLineFields";
import { lineAmounts, quoteAmounts } from "../discount";

type QuoteFormValues = {
  customer_id: string;
  sample_id: string;
  issue_date: string;
  valid_until: string;
  currency: string;
  include_tax: boolean;
  attention: string;
  subject: string;
  notes: string;
  items: QuoteItemFormValues[];
};

type QuoteItemFormValues = {
  product_type: string;
  quantity: string;
  unit: string;
  unit_price: string;
  discount_percent: string;
  requested_spec_json: string;
  description_ar: string;
  description_en: string;
};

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
    gridTemplateColumns: "repeat(auto-fit, minmax(min(220px, 100%), 1fr))",
  },
  itemPanel: {
    border: "1px solid var(--border)",
    borderRadius: "8px",
    display: "grid",
    gap: "16px",
    padding: "18px",
  },
  itemHeader: {
    alignItems: "center",
    display: "flex",
    flexWrap: "wrap",
    gap: "12px",
    justifyContent: "space-between",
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
  requiredNote: {
    color: "var(--text-muted)",
    fontSize: "13px",
    marginLeft: "auto",
  },
  helper: {
    color: "var(--text-muted)",
    fontSize: "13px",
    margin: 0,
  },
};

class FormValidationError extends Error {}

const CURRENCY_OPTIONS = [
  "SAR",
  "USD",
] as const;

export function QuoteForm() {
  const router = useRouter();
  const messages = useTranslations("messages");
  const common = useTranslations("common");
  const t = useTranslations("commercial.quotes");
  const tCurrency = useTranslations("commercial.currency");
  const fmt = useFormatter();
  // MD-001: the organization's VAT rate and default currency, and its products with their specification templates.
  const { vatRate, currency: defaultCurrency, loaded: settingsLoaded } = useBusinessSettings();
  const products = useProducts();
  const productName = useProductName();
  const { days: validityDays, loaded: validityLoaded, error: validityLoadError, documentLanguage } = useQuoteValidity();
  const [validityManual, setValidityManual] = useState(false);
  const [values, setValues] = useState<QuoteFormValues>(createDefaultValues);
  const revealLine = useRevealNewRow(values.items.length, "quote-lines");
  useEffect(() => {
    if (settingsLoaded) setValues((current) => ({ ...current, currency: defaultCurrency }));
  }, [settingsLoaded, defaultCurrency]);
  useEffect(() => {
    if (!validityManual) setValues(current => ({ ...current, valid_until: quoteValidUntil(current.issue_date, validityDays) }));
  }, [validityDays, validityManual]);
  const [samples, setSamples] = useState<QuoteSampleOption[]>([]);
  const [isLoadingSamples, setIsLoadingSamples] = useState(false);
  const [lookupError, setLookupError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successRedirect, setSuccessRedirect] = useState<string | null>(null);
  const unsaved=useUnsavedFormChanges(values,true);


  // ARCH-PAGE-001: the customer is chosen with CustomerPicker (a search), never by loading every customer.

  useEffect(() => {
    let isMounted = true;

  async function loadCustomerSamples() {
      const selectedCustomerId = values.customer_id;
      setValues((current) => ({ ...current, sample_id: "" }));

      if (!selectedCustomerId) {
        setSamples([]);
        setIsLoadingSamples(false);
        return;
      }

      try {
        setIsLoadingSamples(true);
        setLookupError(null);
        const samplesResponse = await listSamplesForQuoteCustomer(selectedCustomerId);
        if (isMounted) {
          setSamples(samplesResponse);
        }
      } catch (caughtError) {
        if (isMounted) {
          setSamples([]);
          setLookupError(getApiErrorMessage(caughtError, messages));
        }
      } finally {
        if (isMounted) {
          setIsLoadingSamples(false);
        }
      }
    }

    void loadCustomerSamples();

    return () => {
      isMounted = false;
    };
  }, [values.customer_id]);

  const previewItems = useMemo(() => {
    return values.items.map((item, index) => toPreviewItem(item, index));
  }, [values.items]);

  // Preview of the server's arithmetic: each line's discount first, then VAT on what remains.
  const { amounts, subtotal, discount: discountAmount, tax: taxAmount, total: totalAmount } = quoteAmounts(values.items, vatRate, values.include_tax);

  function updateField<TField extends keyof QuoteFormValues>(
    field: TField,
    value: QuoteFormValues[TField],
  ) {
    if (field === "valid_until") setValidityManual(true);
    setValues((current) => ({
      ...current,
      [field]: value,
      ...(field === "issue_date" && !validityManual ? { valid_until: quoteValidUntil(String(value), validityDays) } : {}),
    }));
  }

  function updateItemField<TField extends keyof QuoteItemFormValues>(
    index: number,
    field: TField,
    value: QuoteItemFormValues[TField],
  ) {
    setValues((current) => ({
      ...current,
      items: current.items.map((item, itemIndex) =>
        itemIndex === index ? { ...item, [field]: value } : item,
      ),
    }));
  }

  function addItem() {
    setValues((current) => ({
      ...current,
      items: [...current.items, createDefaultItem()],
    }));
  }

  /** The sample's accepted items, as quotation lines (an item not accepted is not offered). */
  function sampleItems(sample: QuoteSampleOption): QuoteItemFormValues[] {
    return sample.items.filter(item => item.outcome === "accepted").map(item => {
      const product = products?.find(product => product.key === item.product_type);
      return { ...createDefaultItem(), product_type: item.product_type,
        requested_spec_json: item.requested_spec_json ? JSON.stringify(item.requested_spec_json) : "",
        unit: product?.default_unit ?? "" };
    });
  }

  function selectSample(id: string) {
    const sample = samples.find(sample => sample.id === id);
    const accepted = sample ? sampleItems(sample) : [];
    setValues(current => ({ ...current, sample_id: id,
      items: accepted.length && !current.items.some(itemHasInput) ? accepted : current.items }));
  }

  const selectedSample = samples.find(sample => sample.id === values.sample_id);

  function removeItem(index: number) {
    setValues((current) => ({
      ...current,
      items: current.items.length === 1
        ? current.items
        : current.items.filter((_, itemIndex) => itemIndex !== index),
    }));
  }

  async function handleSubmit(event: { preventDefault(): void }) {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);

    try {
      const request=toCreateRequest(values,messages,taxAmount,vatRate);
      request.items=request.items.map(item=>({...item,requested_spec_json:normalizeSpecDraft(item.requested_spec_json,products?.find(p=>p.key===item.product_type)?.properties)}));
      const createdQuote = await createQuote(request);
      unsaved.markSaved(); setSuccessRedirect(`/quotes/${createdQuote.id}`);
    } catch (caughtError) {
      setError(
        caughtError instanceof FormValidationError
          ? caughtError.message
          : quoteValidityError(caughtError) !== null
            ? t("errors.validityExceeded", { days: quoteValidityError(caughtError) ?? validityDays })
            : getApiErrorMessage(caughtError, messages),
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <>
    {successRedirect ? (
      <SuccessModal
        message={t("createSuccess")}
        okLabel={common("actions.ok")}
        onOk={() => router.replace(successRedirect)}
      />
    ) : null}
    <PageFrame
      title={t("createTitle")}
      subtitle={t("createSubtitle")}
      action={
        <Link href="/quotes" style={sharedStyles.secondaryButton}>
          {t("backToList")}
        </Link>
      }
    >
      <section style={styles.panel}>
        <form onKeyDownCapture={unsaved.onKeyboardInteraction} onChangeCapture={unsaved.onInteraction} onClickCapture={unsaved.onInteraction} style={styles.form} onSubmit={handleSubmit}>{unsaved.confirmation}
          <div style={styles.formGrid}>
            <label style={sharedStyles.field}>
              <span style={sharedStyles.label}>
                {t("fields.customer")}
                <span style={styles.required} aria-hidden="true"> *</span>
              </span>
              <CustomerPicker value={values.customer_id} disabled={isSubmitting || !validityLoaded}
                onChange={(id) => updateField("customer_id", id)} />
              {lookupError ? <p style={styles.helper}>{lookupError}</p> : null}
            </label>

            <div style={sharedStyles.field}>
              <span style={sharedStyles.label}>{t("fields.sample")}</span>
              <RecordCombobox
                style={sharedStyles.input}
                value={values.sample_id}
                aria-label={t("fields.sample")}
                onChange={(event) => selectSample(event)}
                disabled={isSubmitting || !values.customer_id || isLoadingSamples}
              >
                <option value="">
                  {!values.customer_id
                    ? t("fields.selectCustomerFirst")
                    : t("fields.noSample")}
                </option>
                {samples.map((sample) => (
                  <option key={sample.id} value={sample.id}>
                    {sample.sample_code} — {[...new Set(sample.items.map(item => item.product_type))].map(productName).join(" / ")}
                  </option>
                ))}
              </RecordCombobox>
              {isLoadingSamples ? (
                <p style={styles.helper}>{messages("loading.fetching")}</p>
              ) : null}
              {selectedSample && !selectedSample.items.some(item => item.outcome === "accepted") ? (
                <p style={styles.helper}>{t("items.noAcceptedSampleItems")}</p>) : null}
              {selectedSample && values.items.some(itemHasInput) && sampleItems(selectedSample).length ? <button type="button" style={sharedStyles.secondaryButton}
                disabled={isSubmitting} onClick={() => updateField("items", [...values.items, ...sampleItems(selectedSample)])}>
                {t("items.addFromSample")}
              </button> : null}
            </div>

            <label style={sharedStyles.field}>
              <span style={sharedStyles.label}>
                {t("fields.quoteDate")}
                <span style={styles.required} aria-hidden="true"> *</span>
              </span>
              <input
                style={sharedStyles.input}
                type="datetime-local"
                value={values.issue_date}
                onChange={(event) => updateField("issue_date", event.target.value)}
                disabled={isSubmitting || !validityLoaded}
                required
              />
            </label>

            <label style={sharedStyles.field}>
              <span style={sharedStyles.label}>
                {t("fields.validUntil")}
                <span style={styles.required} aria-hidden="true"> *</span>
              </span>
              <input
                style={sharedStyles.input}
                type="datetime-local"
                value={values.valid_until}
                onChange={(event) => updateField("valid_until", event.target.value)}
                disabled={isSubmitting || !validityLoaded}
                required
              />
            </label>

            <label style={sharedStyles.field}>
              <span style={sharedStyles.label}>
                {t("fields.currency")}
                <span style={styles.required} aria-hidden="true"> *</span>
              </span>
              <RecordCombobox aria-label={t("fields.currency")}
                style={sharedStyles.input}
                value={values.currency}
                onChange={selectedValue => updateField("currency", selectedValue)}
                disabled={isSubmitting || !validityLoaded}
                required
              >
                {CURRENCY_OPTIONS.map((currency) => (
                  <option key={currency} value={currency}>
                    {tCurrency(currency)}
                  </option>
                ))}
              </RecordCombobox>
            </label>

            <DiscountAllField disabled={isSubmitting || !validityLoaded}
              onApply={(percent) => updateField("items", values.items.map((item) => ({ ...item, discount_percent: percent })))} />

            <div style={sharedStyles.field}>
              <span style={sharedStyles.label}>{t("fields.tax")}</span>
              <label style={{ display: "flex", gap: "8px", alignItems: "center", ...sharedStyles.input }}>
                <input
                  type="checkbox"
                  checked={values.include_tax}
                  onChange={(event) => updateField("include_tax", event.target.checked)}
                  disabled={isSubmitting || !validityLoaded}
                />
                <span>{t("taxCheckboxLabel", { rate: String(vatRate) })}</span>
              </label>
              {values.include_tax ? (
                <p style={styles.helper}>{t("taxNote", { rate: String(vatRate) })} — {fmt.decimal(taxAmount)}</p>
              ) : null}
            </div>
          </div>

          <CustomerNameLanguageHint customerId={values.customer_id} language={documentLanguage} />
          <QuoteHeadingFields attention={values.attention} subject={values.subject} disabled={isSubmitting || !validityLoaded}
            onChange={(field, value) => updateField(field, value)} />

          <label style={sharedStyles.field}>
            <span style={sharedStyles.label}>{t("fields.notes")}</span>
            <textarea
              style={{ ...sharedStyles.textarea, minHeight: "100px" }}
              value={values.notes}
              onChange={(event) => updateField("notes", event.target.value)}
              disabled={isSubmitting || !validityLoaded}
            />
          </label>

          <div style={{ display: "grid", gap: "16px" }}>
            <div style={styles.itemHeader}>
              <h2 style={{ fontSize: "20px", margin: 0 }}>{t("items.sectionTitle")}</h2>
            </div>

            {values.items.map((item, index) => (
              <section key={index} data-row="quote-lines" style={styles.itemPanel} aria-label={t("items.lineTitle", { number: index + 1 })}>
                <div style={styles.itemHeader}>
                  <h3 style={{ fontSize: "16px", margin: 0 }}>{t("items.lineTitle", { number: index + 1 })}</h3>
                  <button
                    style={sharedStyles.secondaryButton}
                    type="button"
                    onClick={() => removeItem(index)}
                    disabled={isSubmitting || values.items.length === 1}
                  >
                    {t("items.removeButton")}
                  </button>
                </div>

                <div style={styles.formGrid}>
                  <label style={sharedStyles.field}>
                    <span style={sharedStyles.label}>
                      {t("items.fields.productType")}
                      <span style={styles.required} aria-hidden="true"> *</span>
                    </span>
                    <ProductSelect style={sharedStyles.input} value={item.product_type} disabled={isSubmitting || !validityLoaded}
                      ariaLabel={t("items.fields.productType")}
                      onChange={(key, product) => {
                        updateItemField(index, "product_type", key);
                        if (product?.default_unit && !item.unit) updateItemField(index, "unit", product.default_unit);
                      }} />
                  </label>

                  <label style={sharedStyles.field}>
                    <span style={sharedStyles.label}>
                      {t("items.fields.quantity")}
                      <span style={styles.required} aria-hidden="true"> *</span>
                    </span>
                    <input
                      style={sharedStyles.input}
                      type="number"
                      step="0.01"
                      min="0.01"
                      value={item.quantity}
                      onChange={(event) => updateItemField(index, "quantity", event.target.value)}
                      disabled={isSubmitting || !validityLoaded}
                      required
                    />
                  </label>

                  <label style={sharedStyles.field}>
                    <span style={sharedStyles.label}>
                      {t("items.fields.unit")}
                      <span style={styles.required} aria-hidden="true"> *</span>
                    </span>
                    <UnitSelect value={item.unit} disabled={isSubmitting || !validityLoaded}
                      onChange={(value) => updateItemField(index, "unit", value)} />
                  </label>

                  <label style={sharedStyles.field}>
                    <span style={sharedStyles.label}>
                      {t("items.fields.unitPrice")}
                      <span style={styles.required} aria-hidden="true"> *</span>
                    </span>
                    <input
                      style={sharedStyles.input}
                      type="number"
                      step="0.01"
                      min="0"
                      value={item.unit_price}
                      onChange={(event) =>
                        updateItemField(index, "unit_price", event.target.value)
                      }
                      disabled={isSubmitting || !validityLoaded}
                      required
                    />
                  </label>

                  <LineDiscountField value={item.discount_percent} amount={amounts[index].discount} disabled={isSubmitting || !validityLoaded}
                    onChange={(value) => updateItemField(index, "discount_percent", value)} />

                  <label style={sharedStyles.field}>
                    <span style={sharedStyles.label}>{t("items.fields.lineTotal")}</span>
                    <input
                      style={sharedStyles.input}
                      value={fmt.decimal(amounts[index].net)}
                      disabled
                      readOnly
                    />
                  </label>
                </div>

                <SpecEditor value={item.requested_spec_json} disabled={isSubmitting || !validityLoaded}
                  template={products?.find((p) => p.key === item.product_type)?.properties}
                  onChange={(json) => updateItemField(index, "requested_spec_json", json)} />

                <LineDescriptionFields arabic={item.description_ar} english={item.description_en} disabled={isSubmitting || !validityLoaded}
                  onChange={(field, value) => updateItemField(index, field, value)} />
              </section>
            ))}
            <div>
              <button style={sharedStyles.secondaryButton} type="button" onClick={() => { revealLine(); addItem(); }} disabled={isSubmitting || !validityLoaded}>
                {t("items.addButton")}
              </button>
            </div>
          </div>

          <QuoteItemsTable items={previewItems} currency={values.currency} />
          <QuoteTotals
            totals={{
              subtotal,
              discount: discountAmount,
              tax: taxAmount,
              total: totalAmount,
              currency: values.currency,
            }}
          />

          {validityLoadError ? <div style={sharedStyles.error} role="alert">{getApiErrorMessage(validityLoadError, messages)}</div> : null}
          {error ? (
            <div style={sharedStyles.error} role="alert">
              {error}
            </div>
          ) : null}

          <div style={styles.actions}>
            <button style={sharedStyles.button} type="submit" disabled={isSubmitting || !validityLoaded}>
              {isSubmitting ? messages("loading.saving") : common("actions.create")}
            </button>
            <Link href="/quotes" style={sharedStyles.secondaryButton}>
              {common("actions.cancel")}
            </Link>
            <span style={styles.requiredNote}>* {common("labels.required")}</span>
          </div>
        </form>
      </section>
    </PageFrame>
    </>
  );
}

function createDefaultValues(): QuoteFormValues {
  const now = new Date();
  const validUntil = new Date(now);
  validUntil.setDate(validUntil.getDate() + 10);

  return {
    customer_id: "",
    sample_id: "",
    issue_date: toDatetimeLocalValue(now),
    valid_until: toDatetimeLocalValue(validUntil),
    currency: "SAR",
    include_tax: true,
    attention: "",
    subject: "",
    notes: "",
    items: [createDefaultItem()],
  };
}

function itemHasInput(item: QuoteItemFormValues): boolean {
  return Object.values(item).some(value => value.trim() !== "");
}

function createDefaultItem(): QuoteItemFormValues {
  return {
    product_type: "",
    quantity: "",
    unit: "",
    unit_price: "",
    discount_percent: "",
    requested_spec_json: "",
    description_ar: "",
    description_en: "",
  };
}

function toCreateRequest(
  values: QuoteFormValues,
  t: (key: string) => string,
  taxAmount: number,
  vatRate: number,
): CreateQuoteRequest {
  return {
    customer_id: values.customer_id,
    sample_id: optionalText(values.sample_id) ?? null,
    issue_date: new Date(values.issue_date).toISOString(),
    valid_until: new Date(values.valid_until).toISOString(),
    currency: values.currency,
    tax_rate: values.include_tax ? vatRate : 0,
    tax_amount: taxAmount,
    attention: optionalText(values.attention) ?? null,
    subject: optionalText(values.subject) ?? null,
    notes: optionalText(values.notes) ?? null,
    items: values.items.map((item, index) => ({
      line_no: index + 1,
      product_type: item.product_type,
      requested_spec_json: parseRequestedSpec(item.requested_spec_json, t),
      quantity: Number(item.quantity),
      unit: item.unit,
      unit_price: Number(item.unit_price),
      discount_percent: Number(item.discount_percent || 0),
      description_ar: optionalText(item.description_ar) ?? null,
      description_en: optionalText(item.description_en) ?? null,
    })),
  };
}

function toPreviewItem(item: QuoteItemFormValues, index: number): QuoteItem {
  return {
    line_no: index + 1,
    product_type: item.product_type || "-",
    requested_spec_json: safeParseRequestedSpec(item.requested_spec_json),
    quantity: item.quantity || "0",
    unit: item.unit,
    unit_price: item.unit_price || "0",
    line_total: String(lineAmounts(item.quantity, item.unit_price, item.discount_percent).total),
    discount_percent: item.discount_percent || "0",
    discount_amount: String(lineAmounts(item.quantity, item.unit_price, item.discount_percent).discount),
    net_total: String(lineAmounts(item.quantity, item.unit_price, item.discount_percent).net),
  };
}

function parseRequestedSpec(value: string, t: (key: string) => string) {
  const trimmed = value.trim();
  if (!trimmed) {
    return null;
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    throw new FormValidationError(t("validation.invalidValue"));
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new FormValidationError(t("validation.invalidValue"));
  }

  return parsed as Record<string, unknown>;
}

function safeParseRequestedSpec(value: string) {
  try {
    return parseRequestedSpec(value, () => "");
  } catch {
    return null;
  }
}
