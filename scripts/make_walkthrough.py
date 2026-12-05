"""Create a captioned walkthrough from actual browser smoke-test screenshots.
Requires ffmpeg on PATH and DejaVu Sans or equivalent. No simulated UI.
"""
import subprocess,tempfile
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
ROOT=Path(__file__).resolve().parents[1];out=ROOT/'docs'/'demo'
steps=[('01_dashboard','01 / Workspace','React dashboard: monitor queue, processing, completed and failed jobs.'),('02_upload','02 / Batch upload','Five real fixture files were submitted to the FastAPI upload endpoint.'),('03_validation','03 / Review validation','A deliberately incorrect invoice total is flagged for manual review.'),('04_corrected','04 / Correct and audit','The reviewer saves a correction; validation reruns and revision history is retained.'),('05_search','05 / Semantic search','Search for advisory; local semantic ranking retrieves consulting invoices.'),('06_compare','06 / PDF-to-Excel verification','Compare two extracted records; matching fields are verified individually.'),('07_failure','07 / Failure handling','A corrupt document is flagged as failed and can be queued for another attempt.')]
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp);font_path='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf';bold='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
    for i,(name,title,desc) in enumerate(steps):
        img=Image.open(out/(name+'.png')).convert('RGB');img.thumbnail((1440,1080));frame=Image.new('RGB',(1440,1200),'#10283b');frame.paste(img,((1440-img.width)//2,0));draw=ImageDraw.Draw(frame);draw.text((36,1092),title,font=ImageFont.truetype(bold,28),fill='#8be1db');draw.text((36,1136),desc,font=ImageFont.truetype(font_path,23),fill='white');frame.save(p/f'{i:02d}.png')
    concat=p/'concat.txt';concat.write_text(''.join(f"file '{p/f'{i:02d}.png'}'\nduration 6\n" for i in range(len(steps)))+f"file '{p/f'{len(steps)-1:02d}.png'}'\n")
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',str(concat),'-r','25','-c:v','libx264','-preset','fast','-crf','23','-pix_fmt','yuv420p','-movflags','+faststart',str(ROOT/'docs'/'walkthrough.mp4')],check=True)
