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
