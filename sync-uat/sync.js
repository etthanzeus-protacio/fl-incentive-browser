'use strict';
(() => {
 const $=id=>document.getElementById(id);
 const SCOPE='https://www.googleapis.com/auth/drive.file';
 const TITLE='FL Hub UAT - Fictional Payments';
 const ROWS=[['FL No.','GCASH #'],['FL01','09122222222'],['FL02','00123456789 /BDO']];
 const ENC=new TextEncoder();
 const RAW_SHA='957c727b0c62c19502f71660e9e44dea1db5e80ed3f977318f1d1e2a1d1abac4';
 const CONFIG='fl-hub-fictional-sync-v1';
 let verifiedConfig=null,checkingRaw=false;
 let worker,seq=0,waiters=new Map(),profile=null,raw=null,ready=false,busy=false,token=null,expires=0,issuedClient=null,selectedId=null,pickerReady=false;
 const text=(id,msg,css)=>{const node=$(id);node.textContent=msg;if(css)node.className=css;};
 function clearResult(){ $('exports').replaceChildren();text('result','No filing package available.','empty'); }
 function clearAccess(){token=null;expires=0;issuedClient=null;selectedId=null;}
 function pinned(c,id){return verifiedConfig?.client===c&&verifiedConfig?.sheet===id;}
 function forgetConfig(){verifiedConfig=null;try{localStorage.removeItem(CONFIG)}catch{}}
 function sheetId(s){
  s=s.trim();
  if(s.startsWith('https://')){const u=new URL(s);if(u.hostname!=='docs.google.com'||u.port||u.username||u.password)throw Error('Use the fictional Google Sheets URL.');s=u.pathname.match(/^\/spreadsheets\/d\/([\w-]+)(?:\/|$)/)?.[1]||'';}
  if(!/^[A-Za-z0-9_-]{15,180}$/.test(s))throw Error('Enter the fictional spreadsheet ID or Google Sheets URL.');
  return s;
 }
 function clientId(){const c=$('client').value.trim();if(!/^\d+-[\w-]+\.apps\.googleusercontent\.com$/.test(c))throw Error('Enter a Web application client ID (not the secret).');return c;}
 function pickerKey(){const k=$('key').value.trim();if(!/^AIza[\w-]{20,80}$/.test(k))throw Error('Enter your restricted Google Picker API key.');return k;}
 function controls(){
  $('client').disabled=$('key').disabled=$('sheet').disabled=$('testConfirm').disabled=$('rememberConfig').disabled=busy;
  $('rawFile').disabled=busy||checkingRaw;
  let valid=false;
  try{const c=clientId(),id=sheetId($('sheet').value);if(pinned(c,id)||selectedId===id)valid=true;else{pickerKey();valid=pickerReady}}catch{}
  $('generate').disabled=!ready||busy||checkingRaw||!raw||!valid||!$('testConfirm').checked;
  $('disconnect').disabled=busy||!token;$('forgetConfig').disabled=busy;
 }
 function loadConfig(){
  try{
   const v=JSON.parse(localStorage.getItem(CONFIG)||'null');
   if(v&&v.schema===1&&typeof v.client==='string'&&typeof v.sheet==='string'){
    $('client').value=v.client;$('sheet').value=v.sheet;
    if(clientId()===v.client&&sheetId(v.sheet)===v.sheet){verifiedConfig={client:v.client,sheet:v.sheet};$('rememberConfig').checked=true;$('connectDetails').open=false;$('testConfirm').checked=true;text('authStatus','Remembered fictional connection. Sign in if prompted; no payment rows or token were saved.','sub');return}
   }
  }catch{}
  forgetConfig();$('connectDetails').open=true;
 }
 for(const id of ['client','key','sheet','testConfirm']){
  $(id).addEventListener('input',()=>{if(id==='client'||id==='sheet')$('testConfirm').checked=false;clearAccess();clearResult();controls()});
 }
 $('rememberConfig').onchange=()=>{if(!$('rememberConfig').checked)forgetConfig();controls()};
 $('forgetConfig').onclick=()=>{forgetConfig();clearAccess();$('client').value=$('key').value=$('sheet').value='';$('rememberConfig').checked=$('testConfirm').checked=false;$('connectDetails').open=true;clearResult();text('authStatus','Saved fictional connection forgotten. Re-enter settings to connect.','sub');controls()};
 $('disconnect').onclick=()=>{clearAccess();clearResult();text('authStatus','Local token cleared. To revoke consent, use Google Account third-party connections.','sub');controls()};
 $('rawFile').onchange=async()=>{
  clearResult();raw=null;checkingRaw=true;controls();
  try{
   const f=$('rawFile').files[0];if(!f)throw Error('Select the exact fictional DEMO_Raw.xlsx fixture.');
   if(f.size>100000)throw Error('Only the supplied fictional raw file is accepted.');
   const bytes=new Uint8Array(await f.arrayBuffer());
   const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
   if(hash!==RAW_SHA)throw Error('Only the exact supplied fictional raw file is accepted. Actual queries are not supported on this test page.');
   raw=bytes;text('rawStatus','Fictional raw file verified · December 2026 · Week 2.','status');
  }catch(e){text('rawStatus',e.message,'status error');$('rawFile').value=''}
  finally{checkingRaw=false;controls()}
 };
 async function requestAsset(path){
  const r=await fetch(path,{credentials:'same-origin',cache:'no-cache'});if(!r.ok)throw Error('A fictional application asset is missing.');return new Uint8Array(await r.arrayBuffer());
 }
 function call(command,meta={},bytes=new Uint8Array()){
  return new Promise((resolve,reject)=>{
   const id=++seq;waiters.set(id,{resolve,reject});
   const buf=bytes.slice().buffer;worker.postMessage({id,command,meta,buffer:buf},[buf]);
  });
 }
 function paymentCSV(rows){
  if(!Array.isArray(rows)||rows.length!==ROWS.length||rows.some((r,i)=>!Array.isArray(r)||r.length!==2||r.some((v,j)=>typeof v!=='string'||v!==ROWS[i][j])))throw Error('The returned rows do not match the exact fictional fixture. Use plain text and restore the three sample rows. No filing package generated.');
  return ENC.encode(rows.map(r=>r.map(x=>'"'+x.replaceAll('"','""')+'"').join(',')).join('\n')+'\n');
 }
 function authorize(c){
  if(token&&issuedClient===c&&Date.now()<expires-30000)return Promise.resolve(token);
  clearAccess();
  const g=window.google?.accounts?.oauth2;
  if(!g?.initTokenClient)throw Error('Google sign-in did not load. Refresh this page and check the browser connection.');
  return new Promise((resolve,reject)=>{
   let done=false;const end=(err,value)=>{if(done)return;done=true;clearTimeout(timer);err?reject(err):resolve(value)};
   const timer=setTimeout(()=>end(Error('Google sign-in did not complete. Try again.')),180000);
   try{
    const client=g.initTokenClient({
     client_id:c,scope:SCOPE,include_granted_scopes:false,
     callback:r=>{
      if(done)return;
      if(r.error||!r.access_token||!g.hasGrantedAllScopes(r,SCOPE)){end(Error('Google did not grant the per-file scope. Check that drive.file is enabled.'));return}
      const granted=String(r.scope||'').split(/\s+/);if(granted.some(v=>v&&v!==SCOPE)||!granted.includes(SCOPE)){end(Error('Unexpected broad Google permission was granted. Revoke the old app authorization and retry only the file-specific scope.'));return}
      token=r.access_token;issuedClient=c;expires=Date.now()+Math.min(Number(r.expires_in)||3600,3600)*1000;end(null,token);
     },
     error_callback:()=>end(Error('Google sign-in popup could not complete. Allow the Google popup and try again.'))
    });
    client.requestAccessToken({prompt:verifiedConfig?.client===c?'':'select_account',include_granted_scopes:false});
   }catch{end(Error('Google sign-in could not start. Check the Web client ID and authorised JavaScript origin.'))}
  });
 }
 function loadPicker(){
  const deadline=Date.now()+20000;
  const start=()=>{
   if(window.gapi?.load){try{window.gapi.load('picker',()=>{pickerReady=!!window.google?.picker?.PickerBuilder;controls();if(!pickerReady)text('authStatus','Google Picker could not load; refresh the page.','status error')});}catch{ text('authStatus','Google Picker library could not initialize.','status error');}return}
   if(Date.now()<deadline)setTimeout(start,150);else text('authStatus','Google Picker library did not load. Refresh and retry.','status error');
  };start()
 }
 function chooseFile(id,c,k,access){
  if(selectedId===id)return Promise.resolve(id);
  const p=window.google?.picker;
  if(!pickerReady||!p?.PickerBuilder)throw Error('Google Picker is not ready. Refresh the page.');
  return new Promise((resolve,reject)=>{
   let done=false,picker;
   const finish=(err,val)=>{if(done)return;done=true;clearTimeout(timer);if(err){try{picker?.setVisible(false)}catch{}reject(err)}else resolve(val)};
   const timer=setTimeout(()=>finish(Error('File picker timed out. Try again.')),180000);
   try{
    const sp='application/vnd.google-apps.spreadsheet';
    const view=new p.DocsView(p.ViewId.SPREADSHEETS).setFileIds(id).setMimeTypes(sp).setMode(p.DocsViewMode.LIST);
    picker=new p.PickerBuilder().addView(view).setAppId(c.split('-')[0]).setDeveloperKey(k).setOAuthToken(access).setOrigin(location.origin).setTitle('Choose the fictional UAT payment spreadsheet only').setSelectableMimeTypes(sp).setCallback(data=>{
     if(data.action===p.Action.CANCEL){finish(Error('File selection canceled. No data retrieved.'));return}
     if(data.action!==p.Action.PICKED)return;
     const docs=data[p.Response.DOCUMENTS]||[];
     if(docs.length!==1||docs[0][p.Document.ID]!==id){clearAccess();finish(Error('The chosen document does not match the expected fictional ID. No sheet data retrieved. Revoke app access if you selected a real file.'));return}
     selectedId=id;finish(null,id);
    }).build();
    picker.setVisible(true);
   }catch{finish(Error('Google Picker could not open. Check the API key restrictions and enabled APIs.'))}
  });
 }
 async function googleJSON(url,access){
  const ac=new AbortController();const timer=setTimeout(()=>ac.abort(),20000);
  try{
   const r=await fetch(url,{headers:{Authorization:'Bearer '+access},credentials:'omit',cache:'no-store',signal:ac.signal,redirect:'error',referrerPolicy:'no-referrer'});
   if(!r.ok){
    if(r.status===401)clearAccess();
    if(r.status===403){const e=Error('Google denied access. Check the Picker selection, Sheets API, test user and file-specific scope.');e.status=403;throw e;}
    if(r.status===404)throw Error('Fictional sheet not found. Verify the ID and test account.');
    throw Error('Google Sheets retrieval failed. No filing package generated.');
   }
   return await r.json();
  }catch(e){if(e.name==='AbortError')throw Error('Google Sheets retrieval timed out. Retry.');if(e instanceof TypeError)throw Error('Google Sheets connection failed. No filing package generated.');throw e}
  finally{clearTimeout(timer)}
 }
 async function verifyTitle(id,access){
  const base='https://sheets.googleapis.com/v4/spreadsheets/'+encodeURIComponent(id);
  const metadata=await googleJSON(base+'?fields=properties%28title%29',access);
  if(metadata?.properties?.title!==TITLE)throw Error('Wrong fictional spreadsheet title. No payment rows retrieved.');
  return base;
 }
 async function retrieveSheet(base,access){
  const values=await googleJSON(base+'/values/'+encodeURIComponent('SUMMARY!A1:B3')+'?valueRenderOption=UNFORMATTED_VALUE',access);
  return paymentCSV(values.values);
 }
 function showResult(r){
  const d=r.draft;const bundle=r.downloads.find(x=>x.name.endsWith('_Supporting_Documents.zip'));
  if(d.blockers||Number(d.draft_total)!==350||Number(d.funding_total)!==350||Number(d.positive_records)!==2||Number(d.channels.GCash.amount)!==250||Number(d.channels.BDO.amount)!==100||!bundle)throw Error('The fictional reconciliation failed. No filing package offered.');
  const result=$('result');result.replaceChildren();result.className='';
  const metrics=document.createElement('div');metrics.className='metrics';
  for(const [label,value] of [['Draft total','₱350.00'],['Payable transactions','2'],['GCash','₱250.00'],['BDO','₱100.00']]){
   const card=document.createElement('div');card.className='metric';
   const a=document.createElement('small');a.textContent=label;const b=document.createElement('b');b.textContent=value;card.append(a,b);metrics.append(card);
  }
  result.append(metrics);const ok=document.createElement('p');ok.className='status';ok.textContent='PASS — Google fixture retrieved, calculation reconciled. Fictional drafts only.';result.append(ok);
  const dl=document.createElement('button');dl.className='primary';dl.textContent='Download reconciled test ZIP';dl.onclick=()=>{
   const u=URL.createObjectURL(new Blob([Uint8Array.from(atob(bundle.data),c=>c.charCodeAt(0))]));const a=document.createElement('a');a.href=u;a.download=bundle.name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);
  };$('exports').append(dl);
 }
 $('generate').onclick=async()=>{
  if(!ready||busy||!raw||!$('testConfirm').checked)return;
  clearResult();busy=true;controls();
  try{
   const c=clientId(),id=sheetId($('sheet').value);
   text('result','Waiting for fictional test Google sign-in…','status');
   // Browser token request must be initiated from the click gesture.
   const access=await authorize(c);
   await call('clear_payment');
   let base;
   if(pinned(c,id)||selectedId===id){
    try{base=await verifyTitle(id,access)}
    catch(e){
     if(e.status!==403)throw e;
     selectedId=null;forgetConfig();$('connectDetails').open=true;
     text('authStatus','File permission expired or was denied. Re-select the same fictional file with the restricted Picker key.','status error');
     throw Error('Re-connect the fictional sheet. No payment rows retrieved or draft generated.');
    }
   }else{
    text('authStatus','Per-file scope authorized. Choose only the expected fictional file.','sub');
    await chooseFile(id,c,pickerKey(),access);
    base=await verifyTitle(id,access);
   }
   text('result','Retrieving current fictional Sheet…','status');
   const csv=await retrieveSheet(base,access);
   const state=await call('payment',{filename:'Google_Browser_UAT_Payments.csv'},csv);
   text('result','Computing and reconciling locally…','status');
   const r=await call('process',{period:'2026-12',week:2,confirmed:true,payment_confirmed:true,confirmation_method:'generate_click',profile_id:state.profile_id,payment_sha256:state.payment.file_sha256,overrides:'',override_approval:''},raw);
   showResult(r);
   if($('rememberConfig').checked){
    verifiedConfig={client:c,sheet:id};
    try{localStorage.setItem(CONFIG,JSON.stringify({schema:1,...verifiedConfig}));$('connectDetails').open=false;text('authStatus','Verified fictional connection remembered locally. Token, Picker key and payment rows are not saved.','status')}
    catch{text('authStatus','Sheet verified. Browser could not remember connection settings.','status error')}
   }else{text('authStatus','Fictional payment data retrieved freshly for this run.','status')}
  }catch(e){
   clearResult();try{await call('clear_payment')}catch{}
   text('result',e.message||'Test failed. No filing package generated.','status error')
  }
  finally{busy=false;controls()}
 };
 async function start(){
  try{
   const setup=await requestAsset('reviewed-fixture.json');
   worker=new Worker('../worker.js?v=027');
   const boot=new Promise((resolve,reject)=>{
    worker.onmessage=e=>{
     const m=e.data;
     if(m.type==='ready'){resolve();return}
     if(m.type==='boot_error'){reject(Error('Local calculation engine failed to load.'));return}
     const w=waiters.get(m.id);if(w){waiters.delete(m.id);m.ok?w.resolve(m.result):w.reject(Error(m.error||'Local calculation failed.'))}
    };
    worker.onerror=()=>{ready=false;controls();for(const w of waiters.values())w.reject(Error('Local calculation stopped. Reload this page.'));waiters.clear();reject(Error('Local calculation engine stopped.'))};
   });
   await boot;profile=await call('resume_local_setup',{period:'2026-12'},setup);
   if(profile.profile?.period!=='2026-12'||profile.payment)throw Error('Incorrect fictional setup.');
   ready=true;text('engineStatus','Reviewed fictional setup ready. Upload the fictional raw file.','status');controls();
  }catch(e){text('engineStatus',e.message||'Unable to load the demo.','status error')}
 }
 loadConfig();controls();loadPicker();start();
})();
