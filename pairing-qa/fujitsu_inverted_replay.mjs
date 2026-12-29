// Offline. Set AFW01_FUJITSU_TRACE=trace.json while running the UART workflow,
// then run node fujitsu_inverted_replay.mjs path/to/lab/dist [trace.json].
// Without a trace file, the same checks run on short reference transactions.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const [, , dist, requestFile] = process.argv;
assert(dist && process.argv.length <= 4, 'Expected a TaiSEIA Lab v1.5.6 dist directory and optional AFW01 trace.json');
const load = name => import(pathToFileURL(resolve(dist, name + '.js')));
const {Burst24,Direct24,encode24} = await load('ch34024');
const {FujitsuEngine} = await load('fujitsu');


// Build requests independently of the simulator's fingerprint lookup.
const word = n => [n >>> 8, n & 255];
const u16 = (bytes, i) => bytes[i] * 256 + bytes[i+1];
const checksum = body => (0xffff - body.reduce((sum, b) => sum + b, 0)) & 0xffff;
function frame(cmd, payload) {
  const body = [cmd, 0, 0, 0, payload.length, ...payload];
  return [...body, ...word(checksum(body))];
}
function validate(bytes, where) {
  assert(Array.isArray(bytes) && bytes.every(b => Number.isInteger(b) && b >= 0 && b <= 255), where);
  assert(bytes.length >= 8 && bytes.length <= 128, where);
  assert.deepEqual(bytes.slice(1,4), [0,0,0], where);
  assert.equal(bytes[4]+7, bytes.length, where + ' payload length');
  assert.equal(u16(bytes, bytes.length-2), checksum(bytes.slice(0,-2)), where + ' checksum');
}
const groups = {
  CAP:[0x0130,0x0131,0x0142,0x0143,0x0150,0x0151,0x0152,0x0153,0x0170,0x0171,0x0193],
  A:[0x1000,0x1001,0x1002,0x1003,0x1011,0x1023,0x10a0,0x10a9,0x1033],
  B:[0x1100,0x1101,0x1102,0x1108,0x1120,0x1121,0x1144,0x2020,0x2021]
};
const read = ids => frame(3, ids.flatMap(word));
const expected = {Init1:frame(0,[0,0,0,0]), Init2:frame(1,[0,4,0,1])};
for (const [name, ids] of Object.entries(groups)) expected[name] = read(ids);
const {Init1,Init2,CAP,A,B} = expected;
const write = (id,value) => frame(2,[...word(id),...word(value)]);
const start=[Init1,Init2,CAP,A,B,A];
const trace=requestFile ? JSON.parse(readFileSync(requestFile,'utf8').replace(/^\uFEFF/,'')) : [
  ...start,write(0x1000,0),read([0x1000]),write(0x1001,4),write(0x1000,1),
  write(0x1002,165),write(0x1003,11),read([0x1001,0x1000,0x1002,0x1003]),B,A
];
assert.deepEqual(trace.slice(0,start.length),start,'C3 handshake and two A samples');
assert.deepEqual(trace.slice(-2),[B,A],'B/A resumes after write batches');

// Independently sample an inverted 9600 8N1 line at 24000 8N1. The adapter
// may pass framing errors here. This is a digital model, not a USB test.
function sample(tx) {
  const line=[0];
  for(const b of tx){
    line.push(1);
    for(let n=0;n<8;n++)line.push(1-(b>>n&1));
    line.push(0);
  }
  const input=[];
  for(let edge=1;edge<line.length;edge++){
    if(!line[edge-1]||line[edge])continue;
    let b=0;
    for(let n=0;n<8;n++)b|=(line[edge+Math.floor((n+1.5)*9600/24000)]??0)<<n;
    input.push(b);
    edge+=3;
  }
  return input;
}
function receive(raw){
  const line=[];
  for(const b of raw)line.push(0,...Array.from({length:8},(_,i)=>b>>i&1),1);
  const bytes=[];
  for(let i=0;i+30<=line.length;i+=30){
    const center=k=>line[i+Math.floor(5+(k+.5)*24000/9600)];
    assert.equal(center(0),1);assert.equal(center(9),0);
    let b=0;
    for(let k=0;k<8;k++)b|=(1-center(k+1))<<k;
    bytes.push(b);
  }
  return bytes;
}
function replay(requests){
  const engine=new FujitsuEngine();
  for(const [id,value] of [[0x1000,1],[0x1002,245],[0x1003,8]])engine.service(id).raw=value;
  const link=new Direct24(),decoded=[],pending=new Map();
  assert.equal(link.match(sample(write(0x1000,1))),null);
  assert.equal(link.match(sample(CAP)),null);
  const stream=new Burst24((raw,bad)=>{
    assert(!bad,'unexpected invalid USB burst');
    decoded.push(link.match(raw));
  },raw=>link.complete(raw));
  let largest=0;
  requests.forEach((tx,i)=>{
    const context='request '+(i+1);
    validate(tx,context);
    const raw=sample(tx);
    for(const byte of raw.slice(0,-1))stream.accept([byte]);
    assert.equal(decoded.length,i,'early recognition at '+context);
    stream.accept(raw.slice(-1));
    assert.equal(decoded.length,i+1,'did not finish before idle timer at '+context);
    const row=decoded[i];
    assert(row,'unrecognized '+context);
    assert.deepEqual([...row.bytes],tx,'ambiguous recognition at '+context);
    const result=engine.handle(row.bytes);
    assert(result.accepted,context+' '+result.reason);
    assert.equal(result.responses.length,1);
    const response=[...result.responses[0]];
    validate(response,context+' reply');
    assert.equal(response[0],tx[0]);assert.equal(response[5],1);
    const wire=encode24(response);
    assert.equal(wire.length,2*(response.length*3+2));
    for(let copy=0;copy<2;copy++){
      const payload=wire.slice(copy*wire.length/2,(copy+1)*wire.length/2);
      assert.deepEqual(receive(payload),response,context+' inverted return copy '+copy);
    }
    if(tx[0]===2){
      assert.equal(tx[4],4,'one register per write');
      pending.set(u16(tx,5),u16(tx,7));
    }else if(pending.size){
      assert.equal(row.name,'Verify');
      assert.deepEqual(tx,read([...pending.keys()]),'verification order');
      const payload=[1];
      for(const [id,v] of pending)payload.push(...word(id),...word(v));
      assert.deepEqual(response,frame(3,payload),'readback values');
      largest=Math.max(largest,pending.size);
      pending.clear();
    }else if(tx[0]===3){
      const fields=[1];
      for(let j=5;j<tx.length-2;j+=2){
        const id=u16(tx,j);fields.push(...word(id),...word(engine.value(id)));
      }
      assert.deepEqual(response,frame(3,fields),'status register order');
    }
  });
  stream.reset();
  assert.equal(link.family,'ESPHome');assert(link.ready);
  assert.equal(pending.size,0);
  assert(link.writes>0 && link.verifies>0);
  return {writes:link.writes,verifies:link.verifies,largest};
}
const {writes,verifies,largest}=replay(trace);
assert.equal(largest,4);
replay([Init1,Init2,CAP,write(0x1000,0),read([0x1000]),A,B,A]);
console.log('PASS '+(requestFile?'AFW01 UART trace':'reference trace')+' / TaiSEIA Lab Direct24: '+trace.length+
  ' requests, '+writes+' single writes, '+verifies+' ordered verifications, largest '+largest+
  ' registers, both inverted return copies, early write after CAP');
