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
