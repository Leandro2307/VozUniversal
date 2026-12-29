# -*- coding: utf-8 -*-
"""
Reprisa as leituras de uma sessao gravada (diagnostico\\*.jsonl) no Leitor, sem tela e sem placa:
mostra o que ele mandaria falar com o codigo ATUAL. Serve para medir antes/depois de mexer no leitor.

  python testes\\reprisar.py                       ultima sessao inteira
  python testes\\reprisar.py <arq.jsonl> --desde 82500 [--ate 90000] [--so-resumo]

As leituras so sao gravadas quando o texto muda; entre elas o texto se repete a cada ~0,145 s
(o ritmo do OCR), como no app.
"""
import glob
import json
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(AQUI)
sys.path.insert(0, BASE)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from nucleo.leitor import Leitor          # noqa: E402
from nucleo.tela import Dicionario        # noqa: E402
from nucleo.util import carregar_config   # noqa: E402

PASSO = 0.145


def reprisar(arq, desde=0.0, ate=1e12):
    Dicionario()
    lt = Leitor(dict(carregar_config()))
    leit = []
    for linha in open(arq, encoding="utf-8"):
        if '"leitura"' not in linha:
            continue
        e = json.loads(linha)
        if e["ev"] == "leitura" and desde <= e["t"] <= ate:
            leit.append((e["t"], e.get("texto") or ""))
    falas = []
    for i, (t, texto) in enumerate(leit):
        fim = leit[i + 1][0] if i + 1 < len(leit) else t + 3.0
        agora = t
        while agora < fim:
            for f, nova, visto in lt.tick(texto, agora):
                falas.append((agora, f, nova))
            agora += PASSO
            if agora < fim and fim - agora > 3.0 and not texto:
                agora = fim - 0.01      # muito tempo sem legenda: pula
    return falas


if __name__ == "__main__":
    a = sys.argv[1:]
    op = {}
    for k in ("--desde", "--ate"):
        if k in a:
            i = a.index(k)
            op[k] = float(a[i + 1])
            del a[i:i + 2]
    so_resumo = "--so-resumo" in a
    a = [x for x in a if x != "--so-resumo"]
    arq = a[0] if a else max(glob.glob(os.path.join(BASE, "diagnostico", "2*.jsonl")), key=os.path.getmtime)
    falas = reprisar(arq, op.get("--desde", 0.0), op.get("--ate", 1e12))
    if not so_resumo:
        for t, f, nova in falas:
            print(f"t={t:8.1f} {'*' if nova else '+'} {f}")
    print(f"{len(falas)} falas")
