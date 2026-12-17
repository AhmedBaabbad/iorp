"use client";
import {useState} from "react";
import {useTranslations} from "next-intl";
import {Dialog} from "@/components/ui/Dialog";
import {RecordHistory} from "./RecordHistory";

/** Reference records without a separate detail route expose history in-place. */
export function RecordHistoryButton({entityType,entityId,namespace,className}:{entityType:string;entityId:string;namespace:string;className?:string}){
  const [open,setOpen]=useState(false),t=useTranslations("common.recordHistory");
  return <><button type="button" className={className} onClick={()=>setOpen(true)}>{t("title")}</button>{open&&<Dialog title={t("title")} onClose={()=>setOpen(false)}><RecordHistory entityType={entityType} entityId={entityId} namespace={namespace}/></Dialog>}</>;
}
