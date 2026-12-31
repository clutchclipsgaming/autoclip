from PIL import Image, ImageDraw, ImageFont, ImageFilter
import glob, math
F=glob.glob('/usr/share/fonts/truetype/sand-box/google/Russo One/*.ttf')[0]
A=glob.glob('/usr/share/fonts/truetype/sand-box/google/Anton/*.ttf')[0]
def grad(w,h,c1,c2):
    im=Image.new('RGB',(w,h));d=ImageDraw.Draw(im)
    for y in range(h):
        t=y/h; d.line([(0,y),(w,y)],fill=tuple(int(c1[i]*(1-t)+c2[i]*t) for i in range(3)))
    return im
# logo
S=800
im=grad(S,S,(18,10,40),(5,5,12)); d=ImageDraw.Draw(im)
# glow ring
g=Image.new('RGBA',(S,S),(0,0,0,0)); gd=ImageDraw.Draw(g)
gd.ellipse([70,70,S-70,S-70],outline=(0,255,170,255),width=34)
g=g.filter(ImageFilter.GaussianBlur(18)); im.paste(g,(0,0),g); d=ImageDraw.Draw(im)
d.ellipse([90,90,S-90,S-90],outline=(0,255,170),width=14)
# crosshair ticks
c=S//2
for a in range(4):
    ang=a*math.pi/2; r1,r2=250,330
    d.line([(c+r1*math.cos(ang),c+r1*math.sin(ang)),(c+r2*math.cos(ang),c+r2*math.sin(ang))],fill=(255,40,90),width=16)
f=ImageFont.truetype(F,300)
t="CC"; bb=d.textbbox((0,0),t,font=f)
x=(S-(bb[2]-bb[0]))/2-bb[0]; y=(S-(bb[3]-bb[1]))/2-bb[1]
d.text((x+8,y+8),t,font=f,fill=(255,40,90)); d.text((x,y),t,font=f,fill=(255,255,255))
im.save('logo.png')
# banner 2560x1440, safe area 1546x423 centered
W,H=2560,1440
b=grad(W,H,(20,10,45),(4,4,10)); d=ImageDraw.Draw(b)
for i in range(-H,W,90): d.line([(i,0),(i+H,H)],fill=(28,18,58),width=20)
g=Image.new('RGBA',(W,H),(0,0,0,0)); gd=ImageDraw.Draw(g)
gd.rectangle([0,H//2-230,W,H//2+230],fill=(0,0,0,170)); b.paste(g,(0,0),g); d=ImageDraw.Draw(b)
f1=ImageFont.truetype(F,150); f2=ImageFont.truetype(A,70)
t1="CLUTCH CLIPS GAMING"; bb=d.textbbox((0,0),t1,font=f1); x=(W-(bb[2]-bb[0]))/2-bb[0]
d.text((x+7,H//2-150+7),t1,font=f1,fill=(255,40,90)); d.text((x,H//2-150),t1,font=f1,fill=(255,255,255))
t2="BEST STREAMER MOMENTS  •  NEW SHORTS DAILY"; bb=d.textbbox((0,0),t2,font=f2); x=(W-(bb[2]-bb[0]))/2-bb[0]
d.text((x,H//2+60),t2,font=f2,fill=(0,255,170))
d.line([(W//2-773,H//2+175),(W//2+773,H//2+175)],fill=(0,255,170),width=6)
b.save('banner.png'); print('ok')
