"use client";
import {useUnsavedFormChanges} from "@/hooks/useUnsavedChangesGuard";
import { SalesOrderPicker } from "./SalesOrderPicker";
import { Dialog } from "@/components/ui/Dialog";
import { usePermission } from "@/features/auth/permission-hooks";
import { Combobox } from "@/components/ui/Combobox";
import { SpecEditor } from "@/components/forms/SpecEditor";
import { normalizeSpecDraft } from "@/lib/spec-rows";
import { formatThickness, thicknessFields } from "@/lib/spec-value";
import { customerDisplayName } from "@/lib/customer-name";
import { snapshotPhone } from "../selected-records";
import type { Option } from "@/features/reference-directory/RecordSelect";
import { apiClient } from "@/lib/api-client";

import { TransportSelection, type TransportValues } from "@/features/reference-directory/DirectorySelect";
import { SavedRecordPicker } from "./SavedRecordPicker";
import { FormBox, boxStyles as box, type BoxNeed } from "./FormBox";
import { useLocale } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { UnitSelect } from "@/components/forms/UnitSelect";
import { PageFrame } from "@/components/layout/page-frame";
import { grossKg, isWeightUnit, lineNet, totalNetKg, unchangedLegacyQuantity, type WeightLine } from "../weights";
import s from "@/features/production-demands/demands.module.css";
import { createShipment, getShipment, getShippingCustomers, getShippingPolicy, getShippableOrders, quickShipmentOrder, updateShipment } from "../api";
import { DECIMAL, shippingErrorMessage, todayIso } from "../shipping-errors";
import { DELIVERY_METHODS, NOTE_TYPES, type CustomerOption, type DeliveryMethod, type NoteType, type OrderFulfilment, type FulfilmentItem, type ShippingPolicy, type ShipmentHeader, type ShipmentLineInput } from "../types";
import { MapLink } from "@/components/MapLink";
import { ProductSelect, useListName, useProductName, useProducts } from "@/features/masterdata";
import { ListSelect } from "@/features/masterdata";
import { useRevealNewRow } from "@/hooks/useRevealNewRow";

// A line as edited (numbers as typed): the product and its specification (JSON text, SHIP-PR1b), quantity and unit,
// and per-unit net. A linked item supplies the product, specification and unit. A legacy line can retain its description and weights.
type Line = WeightLine & { id?: string; product_type: string; spec: string; description: string; width_mm: string; thickness_mm: string; orderItemId?: string | null; orderNo?: string | null; orderLineNo?: number | null; override?: boolean; overrideReason?: string };
const EMPTY_LINE: Line = { product_type: "", spec: "", description: "", width_mm: "", thickness_mm: "", quantity: "", unit: "roll", unit_net_weight: "", weight_unit: "kg" };
const quickPrecision = (quantity: string) => /\.\d{2}\d*[1-9]\d*$/.test(quantity.trim());
function scaledDecimal(value: string, places: number) {
  const [whole, fraction = ""] = value.trim().split(".");
  return BigInt(whole + fraction.padEnd(places, "0").slice(0, places));
}
const specText = (spec: Record<string, unknown> | null | undefined) => (spec && Object.keys(spec).length ? JSON.stringify(spec) : "");
type Header = { [K in keyof Omit<ShipmentHeader, "notify_consignee" | "customer_id" | "driver_id" | "vehicle_id" | "carrier_id" | "driver_affiliation" | "customer_contact_id" | "delivery_site_id">]: string };
const EMPTY_HEADER: Header = { customer_name: "", customer_reference: "", consignee_name: "", consignee_phone: "", consignee_email: "", delivery_address: "",
  delivery_city: "", delivery_country: "", location_url: "", driver_name: "", driver_phone: "", driver_id_no: "", vehicle_plate: "", vehicle_type: "", carrier_name: "", tracking_no: "", notes: "" };

const blank = (v: string) => v.trim() || null;
// Weights in their own units, totalled in kilograms like the server and the delivery note.
const text = (v: string | null) => (v === null ? "" : String(Number(v)));

// A delivery note: create one, or edit it while it is a draft (shipmentId).
export function ShipmentForm({ shipmentId }: { shipmentId?: string }) {
  const t = useTranslations("shipping");
  const f = useTranslations("shipping.fulfilment");
  const canCreateOrder = usePermission("commercial:orders:create");
  const canConfirmOrder = usePermission("commercial:orders:confirm");
  const canUpdateShipment = usePermission("shipping:shipments:update");
  const canOverride = usePermission("shipping:fulfilment:override");
  const units = useTranslations("common.units.units");
  const unitLabel = (code: string) => units.has(code) ? units(code) : code;
  const errors = useTranslations("shipping.errors");
  const messages = useTranslations("messages");
  const router = useRouter();
  const productName = useProductName();
  const products = useProducts();
  const template = (key: string) => products?.find(p => p.key === key)?.properties;
  const editing = Boolean(shipmentId);
  const locale = useLocale();
  const d=useTranslations("directory");
  const [contactChoices,setContactChoices]=useState<Option[]>([]);
  const [siteRow,setSiteRow]=useState<Option|undefined>();
  const [contactRow,setContactRow]=useState<Option|undefined>();
  // The customer's default site and contact are offered only when the user picks the customer, never on loading a note.
  const applyDefaults = useRef(false);
  const [transport,setTransport]=useState<TransportValues>({});
  const location = useTranslations("common.location");
  const cityName = useListName("city", key => key), countryName = useListName("country");
  const [site,setSite]=useState<string|null>(null);
  const [contact,setContact]=useState<string|null>(null);
  const siteRef = useRef<string|null>(null), contactRef = useRef<string|null>(null);
  siteRef.current = site; contactRef.current = contact;
  const [method, setMethod] = useState<DeliveryMethod>("factory_delivery");
  const [date, setDate] = useState(todayIso());
  const [registered, setRegistered] = useState(true);
  const [customerId, setCustomerId] = useState("");
  const contactChanged = useRef(false);
  const siteChanged = useRef(false);
  const [query, setQuery] = useState("");
  const [customers, setCustomers] = useState<CustomerOption[]>([]);
  const [h, setH] = useState<Header>(EMPTY_HEADER);
  const [notify, setNotify] = useState(false);
  const [lines, setLines] = useState<Line[]>([{ ...EMPTY_LINE }]);
  const revealLine = useRevealNewRow(lines.length, "shipment-lines");
  const [gross, setGross] = useState("");
  const [grossUnit, setGrossUnit] = useState("kg");
  const [noteType, setNoteType] = useState<NoteType>("sale");
  const [orders, setOrders] = useState<OrderFulfilment[]>([]);
  const [policy, setPolicy] = useState<ShippingPolicy>();
  const [picker, setPicker] = useState(false);
  const [quickPicker, setQuickPicker] = useState(false);
  const [quickLines, setQuickLines] = useState<number[]>([]);
  const [quickPrecisionLines, setQuickPrecisionLines] = useState<number[]>([]);
  const quickInvalid = (index: number) => quickPrecision(lines[index].quantity) || quickPrecisionLines.includes(index + 1);
  const hasLinkedLines = lines.some(line => Boolean(line.orderItemId));
  const [locked, setLocked] = useState(false);
  const [loading, setLoading] = useState(editing);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // Choosing a saved record fills the shipment's own fields; they stay editable (SHIP-PR1).
  const selectContact = useCallback((id: string | null, row?: Option) => {
    setContact(id); setContactRow(id ? row : undefined);
    if (id && row) setH(old=>({...old,consignee_name:row.name??"",consignee_phone:snapshotPhone(row.phone),consignee_email:row.email??""}));
  }, []);
  const selectSite = useCallback((id: string | null, row?: Option) => {
    setSite(id); setSiteRow(id ? row : undefined);
    if (id && row) setH(old => ({ ...old, delivery_address: String(row.address ?? ""), delivery_city: String(row.city_other || row.city || ""),
      delivery_country: String(row.country ?? ""), location_url: String(row.location_url ?? "") }));
  }, []);

  useEffect(() => {
    if (!shipmentId) return;
    let active = true;
    getShipment(shipmentId).then(x => {
      if (!active) return;
      setTransport({driver_id:x.driver_id,vehicle_id:x.vehicle_id,carrier_id:x.carrier_id,driver_affiliation:x.driver_affiliation});setSite(x.delivery_site_id??null);setContact(x.customer_contact_id??null);
      setMethod(x.delivery_method); setDate(x.shipment_date); setRegistered(Boolean(x.customer_id)); setCustomerId(x.customer_id ?? "");
      setH(Object.fromEntries(Object.keys(EMPTY_HEADER).map(k => [k, (x[k as keyof Header] as string | null) ?? ""])) as Header);
      setNoteType(x.note_type ?? "sale");
      setNotify(x.notify_consignee); setLocked(!x.actions.includes("edit"));
      setGross(text(x.gross_weight_kg ?? null)); setGrossUnit("kg");
      setLines(x.lines.map(l => ({ id: l.id, product_type: l.product_type ?? "", spec: specText(l.spec_json), description: l.product_type ? "" : l.description, width_mm: text(l.width_mm ?? null), thickness_mm: formatThickness(l.thickness_mm ?? null, l.thickness_max_mm),
        quantity: text(l.quantity), unit: l.unit, unit_net_weight: text(l.unit_net_weight ?? null), weight_unit: l.weight_unit,
        ...(l.unit_net_weight == null ? { legacy_weight: l.weight, legacy_quantity: text(l.quantity), legacy_unit: l.unit, legacy_weight_unit: l.weight_unit } : {}),
        orderItemId: l.order_item_id, orderNo: l.order_no, orderLineNo: l.order_line_no })));
      if (x.customer_id) setCustomers([{ id: x.customer_id, customer_code: "", name: x.customer_name, phone: null, email: null, city: null }]);
    }).catch(e => { if (active) setError(shippingErrorMessage(e, errors)); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [shipmentId, errors]);
  useEffect(() => {
    if (!registered) return;
    let active = true;
    const timer = setTimeout(() => { getShippingCustomers(query).then(v => { if (active) setCustomers(old => [...v, ...old.filter(o => o.id === customerId && !v.some(n => n.id === o.id))]); })
      .catch(() => undefined); }, 200);
    return () => { active = false; clearTimeout(timer); };
  }, [registered, query, customerId]);

  useEffect(() => {
    let active = true;
    getShippingPolicy().then(row => { if (active) setPolicy(row); }).catch(() => undefined);
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (!customerId || !hasLinkedLines) return;
    let active = true;
    getShippableOrders(customerId).then(rows => { if (active) setOrders(rows); }).catch(() => undefined);
    return () => { active = false; };
  }, [customerId, hasLinkedLines]);

  useEffect(() => {
    if (!registered || !customerId) return;
    let active = true;
    const base = "/shipping/directory/customers/"+customerId;
    Promise.all([apiClient<Option[]>(base+"/contacts"), apiClient<Option[]>(base+"/sites")]).then(([contacts, sites]) => {
      if (!active) return;
      setContactChoices(contacts);
      // The saved records behind a loaded note: to tell whether its fields were edited for this shipment.
      setContactRow(old => old ?? contacts.find(row => row.id === contactRef.current));
      setSiteRow(old => old ?? sites.find(row => row.id === siteRef.current));
      if (!applyDefaults.current) return;
      applyDefaults.current = false;
      const defaultContact = contacts.find(row => row.is_default && row.active !== false);
      const defaultSite = sites.find(row => row.is_default && row.active !== false);
      const siteContact = contacts.find(row => row.id === defaultSite?.contact_id && row.active !== false);
      if (!contactChanged.current) { const receiver=defaultContact??siteContact; if(receiver)selectContact(receiver.id,receiver); }
      if (!siteChanged.current && defaultSite) selectSite(defaultSite.id, defaultSite);
    }).catch(() => undefined);
    return () => { active = false; };
  }, [registered, customerId, selectSite, selectContact]);

  const chosen = useMemo(() => customers.find(c => c.id === customerId) ?? null, [customers, customerId]);
  const set = (field: keyof Header, value: string) => setH(old => ({ ...old, [field]: value }));
  const setLine = (index: number, field: keyof Line, value: string) => setLines(old => old.map((l, i) => (i === index ? { ...l, [field]: value } : l)));
  const linesOk = lines.every(l => (l.product_type.trim() || l.description.trim()) && DECIMAL.test(l.quantity.trim()) && Number(l.quantity) > 0 && l.unit.trim()
    && [l.width_mm, l.unit_net_weight].every(v => !v.trim() || DECIMAL.test(v.trim()))
    && (isWeightUnit(l.unit) || Boolean(l.unit_net_weight.trim()) || unchangedLegacyQuantity(l))
    && (() => { try { const r = thicknessFields(l.thickness_mm); return r.thickness_mm === null || Number(r.thickness_mm) >= 0; } catch { return false; } })());
  const netTotal = totalNetKg(lines), grossTotal = grossKg(gross, grossUnit);
  const grossBelowNet = grossTotal !== null && grossTotal < netTotal;
  const valid = Boolean(date) && (registered ? Boolean(customerId) : Boolean(h.customer_name.trim())) && linesOk && (!gross.trim() || DECIMAL.test(gross.trim())) && !grossBelowNet;

  const unsaved=useUnsavedFormChanges({h,registered,customerId,site,contact,transport,method,date,notify,lines,gross,grossUnit,noteType},!loading);
  function submit(event: FormEvent) { event.preventDefault(); void save(); }
  async function save(quick = false) {
    if (!valid || busy || locked || (quick && quickLines.some(quickInvalid))) return;
    setBusy(true); setError("");
    const header = Object.fromEntries(Object.entries(h).map(([k, v]) => [k, blank(v)])) as unknown as ShipmentHeader;
    const body = { ...header, ...transport, note_type: noteType, delivery_site_id:site,customer_contact_id:contact, delivery_method: method, shipment_date: date, notify_consignee: notify, customer_id: registered ? customerId : null,
      customer_name: registered ? blank(h.customer_name) : h.customer_name.trim(),
      gross_weight: blank(gross), gross_weight_unit: grossUnit,
      lines: lines.map<ShipmentLineInput>(l => ({
        // A product line: the server names it and reads width/thickness from its specification. A legacy line keeps its text.
        ...(l.product_type ? { product_type: l.product_type, spec_json: normalizeSpecDraft(l.spec ? JSON.parse(l.spec) as Record<string, unknown> : null, template(l.product_type)) }
          : { description: l.description.trim(), width_mm: blank(l.width_mm), ...thicknessFields(l.thickness_mm) }),
        ...(l.id ? { id: l.id } : {}), quantity: l.quantity.trim(), unit: l.unit,
        ...(!isWeightUnit(l.unit) ? { unit_net_weight: blank(l.unit_net_weight) } : {}),
        weight_unit: l.weight_unit, order_item_id: l.orderItemId || null, override_reason: l.override ? blank(l.overrideReason ?? '') : null })) };
    try {
      const saved = shipmentId ? await updateShipment(shipmentId, body) : await createShipment(body);
      if (quick) {
        try { await quickShipmentOrder(saved.id, quickLines.map(index => saved.lines[index].id)); }
        catch (error) {
          unsaved.markSaved();
          setError(shippingErrorMessage(error, errors));
          const detail = (error as {details?: {detail?: {code?: string; line_numbers?: number[]}}})?.details?.detail;
          if (detail?.code === "QUICK_ORDER_PRECISION") setQuickPrecisionLines(detail.line_numbers ?? []);
          if (!shipmentId) router.replace("/shipments/" + saved.id + "/edit");
          return;
        }
      }
      unsaved.markSaved(); router.push(`/shipments/${saved.id}`);
    } catch (e) { setError(shippingErrorMessage(e, errors, f => t(`fields.${f}`))); } finally { setBusy(false); }
  }

  const input = (field: keyof Header, extra: Record<string, unknown> = {}) => {
    const {disabled:bound,label,...props}=extra;
    return <label className={s.field}>{typeof label === "string" ? label : t("fields."+field)}<input value={h[field]} disabled={busy||locked} readOnly={Boolean(bound)} onChange={event=>set(field,event.target.value)} {...props}/></label>;
  };
  const back = shipmentId ? `/shipments/${shipmentId}` : "/shipments";
  const title = editing ? t("editTitle") : t("createTitle");
  const pickup = method === "pickup";
  // Edited for this shipment only (the saved record keeps its own values).
  const contactModified = Boolean(contact && contactRow) && (h.consignee_name !== (contactRow?.name ?? "")
    || h.consignee_phone !== snapshotPhone(contactRow?.phone) || h.consignee_email !== (contactRow?.email ?? ""));
  const siteModified = Boolean(site && siteRow) && (h.delivery_address !== String(siteRow?.address ?? "")
    || h.delivery_city !== String(siteRow?.city_other || siteRow?.city || "") || (h.delivery_country ?? "") !== String(siteRow?.country ?? "")
    || h.location_url !== String(siteRow?.location_url ?? ""));
  // A saved site in a city outside the list keeps that name as typed on the site (not a "legacy" list value).
  const otherCity = Boolean(h.delivery_city && siteRow && String(siteRow.city ?? "").endsWith("_other") && h.delivery_city === siteRow.city_other);
  const customerMissing = registered ? !customerId : !h.customer_name.trim();
  // SHIP-PR1b: every note declares where its goods go (a pickup too, for accounts); a delivery also needs the address.
  const destinationMissing = !h.delivery_city.trim() || (!pickup && !(h.delivery_address.trim() || h.location_url.trim()));
  const transportMissing = method === "carrier" ? !h.carrier_name.trim() : !(h.driver_name.trim() && h.vehicle_plate.trim());
  const linesMissing = !linesOk || grossBelowNet || Boolean(gross.trim() && !DECIMAL.test(gross.trim()));
  // What a box still needs: required to save, or before the note is ready for loading.
  const need = (save: boolean, ready = false): BoxNeed => save ? "save" : ready ? "ready" : null;
  const chooseProduct = (index: number, key: string) => setLines(old => old.map((l, n) => n !== index ? l : { ...l, product_type: key, spec: "",
    unit: l.quantity || l.id ? l.unit : products?.find(p => p.key === key)?.default_unit || l.unit }));

  function addOrderItems(order: OrderFulfilment, items: FulfilmentItem[]) {
    const picked = items.map(item => ({...EMPTY_LINE, product_type: item.product_type, spec: specText(item.spec_json),
      unit: item.unit, quantity: String(item.remaining), orderItemId: item.id, orderNo: order.number, orderLineNo: item.line_no}));
    setOrders(old => [...old.filter(row => row.id !== order.id), order]);
    revealLine();
    setLines(old => [...old.filter(line => line.id || line.product_type || line.description || line.quantity), ...picked]);
    setPicker(false);
  }
  function overTolerance(line: Line) {
    if (!line.orderItemId || !policy) return false;
    const item = orders.flatMap(order => order.items).find(item => item.id === line.orderItemId);
    if (!item) return false;
    const quantity = lines.filter(row => row.orderItemId === item.id && DECIMAL.test(row.quantity.trim()))
      .reduce((total, row) => total + scaledDecimal(row.quantity, 3), BigInt(0));
    const hundredPercent = BigInt(10000);
    return (scaledDecimal(String(item.shipped), 3) + quantity) * hundredPercent >
      scaledDecimal(String(item.ordered), 3) * (hundredPercent + scaledDecimal(policy.over_tolerance_pct, 2));
  }

  const basicsBox = <FormBox number={1} title={t("sections.basics")} need={need(!date)}>
    <div className={s.grid}>
      <label className={s.field}>{t("fields.date")}<input type="date" required value={date} onChange={e => setDate(e.target.value)} /></label>
      <Combobox label={f("noteType")} value={noteType} disabled={hasLinkedLines}
        options={NOTE_TYPES.map(type => ({id: type, name: f(`noteTypes.${type}`)}))}
        onChange={(_, option) => { if (option) setNoteType(option.id); }} />
      <label className={s.field}>{t("fields.method")}
        <select value={method} onChange={e => setMethod(e.target.value as DeliveryMethod)}>
          {DELIVERY_METHODS.map(v => <option key={v} value={v}>{t(`methods.${v}`)}</option>)}
        </select>
      </label>
      {input("customer_reference", { maxLength: 80, dir: "ltr" })}
    </div>
    <p className={s.muted}>{t(`methodHints.${method}`)}</p>
  </FormBox>;

  const customerBox = <FormBox number={2} title={t("sections.customer")} need={need(customerMissing)}>
    <div className={s.actions} role="radiogroup" aria-label={t("sections.customer")}>
      <label><input type="radio" checked={registered} onChange={() => setRegistered(true)} /> {t("registeredCustomer")}</label>
      <label><input type="radio" checked={!registered} disabled={hasLinkedLines} onChange={() => { setRegistered(false); setCustomerId(""); selectSite(null); selectContact(null); }} /> {t("namedCustomer")}</label>
    </div>
    <div className={s.grid}>
      {registered ? <Combobox label={t("fields.customer")} value={customerId} required disabled={hasLinkedLines} onSearch={setQuery}
          options={customers.map(customer=>({...customer,name:customerDisplayName(customer,locale),detail:customer.customer_code??""}))}
          onChange={(id, option)=>{
            if (id === customerId) return;
            contactChanged.current=false; siteChanged.current=false; applyDefaults.current=true;
            setCustomerId(id); selectSite(null); selectContact(null);
            // A new customer: nothing of the previous one stays. Only its country is offered (visibly) for the destination.
            setH(old=>({...old,customer_name:"",consignee_name:"",consignee_phone:"",consignee_email:"",delivery_address:"",
              delivery_country:String(option?.country ?? ""),delivery_city:"",location_url:""}));
          }}/>
        : input("customer_name", { required: true, maxLength: 255 })}
    </div>
    {registered && chosen && (chosen.phone || chosen.email) && <p className={s.muted}>
      {t("customerContacts", { phone: chosen.phone ?? "—", email: chosen.email ?? "—" })}</p>}
  </FormBox>;

  const recipientBox = <FormBox number={3} title={t("sections.recipient")}>
    <div className={s.grid}>
      {registered && customerId && <SavedRecordPicker kind="contacts" customerId={customerId} value={contact} row={contactRow}
        modified={contactModified} prefill={{ name: h.consignee_name, phone: h.consignee_phone, email: h.consignee_email }}
        onSelect={(id, row) => { contactChanged.current = true; selectContact(id, row); }}
        onUnlink={() => { contactChanged.current = true; selectContact(null); }} onRestore={() => selectContact(contact, contactRow)} />}
      {input("consignee_name", { maxLength: 255, placeholder: t("recipientPlaceholder") })}
      {input("consignee_phone", { maxLength: 30, dir: "ltr", inputMode: "tel", placeholder: d("phoneExample") })}
      {input("consignee_email", { maxLength: 255, dir: "ltr", type: "email" })}
    </div>
    <label><input type="checkbox" checked={notify} onChange={e => setNotify(e.target.checked)} /> {t("fields.notify_consignee")}</label>
    <p className={s.muted}>{t("notifyHint")}</p>
  </FormBox>;

  const destinationBox = <FormBox number={4} title={t(pickup ? "sections.declaredDestination" : "sections.destination")} need={need(false, destinationMissing)}>
    <p className={s.muted}>{t(pickup ? "pickupDestinationHint" : "destinationHint")}</p>
    <div className={s.grid}>
      {registered && customerId && <SavedRecordPicker kind="sites" customerId={customerId} value={site} row={siteRow} modified={siteModified}
        prefill={{ name: "", country: h.delivery_country ?? "", city: h.delivery_city, address: h.delivery_address, location_url: h.location_url }}
        onSelect={(id, row) => {
          siteChanged.current = true; if ((id || null) === site) return; selectSite(id, row);
          // The site's own contact, unless a receiver was already chosen.
          if (!contact && row?.contact_id) { const receiver = contactChoices.find(item => item.id === row.contact_id && item.active !== false); if (receiver) selectContact(receiver.id, receiver); }
        }}
        onUnlink={() => { siteChanged.current = true; selectSite(null); }} onRestore={() => selectSite(site, siteRow)} />}
      <label className={s.field}>{location("country")}<ListSelect list="country" ariaLabel={location("country")} value={h.delivery_country ?? ""}
        disabled={busy || locked} onChange={key => setH(old => ({ ...old, delivery_country: key, delivery_city: "" }))} /></label>
      {otherCity ? <label className={s.field}>{t("fields.delivery_city")}
        <input readOnly value={h.delivery_city} />
        <button type="button" className={s.button} onClick={() => set("delivery_city", "")}>{t("chooseCity")}</button></label>
      : <label className={s.field}>{t("fields.delivery_city")}<ListSelect list="city" ariaLabel={t("fields.delivery_city")} value={h.delivery_city}
        parent={h.delivery_country || null} disabled={busy || locked} onChange={key => set("delivery_city", key)} /></label>}
      {input("location_url", { maxLength: 500, dir: "ltr", type: "url", placeholder: d("mapExample") })}
    </div>
    <label className={s.field}>{t("fields.delivery_address")}<textarea maxLength={1000} value={h.delivery_address} onChange={e => set("delivery_address", e.target.value)} /></label>
    <MapLink locationUrl={h.location_url} address={h.delivery_address} city={h.delivery_city ? cityName(h.delivery_city) : null}
      country={h.delivery_country ? countryName(h.delivery_country) : null} />
    {destinationMissing && <p className={s.muted}>{t(pickup ? "pickupDestinationNeeded" : "destinationNeeded")}</p>}
  </FormBox>;

  const transportBox = <FormBox number={5} title={t("sections.transport")} need={need(false, transportMissing)}>
    <TransportSelection value={transport} onChange={setTransport} carrier={method==="carrier"} onRecord={(kind,row)=>setH(old=>({...old,...(kind==="driver"?{driver_name:row?.name??"",driver_phone:snapshotPhone(row?.phone),driver_id_no:row?.identity_no??""}:kind==="vehicle"?{vehicle_plate:row?.plate??"",vehicle_type:row?.vehicle_type??""}:{carrier_name:row?.name??""})}))}/>
    <div className={s.grid}>
      {method === "carrier" ? <>
        {input("carrier_name", { disabled:!!transport.carrier_id, maxLength: 200 })}
        {input("tracking_no", { maxLength: 80, dir: "ltr" })}
      </> : <>
        {input("driver_name", { disabled:!!transport.driver_id, maxLength: 200, ...(pickup ? { label: t("fields.collector_name") } : {}) })}
        {input("driver_phone", { disabled:!!transport.driver_id, maxLength: 30, dir: "ltr", inputMode: "tel" })}
        {pickup && input("driver_id_no", { disabled:!!transport.driver_id, maxLength: 40, dir: "ltr" })}
        {input("vehicle_plate", { disabled:!!transport.vehicle_id, maxLength: 40, placeholder: t("platePlaceholder") })}
        <label className={s.field}>{t("fields.vehicle_type")}  {/* MD-003: from the organization's vehicle types */}
          <ListSelect list="vehicle_type" value={h.vehicle_type} disabled={busy || locked || !!transport.vehicle_id} ariaLabel={t("fields.vehicle_type")}
            onChange={key => set("vehicle_type", key)} /></label>
      </>}
    </div>
    <p className={s.muted}>{transport.driver_id || transport.vehicle_id || transport.carrier_id ? d("transportSavedHint") : d("transportHint")}</p>
  </FormBox>;

  const linesBox = <FormBox number={6} title={t("sections.lines")} need={need(linesMissing)}>
    {lines.map((l, i) => <div key={i} data-row="shipment-lines" className={box.line} aria-label={t("lineNo", { no: String(i + 1) })}>
      <div className={box.lineHead}>
        <strong>{t("lineNo", { no: String(i + 1) })}{l.product_type ? ` — ${productName(l.product_type)}` : ""}</strong>
        {lines.length > 1 && <button type="button" className={`${s.button} ${s.danger}`} onClick={() => setLines(old => old.filter((_, n) => n !== i))}>{t("removeLine")}</button>}
      </div>
      <div className={box.lineBody}>
        {!l.product_type && l.description && <p className={`${box.legacy} ${s.muted}`}>{t("lineFields.legacyDescription", { text: l.description })}</p>}
        <div className={s.grid}>
          <label className={s.field}>{t("lineFields.product")}
            <ProductSelect value={l.product_type} disabled={Boolean(l.orderItemId)} required ariaLabel={t("lineFields.product")} onChange={key => chooseProduct(i, key)} /></label>
          {l.orderNo && <p>{f("orderLine", {order: l.orderNo, line: l.orderLineNo ?? ""})}</p>}
        </div>
        {l.product_type && <SpecEditor value={l.spec} disabled={Boolean(l.orderItemId)} template={template(l.product_type)} onChange={json => setLine(i, "spec", json)} />}
        {overTolerance(l) && <div>
          <p role="status">{errors("OVER_TOLERANCE")}</p>
          {canOverride && policy?.over_action === "warn" && <>
            <label><input type="checkbox" checked={Boolean(l.override)}
              onChange={event => setLines(old => old.map((row, index) => index === i ? {...row, override: event.target.checked} : row))} /> {f("override")}</label>
            {l.override && <label className={s.field}>{f("reason")}<input required maxLength={2000}
              value={l.overrideReason ?? ""} onChange={event => setLine(i, "overrideReason", event.target.value)} /></label>}
          </>}
        </div>}
        {quickPicker && quickLines.includes(i) && quickInvalid(i) && <p className={s.error}>{errors("QUICK_ORDER_PRECISION")}</p>}
        <div className={s.grid}>
          <label className={s.field}>{t("lineFields.quantity")}
            <input required inputMode="decimal" dir="ltr" value={l.quantity} onChange={e => setLine(i, "quantity", e.target.value)} /></label>
          <label className={s.field}>{t("lineFields.unit")}
            <UnitSelect value={l.unit} disabled={Boolean(l.orderItemId)} onChange={v => setLines(old => old.map((row, n) => n === i ? { ...row, unit: v, ...(isWeightUnit(v) ? { unit_net_weight: "" } : {}) } : row))} ariaLabel={t("lineFields.unit")} /></label>
          {!isWeightUnit(l.unit) && <><label className={s.field}>{t("lineFields.unit_net_weight")}
            <input required={!unchangedLegacyQuantity(l)} inputMode="decimal" dir="ltr" value={l.unit_net_weight} onChange={e => setLine(i, "unit_net_weight", e.target.value)} /></label>
          <label className={s.field}>{t("lineFields.weight_unit")}
            <UnitSelect value={l.weight_unit} onChange={v => setLine(i, "weight_unit", v || "kg")} groups={["weight"]} ariaLabel={t("lineFields.weight_unit")} /></label></>}
          <div className={s.field}><span>{t("lineFields.net_weight")}</span><output aria-label={t("lineFields.net_weight")}><bdi dir="ltr">{lineNet(l) ? `${lineNet(l)!.value} ${unitLabel(lineNet(l)!.unit)}` : "—"}</bdi></output>
            {l.id && !isWeightUnit(l.unit) && !l.unit_net_weight.trim() && l.legacy_weight != null && unchangedLegacyQuantity(l) && <small>{t("legacyNetHint")}</small>}</div>
        </div>
      </div>
    </div>)}
    <div className={s.actions}>
      <button type="button" className={s.button} onClick={() => { revealLine(); setLines(old => [...old, { ...EMPTY_LINE }]); }}>{t("addLine")}</button>
    </div>
    {noteType === "sale" && <div className={s.actions}>
      <button type="button" className={s.button} disabled={!customerId} onClick={() => setPicker(true)}>{f("addFromOrder")}</button>
      {policy?.allow_quick_order && canCreateOrder && canConfirmOrder && canUpdateShipment &&
        <button type="button" className={s.button} disabled={!customerId || !lines.some(line => !line.orderItemId && line.product_type)}
          onClick={() => { setQuickLines([]); setQuickPrecisionLines([]); setQuickPicker(true); }}>{f("quickOrder")}</button>}
    </div>}
    {picker && <SalesOrderPicker customerId={customerId} onClose={() => setPicker(false)} onPick={addOrderItems} />}
    {quickPicker && <Dialog title={f("quickOrder")} busy={busy} onClose={() => setQuickPicker(false)} footer={
      <button type="button" className={s.button} disabled={busy || !valid || !quickLines.length || quickLines.some(quickInvalid)}
        onClick={() => void save(true)}>{f("quickOrder")}</button>}>
      {lines.map((line, index) => !line.orderItemId && line.product_type && <div key={index}>
        <label><input type="checkbox" checked={quickLines.includes(index)}
          onChange={event => setQuickLines(old => event.target.checked ? [...old, index] : old.filter(value => value !== index))} />
          {" "}{t("lineNo", {no: String(index + 1)})} · {productName(line.product_type)} · <bdi dir="ltr">{line.quantity}</bdi> {unitLabel(line.unit)}</label>
        {quickLines.includes(index) && quickInvalid(index) && <p role="alert" className={s.error}>{errors("QUICK_ORDER_PRECISION")}</p>}
      </div>)}
      {error && <p role="alert" className={s.error}>{error}</p>}
    </Dialog>}
    {!linesOk && <p className={s.muted}>{t("linesHint")}</p>}
    <div className={box.totals} aria-label={t("sections.weights")}>
      <div className={box.total}><span className={s.muted}>{t("weights.net")}</span><output aria-label={t("weights.net")}><strong><bdi dir="ltr">{netTotal} {unitLabel("kg")}</bdi></strong></output></div>
      <label className={s.field}>{t("weights.gross")}<input inputMode="decimal" dir="ltr" value={gross} onChange={e => setGross(e.target.value)} /></label>
      <label className={s.field}>{t("weights.grossUnit")}<UnitSelect value={grossUnit} onChange={v => setGrossUnit(v || "kg")} groups={["weight"]} ariaLabel={t("weights.grossUnit")} /></label>
      <div className={box.total}><span className={s.muted}>{t("weights.packaging")}</span><output aria-label={t("weights.packaging")}><strong><bdi dir="ltr">{grossTotal === null ? "—" : `${Math.round((grossTotal - netTotal) * 1000) / 1000} ${unitLabel("kg")}`}</bdi></strong></output></div>
    </div>
    {grossBelowNet && <p role="alert" className={s.error}>{errors("GROSS_BELOW_NET")}</p>}
  </FormBox>;

  const notesBox = <FormBox number={7} title={t("sections.notes")}>
    <label className={s.field}>{t("fields.notes")}<textarea maxLength={4000} value={h.notes} onChange={e => set("notes", e.target.value)} /></label>
  </FormBox>;

  return <PageFrame title={title} subtitle={t("formSubtitle")} action={<Link href={back} className={s.button}>{t("back")}</Link>}>
    {loading ? <p className={s.muted}>{messages("loading.default")}</p> : <form noValidate onKeyDownCapture={unsaved.onKeyboardInteraction} onChangeCapture={unsaved.onInteraction} onClickCapture={unsaved.onInteraction} onSubmit={submit} aria-label={title}>{unsaved.confirmation}
      {locked && <p role="status" className={s.error}>{t("lockedHint")}</p>}
      <p className={`${box.legend} ${s.muted}`}>{t("boxLegend")}</p>
      <fieldset disabled={busy || locked} style={{ border: 0, padding: 0, margin: 0 }}>
        <div className={box.boxes}>
          <div className={box.pair}>{basicsBox}{customerBox}</div>
          <div className={box.pair}>{recipientBox}{destinationBox}</div>
          {transportBox}
          {linesBox}
          {notesBox}
        </div>
      </fieldset>
      {error && <p role="alert" className={s.error}>{error}</p>}
      <div className={s.actions}>
        <button type="submit" className={`${s.button} ${s.primary}`} disabled={!valid || busy || locked}>{editing ? t("save") : t("create")}</button>
        <Link href={back} className={s.button}>{t("cancel")}</Link>
      </div>
    </form>}
  </PageFrame>;
}
