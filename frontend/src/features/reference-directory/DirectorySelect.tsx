"use client";
import { RecordCombobox } from "@/components/ui/RecordCombobox";
import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { apiClient } from "@/lib/api-client";
import { usePermission } from "@/features/auth/permission-hooks";
import { Combobox } from "@/components/ui/Combobox";
import { DirectorySelect, type Option } from "./RecordSelect";
import { QuickDriverDialog } from "./QuickDriverDialog";
import s from "@/features/production-demands/demands.module.css";
export { DirectorySelect, type Option } from "./RecordSelect";
export type TransportValues={driver_id?:string|null;vehicle_id?:string|null;carrier_id?:string|null;driver_affiliation?:string|null};
export type TransportKind="driver"|"vehicle"|"carrier";
export function DriverAffiliation({value}:{value?:string|null}){
  const t=useTranslations("directory");return <span>{t(value==="internal"?"internalDriver":value==="external"?"externalDriver":"unclassified")}</span>;
}
const OTHER="__other";

/** Who carries the goods (SHIP-PR1b): choosing a driver brings his vehicle at once (plate and type); a driver with several
 * vehicles shows them in a list, and any other vehicle of the directory can still be chosen and linked to him. */
export function TransportSelection({value,onChange,carrier=false,onRecord}:{
  value:TransportValues;onChange:(value:TransportValues)=>void;carrier?:boolean;onRecord?:(kind:TransportKind,row?:Option)=>void;
}){
  const t=useTranslations("directory"),canWrite=usePermission("shipping:directory:write");
  const canCreateShipment=usePermission("shipping:shipments:create"),canUpdateShipment=usePermission("shipping:shipments:update");
  const canCreateReceipt=usePermission("procurement:receipts:create"),canUpdateReceipt=usePermission("procurement:receipts:update");
  const canQuick=canCreateShipment||canUpdateShipment||canCreateReceipt||canUpdateReceipt;
  const [quick,setQuick]=useState(false),[selected,setSelected]=useState<Option|null>(null),[other,setOther]=useState(false);
  const [linking,setLinking]=useState(false),[linkError,setLinkError]=useState("");
  useEffect(()=>{let live=true;if(!value.driver_id){setSelected(null);return;}
    apiClient<Option[]>(`/shipping/directory/drivers/options?selected_id=${encodeURIComponent(value.driver_id)}`)
      .then(rows=>{if(live)setSelected(old=>old&&old.id===value.driver_id&&old.vehicles?old:rows.find(row=>row.id===value.driver_id)??null);}).catch(()=>{});
    return()=>{live=false;};},[value.driver_id]);
  const own=selected?.vehicles??[];
  const ownChosen=own.find(item=>item.id===value.vehicle_id);
  function choose(row:Option){
    setQuick(false);setOther(false);setLinkError("");
    if(row.id===value.driver_id){setSelected(row);return;}
    setSelected(row);onRecord?.("driver",row);
    const vehicles=row.vehicles??[];
    const vehicle=vehicles.find(item=>item.id===row.default_vehicle_id)??vehicles[0];
    // A new driver brings his own vehicle; a driver without one keeps the vehicle already chosen.
    // A driver given without his list (an older answer) still fills an empty vehicle with his default one.
    const fallback=!vehicle&&!value.vehicle_id&&row.default_vehicle_id?row.default_vehicle_id:null;
    onChange({...value,driver_id:row.id,driver_affiliation:row.affiliation??"external",vehicle_id:vehicle?vehicle.id:fallback??value.vehicle_id??null});
    if(vehicle)onRecord?.("vehicle",vehicle);
    else if(fallback)void apiClient<Option[]>(`/shipping/directory/vehicles/options?selected_id=${encodeURIComponent(fallback)}`)
      .then(rows=>{const found=rows.find(item=>item.id===fallback);if(found)onRecord?.("vehicle",found);}).catch(()=>{});
  }
  function chooseVehicle(id:string|null,row?:Option){
    if((id||null)===(value.vehicle_id??null))return;
    onRecord?.("vehicle",row);onChange({...value,vehicle_id:id||null});setLinkError("");
  }
  async function link(){
    if(!value.driver_id||!value.vehicle_id||linking)return;
    setLinking(true);setLinkError("");
    try{
      const driver=await apiClient<Option>(`/shipping/directory/drivers/${value.driver_id}/vehicles/${value.vehicle_id}`,{method:"POST"});
      setSelected(old=>old?{...old,vehicles:driver.vehicles,default_vehicle_id:driver.default_vehicle_id}:old);setOther(false);
    }catch{setLinkError(t("linkVehicleFailed"));}
    finally{setLinking(false);}
  }
  const now=new Date(),today=`${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,"0")}-${String(now.getDate()).padStart(2,"0")}`;
  const ownList=!carrier&&own.length>1;
  const anyVehicle=carrier||!ownList||other||(Boolean(value.vehicle_id)&&!ownChosen);
  const canLink=!carrier&&Boolean(value.driver_id&&value.vehicle_id&&selected&&!ownChosen)&&(canWrite||canQuick);
  return <div className={s.grid}>
    {carrier?<DirectorySelect manual path="/shipping/directory/carriers/options" label={t("savedCarrier")} value={value.carrier_id}
      onChange={(id,row)=>{if((id||null)===(value.carrier_id??null))return;onRecord?.("carrier",row);onChange({...value,carrier_id:id||null});}}/>:<>
      <DirectorySelect manual path="/shipping/directory/drivers/options" label={t("savedDriver")} value={value.driver_id}
        onChange={(id,row)=>{if(row)choose(row);else{setSelected(null);setOther(false);onRecord?.("driver");onChange({...value,driver_id:id||null});}}}/>
      {canQuick&&<div><button className={s.button} type="button" onClick={()=>setQuick(true)}>{t("addDriver")}</button></div>}
      {selected?.license_expiry&&selected.license_expiry<today&&<p role="status" className={s.error}>{t("licenseExpired")}</p>}
      {quick&&<QuickDriverDialog onClose={()=>setQuick(false)} onSelect={choose}/>}
      {!value.driver_id&&<label className={s.field}>{t("driverAffiliation")}<RecordCombobox aria-label={t("driverAffiliation")} value={value.driver_affiliation??""} onChange={selectedValue => onChange({...value,driver_affiliation:selectedValue||null})}>
        <option value="">{t("chooseAffiliation")}</option><option value="internal">{t("internal")}</option><option value="external">{t("external")}</option>
      </RecordCombobox></label>}
    </>}
    {ownList&&<Combobox label={t("driverVehicle")} value={ownChosen&&!other?ownChosen.id:OTHER}
      options={[...own.map(item=>({...item,name:item.plate??item.name,detail:item.id===selected?.default_vehicle_id?t("defaultVehicle"):""})),{id:OTHER,name:t("otherVehicle")}]}
      onChange={id=>{if(id===OTHER||!id){setOther(true);return;}setOther(false);chooseVehicle(id,own.find(item=>item.id===id));}}/>}
    {anyVehicle&&<DirectorySelect manual path="/shipping/directory/vehicles/options" label={t(ownList?"otherVehicle":"savedVehicle")} value={value.vehicle_id}
      onChange={(id,row)=>chooseVehicle(id||null,row)}/>}
    {canLink&&<div><button type="button" className={s.button} disabled={linking} onClick={()=>void link()}>{t("linkVehicle")}</button>
      {linkError&&<p role="alert" className={s.error}>{linkError}</p>}</div>}
  </div>;
}
