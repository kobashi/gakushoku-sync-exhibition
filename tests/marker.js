const assert=require('node:assert/strict'),find=require('../lan-kit/head/marker.js');
const width=640,height=480;
const pixels=new Uint8Array(width*height*4);
function place(x,y,size){
 for(let j=0;j<height;j++)for(let i=0;i<width;i++){
   const radius=Math.max(Math.abs(i+.5-x),Math.abs(j+.5-y))*2/size;
   if(radius<3/7||(radius>=5/7&&radius<1)){
     const k=4*(j*width+i);
     pixels.fill(28,k,k+3);
   }
 }
}
pixels.fill(220);
assert.equal(find(pixels,width,height,1),null);
for(const size of [32,43,56,67,100,123]){
 pixels.fill(220);
 place(270,199,size);
 const p=find(pixels,width,height,-1);
 assert(p,'missing '+size);
 assert(Math.abs(p[0]*width-50)<=1&&Math.abs(p[1]*width-41)<=1);
 assert(Math.abs(p[2]*width-size)<=1&&Math.abs(p[3]*width-size)<=1);
}
place(500,300,54);
assert.equal(find(pixels,width,height,1),null);
console.log('Marker detection OK');
