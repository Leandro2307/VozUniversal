# -*- coding: utf-8 -*-
"""
Acha falas REPETIDAS (a mesma legenda falada 2+ vezes, inteira ou em pedacos) numa lista de falas.
Usado pela reprise (testes\\reprisar.py) e para conferir uma sessao gravada:

  python testes\\repetidas.py <arq.jsonl> [--desde N]      falas que o app falou de verdade
  python testes\\repetidas.py --reprise <arq.jsonl> [--desde N]   falas da reprise com o codigo atual
"""
import difflib
import json
import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from nucleo.util import normalizar   # noqa: E402


def _pal(s):
    s = re.sub(r"^[A-ZÀ-Ý][\wÀ-ÿ]+(?: [A-ZÀ-Ý0-9][\wÀ-ÿ]*)?: ", "", s)      # "Jeremy: ..." -> fala
    return [normalizar(w) for w in s.split() if normalizar(w)]


def repetidas(falas, janela=6.0):
    """falas: [(t, texto)] -> [(t_a, a, t_b, b)]: a (curta) esta quase toda dentro de b, perto no tempo."""
    out = []
    for i, (ta, a) in enumerate(falas):
        pa = _pal(a)
        if not pa:
            continue
        for tb, b in falas[max(0, i - 6):i + 7]:
            if b is a or abs(tb - ta) > janela:
                continue
            pb = _pal(b)
            if len(pb) < len(pa) or (len(pb) == len(pa) and tb > ta):
                continue
            sm = difflib.SequenceMatcher(None, pa, pb, autojunk=False)
            dentro = sum(x.size for x in sm.get_matching_blocks())
            if dentro >= max(1, 0.75 * len(pa)) and (len(pa) >= 2 or len(pa[0]) >= 5):
                out.append((ta, a, tb, b))
                break
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    desde, ate = 0.0, 1e12
    if "--desde" in a:
        i = a.index("--desde")
        desde = float(a[i + 1])
        del a[i:i + 2]
    if "--ate" in a:
        i = a.index("--ate")
        ate = float(a[i + 1])
        del a[i:i + 2]
    if "--reprise" in a:
        a.remove("--reprise")
        from reprisar import reprisar
        falas = [(t, f) for t, f, _ in reprisar(a[0], desde, ate)]
    else:
        falas = []
        for linha in open(a[0], encoding="utf-8"):
            if '"fala"' in linha:
                e = json.loads(linha)
                if e["ev"] == "fala" and e["t"] >= desde:
                    falas.append((e["t"], e["texto"]))
    r = repetidas(falas)
    for ta, x, tb, y in r:
        print(f"t={ta:8.1f} “{x[:60]}”  dentro de  t={tb:8.1f} “{y[:60]}”")
    print(f"{len(r)} repetidas em {len(falas)} falas")
