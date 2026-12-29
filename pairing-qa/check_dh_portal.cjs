'use strict';
// Run the shipped portal script offline against SIM-DH status and stubbed HTTP.
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const html=readFileSync(join(__dirname,'../universal_c6_components/pairing_portal/portal.html'),'utf8');
const panel=html.split('id="dh-controls"')[1].split('id="control-result"')[0];
const group=panel.split('id="dh-fan"')[1].split('</div>')[0];
const input=panel.match(/<input\b[^<>]*\bid="dh-mijia-rh"[^<>]*>/)?.[0];
assert(input,'Missing Mi Home humidity checkbox in the dehumidifier controls');
assert.match(input,/\btype="checkbox"/);
assert.match(input,/\brole="switch"/);
assert.doesNotMatch(input,/data-service=/);
assert.match(group,/data-fan="0"[^>]*>自動/);
assert.match(panel,/data-service="8"[^>]*>[^<]*擺風/);

function element(tag){
  const classes=new Set();
  return {hidden:/\shidden\b/.test(tag),disabled:/\sdisabled\b/.test(tag),
    checked:/\schecked\b/.test(tag),value:'',textContent:'',dataset:{},
    classList:{toggle(k,v){if(v)classes.add(k);else classes.delete(k)},contains:k=>classes.has(k)},
    querySelectorAll:()=>[],querySelector:()=>null,removeAttribute(k){delete this[k]},
    setAttribute(k,v){this[k]=v}};
}
const nodes=new Map();
for(const [tag,id] of html.matchAll(/<[^<>]*\bid="([^"]+)"[^<>]*>/g)){
  assert(!nodes.has(id),id);nodes.set(id,element(tag));
}
const $=id=>{assert(nodes.has(id),id);return nodes.get(id)};
function buttons(markup,attr){
  return [...markup.matchAll(new RegExp('<button\\b[^<>]*data-'+attr+'="(\\d+)"[^<>]*>','g'))].map(([tag,n])=>{
    const b=element(tag);b.dataset[attr]=n;return b;
  });
}
const fans=buttons(group,'fan'),services=buttons(panel,'service');
assert.deepEqual(fans.map(b=>b.dataset.fan),['0','1','2','3','4']);
const swing=services.find(b=>b.dataset.service==='8'),rh=$('dh-mijia-rh');
const ranges=[$('dh-humidity'),$('dh-intensity')];
ranges.forEach((el,i)=>{el.dataset.service=String(i+3);el.closest=()=>null});
const controls=[...services,...fans,...ranges,rh,$('dh-power'),$('dh-mode')];
$('dh-fan').querySelectorAll=sel=>sel==='[data-fan]'?fans:[];
$('dh-controls').querySelectorAll=sel=>{
  if(sel==='button,input,select')return controls;
  if(sel==='[data-service]')return [...services,...ranges];
  const id=sel.match(/data-service="(\d+)"/)?.[1];
  return id?controls.filter(b=>b.dataset.service===id):[];
};
$('dh-controls').querySelector=sel=>$('dh-controls').querySelectorAll(sel)[0]||null;
function all(sel){
  if(sel.includes('#dh-controls button[data-service]'))return services;
  if(sel.startsWith('#device-control button'))return controls;
  if(sel==='input[type=range][data-service]')return ranges;
  return [];
}
const dh={type:'dehumidifier',protocol:'TaiSEIA',model:'SIM-DH',online:true,locked:true,
  status:'connected',power:true,speed:1,services:{0:1,1:1,3:60,4:2,7:65,8:1,10:0,14:1},
  writable_services:[0,1,3,4,8,14]};
assert.match(html,/關閉時固定顯示 25°C/);
const state={ready:true,wifi:true,open:true,mijia_humidity:true,appliance:dh};
let poll,rejectSave=false;
const calls=[];
const script=new vm.Script(html.split('<script>')[1].split('</script>')[0],{filename:'portal.html'});
script.runInNewContext({
  document:{getElementById:$,activeElement:null,querySelectorAll:all},
  URLSearchParams,TextEncoder,AbortController,setInterval:f=>poll=f,setTimeout:()=>0,clearTimeout(){},
  async fetch(path,opts){
    let result={ok:true};
    if(path==='/config')result={token:'test',setup_ap:false};
    else if(path==='/status')result=state;
    else {
      const form=Object.fromEntries(opts.body);
      calls.push({path,method:opts.method,form});
      if(path==='/control'&&form.command==='apple_fan_compat'){
        if(rejectSave)return {ok:false,status:500,text:async()=>'Save failed',json:async()=>({ok:false})};
        state.apple_fan_compat=result.apple_fan_compat=form.value==='1';
      }
      if(path==='/control'&&form.command==='mijia_humidity'){
        if(rejectSave)return {ok:false,status:500,text:async()=>'Save failed',json:async()=>({ok:false})};
        state.mijia_humidity=form.value==='1';
        result.mijia_humidity=state.mijia_humidity;
      }
    }
    return {ok:true,status:200,json:async()=>structuredClone(result)};
  }
},{timeout:1500});
function expectPost(command,value,service){
  const form={token:'test',command,value:String(value)};
  if(service!==undefined)form.service=String(service);
  assert.deepEqual(calls.splice(0),[{path:'/control',method:'POST',form}]);
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const active=b=>b.classList.contains('active');
const selected=()=>fans.filter(active).map(b=>Number(b.dataset.fan));
async function flip(on,fail=false){
  const before=structuredClone(dh),old=state.mijia_humidity;
  assert.equal(rh.checked,old);assert(!rh.disabled);
  rejectSave=fail;rh.checked=on;
  await rh.onchange({target:rh});await tick();
  rejectSave=false;
  expectPost('mijia_humidity',Number(on));
  assert.equal(state.mijia_humidity,fail?old:on);
  assert.equal(rh.checked,state.mijia_humidity);
  assert(!rh.disabled);
  assert.deepEqual(dh,before);
}
(async()=>{
  await tick();
  assert(!$('device-control').hidden&&!$('dh-controls').hidden&&$('ac-controls').hidden);
  assert($('apple-fan-row').hidden && $('apple-fan').disabled);
  assert(active(swing)&&rh.checked);
  assert.deepEqual(selected(),[1]);
  for(const speed of [0,1,2,3,4]){
    const b=fans[speed];
    assert(!b.disabled&&!b.hidden);await b.onclick();
    if(speed===0)expectPost('service',0,14);else expectPost('fan',speed);
    assert.deepEqual(selected(),[dh.speed],'Only readback changes the active fan');
    dh.speed=dh.services[14]=speed;dh.services[8]=Number(speed!==0);await poll();
    assert.deepEqual(selected(),[speed]);assert.equal(active(swing),speed!==0);
    assert(active($('dh-power')));
  }
  for(const value of [0,1]){
    dh.services[8]=value;dh.speed=dh.services[14]=0;await poll();
    assert.deepEqual(selected(),[0]);assert.equal(active(swing),!!value);
    await swing.onclick();expectPost('service',1-value,8);
  }
  dh.writable_services=[0,1,3,4,8];await poll();
  assert(fans.every(b=>b.disabled)&&!swing.disabled);
  dh.writable_services=[0,1,3,4,14];await poll();
  assert(fans.every(b=>!b.disabled)&&swing.disabled);
  state.mijia_humidity=false;await poll();assert(!rh.checked);
  state.mijia_humidity=true;await poll();assert(rh.checked);
  await flip(false,true);await flip(false);await flip(true,true);await flip(true);
  state.appliance={type:'air_conditioner',protocol:'TaiSEIA',online:true,locked:true,status:'connected',
    power:true,mode:1,speed:2,target:24,writable_services:[],services:{}};
  await poll();
  assert(!$('device-control').hidden&&$('dh-controls').hidden&&!$('ac-controls').hidden);
  assert.equal(calls.length,0);
  assert($('apple-fan-row').hidden && $('apple-fan').disabled);
  state.apple_fan_compat=true;state.appliance.speed=0;await poll();
  const apple=$('apple-fan');
  assert(!$('apple-fan-row').hidden && !apple.disabled && apple.checked);
  for(const [wanted,fail] of [[false,true],[false,false],[true,true],[true,false]]){
    const before=structuredClone(state.appliance);const saved=state.apple_fan_compat;
    rejectSave=fail;apple.checked=wanted;await apple.onchange();
    expectPost('apple_fan_compat',wanted?1:0);
    assert.equal(apple.checked,fail?saved:wanted);assert(!apple.disabled);
    await poll();assert.equal(apple.checked,state.apple_fan_compat);
    assert.deepEqual(state.appliance,before);
  }
  state.appliance=dh;await poll();
  assert($('apple-fan-row').hidden&&apple.disabled);
  console.log('PASS: Apple Home slider option only for connected AC, persistence readback, POST, failed save rollback and no appliance writes');
  console.log('PASS: DH Auto via 14=0, fixed fan 1-4, independent swing 8, read-only services, Mi Home humidity POST, rollback and AC visibility');
})().catch(e=>{console.error(e);process.exitCode=1});
