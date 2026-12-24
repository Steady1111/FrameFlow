"""本地骑行粗剪。需要 Python 3.9+、Pillow、ffmpeg、ffprobe。无网络请求。
python3 ride.py scan "/Volumes/素材/活动" run1 --step 3
python3 ride.py cut run1 6 2 4
每张图一行一个候选，三帧依次为片段的约 1/6、1/2、5/6。
按编号顺序输出原速无声横屏粗剪。保留完整画幅，竖屏素材补黑。
"""
import argparse, json, subprocess as sp, shutil, tempfile, math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

def run(*args):
    sp.run(['ffmpeg','-nostdin','-v','error','-n',*map(str,args)],check=True)

def fit(w,h):
    return (f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
            f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1')

def scan(src,out,step):
    sources = [src] if src.is_file() else src.rglob('*')
    files=sorted(p for p in sources if p.is_file() and p.suffix.lower() in
                 {'.mp4','.mov','.m4v','.mkv','.mts','.webm','.m2ts'} and not p.name.startswith('._'))
    if not files or not 0.5<=step<=60: raise SystemExit('没有找到素材，或采样步长超出 0.5~60 秒')
    out.mkdir(parents=True,exist_ok=False)
    data={}
    try: font=ImageFont.truetype('DejaVuSans.ttf',24)
    except OSError: font=ImageFont.load_default(size=23)
    for p in files:
        print(p,flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            try:
                duration=float(sp.check_output(['ffprobe','-v','error','-show_entries',
                  'format=duration','-of','csv=p=0',str(p)]))
                n=math.ceil(duration/step)
                if n<=0: continue
                length=duration/n
                run('-i',p,'-map','0:v:0','-vf',f'fps={3/length},'+fit(384,216),
                    '-q:v','3',Path(tmp)/'%08d.jpg')
            except (ValueError,sp.CalledProcessError):
                print('跳过无法读取的素材',p);continue
            frames=sorted(Path(tmp).glob('*.jpg'))
            if not frames: print('未取到画面',p);continue
            for j in range(n):
                i=len(data)+1
                y=((i-1)%6)*224
                if y==0: page=Image.new('RGB',(1272,1344),'#101820')
                ImageDraw.Draw(page).text((8,y+90),f'#{i}',font=font,fill='#69e4ca')
                for k in range(3):
                    with Image.open(frames[min(3*j+k,len(frames)-1)]) as im:
                        page.paste(im,(120+k*384,y))
                data[str(i)]=[str(p),round(j*length,5),round(length,5)]
                if i%6==0 or (j==n-1):
                    page.save(out/f'board_{(i-1)//6+1:04}.jpg',quality=87)
            (out/'index.json').write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding='utf8')
    if not data: raise SystemExit('没有可用画面，请检查视频文件并使用新的输出目录重试')
    print('候选数',len(data),'预览图目录',out)

def cut(out,ids):
    data=json.loads((out/'index.json').read_text(encoding='utf8'))
    if any(i not in data for i in ids): raise SystemExit('编号不存在，请检查 '+str(ids))
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        paths=[]
        for j,i in enumerate(ids):
            p,start,length=data[i]
            f=folder/f'{j}.mp4'
            run('-ss',start,'-i',p,'-t',length,'-map','0:v:0','-an','-vf',fit(1920,1080)+',fps=30',
                '-pix_fmt','yuv420p','-c:v','libx264','-crf','19','-preset','veryfast',f)
            paths.append("file '"+f.name+"'")
        listing=folder/'list.txt'
        listing.write_text('\n'.join(paths)+'\n')
        index=1
        while (out/f'rough_{index}.mp4').exists(): index+=1
        target=out/f'rough_{index}.mp4'
        run('-f','concat','-i',listing,'-c','copy','-movflags','+faststart',target)
        print(target)

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    sub=cli.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('scan')
    a.add_argument('source',type=Path);a.add_argument('output',type=Path)
    a.add_argument('--step',type=float,default=3)
    b=sub.add_parser('cut');b.add_argument('output',type=Path);b.add_argument('ids',nargs='+')
    args=cli.parse_args()
    if not all(shutil.which(x) for x in ['ffmpeg','ffprobe']): cli.error('请先安装 FFmpeg')
    if args.cmd=='scan': scan(args.source.resolve(),args.output,args.step)
    else: cut(args.output,args.ids)
