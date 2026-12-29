# -*- coding: utf-8 -*-
"""Acompanha AO VIVO a velocidade automatica: a legenda no video x a voz. So le o diagnostico.

  python testes/monitor_velocidade.py                 uma linha por fala, da sessao aberta agora
  python testes/monitor_velocidade.py --resumo 8      um resumo a cada 8 falas + os problemas na hora
  python testes/monitor_velocidade.py --arquivo X     repassa uma sessao antiga e termina

atraso = da legenda aparecer ate a voz comecar. sobra = quanto a voz passou do momento em que a legenda
sumiu (negativo: acabou antes, folgado). velocidade = no comeco > a maior > no fim da fala.
"""
import argparse
import glob
import json
import os
import statistics as st
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nucleo.util import normalizar, semelhanca   # noqa: E402

PASTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "diagnostico")


class Monitor:
    def __init__(self, resumo=0):
        self.resumo, self.falas, self.prontas, self.pulou = resumo, {}, [], 0

    def diz(self, x):
        print(x, flush=True)

    def evento(self, e):
        ev, t = e.get("ev"), e.get("t", 0)
        if ev == "fala" and not e.get("fundo"):
            self.falas[e["id"]] = dict(id=e["id"], quem=e.get("quem") or "?", texto=e["texto"], n=normalizar(e["texto"]),
                                       leg=t - e.get("espera_ms", 0) / 1000, chegou=t, voz=None, fim=None, sumiu=None,
                                       vel=[1.0], picote=0)
        elif ev == "leitura":
            n = normalizar(e.get("texto") or "")
            for f in self.falas.values():
                if f["sumiu"] is None and t > f["chegou"]:
                    if not (n and (f["n"] in n or n in f["n"] or semelhanca(n, f["n"]) >= 0.6)):
                        f["sumiu"] = t
                elif (f["sumiu"] is not None and n and t - f["sumiu"] < 1.0
                      and (f["n"] in n or semelhanca(n, f["n"]) >= 0.8)):
                    f["sumiu"] = None            # so tinha piscado
        elif ev == "pulou_meio":
            self.pulou += 1
            self.diz(f"PULOU uma legenda atrasada ({e.get('atraso_s')} s)")
        elif ev == "suspeitas_erro":
            self.diz(f"ERRO ao guardar falas: {e.get('erro')}")
        elif e.get("id") in self.falas:
            f = self.falas[e["id"]]
            if ev == "tocar_inicio":
                f["voz"] = t
            elif ev in ("acelerou", "desacelerou"):
                f["vel"] = [e["fator"]] if e.get("inicio") else f["vel"] + [e["fator"]]
            elif ev == "buraco" and e.get("ms", 0) >= 80:
                f["picote"] += e["ms"]
            elif ev == "tocar_fim" and f["voz"]:
                f["fim"] = t
        for i, f in list(self.falas.items()):
            if f["fim"] and (f["sumiu"] or t - f["fim"] > 4):
                self.fechar(self.falas.pop(i))
            elif t - f["chegou"] > 30:
                self.falas.pop(i)

    def fechar(self, f):
        f["atraso"], f["sobra"] = f["voz"] - f["leg"], (f["fim"] - f["sumiu"]) if f["sumiu"] else None
        self.prontas.append(f)
        v = f["vel"]
        linha = (f"{f['leg']:7.1f}s {f['quem'][:12]:12} atraso {f['atraso']:.1f}s  vel {v[0]:.2f} > {max(v):.2f} > {v[-1]:.2f}  "
                 + (f"sobra {f['sobra']:+.1f}s  " if f["sobra"] is not None else "legenda ainda na tela  ") + f["texto"][:46])
        ruim = [x for x, sim in (("ATRASADA", f["atraso"] > 2.5), ("SOBROU MUITO", (f["sobra"] or 0) > 2.5),
                                 (f"PICOTOU {f['picote']} ms", f["picote"])) if sim]
        if not self.resumo or ruim:
            self.diz((" ".join(ruim) + ": " if ruim else "") + linha)
        if self.resumo and len(self.prontas) % self.resumo == 0:
            self.dar_resumo(self.prontas[-self.resumo:])

    def dar_resumo(self, fs):
        if not fs:
            return
        s = [f["sobra"] for f in fs if f["sobra"] is not None]
        ace = [f for f in fs if max(f["vel"]) > 1.03]
        self.diz(f"RESUMO {len(fs)} falas: atraso mediano {st.median(f['atraso'] for f in fs):.1f}s, pior "
                 f"{max(f['atraso'] for f in fs):.1f}s | sobra mediana {st.median(s) if s else 0:+.1f}s, pior {max(s) if s else 0:+.1f}s | "
                 f"aceleraram {len(ace)} (max {max(max(f['vel']) for f in fs):.2f}x), dessas "
                 f"{sum(f['vel'][-1] <= max(f['vel']) - 0.04 for f in ace)} desaceleraram na propria fala | "
                 f"{sum(f['vel'][0] <= 1.03 for f in fs)} comecaram na velocidade normal | puladas na sessao {self.pulou}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--resumo", type=int, default=0)
    p.add_argument("--arquivo")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    m = Monitor(a.resumo)
    if a.arquivo:
        for linha in open(a.arquivo, encoding="utf-8"):
            m.evento(json.loads(linha))
        return m.dar_resumo(m.prontas)
    atual, arq, resto, visto = None, None, "", 0.0
    while True:
        if time.time() - visto > 2:                  # programa reaberto: passa para a sessao nova
            visto = time.time()
            novo = max(glob.glob(os.path.join(PASTA, "2*.jsonl")), key=os.path.basename, default=None)
            if novo and novo != atual:
                m.diz(f"Acompanhando a sessao {os.path.basename(novo)[:-6]}")
                atual, arq, resto = novo, open(novo, encoding="utf-8"), ""
                m.falas, m.pulou = {}, 0
        linha = arq.readline() if arq else ""
        if not linha:
            time.sleep(0.2)
            continue
        resto += linha
        if resto.endswith("\n"):
            try:
                m.evento(json.loads(resto))
            except ValueError:
                pass
            resto = ""


if __name__ == "__main__":
    main()
