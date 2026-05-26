#!/usr/bin/env python3
"""
视频生成器 v4 - 9:16画布 + 16:9素材居中白底 + 默认素材
"""

import os, re, uuid, subprocess, asyncio, base64, shutil, random
from datetime import datetime
from pathlib import Path
from io import BytesIO
from flask import Flask, request, jsonify, send_file, render_template_string
from PIL import Image, ImageDraw, ImageFont
import edge_tts

app = Flask(__name__)

SCRIPT_DIR = Path(__file__).parent.resolve()
OUTPUT_DIR = SCRIPT_DIR / "output"
TEMP_DIR = SCRIPT_DIR / "temp"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30
TASKS = {}

def _font(size):
    for fp in ["/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
               "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
               "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]:
        try: return ImageFont.truetype(fp, size)
        except: pass
    return ImageFont.load_default()

def split_script(text):
    text = re.sub(r'\s+', ' ', text).strip()
    parts = re.split(r'([。；，,])', text)
    scenes, cur = [], ""
    for p in parts:
        cur += p
        if p in '。；':
            if cur.strip(): scenes.append(cur.strip())
            cur = ""
        elif p in '，,':
            if len(cur) > 30:
                if cur.strip(): scenes.append(cur.strip())
                cur = ""
    if cur.strip(): scenes.append(cur.strip())
    return [s for s in scenes if len(s.strip()) > 2]

def fit_image_to_canvas(img, canvas_w=VIDEO_WIDTH, canvas_h=VIDEO_HEIGHT):
    """16:9素材居中放9:16画布，上下白色填充"""
    # 缩放素材到画布宽度
    scale = canvas_w / img.width
    new_w = canvas_w
    new_h = int(img.height * scale)
    img_resized = img.resize((new_w, new_h), Image.LANCZOS)
    
    # 素材比画布高，居中裁切
    if new_h >= canvas_h:
        top = (new_h - canvas_h) // 2
        return img_resized.crop((0, top, new_w, top + canvas_h))
    
    # 白色画布，素材居中
    canvas = Image.new('RGB', (canvas_w, canvas_h), (255, 255, 255))
    top = (canvas_h - new_h) // 2
    canvas.paste(img_resized, (0, top))
    return canvas

def generate_default_scene(scene_num, total, text=""):
    """生成16:9默认占位素材"""
    w, h = 1920, 1080
    themes = [
        {'bg': (8,4,25), 'accent': (255,50,100), 'name': '城市夜景'},
        {'bg': (4,12,28), 'accent': (0,255,255), 'name': '数字空间'},
        {'bg': (18,4,20), 'accent': (180,0,255), 'name': '暗巷深处'},
        {'bg': (15,8,4), 'accent': (255,150,0), 'name': '警示揭露'},
        {'bg': (4,18,12), 'accent': (0,255,128), 'name': '真相追踪'},
    ]
    theme = themes[(scene_num-1) % len(themes)]
    bg_c, accent = theme['bg'], theme['accent']
    
    img = Image.new('RGB', (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        r2 = y/h
        r=min(int(bg_c[0]*(1+r2*0.5)),255)
        g=min(int(bg_c[1]*(1+r2*0.5)),255)
        b=min(int(bg_c[2]*(1+r2*0.5)),255)
        draw.line([(0,y),(w,y)], fill=(r,g,b))
    
    gc = tuple(c//6 for c in accent)
    for x in range(0,w,80): draw.line([(x,0),(x,h)], fill=gc, width=1)
    for y in range(0,h,80): draw.line([(0,y),(w,y)], fill=gc, width=1)
    
    random.seed(scene_num*137)
    for _ in range(3):
        y2=random.randint(100,h-100); draw.line([(0,y2),(w,y2)], fill=accent, width=2)
    for _ in range(5):
        x1,y1=random.randint(100,w-200),random.randint(100,h-200)
        draw.rectangle([x1,y1,x1+random.randint(50,200),y1+random.randint(50,200)], outline=accent, width=1)
    for _ in range(3):
        cx,cy=random.randint(200,w-200),random.randint(200,h-200)
        r3=random.randint(30,80); draw.ellipse([cx-r3,cy-r3,cx+r3,cy+r3], outline=accent, width=2)
    for _ in range(15):
        y2=random.randint(0,h); lw=random.randint(50,400); x2=random.randint(0,w-lw)
        draw.rectangle([(x2,y2),(x2+lw,y2+random.randint(1,4))], fill=accent)
    for _ in range(2000):
        x2,y2=random.randint(0,w-1),random.randint(0,h-1)
        n=random.randint(0,150); draw.point((x2,y2), fill=(n,n,n))
    
    fl = _font(120)
    t = f"{scene_num}"
    bb = draw.textbbox((0,0), t, font=fl)
    tw,th = bb[2]-bb[0], bb[3]-bb[1]
    x,y = (w-tw)//2, (h-th)//2-60
    for dx in range(-6,7):
        for dy in range(-6,7):
            if dx*dx+dy*dy<=36: draw.text((x+dx,y+dy), t, font=fl, fill=accent)
    draw.text((x,y), t, font=fl, fill=(255,255,255))
    
    fs = _font(36)
    label = f"分镜 {scene_num}/{total}"
    bb2 = draw.textbbox((0,0), label, font=fs)
    draw.text(((w-(bb2[2]-bb2[0]))//2, y+th+40), label, font=fs, fill=(180,180,200))
    tag = f"[ {theme['name']} ]"
    bb3 = draw.textbbox((0,0), tag, font=fs)
    draw.text(((w-(bb3[2]-bb3[0]))//2, y+th+90), tag, font=fs, fill=accent)
    if text:
        fs2 = _font(28)
        desc = text[:50]+("..." if len(text)>50 else "")
        bb4 = draw.textbbox((0,0), desc, font=fs2)
        draw.text(((w-(bb4[2]-bb4[0]))//2, h-80), desc, font=fs2, fill=(100,100,130))
    return img

def generate_cover(title, path):
    w,h = VIDEO_WIDTH, VIDEO_HEIGHT
    img = Image.new('RGB', (w,h), (10,5,30))
    draw = ImageDraw.Draw(img)
    for x in range(0,w,60): draw.line([(x,0),(x,h)], fill=(20,15,40), width=1)
    for y in range(0,h,60): draw.line([(0,y),(w,y)], fill=(20,15,40), width=1)
    draw.line([(0,h//4),(w,h//4)], fill=(255,50,100), width=3)
    draw.line([(0,h*3//4),(w,h*3//4)], fill=(0,255,255), width=3)
    fl = _font(80)
    title = title[:12]
    bb = draw.textbbox((0,0), title, font=fl)
    tw,th = bb[2]-bb[0], bb[3]-bb[1]
    x,y = (w-tw)//2, (h-th)//2
    for dx in range(-5,6):
        for dy in range(-5,6):
            draw.text((x+dx,y+dy), title, font=fl, fill=(255,50,100))
    draw.text((x,y), title, font=fl, fill=(255,255,255))
    img.save(path, 'PNG')

async def gen_tts(text, path, rate="+30%"):
    c = edge_tts.Communicate(text, voice="zh-CN-YunjianNeural", rate=rate)
    await c.save(path)

def audio_dur(path):
    r = subprocess.run(['ffprobe','-v','error','-show_entries','format=duration',
        '-of','default=noprint_wrappers=1:nokey=1',str(path)],
        capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except: return 3.0

def gen_silent(dur, path):
    subprocess.run(['ffmpeg','-y','-f','lavfi','-i',f'anullsrc=r=44100:cl=stereo',
        '-t',str(dur),'-c:a','aac','-b:a','192k',str(path)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def srt_time(s):
    return f"{int(s//3600):02d}:{int(s%3600//60):02d}:{int(s%60):02d},{int(s%1*1000):03d}"

def create_glitch_frames(outdir, n=15):
    for i in range(1,n+1):
        img = Image.new('RGB', (VIDEO_WIDTH, VIDEO_HEIGHT))
        draw = ImageDraw.Draw(img)
        c = (80,20,60) if i%3==0 else (5,2,15) if i%3==1 else (30,10,40)
        draw.rectangle([0,0,VIDEO_WIDTH,VIDEO_HEIGHT], fill=c)
        random.seed(i*42)
        for _ in range(8):
            y=random.randint(0,VIDEO_HEIGHT-1); h2=random.randint(2,15)
            nc=random.choice([(255,50,100),(0,255,255),(180,0,255),(255,255,255)])
            draw.rectangle([(0,y),(VIDEO_WIDTH,y+h2)], fill=nc)
        for _ in range(500):
            x,y=random.randint(0,VIDEO_WIDTH-1),random.randint(0,VIDEO_HEIGHT-1)
            draw.point((x,y), fill=(random.randint(0,255),)*3)
        img.save(outdir / f"glitch_frame_{i:02d}.png", 'PNG')

def run_ffmpeg(args, timeout=120):
    try:
        r = subprocess.run(['ffmpeg']+args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        if r.returncode != 0:
            err = r.stderr.decode('utf-8', errors='replace')[-300:]
            print(f"FFMPEG ERROR: {err}")
            return False
        return True
    except subprocess.TimeoutExpired: print("FFMPEG TIMEOUT"); return False
    except Exception as e: print(f"FFMPEG EXCEPTION: {e}"); return False

def compose_video(task_id, scene_images, audio_files, scenes_text):
    td = TEMP_DIR / task_id
    out = OUTPUT_DIR / f"{task_id}.mp4"
    segs = []
    
    cp = td / "cover.png"
    if cp.exists():
        cs = td / "seg_cover.mp4"; sa = td / "sil_cover.aac"
        gen_silent(1.5, sa)
        ok = run_ffmpeg(['-y','-loop','1','-i',str(cp),'-i',str(sa),
            '-t','1.5','-r',str(VIDEO_FPS),'-vf',f'scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}',
            '-c:v','libx264','-preset','fast','-pix_fmt','yuv420p',
            '-c:a','aac','-b:a','192k','-ar','44100','-shortest',str(cs)])
        if ok and cs.exists(): segs.append(str(cs))
    
    gd = td / "glitch"
    gfs = sorted(gd.glob("glitch_frame_*.png")) if gd.exists() else []
    if gfs:
        gn = td / "seg_glitch_na.mp4"
        ok = run_ffmpeg(['-y','-framerate',str(VIDEO_FPS),'-i',str(gd/'glitch_frame_%02d.png'),
            '-vf',f'scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}',
            '-c:v','libx264','-preset','fast','-pix_fmt','yuv420p',
            '-r',str(VIDEO_FPS),'-an',str(gn)])
        if ok and gn.exists():
            gdur = audio_dur(gn) or 0.5
            sg = td / "sil_glitch.aac"; gen_silent(max(gdur,0.5), sg)
            gs = td / "seg_glitch.mp4"
            ok2 = run_ffmpeg(['-y','-i',str(gn),'-i',str(sg),
                '-c:v','copy','-c:a','aac','-b:a','192k','-ar','44100','-shortest',str(gs)])
            if ok2 and gs.exists(): segs.append(str(gs))
    
    for i,(si,af) in enumerate(zip(scene_images, audio_files)):
        dur = max(audio_dur(af), 1.5)
        ss = td / f"seg_scene_{i:03d}.mp4"
        ok = run_ffmpeg(['-y','-loop','1','-i',str(si),'-i',str(af),
            '-t',str(dur),'-vf',f'scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}',
            '-c:v','libx264','-preset','fast','-r',str(VIDEO_FPS),'-pix_fmt','yuv420p',
            '-c:a','aac','-b:a','192k','-ar','44100','-shortest',str(ss)], timeout=120)
        if ok and ss.exists(): segs.append(str(ss))
    
    if not segs: return None
    
    cf = td / "final_concat.txt"
    with open(cf,'w') as f:
        for s in segs: f.write(f"file '{os.path.abspath(s)}'\n")
    ok = run_ffmpeg(['-y','-f','concat','-safe','0','-i',str(cf),
        '-c:v','libx264','-preset','fast','-pix_fmt','yuv420p',
        '-c:a','aac','-b:a','192k','-ar','44100',str(out)], timeout=180)
    
    if not ok or not out.exists():
        if segs: shutil.copy(segs[0], out)
        else: return None
    
    if out.exists() and scenes_text:
        offset = 1.5 + 0.5
        sd, ct = [], 0
        for i,(txt,af) in enumerate(zip(scenes_text, audio_files)):
            d = max(audio_dur(af), 1.5)
            sd.append((txt, ct+offset, ct+offset+d)); ct += d
        sp = td / "subs.srt"
        with open(sp,'w',encoding='utf-8') as f:
            for i,(txt,s,e) in enumerate(sd,1):
                f.write(f"{i}\n{srt_time(s)} --> {srt_time(e)}\n{txt}\n\n")
        tmp = OUTPUT_DIR / f"{task_id}_sub.mp4"
        ok = run_ffmpeg(['-y','-i',str(out),
            '-vf',f"subtitles={str(sp).replace(':','\\:')}:force_style='FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=3,Alignment=2,MarginV=80'",
            '-c:v','libx264','-preset','fast','-pix_fmt','yuv420p','-c:a','copy',str(tmp)], timeout=120)
        if ok and tmp.exists(): shutil.move(str(tmp), str(out))
    
    return out


HTML = '''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>视频生成器</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;background:linear-gradient(135deg,#0a0520,#1a0a30);min-height:100vh;color:#fff;padding:15px}
.container{max-width:800px;margin:0 auto}
h1{text-align:center;font-size:22px;margin-bottom:15px;color:#ff3264;text-shadow:0 0 15px rgba(255,50,100,0.5)}
.card{background:rgba(255,255,255,0.05);border-radius:14px;padding:18px;margin-bottom:16px;border:1px solid rgba(255,255,255,0.08)}
label{display:block;font-size:13px;color:#aaa;margin-bottom:6px}
textarea{width:100%;min-height:150px;padding:12px;font-size:16px;border:2px solid rgba(255,255,255,0.1);border-radius:10px;background:rgba(0,0,0,0.3);color:#fff;resize:vertical}
textarea:focus{outline:none;border-color:#ff3264}
.btn{width:100%;padding:14px;font-size:17px;font-weight:bold;border:none;border-radius:10px;cursor:pointer;margin-bottom:8px}
.btn-primary{background:linear-gradient(135deg,#ff3264,#ff6b8a);color:#fff}
.btn-primary:disabled{background:#555;cursor:not-allowed}
.btn-green{background:linear-gradient(135deg,#00d68f,#00b877);color:#fff}
.btn-green:disabled{background:#555;cursor:not-allowed}
.btn-back{background:rgba(255,255,255,0.1);color:#aaa}
.status{padding:12px;border-radius:10px;margin-top:12px;display:none;font-size:14px}
.status.processing{background:rgba(255,50,100,0.1);border:1px solid rgba(255,50,100,0.3)}
.status.success{background:rgba(0,214,143,0.1);border:1px solid rgba(0,214,143,0.3);color:#00d68f}
.status.error{background:rgba(255,0,0,0.1);border:1px solid rgba(255,0,0,0.3);color:#ff6b6b}
.scene-cards{display:flex;flex-direction:column;gap:12px;margin-top:12px}
.scene-card{background:rgba(0,0,0,0.3);border-radius:10px;padding:12px;border:1px solid rgba(255,255,255,0.05)}
.scene-num{color:#ff3264;font-weight:bold;font-size:15px}
.scene-text{color:#ccc;font-size:13px;margin:6px 0;line-height:1.5}
.upload-area{border:2px dashed rgba(255,50,100,0.4);border-radius:8px;padding:15px;text-align:center;cursor:pointer;overflow:hidden;position:relative;background:#111}
.upload-area:hover{border-color:#ff3264}
.upload-area input{display:none}
.upload-area img{width:100%;max-height:250px;object-fit:contain;border-radius:6px;display:none}
.upload-text{color:#888;font-size:13px}
.default-badge{position:absolute;top:8px;right:8px;background:rgba(255,50,100,0.8);color:#fff;font-size:11px;padding:2px 8px;border-radius:4px}
.audio-player{width:100%;margin-top:8px;height:35px}
.download-link{display:inline-block;padding:14px 28px;background:linear-gradient(135deg,#00d2ff,#3a7bd5);color:#fff;text-decoration:none;border-radius:10px;font-weight:bold;margin-top:12px;font-size:16px}
.steps{display:flex;justify-content:center;gap:10px;margin-bottom:15px}
.dot{width:10px;height:10px;border-radius:50%;background:rgba(255,255,255,0.2);transition:all 0.3s}
.dot.active{background:#ff3264;box-shadow:0 0 10px rgba(255,50,100,0.5)}
.dot.done{background:#00d68f}
.progress{height:6px;background:rgba(255,255,255,0.1);border-radius:3px;margin-top:10px;overflow:hidden}
.progress-fill{height:100%;background:linear-gradient(90deg,#ff3264,#ff6b8a);width:0%;transition:width 0.5s}
</style>
</head>
<body>
<div class="container">
<h1>🎬 视频生成器</h1>
<div class="steps"><div class="dot active" id="d1"></div><div class="dot" id="d2"></div><div class="dot" id="d3"></div></div>

<div id="step1" class="card">
<label>📝 输入视频文案</label>
<textarea id="script" placeholder="输入文案，按句号自动拆分分镜..."></textarea>
<button class="btn btn-primary" style="margin-top:12px" id="btnA" onclick="analyze()">🔍 拆分分镜 + 生成配音</button>
</div>

<div id="step2" class="card" style="display:none">
<label>🖼️ 素材预览（已生成默认素材，可点击替换）</label>
<p style="font-size:12px;color:#666;margin:4px 0 10px">💡 上传16:9横图效果最佳，素材居中白底适配9:16竖屏</p>
<div class="scene-cards" id="cards"></div>
<button class="btn btn-green" style="margin-top:16px" id="btnG" onclick="compose()">🎬 合成视频</button>
<button class="btn btn-back" onclick="goBack()">← 返回修改文案</button>
</div>

<div id="step3" class="card" style="display:none">
<div class="status success" style="display:block">🎉 视频生成完成！</div>
<video id="preview" controls playsinline style="width:100%;max-height:400px;margin-top:10px;border-radius:8px;background:#000"></video>
<a href="#" class="download-link" id="dl" download="video.mp4">📥 下载视频</a>
<button class="btn btn-back" style="margin-top:10px" onclick="reset()">🔄 再做一个</button>
</div>

<div class="status" id="st"></div>
<div class="card" id="logC" style="display:none">
<label>📜 日志</label>
<div class="progress" id="prog"><div class="progress-fill" id="progFill"></div></div>
<div style="background:rgba(0,0,0,0.5);border-radius:8px;padding:12px;font-family:monospace;font-size:11px;max-height:200px;overflow-y:auto;white-space:pre-wrap;color:#00d68f;margin-top:8px" id="logT"></div>
</div>
</div>

<script>
let tid=null,imgs={};
async function analyze(){
  const text=document.getElementById('script').value.trim();
  if(!text){alert('请输入文案');return}
  const b=document.getElementById('btnA');b.disabled=true;b.textContent='⏳ 处理中...';
  showSt('processing','🔍 拆分分镜 + 生成配音 + 默认素材中...');showLog();setProg(10);lg('📝 提交文案...');
  try{
    const r=await fetch('/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({script:text})});
    const d=await r.json();if(d.error)throw new Error(d.error);
    tid=d.task_id;imgs={};
    lg(`✅ ${d.scenes.length}个分镜，配音+默认素材完成`);setProg(100);
    renderCards(d.scenes,d.audio_urls,d.default_images);
    document.getElementById('step1').style.display='none';document.getElementById('step2').style.display='block';
    document.getElementById('d1').className='dot done';document.getElementById('d2').className='dot active';
    showSt('success',`✅ ${d.scenes.length}个分镜就绪，可直接合成或替换素材`);
  }catch(e){lg('❌ '+e.message);showSt('error','❌ '+e.message)}
  finally{b.disabled=false;b.textContent='🔍 拆分分镜 + 生成配音'}
}
function renderCards(scenes,aurls,defImgs){
  const c=document.getElementById('cards');c.innerHTML='';
  scenes.forEach((s,i)=>{
    const d=document.createElement('div');d.className='scene-card';
    const hasD=defImgs&&defImgs[i];
    d.innerHTML=`<div class="scene-num">分镜 ${i+1}</div><div class="scene-text">${s}</div>
      <div class="upload-area" onclick="document.getElementById('f${i}').click()">
        <input type="file" id="f${i}" accept="image/*" onchange="upImg(${i},this)">
        <img id="pv${i}" ${hasD?'src="'+defImgs[i]+'" style="display:block"':''}>
        <div class="default-badge" id="badge${i}" ${hasD?'style="display:block"':'style="display:none"'}>默认素材</div>
        <div class="upload-text" id="ut${i}" ${hasD?'style="display:none"':''}>📷 点击上传替换（16:9横图最佳）</div>
      </div>
      <audio class="audio-player" controls src="${aurls[i]}"></audio>`;
    c.appendChild(d);
  });
}
function upImg(i,inp){
  const f=inp.files[0];if(!f)return;
  if(f.size>10*1024*1024){alert('图片太大，请选10MB以内');return}
  const r=new FileReader();
  r.onload=e=>{imgs[i]=e.target.result;
    document.getElementById('pv'+i).src=e.target.result;document.getElementById('pv'+i).style.display='block';
    document.getElementById('ut'+i).style.display='none';document.getElementById('badge'+i).style.display='none';};
  r.readAsDataURL(f);
}
async function compose(){
  if(!tid)return;const b=document.getElementById('btnG');b.disabled=true;b.textContent='⏳ 合成中...';
  showSt('processing','🎬 正在合成视频...');setProg(5);lg('🎬 合成视频...');
  let ts=0;for(let k in imgs)ts+=imgs[k].length;
  lg(`📦 自定义素材: ${Object.keys(imgs).length}张`);setProg(10);
  try{
    const r=await fetch('/compose',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({task_id:tid,images:imgs})});
    setProg(80);const d=await r.json();if(d.error)throw new Error(d.error);
    lg('✅ 完成！');setProg(100);
    document.getElementById('preview').src=d.download_url;document.getElementById('dl').href=d.download_url;
    document.getElementById('step2').style.display='none';document.getElementById('step3').style.display='block';
    document.getElementById('d2').className='dot done';document.getElementById('d3').className='dot active';
    showSt('success','🎉 视频生成完成！');
  }catch(e){lg('❌ '+e.message);showSt('error','❌ '+e.message);setProg(0)}
  finally{b.disabled=false;b.textContent='🎬 合成视频'}
}
function goBack(){document.getElementById('step2').style.display='none';document.getElementById('step1').style.display='block';document.getElementById('d2').className='dot';document.getElementById('d1').className='dot active'}
function reset(){tid=null;imgs={};document.getElementById('step3').style.display='none';document.getElementById('step1').style.display='block';document.getElementById('d3').className='dot';document.getElementById('d1').className='dot active';document.getElementById('script').value=''}
function showSt(t,m){const s=document.getElementById('st');s.style.display='block';s.className='status '+t;s.textContent=m}
function showLog(){document.getElementById('logC').style.display='block'}
function lg(m){const l=document.getElementById('logT');l.textContent+=m+'\\n';l.scrollTop=l.scrollHeight}
function setProg(p){document.getElementById('progFill').style.width=p+'%'}
</script>
</body>
</html>
'''


@app.route('/')
def index(): return render_template_string(HTML)

@app.route('/analyze', methods=['POST'])
def analyze():
    try:
        script = request.json.get('script','').strip()
        if not script: return jsonify({'error':'请输入文案'})
        tid = datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+str(uuid.uuid4())[:8]
        td = TEMP_DIR / tid; td.mkdir(parents=True, exist_ok=True)
        scenes = split_script(script)
        if not scenes: return jsonify({'error':'无法解析文案，请确保包含句号'})
        
        aurls = []
        for i, txt in enumerate(scenes):
            ap = td / f"audio_{i:03d}.mp3"
            loop = asyncio.new_event_loop()
            loop.run_until_complete(gen_tts(txt, str(ap)))
            loop.close()
            aurls.append(f'/audio/{tid}/{i:03d}')
        
        # 生成16:9默认素材 → 居中白底适配9:16画布
        default_images = []
        for i, txt in enumerate(scenes):
            scene_img = generate_default_scene(i+1, len(scenes), txt)
            canvas_img = fit_image_to_canvas(scene_img, VIDEO_WIDTH, VIDEO_HEIGHT)
            ip = td / f"scene_{i:03d}.png"
            canvas_img.save(ip, 'PNG')
            default_images.append(f'/scene/{tid}/{i:03d}')
        
        generate_cover(scenes[0][:12], td / "cover.png")
        gd = td / "glitch"; gd.mkdir(exist_ok=True)
        create_glitch_frames(gd)
        TASKS[tid] = {'scenes': scenes, 'created': datetime.now().isoformat()}
        return jsonify({'task_id': tid, 'scenes': scenes, 'audio_urls': aurls, 'default_images': default_images})
    except Exception as e:
        import traceback
        return jsonify({'error': str(e)+'\n'+traceback.format_exc()})

@app.route('/audio/<tid>/<idx>')
def serve_audio(tid, idx):
    p = TEMP_DIR / tid / f"audio_{idx}.mp3"
    if p.exists(): return send_file(str(p), mimetype='audio/mpeg')
    return jsonify({'error':'not found'}), 404

@app.route('/scene/<tid>/<idx>')
def serve_scene(tid, idx):
    p = TEMP_DIR / tid / f"scene_{idx}.png"
    if p.exists(): return send_file(str(p), mimetype='image/png')
    return jsonify({'error':'not found'}), 404

@app.route('/compose', methods=['POST'])
def compose():
    try:
        data = request.json
        tid = data.get('task_id','')
        images = data.get('images',{})
        if tid not in TASKS: return jsonify({'error':'任务不存在，请重新开始'})
        td = TEMP_DIR / tid; scenes = TASKS[tid]['scenes']
        
        simgs = []
        for i in range(len(scenes)):
            ip = td / f"scene_{i:03d}.png"
            if str(i) in images and images[str(i)]:
                try:
                    b64 = images[str(i)].split(',')[1] if ',' in images[str(i)] else images[str(i)]
                    img = Image.open(BytesIO(base64.b64decode(b64))).convert('RGB')
                    canvas_img = fit_image_to_canvas(img, VIDEO_WIDTH, VIDEO_HEIGHT)
                    canvas_img.save(ip, 'PNG')
                except Exception as e:
                    print(f"Scene {i}: failed: {e}, using default")
            simgs.append(ip)
        
        afiles = [td / f"audio_{i:03d}.mp3" for i in range(len(scenes))]
        out = compose_video(tid, simgs, afiles, scenes)
        if not out or not out.exists(): return jsonify({'error':'视频合成失败，请重试'})
        return jsonify({'success':True, 'task_id':tid, 'download_url':f'/download/{tid}'})
    except Exception as e:
        import traceback
        return jsonify({'error': str(e)})

@app.route('/download/<tid>')
def download(tid):
    vf = list(OUTPUT_DIR.glob(f"{tid}.mp4"))
    if not vf: return jsonify({'error':'not found'}), 404
    return send_file(str(vf[-1]), as_attachment=True,
        download_name=f"视频_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4")

if __name__ == '__main__':
    print("🎬 视频生成器 v4 (9:16画布 + 16:9素材居中白底)")
    app.run(host='0.0.0.0', port=5000, debug=False)
