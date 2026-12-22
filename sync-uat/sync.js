'use strict';
(() => {
 const $=id=>document.getElementById(id);
 const SCOPE='https://www.googleapis.com/auth/drive.file';
 const TITLE='FL Hub UAT - Fictional Payments';
 const ROWS=[['FL No.','GCASH #'],['FL01','09122222222'],['FL02','00123456789 /BDO']];
 const ENC=new TextEncoder();
 let worker,seq=0,waiters=new Map(),profile=null,raw=null,ready=false,busy=false,token=null,expires=0,issuedClient=null,selectedId=null,pickerReady=false;
 const text=(id,msg,css)=>{const node=$(id);node.textContent=msg;if(css)node.className=css;};
 function clearResult(){ $('exports').replaceChildren();text('result','No filing package available.','empty'); }
 function clearAccess(){token=null;expires=0;issuedClient=null;selectedId=null;}
 function sheetId(s){
  s=s.trim();
  if(s.startsWith('https://')){const u=new URL(s);if(u.hostname!=='docs.google.com'||u.port||u.username||u.password)throw Error('Use the fictional Google Sheets URL.');s=u.pathname.match(/^\/spreadsheets\/d\/([\w-]+)(?:\/|$)/)?.[1]||'';}
  if(!/^[A-Za-z0-9_-]{15,180}$/.test(s))throw Error('Enter the fictional spreadsheet ID or Google Sheets URL.');
  return s;
 }
 function clientId(){const c=$('client').value.trim();if(!/^\d+-[\w-]+\.apps\.googleusercontent\.com$/.test(c))throw Error('Enter a Web application client ID (not the secret).');return c;}
 function pickerKey(){const k=$('key').value.trim();if(!/^AIza[\w-]{20,80}$/.test(k))throw Error('Enter your restricted Google Picker API key.');return k;}
 function controls(){
  $('client').disabled=$('key').disabled=$('sheet').disabled=$('testConfirm').disabled=busy;
  let valid=false;try{clientId();pickerKey();sheetId($('sheet').value);valid=true}catch{}
  $('generate').disabled=!ready||!pickerReady||busy||!valid||!$('testConfirm').checked;
  $('disconnect').disabled=busy||!token;
 }
 for(const id of ['client','key','sheet','testConfirm']){
  $(id).addEventListener('input',()=>{clearAccess();clearResult();controls()});
 }
 $('disconnect').onclick=()=>{clearAccess();clearResult();text('authStatus','Local token cleared. To revoke access, use your Google Account third-party connections.','sub');controls()};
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
      const granted=String(r.scope||'').split(/\s+/);if(granted.some(v=>/\/(?:drive|drive\.readonly|spreadsheets|spreadsheets\.readonly)$/.test(v))){end(Error('Unexpected broad Google permission was granted. Revoke the old app authorization and retry only the file-specific scope.'));return}
      token=r.access_token;issuedClient=c;expires=Date.now()+Math.min(Number(r.expires_in)||3600,3600)*1000;end(null,token);
     },
     error_callback:()=>end(Error('Google sign-in popup could not complete. Allow the Google popup and try again.'))
    });
    client.requestAccessToken({prompt:'select_account',include_granted_scopes:false});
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
    if(r.status===403)throw Error('Google denied access. Check the Picker selection, Sheets API, test user and file-specific scope.');
    if(r.status===404)throw Error('Fictional sheet not found. Verify the ID and test account.');
    throw Error('Google Sheets retrieval failed. No filing package generated.');
   }
   return await r.json();
  }catch(e){if(e.name==='AbortError')throw Error('Google Sheets retrieval timed out. Retry.');if(e instanceof TypeError)throw Error('Google Sheets connection failed. No filing package generated.');throw e}
  finally{clearTimeout(timer)}
 }
 async function retrieveSheet(id,access){
  const base='https://sheets.googleapis.com/v4/spreadsheets/'+encodeURIComponent(id);
  const metadata=await googleJSON(base+'?fields=properties%28title%29',access);
  if(metadata?.properties?.title!==TITLE)throw Error('Wrong fictional spreadsheet title. No payment rows retrieved.');
  const values=await googleJSON(base+'/values/'+encodeURIComponent('SUMMARY!A:B')+'?valueRenderOption=UNFORMATTED_VALUE',access);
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
  if(!ready||busy||!$('testConfirm').checked)return;
  clearResult();busy=true;controls();
  try{
   const c=clientId(),id=sheetId($('sheet').value),k=pickerKey();
   text('result','Waiting for the fictional test Google sign-in…','status');
   // Token request runs from the click gesture before any async network call.
   const access=await authorize(c);
   text('authStatus','Per-file scope authorized. Choose only the expected fictional file.','sub');
   text('result','Waiting for the fictional file selection…','status');
   await chooseFile(id,c,k,access);
   text('authStatus','Fictional file selected; app will send only read requests.','sub');
   text('result','Retrieving current fictional Sheet…','status');
   const csv=await retrieveSheet(id,access);
   const state=await call('payment',{filename:'Google_Browser_UAT_Payments.csv'},csv);
   text('result','Computing and reconciling locally…','status');
   const r=await call('process',{period:'2026-12',week:2,confirmed:true,payment_confirmed:true,confirmation_method:'generate_click',profile_id:state.profile_id,payment_sha256:state.payment.file_sha256,overrides:'',override_approval:''},raw);
   showResult(r);
  }catch(e){clearResult();text('result',e.message||'Test failed. No filing package generated.','status error')}
  finally{busy=false;controls()}
 };
 async function start(){
  try{
   const [setup,asset]=await Promise.all([requestAsset('reviewed-fixture.json'),requestAsset('../demo/DEMO_Raw.xlsx')]);raw=asset;
   worker=new Worker('../worker.js?v=019');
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
   ready=true;text('engineStatus','Reviewed fictional setup and raw file ready.','status');controls();
  }catch(e){text('engineStatus',e.message||'Unable to load the demo.','status error')}
 }
 controls();loadPicker();start();
})();
