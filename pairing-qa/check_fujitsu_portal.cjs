'use strict';
// Offline projection of the actual AFW01 portal. Run with node check_fujitsu_portal.cjs.
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const html=readFileSync(join(__dirname,'../universal_c6_components/pairing_portal/portal.html'),'utf8');
const js=html.split('<script>')[1].split('</script>')[0];
const script=new vm.Script(js,{filename:'portal.html'});
function element(tag){
  const classes=new Set();
  return {hidden:/\shidden\b/.test(tag),disabled:/\sdisabled\b/.test(tag),
    value:'',textContent:'',dataset:{},
    classList:{toggle(k,v){if(v)classes.add(k);else classes.delete(k)},contains:k=>classes.has(k)},
    querySelectorAll:()=>[],querySelector:()=>null,removeAttribute(k){delete this[k]}};
}
const nodes=new Map();
for(const [tag,id] of html.matchAll(/<[^<>]*\bid="([^"]+)"[^<>]*>/g)){
  assert(!nodes.has(id),id);nodes.set(id,element(tag));
}
const $=id=>{assert(nodes.has(id),id);return nodes.get(id)};
const panel=html.split('id="ac-controls"')[1].split('id="dh-controls"')[0];
function group(attribute){
  return [...panel.matchAll(new RegExp('<button [^<>]*data-'+attribute+'="(\\d+)"[^<>]*>','g'))].map(([tag,n])=>{
    const item=element(tag);item.dataset[attribute]=n;return item;
  });
}
const services=group('service'),fans=group('fan');
const service=n=>services.find(b=>Number(b.dataset.service)===n);
$('ac-fan').querySelectorAll=()=>fans;
$('ac-controls').querySelectorAll=sel=>{
 if(sel==='[data-service]')return services;
 if(sel==='button,input,select')return [...services,...fans,$('ac-vertical'),$('ac-horizontal'),$('ac-mode'),$('ac-target'),$('fu-quiet')];
 const id=sel.match(/data-service="(\d+)"/)?.[1];
 return id&&service(Number(id))?[service(Number(id))]:[];
};
const ac={locked:true,online:false,type:'air_conditioner',protocol:'Fujitsu TFSXW1',status:'fujitsu_init',inverted:true,
  mode:3,fujitsu_mode:3,speed:1,target:24.5,outdoor_temperature:-1.2,
  vertical_swing_available:true,horizontal_swing_available:false,vertical_swing:1,
  writable_services:[26],services:{26:1,27:0}};
let poll;const calls=[];
const state={ready:true,wifi:true,open:true,appliance:ac};
script.runInNewContext({
  document:{getElementById:$,activeElement:null,querySelectorAll:sel=>sel.startsWith('#ac-controls')?services:[]},
  URLSearchParams,TextEncoder,AbortController,setInterval:f=>poll=f,setTimeout:()=>0,clearTimeout(){},
  async fetch(path,opts){
    if(path==='/control')calls.push(Object.fromEntries(opts.body));
    const result=path==='/config'?{token:'test',setup_ap:false}:path==='/status'?state:{ok:true};
    return {ok:true,status:200,json:async()=>structuredClone(result)};
  }
},{timeout:1500});
const active=b=>b.classList.contains('active');
const update=async changes=>{Object.assign(ac,changes);await poll();};
(async()=>{
  await new Promise(resolve=>setImmediate(resolve));
  assert($('device-control').hidden&&$('qr-block').hidden);
  assert.match($('appliance-note').textContent,/雙向反相 9600 8N1/);
  assert.match($('appliance-note').textContent,/兩段初始化/);
  assert(!html.includes('fujitsu_wakeup'));
  await update({status:'fujitsu_cap'});
  assert.match($('appliance-status').textContent,/讀取設備功能/);
  assert.match($('appliance-note').textContent,/運轉狀態/);
  assert($('device-control').hidden&&$('qr-block').hidden);
  await fans[0].onclick();assert.equal(calls.length,0);
  await update({online:true,status:'connected',power:true});
  assert.match($('appliance-info').textContent,/反相 UART · 9600 8N1/);
  assert(!$('device-control').hidden&&!$('qr-block').hidden);
  assert(fans.every(b=>!b.disabled)&&!$('ac-mode').disabled&&!$('ac-target').disabled);
  await $('ac-power').onclick();
  assert.deepEqual(calls.pop(),{token:'test',command:'power',value:'0'});
  for (const value of ['1','3','4','7','8','0']) {
    $('ac-mode').value=value;await $('ac-mode').onchange();
    assert.deepEqual(calls.pop(),{token:'test',command:'mode',value});
  }
  assert.match($('device-control-caption').textContent,/富士通/);
  assert($('ac-energy').hidden&&$('ac-timers').hidden&&!$('fu-outdoor').hidden);
  assert.equal($('fu-outdoor-value').textContent,'-1.2 °C');
  assert.equal($('ac-target-value').textContent,'24.5 °C');
  assert.equal($('ac-target').min,'18');assert.equal($('ac-target').step,'0.5');
  $('ac-target').value='23.5';await $('ac-target').onchange();
  assert.deepEqual(calls.pop(),{token:'test',command:'target_x10',value:'235'});
  assert(active($('fu-quiet'))&&!$('fu-quiet').hidden&&!fans.some(active));
  await $('fu-quiet').onclick();
  assert.deepEqual(calls.pop(),{token:'test',command:'fan',value:'4'});
  for(const [speed,choice] of [[0,0],[2,1],[3,2],[4,3]]){
    await update({speed});
    assert(active(fans[choice])&&!active($('fu-quiet')));
    await fans[choice].onclick();
    assert.deepEqual(calls.pop(),{token:'test',command:'fan',value:String(choice)});
  }
  assert(active($('ac-vertical'))&&!$('ac-vertical').disabled&&$('ac-horizontal').hidden);
  await $('ac-vertical').onclick();
  assert.deepEqual(calls.pop(),{token:'test',command:'vertical',value:'0'});
  assert.deepEqual(services.filter(b=>!b.hidden).map(b=>b.dataset.service),['26']);
  assert(active(service(26)));await service(26).onclick();
  assert.deepEqual(calls.pop(),{token:'test',command:'service',value:'0',service:'26'});
  await update({mode:0,fujitsu_mode:4,target:16.5,writable_services:[27],horizontal_swing_available:true,outdoor_temperature:null});
  assert.equal($('ac-target').min,'16');assert.equal($('ac-target-value').textContent,'16.5 °C');
  assert.equal($('fu-outdoor-value').textContent,'—');
  assert(!$('ac-horizontal').disabled&&!$('ac-horizontal').hidden);
  await $('ac-horizontal').onclick();
  assert.deepEqual(calls.pop(),{token:'test',command:'horizontal',value:'1'});
  assert(!service(27).hidden&&service(26).hidden);await service(27).onclick();
  assert.deepEqual(calls.pop(),{token:'test',command:'service',value:'1',service:'27'});
  await update({fujitsu_locked:true});
  assert($('ac-mode').disabled&&$('ac-target').disabled&&$('fu-quiet').disabled&&fans.every(b=>b.disabled)&&service(27).disabled);
  assert(!$('ac-power').disabled&&!$('ac-horizontal').disabled&&!$('ac-vertical').disabled);
  await update({mode:7,fujitsu_mode:7,fujitsu_locked:false,writable_services:[],horizontal_swing_available:false,vertical_swing_available:false});
  assert($('ac-swing').hidden&&$('ac-services').hidden&&$('ac-target').disabled);
  await $('ac-target').onchange();assert.equal(calls.length,0);
  await update({protocol:'TaiSEIA',mode:3,target:20,writable_services:[30],speed:1});
  assert($('fu-quiet').hidden&&$('fu-outdoor').hidden&&!$('ac-energy').hidden&&!$('ac-timers').hidden);
  assert(!$('ac-swing').hidden&&!$('ac-services').hidden&&!service(30).disabled&&active(fans[1]));
  assert.equal($('ac-target').step,'1');assert.equal($('ac-target').min,'16');
  await $('ac-target').onchange();assert.deepEqual(calls.pop(),{token:'test',command:'target',value:'20'});
  console.log('PASS: Fujitsu Init1/Init2, CAP, five modes + off, 0.5 °C, fan + Quiet, swing, service capabilities, protection, outdoor, TaiSEIA fallback');
})().catch(e=>{console.error(e);process.exitCode=1});
