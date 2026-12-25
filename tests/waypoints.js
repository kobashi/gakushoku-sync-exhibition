'use strict';
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const src=html.slice(html.indexOf('const routes='),html.indexOf('// Three depth bands'));
const create=new Function('water','span',`
 const TAU=Math.PI*2,sin=Math.sin,cos=Math.cos,mod=(x,d)=>x-d*Math.floor(x/d);
 ${src}
 return {swimmingSpace,visit,routeAt,school,glassH,fishDepth,projectGlass,glassGeometry};
`);
const calm={fan:0,slope:0},alarm={fan:1,slope:0};
let checked=0;
for(const bezel of [0,105,160])for(const tank of [1800,2800,3800]){
 const pitch=(1920+2*bezel)/1080,span=5*pitch+16/9;
 const water={tank,surface:140,bottom:110,fish:50,tropical:50,speed:1};
 const {swimmingSpace,visit,routeAt,school,glassH,fishDepth,projectGlass,glassGeometry}=create(water,span);
 for(let n=0;n<6;n++)water['tilt'+(n+1)]=[-15,0,8,15,20,25][n];
 for(let n=0;n<6;n++){
   const centre=8/9+n*pitch,weights=Array(12).fill(0);
   weights[n]=1;
   const eye=[centre+.37/glassH,.5-.095/glassH,1.9/glassH,span/2];
   const space=swimmingSpace(eye,weights),rest=swimmingSpace(eye,null);
   for(const g of [0,3,16,21,33])for(const tropical of [false,true]){
     const node=visit(g,n,space,calm,tropical);
     const route=routeAt(node.x,g,space,calm,tropical);
     const d=fishDepth(route.z,tropical)*space.depth;
     const [x,y]=projectGlass(node.x,route.y,d,eye,glassGeometry(n+1));
     assert(Math.abs(x-centre-.14*Math.sin(g*2.73))<1e-9);
     assert(Math.abs(y-.5-.085*Math.sin(g*2.399+n*1.73))<1e-9);
     const neighbour=(n+1)%6;
     assert.deepEqual(visit(g,neighbour,space,calm,tropical),visit(g,neighbour,rest,calm,tropical));
     assert.deepEqual(visit(g,n,space,alarm,tropical),visit(g,n,rest,calm,tropical));
     checked++;
   }
 }
 // With a high eye and a shallow floor, the unconstrained ray can
 // hit the bed. The node must keep the reserved clearance instead.
 if(tank===3800){
   const high=swimmingSpace([8/9,.5-.19/glassH,1.9/glassH,span/2],[1,0,0,0,0,0]);
   const nodes=Array.from({length:34},(_,g)=>visit(g,0,high,calm,false));
   assert(nodes.some(p=>Math.abs(p.y-high.bottom+.21)<1e-9));
   assert(nodes.every(p=>p.y<=high.bottom-.21+1e-9));
 }
 for(const x of [-3,span+3]){
   const eye=[x,-2,1.5,span/2],weights=Array(6).fill(1);
   const space=swimmingSpace(eye,weights);
   let last=-1;
   for(let n=0;n<6;n++){
     const node=visit(3,n,space,calm,false);
     assert(node.x>last&&node.x>0&&node.x<span);
     assert(node.y>space.top&&node.y<space.bottom);
     last=node.x;
   }
   for(const age of [Infinity,.4,1.5,4]){
     const fish=school(200,age,weights,eye),free=school(200,age,null,eye);
     fish.forEach((p,i)=>{
       assert.equal(p.x,free[i].x);
       assert(p.y>=space.top+p.r*.55&&p.y<=space.bottom-p.r*.55);
     });
   }
 }
}
console.log(checked,'waypoint projections, per-panel tilts, alarm release and tank bounds OK');
