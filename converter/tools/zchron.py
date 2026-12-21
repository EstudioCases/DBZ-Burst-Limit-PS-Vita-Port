"""Convert PAL UIZCR, the Latin 40px font, #AMA tracks and all 54 full chapter stills."""
from pathlib import Path
import numpy as np
from ui import Cpk,load_ui,read_texts,OutlinedFont
from ntxr import surfaces
from portraits import morton
import struct,argparse,hashlib
LANGS=('SP','UK','DU','FR','IT')
LOC=[
 ('Capítulo','Chapter','Kapitel','Chapitre','Capitolo'),
 ('Objetivos','Objectives','Ziele','Objectifs','Obiettivi'),
 ('Dificultad','Difficulty','Schwierigkeit','Difficulté','Difficoltà'),
 ('Detalles','Details','Details','Détails','Dettagli'),
 ('Desbloqueos','Unlocks','Freigaben','Déblocages','Sbloccati'),
 ('Completado','Cleared','Geschafft','Terminé','Completato'),
 ('Sin registro','No result','Kein Ergebnis','Aucun résultat','Nessun risultato'),
 ('Capítulos','Chapters','Kapitel','Chapitres','Capitoli'),
 ('Récord','Best','Rekord','Record','Record'),
 ('Tiempo','Time','Zeit','Temps','Tempo'),
 ('Puntos','Points','Punkte','Points','Punti'),
 ('Volver','Back','Zurück','Retour','Indietro'),
 ('Continuar','Continue','Weiter','Continuer','Continua'),
 ('Mapa','Map','Karte','Carte','Mappa'),
 ('Comenzar','Start','Start','Commencer','Inizia'),
 ('Siguiente','Next','Weiter','Suivant','Avanti'),
 ('Historial','History','Verlauf','Historique','Cronologia'),
 ('Recompensas','Rewards','Belohnungen','Récompenses','Ricompense'),
 ('Sin superar','Not cleared','Noch offen','À terminer','Da completare'),
 ('Puntuación','Score','Punktzahl','Score','Punteggio'),
 ('Victoria anterior','Earlier victory','Früherer Sieg','Victoire passée','Vittoria precedente'),
 ('Mejor resultado','Best result','Bestes Ergebnis','Meilleur résultat','Miglior risultato'),
 ('Saga','Saga','Saga','Saga','Saga'),
 ('Logros','Achievements','Erfolge','Succès','Obiettivi'),
 ('Página','Page','Seite','Page','Pagina'),
 ('¡Victoria!','Victory!','Sieg!','Victoire !','Vittoria!'),
 ('Ampliar','Zoom in','Vergrößern','Zoom avant','Ingrandisci'),
 ('Alejar','Zoom out','Verkleinern','Zoom arrière','Riduci'),
 ('Mejora','New best','Neuer Rekord','Record battu','Nuovo record'),
 ('Obtenido','Earned','Erhalten','Obtenu','Ottenuto'),
 ('Todavía no hay recompensas.','No rewards yet.','Noch keine Belohnungen.','Aucune récompense.','Ancora nessuna ricompensa.'),
 ('Sin rango guardado','No rank saved','Kein Rang gespeichert','Aucun rang enregistré','Nessun grado salvato'),
 ('Supera más capítulos de Crónicas Z.','Clear more chapters in Z Chronicles.','Schließe mehr Kapitel ab.','Termine des chapitres des Chroniques Z.','Completa altri capitoli delle Cronache Z.'),
]
from front import _face
from adhoc_art import _Font,_dxt5
from PIL import Image
import re
def _shoulder(source, letter, font):
    # Keep the original shoulder silhouette. Use TITEL from the PAL disc for
    # the single letter, centered in the existing label area.
    alpha = source.getchannel("A")
    yy = np.arange(32)[:, None]
    border = np.asarray(alpha) > 127
    body = np.pad(border, 2)
    inside = np.logical_and.reduce([body[y:y+32, x:x+32] for x, y in
                                    ((0, 2), (4, 2), (2, 0), (2, 4))])
    face = np.where(inside, 248 - np.clip(yy - 12, 0, 12) * 4, 9).astype(np.uint8)
    out = Image.fromarray(face).convert("RGBA")
    mark = font.line(letter).getchannel("A")
    width = round(14 * mark.width / mark.height)
    mark = mark.resize((width, 14), Image.Resampling.LANCZOS)
    out.paste((12, 16, 24, 255), ((32-width)//2, 9, (32-width)//2+width, 23), mark)
    out.putalpha(alpha)
    return out


def add_aligned(sheet,im,x,y):
    w,h=im.size
    assert (w|h|x|y)&3==0
    data=np.frombuffer(_dxt5(im),'<u2').byteswap().view('u1').reshape(h//4,w//4,16)
    sheet[y//4:(y+h)//4,x//4:(x+w)//4]=data
def nfx(c,lang):
    f=c.read('PAC/'+lang+'/FIX/ZCT.NFX')
    base=struct.unpack_from('>I',f,12)[0]
    o=struct.unpack_from('>267I',f,base+4)
    return [f[base+o[i]:base+o[i+1]-4].decode('utf-16-be') for i in range(266)]
def emit(path,dst):
 c=Cpk(path)
 font=OutlinedFont(c,40)
 codes={k:ord(k) for k in font.glyphs if ord(k)<127}
 codes.update({k:i+128 for i,k in enumerate(sorted(set(font.glyphs)-set(codes)))})
 codes[' ']=32
 pages={tex.gid:offset for offset,tex in zip([0,120],font.bank)}
 letters=[(0,0,0,0)]*256
 letters[32]=(0,0,0,12*16)
 for ch,g in font.glyphs.items():
    u,v,r,b=g.uv
    assert (r-u,b-v)==(40,40)
    letters[codes[ch]]=(u,v+pages[g.gid],round(g.bearing_x*16),round((g.advance+g.bearing_x-1)*16))
 def enc(s):
    s=s.replace('？','?').replace('●',' ')
    return bytes(10 if j=='\n' else 32 if j.isspace() else codes[j] for j in s.strip())+b'\0'
 def track(q):
    xy=[round(m) for p in q.xy for m in p]
    uv=[round(m)for m in q.uv]
    assert len(uv)==4
    return struct.pack('<14h',*xy,*uv,round(q.rgba[3]*255),q.slot)
 def texture(k):
    return next(surfaces(c.read('PAC/CMN/FIX/'+k+'.NUT')))
 def add(sheet,p,x,y):
    assert p.fmt==2
    h,w=p.height//4,p.width//4
    sheet[y//4:y//4+h,x//4:x//4+w]=np.frombuffer(p.mips[0],'u1',w*h*16).reshape(h,w,16)
 lay,art=load_ui(c,'UIZCR_TOP','SP')
 tracks=b''.join(track(q) for root,n,cut in [(5,132,2),(7,90,0),(2,1421,0),(12,60,0)]
                      for i in range(n)for q in lay.sample(root,i)[cut:None if root!=12 else 1])
 assert len(tracks)==28*(132*7+90*4+1421*3+60),len(tracks)
 dst=Path(dst)
 with dst.open('wb') as out:
    out.write(struct.pack('<4I',0x32435a42,len(tracks),len(LOC),5))
    out.write(tracks)
    out.write(b''.join(struct.pack('<4h',*l) for l in letters))
    for j,lang in enumerate(LANGS):
        _,art=load_ui(c,'UIZCR_TOP',lang)
        sheet=np.zeros((128,512,16),'u1')
        for tex in font.bank:add(sheet,tex,0,pages[tex.gid])
        for slot,x,y in [(0,0,204),(1,0,276),(2,1284,0),(3,1732,0),(4,1732,36),(8,1732,72),(9,1820,72),(10,1732,160),(12,0,348),(13,0,428),(14,832,356)]:add(sheet,art[slot],x,y)
        for k,name in enumerate(('UIZCR_LINE','UIZCR_LINE2')):add(sheet,texture(name),1940+40*k,0)
        _,win=load_ui(c,'UICMN_WINDOW',lang)
        for slot,x in ((18,836),(22,884),(23,924),(24,1012),(25,1124)):
            add(sheet,win[slot],x,212)
        for i,k in enumerate(['cross','circle','square','triangle']):
            add_aligned(sheet,_face(k).resize((32,32)),1284+36*i,212)
        title=_Font(c,"PAC/UK/FIX/TITEL")
        for i,k in enumerate("LR"):
            add_aligned(sheet,_shoulder(win[6-i].pixels(),k,title),1428+i*36,212)
        for i in range(4):
            add(sheet,win[8],1500+i*36,212)
        mask=art[15].pixels().getchannel("R").resize((208,116),Image.Resampling.LANCZOS)
        shade=Image.new("RGBA",mask.size)
        shade.putalpha(mask)
        add_aligned(sheet,shade,1672,212)
        _,tab=load_ui(c,'UICMN_TAB',lang)
        def block(p,s,t,w,h,x,y):
            buf=np.frombuffer(p.mips[0],'u1',p.width*p.height).reshape(p.height//4,p.width//4,16)
            sheet[y//4:(y+h)//4,x//4:(x+w)//4]=buf[t//4:(t+h)//4,s//4:(s+w)//4]
        block(tab[0],1132,0,52,48,1892,212)
        block(tab[2],0,420,40,44,1952,212)
        block(tab[0],0,72,976,56,692,440)
        # Repeated horizontal interior, preserve the two original vertical edges.
        block(tab[0],0,132,48,124,1892,268)
        block(tab[0],932,132,48,124,1940,268)
        strings=[]
        for name,count in [('ZCHRONICLE',130),('UNLOCK',277)]:
            data=read_texts(c.read('PAC/'+lang+'/FIX/LONG2_'+name+'.BIN'))
            assert len(data)==count
            strings.extend(data)
        strings.extend(row[j] for row in LOC)
        strings.extend(nfx(c,lang))
        strings.append(["Logro desbloqueado","Achievement unlocked","Erfolg freigeschaltet","Succès déverrouillé","Obiettivo sbloccato"][j])
        z=bytearray(1536)
        for k,s in enumerate(strings):
            struct.pack_into('<H',z,2*k,len(z))
            if k>=440 and k<706:
                marks=('UP','DOWN','LEFT','RIGHT','LB','RB','OK','CANCEL','X','Y','LT','RT')
                s=re.sub(r'\[([^]]+)\]',lambda m:chr(1+marks.index(m[1].upper())+(marks.index(m[1].upper())>=9)) if m[1].upper() in marks else m[0],s)
                z+=bytes(ord(c)if ord(c)<32 else codes[c] for c in s.replace('？','?'))+b'\0'
            else:z+=enc(s)
        print(lang,len(strings),len(z))
        assert len(z)<32768 and len(strings)<768
        out.write(z.ljust(32768,b'\0'))
        out.write(morton(sheet))
    # No recompression. Store each original 1280x720 in a swizzled 2048x1024.
    base=out.tell()
    for prefix,count in [('S',9),('F',20),('C',25)]:
        for i in range(1,count+1):
            tex=texture(f'UIZCR_X/UIZCR_{prefix}{i:02d}')
            assert (tex.width,tex.height,tex.fmt)==(1280,720,0)
            a=np.frombuffer(tex.mips[0],np.uint8,count=460800).reshape(180,320,8)
            # Map the first eight bytes of each 16-byte slot, then keep the BC1 bytes.
            block=np.zeros((256,512,16),'u1')
            block[:180,:320,:8]=a
            data=np.frombuffer(morton(block),'u1').reshape(-1,16)[:,:8].copy()
            out.write(data)
    for lang in ('SP','UK'):
        _,tab=load_ui(c,'UICMN_TAB',lang)
        sheet=np.zeros((256,256,16),'u1')
        add(sheet,tab[1],0,0)
        out.write(morton(sheet))
    _,tab=load_ui(c,'UICMN_TAB','SP')
    sheet=np.zeros((128,512,16),'u1')
    add(sheet,tab[0],0,0)
    out.write(morton(sheet))
    extra=list(surfaces(c.read('PAC/CMN/FIX/UIZCR_ALL.NUT')))
    sheet=np.zeros((128,512,16),'u1')
    for j,k in enumerate([59,60,48,49,25,26,27]):add(sheet,extra[k],j%4*424,j//4*240)
    out.write(morton(sheet))
 assert dst.stat().st_size==base+58*1048576
 print('UIZCR',len(tracks),'offset',base,'total',dst.stat().st_size,hashlib.sha256(dst.read_bytes()).hexdigest())
def layers(path,dst):
 c=Cpk(path)
 lay,art=load_ui(c,'UIZCR_TOP','SP')
 with Path(dst).open('w',encoding='utf-8',newline='\n')as f:
    print('/* Generated from UIZCR_TOP by tools/zchron.py --layers. */',file=f)
    for name,root,frames,ids in [('zSplash',0,120,range(6)),('zOpen',10,38,[0,1,2,3,4,11]),('zSaga',24,41,[0]),('zAlert',19,80,[0])]:
        print('static const ZKey '+name+f'[{frames}][{len(ids)}]={{',file=f)
        for t in range(frames):
            draw=lay.sample(root,t)
            row=[]
            for j in ids:
                q=draw[j]
                xy=','.join(str(round(m))for p in q.xy for m in p)
                uv=','.join(str(round(m))for m in (q.uv or [0]*4))
                row.append('{{'+xy+'},{'+uv+'},'+str(round(q.rgba[3]*255))+','+str(q.slot if q.slot is not None else -1)+'}')
            print('    {'+','.join(row)+'},',file=f)
        print('};',file=f)
    tab,_=load_ui(c,'UICMN_TAB','SP')
    print('static const ZKey zStamp[5][26][3]={',file=f)
    for r in range(44,39,-1):
        print('  {',file=f)
        for t in range(201,227):
            row=[]
            for q in tab.sample(r,t):
                if q.slot!=1:continue
                xy=','.join(str(round(m))for p in q.xy for m in p)
                uv=','.join(str(round(m))for m in q.uv)
                row.append('{{'+xy+'},{'+uv+'},'+str(round(q.rgba[3]*255))+',1}')
            assert len(row)==3
            print('    {'+','.join(row)+'},',file=f)
        print('  },',file=f)
    print('};',file=f)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('cpk',type=Path);p.add_argument('out',type=Path)
 p.add_argument('--layers',type=Path)
 opts=p.parse_args();emit(opts.cpk,opts.out)
 if opts.layers:layers(opts.cpk,opts.layers)
