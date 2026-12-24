"""Vector motion graphics for a 4:3, 320 x 240 NFC belt display.
Coordinates are in panel pixels. Render at 4x for the 30 fps video master.
All clocks are in 15 Hz SD frames. No sprite sheets or video inputs.
"""
import math
from functools import lru_cache
from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import ImageFont, ImageDraw, Image

K = 4
W, H = 320*K, 240*K
FONTS = Path("C:/Windows/Fonts")
CH = "HarmonyOS_Sans_SC_Bold.ttf"
DIN = "bahnschrift.ttf"
MONO = "consolab.ttf"
DISPLAY = "impact.ttf"
BG = (6, 10, 14)
INK = (8, 14, 18)
PAPER = (232, 241, 239)
FAINT = (109, 131, 140)
AMBER = (255, 169, 26)
ICE = (59, 217, 247)
TAU = math.tau
AA = cv.LINE_AA
cv.setNumThreads(3)


def clamp(u):
    return max(0.,min(1.,u))


def ease(i,a,b):
    u = clamp((i-a)/(b-a))
    return u*u*(3-2*u)


def pulse(i,at,width=2.4):
    return math.exp(-((i-at)/width)**2)


def blend(a,b,u):
    return tuple(round(x+(y-x)*clamp(u)) for x,y in zip(a,b))


def lit(c,p):
    return blend(BG,c,p)


def xy(x,y):
    return round(x*K),round(y*K)


def path(im,c,*p):
    cv.fillPoly(im,[np.int32([xy(*v) for v in p])],c,AA)


def line(im,c,x,y,u,v,weight=1):
    cv.line(im,xy(x,y),xy(u,v),c,round(weight*K),AA)


def box(im,c,x,y,w,h):
    cv.rectangle(im,xy(x,y),xy(x+w,y+h),c,-1)


def arc(im,c,r,a=0,b=360,weight=1,x=160,y=88):
    cv.ellipse(im,xy(x,y),xy(r,r),0,a,b,c,round(weight*K),AA)


def disk(im,c,x,y,r):
    cv.circle(im,xy(x,y),round(r*K),c,-1,AA)


def polar(a,r):
    a = math.radians(a)
    return 160+r*math.cos(a),88+r*math.sin(a)


@lru_cache(220)
def typeset(text,font,h,width,slant,spacing,stroke):
    """Composite only the ink box, so CJK and numeric baselines stay optically centered."""
    f = ImageFont.truetype(str(FONTS/font),104)
    canvas = Image.new("L",(round(f.getlength(text))+len(text)*(spacing+8)+30,175))
    pen = ImageDraw.Draw(canvas)
    x = 9
    for char in text:
        pen.text((round(x),5),char,font=f,fill=255,stroke_width=stroke)
        x += f.getlength(char)+spacing
    a = np.asarray(canvas.crop(canvas.getbbox()))
    h = round(h*K)
    w = round(width*K) if width else round(a.shape[1]*h/a.shape[0])
    dx = round(slant*h)
    a = cv.resize(a,(w-dx,h),interpolation=cv.INTER_AREA if h<90 else cv.INTER_CUBIC)
    if dx:
        a = cv.warpAffine(a,np.float32([[1,-dx/h,dx],[0,1,0]]),(w,h))
    return a


def text(im,txt,x,y,h,c,font=CH,width=None,slant=0,spacing=0,stroke=0,anchor=0):
    mask = typeset(txt,font,h,width,slant,spacing,stroke)
    height,w = mask.shape
    left,top = round(x*K-w*(anchor+1)/2),round(y*K-height/2)
    l,t,r,b = max(left,0),max(top,0),min(left+w,W),min(top+height,H)
    if l>=r or t>=b:
        return
    m = mask[t-top:b-top,l-left:r-left]
    area = im[t:b,l:r]
    # Alphablend only along antialiased strokes.
    alpha = m.astype(np.uint16)[:,:,None]
    area[:] = (area*(255-alpha)+alpha*np.uint16(c)+127)//255


@lru_cache(maxsize=1)
def panel():
    im = np.full((H,W,3),BG,np.uint8)
    # Printed substrate. Avoid a repeating single-pixel grid on the display.
    for x in range(15,320,10):
        for y in range(39,144,10):
            disk(im,(31,40,43),x,y,.7)
    for s in (-1,1):
        for y in (39,136):
            x = 160+s*144
            line(im,FAINT,x-3,y,x+3,y,.8)
            line(im,FAINT,x,y-3,x,y+3,.8)
    return im


def header(im,c,stage,tag):
    # Original cut stencil S. No external emblem assets.
    path(im,c,(12,8),(43,8),(38,26),(12,26))
    path(im,INK,(21,11),(36,11),(33,14.3),(22,14.3),(28,16.1),
         (33,16.1),(33,19.5),(29,23),(15,23),(18.5,19.8),(29,19.8),
         (22,18.2),(17.5,18.2),(17.5,14.6))
    text(im,"SIRACUSA",46,17,12.6,PAPER,DISPLAY,81,.14,6,anchor=-1)
    path(im,lit(c,.34),(135,10),(140,10),(134,24),(129,24))
    line(im,lit(c,.35),144,17,203,17,.9)
    text(im,tag,254,17,10,c,MONO,spacing=3,anchor=1)
    for j in range(3):
        x = 264+15*j
        path(im,c if j<stage else lit(c,.19),(x,24),(x+5,10),(x+16,10),(x+11,24))


def banner(im,c,caption,label,emph=0):
    # Headline, with a fixed visual baseline across every state.
    w = 243 if len(caption)==4 else 285
    gap = 8 if len(caption)==4 else 2
    if emph:
        d = 155*emph
        path(im,c,(169-d,150),(170+d,150),(151+d,201),(150-d,201))
    text(im,caption,160,175.5,42 if len(caption)==4 else 39,
         INK if emph else PAPER,CH,w,.095,gap,2)
    # Cut-corner command strip with diagonal safety marking at both ends.
    path(im,c,(12,219),(21,210),(308,210),(308,224),(300,232),(12,232))
    for i in range(5):
        for x in (16+i*9,249+i*9):
            path(im,INK,(x,232.5),(x+10,209.5),(x+15.2,209.5),(x+5.2,232.5))
    cn = any(ord(ch)>255 for ch in label)
    text(im,label,160,221,15 if cn else 12.7,INK,CH if cn else DIN,
         154 if cn else min(174,len(label)*11),.065,9 if cn else 8,2)


def rails(im,c,t,drive,amount):
    """Counter-sliding hazard chevrons; both banks move inward before lock."""
    for sign in (-1,1):
        def pt(x,y):
            return 160+sign*x,y
        for side in (-1,1):
            def rib(points,col):
                path(im,col,*[pt(x,88+side*y) for x,y in points])
            rib([(58,19),(78,45),(138,45),(138,42),(81,42)],lit(c,.26))
            rib([(84,41),(137,41),(137,37),(89,37)],lit(c,.66))
            for j in range(6):
                x = 86+j*9
                rib([(x,44),(x+3,44),(x+6,49),(x+3,49)],lit(c,.42))
        for j in range(3):
            x = 62+j*21+6*(1-drive)
            v = .5+.5*math.cos(TAU*(t-j*.235))
            color = lit(c,min(1,.14+.72*v**2+.46*drive))
            path(im,color,*[pt(x+a,b) for a,b in
                 [(0,88),(22,58),(36,58),(15,88),(36,118),(22,118)]])
        for j in range(9):
            x,y = pt(145,60+j*7)
            line(im,c if j/9<amount else lit(c,.15),x,y,x+6*sign,y,3)


def ring(im,c,t,progress,drive):
    disk(im,INK,160,88,57)
    arc(im,lit(c,.15),48,weight=5)
    if progress>0:
        arc(im,c,48,-90,-90+359.99*progress,5)
    for j in range(48):
        a = 7.5*j
        strong = j%4==0
        line(im,lit(c,.87 if strong else .35),*polar(a,52),*polar(a,57 if strong else 54),1.6 if strong else .85)
    for j in range(4):
        a = 90*j+360*t
        arc(im,blend(c,PAPER,drive),41,a,a+46+25*drive,2.4)
    disk(im,lit(c,.09+.18*drive),160,88,37)
    for s in (-1,1):
        path(im,PAPER,(160+s*48,88),(160+s*56,84),(160+s*56,92))


def badge(im,c,sweep):
    poly = [(131,70),(182,70),(189,77),(189,107),(131,107)]
    path(im,PAPER,*poly)
    disk(im,INK,146,83,6.2)
    arc(im,INK,9,180,360,-.25,146,100)
    for j,w in enumerate((19,15,10)):
        box(im,INK,163,80+7*j,w,3)
    y = 64+48*sweep
    box(im,c,125,y-1.5,70,3)
    box(im,PAPER,128,y-.5,64,1)


def scan(im,c,u):
    for j in range(3):
        a = clamp(1.5+.9*math.cos(TAU*u-1.7*j)-.86)
        arc(im,blend(lit(c,.36),c,a),13+8*j,-45,45,4.5,161,87)
    path(im,PAPER,(130,76),(150,66),(164,99),(144,109))
    path(im,INK,(134,86),(154,76),(156,81),(136,91))


def tap(im,c,u):
    k = 5*(1-math.cos(TAU*u))*.5
    for j in range(2):
        arc(im,lit(c,.93-.36*j),10+7*j+k*.4,154,386,3,151,74-k)
    path(im,PAPER,(148,116-k),(132,98-k),(132,94-k),(136,91-k),
         (146,97-k),(146,74-k),(156,74-k),(156,87-k),(161,84-k),
         (168,86-k),(182,93-k),(182,103-k),(175,116-k))
    disk(im,PAPER,151,74-k,5)
    for x,y in ((156,86),(165,86),(174,90)):
        line(im,INK,x,y-k,x,y+7-k,1.5)


def checkmark(im,c,amount):
    disk(im,c,160,88,34)
    if amount<.4:
        line(im,INK,141,88,141+13*amount/.4,88+13*amount/.4,8)
    else:
        line(im,INK,141,88,154,101,8)
        u = (amount-.4)/.6
        line(im,INK,154,101,154+26*u,101-27*u,8)


def lock(im,c,opened):
    dx = 7*opened
    arc(im,PAPER,15,180,360,5.5,160+dx,80-6*opened)
    for s in (-1,1):
        x = 160+dx+s*15
        line(im,PAPER,x,80-6*opened,x,90-(9 if s==-1 else 2)*opened,5.5)
    path(im,c,(137,85),(178,85),(183,90),(183,111),(178,116),(137,116))
    disk(im,INK,160,98,6.1)
    path(im,INK,(158,101),(162,101),(164,110),(156,110))


def bolt(im,c,u):
    # A split bolt assembled from two interlocking plates.
    d = 5*(1-u)
    path(im,PAPER,(161-d,57),(183-d,57),(163-d,81),(183-d,81),
         (152-d,100),(157-d,92),(136-d,92))
    path(im,c,(184+d,86),(144+d,121),(153+d,103))


def screw(im,c,u):
    for j in range(3):
        a = -90+j*120+u*240
        path(im,c,*[polar(a+x,r) for x,r in
                    ((0,35),(48,27),(68,9),(16,15),(-18,25))])
    disk(im,PAPER,160,88,8)


def meter(im,c,value):
    x = 160
    t = value/100.
    for s in (-1,1):
        for j in range(4):
            y = 50+j*22
            path(im,lit(c,.88 if (3-j)/4<t else .22),
                 (x+s*100,y),(x+s*117,y),(x+s*125,y+15),(x+s*108,y+15))
        for j in range(10):
            y = 49+j*9
            w = 13 if j%3==0 else 7
            line(im,FAINT,x+s*136,y,x+s*(136+w),y,1.3)
    # Fixed digit cells prevent lateral movement as the value changes.
    xx = (100,158) if value<100 else (87,130,173)
    for j,d in enumerate(f"{value:02d}"):
        text(im,d,xx[j],79,68,PAPER,DISPLAY,53 if value<100 else 40,.08)
    text(im,"%",216,96,33,c,DISPLAY,38,.08)
    for j in range(20):
        x = 65+9.52*j
        path(im,c if j<round(value/5) else lit(c,.18),
             (x,134),(x+3,122),(x+10,122),(x+7,134))


def ui(c,stage,tag,caption,label,symbol,t,drive=.4,progress=1,level=None,emph=False):
    im = panel().copy()
    header(im,c,stage,tag)
    if symbol=="meter":
        meter(im,c,level)
    else:
        rails(im,c,t,drive,progress)
        ring(im,c,t,progress,drive)
        if symbol=="id":
            badge(im,c,.5-.5*math.cos(TAU*t))
        elif symbol=="tap":
            tap(im,c,t)
        elif symbol=="scan":
            scan(im,c,t)
        elif symbol=="lock":
            lock(im,c,level)
        elif symbol=="check":
            checkmark(im,c,level)
        elif symbol=="bolt":
            bolt(im,c,drive)
        elif symbol=="rotor":
            screw(im,c,t)
        else:
            text(im,symbol,160,88,48,c,DISPLAY,36,.08)
    banner(im,c,caption,label,1 if emph else 0)
    return im



def shutter(im,c,i,at):
    """Two opposed angled slides land on the accent, then reveal the prompt."""
    opening = clamp(abs(i-at)/2.7)
    if opening>=1:
        return
    for side in (-1,1):
        def p(u,v):
            return 160+side*(u+208*opening)+(120-v)*.21,v
        path(im,INK,p(0,0),p(400,0),p(400,240),p(0,240))
        for j in range(5):
            a = 5+27*j
            path(im,lit(c,1-j*.18),p(a,0),p(a+15,0),p(a+15,240),p(a,240))
    if opening<.65:
        # Avoid a blank exposure; maintain a solid central alignment mark.
        path(im,c,(128,120),(160,88),(192,120),(160,152))
        path(im,INK,(143,120),(160,103),(177,120),(160,137))


def henshin(i):
    if i<18:
        impact = max(pulse(i,5,1.6),pulse(i,10,1.9))
        im = ui(AMBER,2,"ARM","变身启动","TRANSFORM","lock",
                .58*ease(i,0,6)+.42*ease(i,6,11),.25+.75*impact,
                .4+.6*ease(i,0,12),1-ease(i,5,10))
        # Physical release tabs strike the sides of the dial on each latch.
        for side,at in ((-1,5),(1,10)):
            pos = 80*pulse(i,at,1.45)
            path(im,AMBER,(160+side*162,53),(160+side*(179-pos),53),
                 (160+side*(159-pos),88),(160+side*(179-pos),123),(160+side*162,123))
    elif i<54:
        u = (i-18)/36
        # Accelerate during the ratchet, hesitate and snap to full at the last stop.
        value = round(np.interp(i,[18,24,34,37,44,48,51,53],[0,10,56,68,85,89,100,100]))
        color = (blend(AMBER,PAPER,ease(i,35,37)) if i<37
                 else blend(PAPER,ICE,ease(i,37,39)))
        im = ui(color,2,"SYNC","形态同步","FORM SYNC","meter",u,level=value)
        if 32<=i<43:
            x = round(W*ease(i,31,43))
            edge = np.zeros_like(im)
            for dx,weight,bright in ((0,16,.28),(0,2,.84),(-19,2,.4)):
                line(edge,lit(ICE,bright),x/K+dx+23,32,x/K+dx-3,141,weight)
            cv.add(im,edge,dst=im)
    else:
        u = ease(i,54,65)
        im = ui(ICE,3,"EX","变身完成","荒芜拉普兰德","check",u,
                .32+.68*pulse(i,66,3.3),.63+.37*u,ease(i,54,59),i>=66)
    shutter(im,AMBER,i,17)
    shutter(im,ICE,i,53)
    return im


def finisher(i):
    if i<18:
        pct = round(100*ease(i,0,15))
        return ui(ICE,3,"EX","必杀蓄能","CHARGING","meter",i/18,level=pct)
    if i<42:
        p = (i-18)%8
        n = 1+int((i-18)//8)
        c = blend(ICE,PAPER,pulse(p,0,2)*.63)
        return ui(c,3,f"EX.0{n}","必杀发动","FINISHER","rotor",(i-18)/21,
                  .3+.7*pulse(p,0,2),n/3,emph=p<3)
    return ui(ICE,3,"EX","释放完成","DISCHARGED","check",ease(i,42,65),
              .4+.6*pulse(i,42,4),1,ease(i,42,45),i<51)


def draw(segment,i):
    """Frame at real-valued 15 Hz time i, with seamless periodic wait states."""
    t = i/36
    drive = .5-.34*math.cos(t*TAU)
    if segment=="start":
        im = ui(AMBER,1,"ID","身份识别","拉普兰德 / LAPPLAND","id",
                i/15,.35+.65*pulse(i,6),ease(i,0,18))
        if i<4:
            # The first scan wakes a dark display from a horizontal line.
            y = round(120*K*ease(i,-.5,4))
            im[:120*K-y] = 0
            im[120*K+y:] = 0
        return im
    if segment=="idle":
        return ui(AMBER,1,"TAP","点击确认","拉普兰德 / LAPPLAND","tap",t,drive)
    if segment=="attack":
        return ui(AMBER,2,"PASS","认证通过","AUTHORIZED","check",i/12,
                  .3+.7*pulse(i,4),1,ease(i,0,4),i>=4)
    if segment=="ready":
        return ui(AMBER,2,"NFC","再次刷卡","SCAN TO TRANSFORM","scan",t,drive)
    if segment=="henshin":
        return henshin(i)
    if segment=="awake":
        return ui(ICE,3,"EX","必杀就绪","荒芜拉普兰德","bolt",t,drive)
    if segment.startswith("strike_"):
        s = segment[-1].upper()
        k = "ABC".index(s)
        return ui(ICE,3,"EX","发动攻击","ATTACK  /  "+s,s,
                  i/(12+3*k),.3+.7*pulse(i,3+k),1,emph=3+k<=i<7+k)
    if segment=="interact":
        return ui(ICE,3,"ID","身份确认","荒芜拉普兰德","id",i/24,
                  .25+.75*pulse(i,16),ease(i,0,16))
    if segment.startswith("skill3_"):
        return finisher(i+{"begin":0,"loop":18,"end":42}[segment[7:]])
    if segment=="die":
        c = (blend(ICE,PAPER,ease(i,11,13)) if i<13
             else blend(PAPER,AMBER,ease(i,13,15)))
        im = ui(c,1,"OFF","解除变身","RELEASE","lock",-i/24,
                .3+.7*pulse(i,8),1-ease(i,0,21),ease(i,6,11))
        if i>=21:
            y = round(120*K*(1-ease(i,21,28)))
            im[:120*K-y] = 0
            im[120*K+y:] = 0
        return im
    raise KeyError(segment)
