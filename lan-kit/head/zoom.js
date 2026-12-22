'use strict';
// Coordinates are fractions of the original camera frame, including during HD capture.
class ZoomScan {
  constructor(hd=false,panel=1){
    this.hd=hd;
    this.start=panel-1;
    this.tile=0;
    this.count=(panel-1)%5;
    this.target=null;
    this.pending=null;
    this.vx=this.vy=0;
    this.span=1;
  }
  guide(now,box){
    this.guideAt=now;
    this.guideBox=box;
  }
  restore(r,boxes){
    return boxes.map(([x,y,w,h])=>[r.x+x*r.w,r.y+y*r.h,w*r.w,h*r.h]);
  }
  update(now,boxes,confirmed){
    // A wide frame can reveal a nearer visitor outside the current crop.
    // Give a new candidate one immediate close-up, without moving the shared eye.
    const first=boxes[0];
    if(confirmed){
      const dt=now-this.at;
      const velocity=(i,v)=>this.target&&dt>0&&dt<400&&Math.abs(confirmed[i]-this.target[i])<.14
        ? .5*v+.5*(confirmed[i]-this.target[i])/dt : 0;
      this.vx=velocity(0,this.vx);
      this.vy=velocity(1,this.vy);
      this.probing=false;
      this.target=confirmed;
      this.at=now;
    }
    if(first&&(!this.target||now-this.at>400||first[2]>this.target[2]*1.12)){
      if(!this.pending)this.pending={box:first,at:now};
    }else this.pending=null;
  }
  next(now,W,top,band,width,auto){
    const wide=state=>({state,x:0,y:top,w:1,h:band});
    if(!auto)return wide('FIXED');
    const clamp=(v,a,b)=>Math.max(a,Math.min(v,b));
    const crop=(state,x,y,w,h)=>{
      h=Math.min(band,h);
      return {state,x:clamp(x-w/2,0,1-w),y:clamp(y-h/2,top,top+band-h),w,h};
    };
    // After a periodic probe give the close-up one chance to resume at the
    // same scale, even on a 4 fps camera. Never renew the observation time.
    const elapsed=this.target?now-this.at:Infinity;
    const age=this.probing&&elapsed<570?Math.min(250,elapsed):elapsed;
    this.probing=false;
    if(age>=1200)this.target=null;
    // At 8 m a 16 cm face covers only ~22 source pixels at 1280 px.
    // Allow limited interpolation in HD, without increasing the tensor size.
    const minWidth=this.hd?Math.max(.20,width/(2*W)):width/W;
    // Keep the camera aspect across zoom levels to reuse the inference buffer.
    // Widen the crop for tall faces instead of changing the input height.
    const spanFor=([,,s,h])=>clamp(Math.max(s*width/60,2.4*h),minWidth,1);
    const pending=this.pending;
    this.pending=null;
    if(pending&&now-pending.at<480){
      const [x,y]=pending.box;
      const w=spanFor(pending.box);
      if(!this.target)this.span=w;
      return crop('LOCK',x,y,w,w);
    }
    // A remote prediction only points the crop. Never count it as a detection.
    if(age>=260&&now-this.guideAt<280){
      const [x,y,s]=this.guideBox;
      if(x>=-s&&x<=1+s&&y>=top-s&&y<=top+band+s){
        this.guided=(this.guided||0)+1;
        if(this.guided%3!==0){
          const w=Math.min(1,spanFor(this.guideBox)*1.2);
          return crop('GUIDED',x,y,w,w);
        }
        return wide('SEARCH');
      }
    }
    if(!this.target){
      if(this.hd){
        // Interleave full-width checks for nearby visitors with overlapping
        // tiles. Stagger the search across cameras, starting near the middle.
        const w=Math.max(.34,minWidth),h=Math.min(band,w);
        const rows=Math.max(1,Math.ceil((band-h)/.22)+1);
        const cols=Math.max(1,Math.ceil((1-w)/.22)+1);
        const step=this.tile++;
        if(step%5===0)return wide('SEARCH');
        const index=(step-1-Math.floor(step/5)+this.start)%(rows*cols);
        const col=(index+Math.floor(cols/2))%cols;
        const row=(Math.floor(index/cols)+Math.floor(rows/2))%rows;
        return crop('SEARCH',w/2+col*(1-w)/Math.max(1,cols-1),
          top+h/2+row*(band-h)/Math.max(1,rows-1),w,h);
      }
      // Overlap adjacent tiles. Cover both rows when using the full camera height.
      const w=Math.max(minWidth,.60),h=Math.min(band,w);
      const rows=h<band?2:1,cols=w>=1?1:3;
      const i=this.tile++%(rows*cols+1);
      if(i===rows*cols)return wide('SEARCH');
      return crop('SEARCH',w/2+(i%cols)*(1-w)/2,
        top+h/2+Math.floor(i/cols)*(band-h),w,h);
    }
    const state=age>=300?'RECOVERY':'TRACK';
    if(age>=700)return wide(state);
    if(++this.count%5===0){
      this.probing=state==='TRACK'&&this.span<.96;
      return {...wide(state),probe:this.probing};
    }
    const [x,y]=this.target;
    const desired=spanFor(this.target);
    // Avoid resampling a stationary face at a different scale every frame.
    if(Math.abs(desired-this.span)>.06*this.span)this.span+=.35*(desired-this.span);
    const w=this.span+(1-this.span)*clamp((age-300)/400,0,1);
    const predict=Math.min(300,age+60);
    const r=crop(state,x+this.vx*predict,y+this.vy*predict,w,w);
    const old=this.window;
    if(state==='TRACK'&&old&&old.w===w&&Math.abs(old.x-r.x)<.045*w&&Math.abs(old.y-r.y)<.045*r.h){
      r.x=old.x;r.y=old.y;
    }
    this.window=r;
    return {...r,dx:this.vx*predict,dy:this.vy*predict};
  }
}
if(typeof module!=='undefined')module.exports=ZoomScan;
