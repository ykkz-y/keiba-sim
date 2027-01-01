"""セーブを小さくするための詰め方: 馬の能力と競馬場の相性を、1つのバイナリにする"""
import struct

from .courses import VENUES
from .genetics import TRAITS

_N = len(TRAITS)
_ABILITY = struct.Struct(f'<{_N * 2}i')   # bv の形質、pot の形質の順。値は小数3桁を1000倍した整数
_AFF = struct.Struct('<Bh')               # 競馬場の番号(VENUES の順)と、小数1桁の補正を10倍した整数


def pack_ability(bv, pot):
    return _ABILITY.pack(*[round(round(d[k], 3) * 1000) for d in (bv, pot) for k in TRAITS])


def unpack_ability(blob):
    """(bv, pot)"""
    v = [x / 1000 for x in _ABILITY.unpack(blob)]
    return dict(zip(TRAITS, v[:_N])), dict(zip(TRAITS, v[_N:]))


# VENUES と TRAITS の並びはセーブの中身に使う。並べ替えや追加をするときは、版を上げて読み替える
def pack_affinity(aff):
    return b''.join(_AFF.pack(VENUES.index(k), round(v * 10)) for k, v in aff.items()) or None


def unpack_affinity(blob):
    return {VENUES[i]: v / 10 for i, v in _AFF.iter_unpack(blob)} if blob else {}
