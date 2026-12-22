"""Fictional browser smoke test; Google OAuth/Picker/Sheets calls are mocked. Serve repo on localhost and run this file with Playwright. No actual Google access."""
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
from playwright.sync_api import sync_playwright,expect
import json,openpyxl,os
ROOT=Path(__file__).resolve().parents[1]
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE'),headless=True,args=['--no-sandbox','--no-zygote','--no-proxy-server','--disable-gpu'])
 ctx=b.new_context(accept_downloads=True);page=ctx.new_page()
 page.on('pageerror',lambda e:print('PAGE ERROR',e,flush=True));page.set_default_timeout(20000)
 mode={'value':'ok'};calls=[]
 gis="""window.google=window.google||{};window.google.accounts={oauth2:{hasGrantedAllScopes:()=>true,initTokenClient:o=>({requestAccessToken:()=>setTimeout(()=>o.callback({access_token:'mock-test-only',expires_in:3600,scope:window.mockBroad?'https://www.googleapis.com/auth/spreadsheets.readonly '+o.scope:o.scope}),1)})}};"""
 picker="""window.google=window.google||{};window.gapi={load:(n,cb)=>setTimeout(cb,1)};
 class View{setFileIds(id){this.id=id;window.selectedFilter=id;return this}setMimeTypes(){return this}setMode(){return this}}
 class Builder{addView(v){this.view=v;return this}setAppId(id){window.projectNum=id;return this}setDeveloperKey(){return this}setOAuthToken(){return this}setOrigin(){return this}setTitle(){return this}setSelectableMimeTypes(){return this}setCallback(cb){this.cb=cb;return this}build(){return {setVisible:(yes)=>{if(yes)setTimeout(()=>this.cb({action:'picked',docs:[{id:window.mockWrong?'WRONG_ID_012345':this.view.id}]}),1)}}}}
 window.google.picker={DocsView:View,PickerBuilder:Builder,ViewId:{SPREADSHEETS:'spreadsheet'},DocsViewMode:{LIST:'list'},Action:{PICKED:'picked',CANCEL:'cancel'},Response:{DOCUMENTS:'docs'},Document:{ID:'id'}};"""
 page.route('https://accounts.google.com/gsi/client',lambda r:r.fulfill(status=200,content_type='application/javascript',body=gis))
 page.route('https://apis.google.com/js/api.js',lambda r:r.fulfill(status=200,content_type='application/javascript',body=picker))
 def api(r):
  calls.append(r.request.url)
  if '/values/' in r.request.url:
   from urllib.parse import unquote
   assert '/values/SUMMARY!A1:B3?' in unquote(r.request.url)
  if mode['value']=='denied':return r.fulfill(status=403,headers={'Access-Control-Allow-Origin':'*'},content_type='application/json',body='{}')
  body={'values':[['FL No.','GCASH #'],['FL01','09122222222'],['FL02','00123456789 /BDO']]} if '/values/' in r.request.url else {'properties':{'title':'FL Hub UAT - Fictional Payments'}}
  if mode['value']=='changed' and '/values/' in r.request.url:body['values'][1][1]='09122222223'
  if mode['value']=='wrongtitle' and '/values/' not in r.request.url:body['properties']['title']='Wrong fictional spreadsheet'
  r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*'},content_type='application/json',body=json.dumps(body))
 page.route('https://sheets.googleapis.com/**',api)
 page.goto(os.environ.get('FL_TEST_BASE','http://127.0.0.1:8832').rstrip('/')+'/sync-uat/')
 L=lambda s:page.locator('#'+s)
 expect(L('engineStatus')).to_contain_text('Reviewed fictional setup ready.',timeout=60000)
 L('client').fill('1234567890-mock-test.apps.googleusercontent.com');L('key').fill('AIzaMockTestOnlyFakeKey1234567890');L('sheet').fill('https://docs.google.com/spreadsheets/d/TEST_FIXTURE_FAKE_ID_00001/edit');L('testConfirm').check();L('rememberConfig').check();expect(L('generate')).to_be_disabled();L('rawFile').set_input_files(ROOT/'demo/DEMO_Payments.xlsx');expect(L('rawStatus')).to_contain_text('Only the exact supplied fictional raw file');expect(L('generate')).to_be_disabled();L('rawFile').set_input_files(ROOT/'demo/DEMO_Raw.xlsx');expect(L('rawStatus')).to_contain_text('Fictional raw file verified')
 print('PASS rejects substituted files, raw fixture upload required',flush=True)
 expect(L('generate')).to_be_enabled()
 page.evaluate('window.mockBroad=true');L('generate').click();expect(L('result')).to_contain_text('Unexpected broad Google permission');assert not calls
 print('PASS rejects broad scope before Picker or sheets query',flush=True)
 page.evaluate('window.mockBroad=false;window.mockWrong=true');L('generate').click();expect(L('result')).to_contain_text('does not match the expected fictional ID');assert not calls
 assert page.evaluate('window.selectedFilter')=='TEST_FIXTURE_FAKE_ID_00001';assert page.evaluate('window.projectNum')=='1234567890'
 print('PASS exact Picker file filter, mismatched selection withheld before any sheet reads',flush=True)
 page.evaluate('window.mockWrong=false');L('generate').click();expect(L('result')).to_contain_text('PASS',timeout=45000)
 with page.expect_download() as dl:L('exports').get_by_text('Download reconciled test ZIP').click()
 with ZipFile(dl.value.path()) as z:
  for f,amount in [('DRAFT_FL_2026-12_Week_2_GCash_Funding.xlsx',250),('DRAFT_FL_2026-12_Week_2_BDO_Funding.xlsx',100)]:
   sh=openpyxl.load_workbook(BytesIO(z.read(f)),read_only=True).active;assert sh.cell(sh.max_row,3).value==amount
 print('PASS mocked per-file OAuth and picker, PHP350 reconciliation',flush=True)
 mode['value']='wrongtitle';before=len(calls);L('generate').click();expect(L('result')).to_contain_text('Wrong fictional spreadsheet title');assert len(calls)==before+1;expect(L('exports').locator('button')).to_have_count(0);print('PASS wrong title stops before payment values retrieval',flush=True)
 mode['value']='changed';L('generate').click();expect(L('result')).to_contain_text('do not match the exact fictional fixture');expect(L('exports').locator('button')).to_have_count(0)
 print('PASS changed sheet data rejects and clears previous ZIP',flush=True)
 mode['value']='ok';page.reload();expect(L('engineStatus')).to_contain_text('Reviewed fictional setup ready.',timeout=60000);expect(L('client')).to_have_value('1234567890-mock-test.apps.googleusercontent.com');expect(L('key')).to_have_value('');expect(L('sheet')).to_have_value('TEST_FIXTURE_FAKE_ID_00001');expect(L('connectDetails')).not_to_have_attribute('open','');expect(L('generate')).to_be_disabled()
 cfg=page.evaluate("JSON.parse(localStorage.getItem('fl-hub-fictional-sync-v1'))");assert set(cfg)=={'schema','client','sheet'}
 L('rawFile').set_input_files(ROOT/'demo/DEMO_Raw.xlsx');expect(L('generate')).to_be_enabled()
 before=len(calls);L('generate').click();expect(L('result')).to_contain_text('PASS',timeout=45000);assert len(calls)==before+2;assert page.evaluate('window.selectedFilter') is None
 print('PASS remembered connection works after reload: only raw upload and fresh Google GETs; no Picker/key again',flush=True)
 mode['value']='denied';L('generate').click();expect(L('result')).to_contain_text('Re-connect the fictional sheet');expect(L('exports').locator('button')).to_have_count(0);expect(L('connectDetails')).to_have_attribute('open','');expect(L('generate')).to_be_disabled()
 assert page.evaluate("localStorage.getItem('fl-hub-fictional-sync-v1')") is None
 print('PASS revoked/denied grant stops run, removes remembered authorization, and withholds stale ZIP',flush=True)
 b.close()
