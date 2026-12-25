'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs');
const html=fs.readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const view=fs.readFileSync(__dirname+'/../lan-kit/head/view.js','utf8');
const ZoomScan=require('../lan-kit/head/zoom.js');
const preview=new Function(view.slice(view.indexOf('  let shown='),view.indexOf('  let preview='))+';return previewFrame')();
const scan=new ZoomScan(),face=[.5,.5,.07,.14];
let probes=0,shown=0;
for(let t=0;t<6000;t+=125){
 scan.update(t,[face],face);
 const r=scan.next(t,1280,0,1,384,true);
 if(r.w===1)probes++;
 if(preview(r,t)){shown++;assert(r.w<1)}
}
assert(probes>5&&shown>30);
assert(preview({state:'RECOVERY',w:1},7000));
assert(preview({state:'FIXED',w:1},7001));
const cameraMotion=new Function('span','glassH',html.slice(html.indexOf('function cameraMotion'),html.indexOf('let followEye'))+';return cameraMotion')(12,.26775);
for(const fps of [15,24,30,60]){
 const follow=cameraMotion(),dt=1000/fps;
 let last=[6,.5,2/.26775];
 for(let n=0;n<=fps*14;n++){
   const target=n<fps*4?[1,1.5,.42/.26775]:n<fps*9?[10,-.8,3.4/.26775]:[6,.5,2/.26775];
   const pos=follow([...target,6],dt*n);
   for(let i=0;i<3;i++){
     assert(Math.abs(pos[i]-last[i])*.26775*fps<=[.85,.29,.58][i]+1e-6);
     if(n===fps*14)assert(Math.abs(pos[i]-target[i])<.001);
   }
   last=pos;
 }
}
console.log('Wide probes retained off preview, bounded camera motion at 15–60 fps OK');
// A zero-width neutral sample must not send the camera to the far limit.
const buffer=[],window={},clock={now:()=>1000};
new Function('window','buffer','performance','const rtt=null;'+view.slice(view.indexOf('  let lastMs='),view.indexOf('  window.cameraMetrics=')))(window,buffer,clock);
buffer.push({now:900,received:900,eye:[3,0,0,0,...Array(12).fill(0)]},
            {now:1000,received:1000,eye:[4,.2,.07,.2,...Array(12).fill(0)]});
clock.now=()=>1070;
assert.equal(window.aquariumEye()[2],.07);
buffer.push({now:1100,received:1100,eye:buffer[0].eye});
clock.now=()=>1170;
assert.equal(window.aquariumEye()[2],.07);

// A confirmed walk can catch up faster, but only on matching axes.
for(const fps of [15,30,60]){
 const follow=cameraMotion(),dt=1000/fps;
 follow([6,.5,2/.26775],0,.04);
 const pos=follow([12,-3,4/.26775],dt,.04,[1,1,1]);
 const speeds=pos.map((x,i)=>Math.abs(x-[6,.5,2/.26775][i])*.26775/Math.min(.065,dt/1000));
 for(const [i,v] of [1.85,.29,1.35].entries())assert(Math.abs(speeds[i]-v)<1e-6);
}
buffer.push({now:1200,received:1200,eye:[4,.2,.07,1,...Array(12).fill(0)],walk:[1,0,0]});
clock.now=()=>1320;
window.aquariumEye();
assert.deepEqual(window.walkDirection,[1,0,0]);
clock.now=()=>1600;
window.aquariumEye();
assert.equal(window.walkDirection,null);

// Simulated 1 m/s walking, then an abrupt stop and a reversal. Units in cm.
const motionCm=new Function('span','glassH',html.slice(html.indexOf('function cameraMotion'),html.indexOf('let followEye'))+';return cameraMotion')(0,.01);
for(const fps of [15,30,60]){
 const follow=motionCm(),baseline=motionCm();
 let peak=0;
 for(let n=0;n<=3*fps;n++){
   const t=n/fps,x=Math.min(t,1)*100-Math.max(0,t-2)*100;
   const sign=t>2?-1:1,dir=[sign,0,0],lead=[sign*12,0,0];
   const latest=[t>2?x-12:Math.min(x+12,100),.5,200];
   const orig=baseline([x,.5,200],t*1000,.04,dir)[0];
   const pos=follow([x,.5,200],t*1000,.04,dir,lead,1,latest)[0];
   if(t>.5&&t<.8)assert(pos>orig+7&&pos<=x+12);
   if(t>=1&&t<=2)peak=Math.max(peak,pos);
   if(t===2)assert(Math.abs(pos-100)<.01);
   if(t>2.5)assert(pos<orig-7&&pos>=x-12);
 }
 assert(peak<=102);
}
buffer.at(-1).leadCm=[12,0,0];
clock.now=()=>1320;
window.aquariumEye();
assert.deepEqual(window.walkLead,[12,0,0]);
clock.now=()=>1560;
window.aquariumEye();
assert.equal(window.walkLatest,null);
assert.equal(window.walkLead,null);

for(const tau of [0,.04]){
 const home=[-45,-15,290,0],tracking=[60,10,140,0];
 const follow=motionCm(home);
 assert.deepEqual(follow(tracking.slice(),0,tau),home);
 for(let i=1;i<=360;i++)follow(tracking.slice(),i*20,tau);
 let previous=tracking;
 for(let i=361;i<=720;i++){
   const pos=follow(home.slice(),i*20,tau);
   for(let j=0;j<3;j++)assert(Math.abs(pos[j]-previous[j])<=1.71);
   previous=pos;
 }
 for(let j=0;j<3;j++)assert(Math.abs(previous[j]-home[j])<.001);
}
