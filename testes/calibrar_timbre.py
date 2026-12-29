# -*- coding: utf-8 -*-
"""
Mede cada voz clonada contra a propria amostra e guarda em banco_vozes\\<voz>\\:
  timbre.json      a correcao de timbre (a voz gerada fica com o som da amostra)
  estilo_vivo.pt   o jeito de falar do pedaco mais vivo da amostra (falas exaltadas e perguntas)
O programa faz isso sozinho na 1a fala de uma voz nova; aqui e para medir todas de uma vez, ou de novo.

  python testes\\calibrar_timbre.py            todas as vozes que ainda nao tem a medida
  python testes\\calibrar_timbre.py --todas    mede de novo todas
  python testes\\calibrar_timbre.py jason lucia
"""
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(AQUI)
sys.path.insert(0, BASE)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from nucleo.util import carregar_config, ler_json            # noqa: E402
from nucleo.vozes import Banco, MotorClonada, TIMBRE_BANDAS  # noqa: E402

if __name__ == "__main__":
    a = sys.argv[1:]
    cfg = carregar_config()
    cfg["timbre_auto"] = cfg["estilo_vivo_auto"] = False     # aqui quem mede e este programa, uma voz de cada vez
    banco = Banco()
    motor = MotorClonada(cfg, banco)
    vozes = [v for v in a if not v.startswith("--")] or list(banco.vozes)
    feitas = 0
    for vid in vozes:
        wavs = banco.amostras(vid)
        if not wavs:
            continue
        tem = ler_json(os.path.join(os.path.dirname(wavs[0]), "timbre.json"), None)
        _, assin = motor._assinatura(vid)
        if (tem and "--todas" not in a and len(a) == 0
                and tuple(tuple(x) for x in tem.get("assin", [])) == assin and tem.get("bandas") == TIMBRE_BANDAS):
            continue
        g = motor.calibrar_timbre(vid)
        if g is None:
            print(f"{vid:14s} não deu para medir", flush=True)
            continue
        feitas += 1
        onde = motor.calcular_estilo_vivo(vid) if vid != "narrador" else None
        print(f"{vid:14s} corpo(0,6-2,4k) {sum(g[8:12]) / 4:+5.1f} dB | presença(2,4-5,8k) {sum(g[12:16]) / 4:+5.1f} dB | "
              f"agudos(5,8-11k) {sum(g[16:]) / 3:+5.1f} dB | estilo vivo: "
              + ("-" if onde is None else f"pedaço aos {onde:.0f} s da amostra"), flush=True)
    print(f"{feitas} voz(es) medida(s).", flush=True)
    os._exit(0)
