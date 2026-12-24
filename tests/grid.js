'use strict';
const assert=require('node:assert/strict');
const src=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const build=new Function('span','left',
  src.slice(src.indexOf('const glassH='),src.indexOf('function glassGeometry'))+
  src.slice(src.indexOf('function gridEye'),src.indexOf('let gridCanvas'))+
  ';return {gridEye,gridPoint,gridVanishingPoint}');
const H=.476*9/16;
const near=(x,y)=>assert(Math.abs(x-y)<1e-8,x+' vs '+y);
for(const bezel of [0,105,160]){
 const pitch=(1920+bezel*2)/1080,span=5*pitch+1920/1080;
 for(const angle of [-15,0,10,25]){
  const a=angle*Math.PI/180,screen=[Math.tan(a),Math.cos(a)];
  for(const xyz of [[0,0,290],[-125,-26,145],[84,18,300]]){
   const [X,Y,Z]=xyz.map(v=>v/100);
   for(let p=0;p<6;p++){
    const left=p*pitch,api=build(span,left);
    const eye=api.gridEye({mode:'fixed',xyz});
    assert.equal(api.gridEye({mode:'current'},eye),eye);
    const [vx,vy]=api.gridVanishingPoint(eye,screen);
    near((vx/1080+left-span/2)*H,X);
    near((vy/1080-.5)*H*screen[1],-Y);
    for(const x of [-1.5,-.6,0,.9,1.5]){
     for(const y of [-.1,.1]){
      const [ax,ay]=api.gridPoint(x,y,.05,eye,screen);
      for(const z of [.19,.5,2.8]){
       const [u,v]=api.gridPoint(x,y,z,eye,screen);
       // Back-project the pixel through the physical tilted screen.
       const dx=(u/1080+left-span/2)*H,dy=(v/1080-.5)*H;
       const ratio=(Z+z)/(Z-dy*Math.sin(a));
       near(X+(dx-X)*ratio,x);
       near(-Y+(dy*Math.cos(a)+Y)*ratio,y);
       near(((u-vx)*(ay-vy)-(v-vy)*(ax-vx))/1e4,0);
      }
     }
    }
   }
  }
 }
}
console.log('Grid rays on six displays, physical tilt, gap and vanishing point OK');

// Pan a pinhole camera about its entrance pupil. Points projected onto
// a tilted LCD must photograph at the same location as the 3D points.
const tank=new Function('span','left',
 src.slice(src.indexOf('const glassH='),src.indexOf('function glassGeometry'))+
 src.slice(src.indexOf('function gridEye'),src.indexOf('let gridCanvas'))+
 ';return {gridEye,gridPoint,tankBounds}');
let checked=0;
for(const angle of [0,10,25,-15]){
 const a=angle*Math.PI/180;
 const pitch=.528/H,span=5*pitch+1920/1080;
 for(const depth of [1.8,2.8,3.8]){
  const screen=[Math.tan(a),Math.cos(a),depth/H,.135/H];
  for(let p=0;p<6;p++){
   const api=tank(span,p*pitch),eye=api.gridEye({mode:'fixed',xyz:[0,0,290]});
   const {half,top,bottom,far}=api.tankBounds(screen,140);
   near(half,1.558);near(top,-.14);near(bottom,.135);near(far,depth);
   const pan=Math.atan2((p-2.5)*.528,2.9);
   function photo(x,y,z){
     const c=Math.cos(pan),s=Math.sin(pan),w=x*s+(z+2.9)*c;
     return [(x*c-(z+2.9)*s)/w,y/w];
   }
   const before=checked;
   for(const z of [.2,.5,1,far])for(const y of [top,0,bottom]){
    for(let x=-half;x<=half;x+=.025){
     const [u,v]=api.gridPoint(x,y,z,eye,screen);
     if(u<0||u>1920||v<0||v>1080)continue;
     const dy=(v/1080-.5)*H,dx=(u/1080+p*pitch-span/2)*H;
     const [px,py]=photo(dx,dy*Math.cos(a),-dy*Math.sin(a));
     const [rx,ry]=photo(x,y,z);
     near(px,rx);near(py,ry);checked++;
    }
   }
   assert(checked>before);
  }
 }
}
console.log('Finite tank and camera pan projections OK:',checked);
