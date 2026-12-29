'use strict';
// Run the embedded AFW01 controls against simulated status and HTTP responses.
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
const {gunzipSync}=require('node:zlib');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const dir=join(__dirname,'../universal_c6_components/pairing_portal');
const html=readFileSync(join(dir,'portal.html'),'utf8');
const packed=readFileSync(join(dir,'portal_ui.h'),'utf8').match(/0x[0-9a-f]{2}/gi);
assert(gunzipSync(Buffer.from(packed.map(Number))).toString()===html,'Embedded portal out of date');
const tags=new Map(),calls=[];
function element(tag){
  const classes=new Set();
  return {hidden:/\shidden\b/.test(tag),disabled:/\sdisabled\b/.test(tag),
    value:'',textContent:'',dataset:{},querySelectorAll:()=>[],querySelector:()=>null,
    classList:{toggle(k,v){if(v)classes.add(k);else classes.delete(k)},contains:k=>classes.has(k)},
    removeAttribute(k){delete this[k]}};
}
for(const [tag,id] of html.matchAll(/<[^<>]*\bid="([^"]+)"[^<>]*>/g))tags.set(id,element(tag));
const $=id=>{assert(tags.has(id),id);return tags.get(id)};
const panel=html.split('id="ac-controls"')[1].split('id="dh-controls"')[0];
const group=field=>[...panel.matchAll(new RegExp('<[^<>]*data-'+field+'="([0-9]+)"[^<>]*>','g'))]
  .map(([tag,n])=>{const b=element(tag);b.dataset[field]=n;return b});
const fans=group('fan'),services=group('service');
const buttons=[...fans,...services,$('ac-mode'),$('ac-power'),$('ac-vertical'),$('ac-horizontal'),$('ac-target')];
$('ac-fan').querySelectorAll=()=>fans;
$('ac-controls').querySelectorAll=sel=>sel==='[data-service]'?services:sel==='button,input,select'?buttons:[];
const ac={type:'air_conditioner',locked:false,online:false,status:'detecting',protocol:'Unknown'};
let poll;
new vm.Script(html.split('<script>')[1].split('</script>')[0],{filename:'portal.html'}).runInNewContext({
  document:{activeElement:null,getElementById:$,querySelectorAll:sel=>sel.startsWith('#device-control')?buttons:[]},
  URLSearchParams,TextEncoder,AbortController,setInterval:f=>poll=f,setTimeout:()=>0,clearTimeout(){},
  async fetch(path,opts){
    if(path==='/control')calls.push(Object.fromEntries(opts.body));
    const result=path==='/config'?{token:'test',setup_ap:false}:path==='/status'?
      {ready:true,wifi:true,open:true,appliance:ac}:{ok:true};
    return {ok:true,status:200,json:async()=>structuredClone(result)};
  }
},{timeout:1500});
const active=b=>b.classList.contains('active');
const refresh=async changes=>{Object.assign(ac,changes);await poll();assert($('connection-note').hidden)};
const sent=(command,value)=>assert.deepEqual(calls.splice(0),[{token:'test',command,value:String(value)}]);
(async()=>{
  await new Promise(resolve=>setImmediate(resolve));
  assert($('device-control').hidden&&$('qr-block').hidden);
  assert.deepEqual(fans.map(b=>+b.dataset.fan),[0,1,2,3]);
  assert.match(panel,/id="ac-target"[^>]+min="16" max="30" step="1"/);
  for(const [protocol,name] of [['Gree','格力'],['Midea','美的']]){
    await refresh({online:true,locked:true,status:'connected',protocol,power:true,mode:3,ac_mode:3,
      target:24,return_air_temperature:26.5,speed:0,vertical_swing:1,horizontal_swing:0,
      vertical_swing_available:true,horizontal_swing_available:true,writable_services:[14,16]});
    assert(!$('device-control').hidden&&!$('ac-controls').hidden&&$('dh-controls').hidden);
    assert($('device-control-caption').textContent.includes(name));
    assert(!$('device-control-caption').textContent.includes('大金'));
    assert.equal($('sensor-temperature').textContent,'26.5');
    assert.equal($('ac-mode').value,'3');
    for(const id of ['ac-energy','ac-timers','ac-services','fu-outdoor','fu-quiet'])assert($(id).hidden,id);
    assert(services.every(b=>b.hidden&&b.disabled));
    assert(active($('ac-power')));await $('ac-power').onclick();sent('power',0);
    await refresh({power:false,mode:0,ac_mode:4});
    assert.match($('device-control-caption').textContent,/上次模式為暖氣/);
    assert.equal($('ac-mode').value,'0');
    await $('ac-power').onclick();sent('power',1);
    await refresh({power:true,mode:3,ac_mode:3});
    for(const mode of [1,3,4,7,8,0]){
      $('ac-mode').value=String(mode);await $('ac-mode').onchange();sent('mode',mode);
    }
    for(const target of [16,24,30]){
      await refresh({target,mode:7,ac_mode:7});
      assert(!$('ac-target').disabled);
      assert.equal($('ac-target').step,'1');
      assert.equal($('ac-target-value').textContent,target+' °C');
      await $('ac-target').onchange();sent('target',target);
    }
    for(const [target,knob] of [[15,16],[24.5,25],[31,30]]){
      await refresh({target});assert(!$('ac-target').disabled);
      assert.equal($('ac-target-value').textContent,target+' °C');
      assert.equal($('ac-target').value,String(knob));
    }
    await refresh({target:null});assert($('ac-target').disabled);
    await $('ac-target').onchange();assert.equal(calls.length,0);
    for(const [speed,choice] of [[0,0],[2,1],[3,2],[4,3]]){
      await refresh({mode:3,ac_mode:3,target:24,speed});
      assert(active(fans[choice])&&!fans[choice].disabled);
      await fans[choice].onclick();sent('fan',choice);
    }
    const fixed=protocol==='Gree'?1:0;
    await refresh({fixed_fan:fixed});
    assert(fans.every(b=>b.disabled===(+b.dataset.fan!==fixed)));
    assert.match($('device-control-caption').textContent,/固定使用/);
    await refresh({fixed_fan:-1});assert(fans.every(b=>!b.disabled));
    assert(!$('ac-swing').hidden&&!$('ac-vertical').disabled&&!$('ac-horizontal').disabled);
    await $('ac-vertical').onclick();sent('vertical',0);
    await $('ac-horizontal').onclick();sent('horizontal',1);
    await refresh({vertical_swing_available:false});assert($('ac-vertical').hidden&&!$('ac-horizontal').hidden);
    await refresh({horizontal_swing_available:false});assert($('ac-swing').hidden);
    await refresh({vertical_swing_available:undefined,horizontal_swing_available:undefined,
      vertical_swing:null,horizontal_swing:null,services:{14:0,16:1}});
    assert(!$('ac-swing').hidden&&!active($('ac-vertical'))&&active($('ac-horizontal')));
    await refresh({online:false,status:'no_response'});assert($('device-control').hidden);
    await $('ac-power').onclick();assert.equal(calls.length,0);
  }
  await refresh({online:true,status:'connected',protocol:'TaiSEIA',writable_services:[30]});
  assert(!$('ac-timers').hidden&&!$('ac-energy').hidden&&!$('ac-services').hidden);
  console.log('PASS: embedded Gree/Midea portal, detection, modes, temperature, fan, swing, capability filtering and disconnect');
})().catch(err=>{console.error(err);process.exitCode=1});
