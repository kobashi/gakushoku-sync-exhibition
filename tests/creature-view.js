// Project the same swimmers through a physical pane from several eye positions.
const assert=require('node:assert/strict');
const html=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const src=html.slice(html.indexOf('function jellyPose('),html.indexOf('// Three depth bands'));
const span=11.64;
const water={fish:50,tropical:50,density:23,tank:2800,speed:1};
const {parallaxPose,inhabitants,glassH}=new Function('span','water',
 'const TAU=2*Math.PI,sin=Math.sin,cos=Math.cos,mod=(x,d)=>x-d*Math.floor(x/d);'+src+
 ';return {parallaxPose,inhabitants,glassH}')(span,water);
const centre=span/2;
function pose(i,fish,depth,x=0,height=0,distance=2.9,tilt=0,tank=2.8){
 const p={i,x:centre,y:.5,depth,r:.1,angle:0,...(fish?{yaw:0,dir:1}:{pitch:[0,1]})};
 parallaxPose(p,[centre+x/glassH,.5-height/glassH,distance/glassH,centre],
  [Math.tan(tilt),Math.cos(tilt),tank/glassH,.135/glassH]);
 return p;
}
const near=(x,y)=>assert(Math.abs(x-y)<1e-8,[x,y]);
for(const [id,fish,min,max] of [[22,false,.05,.80],[12,false,.4,1.5],[0,false,1.2,2.5],[0,true,.15,1.8],[50,true,.1,1]]){
 for(const tank of [1.8,2.8,3.8])for(const end of [0,1]){
   const d=(end?max:min)*tank/2.8;
   const p=pose(id,fish,end,.5,0,2.9,0,tank);
   near(p.depth*tank,d);
   near((p.x-centre)*glassH,.5*d/(2.9+d));
   near(p.r,.1*2.9/(2.9+d));
   assert(p.opacity===1);
 }
}
const side=x=>pose(0,true,.5,x);
assert(side(-.6).viewYaw<0&&side(.6).viewYaw>0);
assert(pose(0,true,.5,0,-.3).elevation[0]>0);
assert(pose(22,false,.5,0,-.3).pitch[0]<0);
assert(pose(22,false,.5,0,.3).pitch[0]>0);
for(const tank of [1.8,2.8,3.8]){
 water.tank=tank*1000;
 for(let t=0;t<180;t+=.75){
   const poses=inhabitants(t,t%13,Array(12).fill(0));
   assert.equal(poses.length,123);
   const a=.14,eye=[centre+4*Math.sin(t),.3,2/glassH,centre];
   for(const p of poses){
     parallaxPose(p,eye,[Math.tan(a),Math.cos(a),tank/glassH,.504]);
     assert(p.depth>0&&p.depth<1&&p.r>0);
     assert([p.x,p.y,p.r,p.opacity,...(p.pitch||[p.viewYaw,...p.elevation])].every(Number.isFinite));
   }
 }
}
console.log('Five creature depth ranges, lateral view, bell underside and 123 poses OK');
