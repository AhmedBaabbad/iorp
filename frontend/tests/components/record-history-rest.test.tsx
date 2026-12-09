import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import {NextIntlClientProvider} from "next-intl";
import {afterEach,beforeAll,beforeEach,expect,it,vi} from "vitest";
import {loadMessages} from "@/i18n/messages";
import {RecordHistoryTabs} from "@/components/RecordHistoryTabs";

const api=vi.hoisted(()=>({history:vi.fn()}));
vi.mock("@/hooks/useFormatter",()=>({useFormatter:()=>({dateTime:(v:string)=>v,date:(v:string)=>v})}));
vi.mock("@/lib/api-client",()=>({apiClient:api.history}));
vi.mock("@/features/masterdata",()=>({useListName:()=>(key?:string|null)=>key??"—",useProducts:()=>[]}));
let messages:Awaited<ReturnType<typeof loadMessages>>;
beforeAll(async()=>{messages=await loadMessages("ar");});
beforeEach(()=>{vi.clearAllMocks();window.history.replaceState(null,"","/");});
afterEach(cleanup);

it.each([
  ["shipping","shipment"],["quality","quality_check"],["procurement","purchase_order"],
  ["masterdata","masterdata_product"],["production","production_run"],["workforce","workforce_member"],
])("%s detail history shows Arabic labels and a named person",async(namespace,entity)=>{
  api.history.mockResolvedValue({total:1,pages:1,items:[{id:"event",action:`${entity}.updated`,actor_name:"أحمد",
    created_at:"2026-11-29T10:00:00Z",details:{schema_version:1,changes:[{field:"notes",old:"قبل",new:"بعد"},
      {field:"owner_user_id",old:null,new:{user_id:"not-displayed",name:"سارة"}}],related:{}}}]});
  const {container}=render(<NextIntlClientProvider locale="ar" messages={messages} timeZone="UTC"><RecordHistoryTabs entityType={entity} entityId="record" namespace={`${namespace}.recordHistory`}><p>بيانات</p></RecordHistoryTabs></NextIntlClientProvider>);
  expect(api.history).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("tab",{name:"السجل"}));
  expect(await screen.findByText("تعديل السجل")).toBeTruthy();
  expect(screen.getByText("سارة")).toBeTruthy();
  expect(container.textContent).toContain("الملاحظات");
  expect(container.textContent).not.toContain("not-displayed");
  expect(container.textContent).not.toContain("owner_user_id");
  expect(new URL(window.location.href).searchParams.get("tab")).toBe("history");
});
