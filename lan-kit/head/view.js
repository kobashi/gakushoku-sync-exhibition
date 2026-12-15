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
  const buffer=[];
  function near(a,b){
    return Math.hypot(a[0]-b[0],a[1]-b[1])<Math.max(.083,a[2]*.73)
      && Math.abs(a[2]-b[2])<a[2]*.38;
  }
  function confirm(boxes){
    const now=performance.now();
    // Two frames to acquire. Retain a similarly sized local target during ties.
    const stable=boxes.filter(a=>previous.some(b=>near(a,b)));
    previous=boxes;
    const old=lock&&now-observed<390&&stable.find(a=>near(a,lock));
    const best=old&&old[2]*1.12>=stable[0][2]?old:stable[0];
    if(!best)return;
    lock=best;observed=now;
  }
  function observation(){
    if(!lock||performance.now()-observed>190)return null;
    const [x,y,s]=lock;
    // Convert face widths to pitches using the actual hidden screen gap.
    const ratio=.16/(.476*step/(1920/1080));
    const clamp=(v,max)=>Math.max(-max,Math.min(max,v));
    return [clamp(sign*(x-.5)*ratio/s,2),clamp((y-.5)*ratio*sample.height/sample.width/s,1),
            Math.min(1,Math.max(.04,s*calibration))].map(v=>+v.toFixed(4));
  }
  function closeCamera(){
    ready=busy=false;previous=[];lock=null;
    worker?.terminate();stream?.getTracks().forEach(t=>t.stop());
    video.srcObject=null;sample.width=0;
  }
  async function openCamera(){
    if(!navigator.mediaDevices?.getUserMedia){camera=isSecureContext?'unavailable':'insecure';return}
    try{
      stream=await navigator.mediaDevices.getUserMedia({audio:false,video:{
        width:{ideal:320},height:{ideal:180},frameRate:{ideal:10,max:15}}});
      if(stopped){closeCamera();return}
      video.srcObject=stream;await video.play();
      sample.width=256;sample.height=Math.round(256*video.videoHeight/video.videoWidth);
      worker=new Worker('head/detect.js');
      const failure=()=>{camera='detector';closeCamera()};
      worker.onerror=failure;
      worker.onmessage=({data})=>{
        if(data==='error')return failure();
        if(data==='ready'){ready=true;camera='ready';return}
        busy=false;
        detect=Math.round(performance.now()-sent);
        if(detect<350)confirm(data);
      };
      stream.getVideoTracks()[0].onended=()=>{
        camera='disconnected';closeCamera();
        setTimeout(()=>{if(!stopped)openCamera()},4000);
      };
    }catch(e){camera=({NotAllowedError:'denied',NotReadableError:'busy',NotFoundError:'missing'})[e.name]||'error';
      closeCamera()}
  }
  function capture(){
    if(!ready||busy||video.readyState<2||video.currentTime===stamp)return;
    stamp=video.currentTime;
    const {width:w,height:h}=sample;
    ctx.drawImage(video,0,0,w,h);
    const rgba=ctx.getImageData(0,0,w,h).data;
    ctx.clearRect(0,0,w,h);
    busy=true;sent=performance.now();
    worker.postMessage({rgba,w,h},[rgba.buffer]);
  }
  async function poll(){
    if(stopped)return;
    const begin=performance.now();
    try{
      const res=await fetch('/aquarium-view',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({panel,face:observation()}),signal:AbortSignal.timeout(500)});
      if(!res.ok)throw Error('server');
      const {now,eye}=await res.json();
      if(!Array.isArray(eye)||eye.length!==4||!eye.every(Number.isFinite))throw Error('eye');
      buffer.push({now,eye,received:performance.now()});
      if(buffer.length>5)buffer.shift();
      link=true;
    }catch{link=false}
    setTimeout(poll,Math.max(10,100-(performance.now()-begin)));
  }
  // Reconstruct the same slightly delayed server trajectory on each panel.
  let lastMs=performance.now(),eye=[3,0,0,0];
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
    const u=Math.max(0,Math.min(1,(target-a.now)/Math.max(1,b.now-a.now)));
    for(let i=0;i<4;i++){
      const v=age>450&&i===3?0:a.eye[i]+u*(b.eye[i]-a.eye[i]);
      const blend=dt/(dt+(age>450?420:42));
      eye[i]+=(v-eye[i])*(i<3&&eye[3]<.01?1:blend);
    }
    return eye;
  };
  window.cameraMetrics=()=>({camera,link:Number(link),detect:Math.min(detect,60000)});
  window.aquariumStatus=()=> '  cam '+camera+' '+(observation()?'face':'—')+
    '  '+(link?'LAN':'offline')+'  view '+Math.round(eye[3]*100)+'%';
  const timer=setInterval(capture,125);
  addEventListener('pagehide',()=>{stopped=true;clearInterval(timer);closeCamera()});
  openCamera();poll();
})();
