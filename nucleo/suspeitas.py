# -*- coding: utf-8 -*-
"""Guarda as falas para conferir depois (diagnostico\\suspeitas\\<sessao>): as ESTRANHAS, as que o usuario
marcou e as ULTIMAS que sairam (a pronuncia errada com duracao normal, "legale", so o ouvido pega).

Escuta os eventos do diagnostico e recebe o som gerado de cada fala. Se algo parece errado (ou se
o usuario apertou F9), guarda o som (.wav), a imagem da legenda (.jpg), tudo o que o OCR leu, o texto
mandado para a voz e o motivo. relatorio.html e para ouvir e ver; relatorio.json, para analisar.

Roda numa thread propria, so com numpy (nada na placa de video), e nunca atrapalha a voz: qualquer
erro aqui e engolido e anotado no diagnostico.
"""
import collections
import html
import json
import os
import queue
import re
import shutil
import threading
import wave

import numpy as np

from .diagnostico import PASTA, diag
from .leitor import NAO_TERMINA
from .util import log, normalizar, semelhanca

MAX_AUTOMATICAS = 120       # por sessao (as marcadas com F9 nao contam)
ULTIMAS = 60                # falas normais guardadas (as mais novas)
SESSOES = 10                # sessoes guardadas
VOGAL_LONGA = 0.28          # segundos com a voz parada no mesmo som (falas normais: ate 0,18; "Nãããão": 0,36)


def duracao_normal(texto, velocidade=1.2):
    """Quanto a fala costuma durar (minimos quadrados em 1.370 falas de dezembro/2026)."""
    letras = len(re.sub(r"[\W_]", "", texto))
    pausas = len(re.findall(r"[,.!?…]+", texto))
    return (0.317 + 0.051 * letras + 0.256 * pausas) * 1.2 / max(0.5, velocidade)


def vogal_mais_longa(w, sr):
    """Maior trecho (s) em que a voz fica PARADA no mesmo som ("carrooos")."""
    q = int(sr * 0.02)
    n = len(w) // q
    if n < 5:
        return 0.0
    b = np.asarray(w[:n * q], np.float32).reshape(n, q)
    rms = np.sqrt((b ** 2).mean(1))
    zcr = (np.abs(np.diff(np.sign(b), axis=1)) > 0).mean(1)
    voz = (rms > max(0.01, 0.15 * float(rms.max()))) & (zcr < 0.2)
    esp = np.abs(np.fft.rfft(b * np.hanning(q), axis=1)) ** 2
    faixa = np.digitize(np.fft.rfftfreq(q, 1 / sr), np.geomspace(150, 5000, 15)) - 1
    perfil = np.stack([esp[:, faixa == k].sum(1) if (faixa == k).any() else np.zeros(n) for k in range(14)], 1)
    perfil = 10 * np.log10(perfil + 1e-7)
    perfil -= perfil.mean(1, keepdims=True)
    maior = ini = 0
    for i in range(n):
        if not voz[i] or np.abs(perfil[i] - perfil[ini:i + 1].mean(0)).mean() > 4.5:
            ini = i + 1 if not voz[i] else i
            continue
        maior = max(maior, i - ini + 1)
    return maior * 0.02


def silencio_no_meio(w, sr):
    """Maior silencio (s) entre o comeco e o fim da voz."""
    q = int(sr * 0.02)
    n = len(w) // q
    if n < 5:
        return 0.0
    som = np.flatnonzero(np.sqrt((np.asarray(w[:n * q], np.float32).reshape(n, q) ** 2).mean(1)) > 0.006)
    return float((np.diff(som).max() - 1) * 0.02) if len(som) > 1 else 0.0


_PAGINA = """<!doctype html><html lang='pt-BR'><meta charset='utf-8'>
<meta name='viewport' content='width=device-width'><title>Conferir falas</title><style>
body{font:16px/1.5 'Segoe UI',sans-serif;background:#0b1230;color:#e8ebf7;max-width:760px;margin:32px auto;padding:0 16px}
h2{margin:40px 0 8px}h3{font-size:15px;color:#a3aed0;margin:0 0 8px}section{border-top:1px solid #2a3560;padding:16px 0}
img{max-width:100%}.t{font-size:19px;margin:8px 0}audio{width:100%}.nota{color:#ffc857}
form{display:flex;gap:8px;margin:8px 0}input{flex:1;min-width:0;font:inherit;color:inherit;background:#141d42;
border:1px solid #2a3560;border-radius:8px;padding:8px 12px}button{font:inherit;font-weight:600;color:#0b1230;
background:#8f9bff;border:0;border-radius:8px;padding:8px 16px;cursor:pointer}a{color:#8f9bff}
.arquivo form,.arquivo #atualizar{display:none}</style>
<body><script>
if(location.protocol==='file:')document.body.className='arquivo';
document.addEventListener('submit',async ev=>{ev.preventDefault();
 const f=ev.target,b=f.querySelector('button'),n=f.closest('section').dataset.n;
 try{const r=await fetch('/api/marcar_erro',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({n,nota:f.querySelector('input').value})});if(!r.ok)throw 0;b.textContent='Guardado';}
 catch(e){b.textContent='Não guardou: o programa está fechado';}});
</script><h1>Conferir falas</h1>
<p>Ouviu algo errado? Escreva como soou e clique em “Saiu errado”. <a id='atualizar' href=''>Atualizar a lista</a></p>
"""


class Suspeitas:
    def __init__(self, cfg, dic=None, pasta=None, thread=True):
        self.cfg = cfg
        self.dic = dic
        self.pasta = pasta                     # None: diagnostico\suspeitas\<sessao>
        self.falas = collections.OrderedDict()   # id -> ficha da fala (as ultimas 12)
        self.leituras = collections.deque(maxlen=60)    # (t, nome, texto)
        self.quadros = collections.deque(maxlen=60)     # (t, arquivo, texto)
        self.descartes = collections.deque(maxlen=60)
        self.itens = []
        self.automaticas = self.conta = 0
        self.t = 0.0
        self.fila = queue.Queue(maxsize=5000)
        if thread:
            self._limpar_antigas()
            threading.Thread(target=self._laco, daemon=True, name="suspeitas").start()

    # ------------------------------------------------------------- entrada (de qualquer thread)
    def evento(self, item):
        self._por(("ev", item))

    def audio(self, fid, w, sr, dito):
        self._por(("audio", (fid, np.array(w, np.float32), sr, dito)))

    def marcar(self):
        """F9: "o que acabou de sair esta errado"."""
        self._por(("marca", None))

    def anotar(self, n, nota):
        """Botao "Saiu errado" da pagina: marca a fala `n`, com o que o usuario ouviu."""
        self._por(("nota", (str(n), str(nota or "").strip()[:200])))

    def _por(self, x):
        if self.cfg.get("guardar_suspeitas", True):
            try:
                self.fila.put_nowait(x)
            except queue.Full:
                pass

    def _laco(self):
        import time
        while True:
            try:
                try:
                    self.tratar(*self.fila.get(timeout=0.5))
                except queue.Empty:
                    self.t = max(self.t, time.time() - diag.t0)
                self.conferir()
            except Exception as e:
                diag.ev("suspeitas_erro", erro=repr(e)[:160])

    # ------------------------------------------------------------- eventos
    def tratar(self, tipo, x):
        if tipo == "audio":
            fid, w, sr, dito = x
            f = self.falas.get(fid)
            if f:
                f["som"].append(w)
                f["sr"], f["dito"] = sr, dito
            return
        if tipo == "marca":
            return self._marcar()
        if tipo == "nota":
            n, nota = x
            i = next((i for i in self.itens if i["n"] == n), None)
            if i:
                i["marcada"], i["nota"] = True, nota or i["nota"]
                i["motivos"] = list(dict.fromkeys(["VOCÊ MARCOU"] + i["motivos"]))
                self._gravar()
            return
        ev, t = x.get("ev"), x.get("t", self.t)
        self.t = max(self.t, t)
        if ev == "leitura":
            self._nao_falada(t)
            self.leituras.append((t, x.get("nome") or "", x.get("texto") or ""))
        elif ev == "quadro":
            self.quadros.append((t, x["arquivo"], x.get("texto", "")))
        elif ev == "fala":
            self.falas[x["id"]] = {"id": x["id"], "t": t, "texto": x["texto"], "quem": x.get("quem", ""),
                                   "voz": x.get("voz", ""), "som": [], "sr": 24000, "dito": "", "motivos": [],
                                   "fim": None, "visto": False, "cortada": False, "rapido": 1.0}
            while len(self.falas) > 12:
                self.falas.popitem(last=False)
        elif ev == "descartei" and x.get("texto"):
            self.descartes.append((t, x.get("motivo", ""), x["texto"]))
        elif ev == "sujeira_no_comeco" and x.get("lido") and not x.get("virou"):
            self.descartes.append((t, "apagada pela limpeza", x["lido"]))
            self._guardar(None, [f"a limpeza apagou a fala inteira: “{x['lido']}”"], t, x.get("quem", ""), x["lido"])
        elif ev == "corte":
            f = next((f for f in reversed(self.falas.values()) if not f["fim"] and not f["cortada"]), None)
            if f:
                f["motivos"].append("a voz disparou e o fim foi cortado")
        elif ev == "voz_parou_cedo":
            f = next((f for f in reversed(self.falas.values()) if not f["fim"] and not f["cortada"]), None)
            if f:
                f["motivos"].append(f"a voz parou no meio e o resto foi gerado depois: “{x.get('falta', '')}”")
        elif x.get("id") in self.falas:
            f = self.falas[x["id"]]
            if ev == "gerar_fim":
                f["audio_s"], f["motor"] = x.get("audio_s") or 0, x.get("motor")
            elif ev == "tocar_inicio":
                f["tocou"], f["atraso_ms"] = t, x.get("atraso_ms")
            elif ev == "tocar_fim":
                f["fim"] = t
            elif ev == "acelerou":
                f["rapido"] = max(f["rapido"], x.get("fator", 1.0))
            elif ev == "buraco" and x.get("ms", 0) >= 80:
                f["motivos"].append(f"picotou: {x['ms']} ms de silêncio no meio")
            elif ev == "pulou":
                f["cortada"] = True
                f["motivos"].append(f"fala interrompida faltando {x.get('resto_s')} s")
            elif ev in ("pulou_meio", "descartada"):
                f["cortada"] = True

    def conferir(self):
        """Falas que acabaram ha 1,5 s (da tempo de o OCR ler o resto da legenda)."""
        for f in list(self.falas.values()):
            if f["fim"] is not None and not f["visto"] and self.t - f["fim"] >= 1.5:
                f["visto"] = True
                self._guardar(f, self.motivos(f), f["t"], f["quem"], f["texto"])

    # ------------------------------------------------------------- o que e estranho
    def motivos(self, f):
        m, texto = list(f["motivos"]), f["texto"]
        dur = f.get("audio_s") or 0
        if dur and not f["cortada"] and f.get("motor") == "clonada" and len(normalizar(texto)) >= 4:
            normal = duracao_normal(f["dito"] or texto, float(self.cfg.get("velocidade", 1.2)))
            if dur > 1.55 * normal and dur - normal >= 0.6:
                m.append(f"comprida demais: {dur:.1f} s (o normal seria {normal:.1f} s)")
            elif dur < 0.55 * normal and normal - dur >= 0.5:
                m.append(f"curta demais: {dur:.1f} s (o normal seria {normal:.1f} s), foi interrompida ou comeu palavras")
        if f["som"]:
            w = np.concatenate(f["som"])
            v = vogal_mais_longa(w, f["sr"])
            if v >= VOGAL_LONGA:
                m.append(f"som esticado por {v:.2f} s")
            s = silencio_no_meio(w, f["sr"])
            if s >= 0.6:
                m.append(f"silêncio de {s:.2f} s no meio")
        n = normalizar(texto)
        palavras = texto.split()
        if palavras and texto.rstrip("\"')")[-1:] not in ".!?…-" and normalizar(palavras[-1]) in NAO_TERMINA:
            m.append(f"a frase parece cortada (termina em “{palavras[-1]}”)")
        # o OCR leu a legenda mais completa DEPOIS, e o resto nunca foi falado
        ditas = " ".join(normalizar(g["texto"]) for g in self.falas.values() if g["t"] >= f["t"] - 0.1)
        for t, _nome, lido in self.leituras:
            r = normalizar(lido)
            if f["t"] - 0.1 <= t <= f["t"] + 2.0 and len(n) >= 6 and r.startswith(n) and len(r) - len(n) >= 4 \
                    and r[len(n):] not in ditas:
                m.append(f"faltou o resto da legenda: “{lido}”")
                break
        if self.dic is not None and getattr(self.dic, "ok", False):
            ruins = [p for p in re.findall(r"[^\W\d_]{3,}", texto)
                     if not p[0].isupper() and not self.dic.conhece(p)]
            if ruins:
                m.append("palavra que não existe (erro de leitura?): " + ", ".join(dict.fromkeys(ruins)))
        return m

    def _nao_falada(self, agora):
        """Legenda COM nome que ficou parada na tela e nao foi falada nem descartada como repetida."""
        if not self.leituras:
            return
        t, nome, texto = self.leituras[-1]
        n = normalizar(texto)
        if not nome or len(n) < 4 or agora - t < 1.2 or texto.rstrip("\"')")[-1:] not in ".!?…":
            return
        for g in self.falas.values():
            d = normalizar(g["texto"])
            if n in d or d in n or semelhanca(n, d) >= 0.6:
                return
        if any("dita" in mot or "repetida" in mot or "apagada" in mot for td, mot, _ in self.descartes if td >= t - 3):
            return
        self._guardar(None, ["legenda com nome que não foi falada"], t, nome, texto)

    def _marcar(self):
        """As falas dos ultimos 12 s (no maximo 3); sem nenhuma, a legenda da tela."""
        rec = [f for f in self.falas.values() if self.t - (f["fim"] or f.get("tocou") or f["t"]) <= 12][-3:]
        for f in rec:
            f["visto"] = True
            self._guardar(f, ["VOCÊ MARCOU (F9)"] + self.motivos(f), f["t"], f["quem"], f["texto"], marcada=True)
        if not rec:
            t, nome, texto = self.leituras[-1] if self.leituras else (self.t, "", "")
            self._guardar(None, ["VOCÊ MARCOU (F9): nenhuma fala saiu nessa hora"], t, nome, texto, marcada=True)
        log(f"⚑ Marcado para conferir depois: {len(rec)} fala(s).", tipo="ok")

    # ------------------------------------------------------------- guardar
    def _sessao(self):
        return os.path.basename(diag.arquivo or "sessao").replace(".jsonl", "")

    def _guardar(self, f, motivos, t, quem, texto, marcada=False):
        ja = next((i for i in self.itens if f and i["id"] == f["id"]), None)
        if ja:                                     # ja estava guardada: so junta o motivo novo
            ja["motivos"] = list(dict.fromkeys(motivos + ja["motivos"]))
            ja["marcada"] = ja["marcada"] or marcada
            return self._gravar()
        if not marcada and motivos:
            if self.automaticas >= MAX_AUTOMATICAS or any(
                    i["texto"] == texto and i["motivos"] == motivos for i in self.itens[-30:]):
                if not f:
                    return
                motivos = []                   # repetida: entra so como fala normal
            else:
                self.automaticas += 1
        pasta = self.pasta or os.path.join(PASTA, "suspeitas", self._sessao())
        os.makedirs(pasta, exist_ok=True)
        self.conta += 1
        base = f"{self.conta:03d}"
        item = {"n": base, "id": f["id"] if f else None, "t": round(t, 2), "marcada": marcada, "nota": "", "motivos": motivos,
                "quem": quem, "texto": texto, "mandado_para_a_voz": f["dito"] if f else "", "voz": f["voz"] if f else "",
                "duracao_s": f.get("audio_s") if f else None, "atraso_ms": f.get("atraso_ms") if f else None,
                "tocou_ate_x": f["rapido"] if f else None,
                "ocr": [{"t": round(a, 2), "nome": b, "texto": c} for a, b, c in self.leituras if t - 2 <= a <= t + 3 and c],
                "descartes": [{"t": round(a, 2), "motivo": b, "texto": c} for a, b, c in self.descartes
                              if t - 2 <= a <= t + 3],
                "audio": None, "imagem": None}
        if f and f["som"]:
            item["audio"] = base + ".wav"
            with wave.open(os.path.join(pasta, item["audio"]), "wb") as a:
                a.setnchannels(1)
                a.setsampwidth(2)
                a.setframerate(int(f["sr"]))
                a.writeframes((np.clip(np.concatenate(f["som"]), -1, 1) * 32767).astype("<i2").tobytes())
        n = normalizar(texto)[:60]
        perto = [(semelhanca(n, normalizar(tx)[:60]), arq) for a, arq, tx in self.quadros if t - 4 <= a <= t + 3]
        if perto:
            try:
                shutil.copyfile(os.path.join(PASTA, "quadros", self._sessao(), max(perto)[1]),
                                os.path.join(pasta, base + ".jpg"))
                item["imagem"] = base + ".jpg"
            except OSError:
                pass
        self.itens.append(item)
        if motivos:
            diag.ev("suspeita", n=base, motivos=motivos, texto=texto[:60])
        normais = [i for i in self.itens if not i["marcada"] and not i["motivos"]]
        for velha in normais[:-ULTIMAS]:
            self.itens.remove(velha)
            for arq in (velha["audio"], velha["imagem"]):
                if arq:
                    try:
                        os.remove(os.path.join(pasta, arq))
                    except OSError:
                        pass
        self._gravar()

    def _gravar(self):
        pasta = self.pasta or os.path.join(PASTA, "suspeitas", self._sessao())
        with open(os.path.join(pasta, "relatorio.json"), "w", encoding="utf-8") as a:
            json.dump(self.itens, a, ensure_ascii=False, indent=1)
        e = html.escape

        def bloco(i):
            lidos = list(dict.fromkeys((f"{o['nome']}: " if o["nome"] else "") + o["texto"] for o in i["ocr"]))
            return (
                f"<section data-n='{i['n']}'><h3>{i['n']} · {e(i['quem'] or 'sem nome')}</h3>"
                + (f"<img loading='lazy' src='{i['imagem']}' alt='legenda'>" if i["imagem"] else "")
                + f"<p class='t'>{e(i['texto'])}</p>"
                + (f"<audio controls preload='none' src='{i['audio']}'></audio>" if i["audio"] else "<p>(sem áudio)</p>")
                + (f"<p class='nota'>Você ouviu: {e(i['nota'])}</p>" if i["nota"] else "")
                + ("<ul>" + "".join(f"<li>{e(x)}</li>" for x in i["motivos"]) + "</ul>" if i["motivos"] else "")
                + "<form><input placeholder='Como soou? (ex.: legale)' maxlength='200' aria-label='Como soou'>"
                  "<button>Saiu errado</button></form>"
                + "<details><summary>O que o OCR leu</summary>" + "<br>".join(map(e, lidos))
                + (f"<p>Mandado para a voz: {e(i['mandado_para_a_voz'])}</p>" if i["mandado_para_a_voz"] else "")
                + "</details></section>")

        novas = self.itens[::-1]
        grupos = (("Você marcou", [i for i in novas if i["marcada"]]),
                  ("O programa achou estranhas", [i for i in novas if i["motivos"] and not i["marcada"]]),
                  ("Últimas falas", [i for i in novas if not i["motivos"] and not i["marcada"]]))
        with open(os.path.join(pasta, "relatorio.html"), "w", encoding="utf-8") as a:
            a.write(_PAGINA + "".join(f"<h2>{tit} ({len(g)})</h2>" + "".join(map(bloco, g)) for tit, g in grupos if g))

    @staticmethod
    def _limpar_antigas():
        try:
            raiz = os.path.join(PASTA, "suspeitas")
            for p in sorted(os.listdir(raiz))[:-SESSOES]:
                shutil.rmtree(os.path.join(raiz, p), ignore_errors=True)
        except OSError:
            pass


def arquivo_da_pagina(suspeitas, nome):
    """Arquivo da sessao de agora pedido pela pagina (so o relatorio, os sons e as imagens dela)."""
    if not suspeitas or not re.fullmatch(r"relatorio\.html|\d{3,}\.(?:wav|jpg)", nome):
        return None
    arq = os.path.join(suspeitas.pasta or os.path.join(PASTA, "suspeitas", suspeitas._sessao()), nome)
    return arq if os.path.isfile(arq) else None


def ultimo_relatorio():
    raiz = os.path.join(PASTA, "suspeitas")
    try:
        achados = [os.path.join(raiz, p, "relatorio.html") for p in sorted(os.listdir(raiz))]
    except OSError:
        return None
    return next((a for a in reversed(achados) if os.path.exists(a)), None)
