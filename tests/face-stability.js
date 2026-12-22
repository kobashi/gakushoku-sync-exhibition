'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs');
const js=fs.readFileSync(__dirname+'/../lan-kit/head/view.js','utf8');
const track=new Function(`
 let probeUntil=0,previous=[],lock=null,observed=0,measured=0,captured=0,region={};
 const performance={now:()=>captured};
 ${js.slice(js.indexOf('  function near('),js.indexOf('  function observation('))}
 return (box,probe=false)=>{
   region.probe=probe;captured+=125;confirm([box]);return lock;
 };
`)();
const box=[.35,.42,.07,.14];
track(box);
assert.deepEqual(track(box),box);
for(let i=1;i<=40;i++){
 const probe=i%5===0;
 const result=track(probe?[.36,.41,.076,.16]:box,probe);
 assert.deepEqual(result,box);
}
// 2 Hz jitter at 8 fps, then a slow walk and a new nearer visitor.
let peak=0;
for(let i=0;i<80;i++){
 const x=box[0]+.006*Math.sin(i*Math.PI/2);
 const result=track([x,...box.slice(1)]);
 peak=Math.max(peak,Math.abs(result[0]-box[0]));
}
assert(peak<.0025);
for(let i=1;i<=20;i++){
 const x=box[0]+.014*i;
 const result=track([x,...box.slice(1)]);
 assert(x-result[0]<.012);
}
const closer=[.22,.52,.13,.24];
track(closer,true);
assert.deepEqual(track(closer),closer);
console.log('Wide checks, 2 Hz jitter, slow walk and nearer candidate OK');
