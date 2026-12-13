import sys, glob, os
from PIL import Image, ImageDraw
d=sys.argv[1]; out=sys.argv[2]; cols=int(sys.argv[3]) if len(sys.argv)>3 else 6
fs=sorted(glob.glob(os.path.join(d,'p_*.png')))
ims=[Image.open(f).convert('RGB') for f in fs]
w,h=ims[0].size; w2,h2=w//2,h//2
rows=(len(ims)+cols-1)//cols
sheet=Image.new('RGB',(cols*w2,rows*h2),'black'); dr=ImageDraw.Draw(sheet)
for i,(f,im) in enumerate(zip(fs,ims)):
    x,y=(i%cols)*w2,(i//cols)*h2; sheet.paste(im.resize((w2,h2)),(x,y))
    fr=int(os.path.basename(f)[2:7]); dr.rectangle([x,y,x+70,y+16],fill='black'); dr.text((x+3,y+2),'%d %.1fs'%(fr,fr/30),fill='yellow')
sheet.save(out)
