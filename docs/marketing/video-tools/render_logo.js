// Usage: node render_logo.js <intro|outro> <grad|alpha> <W> <H> <outfile>
// grad -> H.264 mp4 ; alpha -> ProRes 4444 mov. Frames are deterministic (time driven by window.setT).
const {chromium}=require('playwright');const http=require('http');const fs=require('fs');const {spawn}=require('child_process');const path=require('path');
(async()=>{
 const [mode,bg,W,H,out]=process.argv.slice(2);const w=+W,h=+H,fps=30;
 const dur=mode==='intro'?4.5:5.0, n=Math.round(dur*fps);
 const args=['-y','-f','image2pipe','-framerate',String(fps),'-c:v','png','-i','-'];
 if(bg==='alpha') args.push('-c:v','prores_ks','-profile:v','4444','-pix_fmt','yuva444p10le','-vendor','apl0');
 else args.push('-c:v','libx264','-pix_fmt','yuv420p','-crf','16','-preset','medium','-movflags','+faststart');
 args.push('-r',String(fps),out);
 const ff=spawn('ffmpeg',args,{stdio:['pipe','inherit','inherit']});
 // serve over http: CSS mask-image needs a same-origin (non-file://) fetch
 const mime={'.html':'text/html','.png':'image/png'};
 const srv=http.createServer((rq,rs)=>{const f=path.join(__dirname,decodeURIComponent(rq.url.split('?')[0]));fs.readFile(f,(e,d)=>{if(e){rs.writeHead(404);rs.end();return}rs.writeHead(200,{'content-type':mime[path.extname(f)]||'application/octet-stream'});rs.end(d)})}).listen(0);
 await new Promise(r=>srv.once('listening',r));
 const b=await chromium.launch();const p=await b.newPage({viewport:{width:w,height:h}});
 await p.goto(`http://127.0.0.1:${srv.address().port}/logo_anim.html?mode=${mode}&bg=${bg}&w=${w}&h=${h}`);
 await p.evaluate(()=>document.fonts.ready);
 for(let i=0;i<n;i++){
  await p.evaluate(t=>window.setT(t),i/fps);
  const buf=await p.screenshot({type:'png',omitBackground:bg==='alpha'});
  if(!ff.stdin.write(buf)) await new Promise(r=>ff.stdin.once('drain',r));
 }
 ff.stdin.end();await new Promise(r=>ff.on('close',r));await b.close();srv.close();
})();
