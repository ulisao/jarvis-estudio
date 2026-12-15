"""Dibuja las bocas (media y abierta) que se superponen a la ilustración del personaje para que hable.

Las coordenadas son de public/personaje/personaje.webp (796x1657). Uso: python scripts/personaje_bocas.py
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageChops
import math
S=4; X0,Y0,W,H=440,580,160,80
up=[(461,601),(490,608),(515,615),(545,622),(572,628)]
def curva(pts,n=40):
    out=[]
    for i in range(n+1):
        t=i/n*(len(pts)-1); k=min(int(t),len(pts)-2); f=t-k
        out.append((pts[k][0]+(pts[k+1][0]-pts[k][0])*f, pts[k][1]+(pts[k+1][1]-pts[k][1])*f))
    return out
for nombre,h in (("boca-media",13),("boca-abierta",26)):
    im=Image.new("RGBA",(W*S,H*S),(0,0,0,0)); d=ImageDraw.Draw(im)
    U=curva(up); L=[(x, y+h*math.sin(math.pi*i/(len(U)-1))**0.7) for i,(x,y) in enumerate(U)]
    P=lambda pts:[((x-X0)*S,(y-Y0)*S) for x,y in pts]
    d.polygon(P(U+L[::-1]),fill=(70,26,22,255))
    cx,cy=516,616+h*0.72
    d.ellipse(P([(cx-26,cy-h*0.22),(cx+24,cy+h*0.4)]),fill=(168,82,70,255))
    m=Image.new("L",im.size,0); ImageDraw.Draw(m).polygon(P(U+L[::-1]),fill=255)
    im.putalpha(ImageChops.multiply(im.split()[3],m))
    d=ImageDraw.Draw(im)
    d.line(P(U),fill=(40,18,14,255),width=3*S,joint="curve")
    d.line(P(L),fill=(60,26,20,230),width=2*S,joint="curve")
    im.resize((W,H),Image.LANCZOS).save(Path(__file__).resolve().parent.parent / "public" / "personaje" / f"{nombre}.png",optimize=True)
