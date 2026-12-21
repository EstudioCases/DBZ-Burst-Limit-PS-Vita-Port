"""Rasterize the static PAL combat arena directly from its NUX file."""
import argparse
import math
from pathlib import Path
import numpy as np
from numba import njit
from PIL import Image
from cpk import Cpk
from mesh import read_nux
from ntxr import surfaces


@njit(inline="always")
def bilinear(tex,u,v,ch):
    h,w,_=tex.shape
    x=u*w-.5
    y=v*h-.5
    ix,iy=math.floor(x),math.floor(y)
    fx,fy=x-ix,y-iy
    xa,xb,ya,yb=ix%w,(ix+1)%w,iy%h,(iy+1)%h
    a=tex[ya,xa,ch]*(1-fx)+tex[ya,xb,ch]*fx
    b=tex[yb,xa,ch]*(1-fx)+tex[yb,xb,ch]*fx
    return a*(1-fy)+b*fy


@njit
def draw(p,buf,depth,tex,extra,pair):
    h,w,_=buf.shape
    for tri in p:
        ax,ay=tri[0,0],tri[0,1]
        bx,by=tri[1,0],tri[1,1]
        cx,cy=tri[2,0],tri[2,1]
        l,r=max(0,math.ceil(min(ax,bx,cx))),min(w-1,math.floor(max(ax,bx,cx)))
        t,b=max(0,math.ceil(min(ay,by,cy))),min(h-1,math.floor(max(ay,by,cy)))
        det=(bx-ax)*(cy-ay)-(cx-ax)*(by-ay)
        if abs(det)<1.e-10 or l>r or t>b: continue
        for y in range(t,b+1):
            for x in range(l,r+1):
                vb=((x-ax)*(cy-ay)-(cx-ax)*(y-ay))/det
                vc=((bx-ax)*(y-ay)-(x-ax)*(by-ay))/det
                va=1-vb-vc
                if min(va,vb,vc)<-1.e-8:continue
                a,b1,c=va*tri[0,2],vb*tri[1,2],vc*tri[2,2]
                z=a+b1+c
                if z<depth[y,x]-1.e-8:continue
                a/=z
                b1/=z
                c/=z
                u=a*tri[0,3]+b1*tri[1,3]+c*tri[2,3]
                v=a*tri[0,4]+b1*tri[1,4]+c*tri[2,4]
                color_alpha=(a*tri[0,10]+b1*tri[1,10]+c*tri[2,10])/255.
                alpha=bilinear(tex,u,v,3)/255.
                if pair:
                    uu=a*tri[0,5]+b1*tri[1,5]+c*tri[2,5]
                    vv=a*tri[0,6]+b1*tri[1,6]+c*tri[2,6]
                    opacity=color_alpha
                else:opacity=alpha*color_alpha
                if opacity<=.003:continue
                for ch in range(3):
                    cc=(a*tri[0,7+ch]+b1*tri[1,7+ch]+c*tri[2,7+ch])/255.
                    base=bilinear(tex,u,v,ch)
                    if pair:
                        base=base*alpha+bilinear(extra,uu,vv,ch)*(1-alpha)
                    buf[y,x,ch]=min(255.,base*cc*opacity+buf[y,x,ch]*(1-opacity)+.5)
                if opacity>.66:depth[y,x]=z


def cut(tris):
    # Clip near plane before dividing by Z, including both UV sets.
    good=tris[:,:,2]>=1.
    emit=[]
    for tri in tris[np.any(good,1)&~np.all(good,1)]:
        out=[]
        for i,v in enumerate(tri):
            prev=tri[i-1]
            if (v[2]>=1)!=(prev[2]>=1):
                out.append(prev+(v-prev)*((1-prev[2])/(v[2]-prev[2])))
            if v[2]>=1:out.append(v)
        emit.append(out[:3])
        if len(out)==4:emit.append([out[0],out[2],out[3]])
    keep=tris[np.all(good,1)]
    return np.concatenate([keep,np.array(emit)]) if emit else keep


def render(data,angle,scale=1,dist=55.,focal=840.,horizon=390.,terrain=False):
    meshes=read_nux(data)
    groups=(meshes[1].groups+meshes[0].groups) if terrain else meshes[0].groups
    atlas={s.gid:np.array(s.pixels()) for s in surfaces(data)}
    h,w=600*scale,1280*scale
    buf=np.zeros((h,w,3),np.uint8)
    depth=np.zeros((h,w),np.float64)
    yaw=math.radians(angle)
    co,si=math.cos(yaw),math.sin(yaw)
    eye=(492.-horizon)*dist/focal
    for g in groups:
        if not g.texture_ids:continue
        X,Y,Z=g.positions.astype(np.float64).T
        cam=np.stack([X*co+Z*si,eye-Y,dist+X*si-Z*co],axis=-1)
        uv=np.nan_to_num(g.uvs,nan=0,posinf=0,neginf=0)
        attrs=np.column_stack([cam,uv[:,0],uv[:,-1],g.colors])
        tri=cut(attrs[g.triangles])
        if not len(tri):continue
        tri[:,:,2]=1./tri[:,:,2]
        tri[:,:,0]=(640+tri[:,:,0]*tri[:,:,2]*focal)*scale-.5
        tri[:,:,1]=(horizon+tri[:,:,1]*tri[:,:,2]*focal)*scale-.5
        a,b=g.texture_ids[0],g.texture_ids[-1]
        draw(tri,buf,depth,atlas[a],atlas[b],a!=b)
    img=Image.fromarray(buf)
    if scale>1:img=img.resize((1280,600),Image.Resampling.LANCZOS)
    return img.convert("RGBA")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path,help="LONG2DATA_EU.CPK")
    parser.add_argument("output",type=Path)
    parser.add_argument("--stage",default="BBPLNA")
    parser.add_argument("--angle",type=float,default=159.)
    parser.add_argument("--scale",type=int,default=3)
    parser.add_argument("--preview",type=Path)
    args=parser.parse_args()
    title=args.stage
    data=Cpk(args.archive).read(f"PAC/CMN/BG/{title}/{title}.NUX")
    rendered=render(data,args.angle,args.scale)
    args.output.parent.mkdir(exist_ok=True,parents=True)
    args.output.write_bytes(rendered.tobytes())
    if args.preview:rendered.save(args.preview)
    print(f"{title} 1280x600 RGBA8 {args.output} {len(rendered.tobytes())} bytes")


if __name__=="__main__":main()
