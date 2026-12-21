"""Empaqueta el audio de combate desde los archivos originales de LONG2DATA."""
import argparse
import ctypes as C
import os
from pathlib import Path
import struct
import subprocess
import tempfile
from cpk import Cpk, utf_rows

root = Path(__file__).resolve().parents[1]
# La partida Versus PAL usa la pista AIX 1. Su tramo central tiene 4599784 muestras.
sounds = (
    ("COMMON", "DBZP_BigPumchHit_aif"), ("COMMON", "05_For_14_BigGuard_aif"),
    ("COMMON", "15_DBZ3_Beam_01_aif"), ("COMMON", "DBZP_BurstSmashHit_aif"),
    ("GOK", "Lon2_GOK_KiaiCharge_aif"), ("GOK", "Lon2_KamehameWave_aif"),
    ("COMMON", "DBZP_BurstDash_6+1db_AIF"), ("COMMON", "DBZP_ConbiKicks_aif"),
)
fighters = ("GOK", "VGT", "PIC", "TRX", "18G", "KLL", "16G", "17G", "BDK", "BRL", "CEL",
            "FRZ", "GHM", "GHS", "GNY", "NAP", "RAD", "RCM", "SBM", "TSH", "YMC")


def bank_tables(cpk, key):
    entry = cpk.entries["SOUND/CSB/"+key+".CSB"]
    with cpk.path.open("rb") as f:
        f.seek(entry.offset)
        bank = f.read(entry.size)
    tables = {r["name"]:r["utf"] for r in utf_rows(bank)}
    return entry, bank, tables


def decode(cpk, dll, record, info, rate):
    entry, bank, _ = record
    blob = info["data"]
    if info["stmflg"] or not blob:
        raise ValueError(info["name"])
    stream = dll.bl_voice_open(os.fsencode(cpk.path), entry.offset+bank.index(blob),len(blob))
    if not stream:
        raise ValueError(info["name"])
    n = (info["nsmpl"]*48000+info["sfreq"]-1)//info["sfreq"]
    pcm = (C.c_int16*(n*2))()
    try:
        if dll.bl_voice_mix(stream,pcm,n,32768)!=n:
            raise ValueError(info["name"])
    finally:
        dll.bl_voice_close(stream)
    mono = pcm[::2]
    peak = max(map(abs, mono))
    if not peak:
        raise ValueError("Muestra vacía: "+info["name"])
    print(info["name"].split("/")[-1],n,peak)
    # NAU3 conserva el código diferencial original, sin cabeceras ni relleno.
    # Cada parte reinicia el predictor y la fase de interpolación.
    parts = utf_rows(blob)
    if len(parts)!=1 or info["sfreq"]!=rate or info["nch"]!=1:
        raise ValueError(info["name"])
    adx = parts[0]["data"]
    count = info["nsmpl"]
    if struct.unpack_from(">II",adx,8)!=(rate,count) or len(adx)<40+18*((count+31)//32):
        raise ValueError("Longitud incorrecta")
    packed = bytearray(struct.pack("<Ihh",count,*struct.unpack_from(">hh",adx,24)))
    for i in range(40,40+18*((count+31)//32),18):
        step = struct.unpack_from(">H",adx,i)[0]+1
        packed.extend(struct.pack("<H",step))
        packed.extend(adx[i+2:i+18])
    return bytes(packed)


def combat_cues(cpk, dll, lang):
    effects = {}
    out = []
    for key, name in sounds:
        if key not in effects:
            record = bank_tables(cpk,"CMN/BATTLE_"+key+"_SE")
            elements = utf_rows(record[2]["SOUND_ELEMENT"])
            effects[key] = record, {r["name"].split("/")[-1]:r for r in elements}
        record, table = effects[key]
        out.append(decode(cpk,dll,record,table[name],44100))
    for fighter in fighters:
        record = bank_tables(cpk,lang+"/BATTLE_"+fighter+"_VOX")
        tables = record[2]
        cues = {r["id"]:r["synth"] for r in utf_rows(tables["CUE"])}
        synth = {r["synname"]:r["lnkname"].splitlines() for r in utf_rows(tables["SYNTH"])}
        sounds_by_path = {r["name"]:r for r in utf_rows(tables["SOUND_ELEMENT"])}

        def voice(number):
            # Sigue las referencias originales de CUE a SYNTH y SOUND_ELEMENT.
            # Se usa la variante M1 del actor cuando esté disponible.
            # Cell JP tiene nombres propios para impacto y derrota y M2 en 110 y 111.
            pending = [cues[number]]
            seen = set()
            found = []
            while pending:
                node = pending.pop()
                if node in seen:
                    continue
                seen.add(node)
                if node in sounds_by_path:
                    found.append(node)
                pending.extend(reversed(synth.get(node, ())))
            if not found and number in (111,112):
                return b""
            names = [name for name in found if "_"+fighter+"_M1_" in name]
            if not names and fighter=="CEL" and lang=="JP":
                names = [name for name in found if "CEL" in name]
            if not names:
                raise ValueError((fighter, number, found))
            return decode(cpk,dll,record,sounds_by_path[names[0]],22050)

        # 030 Attack_Hit, 110/111 Super_Attack_1, 138 Hit_by_Ulimate_attack.
        # También se conserva la continuación de la técnica cuando hay más sílabas.
        out.append(voice(30))
        special = voice(110) + voice(111) + voice(112)
        out.extend((special,voice(138)))
    if sum(map(len, out)) > 1572864:
        raise ValueError("El banco excede los 1,5 MiB")
    return out


def pack(data, destination, work, lang):
    lib = Path(__file__).resolve().with_name("sound.dll")
    dll = C.CDLL(str(lib))
    try:
        convert(data, destination, dll, lang)
    finally:
        import _ctypes
        _ctypes.FreeLibrary(dll._handle)


def convert(data, destination, dll, lang):
    ptr, u = C.c_void_p, C.c_uint
    for name in ("bl_voice_open", "bl_bgm_open"):
        fun = getattr(dll, name)
        fun.argtypes = [C.c_char_p, u, u]
        fun.restype = ptr
    dll.bl_voice_mix.argtypes = dll.bl_bgm_read.argtypes = [ptr, ptr, u, u]
    dll.bl_voice_close.argtypes = dll.bl_bgm_close.argtypes = [ptr]
    cpk = Cpk(data / "LONG2DATA_EU.CPK")
    out = combat_cues(cpk, dll, lang)
    afs = data / "SOUND/ADX/BGM.AFS"
    music = dll.bl_bgm_open(os.fsencode(afs),1,0)
    if not music:
        raise ValueError(afs)
    with afs.open("rb") as f:
        f.seek(16)
        f.seek(struct.unpack("<I",f.read(4))[0])
        h=f.read(64)
        intro,loop=[struct.unpack_from(">I",h,i)[0] for i in (40,56)]
        if (intro,loop)!=(377800,4599784):
            raise ValueError("Pista PAL inesperada")
    tmp = destination.with_suffix(".part")
    with tmp.open("wb") as w:
        w.write(struct.pack("<4s74I", b"NAU3",48000,intro,loop,*map(len,out)))
        for x in out:
            w.write(x)
        block = (C.c_int16*16384)()
        left = intro+loop
        while left:
            n = min(left,8192)
            if dll.bl_bgm_read(music,block,n,2)!=n:
                raise ValueError("Pista incompleta")
            w.write(C.string_at(block,4*n))
            left -= n
    dll.bl_bgm_close(music)
    tmp.replace(destination)


if __name__=="__main__":
    args = argparse.ArgumentParser()
    args.add_argument("data", type=Path)
    args.add_argument("destination", type=Path)
    args.add_argument("--voices", choices=("US","JP"), default="US")
    options = args.parse_args()
    options.destination.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as work:
        pack(options.data.resolve(),options.destination.resolve(),Path(work),options.voices)
