// Evaluate the actual wall-space paths at multiple client frame rates.
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const block=html.slice(html.indexOf('const routes='),html.indexOf('function inhabitants'));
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
let free=0,pulled=0;
for(let j=0;j<100;j++){
 const t=1780000000+j*1.75,target=1+j%6*1.83;
 const rest=school(t,Infinity),near=school(t,Infinity,[target,1]);
 assert.equal(near.length,100);
 assert.equal(near.filter(p=>p.i>=50).length,50);
 assert.deepEqual(school(t,1.2,[target,1]),school(t,1.2));
 for(let i=0;i<100;i++){
   const p=near[i];
   assert([p.x,p.y,p.r,p.depth,p.phase,p.effort,p.angle,p.yaw].every(Number.isFinite));
   assert(p.depth>=0&&p.depth<=1);
   free+=Math.abs(rest[i].x-target)<.9;
   pulled+=Math.abs(p.x-target)<.9;
 }
}
assert(pulled>free*1.2);
console.log('100 fish, mean local counts',free/100,pulled/100);
