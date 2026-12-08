import {changeControl} from "./record-test-helpers";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import {NextIntlClientProvider} from "next-intl";
import {useState} from "react";
import {afterEach,beforeAll,beforeEach,expect,it,vi} from "vitest";
import {loadMessages} from "@/i18n/messages";

const api=vi.hoisted(()=>({apiClient:vi.fn()}));
vi.mock("@/lib/api-client",async importOriginal=>({...(await importOriginal<object>()),apiClient:api.apiClient}));
vi.mock("next/navigation",()=>({usePathname:()=>"/quotes"}));

import {SortChoice} from "@/components/pagination/SortChoice";
import {refreshCatalog,useReferenceText} from "@/features/masterdata";
import type {ListSort} from "@/lib/pagination";

type Messages=Awaited<ReturnType<typeof loadMessages>>;
let ar:Messages;
beforeAll(async()=>{ar=await loadMessages("ar");});
beforeEach(()=>{window.localStorage.clear();api.apiClient.mockReset();});
afterEach(cleanup);
const ui=(node:React.ReactNode)=>render(<NextIntlClientProvider locale="ar" messages={ar} timeZone="UTC">{node}</NextIntlClientProvider>);

function Sorted({onSort}:{onSort:(v:ListSort)=>void}){
  const [sort,setSort]=useState<ListSort>("newest");
  return <SortChoice sort={sort} onSort={v=>{setSort(v);onSort(v);}}/>;
}

it("opens a list newest added first and offers the newest document date, remembered for the list",()=>{
  const onSort=vi.fn();
  ui(<Sorted onSort={onSort}/>);
  const choice=screen.getByLabelText("الترتيب") as HTMLSelectElement;
  expect(choice.value).toBe("الأحدث إضافةً");
  fireEvent.click(choice);
  expect(screen.getByRole("option",{name:"الأحدث إضافةً"})).toBeTruthy();
  changeControl(choice,{target:{value:"date"}});
  expect(onSort).toHaveBeenLastCalledWith("date");
  cleanup();
  const again=vi.fn();
  ui(<Sorted onSort={again}/>);
  expect(again).toHaveBeenCalledWith("date");  // the same list opens the way it was left
});

function Reason({stored}:{stored:string|null}){const name=useReferenceText("downtime_reason");return <p>{name(stored)}</p>;}

it("shows a reason kept by its English name in the screen's language",async()=>{
  api.apiClient.mockImplementation(async(path:string)=>path.startsWith("/masterdata/lists")?[
    {id:"1",list:"downtime_reason",key:"power_cut",name_ar:"انقطاع الكهرباء",name_en:"Power cut",parent_key:null,active:true,sort_order:1}]:[]);
  await refreshCatalog();
  ui(<><Reason stored="Power cut"/><Reason stored="Typed by hand"/><Reason stored={null}/></>);
  await waitFor(()=>expect(screen.getByText("انقطاع الكهرباء")).toBeTruthy());
  expect(screen.queryByText("Power cut")).toBeNull();
  expect(screen.getByText("Typed by hand")).toBeTruthy();  // not from the list: shown as written
  expect(screen.getByText("—")).toBeTruthy();
});
