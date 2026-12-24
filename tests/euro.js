'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs');
const read=name=>fs.readFileSync(__dirname+'/../lan-kit/'+name,'utf8');
const worker=read('head/detect.js'),view=read('head/view.js'),html=read('aquarium.html');
const locate=new Function(worker.slice(0,worker.indexOf('async function yunet'))+';return landmarkFace')();
const face={x:100,y:80,width:50,height:70};
const raw=locate(face,400,200);
assert.deepEqual(raw,[.25,.4,.125,.35]);
assert.deepEqual(locate({...face,k:[95,71,98,71,100,80]},400,200),raw);
const key=locate({...face,k:[91,71,113,71,101,80]},400,200);
assert(key[0]>.25&&key[0]<.26&&key[2]>.125);
const eyes=locate({...face,k:[91,71,113,71,101,80]},400,200,true);
assert.deepEqual(eyes.slice(0,2),[102/400,71/200]);
assert.equal(locate(face,400,200,true)[1],(80-.12*70)/200);
const track=new Function(`
 let probeUntil=0,previous=[],lock=null,observed=0,measured=0,captured=0,region={euro:true};
 const performance={now:()=>captured};
 ${view.slice(view.indexOf('  let history3='),view.indexOf('  function observation('))}
 return (x,probe=false)=>{captured+=125;region.probe=probe;confirm([[x,.5,.08,.13]]);return lock?.[0]};
`)();
track(.5);track(.5);track(.5);
assert.equal(track(.55),.5);
assert.equal(track(.5),.5);
assert.equal(track(.52,true),.5);
assert.equal(track(.51),.51);
assert.equal(track(.52),.51);
const cameraMotion=new Function('span','glassH',html.slice(html.indexOf('function cameraMotion'),html.indexOf('let followEye'))+';return cameraMotion')(12,.26775);
for(const fps of [15,30,60]){
 const follow=cameraMotion();
 let prev=[6,.5,2/.26775];
 for(let n=0;n<=fps*12;n++){
   const dest=n<fps*4?[2,1,3/.26775]:[6,.5,2/.26775];
   const pos=follow(dest.slice(),n*1000/fps,n<fps*8?.04:0);
   for(let i=0;i<3;i++)assert(Math.abs(pos[i]-prev[i])*.26775*fps<=[.85,.29,.58][i]+1e-6);
   prev=pos;
 }
 assert(Math.abs(prev[0]-6)<1e-5);
}
console.log('Euro landmarks, median and bounded rendering OK');
