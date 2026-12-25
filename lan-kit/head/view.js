'use strict';
// Loaded only by ?interactive=1. Camera permission is independent on every Mac.
(()=>{
  const param=(name,d,lo,hi)=>Math.min(hi,Math.max(lo,Number(q.get(name))||d));
  const calibration=param('cal',1,.5,2), sign=q.get('mirror')==='0'?1:-1;
  const sample=document.createElement('canvas'),ctx=sample.getContext('2d',{willReadFrequently:true});
  const video=document.createElement('video');
  video.muted=true; video.playsInline=true;
  let detect=0;
  let camera='starting',link=false,worker,stream,busy=false,ready=false;
  let previous=[],lock=null,observed=0,stamp=-1,sent=0,stopped=false;
  const requested=programme?water.detector:q.get('detector');
  const hd=water.scan==='hd',auto=hd||water.scan==='auto';
  let scan=new ZoomScan(hd,panel),config='',captured=0,measured=0;
  const phases=['FIXED','SEARCH','LOCK','TRACK','RECOVERY','GUIDED'];
  const buffer=[],results=[];
  // Wide probes still run inference. Keep both preview canvases and their
  // dimensions from the same zoomed frame until full width persists.
  let lastCrop=null,probeUntil=0;
  let shown=null,lastZoom=-Infinity;
  function previewFrame(r,now){
    if(r.state==='FIXED')return true;
    if(r.w<.999){lastZoom=now;return true}
    return now-lastZoom>=680;
  }
  let preview=false,expiry,clearFrame,region=null;
  const overlay=document.createElement('aside'),image=document.createElement('canvas');
  const status=document.createElement('div'),pixel=document.createElement('div');
  overlay.id='modelPreview';
  overlay.style.cssText='position:fixed;z-index:10;top:4vh;right:3vw;padding:16px;background:#081a2b;color:#b6fbed;border:2px solid #70dfca;border-radius:12px;font:16px/1.6 monospace;max-width:88vw;cursor:crosshair';
  image.style.cssText='display:block;width:auto;height:auto;max-width:84vw;max-height:64vh;image-rendering:pixelated;margin:8px 0';
  const original=document.createElement('canvas'),guide=original.getContext('2d');
  const info=document.createElement('div'),pair=document.createElement('div');
  pair.style.cssText='display:flex;align-items:center;gap:12px';
  original.style.cssText='display:block;width:auto;height:auto;max-width:36vw;max-height:57vh';
  image.style.maxWidth='44vw';
  pair.append(image,original);
  overlay.append(status,pair,pixel,info);
  function drawCrop(W,H){
    const w=384,h=Math.round(w*H/W);
    if(original.width!==w||original.height!==h){original.width=w;original.height=h}
    guide.drawImage(video,0,0,w,h);
    const r=region;
    guide.lineWidth=3;guide.strokeStyle='#42ffe4';
    guide.strokeRect(r.x*w+1,r.y*h+1,r.w*w-2,r.h*h-2);
    if(r.dx!==undefined&&scan.target){
      const [x,y]=scan.target;
      guide.strokeStyle='#ffcc52';guide.beginPath();guide.moveTo(x*w,y*h);
      guide.lineTo((x+r.dx)*w,(y+r.dy)*h);guide.stroke();
      guide.fillStyle='#ffcc52';guide.beginPath();
      guide.arc((x+r.dx)*w,(y+r.dy)*h,4,0,Math.PI*2);guide.fill();
    }
  }
  const pixels=image.getContext('2d',{willReadFrequently:true});
  let pointer=null;
  function clearPreview(){
    clearTimeout(clearFrame);
    shown=null;lastZoom=-Infinity;
    image.width=original.width=0;overlay.remove();
  }
  window.setInputPreview=enabled=>{
    clearTimeout(expiry);
    preview=enabled&&!stopped;
    if(!preview){if(image.width||original.width)clearPreview();return}
    expiry=setTimeout(()=>window.setInputPreview(false),3200);
  };
  function inspectPixel(){
    if(!image.width)return;
    const x=Math.floor((pointer?.[0]??.5)*image.width),y=Math.floor((pointer?.[1]??.5)*image.height);
    const [r,g,b]=pixels.getImageData(x,y,1,1).data;
    pixel.textContent='('+x+', '+y+')  '+(camera==='pico'?'Gray '+r:'BGR ['+[b,g,r].join(', ')+']')+
      (y>=shown.height||x>=shown.width?'　ゼロ埋め':'')+'　／　この端末だけに表示';
  }
  image.onpointermove=e=>{
    const rect=image.getBoundingClientRect();
    pointer=[(e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height];
    inspectPixel();
  };
  image.onpointerleave=()=>{pointer=null};
  function displayInput({rgba,W,H,channels}){
    if(!preview||document.hidden||!original.width)return;
    if(image.width!==W||image.height!==H){image.width=W;image.height=H}
    shown={...region,width:sample.width,height:sample.height};
    pixels.putImageData(new ImageData(rgba,W,H),0,0);
    const shape=channels===3?'YuNet　float32 [1,3,'+H+','+W+']':'pico　uint8 ['+H+','+W+']';
    status.textContent=shape+'　入力 '+sample.width+'×'+sample.height+'　下余白 '+(H-sample.height)+'px';
    info.textContent=region.state+' ×'+(1/region.w).toFixed(2)+'　原画 '+video.videoWidth+'×'+video.videoHeight+
      (lock&&performance.now()-observed<400?'　顔幅 約'+Math.round(lock[2]*sample.width/region.w)+'px':'')+
      '　前回 '+detect+'ms　過去5秒の候補 '+results.filter(r=>r.hit).length+'/'+results.length;
    if(lock&&performance.now()-observed<400){
      const [x,y]=lock;
      const pct=v=>(100*v).toFixed(1)+'%';
      info.textContent+='　追跡点Y　原画 '+pct(y)+' ／ 切出内 '+pct((y-region.y)/region.h);
      guide.strokeStyle='#ff70ac';guide.lineWidth=2;guide.beginPath();
      guide.arc(x*original.width,y*original.height,6,0,Math.PI*2);guide.stroke();
    }
    if(!overlay.isConnected)document.body.appendChild(overlay);
    inspectPixel();
    clearTimeout(clearFrame);clearFrame=setTimeout(clearPreview,1300);
  }
  function trimResults(now){
    while(results.length&&now-results[0].at>5000)results.shift();
  }
  // Keep only a bounded batch between the normal 100 ms LAN polls.
  const loggedFrames=[],loggedChecks=[];
  let logUntil=0;
  window.logViewFrame=(target,final)=>{
    const t=performance.now();
    if(t>=logUntil)return;
    loggedFrames.push([t,...target,...final]);
    if(loggedFrames.length>12)loggedFrames.shift();
  };
  let history3=[],sampleId=0;
  function near(a,b){
    return Math.hypot(a[0]-b[0],a[1]-b[1])<Math.max(.03,a[2]*.85)
      && Math.abs(a[2]-b[2])<a[2]*.38;
  }
  function confirm(boxes){
    const now=performance.now();
    // Require two hits in three frames, tolerating one missed detection.
    previous=previous.filter(frame=>now-frame.at<=480);
    const current=lock&&(now-observed<400||now<probeUntil);
    const stable=boxes.filter(a=>(current&&near(a,lock))||
      previous.some(frame=>frame.boxes.some(b=>near(a,b))));
    previous.push({at:now,boxes});
    if(previous.length>2)previous.shift();
    if(!stable.length)return;
    const old=current&&stable.find(a=>near(a,lock));
    const best=old&&old[2]*1.12>=stable[0][2]?old:stable[0];
    if(region.logging)region.candidate=best;
    // Small width errors at 2 m amplify lateral jitter in the shared pose.
    if(region.euro){
      if(best===old&&region.probe)return;
      if(!old||now-observed>500)history3=[];
      history3.push(best);
      if(history3.length>3)history3.shift();
      // Hold the first sample until a single outlier can be distinguished.
      lock=history3.length<3?history3[0]:best.map((v,i)=>{
        const a=history3[0][i],b=history3[1][i];
        return Math.max(Math.min(a,b),Math.min(Math.max(a,b),v));
      });
    }else if(best===old){
      // Full-width checks can shift the same face by several pixels. A
      // different, nearer candidate can still trigger the next LOCK crop.
      if(region.probe)return;
      const dt=Math.min(300,now-observed);
      const shift=Math.hypot(best[0]-lock[0],best[1]-lock[1])/lock[2];
      const change=Math.abs(best[2]/lock[2]-1);
      const blend=(tau,motion)=>1-Math.exp(-dt*(1+motion)/tau);
      const xy=blend(390,Math.min(10,shift*shift*70));
      const size=blend(560,Math.min(10,change*change*300));
      lock=best.map((v,i)=>lock[i]+(v-lock[i])*(i<2?xy:size));
    }else lock=best;
    observed=now;measured=captured;probeUntil=0;
    return lock;
  }
  function observation(){
    const now=performance.now();
    if(!lock||(now-observed>260&&now>=probeUntil))return null;
    const [x,y,s]=lock;
    // Convert face widths to pitches using the actual hidden screen gap.
    const ratio=.16/((water.spacing||528)*.001);
    const clamp=(v,max)=>Math.max(-max,Math.min(max,v));
    // Rotate the camera ray back to the horizontal reference (image Y is down).
    const pitch=(water['pitch'+panel]||0)*Math.PI/180;
    const [fov,yaw,mount]=water['lens'+panel]||[60,0,0];
    const focal=.5/Math.tan(fov*Math.PI/360),a=yaw*Math.PI/180;
    const roll=(water['roll'+panel]||0)*Math.PI/180;
    const u=sign*(x-.5),v=(y-.5)*video.videoHeight/video.videoWidth;
    const dx=u*Math.cos(roll)+v*Math.sin(roll),dy=v*Math.cos(roll)-u*Math.sin(roll);
    const forward=focal*Math.cos(pitch)+dy*Math.sin(pitch);

    const lateral=dx*Math.cos(a)+forward*Math.sin(a);
    const depth=forward*Math.cos(a)-dx*Math.sin(a);

    const height=(dy*Math.cos(pitch)-focal*Math.sin(pitch))*ratio/s-mount/(water.spacing||528);
    // Avoid flattening vertical movement above one panel pitch.
    const vertical=clamp(height,2);
    const face=[clamp(lateral*ratio/s,6),vertical,
            Math.min(1,Math.max(.01386,s*calibration*.8660254/Math.max(.2,depth)))];
    return region.euro?face:face.map(v=>+v.toFixed(4));
  }
  function closeCamera(){
    endRoom();window.setInputPreview(false);lastCrop=region=null;probeUntil=0;config='';
    results.length=0;detect=0;
    ready=busy=false;previous=[];lock=null;
    worker?.terminate();stream?.getTracks().forEach(t=>t.stop());
    video.srcObject=null;sample.width=0;
  }
  async function openCamera(){
    if(!navigator.mediaDevices?.getUserMedia){camera=isSecureContext?'unavailable':'insecure';return}
    try{
      stream=await navigator.mediaDevices.getUserMedia({audio:false,video:{
        // Prefer full native frames to a browser-cropped wide frame.
        width:{ideal:hd?1280:640},height:{ideal:hd?720:480},resizeMode:{ideal:'none'},frameRate:{ideal:10,max:15}}});
      if(stopped){closeCamera();return}
      video.srcObject=stream;await video.play();
      worker=new Worker('head/detect.js?v=6'+(requested==='pico'?'&engine=pico':''));
      const failure=()=>{camera='detector';closeCamera()};
      worker.onerror=failure;
      worker.onmessage=({data})=>{
        if(data.rgba){displayInput(data);return}
        if(data==='error')return failure();
        if(data==='yunet'||data==='pico'){
          ready=true;camera=data;
          return;
        }
        busy=false;
        detect=Math.round(performance.now()-sent);
        const now=performance.now();
        trimResults(now);
        results.push({at:now,hit:detect<350&&data.length>0});
        // Return to full camera coordinates before matching or correcting pitch.
        const boxes=detect<350?scan.restore(region,data):[];
        if(region.euro!==(water.motion==='euro')||region.eyes!==(water.fusion==='assist'))return;
        region.logging=now<logUntil;
        const confirmed=confirm(boxes);
        if(region.logging){
          const r=region;
          loggedChecks.push([sent,captured||null,now-sent,phases.indexOf(r.state),+!!r.probe,
            r.x,r.y,r.w,r.h,boxes.length,+!!confirmed,region.euro?1:0,
            ...(r.candidate||[null,null,null,null])]);
          if(loggedChecks.length>4)loggedChecks.shift();
        }
        if(confirmed)sampleId=Math.round(sent*1000);
        if(auto){
          // Only use a probe to propose a closer face, not to resize a
          // stable crop on a transient change in the same face's width.
          const candidates=region.probe&&lock?boxes.filter(b=>!near(b,lock)):boxes;
          scan.update(now,candidates,confirmed);
        }
      };
      stream.getVideoTracks()[0].onended=()=>{
        camera='disconnected';closeCamera();
        setTimeout(()=>{if(!stopped)openCamera()},4000);
      };
    }catch(e){camera=({NotAllowedError:'denied',NotReadableError:'busy',NotFoundError:'missing'})[e.name]||'error';
      closeCamera()}
  }
  let markerFrame=-1;
  const card=document.createElement('canvas'),reader=card.getContext('2d',{willReadFrequently:true});
  function readCard(){
    if(!window.findMarker||video.readyState<2||markerFrame===video.currentTime)return;
    markerFrame=video.currentTime;
    const w=Math.min(800,video.videoWidth),h=Math.round(video.videoHeight*w/video.videoWidth);
    if(card.width!==w||card.height!==h){card.width=w;card.height=h}
    reader.drawImage(video,0,0,w,h);
    const result=findMarker(reader.getImageData(0,0,w,h).data,w,h,sign);
    reader.clearRect(0,0,w,h);
    return result?.map(v=>+v.toFixed(6));
  }
  function capture(){
    if(room)return;
    if(window.markerChart&&performance.now()-window.markerChart.received<1500)return;
    if(!ready||busy||video.readyState<2||video.currentTime===stamp)return;
    // Limit sustained CPU use on slower Macs, never queue camera frames.
    if(detect>65&&performance.now()-sent<200)return;
    stamp=video.currentTime;
    const [start,end,width]=water['roi'+panel]||[0,100,384];
    const W=video.videoWidth,H=video.videoHeight,top=start/100,fraction=(end-start)/100;
    const w=Math.min(width,W),key=[W,H,start,end,w,water.motion==='euro',water.fusion==='assist'].join();
    if(config!==key){
      config=key;scan=new ZoomScan(hd,panel);lastCrop=null;probeUntil=0;
      previous=[];lock=null;results.length=0;
    }
    region=scan.next(performance.now(),W,top,fraction,w,auto);
    const r=region,h=Math.max(1,Math.round(H*r.h*w/(W*r.w)));
    if(sample.width!==w||sample.height!==h){sample.width=w;sample.height=h}
    ctx.drawImage(video,W*r.x,H*r.y,W*r.w,H*r.h,0,0,w,h);
    if(r.probe){
      // Hold the last confirmed coordinates for this extra interval. Keep
      // the original capture stamp so fusion never counts them twice.
      probeUntil=observed+570;
    }else lastCrop={...r,width:w,height:h};
    const show=preview&&!document.hidden&&previewFrame(r,performance.now());
    if(show)drawCrop(W,H);
    const rgba=ctx.getImageData(0,0,w,h).data;
    ctx.clearRect(0,0,w,h);
    busy=true;sent=performance.now();
    captured=rtt===null?0:Math.round(Date.now()+offset);
    region.euro=water.motion==='euro';
    region.eyes=water.fusion==='assist';
    worker.postMessage({rgba,w,h,preview:show,euro:region.euro,eyes:region.eyes},[rgba.buffer]);
  }
  // Raw camera frames never leave this panel. Only the angles and support
  // count enter the existing LAN poll. Drop the worker on expiry or LAN loss.
  let room=null,roomTimeout;
  function endRoom(){
    if(!room)return;
    room.job.terminate();
    card.width=0;
    room.canvas.remove();
    room=null;
  }
  function roomPoll(mode){
    if(!mode){endRoom();return}
    const [id,fov]=mode;
    if(room?.id!==id){
      endRoom();
      const canvas=document.createElement('canvas'),job=new Worker('head/room.js?v=1');
      canvas.style.cssText='position:fixed;inset:0;margin:auto;max-width:100%;max-height:100%;width:100%;object-fit:contain;z-index:15';
      document.body.appendChild(canvas);
      const c=canvas.getContext('2d',{willReadFrequently:true});
      const session=room={id,job,canvas,next:0,stamp:-1};
      job.onmessage=({data:r})=>{
        if(room!==session)return;
        session.busy=false;
        session.result={session:id,room:[r.valid,r.valid?+r.pitch.toFixed(3):0,r.valid?+r.roll.toFixed(3):0,r.count]};
        const w=canvas.width,h=canvas.height;
        c.save();c.translate(w/2,h/2);c.lineWidth=2;
        function line(x,y,u,v,color){
          c.strokeStyle=color;c.beginPath();c.moveTo(x,y);c.lineTo(u,v);c.stroke();
        }
        c.fillStyle='#071827';c.fillRect(-w/2,-h/2,w,h);
        for(const l of r.lines)line(...l);
        if(r.valid){
          const [y,k]=r.horizon;
          line(-w/2,y-k*w/2,w/2,y+k*w/2,'#ffdb47');
          if(r.vp){
            c.fillStyle='#ff5369';c.beginPath();c.arc(...r.vp,6,0,2*Math.PI);c.fill();
          }
        }
        c.restore();
        c.fillStyle='#071b2b';c.fillRect(0,0,w,34);
        c.fillStyle='#c1ffef';c.font='bold 17px sans-serif';
        c.fillText('台'+panel+'　環境校正　縦線 '+r.count+' 本　'+(r.valid?
           '上下 '+r.pitch.toFixed(1)+'°　ロール '+r.roll.toFixed(1)+'°':'判定保留'),10,23);
      };
    }
    clearTimeout(roomTimeout);roomTimeout=setTimeout(endRoom,1700);
    if(room.busy||video.readyState<2||video.currentTime===room.stamp||performance.now()<room.next)return;
    room.next=performance.now()+480;room.stamp=video.currentTime;
    const w=Math.min(960,video.videoWidth),h=Math.round(w*video.videoHeight/video.videoWidth);
    if(room.canvas.width!==w||room.canvas.height!==h){room.canvas.width=w;room.canvas.height=h}
    const ctx=reader;
    if(card.width!==w||card.height!==h){card.width=w;card.height=h}
    ctx.drawImage(video,0,0,w,h);
    const rgba=ctx.getImageData(0,0,w,h).data;
    room.busy=true;
    room.job.postMessage({rgba,w,h,fov,sign},[rgba.buffer]);
  }
  async function poll(){
    if(stopped)return;
    const begin=performance.now();
    try{
      const chart=window.markerChart&&begin-window.markerChart.received<1500?window.markerChart:null;
      const face=chart||room?null:observation();
      const report=room?.result;
      if(room)room.result=null;
      const cardData=chart?.panel===panel?{session:chart.id,marker:readCard()}:{};
      // Raw frame geometry is independent of pitch compensation and zoom.
      const multi=water.fusion==='multi'||water.fusion==='assist';
      const euro=water.motion==='euro',extended=!!water.euroTune;
      const box=face&&(cameraDebug||multi||euro)&&lock[3]?[sign<0?1-lock[0]:lock[0],lock[1],lock[2],lock[3]].map(v=>euro?v:+v.toFixed(4)):undefined;
      const seq=extended&&face?sampleId:undefined;
      const drawn=extended&&cameraDebug?window.drawnEye:undefined;
      const detail=begin<logUntil?{frames:loggedFrames.splice(0),checks:loggedChecks.splice(0),
        clock:[[begin,rtt===null?null:Date.now()+offset,rtt,sign]]}:undefined;
      const res=await fetch('/aquarium-view',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({panel,face,box,seq,drawn,detail,...report,...cardData,...(box&&(multi||euro)&&measured?
          {stamp:measured,aspect:+(video.videoWidth/video.videoHeight).toFixed(5)}:{})}),signal:AbortSignal.timeout(500)});
      if(!res.ok)throw Error('server');
      const {now,eye,hint,walk,leadCm,waypoints,calibration:mode,jitter,room:scene}=await res.json();
      roomPoll(scene);
      if(!jitter||performance.now()>=logUntil)loggedFrames.length=loggedChecks.length=0;
      logUntil=jitter?performance.now()+750:0;
      window.logViewActive=!!jitter;
      window.markerChart=mode?{...mode,received:performance.now()}:null;
      if(auto&&multi&&hint&&video.videoWidth&&performance.now()-begin<220){
        const [u,v,size]=hint,aspect=video.videoWidth/video.videoHeight;
        scan.guide(performance.now(),[sign<0?1-u:u,.5+v*aspect,size,1.3*size*aspect]);
      }else scan.guideAt=undefined;
      if(!Array.isArray(eye)||eye.length!==4||!eye.every(Number.isFinite))throw Error('eye');
      eye.push(...(Array.isArray(waypoints)&&waypoints.length===12?waypoints:Array(12).fill(0)));
      buffer.push({now,eye,walk,leadCm,received:performance.now()});
      if(buffer.length>5)buffer.shift();
      link=true;
    }catch{
      link=false;
      if(performance.now()>=logUntil)window.logViewActive=false;
    }
    setTimeout(poll,Math.max(10,100-(performance.now()-begin)));
  }
  // Reconstruct the same slightly delayed server trajectory on each panel.
  let lastMs=performance.now(),eye=[3,...Array(15).fill(0)];
  window.aquariumEye=()=>{
    const ms=performance.now(),dt=Math.min(80,ms-lastMs);lastMs=ms;
    const end=buffer.at(-1);
    if(!end)return eye;
    const age=ms-end.received;
    const target=(rtt===null?end.now+age:Date.now()+offset)-120;
    let a=buffer[0],b=end;
    for(const sample of buffer){
      if(sample.now>=target){b=sample;break}
      a=sample;
    }
    window.walkDirection=age<220&&b.eye[3]>.95&&target-b.now<180?b.walk:null;
    window.walkLead=window.walkDirection&&age<160&&target<=b.now&&end.eye[3]>.95?b.leadCm:null;
    window.walkLatest=window.walkLead?end.eye:null;
    const u=Math.max(0,Math.min(1,(target-a.now)/Math.max(1,b.now-a.now)));
    for(let i=0;i<eye.length;i++){
      // A neutral sample carries a dummy face width of zero. Never interpolate
      // that sentinel as a distance during acquisition or loss.
      let v=a.eye[i]+u*(b.eye[i]-a.eye[i]);
      if(i<3){
        if(!a.eye[3])v=b.eye[i];
        if(!b.eye[3])v=a.eye[i];
      }else if(age>450)v=0;
      const blend=dt/(dt+(age>450?(i>=4?1800:420):42));
      // Synchronisation interpolation stays. Euro has its own render stage.
      if(i<3&&typeof water!=='undefined'&&water.motion==='euro')eye[i]=v;
      else eye[i]+=(v-eye[i])*(i<3&&eye[3]<.01?1:blend);
    }
    return eye;
  };
  window.cameraMetrics=()=>{
    trimResults(performance.now());
    const frame=shown||lastCrop||region;
    return {camera,link:Number(link),aspect:video.videoHeight?+(video.videoWidth/video.videoHeight).toFixed(5):undefined,
      ...(frame&&video.videoHeight?{sourceW:video.videoWidth,sourceH:video.videoHeight,inputW:frame.width||sample.width,inputH:frame.height||sample.height,
        phase:phases.indexOf(frame.state),cropW:+frame.w.toFixed(5)}:{}),
      detect:Math.min(detect,60000),
      hits:results.filter(r=>r.hit).length,checks:results.length};
  };
  window.aquariumStatus=()=> '  cam '+camera+' '+(observation()?'face':'—')+
    '  '+(link?'LAN':'offline')+'  view '+Math.round(eye[3]*100)+'%';
  const timer=setInterval(capture,125);
  addEventListener('pagehide',()=>{stopped=true;clearInterval(timer);closeCamera()});
  openCamera();poll();
})();
