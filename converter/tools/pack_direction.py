"""PAL Android 16, four directional #BCM rows for the ARM battle loader."""
from pathlib import Path
import tempfile, struct, argparse
from combo_motion import Cpk,MotionBank,BODY_RECORD,amb_records,read_actions,make_model,np,ROOT
def generate(path):
    pack=Cpk(path)
    stem='PAC/CMN/CH/BC16G/BC16G'
    raw=pack.read(stem+'M0.AMB');hand=pack.read(stem+'M1.AMB')
    bank=MotionBank(raw,BODY_RECORD.get('BC16G',12))
    hands=[MotionBank(hand,i) for i in range(2)]
    bcm,bsk=[b for k,_,b in amb_records(raw) if k in (3,4)]
    moves={1120:1632,1121:1633,1632:1632,1633:1633}
    for ref,slot in ((0x770,1120),(0x7b0,1121),(0xcd8,1120),(0xd18,1121)):
        row=struct.unpack_from('>4H2I8H8I',bcm,ref)
        assert row[0]==1 and row[1] in (8,136) and row[10:12]==(slot,moves[slot])
    acts=read_actions(bsk)
    for k in moves:
        assert acts[k].motion==(74 if k>1600 else 72) and bank.clip(acts[k].motion).frames==130
    centers=[]
    with tempfile.TemporaryDirectory() as work:
        tmp=Path(work)
        info=make_model(pack,6,0,6,bsk,moves,hands,bank,acts,tmp,extra={k:[(45,15)] for k in moves},targets=centers)
        data=(tmp/'6.moves').read_bytes()
        xz=(tmp/'6.xz').read_bytes()
    model,nv,nj,count,samples,poses=struct.unpack_from('<6I',data)
    assert (model,nv,nj,count,samples,poses)==(6,7612,120,4,520,260)
    at=24+nv*48
    with (ROOT/'build/data/combos.amv').open('rb') as f:
        f.seek(8+4*model);base=struct.unpack('<I',f.read(4))[0]
        f.seek(base+24);assert data[24:at]==f.read(nv*48)
    labels=data[at:at+count*16];start=at+count*16
    end=start+poses*nj*48
    assert len(data)==end+20*samples and len(xz)==120*poses+12*samples
    pts=np.concatenate(centers)
    receive=np.stack([pts[:,:,0]*.365+pts[:,:,2]*.931,pts[:,:,1]],axis=2).astype('<f4')
    assert np.isfinite(receive).all() and receive.shape==(poses,15,2)
    print(info)
    print('poses',poses,'frames',samples,'joints',nj)
    return struct.pack('<4s7I',b'DAM1',model,nv,nj,count,samples,poses,0)+labels+data[end:]+receive.tobytes()+xz+data[start:end]
if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('cpk',type=Path);args.add_argument('--check',action='store_true')
    args.add_argument('--out',type=Path,default=ROOT/'build/data/direction.amv')
    opt=args.parse_args()
    buf=generate(opt.cpk)
    if opt.check:
        assert opt.out.read_bytes()==buf
    else:
        with opt.out.open('xb') as f:f.write(buf)
    print(len(buf), 'bytes OK')
