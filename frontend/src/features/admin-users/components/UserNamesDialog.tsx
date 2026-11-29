"use client";
import {useState} from "react";
import {useTranslations} from "next-intl";
import {RecordDialog} from "@/components/ui/RecordDialog";
import {updateAdminUser} from "../api/admin-users-api";
import type {AdminUserDetail} from "../types";
import {getApiErrorMessage} from "@/lib/api-error-handler";

export function UserNamesDialog({user,onClose,onSaved}:{user:AdminUserDetail;onClose:()=>void;onSaved:(user:AdminUserDetail)=>void}){
  const t=useTranslations("administration.users"),messages=useTranslations("messages");
  const [ar,setAr]=useState(user.full_name),[en,setEn]=useState(user.full_name_en??""),[error,setError]=useState("");
  return <RecordDialog title={t("actions.editNames")} onClose={onClose} error={error} disabled={!ar.trim()||!en.trim()} onSave={async()=>{
    try{const result=await updateAdminUser(user.id,{full_name:ar.trim(),full_name_en:en.trim()});onSaved(result);return true;}
    catch(caught){setError(getApiErrorMessage(caught,messages));return false;}
  }}>
    <label>{t("fields.fullNameAr")}<input dir="rtl" value={ar} onChange={e=>setAr(e.target.value)} readOnly={user.is_organization_root} required maxLength={255}/></label>
    <label>{t("fields.fullNameEn")}<input dir="ltr" value={en} onChange={e=>setEn(e.target.value)} required maxLength={255}/></label>
  </RecordDialog>;
}
