"use client";
import type {ReactNode} from "react";
import {useTranslations} from "next-intl";
import {Tabs} from "@/components/ui/Tabs";
import {RecordHistory} from "./RecordHistory";

/** Consistent history entry point for short-record and document detail screens. */
export function RecordHistoryTabs({entityType,entityId,namespace,children}:{entityType:string;entityId:string;namespace:string;children:ReactNode}){
  const t=useTranslations("common.recordHistory");
  if(!entityId)return <>{children}</>;
  return <Tabs label={t("title")} items={[
    {id:"data",label:t("data"),content:children},
    {id:"history",label:t("title"),lazy:true,content:<RecordHistory entityType={entityType} entityId={entityId} namespace={namespace}/>},
  ]}/>;
}
