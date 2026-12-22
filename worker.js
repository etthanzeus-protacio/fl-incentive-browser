/* Static files only. The worker never submits user files, and networking is disabled after initialization. */
'use strict';
const SOURCES=['engine.py','outputs.py','memo.py','activation.py','reference_bundle.py','memo_policy.py','overrides.py','catalog.py','local_engine.py'];
const WHEELS=['openpyxl-3.1.5-py2.py3-none-any.whl','et_xmlfile-2.0.0-py3-none-any.whl','pypdf-6.21.4-py3-none-any.whl','typing_extensions-4.16.0-py3-none-any.whl'];
let py=null,busy=false;
async function asset(path){const u=new URL(path,self.location.href);if(u.origin!==self.location.origin)throw Error('Unexpected asset origin');const r=await fetch(u,{credentials:'same-origin',cache:'force-cache'});if(!r.ok)throw Error('Missing application asset: '+path);return new Uint8Array(await r.arrayBuffer())}
async function boot(){
 importScripts('./vendor/pyodide.js');
 py=await loadPyodide({indexURL:new URL('./vendor/',self.location.href).href});
 py.FS.mkdir('/app');py.FS.mkdir('/app/lib');
 for(const f of SOURCES)py.FS.writeFile('/app/'+f,await asset('./engine/'+f+'?v=023-style'));
 for(const f of WHEELS)py.FS.writeFile('/app/'+f,await asset('./vendor/'+f));
 py.runPython("import sys,zipfile,glob\nfor f in glob.glob('/app/*.whl'):\n    with zipfile.ZipFile(f) as z: z.extractall('/app/lib')\nsys.path[:0]=['/app','/app/lib']\nimport openpyxl,pypdf,local_engine");
 // No user-provided files have been accepted yet. All modules are ready.
 const deny=()=>{throw Error('Network access disabled during local file processing')};
 for(const k of ['fetch','XMLHttpRequest','WebSocket','EventSource','importScripts'])if(k in self)Object.defineProperty(self,k,{value:deny,writable:false,configurable:false});
 self.postMessage({type:'ready'});
}
self.onmessage=async e=>{
 const {id,command,meta,buffer}=e.data||{};
 if(!py||busy){self.postMessage({id,ok:false,error:'Engine is not ready or already processing.'});return}
 busy=true;
 try{
   py.globals.set('__fl_command',String(command));py.globals.set('__fl_meta',JSON.stringify(meta||{}));
   const proxy=py.toPy(new Uint8Array(buffer||new ArrayBuffer(0)));py.globals.set('__fl_bytes',proxy);
   let r;try{r=JSON.parse(py.runPython('local_engine.dispatch(__fl_command,__fl_meta,__fl_bytes)'))}finally{py.globals.delete('__fl_command');py.globals.delete('__fl_meta');py.globals.delete('__fl_bytes');if(proxy?.destroy)proxy.destroy()}
   self.postMessage({id,...r});
 }catch(e){self.postMessage({id,ok:false,error:'Local processing failed. Reset and verify the file format.'})}finally{busy=false}
};
boot().catch(e=>self.postMessage({type:'boot_error',error:String(e.message||e)}));
