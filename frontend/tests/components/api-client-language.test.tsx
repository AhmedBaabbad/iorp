import {afterEach,expect,it,vi} from "vitest";
import {apiClient} from "@/lib/api-client";

afterEach(()=>{vi.unstubAllGlobals();document.documentElement.lang="ar";});
it.each(["ar","en"])("apiClient sends the current %s language on each request",async locale=>{
  const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify({ok:true}),{status:200,headers:{"Content-Type":"application/json"}}));
  vi.stubGlobal("fetch",fetcher);
  document.documentElement.lang=locale;
  await apiClient("/example",{token:null,notify:false});
  expect((fetcher.mock.calls[0][1].headers as Headers).get("X-IORP-Language")).toBe(locale);
});
