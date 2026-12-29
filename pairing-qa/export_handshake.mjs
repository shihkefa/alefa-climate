// Offline replay fixtures. Input is the dist/ directory of taiseia-device-lab v1.5.6.
// node pairing-qa/export_handshake.mjs path/to/taiseia-device-lab/dist
// Brand fields for TaiSEIA are synthetic labels, not captures from real units.
import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
const load = name => import(pathToFileURL(resolve(process.argv[2] || 'simulator-fixes/lab-fujitsu-155/dist',name+'.js')));
const {PROFILES}=await load('catalog');
const {DeviceEngine,frame}=await load('protocol');
const {S21Engine,frameS21}=await load('s21');
const {CN105Engine,connectCN105,queryCN105}=await load('cn105');
const {X50AEngine,connectX50A,queryX50A}=await load('x50a');
const {FujitsuEngine,initFujitsu,readFujitsu}=await load('fujitsu');
const {GreeEngine,checksumGree}=await load('gree');
const {MideaEngine,crcMidea,checksumMidea}=await load('midea');
const samples=[];
function add(name,slot,profile,engine,queries){
  const steps=[];
  for(const query of queries){
    const tx=typeof query==='function'?query(steps.at(-1)?.rx):query;
    const r=engine.handle(Uint8Array.from(tx));
    assert(r.accepted,name+' '+r.reason);
    assert(!r.change&&!r.changes?.length,name+' probe changed state');
    const rx=(r.responses??[r.response]).flatMap(part=>Array.from(part));
    assert(rx.length>0);
    steps.push({tx:Array.from(tx),rx});
  }
  samples.push({name,slot,profile,steps});
}
for(const p of PROFILES){
  const profile=({1:'TAI_AC',4:'TAI_DEHUM'})[p.saId]??'NONE';
  const devices=profile==='NONE'?[p.brand]:[p.brand,'HITACHI','Panasonic','DAIKIN'];
  for(const brand of devices){
    const servicesFormat=brand==='Panasonic'?'bare':'standard';
    add(brand+' '+p.model,0,profile,new DeviceEngine({...p,brand,servicesFormat}),
        [0,4,4,5,6,7,8,8,4].map(id=>frame(0,id,65535)));
  }
}
add('Daikin S21',2,'S21_AC',new S21Engine(),['F1','F1','FC'].map(cmd=>frameS21(cmd)));
add('Mitsubishi Electric CN105',4,'CN105_AC',new CN105Engine(),[connectCN105(),queryCN105(2),queryCN105(2)]);
add('Daikin X50A',6,'X50_AC',new X50AEngine(),[connectX50A(),...[0xba,0xbb,0xca,0xca].map(cmd=>queryX50A(cmd))]);
function greeQuery(last){
  const b=new Uint8Array(50);
  b.set([126,126,47,1]); b[11]=b[43]=2; b[15]=8;
  if(last){
    for(const [id,mask] of [[8,251],[9,240],[10,15],[11,192],[12,247],[13,48],[15,64],[20,8]])b[id]|=last[id]&mask;
    if((last[4]|last[10])&4){b[4]=4;b[10]|=4;}
  }
  b[49]=checksumGree(b.slice(2,49));return b;
}
add('Gree',8,'GREE_AC',new GreeEngine(),[greeQuery,greeQuery]);
function mideaQuery(seq){
  const b=new Uint8Array(34);
  b.set([170,33,172,33^172,0,0,0,0,3,3,65,129,0,255,3,255,0,2]);
  b[30]=3;b[31]=seq;b[32]=crcMidea(b.slice(10,32));b[33]=checksumMidea(b.slice(1,33));return b;
}
add('Midea',9,'MIDEA_AC',new MideaEngine(),[mideaQuery(0),mideaQuery(1)]);
// C3 martinhladil/esphome_fujitsu_ac query order. Replay the complete
// two-status acquisition through the same CH340 recognizer as the web UI.
const {Direct24,sample24}=await load('ch34024');
const session=new Direct24();
const cap=[0x130,0x131,0x142,0x143,0x150,0x151,0x152,0x153,0x170,0x171,0x193];
const a=[0x1000,0x1001,0x1002,0x1003,0x1011,0x1023,0x10a0,0x10a9,0x1033];
const b=[0x1100,0x1101,0x1102,0x1108,0x1120,0x1121,0x1144,0x2020,0x2021];
const requests=[initFujitsu(1),initFujitsu(2),...[cap,a,b,a].map(readFujitsu)];
for(const request of requests)assert.deepEqual(session.match(sample24(request))?.bytes,request);
assert(session.ready&&session.family==='ESPHome');
add('Fujitsu TFSXW1',10,'FUJITSU_AC',new FujitsuEngine(),requests);

// Reverse check: a foreign discovery query must never return a response or
// mutate simulated appliance state. Count repeated steps as transactions.
const models=[...PROFILES.map(p=>[0,()=>new DeviceEngine(p)]),
  [2,()=>new S21Engine()],[4,()=>new CN105Engine()],[6,()=>new X50AEngine()],
  [8,()=>new GreeEngine()],[9,()=>new MideaEngine()],[10,()=>new FujitsuEngine()]];
let foreign=0;
for(const [slot,make] of models)for(const sample of samples){
  if(slot===sample.slot)continue;
  const unit=make(),before=JSON.stringify(unit.profile);
  for(const {tx} of sample.steps){
    const r=unit.handle(Uint8Array.from(tx));
    assert(!r.accepted&&!r.response&&!r.responses?.length&&!r.change&&!r.changes?.length);
    assert.equal(JSON.stringify(unit.profile),before);
    foreign++;
  }
}
console.log(foreign+' foreign discovery packets rejected with profiles unchanged');
for(const sample of samples)console.log(sample.name,sample.profile,sample.steps.map(s=>s.rx.length).join('/'));
writeFileSync(new URL('handshake_samples.json',import.meta.url),'[\n'+samples.map(s=>JSON.stringify(s)).join(',\n')+'\n]\n');

