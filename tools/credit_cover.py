"""Typeset a 2:1 project cover for the repository and social previews."""
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def cover(path, font_path, names):
    s = 3
    w, h = 1280, 640
    y, x = np.ogrid[:h, :w]
    cx, cy = 1015, 312
    radius = np.sqrt((x-cx)**2 + (y-cy)**2)
    def color(v):
        return np.float32(v)
    glow = np.exp(-((radius/382)**2))
    base = color((7, 10, 16)) + glow[:,:,None]*color((39, 46, 64))
    base += np.exp(-((radius-189)/36)**2)[:,:,None]*color((6, 8, 14))
    im = Image.fromarray(np.uint8(base)).resize((w*s,h*s),Image.Resampling.BICUBIC)
    d = ImageDraw.Draw(im)
    silver, tint, white = "#abbcd3", "#facb84", "#f4f6fd"
    rule = "#3c495e"

    def point(x,y):
        return round(x*s),round(y*s)
    def line(x1,y1,x2,y2,ink,width=1):
        d.line([point(x1,y1),point(x2,y2)],ink,width=round(width*s))
    def label(x,y,words,size,ink,spacing=0):
        font=ImageFont.truetype(str(font_path),round(size*s))
        for letter in words:
            d.text(point(x,y),letter,font=font,fill=ink,anchor='ls')
            x += font.getlength(letter)/s + spacing
        return x
    def polar(rad,deg):
        a=math.radians(deg)
        return cx+rad*math.cos(a),cy+rad*math.sin(a)
    def arc(r,start,end,ink,stroke=1):
        d.arc([point(cx-r,cy-r),point(cx+r,cy+r)],start,end,ink,width=round(stroke*s))

    for r in (269,324,395):
        arc(r,0,360,"#243143",.7)
    for angle in range(0,360,45):
        line(*polar(166,angle),*polar(324,angle),"#344054",.8)
    for r in (168,180,194,218):
        arc(r,0,360,"#62738d" if r==194 else rule,.8)
    for a in range(0,360,2):
        line(*polar(201,a),*polar(215 if not a%10 else 207,a),
             tint if 270<=a<320 else silver if not a%10 else "#72849b",
             2 if not a%10 else 1)
    for a in (40,130,220,310):
        arc(185,a-31,a+14,"#bacbe0",2)
        arc(232,a+3,a+13,tint,4)
    for a in (0,90,180,270):
        d.polygon([point(*polar(r,a+da)) for r,da in ((220,0),(235,-1.6),(235,1.6))],fill=tint)
    # Credential and reader symbol. Render off-screen so all edges stay sharp.
    layer=Image.new("RGBA",(420*s,420*s))
    pen=ImageDraw.Draw(layer)
    pen.rounded_rectangle([point(87,131),point(333,289)],radius=17*s,
                          fill="#121925",outline=white,width=s*4)
    pen.rounded_rectangle([point(98,142),point(322,278)],radius=11*s,
                          outline="#66748a",width=s)
    pen.rounded_rectangle([point(118,163),point(164,199)],radius=5*s,
                          outline=tint,width=s*2)
    for xx in (130,152):
        pen.line([point(xx,163),point(xx,199)],fill=tint,width=2*s)
    pen.line([point(118,181),point(164,181)],fill=tint,width=2*s)
    for rad in (23,36,49,62):
        pen.arc([point(228-rad,210-rad),point(228+rad,210+rad)],321,399,white,width=5*s)
    for yy,ln in ((238,82),(252,50)):
        pen.line([point(118,yy),point(118+ln,yy)],fill=silver,width=3*s)
    im.paste((rot:=layer.rotate(14,resample=Image.Resampling.BICUBIC)),
             point(cx-210,cy-210),rot)
    for j in range(3):
        line(77+j*11,77,86+j*11,57,tint,4)
    label(129,75,'NFC  /  DRIVER',19,silver,3.4)
    line(73,113,690,113,rule)
    label(70,203,'明日方舟',32,tint,6)
    label(65,332,'通行证腰带',111,white,5)
    label(75,394,'刷卡识别     /     触屏交互     /     声画联动',23,silver,1.6)
    line(73,457,690,457,rule)
    label(75,508,'联 合 研 发',21,tint,2)
    end=label(73,571,names[0],36,white,1.1)
    for sign in (-1,1):
        line(end+24-9*sign,557-9,end+24+9*sign,557+9,tint,3)
    label(end+49,571,names[1],36,white,2)
    im.resize((w,h),Image.Resampling.LANCZOS).save(path,optimize=True)
