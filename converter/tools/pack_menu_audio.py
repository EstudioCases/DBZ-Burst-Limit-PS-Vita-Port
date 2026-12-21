"""Empaqueta pistas y botones PAL del título y el menú para el mezclador Vita."""
import argparse
import ctypes as C
import os
from pathlib import Path
import struct
import subprocess
import tempfile
from cpk import Cpk, utf_rows
from pack_nat_audio import decode

ROOT = Path(__file__).resolve().parents[1]
BUTTONS = (("SYSTEM", "SysID01_Cursor1_aif"),
           ("MENU", "SysID03_OKsound1_aif"),
           ("MENU", "SysID08_CancelSound_aif"),
           ("MENU", "ID04_ModeSelectedSE_aif"))
# Menú introducción, menú bucle, título una vez. Muestras reales de AIX.
SAMPLES = (1153153, 4252641, 1271680)


def buttons(data, dll):
    cpk = Cpk(data / "LONG2DATA_EU.CPK")
    for bank, name in BUTTONS:
        path = "SOUND/CSB/CMN/" + bank + "_SE.CSB"
        raw = cpk.read(path)
        table = next(x["utf"] for x in utf_rows(raw) if x["name"] == "SOUND_ELEMENT")
        cue = next(x for x in utf_rows(table) if x["name"].endswith("/" + name))
        if cpk.entries[path].compressed:
            raise ValueError(path)
        yield decode(cpk, dll, (cpk.entries[path],raw,None), cue, 44100)


def encode(pcm, work, count):
    wave = work / "track.wav"
    subprocess.run(["ffmpeg","-v","error","-y","-f","s16le","-ar","48000","-ac","2",
                    "-i","pipe:0","-c:a","adpcm_ima_wav","-block_size","1024",str(wave)],
                   input=pcm,check=True)
    data = wave.read_bytes()
    i = 12
    while i+8 <= len(data):
        tag, size = struct.unpack_from("<4sI", data, i)
        if tag == b"fmt " and struct.unpack_from("<HHIIHHH",data,i+8)[:3] != (17,2,48000):
            raise ValueError("Formato IMA no válido")
        if tag == b"data":
            if size != ((count+1016)//1017)*1024 or len(data)<i+8+size:
                raise ValueError("Bloque de música incompleto")
            return data[i+8:i+8+size]
        i += 8 + size + size%2
    raise ValueError("No hay datos de audio")


def music(data, dll, work):
    afs = data / "SOUND/ADX/BGM.AFS"
    for track, lengths in ((0,SAMPLES[:2]),(33,SAMPLES[2:])):
        with afs.open("rb") as f:
            f.seek(8+track*8)
            offset, = struct.unpack("<I",f.read(4))
            f.seek(offset)
            h = f.read(80)
            if tuple(struct.unpack_from(">I",h,40+16*i)[0] for i in range(len(lengths)))!=lengths:
                raise ValueError("Pista PAL inesperada")
        handle = dll.bl_bgm_open(os.fsencode(afs), track, 0)
        if not handle:
            raise ValueError(afs)
        try:
            for n in lengths:
                pcm = (C.c_int16*(n*2))()
                if dll.bl_bgm_read(handle,pcm,n,2)!=n:
                    raise ValueError("Tramo incompleto")
                buf = encode(bytes(pcm),work,n)
                print("AFS",track,"offset",offset,"samples",n,"bytes",len(buf))
                yield buf
        finally:
            dll.bl_bgm_close(handle)


def pack(data, destination, work):
    lib = Path(__file__).resolve().with_name("sound.dll")
    dll = C.CDLL(str(lib))
    try:
        p,u = C.c_void_p,C.c_uint
        for kind in ("voice","bgm"):
            fn = getattr(dll,"bl_"+kind+"_open")
            fn.restype = p
            fn.argtypes = [C.c_char_p,u,u]
            getattr(dll,"bl_"+kind+"_close").argtypes = [p]
        dll.bl_bgm_read.argtypes = dll.bl_voice_mix.argtypes = [p,p,u,u]
        cues = list(buttons(data,dll))
        tmp = destination.with_suffix(".part")
        with tmp.open("wb") as w:
            w.write(struct.pack("<4s8I",b"MNU1",48000,*SAMPLES,*map(len,cues)))
            for x in cues:
                w.write(x)
            for x in music(data,dll,work):
                w.write(x)
        tmp.replace(destination)
    finally:
        import _ctypes
        _ctypes.FreeLibrary(dll._handle)


if __name__=="__main__":
    args = argparse.ArgumentParser()
    args.add_argument("data",type=Path)
    args.add_argument("destination",type=Path)
    cfg = args.parse_args()
    cfg.destination.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as work:
        pack(cfg.data.resolve(),cfg.destination.resolve(),Path(work))
