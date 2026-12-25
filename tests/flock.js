// Evaluate the actual wall-space paths at multiple client frame rates.
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const block=html.slice(html.indexOf('const routes='),html.indexOf('// Three depth bands'));
const make=new Function('water','span',`
const TAU=Math.PI*2,sin=Math.sin,cos=Math.cos,mod=(x,d)=>x-d*Math.floor(x/d);
${block}
return {school,routes};
`);
const water={fish:15,runs:0},span=11.15;
const {school,routes}=make(water,span);
const dx=(a,b)=>Math.min(Math.abs(a.x-b.x),span+.4-Math.abs(a.x-b.x));
function spread(fish){
 let sum=0,n=0;
 for(const a of fish)for(const b of fish)if(a.i<b.i&&routes[a.i]===routes[b.i]){
   sum+=Math.hypot(dx(a,b),a.y-b.y,a.depth-b.depth);n++;
 }
 return sum/n;
}
for(const count of [0,2,5,10,15]){
 water.fish=count;
 assert.equal(school(2,Infinity).length,count);
}
let calm=0,alarm=0,min=Infinity,max=0;
for(let i=0;i<600;i++){
 const t=1.78e9+i*.7;
 const rest=school(t,Infinity),alert=school(t,1.2);
 const s=spread(rest);
 calm+=s;alarm+=spread(alert);min=Math.min(min,s);max=Math.max(max,s);
 for(const p of [...rest,...alert]){
   for(const k of ['x','y','r','phase','angle','yaw','effort','depth'])assert(Number.isFinite(p[k]));
   assert(p.y>0&&p.y<1&&p.depth>=0&&p.depth<=1&&p.r<.17);
 }
}
console.log('Mean distance within groups: calm',calm/600,'alarm',alarm/600,'range',min,max);
assert(alarm>calm*1.2);
assert(max-min>.14);
const other=make({...water},span);
for(let i=0;i<9*24;i++)other.school(32+i/24,i/24);
assert.deepEqual(other.school(40,8),school(40,8));
const end=school(40,9);
water.runs++;
for(const p of school(40,0)){
 const last=end[p.i];
 for(const key of ['x','y','depth','r','angle','yaw','effort'])assert(Math.abs(p[key]-last[key])<1e-8,key);
 assert(Math.abs(Math.sin(p.phase)-Math.sin(last.phase))<1e-8);
}
water.fish=water.tropical=50;
let free=0,close=0,n=0;
for(let j=0;j<100;j++){
 const t=1780000000+j*1.75,id=j%6,target=8/9+id*(span-16/9)/5;
 const visits=Array(12).fill(0);
 visits[id]=1;
 const rest=school(t,Infinity),near=school(t,Infinity,visits);
 assert.equal(near.length,100);
 assert.equal(near.filter(p=>p.i>=50).length,50);
 assert.deepEqual(school(t,1.2,visits),school(t,1.2));
 for(let i=0;i<100;i++){
   const p=near[i];
   assert([p.x,p.y,p.r,p.depth,p.phase,p.effort,p.angle,p.yaw].every(Number.isFinite));
   assert(p.depth>=0&&p.depth<=1);
   assert.equal(p.x,rest[i].x);
   if(Math.abs(p.x-target)<.45){free+=rest[i].depth;close+=p.depth;n++}
 }
}
assert(close<free*.45);
console.log('100 fish, mean depth at visited waypoint',free/n,close/n);
for(const speed of [.6,1,1.4]){
 water.speed=speed;
 water.runs=0;
 let prev;
 for(let f=0;f<720;f++){
   const seconds=f/24,age=seconds-9;
   const visits=Array.from({length:6},(_,k)=>.5+.5*Math.sin(seconds*.5+k));
   const next=school(1.78e9+seconds*speed,age,visits);
   if(prev)for(const p of next){
     const delta=(p.x-prev[p.i].x)*p.dir;
     const travel=delta< -span/2?delta+span+.4:delta;
     assert(Math.abs(travel)<.1&&(travel>=0||prev[p.i].dir!==p.dir),'direction '+[speed,seconds,p.i,travel]);
   }
   prev=next;
 }
}
console.log('Forward swimming through approach, scatter and recovery OK');
const projection=html.slice(html.indexOf('const glassH='),html.indexOf('// Three depth bands'));
const project=new Function('span',projection+';return parallaxPose;')(span);
// Fixed observer in front of each screen. Test the *projected* motion
// during a full approach and release, not just world-space travel.
for(const speed of [.6,1,1.4]){
 water.speed=speed;
for(const n of [0,1,2,3,4,5]){
 const target=8/9+n*(span-16/9)/5;
 let last,rev=0,moves=0,dxMax=0;
 const eye=[target,.38,2/.26775,span/2];
 for(let k=0;k<300;k++){
  const points=Array(12).fill(0);
  points[n]=.5-.5*Math.cos(k*.025);
  const f=school(1.79e9+k*.08*speed,Infinity,points,eye);
  for(const p of f){
    project(p,eye,[0,1,2.8/.26775,.504]);
    if(!last||Math.abs(p.x-target)>.89)continue;
    const step=(p.x-last[p.i].x)*p.dir;
    moves++; if(step<0&&Math.abs(p.yaw)<.95&&p.dir===last[p.i].dir)rev++;dxMax=Math.min(dxMax,step);
  }
  last=f;
 }
 assert(moves>0&&rev===0,JSON.stringify({n,speed,rev,moves,dxMax}));
}
}
console.log('Six projected waypoint passes at 2 m OK');
// Observe an actual pair of schools, including changes in formation.
water.fish=15;water.tropical=0;water.speed=1;
let apart=false,together=0,split=false,left=false,right=false,late=false,rush=false,prev;
for(let j=0;j<1200;j++){
 const f=school(200+j*.1,Infinity);
 const [a,b]=f,tail=f[10];
 const gap=dx(a,b);
 if(gap>1.4)apart=true;
 if(apart&&gap<.25&&Math.abs(a.depth-b.depth)<.16&&a.dir===b.dir)together++;
 if(together>=20&&gap>1.4)split=true;
 const group=[a,f[3],tail];
 if(group.every(p=>p.dir<0))left=true;
 if(group.every(p=>p.dir>0))right=true;
 if(a.dir!==tail.dir)late=true;
 if(prev&&late&&a.dir===tail.dir&&dx(tail,prev[10])>dx(a,prev[0])+.009&&
    dx(tail,a)<dx(prev[10],prev[0]))rush=true;
 prev=f;
}
assert(split&&left&&right&&rush,JSON.stringify({split,left,right,late,rush}));
console.log('Join, split, collective turns and delayed catch-up OK');

// Compare the remote readout against the actual off-axis projection.
const ui=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium-control.html','utf8');
const estimate=new Function(ui.slice(ui.indexOf('function seaEstimate'),ui.indexOf('function showDebug'))+';return seaEstimate')();
const {observer,glassGeometry,projectGlass}=new Function('span','water','const cos=Math.cos;'+projection+
 ';return {observer,glassGeometry,projectGlass}')(span,water);
Object.assign(water,{spacing:528,gain:1,tank:2800,surface:175});
const head=[3,0,.069282,1];
const normal=estimate(water,head,1);
assert(Math.abs(normal.limit-104.5)<.1&&normal.percent===0);
water.eyeOffset=-155;
assert(estimate(water,head,1).percent>22);
for(const tilt1 of [-15,0,8.5,25])for(const surface of [140,175,225])for(const strength of [0,.5,1]){
 Object.assign(water,{tilt1,surface});
 head[3]=strength;
 const screen=glassGeometry(1);
 const [,y]=projectGlass(0,.5-surface/267.75,screen[2],observer(head),screen);
 assert(Math.abs(estimate(water,head,1).percent-100*Math.max(0,y))<1e-8);
}
console.log('Waterline, window tilt and tracking fade OK');

// The saved viewpoint is shared at rest. Moving it must not bias full tracking.
const live=observer([4,.2,.07,1]);
water.fixedView=[-45,15,290];
const idle=observer([3,0,0,0]);
const home=[span*.5-.45/.26775,.5-.15/.26775,2.9/.26775,span*.5];
const assertPosition=(v,w)=>v.forEach((x,i)=>assert(Math.abs(x-w[i])<1e-8));
assertPosition(idle,home);
assertPosition(observer([4,.2,.07,1]),live);
assertPosition(observer([4,.2,.07,.5]),live.map((v,i)=>(v+idle[i])/2));
for(const strength of [0,.35,1]){
 const sample=[4,.2,.07,strength];
 Object.assign(water,{surface:140,tilt1:8,fixedView:[-45,-10,290]});
 const screen=glassGeometry(1);
 const [,y]=projectGlass(0,.5-140/267.75,screen[2],observer(sample),screen);
 assert(Math.abs(estimate(water,sample,1).percent-100*Math.max(0,y))<1e-8);
}
console.log('Saved viewpoint, acquisition, loss and remote estimate OK');
