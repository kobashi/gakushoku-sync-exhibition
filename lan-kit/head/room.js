'use strict';
// Centre-origin sensor pixels, Y down. Track signed edges with subpixel
// centroids in both scan directions; discard short and curved runs.
function roomLines(gray,w,h,vertical){
 const width=vertical?w:h,height=vertical?h:w,stride=vertical?1:w;
 const minimum=Math.max(28,Math.floor(.12*h));
 const lines=[];
 function finish(t){
   if(t.n<minimum||t.n<.76*(t.end-t.start))return;
   const m=(t.xy-t.x*t.y/t.n)/(t.yy-t.y*t.y/t.n);
   const b=(t.x-m*t.y)/t.n;
   if(Math.abs(m)>(vertical?.48:1.35)||t.xx-m*t.xy-b*t.x>t.n*.58)return;
   const point=y=>vertical?[m*y+b,y]:[y,m*y+b];
   lines.push({m,b,n:t.n,a:point(t.start),z:point(t.end)});
 }
 let active=[];
 for(let j=0;j<height;j++){
   const y=j-height/2,base=vertical?j*w:j;
   const peaks=[];
   for(let x=3;x<width-3;x++){
     const ix=base+x*stride;
     const d=gray[ix+stride]-gray[ix-stride];
     if(Math.abs(d)<24)continue;
     const a=gray[ix]-gray[ix-2*stride],b=gray[ix+2*stride]-gray[ix];
     if(Math.abs(a)>=Math.abs(d)||Math.abs(b)>Math.abs(d))continue;
     const dx=Math.max(-.5,Math.min(.5,.5*(a-b)/(a+b-2*d)));
     peaks.push({x:x+dx-width/2,s:d>0});
   }
   const next=[];
   let cursor=0;
   for(const t of active){
     const pred=t.last+(y-t.end)*t.slope;
     let best=null,err=1.7;
     while(cursor<peaks.length&&peaks[cursor].x<pred-5)cursor++;
     for(let k=cursor;k<peaks.length&&peaks[k].x<pred+2;k++){
       const p=peaks[k],e=Math.abs(p.x-pred);
       if(!p.used&&p.s===t.s&&e<err){best=p;err=e}
     }
     if(best){
       best.used=true;
       const x=best.x;
       t.slope=(x-t.first)/(y-t.start);
       t.n++;t.x+=x;t.y+=y;t.xy+=x*y;t.xx+=x*x;t.yy+=y*y;t.last=x;t.end=y;
     }
     if(y-t.end<8)next.push(t);else finish(t);
   }
   for(const {x,s,used} of peaks)if(!used)next.push({n:1,x,y,xx:x*x,xy:x*y,yy:y*y,s,start:y,end:y,last:x,first:x,slope:0});
   active=next.sort((a,b)=>a.last-b.last);
 }
 active.forEach(finish);
 const unique=[];
 for(const l of lines.sort((a,b)=>b.n-a.n)){
   if(!unique.some(o=>Math.abs(o.b-l.b)<.012*w&&Math.abs(o.m-l.m)<.035))unique.push(l);
   if(unique.length===48)break;
 }
 return unique;
}
// Vertical vanishing point in inverse coordinates: dx/dy=A+B*x at y=0.
// B=0 is a level camera; the horizon remains finite even in this case.
function estimateRoom(gray,w,h,fov){
 const v=roomLines(gray,w,h,true),other=roomLines(gray,w,h,false);
 const f=.5*w/Math.tan(fov*Math.PI/360),deg=180/Math.PI;
 const tol=l=>.005+.65/l.n;
 let A=0,B=0,best=0;
 // Bounded exhaustive two-line consensus, independent of input order.
 for(const a of v)for(const b of v){
   if(b.b-a.b<w*.25)continue;
   const k=(b.m-a.m)/(b.b-a.b),c=a.m-a.b*k;
   if(Math.abs(c)>.22||Math.abs(f*k)>.58)continue;
   let score=0;
   for(const l of v){
     const r=(l.m-c-k*l.b)/tol(l);
     score+=Math.min(.42*h,l.n)*Math.max(0,1-r*r);
   }
   if(score>best){A=c;B=k;best=score}
 }
 let inliers=[];
 for(let iter=0;iter<3;iter++){
   inliers=v.filter(l=>Math.abs(l.m-A-B*l.b)<tol(l));
   let s=0,x=0,y=0,xx=0,xy=0;
   for(const l of inliers){
     const q=Math.min(l.n,h*.4);
     s+=q;x+=q*l.b;y+=q*l.m;xx+=q*l.b*l.b;xy+=q*l.b*l.m;
   }
   if(s*xx-x*x<1)break;
   B=(s*xy-x*y)/(s*xx-x*x);A=(y-B*x)/s;
 }
 const roll=-Math.atan(A),pitch=Math.atan(B*f*Math.cos(roll))*deg;
 const y0=B*f*f;
 const span=(Math.max(...inliers.map(l=>l.b))-Math.min(...inliers.map(l=>l.b)))/w;
 const rms=Math.sqrt(inliers.reduce((s,l)=>s+(l.m-A-B*l.b)**2,0)/inliers.length)*deg;
 const lateral=other.filter(l=>Math.abs(l.m+A)<.09&&l.n>.12*w);
 // Intersections with the estimated horizon vote for an optional aisle VP.
 const depth=other.filter(l=>Math.abs(l.m+A)>.12);
 for(const l of depth)l.vx=(y0-l.b)/(l.m+A);
 let aisle=[],vx=null;
 for(const l of depth){
   const group=depth.filter(o=>Math.abs(l.vx-o.vx)<.055*w);
   if(Math.abs(l.vx)<w&&group.length>=3&&group.length>aisle.length&&
      group.some(o=>Math.abs(o.m-l.m)>.18)){aisle=group;vx=l.vx}
 }
 const valid=best>0&&inliers.length>=5&&span>=.43&&rms<.46&&
   inliers.reduce((s,l)=>s+l.n,0)>1.15*h&&lateral.length>=2&&
   Math.abs(pitch)<=30&&Math.abs(roll*deg)<=10;
 const segments=(ls,color)=>ls.map(l=>[...l.a,...l.z,color]);
 return {valid,pitch,roll:roll*deg,count:inliers.length,rms,
   lines:[...segments(inliers,'#56ffc0'),...segments(lateral,'#46aeff'),...segments(aisle,'#ffa143')],
   horizon:[y0,-A],vp:vx===null?null:[vx,y0-A*vx]};
}
if(typeof module!=='undefined')module.exports=estimateRoom;
else self.onmessage=({data:{rgba,w,h,fov,sign}})=>{
 const gray=new Uint8Array(w*h);
 for(let i=0;i<gray.length;i++)gray[i]=(rgba[i*4]+2*rgba[i*4+1]+rgba[i*4+2])>>2;
 const r=estimateRoom(gray,w,h,fov);
 r.roll*=sign;
 self.postMessage(r);
};
