'use strict';
const $=x=>document.getElementById(x),ds=['MIN','NCR','CLU','SLU','CVIS','WVIS'];let batchBusy=false,operatorResult=null;let ready=false,busy=false,serial=0,worker=null,waiters=new Map(),state={memos:[]},memoPreview=null,activePage='weekly',runGeneration=0,dirtyProfile=false;
const pt=new Intl.DateTimeFormat('en-US',{year:'numeric',month:'2-digit',timeZone:'Asia/Manila'}).formatToParts(new Date()),month=pt.find(x=>x.type==='year').value+'-'+pt.find(x=>x.type==='month').value;for(const id of ['mperiod','period'])$(id).value=month;
function el(t,txt,cls){const x=document.createElement(t);if(txt!==undefined)x.textContent=txt;if(cls)x.className=cls;return x}function clear(id){$(id).replaceChildren()}function show(id,yes){$(id).hidden=!yes}function status(id,txt,error=false){clear(id);$(id).append(el('div',txt,'status'+(error?' error':'')))}function cash(v){return '₱'+Number(v||0).toLocaleString('en-PH',{minimumFractionDigits:2,maximumFractionDigits:2})}function metrics(id,data){const wrap=el('div',undefined,'metrics');for(const [k,v] of data){const m=el('div',undefined,'metric');m.append(el('small',k),el('b',v));wrap.append(m)}$(id).append(wrap)}function table(id,rows,keys){if(!rows.length)return;const box=el('div',undefined,'table'),t=el('table'),head=el('thead'),tr=el('tr'),body=el('tbody');for(const k of keys)tr.append(el('th',k));head.append(tr);for(const r of rows){const row=el('tr');for(const k of keys)row.append(el('td',String(r[k]??'')));body.append(row)}t.append(head,body);box.append(t);$(id).append(box)}function download(name,data){const bytes=typeof data==='string'?Uint8Array.from(atob(data),x=>x.charCodeAt(0)):data;const u=URL.createObjectURL(new Blob([bytes]));const a=el('a');a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)}function dl(id,o){const b=el('button','Download '+o.name);b.type='button';b.onclick=()=>download(o.name,o.data);$(id).append(b)}
// Bulk controls only apply to unmatched models explicitly reviewed as non-covered.
const noncoveredControls=el('div',undefined,'downloads');
noncoveredControls.id='noncoveredControls';
const selectAllNC=el('button','Select all as non-covered'),clearNC=el('button','Clear selection'),ncCount=el('div','','sub');
selectAllNC.id='selectAllNoncovered';clearNC.id='clearNoncovered';ncCount.id='noncoveredCount';ncCount.setAttribute('role','status');
selectAllNC.type=clearNC.type='button';
noncoveredControls.append(selectAllNC,clearNC,ncCount);
$('noncovered').parentNode.insertBefore(noncoveredControls,$('noncovered'));
function unmatchedInputs(){return [...$('noncovered').querySelectorAll('input.noncovered')]}
function refreshNoncovered(){
 const all=unmatchedInputs(),selected=all.filter(x=>x.checked).length,allowed=ready&&!busy&&!!memoPreview;
 noncoveredControls.hidden=!memoPreview||all.length===0;$('noncoveredNote').hidden=all.length===0;$('noncovered').hidden=all.length===0;
 selectAllNC.disabled=!allowed||selected===all.length;
 clearNC.disabled=!allowed||selected===0;
 ncCount.textContent=selected+' of '+all.length+' unmatched models confirmed non-covered. '+(selected===all.length?'Review the selection before activation.':'Resolve all unmatched models before activation.');
}
function changeNoncovered(){
 $('memoConfirmed').checked=false;
 clear('actStatus');
 refreshButtons();
}
selectAllNC.onclick=()=>{
 const all=unmatchedInputs();
 if(!ready||busy||!memoPreview||!all.length||all.every(x=>x.checked))return;
 if(!confirm('Confirm all '+all.length+' unmatched models are NOT covered by this memo? They will be assigned a zero rate after review and activation. Cancel if any model is uncertain.'))return;
 all.forEach(x=>x.checked=true);changeNoncovered();
};
clearNC.onclick=()=>{
 if(!ready||busy||!memoPreview)return;
 unmatchedInputs().forEach(x=>x.checked=false);changeNoncovered();
};
function renderNoncovered(rows){
 clear('noncovered');
 for(const x of rows.filter(x=>x.Status==='No rule — review')){
  const l=el('label',undefined,'check'),c=el('input');c.type='checkbox';c.value=x.Model;c.className='noncovered';
  c.onchange=changeNoncovered;l.append(c,document.createTextNode(x.Model));$('noncovered').append(l);
 }
 $('memoConfirmed').checked=false;
 refreshNoncovered();
}
// Keep the review list in memory, not in browser storage.
let reviewRows=[];
const reviewTools=el('div',undefined,'downloads'),reviewFilter=el('select'),reviewCount=el('div','','sub'),reviewScope=el('button','Review memo coverage');
reviewFilter.id='reviewFilter';reviewFilter.setAttribute('aria-label','Filter transaction review');
for(const [value,label] of [['blockers','Unresolved blockers only'],['all','All transactions'],['excluded','Excluded only'],['payable','Payable only']]){const o=el('option',label);o.value=value;reviewFilter.append(o)}
reviewScope.type='button';reviewScope.onclick=()=>{page('memo');$('districts').scrollIntoView({block:'start',behavior:'smooth'})};
const reviewModels=el('button','Review model classification');reviewModels.type='button';reviewModels.onclick=()=>{const r=reviewRows.find(x=>x.blocker&&String(x['Eligibility status']).includes('classification'));$('modelSearch').value=r?.['Material Code']||r?.['Unified model']||'';$('modelFilter').value='all';page('models')};reviewTools.append(reviewFilter,reviewScope,reviewModels,reviewCount);$('review').before(reviewTools);
function renderReview(){clear('review');const f=reviewFilter.value,rows=reviewRows.filter(r=>f==='all'||f==='blockers'&&r.blocker||f==='excluded'&&!r.blocker&&Number(r['Final draft incentive'])===0||f==='payable'&&!r.blocker&&Number(r['Final draft incentive'])>0);reviewCount.textContent=rows.length+' of '+reviewRows.length+' records · '+reviewRows.filter(r=>r.blocker).length+' unresolved';if(rows.length)table('review',rows,['Source row','Mapped district','Material Code','Unified model','Final draft incentive','Eligibility status','Payment status','Payment channel']);else $('review').append(el('p','No records match this filter.','sub'))}
reviewFilter.onchange=renderReview;
function invalidateRun(){operatorResult=null;reviewRows=[];runGeneration++;clear('result');$('result').className='empty';$('result').textContent='Inputs changed. Generate a fresh result.';clear('review');clear('exports');clear('exportExtras');$('extraExports').open=false;show('extraExports',false);show('reviewPanel',false);show('exportsPanel',false)}function invalidateMemo(){memoPreview=null;clear('noncovered');$('memoConfirmed').checked=false;refreshNoncovered();show('activation',false);clear('memoResult');$('memoResult').textContent='Extract and review the selected memo.';clear('memoDownload');clear('actStatus');$('activate').disabled=true}
function page(p){if(activePage==='models'&&p!=='models')rawReviewSource=false;activePage=p;$('setupNav').open=p!=='weekly';for(const b of document.querySelectorAll('nav button'))b.classList.toggle('on',b.dataset.page===p);for(const id of ['references','memo','models','weekly'])show(id,id===p);refreshButtons();if(p==='models')loadCatalog()}for(const b of document.querySelectorAll('nav button'))b.onclick=()=>page(b.dataset.page);$('setupAction').onclick=()=>page(state.reference_version?'memo':'references');
function refreshButtons(){const enabled=ready&&!busy&&!batchBusy,ref=!!state.reference_version,profile=state.profile,period=$('period').value;for(const id of ['importRef','loadPayment','restoreLocal','restoreFile','forgetLocal','clearSession','resetRun','batchFiles'])$(id).disabled=!enabled;for(const id of ['nextMemo','saveProfile','importPolicy'])$(id).disabled=!enabled||!ref;$('extract').disabled=!enabled||!ref||!$('pdf').files.length;$('noOtherMemos').disabled=!enabled||!ref||!ds.some(d=>$('d'+d).value==='');$('activate').disabled=!enabled||!memoPreview||unmatchedInputs().some(x=>!x.checked);refreshNoncovered();$('exportSetup').disabled=!enabled||!profile||dirtyProfile;$('nextWeekly').disabled=!enabled||!profile||dirtyProfile;for(const id of ['raw','weeklyPayFile','period','week','overrides','overrideApproval','refFile','paymentFile','pdf','memoScope','mperiod'])$(id).disabled=!enabled;$('generate').disabled=!enabled||!profile||dirtyProfile||profile.period!==period||!state.payment||!$('raw').files.length||!Number.isInteger(Number($('week').value))||Number($('week').value)<1||Number($('week').value)>6;refreshCatalogButtons();$('weeklyPayment').textContent=state.payment?'Payment reference: '+state.payment.filename+' · loaded '+new Date(state.payment.loaded_at_utc).toLocaleString('en-PH',{timeZone:'Asia/Manila'})+' · '+state.payment.reference_rows+' rows.':'No payment reference loaded.';const issues=[];const week=Number($('week').value);
 if(dirtyProfile)issues.push('Review and save the changed monthly setup.');
 else if(!profile||profile.period!==period)issues.push('Load or review the setup for the selected month.');
 if(!state.payment)issues.push('Select your current payment reference together with the raw query.');
 if(!$('raw').files.length)issues.push('Choose a raw S/N Query workbook.');
 else if(!Number.isInteger(week)||week<1||week>6)issues.push('Select the filing week.');
 const button=$('generate'),validWeek=Number.isInteger(week)&&week>=1&&week<=6,setupReady=!!profile&&!dirtyProfile&&profile.period===period,rawReady=!!$('raw').files.length,pairReady=rawReady&&!!state.payment;
 $('batchFiles').disabled=!enabled||!setupReady;$('batchFiles').hidden=pairReady;$('replaceBatch').hidden=!pairReady;$('replaceBatch').disabled=!enabled||!setupReady;
 const label=period?period+(validWeek?' · Week '+week:' · Select week'):'Select month and week';
 $('filingSummary').textContent=label+' · change if needed';
 $('filingState').textContent=label;
 $('setupStep').dataset.state=setupReady?'ready':dirtyProfile?'issue':'waiting';
 $('setupState').textContent=!ready?'Loading engine…':setupReady?'Ready · '+profile.period:dirtyProfile?'Review setup required':'Monthly setup needed';
 $('setupAction').hidden=setupReady;$('setupAction').disabled=!enabled;
 $('filesStep').dataset.state=pairReady?'ready':'waiting';
 $('filesState').textContent=pairReady?'Both files loaded':setupReady?'Select two files':'Finish monthly setup first';
 $('generateStep').dataset.state=operatorResult?.issue?'issue':setupReady&&pairReady&&validWeek?'ready':'waiting';
 $('generateState').textContent=busy||batchBusy?'Working…':operatorResult?operatorResult.text:setupReady&&pairReady&&validWeek?'Ready to generate':pairReady&&!validWeek?'Choose filing week':'Waiting for inputs';
 if(rawReady&&(!validWeek||!setupReady))$('filingDetails').open=true;
 button.classList.toggle('primary',operatorResult?.text!=='ZIP ready to download');button.textContent=setupReady&&validWeek?(operatorResult?.text==='ZIP ready to download'?'Regenerate ':'Generate ')+period+' · Week '+week+' draft':'Generate incentive draft';
 if(dirtyProfile)status('readyStatus','Review and save the monthly setup before generating.',true);
 else{$('readyStatus').className='sub';$('readyStatus').textContent=operatorResult?.text==='ZIP ready to download'?'Draft ready. Download the ZIP above.':setupReady?(pairReady?(validWeek?'Ready. Generate the draft for the period shown.':'Week could not be verified. Choose the correct filing week.'): 'Select the raw query and current payment export together.'): 'Use an approved reviewed setup before selecting files.'}
}
function boot(){worker=new Worker('./worker.js?v=027');worker.onmessage=e=>{const m=e.data;if(m.type==='ready'){ready=true;status('runtime','Local engine ready. No files have been transmitted.');refreshButtons();resumeRemembered();return}if(m.type==='boot_error'){status('runtime','Local engine failed to initialize: '+m.error,true);ready=false;refreshButtons();return}const w=waiters.get(m.id);if(w){waiters.delete(m.id);m.ok?w.resolve(m.result):w.reject(Error(m.error||'Local processing failed.'))}};worker.onerror=()=>{ready=false;status('runtime','Local engine could not run. Reload this application.',true);for(const w of waiters.values())w.reject(Error('Worker stopped.'));waiters.clear();refreshButtons()}}
async function call(command,meta={},fileOrBytes=null){if(!ready||busy)throw Error('Engine busy or not initialized.');busy=true;refreshButtons();try{let buffer;if(fileOrBytes instanceof File){if(fileOrBytes.size>40_000_000)throw Error('File exceeds 40 MB.');buffer=await fileOrBytes.arrayBuffer()}else if(fileOrBytes instanceof Uint8Array)buffer=fileOrBytes.slice().buffer;else buffer=new ArrayBuffer(0);const id=++serial;return await new Promise((resolve,reject)=>{waiters.set(id,{resolve,reject});worker.postMessage({id,command,meta,buffer},[buffer])})}finally{busy=false;refreshButtons()}}
function getfile(id){const f=$(id).files[0];if(!f)throw Error('Select the required file first.');return f}
function newDistricts(){clear('districts');for(const d of ds){const c=el('div',undefined,'district'),title=el('b',d),s=el('select');s.id='d'+d;s.setAttribute('aria-label',d+' coverage');for(const [v,t] of [['','Unreviewed'],['active','Active memo'],['inactive','Confirmed no memo']]){const o=el('option',t);o.value=v;s.append(o)}const p=el('select');p.id='p'+d;p.setAttribute('aria-label',d+' dealer policy');for(const [v,t] of [['','Review dealer classes'],['RKA','RKA'],['RKA,SME','RKA + SME'],['RKA,RSME','RKA + RSME'],['RKA,SME,RSME','RKA + SME + RSME'],['ALL','All (explicitly confirmed)']]){const o=el('option',t);o.value=v;p.append(o)}const scope=el('select');scope.id='s'+d;scope.setAttribute('aria-label',d+' memo product scope');for(const [v,t] of [['','Product scope unreviewed'],['HP','HP only (confirmed)'],['AIOT','AIOT only (confirmed)'],['AIOT,HP','HP + AIOT (confirmed)']]){const o=el('option',t);o.value=v;scope.append(o)}scope.disabled=true;scope.onchange=()=>{dirtyProfile=true;$('confirmed').checked=false;invalidateRun();refreshButtons()};
const l=el('label',undefined,'check'),x=el('input');x.id='e'+d;x.type='checkbox';l.append(x,document.createTextNode('Verified exhaustive dealer classes'));c.append(title,s,p,scope,l);$('districts').append(c);s.onchange=()=>{if(s.value!=='active'){p.value='';scope.value='';scope.disabled=true;x.checked=false}p.disabled=s.value!=='active';x.disabled=s.value!=='active';dirtyProfile=true;$('confirmed').checked=false;refreshButtons()};p.onchange=x.onchange=()=>{dirtyProfile=true;$('confirmed').checked=false;refreshButtons()};p.disabled=x.disabled=true}}
function renderMemos(reset=false){const period=$('mperiod').value,active=state.memos.filter(x=>x.period===period);clear('activeMemos');if(active.length)table('activeMemos',active.map(x=>({District:x.district,Source:x.source,Models:x.rate_count,'Product scope':x.product_types?.join(' + ')||'Review legacy scope'})),['District','Source','Models','Product scope']);else $('activeMemos').textContent='No activated memo for this month.';for(const d of ds){const s=$('d'+d),p=$('p'+d),e=$('e'+d),sc=$('s'+d),snap=active.find(x=>x.district===d);if(snap){s.value='active';s.disabled=true;p.disabled=false;e.disabled=false;if(snap.product_types){sc.value=snap.product_types.join(',');sc.disabled=true}else{if(reset)sc.value='';sc.disabled=false;for(const o of sc.options)o.disabled=o.value==='AIOT'||o.value==='AIOT,HP'}}else{s.disabled=false;if(reset||s.value==='active')s.value='';p.disabled=true;e.disabled=true;p.value='';e.checked=false;sc.disabled=true;sc.value='';for(const o of sc.options)o.disabled=false}}}
function fillProfile(p){if(!p)return;$('mperiod').value=p.period;$('period').value=p.period;renderMemos(true);for(const d of ds){$('d'+d).value=p.active.includes(d)?'active':'inactive';$('p'+d).disabled=!p.active.includes(d);$('e'+d).disabled=!p.active.includes(d);$('p'+d).value=p.active.includes(d)?(p.dealer_policy[d].join(',')||'ALL'):'';$('e'+d).checked=p.exhaustive.includes(d);$('s'+d).value=p.product_scope?.[d]?.join(',')||$('s'+d).value}$('creditMode').value=p.wvis_credit_mode;$('creditList').value=p.credit;$('excluded').value=p.excluded;$('material').value=p.material;$('mappedNlu').checked=p.mapped_nlu;$('reviewer').value=p.reviewer;$('approval').value=p.approval;$('confirmed').checked=false;creditVisibility()}
function update(s){state=s;status('policyStatus',s.memo_policy?('Private reference loaded · '+s.memo_policy.phrases+' phrase mappings · '+s.memo_policy.exact_documents+' exact PDF profiles'):'No private memo reference loaded.');status('refStatus',s.reference_version?'Reference loaded · '+s.reference_version.slice(0,12):'No reference loaded.',!s.reference_version);status('payStatus',s.payment?`${s.payment.reference_rows} payment-reference rows · ${s.payment.conflicting_or_numeric_ids} conflict/numeric account IDs (affected payouts held)`:'No payment reference loaded.',!s.payment);renderMemos();refreshButtons()}
function creditVisibility(){show('creditDetails',['excluded_list','eligible_list'].includes($('creditMode').value));if($('creditDetails').hidden)$('creditList').value=''}$('creditMode').onchange=()=>{creditVisibility();dirtyProfile=true;$('confirmed').checked=false;refreshButtons()};
newDistricts();$('mperiod').onchange=()=>{invalidateMemo();renderMemos(true);$('confirmed').checked=false;dirtyProfile=true;if(state.profile?.period===$('mperiod').value)fillProfile(state.profile);else{for(const id of ['excluded','material','creditList','approval'])$(id).value='';$('creditMode').value='unverified';$('mappedNlu').checked=false;creditVisibility()}invalidateRun();refreshButtons()};$('pdf').onchange=()=>{invalidateMemo();if($('pdf').files.length&&state.reference_version&&ready&&!busy)$('extract').onclick();else refreshButtons()};$('memoScope').onchange=()=>{invalidateMemo();if($('pdf').files.length&&state.reference_version&&ready&&!busy)$('extract').onclick();else refreshButtons()};
$('importRef').onclick=async()=>{try{const f=getfile('refFile');if(state.reference_version&&!confirm('Replacing the catalog clears the loaded memo, monthly setup and payment session. Continue?'))return;invalidateRun();invalidateMemo();update(await call('import_reference',{},f));clearRawCatalog();dirtyProfile=true;newDistricts();renderMemos(true);$('refFile').value='';$('confirmed').checked=false;status('profileStatus','Review the monthly settings for the new catalog.');}catch(e){status('refStatus',e.message,true)}};
$('loadPayment').onclick=async()=>{try{const f=getfile('paymentFile');invalidateRun();update(await call('payment',{filename:f.name},f));$('paymentFile').value=''}catch(e){state.payment=null;status('payStatus',e.message,true);refreshButtons()}};
$('weeklyPayFile').onchange=async()=>{try{resetBatchLabel();const f=getfile('weeklyPayFile');invalidateRun();update(await call('payment',{filename:f.name},f));$('weeklyPayFile').value='';status('weeklyPayStatus','Payment reference loaded.');$('weeklyPayDetails').open=false}catch(e){state.payment=null;status('weeklyPayStatus',e.message,true);refreshButtons()}};
$('importPolicy').onclick=async()=>{try{const f=getfile('policyFile');invalidateMemo();update(await call('import_policy',{confirmed:$('policyConfirmed').checked},f));$('policyFile').value='';$('policyConfirmed').checked=false}catch(e){status('policyStatus',e.message,true)}};
$('nextMemo').onclick=()=>page('memo');$('nextWeekly').onclick=async()=>{$('period').value=state.profile.period;invalidateRun();page('weekly');await scanRawCatalog()};
$('extract').onclick=async()=>{
 try{
  const f=getfile('pdf'),scope=$('memoScope').value;invalidateMemo();$('memoResult').textContent='Reading PDF locally…';
  const q={period:$('mperiod').value,filename:f.name,lazy_download:true};
  if(scope==='AUTO')q.auto_scope=true;else q.product_types=scope.split(',');
  const r=await call('memo_preview',q,f);
  clear('memoResult');
  if(r.already_reviewed){
   status('memoResult','Already reviewed: '+r.district+' · '+r.product_types.join(' + ')+' · '+r.start+' to '+r.end+'. Existing approved rates retained.');return;
  }
  if(r.scope_required){
   status('memoResult',r.reason+' This upload did not change any previously approved rates.',true);
   for(const h of r.headings||[])$('memoResult').append(el('p',h,'sub'));
   $('memoScope').focus();return;
  }
  memoPreview=r;
  metrics('memoResult',[['District',r.district],['Product scope',r.product_types.join(' + ')],['Rate changes',r.counts['Proposed change']||0],['Unmatched',r.counts['No rule — review']||0]]);
  $('memoResult').append(el('p','Covered catalog models: '+r.rows.length+' · Printed '+(r.issued||'?')+' · Coverage '+(r.start||'?')+' to '+(r.end||'?')));
  if(r.scope_inferred)$('memoResult').append(el('div','Product scope suggested from clearly identified memo table headings. Review the scope before activation.','status'));
  if(r.metadata_evidence?.length){const d=el('details');d.append(el('summary','Memo date and coverage evidence'));for(const x of r.metadata_evidence)d.append(el('p',x.field+' · Page '+x.page+': '+x.evidence,'sub'));$('memoResult').append(d)}
  for(const h of r.holds)$('memoResult').append(el('div',h,'status error'));
  if(r.holds.length)$('memoResult').append(el('p','This upload is not active. Previously approved rates remain unchanged; resolve the new memo before using it.','sub'));
  for(const n of [...r.notices,...r.resolutions.map(x=>x.interpretation)])$('memoResult').append(el('div',n,'status'));
  const columns=['Model','Product type','Existing rate','Draft rate','Status','Rule evidence','Page'],changed=r.rows.filter(x=>x.Status!=='Unchanged');
  if(changed.length){$('memoResult').append(el('h3','Changes and exceptions'));table('memoResult',changed,columns)}
  else $('memoResult').append(el('div','No rate changes or unmatched products. Review dates and scope.','status'));
  const full=el('details');full.append(el('summary','All '+r.rows.length+' rate rows and source evidence'));const inside=el('div');inside.id='fullRateRows';full.append(inside);$('memoResult').append(full);
  // Render the large full-model table only when opened.
  full.ontoggle=()=>{if(full.open&&!inside.children.length)table('fullRateRows',r.rows,columns)};
  if(r.dealer_allowlist.length){const d=el('details');d.append(el('summary','Extracted dealer roster ('+r.dealer_allowlist.length+')'),el('pre',r.dealer_allowlist.join('\n')));$('memoResult').append(d)}
  const b=el('button','Download rate preview (optional)');b.type='button';
  b.onclick=async()=>{try{b.disabled=true;const d=await call('memo_preview_download',{token:r.token});download(d.download.name,d.download.data)}catch(e){status('actStatus',e.message,true)}finally{b.disabled=false}};
  $('memoDownload').append(b);
  renderNoncovered(r.rows);$('memoApproval').value='';
  if(!$('memoReviewer').value)$('memoReviewer').value=$('reviewer').value;
  show('activation',r.holds.length===0);if(r.holds.length)memoPreview=null;
 }catch(e){status('memoResult',e.message,true);memoPreview=null}
 finally{refreshButtons()}
};
$('activate').onclick=async()=>{try{if(!memoPreview)throw Error('Extract and review a memo first.');const s=await call('memo_activate',{token:memoPreview.token,verified:true,reviewer:$('memoReviewer').value,approval:$('memoApproval').value,noncovered:unmatchedInputs().filter(x=>x.checked).map(x=>x.value)});update(s);dirtyProfile=true;invalidateRun();status('actStatus','Reviewed rates activated. Review monthly setup.');if(!$('reviewer').value)$('reviewer').value=$('memoReviewer').value;clear('memoDownload');memoPreview=null;show('activation',false);$('memoResult').prepend(el('div','Reviewed rates activated.','status'));$('confirmed').checked=false;refreshButtons()}catch(e){status('actStatus',e.message,true)}};
function monthlyInput(){const active=ds.filter(d=>$('d'+d).value==='active'),inactive=ds.filter(d=>$('d'+d).value==='inactive'),dealer_policy={},product_scope={};for(const d of active){const v=$('p'+d).value;if(!v)throw Error('Review dealer classes for '+d);dealer_policy[d]=v==='ALL'?[]:v.split(',');const sc=$('s'+d).value;if(sc)product_scope[d]=sc.split(',')}return {period:$('mperiod').value,active,inactive,exhaustive:active.filter(d=>$('e'+d).checked),dealer_policy,product_scope,wvis_credit_mode:$('creditMode').value,credit:$('creditList').value,excluded:$('excluded').value,material:$('material').value,mapped_nlu:$('mappedNlu').checked,reviewer:$('reviewer').value,approval:$('approval').value,confirmed:true}}
$('noOtherMemos').onclick=()=>{for(const d of ds){const box=$('d'+d);if(!box.value&&!box.disabled){box.value='inactive';box.onchange()}}status('profileStatus','Remaining districts marked no memo by reviewer. Verify dealer policies and save.');refreshButtons()};
const DB='fl-incentive-local-v16',KEY='reviewed-setup';function storage(mode,method,value){return new Promise((res,rej)=>{if(!window.indexedDB){rej(Error('Local storage unavailable in this browser.'));return}let q=indexedDB.open(DB,1);q.onupgradeneeded=()=>q.result.createObjectStore('settings');q.onerror=()=>rej(Error('Unable to open browser storage.'));q.onsuccess=()=>{const db=q.result,t=db.transaction('settings',mode),s=t.objectStore('settings');let r;if(method==='put')r=s.put(value,KEY);else if(method==='get')r=s.get(KEY);else r=s.delete(KEY);let result;r.onsuccess=()=>result=r.result;r.onerror=()=>rej(Error('Browser storage operation failed.'));t.oncomplete=()=>{db.close();res(result)};t.onerror=()=>{db.close();rej(Error('Browser storage operation failed.'))}}})}
$('saveProfile').onclick=async()=>{try{const q=monthlyInput();const s=await call('save_profile',q);dirtyProfile=false;update(s);invalidateRun();$('period').value=s.profile.period;if($('remember').checked){status('profileStatus','Saving reviewed setup on this browser…');try{const b=await call('export_setup');await storage('readwrite','put',JSON.stringify({format:'fl-auto-review-1',setup:b.setup}));status('storageStatus','Reviewed setup saved on this browser (no payment accounts).');status('profileStatus','Monthly setup reviewed and saved · '+s.profile_id.slice(0,8));}catch(e){status('storageStatus',e.message,true);status('profileStatus','Monthly setup ready for this session only. Browser saving failed.',true)}}else status('profileStatus','Monthly setup reviewed and ready for this session · '+s.profile_id.slice(0,8));refreshButtons()}catch(e){status('profileStatus',e.message,true)}};
$('exportSetup').onclick=async()=>{try{const b=await call('export_setup');download('FL_Reviewed_Setup_'+state.profile.period+'.json',new TextEncoder().encode(b.setup))}catch(e){status('profileStatus',e.message,true)}};
async function restore(bytes){if(state.reference_version&&!confirm('Replace the current session with this saved setup? Payment reference will be cleared.'))return;const r=await call('restore_setup',{},bytes);invalidateRun();invalidateMemo();update(r);dirtyProfile=true;fillProfile(r.review_required);status('profileStatus','Restored catalog and rates. Reconfirm monthly review before processing.');$('remember').checked=false;page('memo')}
function savedParts(v){const a=JSON.parse(v);return a.format==='fl-auto-review-1'&&typeof a.setup==='string'?{setup:a.setup,automatic:true,period:JSON.parse(a.setup).profile.period}:{setup:v,automatic:false,period:a.profile.period}}
async function resumeLocal(v){const r=await call('resume_local_setup',{period:month},new TextEncoder().encode(v));invalidateRun();invalidateMemo();dirtyProfile=false;update(r);fillProfile(r.profile);$('confirmed').checked=true;$('remember').checked=true;status('profileStatus','Reviewed monthly setup restored on this browser.');status('storageStatus','Reviewed month restored. Load a current payment reference.');$('weeklyPayDetails').open=false;page('weekly');refreshButtons()}
async function resumeRemembered(){try{const v=await storage('readonly','get');if(!v||state.reference_version||busy)return;const p=savedParts(v);if(p.automatic&&p.period===month)await resumeLocal(p.setup);else if(p.automatic){
 const r=await call('restore_setup',{},new TextEncoder().encode(p.setup));
 invalidateRun();invalidateMemo();clearRawCatalog();dirtyProfile=true;$('period').value=$('mperiod').value=month;update(r);newDistricts();renderMemos(true);
 $('remember').checked=true;$('confirmed').checked=false;$('creditMode').value='unverified';creditVisibility();
 status('storageStatus','Saved catalog restored for the new month. Prior rates are not active.');
 status('profileStatus','Catalog retained. Upload and review the new month’s approved memos.');page('weekly');
}else status('storageStatus','Saved setup available. Restore it to review the applicable monthly memos.')}catch(e){status('storageStatus','Could not auto-restore setup: '+e.message,true)}}
$('restoreLocal').onclick=async()=>{try{const v=await storage('readonly','get');if(!v)throw Error('No saved setup on this browser.');const p=savedParts(v);if(p.automatic&&p.period===month){if(state.reference_version&&!confirm('Replace this session with the remembered reviewed setup? Payment reference will be cleared.'))return;await resumeLocal(p.setup)}else await restore(new TextEncoder().encode(p.setup))}catch(e){status('storageStatus',e.message,true)}};$('restoreFile').onclick=async()=>{try{await restore(getfile('setupFile'));$('setupFile').value=''}catch(e){status('storageStatus',e.message,true)}};$('forgetLocal').onclick=async()=>{if(!confirm('Forget the reviewed setup saved in this browser? Downloaded setup files will not be deleted.'))return;try{await storage('readwrite','delete');status('storageStatus','Saved setup removed from this browser.')}catch(e){status('storageStatus',e.message,true)}};
for(const id of ['creditList','excluded','material','mappedNlu','reviewer','approval'])$(id).oninput=()=>{dirtyProfile=true;$('confirmed').checked=false;invalidateRun();refreshButtons()};
function suggestWeek(){
 const raw=$('raw').files[0],week=$('week'),hint=$('weekHint');
 week.value='';
 hint.textContent=raw?'Filing week could not be inferred. Select it from the filing calendar.':'';
 if(!raw)return;
 const short=raw.name.match(/^IMEI Query_(\d{2})(\d{2})(\d{2})(?:\s*\(\d+\))?\.xlsx$/i);
 const full=raw.name.match(/^IMEI Query_(20\d{2})(\d{2})(\d{2})[0-9]{6}(?:[0-9]{2})?_\d+(?:\s*\(\d+\))?\.xlsx$/i);
 if(!short&&!full)return;
 const yy=full?Number(full[1]):2000+Number(short[3]),mm=Number(full?full[2]:short[1]),dd=Number(full?full[3]:short[2]),d=new Date(Date.UTC(yy,mm-1,dd));
 if(d.getUTCFullYear()!==yy||d.getUTCMonth()!==mm-1||d.getUTCDate()!==dd||d.getUTCDay()!==1)return;
 const mp=yy+'-'+String(mm).padStart(2,'0');
 if(mp!==$('period').value){hint.textContent='The report filename points to '+mp+', not the selected month. Verify the filing period before selecting a week.';return;}
 week.value=Math.ceil(dd/7);$('filingDetails').open=false;hint.textContent='Suggested Week '+week.value+' from the Monday export date. Adjust only if the filing calendar differs.';
}
for(const id of ['raw','period','week','overrides','overrideApproval'])$(id).oninput=async()=>{if(id==='raw'){resetBatchLabel();suggestWeek();clearRawCatalog()}else if(id==='period')suggestWeek();if(id==='week')$('weekHint').textContent='Filing week selected manually. Verify against the filing calendar.';invalidateRun();refreshButtons();if(id==='raw')await scanRawCatalog()};

$('replaceBatch').onclick=()=>{$('batchFiles').click()};
let rawReviewSource=false;
function clearRawCatalog(){clear('newMaterials');show('newMaterials',false)}
function renderRawCatalog(r){
 clearRawCatalog();
 if(!r.total)return;
 const panel=$('newMaterials');show('newMaterials',true);
 panel.append(el('h3',r.total+' new material code'+(r.total===1?'':'s')+' to review'));
 panel.append(el('p','No Sell-Out upload required. Confirm new codes against the catalog once. Existing approved rates are not changed by suggestions.','sub'));
 for(const item of r.rows){
  const wrap=el('div',undefined,'status error');
  wrap.append(el('strong',item.code||'Missing material code'),el('p',(item.names.join(' / ')||'No product name')+' · '+item.count+' candidate row(s)','sub'));
  if(item.suggestion)wrap.append(el('p','Exact name matches existing model: '+item.suggestion.model,'sub'));
  else if(item.multiple_names)wrap.append(el('p','Conflicting or missing product names; verify the correct mapping.','sub'));
  if(item.editable){
   const b=el('button','Review material mapping');b.type='button';
   b.onclick=()=>{rawReviewSource=true;page('models');selectModel(item.suggestion||null);$('modelCode').value=item.code;
    $('modelDetails').textContent='From raw query: '+(item.names.join(' / ')||'No model name')+'. '+(item.suggestion?'Verify this exact-name suggestion and enter supporting evidence.':'Enter the verified unified model, or select its existing catalog entry.');$('modelEvidence').focus();};
   wrap.append(b);
  }else wrap.append(el('p','Correct the raw query before adding a missing or invalid material code.','sub'));
  panel.append(wrap);
 }
 if(r.more)panel.append(el('p',r.more+' additional codes. Review the shown codes and rescan.','sub'));
}
async function scanRawCatalog(){
 clearRawCatalog();const f=$('raw').files[0];if(!f||!state.reference_version)return;
 try{renderRawCatalog(await call('catalog_scan',{},f))}
 catch(e){show('newMaterials',true);status('newMaterials','Could not check new model codes: '+e.message+'. Generate will still run the full validations.',true)}
}
function resetBatchLabel(){ $('batchFiles').value='';$('batchStatus').className='sub';$('batchStatus').textContent='Waiting for two files.'; }
$('batchFiles').onchange=async()=>{
 if(batchBusy||busy||!ready)return;
 const files=Array.from($('batchFiles').files);if(!files.length)return;
 batchBusy=true;invalidateRun();$('raw').value='';$('week').value='';$('weekHint').textContent='';$('weeklyPayFile').value='';
 state.payment=null;clearRawCatalog();refreshButtons();status('batchStatus','Identifying the two file types locally…');
 try{
  // Clear the calculation worker's cached payment too, before accepting any new batch.
  update(await call('clear_payment'));
  if(files.length!==2)throw Error('Select exactly two files: one raw query and one current payment reference.');
  const found={};
  for(const file of files){
   const r=await call('classify_weekly_input',{filename:file.name},file);
   if(found[r.kind])throw Error('Two '+(r.kind==='raw'?'raw query':'payment reference')+' files selected. Select one of each.');
   found[r.kind]=file;
  }
  if(!found.raw||!found.payment)throw Error('One raw query and one payment reference are required.');
  // File contents are passed in memory to the existing payment loader; no backend or storage.
  const loaded=await call('payment',{filename:found.payment.name},found.payment);update(loaded);
  const transfer=new DataTransfer();transfer.items.add(found.raw);$('raw').files=transfer.files;
  suggestWeek();await scanRawCatalog();$('manualInputs').open=false;$('weeklyPayDetails').open=false;$('operatorAdvanced').open=false;
  status('batchStatus','Ready · Raw: '+found.raw.name+' · Payment: '+found.payment.name);
 }catch(e){
  $('raw').value='';$('week').value='';$('weekHint').textContent='';state.payment=null;clearRawCatalog();
  try{update(await call('clear_payment'))}catch{}
  status('batchStatus',e.message||'Unable to identify the weekly files.',true);
 }finally{
  $('batchFiles').value='';batchBusy=false;refreshButtons();
 }
};
function showRunDownloads(r){
 const bundle=r.downloads.find(x=>x.name.endsWith('_Supporting_Documents.zip'));
 operatorResult=bundle?{text:'ZIP ready to download',issue:false}:{text:r.draft?.blockers?'Review exceptions':'No filing ZIP',issue:!!r.draft?.blockers};refreshButtons();
 show('exportsPanel',true);
 if(bundle){
  dl('exports',bundle);const b=$('exports').firstElementChild;b.classList.add('primary','wide');b.textContent='Download supporting documents (ZIP)';
  for(const x of [...r.downloads.filter(x=>x!==bundle),...r.individual_downloads])dl('exportExtras',x);
  show('extraExports',true);
 }else{
  $('exports').append(el('p','No reconciled filing package is available for this run. Review the diagnostic audit.','sub'));
  for(const x of r.downloads.filter(x=>x.name.endsWith('_Diagnostic_Audit.zip')))dl('exports',x);
  for(const x of r.individual_downloads.filter(x=>x.name.endsWith('_NLU_Segregation.xlsx')))dl('exportExtras',x);
  show('extraExports',!!$('exportExtras').children.length);
 }
}
$('generate').onclick=async()=>{try{const f=getfile('raw'),q={period:$('period').value,week:Number($('week').value),confirmed:true,payment_confirmed:true,confirmation_method:'generate_click',profile_id:state.profile_id,payment_sha256:state.payment.file_sha256,overrides:$('overrides').value,override_approval:$('overrideApproval').value};invalidateRun();const g=runGeneration;$('result').textContent='Computing and reconciling locally…';const r=await call('process',q,f);if(g!==runGeneration)return;const d=r.draft;clear('result');$('result').className='';metrics('result',[['Draft incentive',cash(d.draft_total)],['Payable transactions',d.positive_records],['Raw records',r.counts.Raw],['Unresolved blockers',d.blockers]]);$('result').append(el('div',d.blockers?'Unresolved controls — financial and K3 drafts withheld.':Number(d.draft_total)>0?'Draft reconciliation complete. Review before filing.':'No payable transactions.','status'+(d.blockers?' error':'')));const details=el('details');details.open=!!d.blockers;details.append(el('summary','Channel breakdown & cleaning details'));const detailsBody=el('div');detailsBody.id='runDetailTables';details.append(detailsBody);$('result').append(details);table('runDetailTables',Object.entries(d.channels).map(([Channel,v])=>({Channel,Entries:v.entries,Amount:cash(v.amount)})),['Channel','Entries','Amount']);table('runDetailTables',Object.entries(r.counts).map(([Stage,Records])=>({Stage,Records})),['Stage','Records']);show('reviewPanel',true);reviewRows=r.review;reviewFilter.value=d.blockers?'blockers':'all';$('reviewPanel').open=!!d.blockers;renderReview();showRunDownloads(r)}catch(e){status('result',e.message,true)}};
function resetRun(){resetBatchLabel();clearRawCatalog();rawReviewSource=false;$('filingDetails').open=false;$('operatorAdvanced').open=false;for(const id of ['raw','overrides','overrideApproval'])$(id).value='';$('week').value='';$('weekHint').textContent='';invalidateRun();refreshButtons()};$('resetRun').onclick=async()=>{resetRun();state.payment=null;try{update(await call('clear_payment'));status('weeklyPayStatus','Payment reference cleared.')}catch(e){status('weeklyPayStatus',e.message,true)}refreshButtons()};
$('clearSession').onclick=async()=>{if(!confirm('Clear all files and setup from this active session? A saved setup, if any, stays until you choose Forget saved setup.'))return;try{update(await call('reset'));dirtyProfile=false;invalidateMemo();resetRun();for(const id of ['refFile','paymentFile','weeklyPayFile','pdf','memoScope','setupFile','policyFile','memoApproval','memoReviewer','reviewer','approval','creditList','excluded','material'])$(id).value='';$('memoScope').value='AUTO';$('creditMode').value='unverified';$('confirmed').checked=$('remember').checked=$('mappedNlu').checked=$('policyConfirmed').checked=false;newDistricts();renderMemos(true);creditVisibility();clear('profileStatus');page('references')}catch(e){status('runtime',e.message,true)}};
let catalogGroups=[],catalogToken=null,catalogLoadedRef=null;
const editIds=['modelName','modelType','modelSeries','modelClass','modelCode','modelReviewer','modelEvidence'];
function refreshCatalogButtons(){const ok=ready&&!busy&&!!state.reference_version;$('catalogRefresh').disabled=!ok;$('newModel').disabled=!ok;$('modelPreview').disabled=!ok;$('modelApply').disabled=!ok||!catalogToken;$('rememberCatalog').disabled=!ok||!state.profile||dirtyProfile}
function clearCatalogPreview(){catalogToken=null;clear('catalogPreview');show('modelApply',false);refreshCatalogButtons()}
function renderCatalog(){
 const q=$('modelSearch').value.trim().toUpperCase(),only=$('modelFilter').value==='conflict',rows=catalogGroups.filter(g=>(!only||g.conflict)&&(!q||g.model.toUpperCase().includes(q)||g.materials.some(c=>c.toUpperCase().includes(q))));
 clear('catalogList');$('catalogCount').textContent=rows.length+' matching models · '+catalogGroups.filter(g=>g.conflict).length+' classification conflicts';
 for(const g of rows.slice(0,200)){const b=el('button',undefined,'catalog-item');b.append(el('strong',g.model),el('span',(g.conflict?'Review classification · ':'')+(g.types.filter(Boolean).join(' / ')||g.catalog_types.filter(Boolean).join(' / ')||'Unknown type')+' · '+g.materials.length+' material codes','sub'));b.onclick=()=>{const code=rawReviewSource?$('modelCode').value:'';selectModel(g);if(code)$('modelCode').value=code};$('catalogList').append(b)}
 if(rows.length>200)$('catalogList').append(el('p','Refine search to see the remaining results.','sub'));
}
async function loadCatalog(force=false){if(!state.reference_version){catalogGroups=[];catalogLoadedRef=null;renderCatalog();status('catalogStatus','Load the catalog in References first.',true);return;}if(catalogLoadedRef===state.reference_version&&!force){renderCatalog();return}if(busy)return;try{const r=await call('catalog_list');catalogGroups=r.groups;catalogLoadedRef=state.reference_version;renderCatalog();status('catalogStatus','Catalog ready · '+(state.catalog_edit_count||0)+' reviewed edits in this setup.')}catch(e){status('catalogStatus',e.message,true)}}
function selectModel(g){clearCatalogPreview();clear('catalogApplyStatus');for(const id of editIds)$(id).value='';$('modelName').readOnly=!!g;$('modelName').value=g?.model||'';$('editTitle').textContent=g?'Edit existing model':'Add new model';$('modelDetails').textContent=g?('Material variants: '+(g.materials.join(', ')||'None')+' | Material types: '+g.types.join(' / ')+' | Rate catalog types: '+g.catalog_types.join(' / ')):'Enter the verified unified model and an exact material code.';if(g){const t=[...new Set([...g.types,...g.catalog_types].filter(Boolean))],s=[...new Set([...g.series,...g.catalog_series].filter(Boolean))];$('modelType').value=t.length===1?t[0]:'';$('modelSeries').value=s.length===1?s[0]:'';$('modelClass').value=g.classes.length===1?g.classes[0]:''}$('modelReviewer').value=$('reviewer').value;}
$('catalogRefresh').onclick=()=>loadCatalog(true);$('newModel').onclick=()=>{const code=rawReviewSource?$('modelCode').value:'';selectModel(null);if(code)$('modelCode').value=code};$('modelSearch').oninput=renderCatalog;$('modelFilter').onchange=renderCatalog;for(const id of editIds)$(id).oninput=clearCatalogPreview;
$('modelPreview').onclick=async()=>{try{clearCatalogPreview();const q={model:$('modelName').value,type:$('modelType').value,series:$('modelSeries').value,classification:$('modelClass').value,code:$('modelCode').value,reviewer:$('modelReviewer').value,evidence:$('modelEvidence').value};const r=await call('catalog_preview',q);catalogToken=r.token;status('catalogPreview',r.event.after.model+' → '+r.event.after.types.join(' / ')+' · '+r.event.after.materials.length+' variants. '+(r.invalidated.length?'Requires re-extraction of: '+r.invalidated.map(x=>x.district+' '+x.period).join(', '):'Existing reviewed rate tables are unchanged.'));show('modelApply',true);refreshCatalogButtons()}catch(e){status('catalogPreview',e.message,true)}};
$('modelApply').onclick=async()=>{if(!catalogToken)return;try{const wasDirty=dirtyProfile,oldRef=state.reference_version;const r=await call('catalog_apply',{token:catalogToken,confirmed:true});clearCatalogPreview();invalidateRun();invalidateMemo();dirtyProfile=wasDirty||!r.profile;update(r);if(r.profile&&!dirtyProfile){fillProfile(r.profile);$('confirmed').checked=true;status('profileStatus','Reviewed setup retained after catalog correction. Save the updated local setup if desired.')}else if(r.review_required){fillProfile(r.review_required);for(const [m,d] of r.invalidated)if(m===r.review_required.period){$('d'+d).value='';$('p'+d).disabled=true;$('e'+d).disabled=true;$('s'+d).disabled=true;}status('profileStatus','Re-extract affected memo(s) and review monthly setup before processing.',true)}status('catalogApplyStatus',r.invalidated.length?'Catalog updated. Re-extract: '+r.invalidated.map(x=>x[1]+' '+x[0]).join(', '):'Catalog updated. Reviewed memo rates were retained.');catalogLoadedRef=null;await loadCatalog(true);if(r.profile&&!dirtyProfile&&$('remember').checked){const b=await call('export_setup');await storage('readwrite','put',JSON.stringify({format:'fl-auto-review-1',setup:b.setup}));status('storageStatus','Updated reviewed setup saved on this browser.')}else{try{const v=await storage('readonly','get');if(v){const p=savedParts(v);if(p.automatic&&JSON.parse(p.setup).ref_version===oldRef){await storage('readwrite','put',p.setup);status('storageStatus','Automatic restore paused for the old setup. Finish review and save the updated setup before closing.')}}}catch(e){status('storageStatus','Could not update saved setup: '+e.message,true)}}if(rawReviewSource){rawReviewSource=false;await scanRawCatalog();if(state.profile&&!dirtyProfile)page('weekly')}refreshButtons()}catch(e){status('catalogApplyStatus',e.message,true)}};
$('rememberCatalog').onclick=async()=>{try{const b=await call('export_setup');await storage('readwrite','put',JSON.stringify({format:'fl-auto-review-1',setup:b.setup}));status('catalogApplyStatus','Updated reviewed setup saved on this browser. No payment accounts were stored.')}catch(e){status('catalogApplyStatus',e.message,true)}};
boot();refreshButtons();
