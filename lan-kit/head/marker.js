// Nested black/white 1:1:3:1:1 square. Full frame only during setup.
function findMarker(rgba,w,h,sign){
  const img=new Uint8Array(w*h),hist=new Uint32Array(256);
  for(let i=0;i<img.length;i++){
    const k=i*4;
    hist[img[i]=(rgba[k]+2*rgba[k+1]+rgba[k+2])>>2]++;
  }
  function percentile(dir){
    let n=0,i=dir>0?0:255;
    while((n+=hist[i])<img.length*.0006)i+=dir;
    return i;
  }
  const lo=percentile(1),hi=percentile(-1);
  if(hi-lo<60)return null;
  const threshold=(lo+hi)/2;
  function span(index,stride,center,len){
    if(img[index]>=threshold)return;
    let width=0,start,unit;
    for(const d of [-1,1]){
      let pos=center;
      for(let band=0;band<4;band++){
        const old=pos;
        while(pos>=0&&pos<len&&(img[index+(pos-center)*stride]<threshold)===(band%2===0)){
          pos+=d;
          if(band===3&&Math.abs(pos-old)>=unit*.42)break;
        }
        const run=Math.abs(pos-old);
        if(!band&&d<0)unit=run/1.5;
        if(!band&&(unit<2.5||Math.abs(run/unit-1.5)>.55))return;
        if(band>0&&band<3&&(run<.52*unit||run>1.65*unit))return;
        if(band===2){
          if(d<0)start=pos+1;
          else width=pos-start;
        }
        if(band===3&&run<.4*unit)return;
      }
    }
    return [start+width/2,width];
  }
  let best=null;
  for(let y=1;y<h-1;y+=2){
    const row=y*w;
    let x=0;
    while(x<w){
      while(x<w&&img[row+x]>=threshold)x++;
      const start=x;
      while(x<w&&img[row+x]<threshold)x++;
      if(x-start<9||x-start>.2*w)continue;
      const cx=(x+start)>>1;
      const a=span(row+cx,1,cx,w);
      if(!a||a[1]<24||a[1]>.44*w)continue;
      const b=span(row+cx,w,y,h);
      if(!b||Math.abs(b[1]/a[1]-1)>.14)continue;
      // Reject other patterns including circles. Check four corners of each band.
      let valid=true;
      for(const dx of [-1,1])for(const dy of [-1,1])for(const r of [1,2,3]){
        const ix=Math.floor(a[0]+dx*a[1]*r/7),iy=Math.floor(b[0]+dy*b[1]*r/7);
        if((img[iy*w+ix]<threshold)!==(r!==2))valid=false;
      }
      if(!valid)continue;
      if(best&&Math.hypot(best[0]-a[0],best[1]-b[0])>5)return null;
      best=[a[0],b[0],a[1],b[1]];
    }
  }
  return best?[sign*(best[0]/w-.5),(h*.5-best[1])/w,best[2]/w,best[3]/w]:null;
}
if(typeof module!=='undefined')module.exports=findMarker;
