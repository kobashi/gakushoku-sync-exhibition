'use strict';
const assert=require('node:assert/strict');
const src=require('node:fs').readFileSync(__dirname+'/../lan-kit/aquarium.html','utf8');
const paint=new Function('TAU','sin','cos',src.slice(src.indexOf('function paintBed'),src.indexOf('const bed=texture'))+';return paintBed')(2*Math.PI,Math.sin,Math.cos);
function tile(){
 let out;
 paint({createImageData:(w,h)=>({data:new Uint8ClampedArray(w*h*4)}),putImageData:img=>out=img.data},256,256);
 return out;
}
const img=tile();
assert.deepEqual(tile(),img);
for(let c=0;c<3;c++){
 const v=(x,y)=>img[(256*y+x)*4+c];
 for(const vertical of [false,true]){
  const diff=i=>Array.from({length:256},(_,j)=>Math.abs(vertical?v(j,i)-v(j,(i+1)%256):v(i,j)-v((i+1)%256,j))).reduce((a,b)=>a+b);
  const avg=Array.from({length:255},(_,i)=>diff(i)).reduce((a,b)=>a+b)/255;
  assert(avg>0 && diff(255)<avg*2);
 }
}
console.log('Deterministic periodic sand and caustic texture OK');
