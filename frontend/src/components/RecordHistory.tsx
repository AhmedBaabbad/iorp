"use client";
import {useEffect,useState} from "react";
import {useLocale,useTranslations} from "next-intl";
import {Pagination} from "@/components/pagination/Pagination";
import {apiClient} from "@/lib/api-client";
import {formatSpecValue,isSpecRange} from "@/lib/spec-value";
import {useFormatter} from "@/hooks/useFormatter";
import {useListName,useProducts} from "@/features/masterdata";
import {trimDecimal} from "@/lib/api-client";
import s from "./RecordHistory.module.css";

type Change={field:string;old:unknown;new:unknown;line?:number;line_change?:"added"|"removed"|"changed";child_change?:"added"|"removed";subject_kind?:string;subject_field?:string;subject_value?:unknown};
type Related=Record<string,unknown>&{subject_kind?:string;subject_name?:unknown;production_order_number?:unknown};
type Entry={id:string;action:string;actor_name:string|null;created_at:string;details:{schema_version?:number;changes?:Change[];reason?:string;related?:Related;from_status?:string;to_status?:string;old_start?:string;new_start?:string;old_end?:string;new_end?:string;
  /** A step the record kept before this history ("earlier"): its words and who acted when no person did. */
  label?:string;values?:Record<string,string>;actor_label?:string}|null};
type HistoryPage={items:Entry[];total:number;pages:number};

/** Enumerated values by the record (or the child record an entry is about) and field: shown in the reader's language. */
const ENUMS:Record<string,string>={
  "ProductProperty.kind":"sharedEnums.masterdata.PROPERTY_KINDS","QualityCheckMeasurement.kind":"sharedEnums.quality.ParametersKinds",
  "QualityCheckMeasurement.status":"quality.measurements.verdict","QualityCheckMeasurement.attribute_result":"quality.measurements",
  "WasteRecordCategory.category":"sharedEnums.production.wasteRecordWasteCategory",
  "affiliation":"common.recordHistory.affiliations","driver_affiliation":"common.recordHistory.affiliations",
  "target_source":"quality.specifications.targetSources",
  "ncr.severity":"sharedEnums.quality.qualityDefectSeverity","ncr.source_type":"sharedEnums.quality.ncrReportSourceType",
  "quality_rejection.rejection_reason":"sharedEnums.quality.qualityRejectionRejectionReason",
  "shipment.status":"sharedEnums.shipping.status","shipment.delivery_method":"sharedEnums.shipping.deliveryMethod",
  "shipment_return.status":"sharedEnums.shipping.returnStatus","shipment_return.kind":"sharedEnums.shipping.returnKind",
  "shipment_return.reason":"sharedEnums.shipping.returnReason","shipment_return.responsibility":"sharedEnums.shipping.responsibility",
  "supplier.status":"sharedEnums.procurement.supplierStatus","supplier.category":"sharedEnums.procurement.supplierCategory",
  "material.category":"sharedEnums.procurement.materialCategory","goods_receipt.status":"sharedEnums.procurement.receiptStatus",
  "purchase_order.status":"sharedEnums.procurement.orderStatus",
  "quality_check.status":"sharedEnums.quality.qualityCheckStatus","quality_check.result":"sharedEnums.quality.qualityCheckResult",
  "quality_check.check_type":"sharedEnums.quality.qualityCheckCheckType",
  "quality_defect.defect_category":"sharedEnums.quality.qualityDefectDefectCategory","quality_defect.severity":"sharedEnums.quality.qualityDefectSeverity",
  "quality_rejection.status":"sharedEnums.quality.qualityRejectionDispositionStatus",
  "quality_rejection.disposition":"sharedEnums.quality.qualityRejectionDisposition","quality_rejection.disposition_status":"sharedEnums.quality.qualityRejectionDispositionStatus",
  "quality_specification.status":"sharedEnums.quality.SpecificationsStatuses","quality_test_parameter.kind":"sharedEnums.quality.ParametersKinds",
  "quality_certificate.status":"sharedEnums.quality.CertificatesStatuses","ncr.status":"sharedEnums.quality.STATUSES",
  "ncr_action.status":"sharedEnums.quality.ACTION_STATUSES","ncr_action.kind":"sharedEnums.quality.ACTION_KINDS",
  "workforce_member.status":"sharedEnums.workforce.workforceMemberStatus","workforce_member.worker_type":"sharedEnums.workforce.workforceMemberWorkerType",
  "workforce_member.employment_type":"sharedEnums.workforce.workforceMemberEmploymentType",
  "work_center.status":"sharedEnums.production.workCenterStatus","work_center.center_type":"sharedEnums.production.workCenterCenterType",
  "shift.status":"sharedEnums.production.shiftDefinitionStatus","shift.shift_type":"sharedEnums.production.shiftDefinitionShiftType",
  "production_run.status":"sharedEnums.production.ProductionRunStatus","shift_roster.status":"sharedEnums.production.ExecutionStatus",
  "production_downtime.status":"sharedEnums.production.downtimeEventStatus","production_downtime.category":"sharedEnums.production.downtimeEventCategory",
  "production_waste.waste_category":"sharedEnums.production.wasteRecordWasteCategory","production_result.disposition":"sharedEnums.production.ResultsDispositions",
  "production_result.entry_type":"sharedEnums.production.ResultsEntryTypes","masterdata_product.kind":"sharedEnums.masterdata.Kinds",
  "kind":"sharedEnums.masterdata.PROPERTY_KINDS",
  "production_demand.status":"production.demands.statuses","production_order.status":"enums.productionOrder.status",
  "production_demand.priority":"production.demands.priorities","production_order.priority":"production.demands.priorities",
  "allocation_status":"production.allocation.statuses",
  "customer.status":"sharedEnums.commercial.customerStatus","customer.relationship_stage":"sharedEnums.commercial.customerRelationshipStage",
  "customer.priority_level":"sharedEnums.commercial.customerPriorityLevel",
  "interaction.interaction_type":"sharedEnums.commercial.interactionInteractionType","interaction.outcome":"sharedEnums.commercial.interactionOutcome",
  "follow_up.status":"sharedEnums.commercial.followUpStatus","follow_up.priority":"sharedEnums.commercial.followUpPriority",
  "quote.status":"sharedEnums.commercial.quoteStatus","sales_order.status":"sharedEnums.commercial.commercialOrderStatus",
  "sample.status":"sharedEnums.commercial.sampleStatus","sample.sample_decision":"sharedEnums.commercial.sampleDecision",
  "sample.final_outcome":"sharedEnums.commercial.sampleFinalOutcome","sample.outcome":"sharedEnums.commercial.sampleItemOutcome",
  "evaluation.final_outcome":"sharedEnums.commercial.sampleFinalOutcome","evaluation.outcome":"sharedEnums.commercial.sampleItemOutcome",
  "evaluation.status":"sharedEnums.commercial.sampleStatus","evaluation.result_status":"sharedEnums.commercial.sampleEvaluationResultStatus",
  "evaluation.next_action":"sharedEnums.commercial.sampleEvaluationNextAction",
};
const ISO_DATE=/^\d{4}-\d{2}-\d{2}(T[\d:.]+(Z|[+-]\d{2}:?\d{2})?)?$/;
/** Creating a record or adding a child (a line, a contact, a member): who and when, never its field values. */
const ADDITION=/(created|added)$/;
const isAddition=(action:string)=>ADDITION.test(action.split(".").at(-1)??"");
const isMarker=(change:Change)=>change.line_change==="added"||change.child_change==="added";
/** One marker per added line or child (older entries listed every field of it). */
function brief(changes:Change[]){const seen=new Set<string>();return changes.filter(change=>{if(!isMarker(change))return true;
  const key=`${change.line??""}|${change.subject_kind??""}|${JSON.stringify(change.subject_value??null)}`;if(seen.has(key))return false;seen.add(key);return true;});}

/** The "السجل" tab of any record that registered its history (docs/architecture/record-history.md).
 *  namespace: where the module words its events, fields and child records (`<namespace>.events|fields|subjects`). */
export function RecordHistory({entityType,entityId,revision=0,namespace}:{entityType:string;entityId:string;revision?:number;namespace?:string}){
  const ns=namespace??(entityType.startsWith("production_")?"production.recordHistory":"commercial.recordHistory");
  const t=useTranslations("common.recordHistory"),words=useTranslations(ns),all=useTranslations(),locale=useLocale(),fmt=useFormatter(),products=useProducts();
  // Fields that keep a reference-list key show the item's name in the screen's language (a city, a vehicle type...).
  const fromList=(name:string)=>(key:string)=>{const shown=name&&lists[name]?lists[name](key):"—";return shown==="—"?key:shown;};
  const lists:Record<string,(key:string)=>string>={city:useListName("city"),country:useListName("country"),sector:useListName("sector"),
    vehicle_type:useListName("vehicle_type"),opportunity_source:useListName("opportunity_source"),interaction_type:useListName("interaction_type")};
  const LIST_FIELDS:Record<string,string>={city:"city",delivery_city:"city",country:"country",delivery_country:"country",sector:"sector",
    vehicle_type:"vehicle_type",opportunity_source:"opportunity_source",source:"opportunity_source",interaction_type:"interaction_type"};
  const [page,setPage]=useState(1),[size,setSize]=useState(50),[data,setData]=useState<HistoryPage|null>(null),[error,setError]=useState(false);
  useEffect(()=>{setPage(1);},[entityType,entityId]);
  useEffect(()=>{let live=true;setError(false);setData(null);
    apiClient<HistoryPage>(`/record-history/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}?page=${page}&page_size=${size}`,{notify:false})
      .then(next=>{if(!Array.isArray(next.items))throw new Error("Invalid history page");if(live)setData(next);}).catch(()=>{if(live)setError(true);});return()=>{live=false;};
  },[entityType,entityId,page,size,revision,locale]);
  const has=(key:string)=>all.has(key);
  function property(field:string){const keys=field.split(".").slice(1);return keys.length?products?.flatMap(p=>p.properties??[]).find(p=>keys.includes(p.key)):undefined;}
  function label(field:string){
    const prop=property(field),key=field.split(".").slice(1).join(".");
    if(prop){const name=locale==="ar"?prop.name_ar:prop.name_en,last=field.split(".").at(-1);return last&&last!==prop.key&&words.has(`fields.${last}`)?`${name} · ${words(`fields.${last}`)}`:name;}
    if(words.has(`fields.${field}`))return words(`fields.${field}`);
    if(key&&has(`production.planning.specColumns.${key}`))return all(`production.planning.specColumns.${key}`);
    return t.has(`fields.${field}`)?t(`fields.${field}`):t("field");
  }
  function value(field:string,raw:unknown,kind:string):string{
    if(raw==null||raw==="")return "—";
    if(typeof raw==="object"&&!Array.isArray(raw)&&("user_id" in raw||"workforce_member_id" in raw))return "name" in raw&&raw.name?String(raw.name):"—";
    if(typeof raw==="string"&&/^[0-9a-f]{8}-[0-9a-f-]{27}$/i.test(raw))return t("record");
    if(typeof raw==="boolean")return raw?t("yes"):t("no");
    const listField=LIST_FIELDS[field.split(".").at(-1)??""];
    if(listField&&typeof raw==="string")return fromList(listField)(raw);
    if(typeof raw==="string"&&/^-?\d+\.\d+$/.test(raw))return trimDecimal(raw);
    if(field==="unit"||field.endsWith("_unit"))return has(`common.units.units.${raw}`)?all(`common.units.units.${raw}`):formatSpecValue(raw);
    if(["product_type","product_type_snapshot","spec_product_type","product_key"].includes(field)){const product=products?.find(p=>p.key===raw);if(product)return locale==="ar"?product.name_ar:product.name_en;}
    const group=ENUMS[`${kind}.${field}`]??ENUMS[field];
    if(group&&has(`${group}.${raw}`))return all(`${group}.${raw}`);
    const prop=property(field),option=prop?.options?.find(o=>o.value===raw);
    if(option)return locale==="ar"?option.label_ar:option.label_en;
    if(field==="lines"&&Array.isArray(raw))return raw.map(line=>Object.entries(line as Record<string,unknown>).map(([key,item])=>`${label(key)}: ${value(key,item,kind)}`).join(" · ")).join("\n");
    if(typeof raw==="string"&&ISO_DATE.test(raw))return raw.length>10?fmt.dateTime(raw):fmt.date(raw);
    if(Array.isArray(raw))return raw.map(item=>item&&typeof item==="object"&&`label_${locale}` in item?String(item[`label_${locale}`]):value(field,item,kind)).join("، ");
    if(typeof raw==="object"&&!isSpecRange(raw))return Object.entries(raw).map(([key,item])=>`${label(`${field}.${key}`)}: ${value(`${field}.${key}`,item,kind)}`).join(" · ");
    return formatSpecValue(raw);
  }
  function fieldLabel(change:Change){
    if(change.child_change==="added"&&change.subject_field)return `${value(change.subject_field,change.subject_value,change.subject_kind??entityType)} (${t("lineAdded")})`;
    if(change.line_change==="added"&&change.line!=null)return `${t("line",{number:change.line})} (${t("lineAdded")})`;
    if(change.subject_field)return `${value(change.subject_field,change.subject_value,change.subject_kind??entityType)} · ${label(change.field)}`;
    if(change.line==null)return label(change.field);
    const line=t("line",{number:change.line}),state=change.line_change==="added"?` (${t("lineAdded")})`:change.line_change==="removed"?` (${t("lineRemoved")})`:"";
    return `${line}${state} · ${label(change.field)}`;
  }
  /** One line per entry: which fields changed (at most five named), the values stay behind "Details". */
  function summary(changes:Change[]){
    const names=[...new Set(changes.map(fieldLabel))],comma=locale==="ar"?"، ":", ";
    return names.length>5?`${names.slice(0,5).join(comma)} ${t("moreFields",{count:names.length-5})}`:names.join(comma);
  }
  return <section className={s.panel} aria-label={t("title")}>
    <h2>{t("title")}</h2>{error?<p role="alert" className={s.error}>{t("loadFailed")}</p>:!data?<p role="status">{t("loading")}</p>:<>
      {!data.items.length&&<p>{t("empty")}</p>}
      <ol className={s.timeline}>{data.items.map(entry=>{
        const details=entry.details??{},related=details.related??{},kind=related.subject_kind??entityType;
        const earlier=entry.action==="earlier";
        const listed=isAddition(entry.action)?[]:brief(details.changes??(details.from_status?[{field:"status",old:details.from_status,new:details.to_status}]:details.old_start?[{field:"planned_start_date",old:details.old_start,new:details.new_start},{field:"planned_end_date",old:details.old_end,new:details.new_end}]:[]));
        const changes=listed,shown=listed.filter(change=>!isMarker(change));
        const eventKey=entry.action.replaceAll(".","_");
        const title=earlier?(details.label&&has(details.label)?all(details.label,details.values??{}):t("event")):words.has(`events.${eventKey}`)?words(`events.${eventKey}`):t("event");
        const actor=details.actor_label&&has(details.actor_label)?all(details.actor_label):entry.actor_name??t("system");
        const subject=related.subject_kind&&related.subject_name!=null?`${words.has(`subjects.${related.subject_kind}`)?words(`subjects.${related.subject_kind}`):t("subject")}: ${value("subject_name",related.subject_name,kind)}`:null;
        return <li key={entry.id}><strong>{title}</strong>
          <span className={s.muted}>{actor} · {fmt.dateTime(entry.created_at)}</span>
          {subject&&<span><bdi>{subject}</bdi></span>}
          {related.production_order_number!=null&&<span>{words.has("order")?words("order"):t("order")}: <bdi>{formatSpecValue(related.production_order_number)}</bdi></span>}
          {!!changes.length&&<p className={s.summary}>{t("changedFields",{fields:summary(changes)})}</p>}
          {!!shown.length&&<details className={s.details}><summary>{t("showDetails")}</summary><div className={s.tableWrap}><table className={s.table}><thead><tr><th>{t("field")}</th><th>{t("old")}</th><th>{t("new")}</th></tr></thead><tbody>{shown.map((change,index)=><tr key={`${change.field}-${change.line??""}-${index}`}><th>{fieldLabel(change)}</th><td className={s.value}><bdi dir={isSpecRange(change.old)?"ltr":"auto"}>{value(change.field,change.old,change.subject_kind??kind)}</bdi></td><td className={s.value}><bdi dir={isSpecRange(change.new)?"ltr":"auto"}>{value(change.field,change.new,change.subject_kind??kind)}</bdi></td></tr>)}</tbody></table></div></details>}
          {details.reason&&<p className={s.reason}>{t("reason")}: {details.reason}</p>}
        </li>;
      })}</ol>
      <Pagination page={page} pageSize={size} total={data.total} pages={data.pages} onPage={setPage} onPageSize={next=>{setSize(next);setPage(1);}}/>
    </>}
  </section>;
}
