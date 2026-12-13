vi.mock("next/navigation",async()=> (await import("./list-navigation")).listNavigation);
import {changeControl,findRecordOption} from "./record-test-helpers";
import { cleanup,fireEvent,render,screen,waitFor,within } from '@testing-library/react';
import { useState } from 'react';
import { afterEach,beforeEach,expect,it,vi } from 'vitest';
const mocks=vi.hoisted(()=>({api:vi.fn(),allowed:true}));
vi.mock('@/lib/api-client',()=>({apiClient:mocks.api}));
vi.mock('next-intl',async()=>{
  const dict=(await import('@/i18n/locales/en/directory.json')).default;
  const get=(key:string):unknown=>key.split('.').reduce<unknown>((o,k)=>(o as Record<string,unknown>)?.[k],dict);
  const translate=Object.assign((key:string)=>String(get(key)??key),{has:(key:string)=>typeof get(key)==='string'});
  const common=(key:string)=>key==='actions.close'?'Close':key;
  return {useLocale:()=> 'en',useTranslations:(namespace:string)=>namespace==='directory'?translate:common};
});
vi.mock('@/features/auth/permission-hooks',()=>({usePermission:()=>mocks.allowed}));
vi.mock('@/features/masterdata',()=>({ListSelect:()=>null,useListName:()=>(key:string|null|undefined)=>key??'—'}));
import { TransportSelection,type TransportValues,DriverAffiliation } from '@/features/reference-directory/DirectorySelect';
import { DirectoryPanel } from '@/features/reference-directory/DirectoryPanel';
import { ReferenceTextSelect } from '@/features/reference-directory/ReferenceTextSelect';
afterEach(cleanup);
beforeEach(()=>{mocks.api.mockReset();mocks.allowed=true;mocks.api.mockResolvedValue([]);});
function Form({initial={}}:{initial?:TransportValues}){const [v,set]=useState<TransportValues>(initial);return <><TransportSelection value={v} onChange={set}/><output>{JSON.stringify(v)}</output></>;}

it('allows internal one-off entry without creating a driver or user account',async()=>{
  render(<Form/>);
  changeControl(screen.getByLabelText('Driver affiliation'),{target:{value:'internal'}});
  expect(screen.getByText(/Add internal drivers from the transport directory/)).toBeTruthy();
  await waitFor(()=>expect(mocks.api.mock.calls.some(([url])=>url.includes('affiliation=internal'))).toBe(true));
  expect(mocks.api.mock.calls.every(([,options])=>!options?.method)).toBe(true);
});

it('filters saved drivers after the affiliation control and displays their phone and ID',async()=>{
  mocks.api.mockImplementation((path:string)=>Promise.resolve(path.includes('/drivers/')?[{id:'d1',name:'Driver',affiliation:'external',phone:'0550011223',identity_no:'DR-ID'}]:[]));
  render(<Form/>);
  expect(screen.getAllByRole('combobox').slice(0,2)).toEqual([
    screen.getByRole('combobox',{name:'Driver affiliation'}),screen.getByRole('combobox',{name:'Saved driver'}),
  ]);
  fireEvent.click(screen.getByRole('combobox',{name:'Saved driver'}));
  fireEvent.click(await findRecordOption(/Driver.*External/));
  expect(screen.getAllByRole('combobox',{name:'Driver affiliation'})).toHaveLength(1);
  expect(mocks.api.mock.calls.some(([url])=>url.includes('affiliation=external'))).toBe(true);
  expect(screen.getByText('0550011223')).toBeTruthy();
  expect(screen.getByText('DR-ID')).toBeTruthy();
  expect(screen.getByRole('status').textContent).toContain('"driver_id":"d1"');
  changeControl(screen.getByLabelText('Driver affiliation'),{target:{value:'internal'}});
  expect(screen.getByText(/"driver_id":null/)).toBeTruthy();
});

it('asks no affiliation for a customer pickup and lists external drivers only',async()=>{
  render(<TransportSelection value={{driver_affiliation:'internal'}} onChange={()=>{}} externalOnly/>);
  expect(screen.queryByRole('combobox',{name:'Driver affiliation'})).toBeNull();
  await waitFor(()=>expect(mocks.api.mock.calls.some(([url])=>url.includes('affiliation=external'))).toBe(true));
  expect(mocks.api.mock.calls.some(([url])=>url.includes('affiliation=internal'))).toBe(false);
});

it('keeps legacy classification honest',()=>{
  render(<DriverAffiliation/>);
  expect(screen.getByText('Unclassified — legacy record')).toBeTruthy();
});

it('keeps document snapshot fields when the same saved driver is selected again',async()=>{
  mocks.api.mockImplementation((path:string)=>Promise.resolve(path.includes('/drivers/options')?[{id:'same',name:'Current name',affiliation:'external'}]:[]));
  const copy=vi.fn(),change=vi.fn();
  render(<TransportSelection value={{driver_id:'same'}} onChange={change} onRecord={copy}/>);
  fireEvent.click(screen.getByRole('combobox',{name:'Saved driver'}));
  fireEvent.click(await findRecordOption(/Current name/));
  expect(copy).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:/Enter manually for this transaction/}));
  expect(copy).toHaveBeenCalledWith('driver');
});

it('updates a directory record with version and without organization or audit fields',async()=>{
  mocks.api.mockImplementation((_path:string,options?:{method?:string})=>Promise.resolve(options?{}:{items:[{id:'c1',name:'Carrier',active:true,version:3,organization_id:'must-not-send'}],pages:1}));
  render(<DirectoryPanel path="/shipping/directory/carriers" kind="carriers" writePermission="shipping:directory:write"/>);
  fireEvent.click(await screen.findByRole('button',{name:'Edit'}));
  fireEvent.click(screen.getByLabelText('Active'));
  fireEvent.click(screen.getByRole('button',{name:'Save'}));
  await waitFor(()=>expect(mocks.api.mock.calls.some(([,o])=>o?.method==='PUT')).toBe(true));
  const [,options]=mocks.api.mock.calls.find(([,o])=>o?.method==='PUT')!;
  expect(options.body).toMatchObject({name:'Carrier',active:false,version:3});
  expect(options.body).not.toHaveProperty('organization_id');
});

it('does not show write actions without permission',async()=>{
  mocks.allowed=false;render(<DirectoryPanel path="/contacts" kind="contacts" writePermission="commercial:customers:update"/>);
  await waitFor(()=>expect(mocks.api).toHaveBeenCalled());
  expect(screen.queryByRole('button',{name:'Add'})).toBeNull();
});

it('keeps saved method text when the reference catalog is renamed',async()=>{
  mocks.api.mockResolvedValue([{id:'m1',name_en:'New method',name_ar:'طريقة جديدة',active:true}]);
  render(<ReferenceTextSelect list="test_method" value="Old method" onChange={()=>{}} ariaLabel="Method"/>);
  await findRecordOption('Old method');
  fireEvent.blur(screen.getByLabelText('Method'));
  expect((screen.getByLabelText('Method') as HTMLSelectElement).value).toBe('Old method');
});


it('adds an external driver quickly and selects the default vehicle',async()=>{
  mocks.api.mockImplementation((path:string,options?:{method?:string})=>Promise.resolve(options?.method==='POST'
    ?{id:'quick1',name:'New driver',affiliation:'external',default_vehicle_id:'v1'}:[]));
  render(<Form/>);
  fireEvent.click(screen.getByRole('button',{name:'+ New driver'}));
  changeControl(screen.getByLabelText('Name'),{target:{value:'New driver'}});
  changeControl(screen.getByLabelText('National ID / Iqama'),{target:{value:'N1'}});
  fireEvent.click(screen.getByRole('button',{name:'Save and select'}));
  await waitFor(()=>expect(screen.getByRole('status').textContent).toContain('"driver_id":"quick1"'));
  expect(screen.getByRole('status').textContent).toContain('"vehicle_id":"v1"');
  const [path,options]=mocks.api.mock.calls.find(([,o])=>o?.method==='POST')!;
  expect(path).toBe('/shipping/directory/drivers/quick');
  expect(options.body).toMatchObject({name:'New driver',identity_no:'N1',affiliation:'external'});
});

it('autofills only an empty vehicle and warns about expired licenses without blocking selection',async()=>{
  mocks.api.mockImplementation((path:string)=>Promise.resolve(path.includes('/drivers/')
    ?[{id:'d1',name:'Expired driver',affiliation:'external',default_vehicle_id:'suggested',license_expiry:'2000-01-01'}]:[]));
  render(<Form initial={{vehicle_id:'chosen'}}/>);
  fireEvent.click(screen.getByRole('combobox',{name:'Saved driver'}));
  fireEvent.click(await findRecordOption(/Expired driver.*External/));
  expect(screen.getByText('Driver license expired')).toBeTruthy();
  expect(screen.getByText(/"vehicle_id":"chosen"/)).toBeTruthy();
});

it('offers to select the existing driver after a duplicate identity response',async()=>{
  mocks.api.mockImplementation((path:string,options?:{method?:string})=>options?.method==='POST'
    ?Promise.reject({status:409,details:{detail:{code:'DRIVER_IDENTITY_EXISTS',existing_driver_id:'existing'}}})
    :Promise.resolve(path.includes('/drivers/')?[{id:'existing',name:'Existing driver',affiliation:'external'}]:[]));
  render(<Form/>);
  fireEvent.click(screen.getByRole('button',{name:'+ New driver'}));
  changeControl(screen.getByLabelText('Name'),{target:{value:'Duplicate'}});
  changeControl(screen.getByLabelText('National ID / Iqama'),{target:{value:'N1'}});
  fireEvent.click(screen.getByRole('button',{name:'Save and select'}));
  expect(await screen.findByText('This driver is already registered')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Select it'}));
  await waitFor(()=>expect(screen.getByRole('status').textContent).toContain('"driver_id":"existing"'));
  expect(mocks.api.mock.calls.filter(([,o])=>o?.method==='POST')).toHaveLength(1);
});


it('shows the employee summary, warns about missing data, and omits personal fields on save',async()=>{
  mocks.api.mockImplementation((path:string, options?:{method?:string})=>Promise.resolve(options?{}:path.includes('/drivers?')?{items:[{
    id:'internal',name:'Canonical employee',phone:'0551234567',email:'employee@example.com',identity_no:null,
    affiliation:'internal',workforce_member_id:'w1',active:true,version:1}],pages:1}:[]));
  render(<DirectoryPanel path="/shipping/directory/drivers" kind="drivers" writePermission="shipping:directory:write"/>);
  fireEvent.click(await screen.findByRole('button',{name:'Edit'}));
  const dialog = within(screen.getByRole('dialog'));
  expect(dialog.queryByRole('textbox',{name:'Phone'})).toBeNull();
  expect(dialog.getByText('Canonical employee')).toBeTruthy();
  expect(dialog.getByText('0551234567')).toBeTruthy();
  expect(dialog.getByText('The employee record has no identity number.')).toBeTruthy();
  expect(dialog.getByRole('link',{name:'Open employee record'}).getAttribute('target')).toBe('_blank');
  fireEvent.click(dialog.getByRole('button',{name:'Save'}));
  await waitFor(()=>expect(mocks.api.mock.calls.some(([,o])=>o?.method==='PUT')).toBe(true));
  const [,options]=mocks.api.mock.calls.find(([,o])=>o?.method==='PUT')!;
  expect(options.body).toMatchObject({affiliation:'internal',workforce_member_id:'w1'});
  for (const field of ['name','phone','email','identity_no']) expect(options.body).not.toHaveProperty(field);
});
