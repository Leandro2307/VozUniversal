# -*- coding: utf-8 -*-
"""O laco principal: acha o jogo, le a caixa de dialogo, descobre quem fala e manda falar."""
import collections
import difflib
import io
import os
import re
import threading
import time

import mss
import numpy as np
from PIL import Image

from .diagnostico import diag
from .identidade import Elenco, ROTULOS, Visao
from .leitor import Leitor, dividir_frases
from .limpeza import (aviso_do_jogo, rotulo_sem_dois_pontos, texto_da_sala, rotulo_estragado, capitulo_do_video, letras_apagadas, sem_letreiro, DitaHaPouco, Objetivos, SemNomeRepetida, aviso_do_ps5, botao_do_jogo, consertar_nome_estragado,
                      consertar_palavras_do_nome,
                      nome_sem_fala, objetivo_com_dono, objetivo_no_fim, pedaco_de_objetivo, placar, prefixo_estragado,
                      sujeira_no_comeco, tirar_dica, tirar_idioma, tirar_rotulos)
from .perfil import Perfil
from .tela import (tem_buraco, completar_legenda, nome_minusculo, sem_pedacos, resgatar_legenda, separar_cinza, Descobridor, DetectorVideo, Dicionario, eh_relogio,Janela, achar_legenda, capturar, em_ordem, limpar, ocr_linhas, regiao_em_tela, so_branco,
                   separar_nome, separar_falantes, eh_figurante, tirar_idioma, nome_estavel, suavizar, isolar_contorno,
                   _PAPEIS, _papel_canonico)
from .util import FIM, gravar_json, CONFIG, historico_log, log, normalizar, ouvir_log, semelhanca, pedacos_voz
from .vozes import Banco, Narrador



NAVEGADORES = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "opera_gx.exe", "brave.exe", "vivaldi.exe"}


def _ret_visivel(h):
    """Retangulo VISIVEL da janela. GetWindowRect inclui uma borda invisivel de ~8 px: maximizada,
    a janela "ia" ate 1040 px, mas a barra de tarefas comeca em 1032 (a area da legenda caia nela)."""
    import ctypes
    from ctypes import wintypes
    try:
        r = wintypes.RECT()
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(h), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0:
            return r.left, r.top, r.right, r.bottom          # DWMWA_EXTENDED_FRAME_BOUNDS
    except Exception:
        pass
    import win32gui
    return win32gui.GetWindowRect(h)

def tirando_print(exe, titulo):
    """A Ferramenta de Captura do Windows por cima da tela. Contava como video novo: calava a voz e ficava
    2,5 s sem ler, na ida e na volta ("Policial Wilson: Anda!" se perdeu assim, 27/12)."""
    t = (titulo or "").lower()
    return (exe in ("snippingtool.exe", "screenclippinghost.exe", "screensketch.exe")
            or t.startswith(("sobreposição da ferramenta de captura", "snipping tool overlay")))


class Nucleo:
    def __init__(self, cfg):
        self.cfg = cfg
        self.ouvintes = []                 # funcoes do painel que recebem os eventos
        self.banco = Banco()
        try:
            from .util import medidor_placa
            medidor_placa()                    # comeca a medir o uso da placa de video ja na abertura
        except Exception:
            pass
        # "sala" so vale com a pagina da Sala 3D ligada: fechado no meio, abre na fonte de antes
        if cfg.get("fonte") == "sala":
            cfg["fonte"] = cfg.get("fonte_antes_sala") or "auto"
        self.narr = Narrador(cfg, self.banco, aviso=self.emitir)
        self.suspeitas = None              # ligado pelo app.py (nucleo/suspeitas.py)
        from .abafar import Abafador
        from .sala import Sala
        self.exe_frente = ""               # programa da janela da frente (modo tela/video)
        self.jan = Janela(cfg)            # antes do abafador: a linha dele ja usa self.jan
        self._sem_nome = SemNomeRepetida(float(cfg.get("sem_nome_repete_s", 180)))
        self._dita = DitaHaPouco()
        self._objetivos = Objetivos(arquivo=os.path.join(os.path.dirname(CONFIG), "objetivos.json"))
        self._obj_pendente = None          # (objetivo tirado da fala, quando): o narrador diz depois dela
        self.sala = Sala(self)             # o PS5 direto da Sala 3D (video e som pela rede)
        self.jan.sala = self.sala
        self.abafador = Abafador(cfg, self.narr, self._exe_do_som)
        self.pid_frente = 0                # processo da janela da frente (de onde vem o som)
        # ouve a voz ORIGINAL do jogo para saber se quem fala e homem, mulher ou crianca
        self.escuta = None
        self._voz_pag = {}                 # legenda -> voz decidida (os pedacos da mesma legenda nao trocam)
        self._oposto = {}                  # legenda da 2a pessoa ("- A. - B.") -> legenda da 1a
        if cfg.get("escuta", True):
            try:
                from .escuta import Escuta
                self.escuta = Escuta(cfg, self._pid_do_som, lambda: self.narr.falando)
                self.narr.resolver_voz = self._resolver_voz
                self.narr.candidatas_voz = self._candidatas_voz
            except Exception as e:
                log("Escuta da voz original indisponível:", repr(e), tipo="aviso")
        self.dic = Dicionario()
        from .placas import Placas
        self.placas = Placas(cfg, self.dic)     # placas da rua em ingles (27/12)
        self.visao = Visao() if cfg.get("visao", True) else None
        self.perfil = None
        self.elenco = None
        self.leitor = Leitor(cfg)
        self.descobridor = Descobridor()
        self.pausado = False
        self.status = "aguardando"
        self.area = None
        self.ultimo_falando = None
        self.ult_nomes = collections.deque(maxlen=8)
        self.ult_nomes_t = collections.deque(maxlen=8)    # quando cada nome foi lido
        self.ult_nomes_txt = collections.deque(maxlen=8)  # o texto lido junto com cada nome
        self.nome_pagina = ""
        self.ficha_pagina = None
        self.sem_texto = 0
        self.lido = ""
        self.legenda_frac = None
        self.video = DetectorVideo()
        self.ult_video = 0.0
        self.ult_quadro = ""
        self.stats = {"ticks": 0, "ocr_ms": 0.0, "desde": time.time()}
        self.pedidos = []                  # acoes vindas do painel, executadas no laco
        self.trava = threading.Lock()
        self.palavras_vistas = {}          # palavra com maiuscula vista no meio das falas -> quando
        ouvir_log(lambda item: self.emitir("log", item))
        if cfg.get("motor") == "clonada":
            # so depois de tudo pronto (antes dava erro e nao carregava). A visao carrega JUNTO, em
            # paralelo: antes a clonada esperava a rapida aquecer e a visao terminar (39 s parada
            # ao ligar o PC). Medido 16/11: juntas 16-20 s contra 19-26 s em serie, mesmo pico de
            # RAM (4,9 GB) - a carga direta na placa acabou com os +3 GB de antes.
            self.narr.ligar_clonada()
            if self.visao:
                self.visao.preparar()

    # ------------------------------------------------------------- eventos para o painel
    def emitir(self, tipo, dados=None):
        if tipo == "falando":
            self.ultimo_falando = dict(dados, quando=time.time())
        sala = getattr(self, "sala", None)
        if tipo == "motor":
            dados = self.estado_motor()
        if sala and sala.enviar:
            if tipo == "falando":
                sala.fala(dados)
            elif tipo in ("motor", "status"):
                sala.avisar_estado()
        for fn in list(self.ouvintes):
            try:
                fn({"tipo": tipo, "dados": dados})
            except Exception:
                pass

    def estado_motor(self):
        return {"escolhido": self.cfg.get("motor"), "clonada": self.narr.estado_clonada,
                "usando": ("local" if self.narr.motor_atual() is self.narr.rapida and self.cfg.get("motor") == "local"
                           else self.narr.motor_atual().nome),
                "visao": ("pronta" if self.visao and self.visao.pronta else
                          "erro" if self.visao and self.visao.erro else
                          "carregando" if self.visao and self.visao.carregando else
                          "espera" if self.visao and self.cfg.get("visao", True) else "desligada"),
                "escuta": self._estado_escuta()}

    def _estado_escuta(self):
        e = self.escuta
        if not e or not self.cfg.get("escuta", True):
            return "desligada"
        if e.ouvido.erro or (not e.grav.modo and e.grav.erro):
            return "erro"
        if e.ativa:
            return "pronta"
        return "carregando"

    def personagens(self):
        if not self.perfil:
            return []
        out = []
        for nome, f in self.perfil.personagens.items():
            v = self.banco.vozes.get(f.get("voz"), {})
            out.append({"nome": nome, "categoria": f.get("categoria"), "rotulo": ROTULOS.get(f.get("categoria"), "?"),
                        "voz": f.get("voz"), "voz_nome": v.get("nome", f.get("voz")), "tom": f.get("tom", 1.0),
                        "vel": f.get("vel", 1.0), "confianca": f.get("confianca", 0), "fixo": f.get("fixo", False),
                        "pistas": f.get("pistas", []), "falas": f.get("falas", 0),
                        "ultima_vez": f.get("ultima_vez", 0)})
        out.sort(key=lambda p: -p["ultima_vez"])
        return out

    def estado(self):
        cfg = self.cfg
        return {
            "status": self.status,
            "pausado": self.pausado,
            "jogo": {"exe": self.jan.exe, "titulo": self.jan.titulo, "area": self.area} if self.jan.raiz else None,
            "regiao": self.perfil.regiao if self.perfil else None,
            "zona_nome": self.perfil.dados.get("zona_nome") if self.perfil else None,
            "modo_legenda": self._modo_legenda() if self.perfil else False,
            "video": self.video.rect,
            "legenda_lida": self.legenda_frac if self._modo_legenda() else None,
            "motor": self.estado_motor(),
            "config": {k: cfg.get(k) for k in ("volume", "velocidade", "motor", "sotaque_espanhol", "pc_livre", "visao", "escuta", "auto_regiao",
                                                "jogo_fixo", "interromper_ao_avancar", "acelerar_se_atrasado",
                                                "fonte", "fonte_hwnd", "fonte_monitor", "voz_unica",
                                                "abafar_jogo", "abafar_nivel")},
            "banco": self.banco.resumo(),
            "personagens": self.personagens(),
            "falando": self.ultimo_falando,
            "lido": self.lido,
            "log": historico_log()[-80:],
        }

    def avisar_estado(self):
        self.emitir("estado", self.estado())

    # ------------------------------------------------------------- acoes do painel
    def pedir(self, fn):
        with self.trava:
            self.pedidos.append(fn)

    def marcar_erro(self):
        """F9: guarda as ultimas falas (som, legenda e o que o OCR leu) para conferir depois."""
        if self.suspeitas:
            self.suspeitas.marcar()

    def salvar_config(self):
        gravar_json(CONFIG, self.cfg)

    def mudar_config(self, chave, valor):
        self.cfg[chave] = valor
        if chave == "voz_unica":
            self.cfg.pop("so_lucia", None)          # opcao antiga (so a Lucia)
            if valor and self.cfg.get("motor") != "clonada":
                # a voz clonada (Lucia, Jason) so existe na clonada (na rapida/local seria outra voz)
                self.cfg["motor"] = "clonada"
                chave, valor = "motor", "clonada"
                log("🎙 Voz única ligada: mudando para a voz Clonada.")
        self.salvar_config()
        if chave == "motor" and valor == "clonada":
            self.narr.ligar_clonada()
        elif chave == "motor":
            self.narr.rapida.precarregar()          # rapida/local: aquece as vozes do PC agora
        if chave == "escuta" and valor and not self.escuta:
            try:
                from .escuta import Escuta
                self.escuta = Escuta(self.cfg, self._pid_do_som, lambda: self.narr.falando)
                self.narr.resolver_voz = self._resolver_voz
                self.narr.candidatas_voz = self._candidatas_voz
            except Exception as e:
                log("Escuta da voz original indisponível:", repr(e), tipo="aviso")
        if chave == "visao" and valor and not self.visao:
            self.visao = Visao()
        if chave == "jogo_fixo":
            self.jan.raiz = None
        self.emitir("motor")

    def mudar_fonte(self, tipo, hwnd=0, monitor=0):
        """De onde ler: 'auto' (jogo), 'tela' (monitor inteiro) ou 'janela' (ex.: YouTube)."""
        from .tela import listar_janelas
        self.cfg["fonte"] = tipo if tipo in ("auto", "tela", "janela") else "auto"
        if tipo == "janela":
            j = next((x for x in listar_janelas() if x["hwnd"] == int(hwnd)), None)
            self.cfg["fonte_hwnd"] = int(hwnd)
            self.cfg["fonte_exe"] = (j or {}).get("exe", "")
        if tipo == "tela":
            self.cfg["fonte_monitor"] = int(monitor)
        self.salvar_config()
        self.jan.raiz, self.jan.exe, self.jan.titulo = None, "", ""
        log({"auto": "Lendo: o jogo que estiver aberto (automático).",
             "tela": f"Lendo: a tela inteira do monitor {int(monitor) + 1}.",
             "janela": "Lendo: a janela " + (f"“{j['titulo']}”" if tipo == 'janela' and j else 'escolhida') + "."}
            [self.cfg["fonte"]], tipo="ok")

    # ------------------------------------------------------------- Sala 3D (PS5 direto)
    def na_sala(self):
        return self.cfg.get("fonte") == "sala"

    def entrar_sala(self):
        """A pagina da Sala 3D ligou: le o video do PS5 que chega por ela (nucleo/sala.py)."""
        if not self.na_sala():
            self.cfg["fonte_antes_sala"] = self.cfg.get("fonte") or "auto"
        self.cfg["fonte"] = "sala"
        self.frente_bloqueada = False
        self.exe_frente, self.pid_frente = "", 0
        self.salvar_config()
        self.sala.avisar_estado()

    def sair_sala(self):
        if not self.na_sala():
            return
        self.cfg["fonte"] = self.cfg.get("fonte_antes_sala") or "auto"
        self.salvar_config()

    def testar_voz(self, vid, texto=None, tom=1.0, vel=1.0, quem=""):
        d = self.banco.vozes.get(vid, {})
        texto = texto or {
            "menino": "Ei! Você viu isso? Vamos lá, aposto que eu chego primeiro!",
            "menina": "Oi! Que bom que você veio. Eu estava te esperando faz um tempão!",
            "homem": "Bem-vindo, viajante. A estrada até a cidade é perigosa a esta hora.",
            "mulher": "Fique atento. Nem tudo nesta floresta é o que parece.",
            "idoso": "Ah, meu jovem... Nos meus tempos, as coisas eram bem diferentes.",
            "idosa": "Ai, ai... Venha cá, minha criança, deixe a vovó te contar uma história.",
            "narrador": "Você encontrou um item raro! Ele foi guardado na sua bolsa.",
        }.get(d.get("categoria"), "Olá! Esta é a minha voz.")
        self.narr.falar(texto, vid, tom, vel, quem=quem or f"Teste · {d.get('nome', vid)}",
                        categoria=d.get("categoria", ""), forcar=True)

    def quadro_jpeg(self):
        """Foto da tela do jogo agora (para marcar a caixa de dialogo no painel)."""
        area = self.jan.area() if self.jan.raiz else None
        if not area:
            return None
        x, y, w, h = area
        if self.na_sala():
            img = self.sala.imagem()
            if img is None:
                return None
        else:
            with (getattr(mss, "MSS", None) or mss.mss)() as sct:
                img = capturar(sct, {"left": x, "top": y, "width": w, "height": h})
        if img.width > 1280:
            img = img.resize((1280, int(img.height * 1280 / img.width)))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=82)
        return buf.getvalue()

    # ------------------------------------------------------------- laco
    def _trocou_jogo(self):
        self.video.zerar()
        diag.ev("fonte", jogo=self.jan.exe, titulo=self.jan.titulo,
                regiao=(Perfil(self.jan.exe).regiao if self.jan.raiz else None))
        if self.jan.raiz:
            self.perfil = Perfil(self.jan.exe, self.jan.titulo)
            self.perfil.salvar()
            self.elenco = Elenco(self.perfil, self.banco)
            n = len(self.perfil.personagens)
            log(f"🎮 Jogo: {self.jan.titulo} ({self.jan.exe})"
                + (f" — {n} personagens já conhecidos" if n else " — jogo novo"), tipo="ok")
            if not self.perfil.regiao:
                log("Procurando a caixa de diálogo sozinho... (ou marque no painel)")
        else:
            log("Jogo fechado. Esperando outro...")
        self.leitor = Leitor(self.cfg)
        self.descobridor.zerar()
        self.ult_nomes.clear()
        self.ult_nomes_t.clear()
        self.ult_nomes_txt.clear()
        self.nome_pagina = ""
        self.avisar_estado()

    def _quem_responde(self, dono, agora):
        """De quem e a linha cinza sem nome embaixo da fala do `dono`: da outra pessoa da conversa, se falou nos
        ultimos 8 s ("Garçonete: Ei." / "Lucia: Não vou a lugar nenhum" / "Mas moça..."); senao, ninguem
        conhecido (radio da policia). (27/12)"""
        d = self._nome_canonico(dono) if dono else ""
        ant = getattr(self, "_cinza_quem", None)           # (dono, quem, instante): a mesma conversa continua
        if ant and ant[0] == d and agora - ant[2] <= 8:
            quem = ant[1]
        else:
            quem = next((n for n, t, _ in reversed(getattr(self, "_nomes_hist", ()))
                         if n and n != d and agora - t <= 8), "Pessoa desconhecida")
        self._cinza_quem = (d, quem, agora)
        return quem

    def _mesmo_dono(self, nome, texto, agora):
        """A mesma frase acabou de ser lida com um nome conhecido: um nome estragado nao toma o lugar dele ("Cal: Donnie,
        você tá aí?" e, 0,2 s depois, "BORN Tc", do cenario, que virava "Bronte"). (27/12)"""
        conhecidos = {normalizar(n) for n in (self.perfil.personagens if self.perfil else {})}
        ant, tx = getattr(self, "_dono_lido", None), normalizar(texto)
        if normalizar(nome) in conhecidos:
            self._dono_lido = (nome, tx, agora)
            return nome
        if ant and agora - ant[2] <= 1.5 and len(tx) >= 6 and semelhanca(tx, ant[1]) >= 0.85:
            diag.ev("nome_corrigido", lido=nome, virou=ant[0], regra="mesma frase")
            return ant[0]
        return nome

    def _nome_e_sobrenome(self, b, conhecidos):
        """A legenda ora poe "Stefanie Gates", ora so "Stefanie": eram duas fichas, e a voz trocava no meio da
        conversa (27/12). Fica a do primeiro nome; se so a completa existe, ela. Cargo nao e nome de gente:
        "Policial Daniels" nao e o "Policial"."""
        from .identidade import _NEUTRAS, nome_valido, nomes_proprios
        ps = b.split()
        p0 = normalizar(ps[0]) if ps else ""
        if (not 1 <= len(ps) <= 3 or len(p0) < 4 or ps[0].lower() in _PAPEIS or p0 in _NEUTRAS
                or not (p0 in nomes_proprios() or nome_valido(p0)) or not all(x[:1].isupper() for x in ps)):
            return ""
        if len(ps) >= 2:
            return conhecidos.get(p0, "")
        if p0 in conhecidos:
            return ""
        completos = [v for v in conhecidos.values() if 2 <= len(v.split()) <= 3 and normalizar(v.split()[0]) == p0
                     and all(x[:1].isupper() and x.isalpha() for x in v.split())]
        return completos[0] if len(completos) == 1 else ""

    def _nome_canonico(self, bruto):
        """Nome lido (com erro de OCR) -> nome de personagem ja conhecido, se for parecido."""
        b = re.sub(r"[^\wÀ-ÿ' .\-]", "", bruto or "").strip(" .-")
        if len(normalizar(b)) < 2:
            return ""
        if b.isupper() and len(b) > 3:
            b = b.title()
        from .tela import _FREQ, _VERBOS_OBJETIVO
        b = consertar_palavras_do_nome(b, _FREQ)
        b = self._consertar_estragado(b)
        ps = re.split(r"[\s.]+", b)
        if len(ps) >= 2 and ps[0].lower() in _VERBOS_OBJETIVO:
            return ""                      # "Fale.com o": objetivo da missao lido como nome (23/11)
        # "Pessoa desconhecida 1" e "... 2" sao pessoas DIFERENTES: o numero nunca some nem se
        # aproxima de outro; so a parte de texto e consertada ("V)essoa"/"Qessoa" -> "Pessoa")
        m_pd = re.fullmatch(r"\W*\w{0,2}\W*essoa\s+desconhecid[ao](?:\s+(\d{1,2}))?", b, re.I)
        if m_pd:
            return "Pessoa desconhecida" + (f" {m_pd.group(1)}" if m_pd.group(1) else "")
        m_num = re.match(r"^(.*\D)\s+(\d{1,2})$", b)
        if m_num:
            return f"{m_num.group(1).strip()} {m_num.group(2)}"
        conhecidos = {normalizar(n): n for n in (self.perfil.personagens if self.perfil else {})}
        n = normalizar(b)
        junto = self._nome_e_sobrenome(b, conhecidos)
        if junto:
            return junto
        # so o fim do nome de quem falou ha pouco ("Final" = "Capítulo Final", 24/11: ficha e voz novas)
        if " " not in b and len(n) >= 5 and b[:1].isupper():
            from .identidade import nome_valido
            donos = [v for k, v in conhecidos.items() if " " in v and normalizar(v.split()[-1]) == n
                     and time.time() - getattr(self, "_falou_t", {}).get(k, 0) <= 120]
            if len(donos) == 1 and not nome_valido(n):
                return donos[0]
        if len(b.split()) >= 4:                # "Contato Na Doze do Diabo" = "Contato da Doze do Diabo"
            longos = [v for k, v in conhecidos.items() if len(v.split()) >= 4 and n != k
                      and difflib.SequenceMatcher(None, n, k).ratio() >= 0.85]
            if n not in conhecidos and len(longos) == 1:
                return longos[0]
        if n not in conhecidos and n in getattr(self, "palavras_vistas", {}) and b[:1].isupper():
            return b                       # escrito igual no meio de uma fala: e nome de verdade
        from .identidade import nome_valido, nomes_proprios
        from .tela import _FREQ
        lista_nomes = nomes_proprios()
        # lido CERTO nao e erro de OCR de outro parecido (18/11: "Connie" virava a "Bonnie", "Antonia"
        # o "Antonio" (voz de homem), "Stefanie" a "Stephanie" e "Cliente" (o freguês) a "Clarice",
        # com voz de mulher): nome que existe com 6+ letras, ou palavra comum do portugues (cargo)
        protegido = b[:1].isupper() and len(n) >= 5 and (
            (len(n) >= 6 and nome_valido(n)) or (_FREQ.get(b.lower(), 0) >= 1000 and not nome_valido(n)))
        if n in conhecidos and (n in lista_nomes or len(n) < 4 or protegido):
            return conhecidos[n]
        if n in conhecidos:
            # personagem salvo com o nome estragado ("Vieki", "Wcki"), parecido com quem fala muito
            # ("Vicki"): e ela (29/11: as falas da Vicki sairam com voz de homem)
            dono = self._dono_parecido(n, conhecidos)
            if dono and self._pode_ser_o_mesmo(b, dono):
                diag.ev("nome_corrigido", lido=b, virou=dono, regra="salvo estragado")
                return dono
            # personagem que ficou salvo com o nome estragado ("Allhur"): se parece muito com um
            # nome proprio da lista, usa o certo daqui pra frente
            lista =[x for x in lista_nomes if len(x) >= 3 and x[:1] == n[:1] and abs(len(x) - len(n)) <= 1]
            perto = sorted(((difflib.SequenceMatcher(None, n, x).ratio(), x) for x in lista), reverse=True)
            if perto and perto[0][0] >= 0.66 and (len(perto) == 1 or perto[0][0] - perto[1][0] >= 0.1):
                return perto[0][1].title()
            return conhecidos[n]
        if n not in conhecidos and n in lista_nomes and len(n) >= 4:
            return b[:1].upper() + b[1:]   # nome proprio certo ("Lenny") nao vira outro parecido ("Leon")
        # so o 1o nome de quem ja apareceu com sobrenome ("Stefanie" logo depois de "Stefanie Gates",
        # 18/11: viraram duas fichas, com vozes diferentes). Cargo ("Policial" x "Policial Daniels") nao
        if " " not in b and nome_valido(n):
            donos = [k for k in conhecidos.values() if " " in k.strip() and normalizar(k.split()[0]) == n]
            if len(donos) == 1:
                return donos[0]
        if protegido:
            return b
        # erro de OCR no nome ("Dulch", "Ljutch" -> Dutch; "Anhur" -> Arthur): 1o os personagens
        # que ja apareceram, depois a lista de nomes proprios
        perto = difflib.get_close_matches(n, list(conhecidos), n=1, cutoff=0.72)
        if perto and self._pode_ser_o_mesmo(b, conhecidos[perto[0]]):
            return conhecidos[perto[0]]
        def inicial(x):
            return "l" if x[:1] in "il1" else x[:1]

        def forma(x):
            # letras que o OCR confunde viram a mesma ("Aflhnr" ~ "Arthur": t/f/l/i -> l, u/n -> n)
            return x.translate(str.maketrans({"t": "l", "f": "l", "i": "l", "1": "l", "j": "l",
                                              "u": "n", "h": "n", "r": "n", "c": "e", "o": "e", "v": "y"}))
        parecidos = [k for k in conhecidos if inicial(k) == inicial(n) and abs(len(k) - len(n)) <= 1
                     and (difflib.SequenceMatcher(None, k[1:], n[1:]).ratio() >= 0.5
                          or difflib.SequenceMatcher(None, forma(k), forma(n)).ratio() >= 0.8)]
        if len(parecidos) > 1:
            # varios parecidos ("Ionnv": Lenny ou Leon?): fica o de forma mais parecida, se bem na frente
            notas = sorted(((difflib.SequenceMatcher(None, forma(inicial(k) + k[1:]), forma(inicial(n) + n[1:])).ratio(), k)
                            for k in parecidos), reverse=True)
            if notas[0][0] >= 0.75 and notas[0][0] - notas[1][0] >= 0.15:
                parecidos = [notas[0][1]]
        if len(parecidos) == 1 and self._pode_ser_o_mesmo(b, conhecidos[parecidos[0]]):
            diag.ev("nome_corrigido", lido=b, virou=conhecidos[parecidos[0]])
            return conhecidos[parecidos[0]]
        # 1a letra errada ou lixo grudado na frente ("Úucia", "VIL'frcia" = Lucia; 22/11 virou
        # personagem nova com outra voz): termina com o desenho de quem falou ha pouco
        recentes = [k for k in conhecidos
                    if len(k) >= 4 and time.time() - getattr(self, "_falou_t", {}).get(k, 0) <= 120]
        lixo = bool(re.search(r"['\d]|[a-zà-ÿ][A-ZÀ-Ý]", b))
        rabo = [k for k in recentes if forma(n).endswith(forma(k)[1:])
                and (len(n) == len(k) or (lixo and len(k) < len(n) <= len(k) + 4))]
        if len(rabo) == 1 and self._pode_ser_o_mesmo(b if not lixo else conhecidos[rabo[0]], conhecidos[rabo[0]]):
            diag.ev("nome_corrigido", lido=b, virou=conhecidos[rabo[0]])
            return conhecidos[rabo[0]]
        dono = self._dono_parecido(n, conhecidos)
        if dono and self._pode_ser_o_mesmo(b, dono):
            diag.ev("nome_corrigido", lido=b, virou=dono)    # "Wcki" (1a letra errada e o "i" comido)
            return dono
        if len(n) >= 4:
            from .identidade import nomes_proprios
            lista = [x for x in nomes_proprios() if len(x) >= 3]
            perto = difflib.get_close_matches(n, lista, n=1, cutoff=0.72)
            if not perto and n not in lista:
                # muito estragado ("Allhur"): mesma 1a letra, tamanho quase igual e um so candidato bom
                cands = sorted(((difflib.SequenceMatcher(None, n, x).ratio(), x) for x in lista
                                if x[:1] == n[:1] and abs(len(x) - len(n)) <= 1), reverse=True)
                folga = cands[0][0] - cands[1][0] if len(cands) > 1 else 1.0
                if cands and ((cands[0][0] >= 0.62 and folga >= 0.1) or (cands[0][0] >= 0.7 and folga >= 0.07)):
                    perto = [cands[0][1]]
            if perto and perto[0] != n and self._pode_ser_o_mesmo(b, perto[0].title()):
                certo = perto[0].title()
                diag.ev("nome_corrigido", lido=b, virou=certo)
                return certo
        return b

    def _consertar_estragado(self, b):
        """ "Xésoas locais" -> "Pessoas locais", "Preêidiária" -> "Presidiária" (02/12), pelas palavras
        dos personagens que ja falaram e do dicionario. Guardado por nome: o OCR repete o mesmo erro."""
        from .tela import _FREQ
        pers = (self.perfil.personagens if self.perfil else {}) or {}
        if len(_FREQ) < 1000:          # sem dicionario toda palavra pareceria estragada
            return b
        cache = getattr(self, "_estragado_cache", None)
        if cache is None or cache[0] != len(pers):
            cache = self._estragado_cache = (len(pers), {})
        if b not in cache[1]:
            certo = b
            try:
                certo = consertar_nome_estragado(b, _FREQ, {k: (v or {}).get("falas", 0) for k, v in pers.items()})
            except Exception as e:
                log(f"consertar nome '{b}': {e}")
            if certo != b:
                diag.ev("nome_corrigido", lido=b, virou=certo, regra="palavra estragada")
            cache[1][b] = certo
        return cache[1][b]

    def _dono_parecido(self, n, conhecidos):
        """Nome que nao existe ("vieki", "wcki") -> o personagem ja conhecido, de tamanho quase igual e
        bem parecido, que falou MUITO mais que ele ("Vicki", 144 falas x 11). Um so candidato."""
        from .identidade import nome_valido
        from .tela import _FREQ

        def palavra(x):           # cargo/palavra do portugues ("Taxista" x "Turista"): pessoas diferentes
            return _FREQ.get(x.lower(), 0) >= 50 or _FREQ.get(normalizar(x), 0) >= 50
        if len(n) < 4 or nome_valido(n) or palavra(n):
            return None
        pers = (self.perfil.personagens if self.perfil else {}) or {}
        falas_n = (pers.get(conhecidos.get(n)) or {}).get("falas", 0) if n in conhecidos else 0
        cands = []
        for k, v in conhecidos.items():
            # (so nome de uma palavra: "Motoristas"/"Pessoas locais" sao grupos, nao erro de OCR)
            if k == n or len(k) < 4 or abs(len(k) - len(n)) > 1 or " " in v.strip() or k.endswith("s") != n.endswith("s"):
                continue
            if (pers.get(v) or {}).get("falas", 0) < max(5, 4 * falas_n) or (palavra(v) and not nome_valido(k)):
                continue
            r = difflib.SequenceMatcher(None, k, n).ratio()
            if r >= 0.66:
                cands.append((r, v))
        cands.sort(reverse=True)
        if len(cands) == 1 or (len(cands) > 1 and cands[0][0] - cands[1][0] >= 0.15):
            return cands[0][1]
        return None

    @staticmethod
    def _pode_ser_o_mesmo(lido, cand):
        """Corrigir o nome `lido` para `cand` faz sentido? Nunca troca o sexo de um nome que existe
        ("Antonia" -> "Antonio") nem o complemento de um cargo ("Policial penal" -> "Policial
        Daniels", "Pessoa local" -> "Pessoa desconhecida"): sao pessoas diferentes."""
        from .identidade import sexo_do_nome
        sa = sexo_do_nome(lido) if lido[:1].isupper() else ""
        sb = sexo_do_nome(cand)
        if sa and sb and sa != sb:
            return False
        pa, pb = lido.split(), cand.split()
        if (len(pa) >= 2 and len(pb) >= 2 and normalizar(pa[0]) == normalizar(pb[0])
                and semelhanca(normalizar(pa[1]), normalizar(pb[1])) < 0.6):
            return False
        return True

    def _olhar(self, sct, area, reg_frac):
        """Recortes da tela para o CLIP: a cena acima da caixa e o retrato ao lado do texto."""
        x, y, w, h = area
        imgs = []
        try:
            cena_alt = int(reg_frac[1] * h) if reg_frac else h
            if cena_alt > 80:
                imgs.append(capturar(sct, {"left": x, "top": y, "width": w, "height": cena_alt}))
            if reg_frac:
                rx0, ry0, ry1 = reg_frac[0] * w, reg_frac[1] * h, reg_frac[3] * h
                lado = int(min(rx0, (ry1 - ry0) * 1.6))
                if lado > 48:
                    imgs.append(capturar(sct, {"left": int(x + rx0 - lado), "top": int(y + max(0, ry0 - 0.4 * (ry1 - ry0))),
                                               "width": lado, "height": int(min(h - ry0, (ry1 - ry0) * 1.4))}))
        except Exception:
            pass
        return imgs

    def _modo_legenda(self):
        """Video (tela inteira ou janela do navegador) sem caixa marcada a mao: procura a legenda
        a cada leitura, em vez de uma regiao fixa (cada video poe a legenda numa altura)."""
        return (self.cfg.get("fonte") in ("tela", "janela", "sala") and self.cfg.get("modo_legenda", True)
                and not (self.perfil and self.perfil.dados.get("regiao_manual")))

    @staticmethod
    def _janelas_proprias(area):
        """Janelas do proprio Voz Universal POR CIMA do navegador (fracoes da area): o painel aberto
        na frente mexe (foto, textos) e esse movimento nao pode virar "video". As que estao ATRAS
        do navegador nao contam (painel maximizado atras excluia a tela toda: "sem video")."""
        out = []
        try:
            import win32gui
            import win32process
            x, y, w, h = area
            meu = os.getpid()
            frente = win32gui.GetForegroundWindow()
            if frente and win32process.GetWindowThreadProcessId(frente)[1] == meu:
                frente = None          # o painel e a janela da frente: vale ate achar o navegador

            def cada(hw, _):
                try:
                    if hw == frente:
                        return False   # daqui para baixo, tudo esta atras da janela da frente
                    if not win32gui.IsWindowVisible(hw) or win32gui.IsIconic(hw):
                        return True
                    if win32process.GetWindowThreadProcessId(hw)[1] != meu:
                        return True
                    l, t, r, b = win32gui.GetWindowRect(hw)
                    if r - l >= 200 and b - t >= 150:
                        out.append([(l - x) / w, (t - y) / h, (r - x) / w, (b - y) / h])
                except Exception:
                    pass
                return True
            win32gui.EnumWindows(cada, None)
        except Exception:
            pass
        return out

    def _tela_cheia(self):
        """Navegador em TELA CHEIA (a janela cobre o monitor todo): o video e a tela inteira, sem
        depender do movimento (cena calma ou escura nao encolhe a area da legenda)."""
        lim = self.video.limite
        return bool(lim) and lim[0] <= 0.005 and lim[1] <= 0.005 and lim[2] >= 0.995 and lim[3] >= 0.995

    def _limite_video(self, area):
        """O video esta dentro da janela da frente (fora a do proprio programa). Se ela mudar
        (tela cheia, moveu, outra janela), o detector de video recomeca."""
        exc = self._janelas_proprias(area)
        if exc != self.video.excluir:
            diag.ev("excluir_janelas", areas=[[round(v, 3) for v in e] for e in exc])
        self.video.excluir = exc
        try:
            import win32gui
            import win32process
            h = win32gui.GetForegroundWindow()
            _, pid = win32process.GetWindowThreadProcessId(h)
            if pid == os.getpid():
                return
            # programa comum na frente (VS Code, Discord, WhatsApp, Explorador...): nao e jogo nem
            # video -> nao le nada ate voltar (senao le o chat/terminal que estiver aberto)
            try:
                import psutil
                exe = psutil.Process(pid).name().lower()
            except Exception:
                exe = ""
            if tirando_print(exe, win32gui.GetWindowText(h)):
                return             # print da tela (Win+Shift+S): o video continua o mesmo por baixo
            navegadores = NAVEGADORES
            bloquear = exe in [p.lower() for p in self.cfg.get("ignorar_processos", [])] and exe not in navegadores
            bloquear = bloquear or exe.startswith("instalar voz universal")    # o proprio instalador
            if exe and not bloquear:
                self.exe_frente = exe          # de onde vem o som do jogo/video (para abafar)
                self.pid_frente = pid          # (e para ouvir a voz original)
            if bloquear != getattr(self, "frente_bloqueada", False):
                self.frente_bloqueada = bloquear
                diag.ev("frente_programa_comum" if bloquear else "frente_liberada", exe=exe)
            if bloquear:
                return
            x, y, w, hh = area
            l, t, r, b = _ret_visivel(h)
            lim = [max(0.0, (l - x) / w), max(0.0, (t - y) / hh), min(1.0, (r - x) / w), min(1.0, (b - y) / hh)]
            if lim[2] - lim[0] < 0.1 or lim[3] - lim[1] < 0.1:
                return
            novo_titulo = win32gui.GetWindowText(h) or ""
            sem_contador = re.sub(r"^\(\d+\)\s*", "", novo_titulo)       # "(257) " = notificacoes
            if sem_contador != re.sub(r"^\(\d+\)\s*", "", getattr(self, "titulo_frente", "")):
                # video novo: o YouTube mostra o NOME do video em cima da imagem por uns segundos
                self.silencio_ate = time.time() + 2.5
                diag.ev("titulo_mudou", titulo=sem_contador[:60])
                # o que foi lido logo ANTES do titulo mudar era a pagina trocando (titulo do video
                # novo por cima da imagem, dica da aba): para de falar (medido as 04:52, Zelda)
                ult = getattr(self, "_ult_fala", None)
                if getattr(self, "titulo_frente", "") and ult and time.time() - ult[2] < 2.5:
                    diag.ev("calei_troca_de_pagina", texto=ult[1][:50])
                    self.narr.calar()
                # cada video/jogo tem a sua lista de personagens (o "Arthur" de um nao e o do outro)
                if self.perfil and self._modo_legenda() and self.perfil.usar_grupo(novo_titulo):
                    log(f"🎬 Personagens de: {self.perfil.grupo}")
                    self.emitir("personagens", self.personagens())
            self.titulo_frente = novo_titulo
            if not hasattr(self, "titulos_recentes"):
                self.titulos_recentes = collections.deque(maxlen=40)
            if self.titulo_frente and (not self.titulos_recentes or self.titulos_recentes[-1][1] != self.titulo_frente):
                self.titulos_recentes.append((time.time(), self.titulo_frente))
            elif self.titulos_recentes:
                self.titulos_recentes[-1] = (time.time(), self.titulo_frente)
            if self.video.definir_limite((h, l, t, r, b), lim):
                diag.ev("janela_frente", titulo=win32gui.GetWindowText(h)[:60], limite=[round(v, 3) for v in lim])
        except Exception:
            pass

    def _onde_video(self, sct, area, agora):
        """Retangulo do video na tela (fracoes), atualizado 4x por segundo pelo movimento."""
        if self.na_sala():
            return [0.0, 0.0, 1.0, 1.0]        # o quadro do PS5 e todo video (nao tem pagina em volta)
        if agora - self.ult_video >= 0.25:
            self.ult_video = agora
            x, y, w, h = area
            self._limite_video(area)
            # JOGO (ou qualquer programa que nao e navegador) na frente: o "video" e a janela
            # inteira. Procurar o que se mexe so serve para achar o player dentro da pagina do
            # navegador; no RDR2 ele achou o meio da cena (41%-77% da altura) e a legenda, que fica
            # mais embaixo, ficou 20 s sem ser lida (14/11 09:35).
            if self._jogo_na_frente() and self.video.limite:
                if self.video.rect is not None:
                    self.video.rect = None
                    diag.ev("video", rect=None, motivo="jogo: janela inteira")
                return self.video.limite
            # navegador: acha o player pelo movimento. (Ficou depois de um "return" por engano e
            # nao rodava: lia a janela inteira do navegador, com menus e paginas junto.)
            antes = self.video.rect
            r = self.video.olhar(capturar(sct, {"left": x, "top": y, "width": w, "height": h}))
            if r and (antes is None or max(abs(a - b) for a, b in zip(r, antes)) > 0.04):
                diag.ev("video", rect=[round(v, 3) for v in r], confianca=self.video.confianca)
        if (self._jogo_na_frente() or self._tela_cheia()) and self.video.limite:
            return self.video.limite
        if self.video.rect:
            return self.video.rect
        # tela parada (jogo com a caixa de dialogo aberta, video pausado desde o comeco): depois de
        # 3 s sem movimento, le dentro da janela da frente inteira
        if self.video.limite and agora - self.video.desde > 3.0:
            return self.video.limite
        return None

    def _jogo_na_frente(self):
        if self.na_sala():
            return True
        exe = (getattr(self, "exe_frente", "") or "").lower()
        return bool(exe) and exe not in NAVEGADORES and not getattr(self, "frente_bloqueada", False)

    def _ler_legenda(self, sct, area):
        """-> (texto, nome) da legenda: dentro do video (achado pelo movimento), na parte de baixo."""
        x, y, w, h = area
        t_ini = time.time()
        v = self._onde_video(sct, area, t_ini)
        if getattr(self, "frente_bloqueada", False):
            self._nao_li("programa comum na frente")
            return "", ""              # programa comum na frente (chat, terminal): espera voltar
        if self._pagina_sem_video():
            self._nao_li("pagina inicial/lista do YouTube (nao e um video aberto)")
            return "", ""          # previas das miniaturas tocam sozinhas e os titulos eram lidos (15/11)
        if t_ini < getattr(self, "silencio_ate", 0):
            self._nao_li("video acabou de trocar")
            return "", ""              # acabou de abrir outro video: o nome dele esta em cima da imagem
        if not v:
            self._nao_li("sem video")
            # sem video na tela (nada se mexendo): nao le nada. Senao le o que estiver aberto
            # (terminal, pagina, menus) e fala coisa que nao e legenda.
            if self.status != "sem_video":
                diag.ev("sem_video")
            return "", ""
        vx0, vy0, vx1, vy1 = int(v[0] * w), int(v[1] * h), int(v[2] * w), int(v[3] * h)
        topo = vy0 + int((vy1 - vy0) * 0.45)
        base = min(h, vy1 + int((vy1 - vy0) * 0.15))
        lim = self.video.limite
        if lim:
            # nunca passa da janela do navegador: com ele MAXIMIZADO (sem tela cheia) a margem de
            # baixo caia na barra de tarefas do Windows, a area parecia "coberta por outra janela"
            # e nada era lido (15/11: "a legenda so pega em tela cheia")
            base = min(base, int(lim[3] * h))
        reg = {"left": x + vx0, "top": y + topo, "width": max(40, vx1 - vx0), "height": max(20, base - topo)}
        if not self.jan.a_vista(reg):
            self._nao_li("janela do programa por cima da legenda")
            return None, None
        if not self._da_janela_da_frente(reg):
            self._nao_li("outra janela por cima da legenda")
            return "", ""              # na troca (saindo da tela cheia) a area ja mostra outra janela
        self._nao_li(None)
        img = capturar(sct, reg)
        img_cor = img                  # colorida, no tamanho original (a cor do nome separa as pessoas)
        # video pequeno (janela): a legenda fica miuda e o OCR erra ("Dulch"): amplia antes de ler
        esc = 1.0
        if img.width < 1100:
            from PIL import ImageOps
            esc = min(3.0, 1300 / img.width)
            # ampliar com LANCZOS + cinza + contraste: o OCR separa melhor as palavras miudas
            # ("TÔ escorregando!" em vez de "Tôescorregando!") — medido num video em janela
            img = img.resize((int(img.width * esc), int(img.height * esc)), Image.LANCZOS)
            img = ImageOps.autocontrast(ImageOps.grayscale(img)).convert("RGB")
        motivos, textos_tela = [], []
        # so a faixa da legenda (embaixo, no centro): o meio do bloco abaixo de "legenda_altura_min"
        # da altura do video. Texto mais acima (placas, HUD, menus) nao e lido
        y_min = (vy0 + float(self.cfg.get("legenda_altura_min", 0.62)) * (vy1 - vy0) - topo) * esc
        letreiros = []
        bloco = achar_legenda(img, dic=self.dic, motivos=motivos, textos_tela=textos_tela, y_min=y_min,
                              letreiros=letreiros)
        if (self._leitura_ruim(bloco) and self._perfil_com_nomes()
                and time.time() >= getattr(self, "_resgate_depois", 0)):
            salvo, tentou = resgatar_legenda(img, y_min, self.dic)
            if salvo:
                bloco = salvo
                diag.ev("resgate", texto=" ".join(l[0] for l in bloco)[:80])
            elif tentou:
                self._resgate_depois = time.time() + 0.25      # letra do cenario: nao gasta OCR toda hora
        if bloco:
            inteiro = completar_legenda(img, bloco, y_min, self.dic, self._perfil_com_nomes())
            if inteiro:
                diag.ev("completou", antes=" ".join(l[0] for l in bloco)[:80],
                        texto=" ".join(l[0] for l in inteiro)[:120])
                bloco = inteiro
        if self.cfg.get("ler_letreiros", True):
            self._ver_letreiro(letreiros, bool(bloco), time.time())
        if textos_tela and self.cfg.get("ler_texto_tela", False):
            # mensagem no celular / carta na cena: a legenda vem primeiro, o texto e lido depois
            b = max(textos_tela, key=lambda k: sum(len(l[0]) for l in k))
            bx0, bx1 = vx0 + min(l[1] for l in b) / esc, vx0 + max(l[3] for l in b) / esc
            self._ver_texto_tela(sct, area, (vx0, vy0, vx1, vy1), (bx0, bx1))
        if bloco and self.perfil:
            bloco = em_ordem(bloco)
            com = nome_minusculo(bloco[0][0], self.perfil.personagens)
            if com != bloco[0][0]:
                bloco = [(com,) + tuple(bloco[0][1:])] + list(bloco[1:])
        alt_txt = None
        if bloco and self._texto_de_pagina(" ".join(l[0] for l in bloco), time.time()):
            self._nao_li("texto de uma pagina, nao e legenda")
            return "", ""
        if bloco and self._faltam_palavras(tem_buraco(bloco), time.time()):
            self._pulou_buraco = True
            return None, None              # leitura sem as palavras do meio: espera a proxima
        cinzas = []
        if bloco:
            bloco, cinzas = separar_cinza(img, bloco)       # outra pessoa, sem nome, embaixo
            bloco, alt_txt = self._segunda_leitura(img, bloco)
        ms = (time.time() - t_ini) * 1000
        self.stats["ticks"] += 1
        self.stats["ocr_ms"] += ms
        if motivos and motivos != getattr(self, "_ult_motivos", None):
            self._ult_motivos = motivos
            diag.ev("descartei", blocos=motivos[:6])
        if not bloco:
            return "", ""
        x0, y0 = min(l[1] for l in bloco), min(l[2] for l in bloco)
        x1, y1 = max(l[3] for l in bloco), max(l[4] for l in bloco)
        self.legenda_frac = [(vx0 + x0 / esc) / w, (topo + y0 / esc) / h, (vx0 + x1 / esc) / w, (topo + y1 / esc) / h]
        self._quadro = (img, (x0, y0, x1, y1))
        # "Lucia: Lucia." (ela se apresentando): o nome lido DUAS vezes e fala, nao o rotulo repetido
        # ("Lucia: Lucia tá bom." perdia o "Lucia", 27/12)
        m_ap = re.match(r"^\W{0,3}([A-ZÀ-Ý][\wÀ-ÿ]+)\s*:\s*([A-ZÀ-Ý][\wÀ-ÿ]+)(?=[\s.,!?…]|$)(?!\s*:)",
                        " ".join(l[0] for l in bloco))
        if m_ap and normalizar(m_ap.group(1)) == normalizar(m_ap.group(2)):
            self._disse_o_nome = (normalizar(m_ap.group(2)), time.time())
        nome, corpo = separar_nome(bloco)          # "Swanson: A Abigail disse..." -> Swanson
        falantes = self._separar_por_cor(separar_falantes(bloco), bloco, img_cor, esc)
        if len(falantes) >= 2:
            # varias legendas empilhadas, de pessoas diferentes (multidao): a de BAIXO segue o caminho
            # normal (leitor); as de cima viram falas proprias, cada uma na voz de quem fala
            # (ver _falar_empilhadas). Antes iam todas na voz da 1a, com o "Pessoa local:" falado junto
            nome, ult = falantes[-1]
            corpo = [(ult, 0, 0, 1, 1)]
            self._empilhadas = [(n, self.dic.consertar(limpar(t)) if self.dic.ok else limpar(t))
                                for n, t in falantes[:-1]]
        if cinzas:
            t_c = limpar(" ".join(l[0] for l in em_ordem(cinzas)))
            t_c = self.dic.consertar(t_c) if self.dic.ok else t_c
            self._cinza_n = normalizar(t_c)
            self._empilhadas = list(self._empilhadas) + [
                (self._quem_responde(falantes[-1][0] if falantes else nome, time.time()), t_c)]
        if len(falantes) < 2 and self._nome_cor_unico:
            nome = self._nome_cor_unico          # sozinha, mas com a cor de alguem ja separado pela cor
        if nome and nome.split()[0].lower() in _PAPEIS:
            # "Pessoa desconhéçida" (OCR) virava outra pessoa, com outra voz (20/11 09:37)
            nome = _papel_canonico(nome)
        texto = tirar_idioma(limpar(" ".join(l[0] for l in corpo)))
        if nome and " " in nome and self.perfil:
            # nome partido pelo OCR ("Du tch" = Dutch, 15/11): junto, e alguem conhecido?
            junto = "".join(nome.split())
            for conhecido in self.perfil.personagens:
                if normalizar(conhecido) == normalizar(junto):
                    nome = conhecido
                    break
            else:
                c = self._nome_canonico(junto)          # "I on nv" -> "Ionnv" -> Lenny
                if c in self.perfil.personagens:
                    nome = c
        # ...a nao ser que seja quem acabou de falar ("Tavish:" de novo na legenda seguinte, 15/11)
        ant = getattr(self, "_ult_fala", None)
        recem = bool(nome and len(nome) > 2 and ant and ant[0] and time.time() - ant[2] <= 6
                     and ant[0] in (nome, self._nome_canonico(nome)))
        if nome and not recem and len(nome) > 3:
            # funcao/papel ("Guarda: não fiquei sabendo...") ou comeco de alguem conhecido ("Guarda 3")
            from .identidade import _NEUTRAS, _NOME, nomes_proprios
            p0 = normalizar(nome.split()[0])
            recem = (p0 in _NEUTRAS or nome.split()[0].lower() in _NOME
                     or nome.split()[0].lower() in nomes_proprios()      # "Lenny: tão vendendo..." (15/11)
                     or any(normalizar(k).startswith(normalizar(nome) + " ") for k in (self.perfil.personagens if self.perfil else {})))
        if nome and texto[:1].islower() and not recem and (len(nome) <= 2 or not (self.perfil and nome in self.perfil.personagens)):
            # "nome" NOVO seguido de texto em minuscula: palavra partida pelo OCR, nao quem fala
            # ("Alé" + "de ex-colega de cela do Brian." era "Além de ex-colega..."; "Bo" + "o Brian era..."
            # era "Bom, o Brian era...": nome de 2 letras vale mesmo se ja estiver na lista, 15/11)
            diag.ev("nome_descartado", nome=nome, texto=texto[:40])
            texto, nome = limpar(nome + " " + texto), ""
        if not nome:
            # nome e fala vieram como linhas separadas (alturas um pouco diferentes): procura o
            # "Nome:" de novo no texto ja montado ("Jimmy: Oh, concordo...")
            n2, c2 = separar_nome([(texto, 0, 0, 1, 1)])
            if n2:
                nome, texto = n2, limpar(" ".join(l[0] for l in c2))
        if not nome and self.perfil and self.perfil.personagens:
            # "flosea: Todos os dias." (H lido como "fl", sem maiuscula): vale se for parecido com
            # um personagem que JA apareceu
            m3 = re.match(r"^\s*([a-zà-ÿ][\wÀ-ÿ]{2,15})\s*:\s+(.+)$", texto)
            if m3 and not (self.dic.ok and self.dic.conhece(m3.group(1))):
                cand = self._nome_canonico(m3.group(1).title())
                if cand in self.perfil.personagens:
                    nome, texto = cand, m3.group(2)
                    diag.ev("nome_corrigido", lido=m3.group(1), virou=cand)
        if not nome:
            nome, texto = self._nome_sem_dois_pontos(texto)
        # o titulo do video (aparece na barra da janela do navegador) nao e legenda
        tudo = normalizar((nome + " " if nome else "") + texto)

        palavras = [normalizar(p) for p in ((nome + " ") if nome else "").split() + texto.split()]
        palavras = [p for p in palavras if len(p) >= 3]

        def eh_titulo(tit_bruto):
            tit = normalizar(tit_bruto)
            if not tit or len(tudo) < 8:
                return False
            if tudo in tit or semelhanca(tudo, tit[:len(tudo) + 5]) >= 0.8 or difflib.SequenceMatcher(
                    None, tudo, tit).find_longest_match(0, len(tudo), 0, len(tit)).size >= 0.8 * len(tudo):
                return True
            # pedacos cortados pelo OCR ("...em m comentarios PTBR"): 70% das palavras estao no titulo
            if len(palavras) >= 3:
                pt = [normalizar(p) for p in tit_bruto.split() if len(normalizar(p)) >= 3]
                achou = sum(1 for p in palavras if p in pt or any(semelhanca(p, q) >= 0.8 for q in pt))
                return achou / len(palavras) >= 0.7
            return False

        # compara com os titulos dos ultimos 30 s (enquanto a pagina carrega, o titulo da janela
        # ainda e provisorio e o nome do video ja aparece em cima da imagem)
        agora_t = time.time()
        if any(eh_titulo(tt) for t0, tt in getattr(self, "titulos_recentes", []) if agora_t - t0 <= 30):
            if not getattr(self, "_avisou_titulo", False):
                self._avisou_titulo = True
                diag.ev("ignorado_titulo", texto=texto[:60])
            return "", ""
        if not self.cfg.get("ler_dicas", False):
            from .tela import DICA_CONTROLE, eh_barra_de_comandos
            if DICA_CONTROLE.match(texto.lstrip("-–—•'\" ")) or eh_barra_de_comandos(texto):
                self._dica_ate = time.time() + 3.0
                return "", ""
            # 2a linha de uma dica que acabou de ser barrada ("Segure X" / "para remover a sela.")
            # (ou um pedaco curto dela que o OCR leu sozinho: "una busca")
            if (texto[:1].islower() or len(texto.split()) <= 3) and time.time() < getattr(self, "_dica_ate", 0):
                return "", ""
        if self.dic.ok and texto and alt_txt:
            # 2a leitura so com o texto claro isolado do fundo: fica, em cada trecho, com a leitura
            # que faz mais sentido ("sando knscaras" -> "usando mascaras" no GTA V, 14/11).
            # 3a leitura (branco com contorno escuro): entra como candidata inteira e tambem fundida;
            # fica a versao com mais palavras de verdade, se for a MESMA frase (15/11: na cena do
            # espelho, 17 de 22 leituras perfeitas contra 1; em 120 recortes variados, 18 melhores e 0 piores)
            try:
                s_txt, c_txt, b_txt = (tuple(alt_txt) + (None, None))[:3] if isinstance(alt_txt, tuple) else (alt_txt, None, None)
                def sem_nome(t):
                    if not t:
                        return ""
                    t = nome_minusculo(t, self.perfil.personagens if self.perfil else ())
                    _, c = separar_nome([(t, 0, 0, 1, 1)])
                    return limpar(" ".join(l[0] for l in c))
                s_txt, c_txt, b_txt = sem_nome(s_txt), sem_nome(c_txt), sem_nome(b_txt)
                cands = [self.dic.fundir(texto, s_txt) if s_txt else texto]
                for x in (c_txt, b_txt):
                    if x:
                        cands += [self.dic.fundir(texto, x), x]
                base = normalizar(texto)
                cands = [x for x in cands if semelhanca(normalizar(x), base) >= 0.6] or cands[:1]
                from .leitor import Leitor
                if texto not in cands:
                    cands.append(texto)
                texto = max(sem_pedacos(cands, (texto, s_txt, c_txt, b_txt), Leitor._conhecida), key=Leitor._nota)
            except Exception as e:
                diag.ev("fusao_erro", erro=repr(e)[:120])
        if self.dic.ok and texto:
            texto = self.dic.consertar(texto)
        if nome and nome.split()[0].lower() in _PAPEIS:
            # de novo aqui: a juncao com os personagens conhecidos (sem acento) devolvia a grafia errada
            # de uma ficha antiga ("Pessoa desconhéçida" virava outra voz, 20/11 09:52)
            nome = _papel_canonico(nome)
        if nome and texto:
            # o nome de quem fala que sobrou no comeco da fala (OCR): "Pessoa de'conhecida: Roubou?"
            # era lido em voz alta e "Pessoa Ah, porra!" falava "Pessoa" (20/11 09:52)
            m_n = re.match(r"^\s*([A-ZÀ-Ý][\wÀ-ÿ'’]*(?:\s[\wÀ-ÿ'’]+){0,2})\s*[:;]\s+(?=\S)", texto)
            p_t = texto.split()
            if m_n and semelhanca(normalizar(m_n.group(1)), normalizar(nome)) >= 0.7:
                diag.ev("nome_tirado_da_fala", lido=m_n.group(1), quem=nome)
                texto = texto[m_n.end():]
            elif (len(p_t) >= 2 and " " in nome and normalizar(p_t[0]) == normalizar(nome.split()[0])
                  and p_t[1][:1].isupper()):
                diag.ev("nome_tirado_da_fala", lido=p_t[0], quem=nome)
                texto = texto.split(None, 1)[1]
        if texto and aviso_do_jogo(texto, nome):
            if nome:
                diag.ev("nome_descartado", nome=nome, texto=texto[:40], regra="aviso do jogo")
            return texto, ""
        rot, resto = rotulo_sem_dois_pontos(texto, self.dic.conhece if self.dic.ok else (lambda p: False),
                                            self.perfil.personagens if self.perfil else ())
        if rot:
            # com papel ("Policial magenta"), quem fala ja se sabe pela cor: so tira o rotulo da fala.
            # Nome proprio com "Pessoa local" escrito na frente (era falado pela Lucia) nao e dela
            if not nome or (nome.split()[0].lower() not in _PAPEIS and rot not in ("Pessoa", "Pessoas")):
                nome = self._completar_rotulo(rot)
            diag.ev("nome_tirado_da_fala", lido=rot, quem=nome, regra="sem dois-pontos")
            texto = resto
        if nome and normalizar(texto) in ("ok", "oi") and texto[-1:] in FIM:
            return texto, nome             # "Pessoa desconhecida: Ok...": curta, mas e fala (26/12)
        if nome and self._sim_curto(nome, texto):
            return texto, nome             # "Lucia: Tá...": 2 letras, mas e fala (27/12)
        if not texto or (len(texto.split()) < 2 and (texto[-1:] not in FIM or len(re.findall(r"[^\W\d_]", texto)) < 3)):
            return "", nome
        return texto, nome

    def _completar_rotulo(self, rot):
        """ "Pessoa" / "Pessoas" (o OCR perdeu a 2a palavra): quem falou assim por ultimo, ou um da lista."""
        if rot not in ("Pessoa", "Pessoas"):
            return rot
        ant = [n for n, _, _ in reversed(getattr(self, "_nomes_hist", ()))]
        conhecidos = ant + list((self.perfil.personagens if self.perfil else {}) or {})
        return next((n for n in conhecidos if n.startswith(rot + " ")),
                    "Pessoas locais" if rot == "Pessoas" else "Pessoa desconhecida")

    def _ver_texto_tela(self, sct, area, video, faixa_x):
        """Texto escrito na cena (mensagem no celular, carta) visto na parte de baixo do video. O
        recorte da legenda comeca no meio do video e cortava o comeco ("logo agora que..." em vez de
        "Nao acredito que voce me quer,", 18/11): le o VIDEO INTEIRO e pega o bloco todo.
        Quando a mesma leitura se repete (texto parado na tela), fica pendente em self._tela_pendente
        e e falado depois da legenda (ver _falar_texto_tela)."""
        agora = time.time()
        if agora - getattr(self, "_tela_ult", 0) < 1.0:
            return
        self._tela_ult = agora
        x, y, _, _ = area
        vx0, vy0, vx1, vy1 = video
        # so a coluna do texto (com folga dos lados), na altura toda do video, AMPLIADA: letra de
        # celular e miuda e sem ampliar o OCR comia palavras ("esquisitao", "nenhuma mulher")
        larg = faixa_x[1] - faixa_x[0]
        cx0, cx1 = max(vx0, int(faixa_x[0] - 0.4 * larg)), min(vx1, int(faixa_x[1] + 0.4 * larg))
        reg = {"left": x + cx0, "top": y + vy0, "width": max(40, cx1 - cx0), "height": max(40, vy1 - vy0)}
        try:
            from PIL import ImageOps
            img = capturar(sct, reg)
            esc = max(1.0, min(2.5, 2600 / max(img.width, img.height)))
            img = img.resize((int(img.width * esc), int(img.height * esc)), Image.LANCZOS)
            img = ImageOps.autocontrast(ImageOps.grayscale(img)).convert("RGB")
            linhas = [l for l in ocr_linhas(img) if len(re.findall(r"[^\W_]", l[0])) >= 2]
        except Exception as e:
            diag.ev("texto_tela_erro", erro=repr(e)[:120])
            return
        from .tela import agrupar_blocos, eh_texto_de_tela
        fx0, fx1 = (faixa_x[0] - cx0) * esc, (faixa_x[1] - cx0) * esc
        melhor = None
        for b in agrupar_blocos(linhas):
            bx0, bx1 = min(l[1] for l in b), max(l[3] for l in b)
            if not eh_texto_de_tela(b) or min(bx1, fx1) - max(bx0, fx0) < 0.5 * (fx1 - fx0):
                continue          # outro bloco (nao e o que apareceu embaixo)
            if melhor is None or len(b) > len(melhor):
                melhor = b
        if not melhor:
            return
        texto = limpar(" ".join(l[0] for l in em_ordem(melhor)))
        if self.dic.ok:
            texto = self.dic.consertar(texto)
        norm = normalizar(texto)
        lidos = getattr(self, "_tela_lidos", None)
        if lidos is None:
            lidos = self._tela_lidos = collections.deque(maxlen=20)
        if any(semelhanca(norm, n) >= 0.8 for n in lidos):
            return                # ja foi falado (o celular continua na tela)
        ant = getattr(self, "_tela_visto", None)
        if ant and semelhanca(norm, ant[0]) >= 0.85:
            # 2a leitura igual: o texto esta parado na tela (nao e a mensagem sendo digitada)
            fica = texto if len(texto) >= len(ant[1]) else ant[1]
            if not getattr(self, "_tela_pendente", None):
                self._tela_pendente = (fica, agora)
                diag.ev("texto_tela", texto=fica[:80])
            self._tela_visto = (norm, fica)
        else:
            self._tela_visto = (norm, texto)

    def _falar_texto_tela(self, texto_legenda, agora):
        """Fala o texto da cena pendente DEPOIS da legenda: quando nao ha legenda na tela, quando a
        legenda de agora ja foi falada, ou depois de 6 s esperando."""
        pend = getattr(self, "_tela_pendente", None)
        if not pend:
            return
        texto, desde = pend
        ult = getattr(self, "_ult_fala", None)
        legenda_falada = bool(ult and ult[2] >= desde - 3 and texto_legenda
                              and self._mesmo_texto(ult[1], texto_legenda))
        if texto_legenda and not legenda_falada and agora - desde < 6.0:
            return
        self._tela_pendente = None
        self._tela_lidos.append(normalizar(texto))
        diag.ev("fala_texto_tela", texto=texto[:80])
        self.narr.falar(texto, "narrador", quem="", categoria="tela", nova=True, visto=agora)

    @staticmethod
    def _mesmo_letreiro(a, b):
        """ "NA HORA" e "DIÁHEIR O NA HORA" sao pedacos/erros de "DINHEIRO NA HORA"."""
        a, b = sorted((normalizar(a), normalizar(b)), key=len)
        return len(a) >= 4 and (a in b or semelhanca(a, b) >= 0.7)

    def _ver_letreiro(self, lidos, com_legenda, agora):
        """Letreiro da cena entre colchetes ("[DINHEIRO NA HORA]"): o narrador le, UMA vez, quando ele fica
        na tela, com ou sem a fala de alguem junto (a fala entra antes, com menos leituras). Placa da rua ("FRUIT APPLIANCES")
        as vezes parece ter colchete: so vale se ele aparece em quase todas as leituras. (27/12)"""
        # "CAPÍTULO 1": o OCR le o 1 como "l" e saia so "Capítulo." (27/12)
        lidos = [(re.sub(r"^C\S{1,2}P[IÍ]TULO\s*(\d{1,2}|[lI|])\W*$",
                         lambda m: "CAPÍTULO " + (m.group(1) if m.group(1).isdigit() else "1"), t), col) for t, col in lidos]
        hist = self._letreiros = [x for x in getattr(self, "_letreiros", []) if agora - x[0] <= 3.0]
        ditos = self._letreiros_ditos = [d for d in getattr(self, "_letreiros_ditos", []) if agora - d[1] <= 5.0]
        for t, col in lidos:
            ja = next((d for d in ditos if self._mesmo_letreiro(t, d[0])), None)
            if ja:
                ja[1] = agora                                  # continua na tela: ja foi lido
            else:
                hist.append((agora, t, col))
        if not lidos:
            return
        for t, _ in lidos:
            if normalizar(t) == "capitulo":
                continue                                       # sem o numero nao diz nada
            iguais = [x for x in hist if self._mesmo_letreiro(x[1], t)]
            if (len(iguais) < 5 or agora - iguais[0][0] < 0.6 or sum(x[2] for x in iguais) < 0.7 * len(iguais)
                    or any(self._mesmo_letreiro(t, d[0]) for d in ditos)):
                continue
            # a leitura mais comprida em que toda palavra existe; pedaco ("NA HORA") espera a inteira
            maior = max(len(x[1].split()) for x in iguais)
            boas = collections.Counter(x[1] for x in iguais if self._letreiro_limpo(x[1]))
            certo = max(boas, key=lambda k: (len(k.split()), boas[k]), default="")
            if not certo and agora - iguais[0][0] >= 1.5:
                # nome proprio ou palavra fora do dicionario: vale a leitura que se repetiu
                t_m, vezes = collections.Counter(x[1] for x in iguais).most_common(1)[0]
                certo = t_m if vezes >= 5 and vezes >= 0.5 * len(iguais) else ""
            if not certo or (len(certo.split()) < maior and agora - iguais[0][0] < 2.0):
                continue
            ditos.append([certo, agora])
            self._letreiros = [x for x in hist if x not in iguais]
            self._recomeco_do_jogo(certo)
            diag.ev("letreiro", texto=certo)
            self.narr.falar(certo.capitalize() + ".", "narrador", quem="", categoria="narrador", nova=True,
                            visto=iguais[0][0])
            return

    def _letreiro_limpo(self, t):
        return not self.dic.ok or all(self.dic.conhece(p) for p in re.findall(r"[^\W\d_]+", t.lower()))

    def _faltam_palavras(self, buraco, agora):
        """Joga fora a leitura com buraco no meio, por ate 0,7 s: se nao vier nenhuma inteira, vale a que tem."""
        if not buraco:
            self._buraco = None
            return False
        ini, ult = getattr(self, "_buraco", None) or (agora, agora)
        if agora - ult > 1.5:
            ini = agora
        self._buraco = (ini, agora)
        if agora - ini == 0:
            diag.ev("leitura_com_buraco")
        return agora - ini <= 0.7

    def _segunda_leitura(self, img, bloco):
        """Le de novo so o recorte da legenda, com o texto claro em preto sobre branco (sem o fundo
        do video) e margem larga dos lados (o OCR perdia a 1a letra: "osso" por "Nosso").
        -> (bloco sem as linhas que nao sao texto claro, texto da 2a leitura).
        Linha que so aparece na leitura colorida (bilhete rosa "ALARME" do cenario, colado embaixo
        da legenda) sai. Guarda o resultado enquanto a leitura colorida nao muda (~10-15 ms)."""
        chave = tuple(l[0] for l in bloco)
        cache = getattr(self, "_cache_2a", None)
        if cache and cache[0] == chave:
            return cache[1], cache[2]
        try:
            x0, y0 = min(l[1] for l in bloco), min(l[2] for l in bloco)
            x1, y1 = max(l[3] for l in bloco), max(l[4] for l in bloco)
            alt_lin = max(8, max(l[4] - l[2] for l in bloco))
            mx, my = int(2 * alt_lin), int(0.5 * alt_lin)
            recorte = img.crop((max(0, int(x0) - mx), max(0, int(y0) - my),
                                min(img.width, int(x1) + mx), min(img.height, int(y1) + my)))
            quer_branco = self.dic.ok and self.dic.desconhecidas(limpar(" ".join(l[0] for l in bloco))) > 0
            fazer = [suavizar, isolar_contorno] + ([so_branco] if quer_branco else [])
            ler = lambda f: [l for l in ocr_linhas(f(recorte)) if len(l[0].strip()) >= 2]
            if self.cfg.get("pc_livre"):
                # PC livre: as releituras ao mesmo tempo (31 ms em vez de 73, resultado identico, 27/12)
                if getattr(self, "_leitores", None) is None:
                    from concurrent.futures import ThreadPoolExecutor
                    self._leitores = ThreadPoolExecutor(3, thread_name_prefix="ocr")
                lidos = list(self._leitores.map(ler, fazer))
            else:
                lidos = [ler(f) for f in fazer]
            alt_l = em_ordem(lidos[0])
            alt_txt = limpar(" ".join(l[0] for l in alt_l))
            # 3a leitura: so o branco COM contorno escuro (tira a luz do cenario atras da legenda)
            cont_txt = limpar(" ".join(l[0] for l in em_ordem(lidos[1])))
            # 4a leitura: so o branco puro (legenda sem fundo em cima da agua, 29/11). So quando a leitura
            # normal tem palavra que nao existe: em cena limpa nao gasta mais um OCR
            branco_txt = limpar(" ".join(l[0] for l in em_ordem(lidos[2]))) if quer_branco else ""
            novo = list(bloco)
            if alt_l and len(bloco) >= 2:
                def tem_par(l):
                    a = normalizar(l[0])
                    return any(semelhanca(a, normalizar(k[0])) >= 0.5 or (a and a in normalizar(k[0]))
                               for k in alt_l)
                pares = [tem_par(l) for l in bloco]
                # so tira linha curta (1-2 palavras) e so se a 2a leitura achou a legenda de verdade
                # (legenda amarela some na 2a leitura: ai nao tira nada)
                if any(pares):
                    novo = [l for l, ok in zip(bloco, pares) if ok or len(l[0].split()) > 2
                            or re.match(r"^[A-ZÀ-Ý][a-zà-ÿ]{2,}: [A-ZÀ-Ý][\wÀ-ÿ]*[.!?…]+$", l[0].strip())]   # "Isabelle: Ok."
                    if len(novo) < len(bloco):
                        diag.ev("linha_nao_legenda", tiradas=[l[0][:30] for l in bloco if l not in novo])
            res = (novo or list(bloco), (alt_txt or None, cont_txt or None, branco_txt or None))
        except Exception as e:
            diag.ev("segunda_leitura_erro", erro=repr(e)[:120])
            res = (bloco, None)
        self._cache_2a = (chave, res[0], res[1])
        return res

    @staticmethod
    def _mesmo_texto(fala, lido):
        """A fala saiu desta leitura? (lido=None: sem registro, aceita)"""
        if lido is None:
            return True
        a, b = normalizar(fala), normalizar(lido)
        if not a or not b:
            return False
        return a[:14] in b or b[:14] in a or difflib.SequenceMatcher(None, a[:40], b[:40]).ratio() >= 0.6

    def _video_com_nomes(self):
        """Quase toda fala deste video vem com "Nome:" (filme do RDR2)."""
        recentes = list(getattr(self, "_com_nome", None) or [])
        if len(recentes) >= 3:
            return sum(recentes) >= 0.6 * len(recentes)
        pers = (self.perfil.personagens if getattr(self, "perfil", None) else {}) or {}
        return sum(1 for f in pers.values() if f.get("falas", 0) >= 3 and not f.get("anonimo")) >= 5

    def _perfil_com_nomes(self):
        """O jogo poe nome nas legendas (GTA, RDR2): vale o perfil salvo, nao so as ultimas falas (o objetivo
        repetido sem nome enchia as ultimas e o jogo passava a parecer sem nomes, 23/11)."""
        pers = (self.perfil.personagens if getattr(self, "perfil", None) else {}) or {}
        return (sum(1 for f in pers.values() if f.get("falas", 0) >= 3 and not f.get("anonimo")) >= 5
                or self._video_com_nomes())

    def _texto_de_pagina(self, texto, agora):
        """Pagina comum no navegador (rolar parece video): o Colab foi lido em voz alta e atrasou a legenda
        seguinte em 7 s. Legenda sem nome nunca passou de 170 letras em 5.900 leituras. Fora do YouTube, os
        pedacos curtos da mesma pagina tambem nao sao lidos, por 15 s. (27/12)"""
        if self.na_sala() or (getattr(self, "exe_frente", "") or "").lower() not in NAVEGADORES:
            return False
        titulo = getattr(self, "titulo_frente", "") or ""
        if len(texto) > 200 and not re.match(r"^\W{0,3}[A-ZÀ-Ý][^:.!?]{1,30}:\s", texto):
            self._pagina_comum = (titulo, agora)
            return True
        p = getattr(self, "_pagina_comum", None)
        return bool(p and p[0] == titulo and agora - p[1] <= 15 and "youtube" not in titulo.lower())

    def _sim_curto(self, nome, texto):
        """Fala de uma palavra de 2 letras, inteira e de gente conhecida: "Tá...", "Ok.", "Oi!", "Ah!". O resto
        com menos de 3 letras continua sendo lixo do OCR."""
        m = re.match(r"^\W{0,2}([^\W\d_]{2})\s?(?:[.!?…]+)[\"'”]?$", texto or "")
        conhecidos = (self.perfil.personagens if getattr(self, "perfil", None) else {}) or {}
        return bool(m and m.group(1).lower() in ("tá", "ok", "oi", "ah", "eu", "eh", "ei", "ué", "vá", "já", "lá", "aí", "ai", "né")
                    and (nome in conhecidos or self._nome_canonico(nome) in conhecidos))

    def _disse_nome(self, fala, agora):
        """A pessoa DIZ o proprio nome ("Lucia: Lucia tá bom."): a tela mostrou o nome duas vezes, com ":"."""
        dn = getattr(self, "_disse_o_nome", None)
        return bool(dn and agora - dn[1] <= 3 and normalizar((fala.split() or [""])[0]) == dn[0])

    def _leitura_ruim(self, bloco):
        """Nada lido, ou uma linha curta sem "Nome:" e com palavra que nao existe ("PoliciàlhWilsonaAnda!",
        "Atida!"): vale tentar o resgate da legenda. (27/12)"""
        if not bloco:
            return True
        t = " ".join(l[0] for l in bloco)
        return len(bloco) == 1 and len(t) <= 40 and ":" not in t and self.dic.ok and self.dic.desconhecidas(t) > 0

    def _guardar_objetivo(self, resto, agora):
        """Objetivo que estava colado na fala de alguem: guarda a 1a leitura certa para o narrador."""
        from .leitor import Leitor
        resto = resto.strip(" .,;:'\"’“”-!")
        if (getattr(self, "_obj_pendente", None) is None and len(resto.split()) >= 2
                and all(Leitor._conhecida(p) for p in re.findall(r"[^\W\d_]+", resto))):
            self._obj_pendente = (resto + ".", agora)

    def _dizer_objetivo_guardado(self, agora):
        p = getattr(self, "_obj_pendente", None)
        if p and agora - p[1] >= 1.2:          # a fala em que ele estava colado ja foi para a voz
            self._obj_pendente = None
            if not self._sem_nome.repetida(p[0], agora):
                self._falar_objetivo(p[0], False, p[1])

    def _objetivo_mais_lido(self, fala):
        """O objetivo tem UMA frase: vale a leitura que mais se repetiu, ate o ponto. Juntando as leituras saia
        "Dirija até a do Cal casa do cal casa." ("casa" lida de novo, solta, no fim; 27/12)."""
        lt = getattr(self, "leitor", None)
        if not lt or not fala.split():
            return fala
        lidas = list(getattr(lt, "recentes_raw", ()))
        t_fim, votos = (lidas[-1][0] if lidas else 0), collections.Counter()
        for t, c in lidas:
            m = re.match(r"[^.!?]{6,}\.", c or "")
            if t_fim - t <= 3.0 and m and normalizar(m.group().split()[0]) == normalizar(fala.split()[0]):
                votos[m.group()] += 1
        # (so se for a mesma coisa: todas as palavras dela estao na fala)
        ditas = {normalizar(w) for w in fala.split()}
        for texto, n in votos.most_common(3):
            if n >= 2 and all(normalizar(w) in ditas for w in texto.split()):
                return texto
        return fala

    def _falar_objetivo(self, fala, nova, visto):
        """Objetivo da missao ("Vá com o policial penal."): na voz do narrador, uma vez (o _sem_nome ja
        barrou o repetido). Leitura estragada nao e dita, e a proxima, certa, ainda pode ser. (27/12)"""
        from .leitor import Leitor
        fala = self._objetivo_mais_lido(fala)
        limpa = fala.strip(" .,;:'\"’“”-")
        if (not self.cfg.get("ler_objetivos", True) or len(limpa.split()) < 2
                or not all(Leitor._conhecida(p) or p[:1].isupper() for p in re.findall(r"[^\W\d_]{3,}", limpa))):
            diag.ev("descartei", motivo="objetivo do jogo", texto=fala[:60])
            if self._sem_nome.ditas:
                self._sem_nome.ditas.pop()
            return
        limpa = limpa[:1].upper() + limpa[1:] + "."
        diag.ev("objetivo", texto=limpa)
        if getattr(self, "_objetivos", None) is not None:
            self._objetivos.dito(limpa, time.time())
        self.narr.falar(limpa, "narrador", quem="", categoria="narrador", nova=nova, visto=visto)

    def _lixo_sem_nome(self, fala):
        """Legenda sem nome, num video com nomes, com metade das palavras inexistentes: objetivo lido
        num fundo claro ("rogu Idnr de recompensas.", 15/11). Nao e fala de ninguem."""
        if not self._video_com_nomes():
            return False
        from .leitor import Leitor
        pal = [w for w in re.findall(r"[^\W\d_]+", fala) if len(w) >= 3]
        if len(pal) < 2:
            return False
        ruins = sum(1 for w in pal if not Leitor._conhecida(w) and not w[:1].isupper())
        ruins += sum(1 for w in pal if w[:1].isupper() and not Leitor._conhecida(w) and w != pal[0] and len(w) <= 4)
        return ruins >= 0.5 * len(pal)

    def _lixo_curto(self, fala):
        """Fala curta (2-3 palavras, ate 12 letras) que e so sujeira do OCR: "Bté F.", "too se oe)."
        (22/11: faladas pelo narrador e pelo policial). Precisa de 60% das letras em palavras que
        existem e nenhum parentese/barra solto. Uma palavra sozinha ("Liberalóide.") nunca cai aqui."""
        if not self.dic.ok:
            return False
        toks = re.findall(r"[^\W\d_]+", fala)
        letras = sum(len(w) for w in toks)
        if not 2 <= len(toks) <= 3 or letras > 12:
            return False
        if re.search(r"[()\[\]{}|<>]", fala) and fala.count("(") != fala.count(")"):
            return True
        # ruim: palavra que nao existe (nome com Maiuscula no meio, "Dezão", vale) ou consoante solta.
        # Precisa de uma ruim com 3+ letras: "Ná-ã!" e "T á?" (interjeicao/OCR curto) ficam
        def ruim(i, w):
            if len(w) == 1:
                return w.lower() not in "aeoéàáêôóíu"
            return not self.dic.freq.get(w.lower()) and not (i > 0 and w[:1].isupper())
        ruins = [w for i, w in enumerate(toks) if ruim(i, w)]
        return any(len(w) >= 3 for w in ruins) and sum(len(w) for w in ruins) >= 0.5 * letras

    def _objetivo_sozinho(self, fala, agora):
        """Frase com verbo de objetivo ("Faça sua jogada.") que foi lida SOZINHA e sem nome nos
        ultimos 3 s: e o objetivo da missao, nao fala de quem estava na legenda."""
        from .tela import _VERBOS_OBJETIVO
        p = re.sub(r"[^\wÀ-ÿ-]", "", (fala.split() or [""])[0]).lower()
        if (p not in _VERBOS_OBJETIVO and p.split("-")[0] not in _VERBOS_OBJETIVO) or fala.rstrip().endswith(("?", "!")):
            return False
        a = normalizar(fala)
        hist = [(n, normalizar(tx)) for n, tt, tx in getattr(self, "_nomes_hist", ()) if agora - tt <= 3.0]
        sozinho = any(not n and semelhanca(tx, a) >= 0.8 for n, tx in hist)
        # lida COM nome comecando por ela ("Lucia: Espere aí.") -> e fala de verdade (o nome so piscou)
        com_dono = any(n and tx.startswith(a[:14]) for n, tx in hist)
        return sozinho and not com_dono

    def _eh_objetivo(self, fala):
        """Video em que quase toda fala vem com "Nome:" (filme do RDR2): uma legenda SEM nome que
        comeca com verbo de objetivo ("Ajude o Charles e o Bill", "Fuja pelo buraco...", "Entre em
        cobertura perto do Tio") e o objetivo da missao, nao fala (15/11)."""
        from .tela import _VERBOS_OBJETIVO
        recentes = list(getattr(self, "_com_nome", None) or [])   # (objetivos nao entram nela)
        if not recentes or len(recentes) < 3:
            # logo ao abrir o programa ainda nao ha historico: vale o perfil do video (muitos
            # personagens com nome que ja falaram bastante = legenda com "Nome:")
            pers = (self.perfil.personagens if getattr(self, "perfil", None) else {}) or {}
            com_nome = sum(1 for f in pers.values() if f.get("falas", 0) >= 3 and not f.get("anonimo"))
            if com_nome < 5 or (recentes and sum(recentes) < len(recentes)):
                return False
        elif sum(recentes) < 0.6 * len(recentes):
            return False
        p = re.sub(r"[^\wÀ-ÿ-]", "", (fala.split() or [""])[0]).lower()
        # "Aproxime- do ladrão" (o OCR comeu o "se"): vale o verbo antes do hifen
        return ((p in _VERBOS_OBJETIVO or p.split("-")[0] in _VERBOS_OBJETIVO)
                and not fala.rstrip().endswith(("?", "!")))

    def _pagina_sem_video(self):
        """Navegador na frente mostrando a pagina inicial/lista do YouTube: o titulo da janela e so
        "YouTube" (num video aberto e "<titulo do video> - YouTube")."""
        if self.na_sala() or (getattr(self, "exe_frente", "") or "").lower() not in NAVEGADORES:
            return False
        t = re.sub(r"^\(\d+\)\s*", "", getattr(self, "titulo_frente", "") or "").strip()
        t = re.sub(r"\s+-\s+(Google Chrome|Microsoft.? Edge|Mozilla Firefox|Opera|Brave)$", "", t)
        # a pagina "Conferir falas" (nucleo/suspeitas.py) mostra as legendas: eram lidas e faladas de novo
        return t in ("Conferir falas", "YouTube", "Inscrições - YouTube", "Assinaturas - YouTube", "Histórico - YouTube")

    def _nao_li(self, motivo):
        """Registra POR QUE nao leu a legenda (so quando o motivo muda): sem isso, "0 leituras"
        nao dizia nada (15/11: ficou minutos sem ler e o registro so dizia "lendo")."""
        if motivo != getattr(self, "_ult_nao_li", None):
            self._ult_nao_li = motivo
            diag.ev("nao_li" if motivo else "voltou_a_ler", motivo=motivo)

    def _da_janela_da_frente(self, reg):
        """O que aparece no meio e nos cantos de baixo da area e mesmo da janela da frente?"""
        if self.na_sala():
            return True
        try:
            import win32gui
            ass = self.video.assinatura
            if not ass:
                return True
            hfrente = ass[0]
            x0, y0 = reg["left"] + 4, reg["top"] + 4
            x1, y1 = reg["left"] + reg["width"] - 5, reg["top"] + reg["height"] - 5
            for px, py in (((x0 + x1) // 2, (y0 + y1) // 2), (x0, y1), (x1, y1)):
                if win32gui.GetAncestor(win32gui.WindowFromPoint((int(px), int(py))), 2) != hfrente:
                    return False
            return True
        except Exception:
            return True

    def _cor_sem_nome(self, falantes, bloco, img_cor, esc):
        """O OCR leu ":" como "." ("Pessoa desconhecida. Ah, é? Como assim?"): a linha chega sem nome aqui (ele so e
        achado depois) e a cor nao era guardada; a fala do Jason saia em voz de figurante (28/12)."""
        from .tela import cor_do_nome
        if len(falantes or ()) != 1 or falantes[0][0] or not bloco:
            return
        padrao = r"^\W{0,3}([Pp]essoas?\s\W?[^\W\d_]{2,14})\W{0,2}\s+(?=[A-ZÀ-Ý])"
        m, m_t = re.match(padrao, bloco[0][0]), re.match(padrao, falantes[0][1])
        if not m or not m_t:
            return
        try:
            h = cor_do_nome(img_cor, bloco[0], esc)
        except Exception:
            h = None
        if h is not None:
            self._cores_lidas = getattr(self, "_cores_lidas", None) or collections.deque(maxlen=80)
            nome = _papel_canonico(re.sub(r"\s\W", " ", m.group(1)[:1].upper() + m.group(1)[1:].lower()))
            self._cores_lidas.append((time.time(), nome, h, falantes[0][1][m_t.end():]))

    def _separar_por_cor(self, falantes, bloco, img_cor, esc):
        """Duas legendas EMPILHADAS com o mesmo nome generico ("Pessoa local" rosa + "Pessoa local"
        ciano, GTA 6 20/11) sao pessoas diferentes: o nome vira "Pessoa local (rosa)" / "(ciano)",
        cada uma com a sua voz. A cor de cada uma fica lembrada (+-20 graus de tom = mesma pessoa):
        quando ela aparece sozinha depois, continua com a mesma voz.
        -> falantes com os nomes trocados; self._nome_cor_unico = nome trocado se for 1 so."""
        from .tela import cor_do_nome, distancia_cor, nome_da_cor
        self._nome_cor_unico = None
        self._cor_sem_nome(falantes, bloco, img_cor, esc)
        if not falantes or not any(n and n.split()[0].lower() in _PAPEIS for n, _ in falantes):
            return falantes
        cores = []
        for l in bloco:
            try:
                h = cor_do_nome(img_cor, l, esc)
            except Exception:
                h = None
            if h is not None or re.match(r"^\W{0,3}[A-ZÀ-Ý][^:;]{1,28}?\s*[:;]\s", l[0]):
                cores.append(h)
        com_nome = [i for i, (n, _) in enumerate(falantes) if n]
        tons = {i: (cores[k] if k < len(cores) else None) for k, i in enumerate(com_nome)}
        self._cores_lidas = getattr(self, "_cores_lidas", None) or collections.deque(maxlen=80)
        for i, h in tons.items():
            if h is not None:
                self._cores_lidas.append((time.time(), falantes[i][0], h, falantes[i][1]))
        conhecidas = getattr(self, "_cores_nome", None)
        if conhecidas is None:
            conhecidas = self._cores_nome = {}          # nome base -> [(tom, rotulo)]
        bases = [n for n, _ in falantes if n]
        repetidos = {b for b in bases if bases.count(b) >= 2 and b.split()[0].lower() in _PAPEIS}
        saida, usados = [], set()           # rotulos ja dados NESTA leitura (nunca dois iguais)
        for i, (n, t) in enumerate(falantes):
            h = tons.get(i)
            if n and n.split()[0].lower() in _PAPEIS:
                lista = conhecidas.setdefault(n, [])
                achou = next((r for c, r in lista if h is not None and distancia_cor(c, h) <= 20
                              and (n, r) not in usados), None)
                if achou:
                    usados.add((n, achou))
                    n = f"{n} ({achou})"
                elif n in repetidos:
                    # pessoa nova numa cena empilhada: cria o rotulo pela cor (ou pela ordem, sem cor)
                    rot = nome_da_cor(h) if h is not None else "1"
                    k = len(lista) + 1
                    while any(r == rot for _, r in lista) or (n, rot) in usados:
                        k += 1
                        rot = f"{nome_da_cor(h)} {k}" if h is not None else str(k)
                    usados.add((n, rot))
                    if h is not None:
                        lista.append((h, rot))
                    diag.ev("nome_por_cor", nome=n, tom=h, rotulo=rot)
                    n = f"{n} ({rot})"
            saida.append((n, t))
        if len(saida) == 1 and saida[0][0] != falantes[0][0]:
            self._nome_cor_unico = saida[0][0]
        return saida

    def _cor_da_fala(self, base, fala, agora):
        """Cor (da paleta do jogo) do nome lido junto com esta fala, pela maioria das leituras, ou None."""
        from .tela import cor_da_paleta
        p0 = normalizar(base.split()[0])[:6]
        votos = collections.Counter(
            cor_da_paleta(h) for t, n, h, tx in getattr(self, "_cores_lidas", None) or ()
            if agora - t <= 6 and normalizar(n or "")[:6] == p0 and self._mesmo_texto(fala, tx))
        return votos.most_common(1)[0][0] if votos else None

    # GTA 6, comeco do jogo: Jason e Lucia ainda nao se conhecem e os dois saem como "Pessoa
    # desconhecida"; so a cor do nome diz quem e (tom medido nos prints do usuario, 26/12)
    _CORES_INICIO = ((300, "Jason"), (71, "Lucia"))

    def _marcar_nome_visto(self, nome, f):
        """O nome apareceu ESCRITO na legenda. Com os dois vistos, a regra das cores acaba. Fica na
        ficha: apagar o Jason ou a Lucia da lista de personagens liga a regra de novo (jogo novo)."""
        if nome in ("Jason", "Lucia") and f is not None and not f.get("nome_visto"):
            f["nome_visto"] = True
            diag.ev("inicio_nome_visto", nome=nome)
            self.perfil.salvar()

    def _recomeco_do_jogo(self, texto):
        """"Vice City, dois anos atrás." = o comeco do GTA 6 passando de novo (outro video, ou voltou): os dois ainda
        nao tem nome na legenda, e a regra das cores volta a valer ate os nomes aparecerem (27/12)."""
        # (ou uma fala que so existe nessa cena: quem volta o video para depois do titulo nao o ve)
        if not getattr(self, "elenco", None) or not re.search(
                r"vicecity.{0,3}doisanosatr|fazendocomocarrodaminhamae|voceeumadoidasabia|roubeipraminhamae"
                r"|vocenaodissequeeradasuamae|ocarronaoemeunarealeuroubei", normalizar(texto)):
            return
        fichas = [f for f in (self.elenco.ficha(n) for _, n in self._CORES_INICIO) if f and f.get("nome_visto")]
        for f in fichas:
            f["nome_visto"] = False
        if fichas:
            diag.ev("inicio_de_novo", texto=texto[:40])
            self.perfil.salvar()

    def _voto_da_escuta(self, voz, res, certo):
        """Pessoa separada pela COR do nome: a voz dela nao troca por uma fala so (a mesma pessoa saia em
        marcos_2 e livia_m_3, 27/12). -> None se `voz` nao e de uma cor; senao o sexo a usar (o de agora, ou o
        oposto quando a escuta discordou em 2+ falas e na maioria), e a vaga dela."""
        from .identidade import _sexo_da_categoria
        s = next((v for v in list(getattr(self, "_figs", {}).values()) if v.get("voz") == voz), None)
        if not s:
            return None
        atual = _sexo_da_categoria(s["categoria"])
        if certo:
            v = s.setdefault("votos", collections.Counter())
            v[res["sexo"]] += 1
            outro = "f" if atual == "m" else "m"
            if v[outro] >= 2 and v[outro] > v[atual]:
                return outro, s
        return atual, s

    def _protagonista_pela_cor(self, base, fala, nova, agora):
        """"Pessoa desconhecida" em lilas = Jason, em amarelo-limao = Lucia, ate os DOIS nomes terem
        aparecido na legenda (depois disso essas cores sao de figurantes). -> nome ou None."""
        from .tela import distancia_cor
        if not re.fullmatch(r"Pessoa desconhecida(?: \([^)]*\))?", base or "") or not self.elenco:
            return None
        self._recomeco_do_jogo(fala)
        if all((self.elenco.ficha(n) or {}).get("nome_visto") for _, n in self._CORES_INICIO):
            return None
        ult = getattr(self, "_ini_ult", None)
        if not nova and ult and ult[0] == base and agora - ult[2] <= 10:
            self._ini_ult = (base, ult[1], agora)      # mesma legenda: nao troca de voz no meio
            return ult[1]
        lidas = [(h, tx) for t, n, h, tx in list(getattr(self, "_cores_lidas", None) or ())
                 if agora - t <= 6 and (n or "").startswith("Pessoa desconhecida") and self._mesmo_texto(fala, tx)]
        # "Ok..." cabe dentro de muita frase: se ha leitura IGUAL, so ela vota
        iguais = [x for x in lidas if normalizar(x[1] or "") == normalizar(fala)]
        votos = collections.Counter(next((n for c, n in self._CORES_INICIO if distancia_cor(c, h) <= 15), None)
                                    for h, _ in iguais or lidas)
        alvo = votos.most_common(1)[0][0] if votos else None
        if alvo and not self.elenco.banco.do_personagem(alvo):
            alvo = None                                # sem a voz propria no banco: segue como figurante
        self._ini_ult = (base, alvo, agora)
        if alvo:
            self._ini_quem = (alvo, agora)
            diag.ev("inicio_pela_cor", quem=alvo, texto=fala[:40])
        else:
            diag.ev("inicio_sem_cor", texto=fala[:40], lidas=[h for h, _ in iguais or lidas][:6])
        return alvo

    def _protagonista_em_cinza(self, quem, agora):
        """Comeco do GTA 6: a resposta em CINZA vem sem nome e sem cor ("Pessoa desconhecida: Eles tão vindo?" /
        "Aguenta firme."). E sempre o OUTRO, e nao quem dos dois falou por ultimo, tambem embaixo de um terceiro:
        Lucia "Vai se foder." / Policial / "Ah, merda." e o Jason (o usuario confirmou) / Policial / "Idiota." e a
        Lucia. Saiam em voz de figurante (28/12). -> nome ou None."""
        ult = getattr(self, "_ini_quem", None)
        if (not re.fullmatch(r"Pessoa desconhecida(?: \([^)]*\))?", quem or "") or not self.elenco or not ult
                or agora - ult[1] > 15
                or all((self.elenco.ficha(n) or {}).get("nome_visto") for _, n in self._CORES_INICIO)):
            return None
        dono = (getattr(self, "_cinza_quem", None) or ("",))[0]
        alvo = next(n for _, n in self._CORES_INICIO if n != ult[0])
        if not self.elenco.banco.do_personagem(alvo):
            return None
        if not dono.startswith("Pessoa desconhecida"):
            self._ini_quem = (alvo, agora)          # a proxima resposta embaixo do Policial e do outro
        diag.ev("inicio_em_cinza", quem=alvo, dono=dono)
        return alvo

    def _voz_do_figurante(self, base, fala, f, nova, agora):
        """Nome generico ("Pessoa desconhecida", "Pessoa local"): cada COR de nome na cena e uma pessoa, com
        a sua voz (no GTA 6 a Lucia e sempre ciano, o Jason amarelo, e cada figurante tem a sua cor; medido
        em 3.500 quadros, 24/11). "Obrigada" / "Tô ansioso" dizem se ESTA pessoa e mulher ou homem. A voz nao
        muda dentro da mesma legenda. -> ficha da voz ({voz, tom, vel, categoria})."""
        from .identidade import _sexo_da_categoria, categoria_de, eh_generico, pistas_texto
        if not base or f.get("fixo") or not f.get("voz") or not eh_generico(base):
            return f
        ult = getattr(self, "_fig_ult", None)
        if not nova and ult and ult[0] == base and agora - ult[2] <= 10:
            self._fig_ult = (base, ult[1], agora)
            return ult[1]
        figs = self._figs = {k: v for k, v in getattr(self, "_figs", {}).items() if agora - v["t"] <= 180}
        cor = self._cor_da_fala(base, fala, agora)
        sexos = {p[1] for p in pistas_texto(fala) if p[0] == "s"}
        sx = sexos.pop() if len(sexos) == 1 else None
        s = figs.get((base, cor)) if cor else None
        cat = s["categoria"] if s else f["categoria"]
        if sx and sx != _sexo_da_categoria(cat):
            cat = categoria_de(sx, "adulto")
        if not s or s["categoria"] != cat:
            da_cena = [v for k, v in figs.items() if k[0] == base]
            if cat == f["categoria"] and (not cor or not any(v["voz"] == f["voz"] for v in da_cena)):
                s = {"voz": f["voz"], "tom": f.get("tom", 1.0), "vel": f.get("vel", 1.0)}
            else:
                v, tom, vel = self.elenco._voz_para(f"{base} {cor or sx}", cat,
                                                    ocupadas=[x["voz"] for x in figs.values()] + [f["voz"]])
                s = {"voz": v, "tom": tom, "vel": vel} if v else dict(f)
                diag.ev("figurante", base=base, cor=cor, categoria=cat, voz=s["voz"], texto=fala[:40])
            s["categoria"] = cat
        s["t"] = agora
        if cor:
            figs[(base, cor)] = s
        self._fig_ult = (base, s, agora)
        return s

    def _falar_empilhadas(self, agora):
        """Legendas de CIMA de um bloco empilhado (multidao, ver separar_falantes): cada uma na voz de
        quem fala. Ficam na tela enquanto as de baixo aparecem, entao: so fala o que leu igual em 2
        leituras (nao e sujeira do OCR) e so as frases que ainda nao foram ditas (nem por aqui, nem
        pelo leitor quando ela era a legenda de baixo). Figurante com alguem falando vai por baixo."""
        vistas = {k: v for k, v in getattr(self, "_emp_vistas", {}).items() if agora - v[0] < 20}
        self._emp_vistas = vistas
        ditas = getattr(self, "_emp_ditas", None)
        if ditas is None:
            ditas = self._emp_ditas = collections.deque(maxlen=60)

        def palavras(t):
            return {normalizar(w) for w in t.split() if len(normalizar(w)) >= 3}

        def ja_dita(fr):
            n, pf = normalizar(fr), palavras(fr)
            try:
                # (a thread da voz mexe nela ao mesmo tempo). Cada item tem (texto, palavras, instante,
                # quem, fim) desde 23/11: desempacotar 3 dava "too many values to unpack" e o passo
                # inteiro caia, perdendo a leitura (740 vezes no log ate 29/11)
                faladas = [tuple(r[:3]) for r in list(self.narr.recentes)]
            except RuntimeError:
                faladas = []
            recentes = [(n0, p0, t0) for n0, p0, t0 in ditas] + faladas
            # ...ou lida ha pouco como a legenda de BAIXO (o leitor cuida dela, na voz certa). No meio
            # da multidao o OCR juntava a linha de cima com a de baixo ("Pessoa local: Ãh, não, sério?
            # quero machucar ninguém" era da Lucia, 18/11)
            # (so a que ficou embaixo em 3+ leituras: uma leitura so nao foi falada pelo leitor e
            # apagava "Que bairro de merda" e "Ah! Tá, tá, só fica calma" no teste de 20/11)
            baixo = [(normalizar(tx), tx, t0) for tx, t0 in
                     zip(list(getattr(self, "ult_nomes_txt", [])), list(getattr(self, "ult_nomes_t", [])))
                     if tx and agora - t0 <= 4 and t0 < agora]
            for nb, tx, t0 in baixo:
                if sum(1 for nb2, _, _ in baixo if nb2 == nb or semelhanca(nb, nb2) >= 0.85) >= 3:
                    recentes.append((nb, palavras(tx), t0))
            for n0, p0, t0 in recentes:
                if agora - t0 > 25 or not n0:
                    continue
                if n == n0 or (min(len(n), len(n0)) >= 8 and (n in n0 or n0 in n)):
                    return True
                if min(len(n), len(n0)) >= 6 and semelhanca(n, n0) >= 0.75:
                    return True
                # mesma frase lida com lixo do OCR ("AAn, não, sério? quero machucar ninguém." era
                # "Olha, não quero machucar ninguém.", ja dita quando era a legenda de baixo)
                if len(pf) >= 2 and len(pf & set(p0)) >= 0.6 * len(pf):
                    return True
            return False

        for nome_e, txt in self._empilhadas:
            n = normalizar(txt)
            if len(n) < 4:
                continue
            chave = next((k for k in vistas if semelhanca(k, n) >= 0.75), n)
            v = vistas.setdefault(chave, [agora, collections.Counter(), nome_e, txt, False])
            v[1][txt] += 1
            if nome_e:
                v[2] = nome_e
            # fica com a leitura que mais se repetiu (o OCR erra cada vez num lugar diferente)
            v[3] = max(v[1], key=lambda x: (v[1][x], Leitor._nota(x)))
            if sum(v[1].values()) < 2 or v[4]:
                continue
            if (n == getattr(self, "_cinza_n", None) and agora - v[0] < 0.6
                    and (getattr(self, "_ult_fala", None) or ("", "", 0))[2] < v[0] - 0.3):
                continue                   # a resposta em cinza vem DEPOIS da fala de cima (27/12)
            v[4] = True
            # a legenda INTEIRA acabou de ser dita e so subiu na tela: "Ah." e "Nada." de "O que? Ah. Nada. Acidente
            # de barbear." sao curtas demais para o ja_dita e saiam de novo, segurando os outros (27/12)
            n_v = normalizar(v[3])
            try:
                ja = [r[0] for r in list(self.narr.recentes) if agora - r[2] <= 12]
            except RuntimeError:
                ja = []
            if len(n_v) >= 12 and any(semelhanca(n_v, normalizar(x)) >= 0.85 for x in ja if x):
                continue
            frases = [fr for fr in dividir_frases(v[3]) if len(normalizar(fr)) >= 2 and not ja_dita(fr)]
            # so o FINAL do que ela acabou de dizer, com a mesma pontuacao, lido quando a legenda some: "Mas moça..."
            # e depois "moça..." (27/12). "Moça!" em seguida e outra fala
            fins = [x for x in getattr(self, "_emp_fins", []) if agora - x[2] <= 6]
            fim_de = lambda a: (a.split(), re.search(r"\W*$", a.strip()).group())
            antes_f = len(frases)
            frases = [fr for fr in frases if not any(
                q == v[2] and len(fr.split()) < len(x.split()) and fim_de(fr)[1] == fim_de(x)[1]
                and [normalizar(w) for w in fr.split()] == [normalizar(w) for w in x.split()][-len(fr.split()):]
                for q, x, _ in fins)]
            if antes_f and not frases:
                vistas.pop(chave, None)            # esquece o pedaco: "Moça!" (igual sem a pontuacao) ainda pode vir
            self._emp_fins = fins + [(v[2], fr, agora) for fr in frases]
            for fr in frases:
                ditas.append((normalizar(fr), palavras(fr), agora))
            if not frases:
                continue
            quem = self._nome_canonico(v[2]) if v[2] else ""
            if not quem:
                ant = getattr(self, "_ult_fala", None)
                quem = ant[0] if ant and ant[0] and agora - ant[2] < 6 else ""
            if n == getattr(self, "_cinza_n", None):
                prot = self._protagonista_em_cinza(quem, agora)
            else:
                prot = self._protagonista_pela_cor(quem, " ".join(frases), True, agora)
            if prot:
                quem = prot
            fig = eh_figurante(quem)
            # por baixo so se quem esta falando agora for OUTRA pessoa (a mesma falaria duas vezes junto)
            fundo = fig and self.narr.ocupado() and quem != getattr(self, "_quem_principal", None)
            diag.ev("legenda_empilhada", quem=quem, texto=" ".join(frases)[:80], figurante=fig, fundo=fundo)
            if quem and self.elenco:
                f = self.elenco.observar(quem, " ".join(frases))
                if not prot:
                    self._marcar_nome_visto(quem, f)
                f = self._voz_do_figurante(quem, " ".join(frases), f, True, agora)
                for i, fr in enumerate(frases):
                    self.narr.falar(fr, f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), quem=quem,
                                    categoria=f["categoria"], nova=i == 0, visto=v[0], figurante=fig, fundo=fundo)
                if not fundo:
                    self._quem_principal = quem
                self.emitir("personagens", self.personagens())
            else:
                for i, fr in enumerate(frases):
                    self.narr.falar(fr, "narrador", quem="", categoria="narrador", nova=i == 0, visto=v[0])

    def _nome_na_fala(self, fala):
        """Ultima rede antes de falar: nome de personagem CONHECIDO que sobrou no comeco da fala
        (video pequeno): "susan; eu vou...", "lilly: Obrigada", "A: thur: Tá, vamos lá.",
        "Arthur agente matou..." (este so se o Arthur acabou de ser lido como quem fala).
        -> (nome, fala sem o nome) ou ("", fala)"""
        # resto de um nome cortado pelo OCR ("Luc|ia: Só água.", "lá: Vai na minha...", "s: Porra, ele
        # tá..."): 1-3 letras minusculas + ":" no comeco nunca sao fala (eram faladas, GTA 6 18/11).
        # Consoante solta antes de uma Maiuscula tambem e sujeira ("s Não, não, tá de boa.")
        fala = re.sub(r"^\W{0,2}[a-zà-ÿ]{1,3}[.;,'\"]?\s*:\s+(?=\S)", "", fala)      # ("sor.: Me manda", 23/11)
        fala = re.sub(r"^\W{0,2}[^\W\d_]\s[a-zà-ÿ]{1,2}\s*:\s+(?=\S)", "", fala)       # "I s: Vem com a gente." (27/12)
        fala = re.sub(r"^[bcdfghjklmnpqrstvwxz]\s+(?=[A-ZÀ-Ý])", "", fala)
        if not self.perfil or not self.perfil.personagens or self._disse_nome(fala, time.time()):
            return "", fala
        conhecidos = self.perfil.personagens

        def canonico(bruto):
            from .tela import consertar_prefixo
            b = consertar_prefixo((bruto.strip() + ": x",))[0].split(":")[0].strip()
            b = b[:1].upper() + b[1:]
            if re.match(r"^[lI|]", bruto.strip()) and len(b) >= 4:
                b2 = "T" + b[1:]                      # "lilly" -> "Tilly"
                if b2 in conhecidos:
                    return b2
            c = self._nome_canonico(b)
            # ...ou o nome que acabou de ser lido (personagem novo ainda sem ficha: "Freguês 6")
            return c if (c in conhecidos or c in self.ult_nomes) else ""

        # sujeira antes do nome: "B: Freguês 6: São os Saqueadores..." (15/11)
        fala = re.sub(r"^\W{0,3}\S{1,3}:\s+(?=[A-ZÀ-Ý][^:]{2,25}:\s)", "", fala)

        m = re.match(r"^\W{0,3}(\S{1,3}:\s?\S{2,12}|[^\s:;]{3,20}(?:\s(?:[A-ZÀ-Ý][^\s:;]{1,15}|\d{1,2}))?)\s*[:;]\s+(\S.*)$", fala)
        if m:
            nome = canonico(m.group(1).replace(": ", "").replace(":", ""))
            if nome:
                diag.ev("nome_na_fala", lido=m.group(1), nome=nome)
                return nome, m.group(2)
        # nome conhecido picotado em pedacos pelo OCR antes do ":" ("Pés s a l cal: Mas que merda?"
        # = Pessoa local, 22/11: o narrador falou o nome junto)
        m = re.match(r"^\W{0,2}((?:[^\s:;]{1,12}\s){1,5}[^\s:;]{1,12})\s*:\s+(\S.*)$", fala)
        if m and 6 <= len(normalizar(m.group(1))) <= 22:
            p = normalizar(m.group(1))
            notas = sorted(((semelhanca(p, normalizar(k)), k) for k in conhecidos), reverse=True)
            if notas and notas[0][0] >= 0.8 and (len(notas) == 1 or notas[0][0] - notas[1][0] >= 0.1):
                diag.ev("nome_na_fala", lido=m.group(1), nome=notas[0][1])
                return notas[0][1], m.group(2)
        # "Jason Você dormiu bem?", "Lucia Pessoas que não...", "Pessoa local Que porra...": o OCR
        # comeu o ":" de um personagem JA CONHECIDO e a fala segue com uma palavra comum em
        # Maiuscula (GTA 6 22/11: falava o nome e saia na voz do narrador). "Jason Duval." nao
        # separa: "Duval" nao e palavra comum do portugues.
        m = re.match(r"^\W{0,2}([A-ZÀ-Ý][a-zà-ÿ]{2,15}(?:\s[a-zà-ÿ]{3,12}|\s\d{1,2})?)([.,]?)\s+([A-ZÀ-Ý][a-zà-ÿ]*)(.*)$", fala)
        if m and m.group(2) == "," and " " not in m.group(1):
            m = None                       # "Lucia, Você..." chama a Lucia; "Pessoa local, Toma juízo" nao
        if m and self.dic.ok:
            nome = self._nome_canonico(m.group(1))
            # "Luci Bom, ouvi falar..." (nome cortado de quem falou no ultimo minuto, 24/11)
            p = normalizar(m.group(1))
            if nome not in conhecidos or normalizar(nome) != p:
                cort = [k for k in conhecidos if len(p) >= 4 and len(p) >= len(normalizar(k)) - 2
                        and normalizar(k).startswith(p) and self.dic.freq.get(m.group(1).lower(), 0) < 1000
                        and time.time() - getattr(self, "_falou_t", {}).get(normalizar(k), 0) <= 60]
                if len(cort) == 1 and self.dic.freq.get(m.group(3).lower(), 0) >= 50000:
                    diag.ev("nome_na_fala", lido=m.group(1), nome=cort[0])
                    return cort[0], (m.group(3) + m.group(4)).strip()
            if (nome in conhecidos and normalizar(nome) == normalizar(m.group(1))
                    and self.dic.freq.get(m.group(3).lower(), 0)               # palavra comum, nao sobrenome
                    >= (1000 if " " in nome else 50000)):
                diag.ev("nome_na_fala", lido=m.group(1), nome=nome)
                return nome, (m.group(3) + m.group(4)).strip()
        m = re.match(r"^([A-ZÀ-Ý][a-zà-ÿ]{2,15})\s+([a-zà-ÿ].*)$", fala)
        if m and m.group(1) in conhecidos:
            agora = time.time()
            if any(n == m.group(1) and agora - tt <= 1.5 for n, tt in zip(self.ult_nomes, self.ult_nomes_t)):
                diag.ev("nome_na_fala", lido=m.group(1), nome=m.group(1))
                return m.group(1), m.group(2)
        return "", fala

    def _exe_do_som(self):
        """Programa cujo som e abafado: o jogo escolhido ou, no modo tela/video, a janela da frente."""
        if self.na_sala():
            return ""          # quem abaixa o PS5 e a propria sala (Abafador.sala_cb)
        e = (self.jan.exe or "").lower()
        if e.endswith(".exe"):
            return e
        return self.exe_frente

    def _pid_do_som(self):
        """Processo cujo som e ouvido (voz original): a janela do jogo ou, no modo tela/video, a da frente."""
        if self.na_sala():
            return -1          # o som do PS5 chega pela sala (Gravador.empurrar)
        try:
            e = (self.jan.exe or "").lower()
            if e.endswith(".exe") and self.jan.raiz:
                import win32process
                return win32process.GetWindowThreadProcessId(self.jan.raiz)[1]
        except Exception:
            pass
        return self.pid_frente

    def _previa(self, texto, nome):
        """1a leitura de uma legenda nova: ja pede a voz online das frases completas, nas vozes que
        ela pode ter (o leitor ainda vai esperar ~0,2 s para confirmar o texto). Quando a fala sair
        igual, o som ja esta chegando (~0,2 s a menos de atraso)."""
        if not texto or not self.elenco:
            return
        try:
            from .leitor import dividir_frases, hesitacao
            completas = [f for f in dividir_frases(texto)
                         if f.rstrip("\"')")[-1:] in ".!?…" and len(normalizar(f)) >= 3]
            if not completas:
                return
            quem = self._nome_canonico(nome) if nome else ""
            f = self.elenco.ficha(quem) if quem else None
            voz, tom, vel, cat = ((f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), f.get("categoria") or "")
                                  if f and f.get("voz") else ("narrador", 1.0, 1.0, "narrador" if not quem else ""))
            if self.cfg.get("frases_juntas", True):
                # a voz gera as frases da legenda JUNTAS: pede o mesmo texto que vai ser falado
                # (legenda inteira na tela = todas completas, a fala sai com elas juntas)
                completas = [" ".join(completas)]
            for fr in completas[:3]:
                self.narr.previa(fr, voz, tom, vel, quem if f else "", cat)
        except Exception as e:
            diag.ev("previa_erro", erro=repr(e)[:160])

    def _candidatas_voz(self, texto, voz, tom, vel, quem, cat):
        """Vozes que esta fala PODE ter, antes da escuta decidir: a voz da ficha e, se for fala sem
        nome, tambem a do "Homem (pela voz)" e a da "Mulher (pela voz)". O narrador ja as pede
        a voz da Microsoft enquanto a escuta ouve (a espera da escuta deixa de somar no atraso)."""
        if not self.elenco or not self.perfil or not (cat == "narrador" or not quem):
            return [(voz, tom, vel)]
        # fala sem nome: a voz da ULTIMA decisao primeiro, depois a do outro sexo. A do narrador so
        # entra se a ultima foi narrador (menos pedidos: com 3 vozes x 3 tentativas a Microsoft
        # parou de responder por 20 s, 14/11)
        pers = self.perfil.personagens
        ult = getattr(self, "_ult_anonimo", "Homem (pela voz)")
        out = []
        if ult == "narrador":
            out.append((voz, tom, vel))
        for nome in sorted(("Homem (pela voz)", "Mulher (pela voz)"), key=lambda n: n != ult):
            f = pers.get(nome)
            if f and f.get("voz"):
                out.append((f["voz"], f.get("tom", 1.0), f.get("vel", 1.0)))
        return out[:2] or [(voz, tom, vel)]

    def _resolver_voz(self, pag, texto, voz, tom, vel, quem, cat, visto):
        """Chamado pelo narrador logo antes de gerar cada fala: ouve a voz original do jogo.
        - fala SEM nome (legenda): se a voz for claramente de homem/mulher/crianca, usa a ficha
          "Homem (pela voz)" etc. em vez do narrador;
        - personagem com nome ainda novo: soma a voz na ficha antes de falar (escolhe a voz certa ja
          na 1a fala); depois disso so ouve em segundo plano, para confirmar."""
        esc = self.escuta
        if not esc or not esc.ativa or not self.cfg.get("escuta", True) or not self.elenco:
            return None
        if cat == "tela":
            return None           # texto do celular/carta: sempre o narrador (nao e quem fala no jogo)
        if pag in self._voz_pag:
            return self._voz_pag[pag]
        if pag in getattr(self, "_oposto", {}) and (cat == "narrador" or not quem):
            r = self._voz_oposta(pag)
            if r:
                self._voz_pag[pag] = r
                diag.ev("escuta_fala", texto=texto[:60], quem="", decisao=r[3] + " (2a pessoa do dialogo)")
                return r
        if len(self._voz_pag) > 50:
            for k in sorted(self._voz_pag)[:25]:
                self._voz_pag.pop(k, None)
        espera = float(self.cfg.get("escuta_espera_s", 1.0))
        r = None
        if cat == "narrador" or not quem:
            res = esc.ouvir(visto, esperar=max(0.0, visto + espera - time.time()))
            extra = float(self.cfg.get("escuta_extra_s", 0.6))
            if not res["sexo"] and res.get("rms", 0) > 0.005 and res.get("voz_s", 0) < 0.3 and extra > 0:
                # ouviu pouca voz ainda (a fala original comecou depois da legenda): escuta mais um
                # pouco antes de cair na voz do narrador (15/11: 79 falas sem decisao no trailer)
                res2 = esc.ouvir(visto, esperar=max(0.0, visto + espera + extra - time.time()))
                if res2["sexo"]:
                    res2["extra"] = True
                    res = res2
            decisao = None
            if res["sexo"] and (res.get("cedo") or res["certeza"] >= float(self.cfg.get("escuta_certeza", 0.35))):
                from .identidade import categoria_de
                categoria = categoria_de(res["sexo"], "crianca" if res["crianca"] >= 0.6 else "adulto")
                nome, f = self.elenco.anonimo(categoria, res.get("f0"))
                self._ult_anonimo = nome
                r = (f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), nome, f["categoria"])
                decisao = nome
            if not decisao:
                # a escuta nao decidiu: o TEXTO pode dizer quem fala ("Eu tava ocupada." -> mulher;
                # 15/11 saiu na voz do Jason)
                from .identidade import categoria_de, pistas_texto
                sexos = {p[1] for p in pistas_texto(texto) if p[0] == "s"}
                if len(sexos) == 1:
                    nome, f = self.elenco.anonimo(categoria_de(sexos.pop(), "adulto"))
                    self._ult_anonimo = nome
                    r = (f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), nome, f["categoria"])
                    decisao = nome + " (pelo texto)"
            if (not decisao and res.get("sexo") and res.get("certeza", 0) >= float(self.cfg.get("escuta_palpite", 0.2))
                    and abs(res.get("p_m", 0.5) - 0.5) >= 0.2):
                # a escuta nao teve certeza, mas PENDE claramente para um lado: melhor que a voz
                # padrao (15/11: "Lantejoulas?", "Gustavo, essa é a Lucia." pendiam p/ mulher e
                # saiam na voz do Jason; os palpites de 0,2+ conferidos batiam com quem falava)
                nome, f = self.elenco.anonimo(categoria_de(res["sexo"], "crianca" if res.get("crianca", 0) >= 0.6 else "adulto"))
                self._ult_anonimo = nome
                r = (f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), nome, f["categoria"])
                decisao = nome + " (palpite da voz)"
            if not decisao and self.cfg.get("voz_unica") == "dupla":
                # chamou o OUTRO pelo nome: "Jay, segura aí!" -> quem fala e a Lucia; "..., Lu!" -> Jason
                # (15/11: cena de tiroteio, a escuta nao ouvia a voz no meio do barulho)
                sx = self._sexo_de_quem_e_chamado(texto)
                if sx:
                    nome, f = self.elenco.anonimo(categoria_de("f" if sx == "m" else "m", "adulto"))
                    self._ult_anonimo = nome
                    r = (f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), nome, f["categoria"])
                    decisao = nome + " (chamou o outro pelo nome)"
            if not decisao:
                self._ult_anonimo = "narrador"
            diag.ev("escuta_fala", texto=texto[:60], quem="", decisao=decisao, **res)
        elif quem and quem.split()[0].lower() in _PAPEIS and not (self.elenco.ficha(quem) or {}).get("fixo"):
            # NOME GENERICO ("Pessoa desconhecida", "Policial", "Atendente"): gente diferente com o mesmo
            # nome, homem E mulher (GTA 6, 20/11). Ouve TODA fala: voz do sexo oposto ao da ficha vai
            # para "Pessoa desconhecida (mulher)" / "(homem)", cada uma com a sua voz.
            from .identidade import _sexo_da_categoria, categoria_de
            f = self.elenco.ficha(quem) or {}
            res = esc.ouvir(visto, esperar=max(0.0, visto + espera - time.time()))
            certo = res.get("sexo") and res.get("certeza", 0) >= float(self.cfg.get("escuta_certeza", 0.35))
            vaga = self._voto_da_escuta(voz, res, certo)
            if vaga and vaga[0] == _sexo_da_categoria(vaga[1]["categoria"]):
                if f and f.get("ouvidas", 0) < 6 and voz == f.get("voz"):
                    self.elenco.ouvir(quem, res)
                r = (voz, tom, vel, quem, cat)
                diag.ev("escuta_fala", texto=texto[:60], quem=quem, decisao="a voz da cor", **res)
            elif vaga:
                cat_v = categoria_de(vaga[0], "adulto")
                v2, tom2, vel2 = self.elenco._voz_para(f"{quem} {voz}", cat_v, ocupadas=[
                    x["voz"] for x in list(self._figs.values())])
                if v2:
                    vaga[1].update(voz=v2, tom=tom2, vel=vel2, categoria=cat_v)
                    r = (v2, tom2, vel2, quem, cat_v)
                else:
                    r = (voz, tom, vel, quem, cat)
                diag.ev("escuta_fala", texto=texto[:60], quem=quem, decisao=f"cor trocou para {v2}", **res)
            elif certo and f.get("categoria") and res["sexo"] != _sexo_da_categoria(f["categoria"]):
                cat_v = categoria_de(res["sexo"], "crianca" if res.get("crianca", 0) >= 0.6 else "adulto")
                nome_v, fv = self.elenco.variante(quem, cat_v, res.get("f0"))
                r = (fv["voz"], fv.get("tom", 1.0), fv.get("vel", 1.0), nome_v, fv["categoria"])
                diag.ev("escuta_fala", texto=texto[:60], quem=quem, decisao=nome_v, **res)
            else:
                if f and f.get("ouvidas", 0) < 6:
                    f = self.elenco.ouvir(quem, res) or f
                if f:
                    r = (f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), quem, f["categoria"])
                diag.ev("escuta_fala", texto=texto[:60], quem=quem, decisao=f.get("categoria"), **res)
        else:
            f = self.elenco.ficha(quem)
            if f and not f.get("fixo") and not f.get("anonimo") and f.get("ouvidas", 0) < 6:
                if f.get("falas", 0) <= 2:
                    res = esc.ouvir(visto, esperar=max(0.0, visto + espera - time.time()))
                    f = self.elenco.ouvir(quem, res) or f
                    r = (f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), quem, f["categoria"])
                    diag.ev("escuta_fala", texto=texto[:60], quem=quem, decisao=f["categoria"], **res)
                else:
                    def depois():
                        time.sleep(max(0.0, visto + 3.0 - time.time()))
                        res2 = esc.ouvir(visto, ate=visto + 3.0)
                        diag.ev("escuta_fala", texto=texto[:60], quem=quem, decisao="(fundo)", **res2)
                        self.elenco.ouvir(quem, res2)
                    threading.Thread(target=depois, daemon=True).start()
        self._voz_pag[pag] = r
        if r:
            self.emitir("personagens", self.personagens())
        return r

    _RE_DIALOGO = re.compile(r"^\s*[-–—]\s*(\S.*?[.!?…]\"?)\s+[-–—]\s*(\S.+)$")

    def _separar_dialogo(self, falas):
        """Legenda com DUAS pessoas ("- Isso. - E você é o motorista?"): vira duas falas, a 2a com a
        voz oposta a da 1a (antes saia tudo numa voz so, 15/11)."""
        for fala, nova, visto in falas:
            m = self._RE_DIALOGO.match(fala)
            if not m or self.nome_pagina and not nova:
                yield fala, nova, visto
                continue
            diag.ev("dialogo_separado", a=m.group(1)[:40], b=m.group(2)[:40])
            self._parte1, self._parte1_pag = True, None
            yield m.group(1), True, visto
            self._parte1 = False
            self._parte2_de = self._parte1_pag
            yield m.group(2), True, visto + 0.3
            self._parte2_de = None

    def _voz_oposta(self, pag):
        """Voz da 2a pessoa de uma legenda "- A. - B.": o sexo oposto ao da 1a, se a 1a foi decidida."""
        r1 = self._voz_pag.get(getattr(self, "_oposto", {}).get(pag))
        if not r1:
            return None
        oposto = {"homem": "mulher", "mulher": "homem", "menino": "menina", "menina": "menino",
                  "idoso": "idosa", "idosa": "idoso"}.get(r1[4])
        if not oposto:
            return None
        nome, f = self.elenco.anonimo(oposto)
        return (f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), nome, f["categoria"])

    @staticmethod
    def _sexo_de_quem_e_chamado(texto):
        """Modo "Lucia + Jason": a fala chama a Lucia ou o Jason pelo nome/apelido ("Jay, ...",
        "..., Lu!", "Você é profissional, Lucia, hein?") -> sexo de quem e CHAMADO, senao None."""
        from .identidade import nomes_proprios
        nomes = nomes_proprios()
        achados = set()
        for m in re.finditer(r"(?:^|[,.!?…]\s*)([A-ZÀ-Ý][a-zà-ÿ]{1,9})\s*(?=[,!?.…]|$)", texto.strip()):
            alvo = m.group(1).lower()
            for vid, sx in (("lucia", "f"), ("jason", "m")):
                if alvo[:2] == vid[:2] and nomes.get(alvo, sx) == sx and (vid.startswith(alvo) or alvo in nomes):
                    achados.add(sx)
        return achados.pop() if len(achados) == 1 else None

    def _nomes_no_texto(self, fala):
        """Nome de personagem conhecido que perdeu a 1a letra no OCR: "Siga o utch." -> "Siga o Dutch."
        So troca palavra que NAO existe e e exatamente o nome sem a inicial (4+ letras)."""
        if not self.perfil or not self.perfil.personagens:
            return fala
        sem_inicial = {}
        for n in self.perfil.personagens:
            if " " not in n and len(n) >= 5:
                sem_inicial.setdefault(n[1:].lower(), set()).add(n)

        def troca(m):
            w = m.group(0)
            cands = sem_inicial.get(w.lower())
            if not cands or len(cands) != 1 or (self.dic.ok and self.dic.conhece(w.lower())):
                return w
            certo = next(iter(cands))
            diag.ev("nome_no_texto", lido=w, virou=certo)
            return certo
        return re.sub(r"(?<![\wÀ-ÿ])[a-zà-ÿ]{4,}(?![\wÀ-ÿ])", troca, fala)

    def _nome_sem_dois_pontos(self, texto):
        """ "Aflhur E eles?": o OCR comeu os ':' e estragou o nome. Se a 1a palavra nao existe no
        portugues, e parecida com um personagem JA CONHECIDO e a frase segue com Maiuscula, e ele."""
        ps = texto.split(maxsplit=1)
        if len(ps) < 2 or not self.perfil or not self.perfil.personagens:
            return "", texto
        bruto, resto = ps[0], ps[1]
        if not resto[:1].isupper():
            return "", texto
        # "Aê! Cracudos!": exclamacao/pergunta no fim da 1a palavra e fala, nao nome sem ':'
        if bruto.rstrip("\"')")[-1:] in ("!", "?", "…") or len(re.sub(r"[^\wÀ-ÿ]", "", bruto)) < 3:
            return "", texto
        # "Arthur. Pois é.": nome CERTO com "." no lugar de ":" -> so se a mesma legenda acabou de
        # ser lida com esse nome (senao e alguem chamando o Arthur: "Arthur. Vem cá.")
        if bruto.endswith((".", ",")) and bruto[:-1] in self.perfil.personagens:
            agora = time.time()
            if any(n == bruto[:-1] and agora - tt <= 1.5 for n, tt in zip(self.ult_nomes, self.ult_nomes_t)):
                diag.ev("nome_com_ponto", nome=bruto[:-1])
                return bruto[:-1], resto
            return "", texto
        # comeco estragado ("l)tltchl O Hosea...": "l)" e "D" e o "l" do fim era o ":")
        from .tela import consertar_prefixo
        p0 = consertar_prefixo((bruto.rstrip(".,;:í(") + ": x",))[0].split(":")[0].strip()
        if len(p0) < 3 or not p0[:1].isupper():
            return "", texto
        tentativas = [p0] + ([p0[:-1]] if len(p0) > 4 and p0[-1] in "lI|1" else [])
        for t in tentativas:
            if self.dic.ok and self.dic.conhece(t.lower()):
                return "", texto
            cand = self._nome_canonico(t)
            if cand in self.perfil.personagens and cand.lower() != t.lower():
                diag.ev("nome_sem_dois_pontos", lido=bruto, virou=cand)
                return cand, resto
        return "", texto

    def _ler(self, sct, area):
        """-> (texto, nome) da caixa de dialogo agora."""
        reg = regiao_em_tela(area, self.perfil.regiao)
        if not self.jan.a_vista(reg):
            return None, None
        img = capturar(sct, reg)
        linhas = [l for l in ocr_linhas(img) if len(re.findall(r"[^\W_]", l[0])) >= 2]
        if not linhas:
            return "", ""
        nome, corpo = separar_nome(em_ordem(linhas), self.perfil.dados.get("zona_nome"), img.size)
        texto = limpar(" ".join(l[0] for l in corpo))
        if not texto:
            return "", nome
        if self.dic.ok and self.dic.desconhecidas(self.dic.consertar(texto)):
            alt_l = [l for l in ocr_linhas(suavizar(img)) if len(re.findall(r"[^\W_]", l[0])) >= 2]
            if alt_l:
                _, corpo2 = separar_nome(em_ordem(alt_l), self.perfil.dados.get("zona_nome"), img.size)
                alt = limpar(" ".join(l[0] for l in corpo2))
                if alt:
                    texto = self.dic.fundir(texto, alt)
        if self.dic.ok:
            texto = self.dic.consertar(texto)
        if len(texto.split()) < 2 and texto[-1:] not in FIM:
            return "", nome        # palavra solta sem pontuacao = botao/menu
        return texto, nome

    def _salvar_quadro(self, texto):
        """Guarda o recorte da legenda lida (diagnostico\\quadros) para conferir o OCR depois."""
        try:
            import os
            from .diagnostico import PASTA
            img, (x0, y0, x1, y1) = self._quadro
            pasta = os.path.join(PASTA, "quadros", os.path.basename(diag.arquivo or "sessao").replace(".jsonl", ""))
            os.makedirs(pasta, exist_ok=True)
            self._n_quadros = getattr(self, "_n_quadros", 0) + 1
            if self._n_quadros % 100 == 0:            # limpa os antigos so de vez em quando
                arqs = sorted(os.listdir(pasta))
                for velho in arqs[:-1500]:
                    os.remove(os.path.join(pasta, velho))
            m = 12
            rec = img.crop((max(0, int(x0) - m), max(0, int(y0) - m), min(img.width, int(x1) + m), min(img.height, int(y1) + m)))
            nome = f"{time.time() - diag.t0:08.2f}.jpg"
            rec.save(os.path.join(pasta, nome), quality=80)
            diag.ev("quadro", arquivo=nome, texto=texto[:80])
        except Exception:
            pass
        self._quadro = None

    @staticmethod
    def _placa_30s():
        try:
            from .util import medidor_placa
            return medidor_placa().resumo(30)
        except Exception:
            return {}

    def _sistema(self):
        """A cada 30 s: memoria, placa de video, processador e o custo de cada leitura."""
        try:
            import psutil
            from .util import memoria_livre
            ram, vram = memoria_livre()
            p = psutil.Process()
            st = self.stats
            diag.ev("sistema", ram_livre_gb=round(ram or 0, 1), vram_livre_gb=round(vram or 0, 1),
                    cpu_total=psutil.cpu_percent(None), programa_mb=round(p.memory_info().rss / 2 ** 20), privada_mb=round(getattr(p.memory_info(), "private", 0) / 2 ** 20),
                    leituras=st["ticks"], ocr_medio_ms=round(st["ocr_ms"] / max(1, st["ticks"])),
                    leituras_por_s=round(st["ticks"] / max(1, time.time() - st["desde"]), 1),
                    pedacos=pedacos_voz(self.cfg), pc_livre=bool(self.cfg.get("pc_livre")), status=self.status, **self._placa_30s())
            self.stats = {"ticks": 0, "ocr_ms": 0.0, "desde": time.time()}
        except Exception:
            pass
        # RAM quase no fim (jogo pesado): solta a visao, que e o opcional mais pesado (~0,7 GB). Ela
        # volta sozinha quando sobrar memoria (preparar() so carrega com 3 GB livres).
        try:
            limite = float(self.cfg.get("ram_minima_gb", 1.0))
            if self.visao and self.visao.pronta and ram is not None and ram < limite and self.visao.descarregar():
                log(f"🧹 Pouca RAM livre ({ram:.1f} GB): desliguei a visão por enquanto para a voz não engasgar.",
                    tipo="aviso")
                diag.ev("visao_descarregada", ram_livre_gb=round(ram, 2))
                self.narr.aviso("motor", {})
        except Exception:
            pass
        # voz clonada escolhida mas nao carregou por falta de memoria: tenta de novo (o jogo
        # costuma liberar memoria depois de carregar). Antes so tentava ao mexer no painel.
        if self.cfg.get("motor") == "clonada" and self.narr.estado_clonada == "sem_memoria":
            self.narr.ligar_clonada(avisar=False)

    def rodar(self):
        sct = (getattr(mss, "MSS", None) or mss.mss)()
        ult_sistema = time.time()
        ult_procura = 0.0
        ult_estado = 0.0
        ult_motor = 0.0
        self._ult_estado_motor = None
        while True:
            t0 = time.time()
            with self.trava:
                pedidos, self.pedidos = self.pedidos, []
            for fn in pedidos:
                try:
                    fn()
                except Exception as e:
                    log("Erro numa ação do painel:", repr(e), tipo="erro")
            try:
                if self.jan.atualizar():
                    self._trocou_jogo()
                self.area = self.jan.area()
                self._passo(self.sala.sct if self.na_sala() else sct, t0, ult_procura)
                self._ver_placas(t0)
                if self.status == "procurando" and t0 - ult_procura >= 1.2:
                    ult_procura = t0
            except Exception as e:
                log("Erro no laço:", repr(e), tipo="erro")
                import traceback
                diag.ev("erro_laco", erro=repr(e)[:160],
                        onde=" <- ".join(f"{os.path.basename(f.filename)}:{f.lineno} {f.name}"
                                         for f in reversed(traceback.extract_tb(e.__traceback__)[-4:])))
                time.sleep(0.5)
            if t0 - ult_motor > 1:
                # visao/escuta/voz clonada terminam de carregar em segundo plano: atualiza o painel
                # assim que o estado muda (no modo rapido ninguem avisava e ficava "carregando...")
                ult_motor = t0
                try:
                    est = self.estado_motor()
                    if est != self._ult_estado_motor:
                        self._ult_estado_motor = est
                        self.emitir("motor")
                except Exception:
                    pass
            if t0 - ult_estado > 5:
                ult_estado = t0
                self.emitir("personagens", self.personagens())
            if t0 - ult_sistema > 30:
                ult_sistema = t0
                self._sistema()
            self._talvez_carregar_visao()
            resta = self.cfg["intervalo_ms"] / 1000 - (time.time() - t0)
            if self.na_sala() and self.sala.conectada:
                # le cada quadro do PS5 assim que ele chega (o relogio proprio deixava o quadro esperando
                # ~55 ms em media); sem quadro novo, segue a cada 0,25 s
                time.sleep(max(0.005, 0.05 - (time.time() - t0)))
                self.sala.esperar_quadro(0.25)
            else:
                time.sleep(max(0.01, resta))

    def _ver_placas(self, agora):
        """Placa em outra lingua na imagem: o narrador diz a traducao na hora. Legenda e voz vem primeiro."""
        if not (self.na_sala() and self.sala.conectada) or self.pausado or getattr(self, "em_espera", False):
            return
        r = self.placas.tick(self.sala.imagem, bool(self.lido) or self.narr.ocupado(), agora)
        if r:
            self.narr.falar(r[1], "narrador", quem="", categoria="tela", nova=True, visto=time.time())

    def _talvez_carregar_visao(self):
        """Carrega a visao (CLIP) num momento CALMO: sem fala sendo gerada/tocada. Carregar no meio de uma fala travava a placa de video e abria um buraco de
        ~1,5 s (medido as 03:38)."""
        v = self.visao
        if not v or v.pronta or v.carregando or not self.cfg.get("visao", True):
            return
        # ao abrir, a visao ja carrega junto com a voz clonada (no __init__). Fora isso (ex.: foi
        # descarregada por falta de memoria) espera a clonada terminar para nao disputar a memoria
        if self.narr.estado_clonada == "carregando":
            return
        if self.narr.falando or not self.narr.fila.empty() or not self.narr.audio.empty():
            return
        v.preparar()

    def _mudar_status(self, s):
        if s != self.status:
            self.status = s
            self.emitir("status", {"status": s, "pausado": self.pausado})

    def _passo(self, sct, agora, ult_procura):
        if getattr(self, "em_espera", False):      # versao nova carregando (ou antiga saindo): nao le nada
            time.sleep(0.1)
            return
        if not self.jan.raiz or not self.area:
            self._mudar_status("aguardando")
            self.leitor.tick("", agora)
            time.sleep(0.4)
            return
        if self.pausado:
            self._mudar_status("pausado")
            return
        if not self.perfil.regiao and not self._modo_legenda():
            if not self.cfg.get("auto_regiao", True):
                self._mudar_status("sem_regiao")
                return
            self._mudar_status("procurando")
            if agora - ult_procura < 1.2:
                return
            x, y, w, h = self.area
            img = capturar(sct, {"left": x, "top": y, "width": w, "height": h})
            if img.width > 1600:          # tela grande: le em tamanho menor (bem mais leve)
                img = img.resize((img.width // 2, img.height // 2))
            reg = self.descobridor.olhar(img)
            if reg:
                self.perfil.regiao = reg
                log("📍 Achei a caixa de diálogo! (dá para ajustar no painel)", tipo="ok")
                self.avisar_estado()
            return
        self._empilhadas = []
        self._pulou_buraco = False
        texto, nome = (self._ler_legenda(sct, self.area) if self._modo_legenda()
                       else self._ler(sct, self.area))
        if texto is None:
            if not self._pulou_buraco:
                self._mudar_status("coberto")
            return
        if texto:
            nome = nome_sem_fala(nome, texto)
            if self._modo_legenda() and not self.cfg.get("ler_dicas", False):
                sem = tirar_dica(texto)
                if sem != texto:
                    diag.ev("dica_colada", texto=texto[-60:])
                    texto = sem
                    if not texto:
                        nome = ""
            if texto and self._modo_legenda() and self._perfil_com_nomes():
                if not nome:
                    self._objetivos.viu(texto, agora)
                else:
                    sem = self._objetivos.tirar(texto, agora)
                    if not sem:
                        nome = ""                # so o objetivo na tela: o nome e da legenda que acabou de sair
                    elif sem != texto:
                        diag.ev("objetivo_colado", texto=texto[-50:])
                        self._guardar_objetivo(texto[len(sem):], agora)
                        texto = sem
            texto = tirar_idioma(texto)      # "Espanhol Que se foda isso!" (etiqueta do jogo)
        if self._modo_legenda() and getattr(self, "frente_bloqueada", False):
            self._mudar_status("outra_janela")
        else:
            self._mudar_status("sem_video" if (self._modo_legenda() and not self.video.rect
                                                   and not self._jogo_na_frente()) else "lendo")
        ant = getattr(self, "_ult_com_nome", None)
        if texto and not nome and ant and agora - ant[2] <= 1.5:
            limpo = rotulo_estragado(texto, ant[1])
            if limpo:
                diag.ev("rotulo_estragado", lido=texto[:40], nome=ant[0])
                nome, texto = ant[0], limpo
        if nome and texto:
            self._ult_com_nome = (nome, texto, agora)
            nome = self._mesmo_dono(nome, texto, agora)
            # resto do rotulo mal lido na frente da fala: "Cê: Leif mais devagar" (Cal, 27/12)
            m_r = re.match(r"^\W{0,2}([^\W\d_]{1,4}):\s+(?=\S)", texto)
            # (o nome certo ja saiu: ate 3 letras e ":" e sempre resto dele, "Na: Caralho..." do Cal, 27/12)
            if m_r and len(m_r.group(1)) <= len(nome) and (len(m_r.group(1)) <= 3
                                                           or m_r.group(1)[0].lower() == nome[0].lower()):
                texto = texto[m_r.end():]
        if nome:
            sem = sem_letreiro(texto)
            if sem != texto and self.cfg.get("ler_letreiros", True):
                # colado na fala, sem os colchetes: tambem e do narrador
                self._ver_letreiro([(texto[len(sem):].strip(" .,:;-()[]|'\""), True)], True, agora)
            texto = sem
        elif capitulo_do_video(texto):
            texto = ""
        texto = letras_apagadas(texto, self.dic.conhece)
        if texto:
            self.sem_texto = 0
            self._nomes_hist = getattr(self, "_nomes_hist", collections.deque(maxlen=60))
            _nc = self._nome_canonico(nome) if nome else ""
            self._nomes_hist.append((_nc, agora, texto))
            if _nc:
                self._falou_t = getattr(self, "_falou_t", {})
                self._falou_t[normalizar(_nc)] = time.time()
            self.ult_nomes.append(self._nome_canonico(nome))
            self.ult_nomes_t.append(agora)
            self.ult_nomes_txt.append(texto)
        else:
            self.sem_texto += 1
            if self.sem_texto >= 3:
                self.ult_nomes.clear()
                self.ult_nomes_t.clear()
                self.ult_nomes_txt.clear()
        if texto == self.lido and nome != getattr(self, "_nome_lido", ""):
            # mesmo texto, nome diferente (OCR piscando no nome): registra para achar de onde veio
            diag.ev("nome_lido", nome=nome, texto=texto[:40])
        self._nome_lido = nome
        if texto != self.lido:
            diag.ev("leitura", texto=texto, nome=nome)
            self.lido = texto
            if texto:
                self.narr.aquecer_placa()        # a voz vem em ~0,15 s: a placa ja vai estar acordada
            self._previa(texto, nome)
            # nomes que aparecem ESCRITOS no meio da fala ("O Signor Bronte vai ficar..."): quando
            # alguem com esse nome falar, ele nao vira outro parecido da lista ("Bonnie")
            for w in re.findall(r"(?<=\w )[A-ZÀ-Ý][a-zà-ÿ]{3,}", texto):
                self.palavras_vistas[normalizar(w)] = agora
            if texto and getattr(self, "_quadro", None):
                self._salvar_quadro(texto)
            self.emitir("lido", {"texto": texto, "nome": nome})
        if texto and self._empilhadas:
            self._falar_empilhadas(agora)       # as de cima primeiro (estao na tela antes da de baixo)
        self._dizer_objetivo_guardado(agora)
        for fala, nova, visto in self._separar_dialogo(self.leitor.tick(texto, agora)):
            if len(re.sub(r"[\W\d_]", "", fala)) < 2:      # "i", "-", "4": sujeira do OCR
                diag.ev("descartei", motivo="curta demais", texto=fala)
                continue
            if eh_relogio(fala):                             # tempo do player do video
                diag.ev("descartei", motivo="relogio", texto=fala)
                continue
            if texto_da_sala(fala):
                diag.ev("descartei", motivo="tela da Sala 3D", texto=fala[:60])
                continue
            if self._lixo_curto(fala):
                diag.ev("descartei", motivo="curta e embaralhada", texto=fala)
                continue
            if self._modo_legenda():
                fala = prefixo_estragado(fala)
            nome_f, fala = self._nome_na_fala(fala)
            fala = self._nomes_no_texto(fala)
            if nome_f:
                nova = nova or nome_f != self.nome_pagina
            if not nova and self.nome_pagina and self._modo_legenda():
                # mesma "pagina" para o leitor, mas a legenda trocou de pessoa: "Catherine: Olá." (o
                # nome antigo piscou) -> "Arthur: Olá, senhora." falava "senhora." como Catherine (15/11)
                txts = getattr(self, "ult_nomes_txt", None) or [None] * len(self.ult_nomes)
                atual = nome_estavel([n for n, tt, tx in zip(self.ult_nomes, self.ult_nomes_t, txts)
                                      if tt >= visto - 0.15 and tx and self._mesmo_texto(fala, tx)])
                if atual and atual != self.nome_pagina:
                    diag.ev("nome_mudou_na_pagina", de=self.nome_pagina, para=atual, texto=fala[:40])
                    nova = True
            if nova or not self.nome_pagina:
                if self._modo_legenda():
                    # legenda: so valem os nomes lidos JUNTO com esta fala (desde que ela apareceu);
                    # senao um objetivo sem nome herdava o nome da legenda anterior
                    # ...e lidos com ESTE texto: objetivo e dialogo alternando na tela davam ao
                    # objetivo o nome do dialogo ("Entregue o moonshine..." como Arthur, 15/11)
                    desde = visto - 0.15
                    txts = getattr(self, "ult_nomes_txt", None) or [None] * len(self.ult_nomes)
                    self.nome_pagina = nome_estavel([n for n, tt, tx in zip(self.ult_nomes, self.ult_nomes_t, txts)
                                                     if tt >= desde and self._mesmo_texto(fala, tx)])
                    if not self.nome_pagina and not nome_f:
                        # a leitura que virou fala perdeu o nome, mas ESTE texto foi lido com nome
                        # pouco antes ("Jason: eu sou..." lido 4x como Jason e falado pelo narrador;
                        # "Lucia: Mas ainda tá com isso.", GTA 6 22/11)
                        # ...so leitura que COMECA com esta fala: o objetivo grudado no fim de uma
                        # legenda ("Lori: Ei, vamos sentar. Passe um tempo com seus amigos.") ganhava
                        # o nome dela (22/11 17:30)
                        a14 = normalizar(fala)[:14]
                        hist = [n for n, tt, tx in getattr(self, "_nomes_hist", ())
                                if n and agora - tt <= 3.0 and a14 and normalizar(tx).startswith(a14)]
                        if hist and not self._objetivo_sozinho(fala, agora):
                            self.nome_pagina = nome_estavel(hist)
                            diag.ev("nome_recuperado", quem=self.nome_pagina, texto=fala[:40])
                else:
                    self.nome_pagina = nome_estavel(self.ult_nomes)
                self.ficha_pagina = None
                # legenda sem nome que CONTINUA a anterior ("...do outro lado da cidade," /
                # "a gente tava so esperando."): e o mesmo personagem falando
                ant = getattr(self, "_ult_fala", None)
                inicio = fala.lstrip("\"'“”«»-–— ")
                # (objetivo logo depois de "Extraoficialmente..." nao e continuacao, 15/11)
                continua = (ant and ant[0] and agora - ant[2] < 4.0 and not self._eh_objetivo(fala) and not aviso_do_jogo(fala)
                            and not (ant[1].rstrip()[-1:] in ".!?" and not ant[1].rstrip().endswith("..")
                                     and pedaco_de_objetivo(fala))       # "até a pista de pouso." (24/11)
                            and (inicio[:1].islower() or ant[1].rstrip()[-1:] in ",;" or ant[1].rstrip().endswith("...")))
                # nome lido agora e NOVO (ninguem com esse nome falou antes) e a frase continua a
                # anterior: quase sempre e o nome estragado pelo OCR ("Willie" no lugar de Hosea)
                novo_incerto = (self.nome_pagina and self.perfil
                                and self.nome_pagina not in self.perfil.personagens and inicio[:1].islower())
                if continua and (not self.nome_pagina or novo_incerto):
                    if self.nome_pagina:
                        diag.ev("nome_trocado_por_continuacao", lido=self.nome_pagina, virou=ant[0])
                    self.nome_pagina = ant[0]
                    diag.ev("continua", quem=ant[0], texto=fala[:50])
            if nome_f:
                self.nome_pagina = nome_f          # o nome que estava grudado na propria fala vale mais
            elif self.nome_pagina and self._modo_legenda() and self._objetivo_sozinho(fala, agora):
                # "Jason: Claro, Don. Espere a sua vez.": o objetivo grudado na legenda saia na voz
                # do Jason; ele tambem aparece sozinho e sem nome na tela -> e do narrador (22/11)
                diag.ev("objetivo_sem_dono", era=self.nome_pagina, texto=fala[:40])
                self.nome_pagina = ""
            elif (self.nome_pagina and (not nova or normalizar(self.nome_pagina) in map(normalizar, fala.split())) and self._modo_legenda()
                    and self.na_sala() and self._perfil_com_nomes()
                    and objetivo_com_dono(sujeira_no_comeco(fala, self.nome_pagina))):
                # "Siga o Donnie." grudado na fala do Jason, antes de ser visto sozinho; "Resgate o Donnie de
                # novo." como Donnie (24/11). So no PS5: no RDR2 os personagens falam no imperativo formal
                diag.ev("objetivo_sem_dono", era=self.nome_pagina, texto=fala[:40], regra="formal")
                self.nome_pagina = ""
            if self.nome_pagina and len(fala.split()) >= 3:
                # nome de quem fala colado no comeco, estragado pelo OCR ("Trelawnv ligados a Cole...",
                # quem fala e o Trelawny, 15/11): tira a 1a palavra se parece o nome e o resto segue
                p1, resto = fala.split(None, 1)
                limpo = re.sub(r"[^\wÀ-ÿ]", "", p1)
                proprio = (normalizar(limpo) == normalizar(self.nome_pagina.split()[0])
                           and p1.rstrip()[-1:] in ".:;")     # "Lenny. Talvez te chamem..." dito pelo Lenny
                # "Lucie Você! Dinheiro no balcão" (Lucia): quase o nome, sem virgula, e nao e o nome de outro
                quase = (len(limpo) >= 4 and limpo[:1].isupper() and p1.rstrip()[-1:] not in ",!?"
                         and normalizar(limpo) != normalizar(self.nome_pagina.split()[0])
                         and difflib.SequenceMatcher(None, normalizar(limpo),
                                                     normalizar(self.nome_pagina.split()[0])).ratio() >= 0.8
                         and self.dic.freq.get(limpo.lower(), 0) < 600
                         and limpo not in ((self.perfil.personagens if self.perfil else {}) or {}))
                if not self._disse_nome(fala, agora) and (proprio or quase or (resto[:1].islower() and len(limpo) >= 4 and limpo[:1].isupper()
                        and difflib.SequenceMatcher(None, normalizar(limpo), normalizar(self.nome_pagina)).ratio() >= 0.7)):
                    diag.ev("nome_tirado_da_fala", lido=p1, quem=self.nome_pagina)
                    fala = resto
            if self._modo_legenda():
                limpa = fala if self._disse_nome(fala, agora) else sujeira_no_comeco(fala, self.nome_pagina)
                if limpa != fala:
                    diag.ev("sujeira_no_comeco", lido=fala[:60], virou=limpa[:60], quem=self.nome_pagina)
                    fala = limpa
                if ":" in fala:
                    nomes = list((self.perfil.personagens if self.perfil else {}) or {}) + [self.nome_pagina]
                    limpa = tirar_rotulos(fala, [n for n in nomes if n])
                    if limpa != fala:
                        diag.ev("rotulo_na_fala", lido=fala[:60], virou=limpa[:60], quem=self.nome_pagina)
                        fala = limpa
                if not fala:
                    continue
                if self.nome_pagina and self._perfil_com_nomes():
                    sem, obj = objetivo_no_fim(fala)
                    if obj:
                        diag.ev("descartei", motivo="objetivo no fim da fala", texto=obj[:60], quem=self.nome_pagina)
                        fala = sem
                sem = self._dita.tirar_ja_dita(self.nome_pagina, fala, agora)
                if sem != fala:
                    diag.ev("descartei", motivo="legenda de cima ja dita", texto=fala[:len(fala) - len(sem)][:60])
                    fala = sem
                    if not fala:
                        continue
                if self.nome_pagina and self._dita.repetida(self.nome_pagina, fala, agora):
                    diag.ev("descartei", motivo="mesma pessoa, dita ha pouco", texto=fala[:60])
                    continue
                if not self.nome_pagina and ((self.na_sala() and aviso_do_ps5(fala))
                                             or (self._perfil_com_nomes() and (
                                                 botao_do_jogo(fala) or placar(fala) or pedaco_de_objetivo(fala)
                                                 or re.search(r"[a-zà-ÿ]\d[A-ZÀ-Ý]", fala)   # "Tutisfa9Qual"
                                                 # so o nome de quem vai falar ("Lucia.")
                                                 or fala.strip(" .:;") in self.perfil.personagens))):
                    diag.ev("descartei", motivo="aviso do PS5 ou botao", texto=fala[:60])
                    continue
                if not self.nome_pagina and len(normalizar(fala)) >= 16:
                    self._dita.repetida("", fala, agora)       # se o nome aparecer depois, nao fala de novo
                if not self.nome_pagina and self._perfil_com_nomes() and self._sem_nome.repetida(fala, agora):
                    # objetivo/previa do celular que continua na tela: ja foi dito
                    diag.ev("descartei", motivo="sem nome, ja dita ha pouco", texto=fala[:60])
                    continue
            self._ult_fala = (self.nome_pagina, fala, agora)
            self._com_nome = getattr(self, "_com_nome", collections.deque(maxlen=12))
            from .tela import _VERBOS_OBJETIVO
            p0 = re.sub(r"[^\wÀ-ÿ-]", "", (fala.split() or [""])[0]).lower()
            # frase sem nome com cara de objetivo NAO entra na conta: cada objetivo que escapava
            # baixava a proporcao e fazia os seguintes escaparem tambem (15/11)
            if self.nome_pagina or (p0 not in _VERBOS_OBJETIVO and p0.split("-")[0] not in _VERBOS_OBJETIVO):
                self._com_nome.append(bool(self.nome_pagina))
            if self.nome_pagina:
                prob = None
                f0 = self.elenco.ficha(self.nome_pagina)
                if (self.visao and self.cfg.get("visao", True) and nova
                        and (not f0 or (f0.get("olhadas", 0) < 3 and not f0.get("fixo")))):
                    # com a voz clonada presa na placa de video, a visao (tambem na placa) travaria
                    # a leitura da tela inteira: espera a placa voltar
                    if self.visao.pronta and not self.narr._clonada_presa():
                        reg_v = self.legenda_frac if self._modo_legenda() else self.perfil.regiao
                        prob = self.visao.classificar(self._olhar(sct, self.area, reg_v))
                    # (se ainda nao esta pronta, _talvez_carregar_visao carrega num momento calmo)
                quem = self._protagonista_pela_cor(self.nome_pagina, fala, nova, agora)
                if quem:
                    f = self.elenco.observar(quem, fala)
                else:
                    quem = self.nome_pagina
                    f = self.elenco.observar(quem, fala, prob)
                    self._marcar_nome_visto(quem, f)
                f = self._voz_do_figurante(quem, fala, f, nova, agora)
                fig = eh_figurante(quem)
                # legenda que veio DEPOIS da outra (conversa normal) entra na fila, mesmo de figurante:
                # no fundo ela tocava por cima da fala anterior ("Ei, você é uma doida" + "Vai se foder"
                # ao mesmo tempo, e duas "Pessoa desconhecida" respondendo uma a outra, 20/11 09:52).
                # Fundo so nas legendas EMPILHADAS ao mesmo tempo (ver _falar_empilhadas).
                self.narr.falar(fala, f["voz"], f.get("tom", 1.0), f.get("vel", 1.0), quem=quem,
                                categoria=f["categoria"], nova=nova, visto=visto, figurante=fig)
                self._quem_principal = quem
                if not f0 or nova:
                    self.emitir("personagens", self.personagens())
            elif self._eh_objetivo(fala):
                self._falar_objetivo(fala, nova, visto)
            elif self._lixo_sem_nome(fala):
                diag.ev("descartei", motivo="sem nome e embaralhada", texto=fala[:60])
            else:
                self.narr.falar(fala, "narrador", quem="", categoria="narrador", nova=nova, visto=visto)
                if getattr(self, "_parte2_de", None) is not None:
                    # 2a pessoa da legenda "- A. - B.": a voz sai oposta a da 1a (ver _resolver_voz)
                    self._oposto = getattr(self, "_oposto", {})
                    self._oposto[self.narr.pag] = self._parte2_de
                    self._parte2_de = None
                elif getattr(self, "_parte1", False):
                    self._parte1_pag = self.narr.pag
                    self._parte1 = False
        if self._modo_legenda():
            self._falar_texto_tela(texto, agora)

    # ------------------------------------------------------------- teclas
    def alternar_pausa(self):
        self.pausado = not self.pausado
        self.narr.calar()
        log("⏸ Narração pausada" if self.pausado else "▶ Narração retomada")
        self.emitir("status", {"status": "pausado" if self.pausado else self.status, "pausado": self.pausado})

    def repetir(self):
        if self.leitor.repetir:
            f = self.elenco.ficha(self.nome_pagina) if (self.elenco and self.nome_pagina) else None
            if f:
                self.narr.falar(self.leitor.repetir, f["voz"], f.get("tom", 1), f.get("vel", 1),
                                quem=self.nome_pagina, categoria=f["categoria"], forcar=True)
            else:
                self.narr.falar(self.leitor.repetir, "narrador", categoria="narrador", forcar=True)
