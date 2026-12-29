# -*- coding: utf-8 -*-
"""Placas da rua em outra lingua (ingles, espanhol, frances, italiano): assim que da para ler, o narrador diz em
portugues. Ate 28/12 so em ingles e depois de 3 s olhando; o usuario pediu na hora e com mais linguas.

So na Sala 3D (PS5 direto) e so quando nao tem legenda na tela nem voz falando: o dialogo vem sempre primeiro.
A leitura e a traducao ficam numa thread propria, para nao atrasar a legenda.

Os tradutores rodam neste PC (opus-mt-tc-big-en-pt e opus-mt-tc-big-itc-itc, da Universidade de Helsinque, CC-BY
4.0, em 8 bits no processador: ~250 MB de RAM cada, ~0,1 s por placa). A lingua e escolhida pela frequencia das
palavras (recursos/placas_palavras.json, das listas FrequencyWords, CC-BY-SA 4.0).
Os modelos ficam em recursos/tradutor e recursos/tradutor_latinas; se faltar, e baixado e
convertido uma vez, num processo a parte (a conversao usa bastante memoria e ela volta toda quando ele termina).
"""
import collections
import functools
import json
import math
import os
import re
import subprocess
import sys
import threading
import time

import numpy as np

from .diagnostico import diag
from .util import BASE, RECURSOS, log, normalizar, semelhanca

PASTA = os.path.join(RECURSOS, "tradutor")
PASTA_LATINAS = os.path.join(RECURSOS, "tradutor_latinas")
PALAVRAS = os.path.join(RECURSOS, "placas_palavras.json")
MODELOS = {PASTA: ("Helsinki-NLP/opus-mt-tc-big-en-pt", "9f2863d807ecf91a374bdbecb8d01e402e90622e"),
           PASTA_LATINAS: ("Helsinki-NLP/opus-mt-tc-big-itc-itc", "c37cec43cab6283edd95357a19aa70cff559fae3")}
ARQUIVOS = ("model.bin", "config.json", "shared_vocabulary.json", "source.spm", "target.spm")

CADA_S = 0.2              # de quanto em quanto tempo le a imagem
SUMIU_S = 1.5             # sem ver a placa por este tempo: parou de olhar
ANDOU = 0.12              # a placa andou isto na imagem (fracao): a camera esta passando, recomeca a contar
MEXENDO = 26.0            # diferenca media entre duas imagens miudas (0 a 255): camera girando, nem gasta o OCR
NAO_REPETE_S = 120.0

# palavras de ingles que tambem aparecem muito nas legendas em portugues (nomes de musica, giria)
_SO_INGLES = set("the and of will you your with this that is not we our they have from what".split())
# placas de todo dia: o tradutor acerta as palavras, mas nao o que se escreve no Brasil ("One way" = "Uma maneira")
_PRONTAS = {normalizar(k): v for k, v in {
    "stop": "Pare", "yield": "Dê a preferência", "one way": "Mão única", "wrong way": "Contramão",
    "do not enter": "Entrada proibida", "no entry": "Entrada proibida", "keep out": "Não entre",
    "no trespassing": "Entrada proibida", "private property": "Propriedade particular",
    "violators will be prosecuted": "Quem desobedecer será processado",
    "violators will be towed": "Os carros serão guinchados", "tow away zone": "Sujeito a guincho",
    "no parking": "Proibido estacionar", "no parking any time": "Proibido estacionar a qualquer hora",
    "road work ahead": "Obras na pista à frente", "road closed": "Rua interditada", "detour": "Desvio",
    "dead end": "Rua sem saída", "no outlet": "Rua sem saída", "exit": "Saída", "exit only": "Somente saída",
    "for sale": "Vende-se", "for rent": "Aluga-se", "for lease": "Aluga-se", "sale or lease": "Vende-se ou aluga-se",
    "for sale or lease": "Vende-se ou aluga-se", "liquor store": "Loja de bebidas", "liquor": "Bebidas",
    "liquors": "Bebidas", "pawn shop": "Loja de penhores", "pawn": "Penhores", "gas": "Gasolina",
    "gun shop": "Loja de armas", "guns": "Armas", "open": "Aberto", "closed": "Fechado",
    "open 24 hours": "Aberto 24 horas", "sold out": "Esgotado", "sold here": "Vendido aqui",
    "help wanted": "Precisa-se de funcionários", "now hiring": "Estamos contratando", "beware of dog": "Cuidado com o cão",
    "cash only": "Só dinheiro", "car wash": "Lava-rápido", "laundromat": "Lavanderia", "drive thru": "Atendimento no carro",
    "no smoking": "Proibido fumar", "restrooms": "Banheiros", "employees only": "Só funcionários",
    # o simbolo de proibido some na leitura: "(P cortado) PARKING ANY TIME" (28/12)
    "parking any time": "Proibido estacionar a qualquer hora", "parking anytime": "Proibido estacionar a qualquer hora",
    "no parking anytime": "Proibido estacionar a qualquer hora", "low clearance": "Altura limitada", "clearance": "Altura máxima",
    "entrance": "Entrada", "enter": "Entre", "entrance only": "Somente entrada", "push": "Empurre", "pull": "Puxe",
    "warning": "Atenção", "caution": "Cuidado", "danger": "Perigo", "high voltage": "Alta tensão", "do not touch": "Não toque",
    "slow": "Devagar", "speed limit": "Limite de velocidade", "crosswalk": "Faixa de pedestres", "school zone": "Área escolar",
    "keep right": "Mantenha a direita", "keep left": "Mantenha a esquerda", "merge": "Pistas se juntam", "ramp closed": "Acesso fechado",
    "lane closed": "Faixa interditada", "road work": "Obras na pista", "no turn on red": "Proibido virar no sinal vermelho",
    "no left turn": "Proibido virar à esquerda", "no right turn": "Proibido virar à direita", "no u turn": "Proibido retornar",
    "right lane must turn right": "Faixa da direita: vire à direita", "left lane must turn left": "Faixa da esquerda: vire à esquerda",
    "authorized personnel only": "Somente pessoal autorizado", "authorized vehicles only": "Somente veículos autorizados",
    "customer parking only": "Estacionamento só para clientes", "parking": "Estacionamento", "parking lot": "Estacionamento",
    "public parking": "Estacionamento público", "valet": "Manobrista", "valet parking": "Estacionamento com manobrista",
    "pay here": "Pague aqui", "emergency exit": "Saída de emergência", "fire exit": "Saída de incêndio", "in case of fire use stairs":
    "Em caso de incêndio, use a escada", "out of order": "Com defeito", "vacancy": "Temos vagas", "no vacancy": "Sem vagas",
    "beach access": "Acesso à praia", "no lifeguard on duty": "Sem salva-vidas", "lifeguard": "Salva-vidas", "ice": "Gelo",
    "ice cold beer": "Cerveja bem gelada", "live bait": "Isca viva", "bait": "Iscas", "bail bonds": "Fiança", "check cashing": "Trocamos cheques",
    "checks cashed": "Trocamos cheques", "we buy gold": "Compramos ouro", "cash for gold": "Compramos ouro", "tattoo": "Tatuagem",
    "tattoos": "Tatuagens", "hair salon": "Salão de cabeleireiro", "barber shop": "Barbearia", "nail salon": "Manicure",
    "convenience store": "Loja de conveniência", "drug store": "Farmácia", "pharmacy": "Farmácia", "thrift store": "Brechó",
    "used cars": "Carros usados", "auto repair": "Oficina mecânica", "body shop": "Funilaria", "tire shop": "Borracharia", "tires": "Pneus",
    "self storage": "Aluguel de depósitos", "under construction": "Em obras", "smile you're on camera": "Sorria, você está sendo filmado",
    "warning we operate cameras in this area": "Atenção: área monitorada por câmeras", "security cameras in use": "Área monitorada por câmeras",
    "grand opening": "Grande inauguração", "going out of business": "Fechando as portas, liquidação total", "clearance sale": "Liquidação",
    "sale": "Promoção", "buy one get one free": "Compre um e leve dois", "happy hour": "Happy hour", "all you can eat": "Coma à vontade",
    "no shirt no shoes no service": "Sem camisa ou sem sapato, não atendemos", "cash back": "Dinheiro de volta",
    # espanhol, frances e italiano
    "abierto": "Aberto", "cerrado": "Fechado", "salida": "Saída", "empuje": "Empurre", "empujar": "Empurre", "tire": "Puxe", "jale": "Puxe",
    "alto": "Pare", "pare": "Pare", "ceda el paso": "Dê a preferência", "prohibido el paso": "Entrada proibida", "se vende": "Vende-se",
    "se alquila": "Aluga-se", "se renta": "Aluga-se", "prohibido estacionar": "Proibido estacionar", "no estacionar": "Proibido estacionar",
    "prohibido fumar": "Proibido fumar", "no fumar": "Proibido fumar", "peligro": "Perigo", "cuidado con el perro": "Cuidado com o cão",
    "panaderia": "Padaria", "carniceria": "Açougue", "peluqueria": "Cabeleireiro", "lavanderia": "Lavanderia", "zapateria": "Sapataria",
    "bienvenidos": "Bem-vindos", "hielo": "Gelo", "ouvert": "Aberto", "ferme": "Fechado", "sortie": "Saída", "entree": "Entrada",
    "defense de fumer": "Proibido fumar", "boulangerie": "Padaria", "bienvenue": "Bem-vindos", "poussez": "Empurre", "tirez": "Puxe",
    "a vendre": "Vende-se", "a louer": "Aluga-se", "aperto": "Aberto", "chiuso": "Fechado", "uscita": "Saída", "ingresso": "Entrada",
    "vietato fumare": "Proibido fumar", "benvenuti": "Bem-vindos", "spingere": "Empurre", "tirare": "Puxe", "gelateria": "Sorveteria",
}.items()}

# "No swimming" saia "Nadando"
_PRONTAS.update({normalizar(f"no {k}{r}"): f"Proibido {v}{p}" for k, v in {
    "swimming": "nadar", "fishing": "pescar", "diving": "mergulhar", "camping": "acampar", "littering": "jogar lixo",
    "dumping": "jogar lixo", "loitering": "ficar parado aqui", "soliciting": "vender ou pedir dinheiro", "stopping": "parar",
    "standing": "parar", "skateboarding": "andar de skate", "climbing": "subir", "running": "correr", "biking": "andar de bicicleta",
    "drinking": "beber", "photography": "fotografar", "jumping": "pular", "smoking": "fumar", "parking": "estacionar"}.items()
    for r, p in (("", ""), (" allowed", ""), (" here", " aqui"), (" on beach", " na praia"), (" on the beach", " na praia"))})
_PALAVRAS_PLACA = set("""entrance clearance parking warning caution danger enter closed closing closes speed limit private property
    trespassing prohibited emergency authorized personnel employees restrooms restaurant pharmacy liquor storage crosswalk construction
    service delivery deliveries customer vehicles cameras security welcome vacancy lifeguard salida entrada abierto cerrado prohibido
    peligro sortie uscita""".split())


@functools.lru_cache(4096)
def _pronta(texto):
    """A placa de todo dia que esta escrita ali ("" se nenhuma), mesmo com a borda lida como letra ("I WARNING WE
    OPERATE...") ou uma letra trocada ("Low C)eoronce" = "Low Clearance")."""
    ns = [normalizar(texto), normalizar(re.sub(r"^\W*\w\W*\s+", "", texto))]
    for n in ns:
        if n in _PRONTAS:
            return n
    n = ns[0]
    if len(n) >= 9 and not re.search(r"\d", n):          # "SPEED LIMIT 35" perderia o numero
        perto = max((k for k in _PRONTAS if abs(len(k) - len(n)) <= 2), key=lambda k: semelhanca(k, n), default="")
        if perto and semelhanca(perto, n) >= 0.84:
            return perto
    return ""

# nomes do jogo: nao se traduzem ("Vice Beach" virava "Vice praia")
_NOMES = {normalizar(k) for k in ("Vice Beach", "Vice City", "Grand Theft Auto", "Grand Theft Auto VI", "Port Gellhorn",
                                  "Ambrosia", "Vice City Plaza", "Lucia Caminos", "Jason Duval", "Bayside", "Leonida", "Leonida Keys", "Mount Kalaga", "Grassrivers")}


# pedaco de placa: sozinho nao diz nada ("ONLY" e "NETWORK" do anuncio da Trinkle viravam "Apenas. Rede.")
_SOLTAS = set("only network any time except for with and or from now your our the this that more get all new to of in on at by up".split())


# --------------------------------------------------------------------------- tradutor
class Tradutor:
    def __init__(self, pasta=PASTA, para=">>pob<<", nome="inglês"):
        self.pasta, self.para, self.nome = pasta, para, nome
        self.t = self.en = self.pt = None
        self.erro = ""

    def existe(self):
        return all(os.path.exists(os.path.join(self.pasta, a)) for a in ARQUIVOS)

    def carregar(self):
        """Baixa (se faltar) e abre. So na thread das placas."""
        if self.t or self.erro:
            return bool(self.t)
        try:
            if not self.existe():
                log(f"Placas: baixando o tradutor de {self.nome} (~450 MB, só na primeira vez)...")
                exe = sys.executable.replace("pythonw.exe", "python.exe")
                r = subprocess.run([exe, "-m", "nucleo.placas", "--preparar", self.pasta], cwd=BASE, capture_output=True,
                                   text=True, errors="replace", timeout=1800, creationflags=0x08000000 | 0x4000)
                if not self.existe():
                    raise RuntimeError((r.stderr or r.stdout or "sem resposta")[-200:])
            import ctranslate2
            import sentencepiece
            self.en = sentencepiece.SentencePieceProcessor(os.path.join(self.pasta, "source.spm"))
            self.pt = sentencepiece.SentencePieceProcessor(os.path.join(self.pasta, "target.spm"))
            self.t = ctranslate2.Translator(self.pasta, device="cpu", compute_type="int8", intra_threads=2)
            log(f"Placas: tradutor de {self.nome} pronto.", tipo="ok")
        except Exception as e:
            self.erro = repr(e)
            log("Placas: o tradutor não abriu:", self.erro[:200], tipo="aviso")
        return bool(self.t)

    def conhece(self, palavra):
        """A palavra inteira esta no vocabulario de ingles do tradutor?"""
        return self.en.piece_to_id("▁" + palavra.lower().replace("’", "'").split("'")[0]) != self.en.unk_id()

    def traduzir(self, frases):
        entra = [[self.para] + self.en.encode(f, out_type=str) + ["</s>"] for f in frases]
        sai = self.t.translate_batch(entra, beam_size=2, max_decoding_length=100)
        return [self.pt.decode([p for p in r.hypotheses[0] if not p.startswith(">>")]).replace("⁇", "").strip()
                for r in sai]


def preparar(pasta=PASTA):
    """Baixa o modelo e converte para 8 bits. Troca a pasta so no fim (parar no meio nao deixa pela metade)."""
    import shutil
    from huggingface_hub import snapshot_download
    from ctranslate2.converters import TransformersConverter

    class Conversor(TransformersConverter):
        def load_model(self, classe, nome, **kw):
            if "dtype" in kw:                       # o transformers 4.46 ainda chama de torch_dtype
                kw["torch_dtype"] = kw.pop("dtype")
            return classe.from_pretrained(nome, **kw)

    modelo, revisao = MODELOS[pasta]
    d = snapshot_download(modelo, revision=revisao, allow_patterns=["*.json", "*.spm", "model.safetensors"])
    tmp = pasta + ".novo"
    Conversor(d, copy_files=["source.spm", "target.spm"]).convert(tmp, quantization="int8", force=True)
    os.makedirs(pasta, exist_ok=True)
    for a in ARQUIVOS:
        os.replace(os.path.join(tmp, a), os.path.join(pasta, a))
    shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------- texto
def agrupar(linhas):
    """Linhas do OCR da mesma placa: uma embaixo da outra, letra de tamanho parecido, alinhadas."""
    blocos = []
    for l in sorted(linhas, key=lambda k: k[2]):
        alt = l[4] - l[2]
        for b in blocos:
            u = b[-1]
            alt_u = u[4] - u[2]
            junto = min(l[3], u[3]) - max(l[1], u[1])
            if (-0.5 * alt_u <= l[2] - u[4] <= 1.0 * max(alt, alt_u) and max(alt, alt_u) <= 2.2 * min(alt, alt_u)
                    and junto >= 0.5 * min(l[3] - l[1], u[3] - u[1])):
                b.append(l)
                break
        else:
            blocos.append([l])
    return blocos


def limpar_placa(texto):
    """Tira o que nao e palavra: "u' GAME AGAIN?" -> "GAME AGAIN?"."""
    fica = []
    texto = re.sub(r"(\w)\s?'\s+(re|s|t|ll|ve|m)\b", r"\1'\2", texto.replace("’", "'"))      # "We ' re hiring"
    for p in texto.split():
        p = re.sub(r"[^\w'?!.,&$%:-]", "", p)
        p = _sem_seta(p)
        letras = re.sub(r"[\W\d_]", "", p)
        if len(letras) >= 2 or letras.lower() in ("a", "i") or re.search(r"\d", p) or p == "&":
            fica.append(p)
    # palavra de placa partida pelo OCR: "Par king Lot" (28/12)
    i = 0
    while i + 1 < len(fica):
        if (fica[i] + fica[i + 1]).lower() in _PALAVRAS_PLACA:
            fica[i:i + 2] = [fica[i] + fica[i + 1].lower() if not fica[i].isupper() else fica[i] + fica[i + 1]]
        i += 1
    t = " ".join(fica).strip(" -:,'")
    return re.sub(r"\bdoses (?=at \d)", "closes ", t, flags=re.I)


def _sem_seta(p):
    """O desenho ao lado da palavra vira letra ou numero: "9ENTRANCE9", "VENTRANCEV", "CENTRANCE&" (28/12)."""
    m = re.fullmatch(r"\d([^\W\d_]{4,})\d?|([^\W\d_]{4,})\d", p)
    if m:
        p = m.group(1) or m.group(2)
    n = normalizar(p)
    if len(n) >= 6 and n not in _PALAVRAS_PLACA:
        for a, z in ((1, None), (0, -1), (1, -1)):
            if len(n[a:z]) >= 5 and n[a:z] in _PALAVRAS_PLACA and len(n) == len(p.strip("&?!.,'")):
                # so com o que sobra igual nas duas pontas ou em maiuscula ("tires" -> "tire" nao)
                if p.isupper() and not n.endswith("s"):
                    return p.strip("&?!.,'")[a:z]
    return p


class Linguas:
    """Em que lingua esta a placa, pela frequencia das palavras em cada uma. Portugues na duvida: nao fala."""
    LATINAS = ("es", "fr", "it")

    def __init__(self, arq=PALAVRAS):
        try:
            with open(arq, encoding="utf-8") as f:
                self.f = json.load(f)                    # {lingua: {palavra sem acento: vezes por milhao}}
        except Exception:
            self.f = {}

    def vezes(self, p, l):
        return self.f.get(l, {}).get(normalizar(p), 0.0)

    def qual(self, texto):
        """-> "es", "fr", "it", "en", "pt" ou "" (nao deu para saber)."""
        ps = [p for p in palavras(texto) if len(p) >= 2]
        if not ps or not self.f:
            return ""
        nota = {l: sum(math.log10(self.vezes(p, l) + 0.1) for p in ps) for l in self.f}
        l = max(nota, key=nota.get)
        if l == "pt" or nota[l] - nota.get("pt", -9) < 0.3:
            return "pt"
        # palavra que quase nao existe em portugues, e a maioria conhecida
        proprias = [p for p in ps if len(p) >= 4 and self.vezes(p, l) >= max(2.0, 8 * self.vezes(p, "pt"))]
        conhecidas = [p for p in ps if self.vezes(p, l) >= 0.5]
        return l if proprias and len(conhecidas) >= (0.7 if l == "en" else 0.5) * len(ps) else ""


def palavras(texto):
    return [p for p in re.findall(r"[^\W\d_][^\W\d_']*", texto) if len(p) >= 2]


def comum_em_portugues(dic):
    """As legendas de onde sai o dicionario tem "stop", "way" e "road" (2 a 8 mil vezes): so conta como
    portugues a palavra bem mais usada que isso ("carro": 217 mil)."""
    return lambda p: bool(dic.ok and p.lower() not in _SO_INGLES and dic.freq.get(p.lower(), 0) >= 9000)


def em_ingles(texto, conhece_en, conhece_pt):
    """A maioria existe em ingles e pelo menos uma palavra quase nao aparece em portugues."""
    ps = palavras(texto)
    if not ps:
        return False
    en = [p for p in ps if conhece_en(p)]
    so_en = [p for p in en if len(p) >= 3 and not conhece_pt(p)]
    if len(ps) == 1:
        return bool(so_en) and len(ps[0]) >= 4
    return len(en) >= 0.6 * len(ps) and len(so_en) >= max(1, 0.25 * len(ps))


def em_frases(texto, conhece_en):
    """"HUSBAND DRUNK AGAIN? TRY ZOMBIX" -> ["Husband drunk again?", "Try Zombix"]: em maiusculas, ou com duas
    frases juntas, o tradutor pula pedacos. Palavra que ele nao conhece e nome proprio: fica com maiuscula."""
    saida = []
    partes = [f.strip() for f in re.findall(r"(?:[^.!?]|(?<=\d)\.(?=\d))+[.!?]*", texto) if palavras(f)]
    for f in partes:
        # letra miuda mal lida junto da frase boa ("AGAIN? ca HEADACHE wiTHZombiX", 27/12): so a boa e falada
        certas = [p for p in palavras(f) if conhece_en(p) and not re.search(r"[a-z][A-Z]{2}", p)]
        if len(partes) > 1 and len(certas) < 0.75 * len(palavras(f)):
            continue
        ps = [p.lower() if any(conhece_en(k) for k in palavras(p)) or not palavras(p) else p.capitalize()
              for p in f.split()]
        ps = ["I" + p[1:] if re.match(r"i($|')", p) else p for p in ps]
        f = " ".join(ps)
        saida.append(f[:1].upper() + f[1:])
    return saida


# --------------------------------------------------------------------------- quem olha para o que
class Foco:
    """Segue as placas de uma leitura para a outra e diz quais ja da para falar: lidas igual em duas leituras
    seguidas (~0,2 s) ou, se a leitura fica mudando, depois de ESPERA_RUIM. segundos > 0: so depois desse tempo parada."""
    ESPERA_RUIM = 0.8

    def __init__(self, segundos=0.0):
        self.segundos = segundos
        self.vistas = []            # {ini, ult, x, y, textos, nota, dita}

    def limpar(self):
        self.vistas = []

    def leitura(self, placas, agora):
        """placas = [(texto, x, y, altura, caixa)] em fracoes da imagem. -> as que ja dao para falar (ate 3, de cima para baixo)."""
        self.vistas = [v for v in self.vistas if agora - v["ult"] <= SUMIU_S]      # parou de olhar: esquece antes
        for texto, x, y, alt, caixa in placas:
            n = normalizar(texto)
            v = next((v for v in self.vistas if v["ult"] < agora and
                      (semelhanca(n, normalizar(v["textos"][-1])) >= 0.6
                       or (len(n) >= 6 and n in normalizar(v["textos"][-1])))), None)
            if v is None:
                v = {"ini": agora, "x": x, "y": y, "textos": collections.deque(maxlen=12), "dita": False}
                self.vistas.append(v)
            elif abs(x - v["x"]) > ANDOU or abs(y - v["y"]) > ANDOU:
                v.update(ini=agora, x=x, y=y)
            v["ult"] = agora
            v["textos"].append(texto)
            v["caixa"], v["agora_y"] = caixa, y
            # a mais perto do centro e com a letra maior
            v["nota"] = alt * 10 - ((x - 0.5) ** 2 + (y - 0.45) ** 2) ** 0.5
        prontas = [v for v in self.vistas if not v["dita"] and v["ult"] == agora
                   and agora - v["ini"] >= self.segundos and len(v["textos"]) >= 2
                   and (semelhanca(normalizar(v["textos"][-1]), normalizar(v["textos"][-2])) >= 0.93
                        or agora - v["ini"] >= max(self.segundos, self.ESPERA_RUIM))]
        prontas = sorted(sorted(prontas, key=lambda v: -v["nota"])[:3], key=lambda v: v["agora_y"])
        for v in prontas:
            v["dita"] = True
        return prontas


class Placas:
    def __init__(self, cfg, dic, tradutor=None, latinas=None):
        self.cfg = cfg
        self.dic = dic
        self._em_pt = comum_em_portugues(dic)
        self.trad = tradutor or Tradutor()
        self.latinas = latinas or Tradutor(PASTA_LATINAS, ">>por<<", "espanhol, francês e italiano")
        self.linguas = Linguas()
        self.foco = Foco(float(cfg.get("placas_espera", 0.0)))
        self.ditas = collections.deque(maxlen=60)       # (texto normalizado, quando)
        self.pronta = None                              # (original, traducao, quando)
        self.miudo = None
        self.ult = 0.0
        self.trabalhando = False
        self.geracao = 0                                # mudou (legenda, voz): o que estava em andamento nao vale

    # ----------------------------------------------------------------- no laco principal (rapido)
    def tick(self, imagem, ocupado, agora):
        """imagem = funcao que da o quadro. -> (original, traducao) para falar agora, ou None."""
        if not self.cfg.get("ler_placas", True) or self.trad.erro:
            return None
        if ocupado:
            self.geracao += 1
            self.pronta = None
            return None
        if self.pronta:
            (orig, pt, quando), self.pronta = self.pronta, None
            if agora - quando <= 2.0:
                for o in orig:
                    self.ditas.append((normalizar(o), agora))
                return " / ".join(orig), pt
        if not self.trabalhando and agora - self.ult >= CADA_S:
            img = imagem()
            if img is not None:
                self.ult = agora
                self.trabalhando = True
                threading.Thread(target=self._olhar, args=(img, agora, self.geracao), daemon=True,
                                 name="placas").start()
        return None

    # ----------------------------------------------------------------- na thread
    def _olhar(self, img, agora, geracao):
        try:
            if self.trad.carregar() and (self.latinas.carregar() or True):
                r = self.olhar(img, agora, geracao)
                if r and geracao == self.geracao:
                    self.pronta = (*r, time.time())
        except Exception as e:
            diag.ev("placas_erro", erro=repr(e)[:160])
            time.sleep(2)
        finally:
            self.trabalhando = False

    def olhar(self, img, agora, geracao=0):
        if geracao != getattr(self, "_ult_geracao", geracao):
            self.foco.limpar()                           # teve legenda ou voz no meio: conta de novo
        self._ult_geracao = geracao
        miudo = np.asarray(img.convert("L").resize((48, 27))).astype(np.int16)
        antes, self.miudo = self.miudo, miudo
        if antes is not None and np.abs(miudo - antes).mean() > MEXENDO:
            self.foco.limpar()
            return None
        originais, falas = [], []
        for v in self.foco.leitura(self._ler(img), agora):
            t0 = time.time()
            textos = list(v["textos"])
            if self._ja_dita(textos[-1], agora):
                continue
            # le ampliada so quando a leitura deixou duvida (custa ~0,1 s)
            if not _pronta(textos[-1]):
                de_perto = self._ler_de_perto(img, v["caixa"], textos[-1])
                textos += [de_perto] * 2 if de_perto else []
            texto = self._melhor(textos)
            if self._ja_dita(texto, agora):
                continue
            pt = self.traduzir(texto)
            diag.ev("placa", original=texto[:120], traducao=pt[:120], lingua=self.lingua(texto),
                    ms=round((time.time() - t0) * 1000), desde_que_viu_ms=round((time.time() - v["ini"]) * 1000))
            if pt and pt not in falas:
                originais.append(texto)
                falas.append(pt)
        return (originais, " ".join(falas)) if falas else None

    def lingua(self, texto):
        """A lingua da placa que da para traduzir ("en", "es", "fr", "it"), ou ""."""
        if normalizar(texto) in _NOMES or (
                all(p.lower() in _SOLTAS for p in palavras(texto)) and not (re.search(r"\d", texto) and len(palavras(texto)) > 1)):
            return ""
        l = self.linguas.qual(texto)
        if l in Linguas.LATINAS and self.latinas.t:
            return l
        if l == "en" or (l != "pt" and _pronta(texto)):
            return "en"
        return "en" if em_ingles(texto, self.trad.conhece, self._em_pt) else ""

    def _ler(self, img):
        from PIL import Image
        from .tela import ocr_linhas
        esc = 1600 / img.width               # 720p ampliado: sem isso o OCR nao via o outdoor da foto (27/12)
        peq = img.resize((1600, int(img.height * esc)), Image.LANCZOS) if img.width != 1600 else img
        W, H = peq.size
        saida = []
        for b in agrupar([l for l in ocr_linhas(peq) if l[4] - l[2] >= 0.013 * H]):
            x0, y0 = min(l[1] for l in b), min(l[2] for l in b)
            x1, y1 = max(l[3] for l in b), max(l[4] for l in b)
            x, y = (x0 + x1) / 2 / W, (y0 + y1) / 2 / H
            # fora: beirada, mapa (canto de baixo) e a faixa da legenda
            if not (0.10 <= x <= 0.90 and 0.05 <= y <= 0.78) or (x < 0.27 and y > 0.66):
                continue
            texto = limpar_placa(" ".join(l[0] for l in b))
            if self.lingua(texto):
                saida.append((texto, x, y, max(l[4] - l[2] for l in b) / H, (x0 / W, y0 / H, x1 / W, y1 / H)))
        return saida

    def _ler_de_perto(self, img, caixa, lido):
        """Le de novo so a placa, ampliada."""
        from PIL import Image
        from .tela import ocr_linhas
        x0, y0, x1, y1 = (c * t for c, t in zip(caixa, img.size * 2))
        mx, my = 0.12 * (x1 - x0) + 10, 0.15 * (y1 - y0) + 10
        rec = img.crop((int(max(0, x0 - mx)), int(max(0, y0 - my)), int(min(img.width, x1 + mx)),
                        int(min(img.height, y1 + my))))
        esc = max(1.0, min(3.0, 1100 / rec.width))
        rec = rec.resize((int(rec.width * esc), int(rec.height * esc)), Image.LANCZOS)
        cand = [limpar_placa(" ".join(l[0] for l in b)) for b in agrupar(ocr_linhas(rec))]
        cand = [c for c in cand if self.lingua(c)]
        n = normalizar(lido)
        melhor = max(cand, key=lambda c: semelhanca(normalizar(c), n), default="")
        return melhor if melhor and semelhanca(normalizar(melhor), n) >= 0.5 else ""

    def _melhor(self, textos):
        """A leitura com menos palavra estranha; empatou, a que mais se repetiu e a mais comprida."""
        vezes = collections.Counter(textos)

        def nota(t):
            ps = palavras(t)
            boas = sum(1 for p in ps if self.trad.conhece(p) or any(self.linguas.vezes(p, l) >= 1 for l in Linguas.LATINAS))
            return (2 * boas - len(ps), vezes[t], len(t))
        return max(vezes, key=nota)

    def _ja_dita(self, texto, agora):
        n = normalizar(texto)
        return any(agora - q <= NAO_REPETE_S and semelhanca(n, d) >= 0.7 for d, q in self.ditas)

    def traduzir(self, texto):
        """-> a traducao, ou "" se nao mudou nada (nome de loja, "HOTEL")."""
        if normalizar(texto) in _NOMES:
            return ""
        n = _pronta(texto)
        if n:
            return _PRONTAS[n] + "." if normalizar(_PRONTAS[n]) != n else ""
        latina = self.lingua(texto) in Linguas.LATINAS
        trad = self.latinas if latina else self.trad
        conhece = (lambda p: any(self.linguas.vezes(p, l) >= 0.5 for l in Linguas.LATINAS)) if latina else self.trad.conhece
        frases = em_frases(texto, conhece)[:6]
        if not frases:
            return ""
        saida = []
        for f in [_PRONTAS.get(normalizar(o)) or t for o, t in zip(frases, trad.traduzir(frases))]:
            if re.search(r"\w", f):
                saida.append(f if f[-1] in ".!?" else f + ".")
        pt = " ".join(saida)
        a, b = normalizar(" ".join(frases)), normalizar(pt)
        return "" if not b or semelhanca(a, b) >= (1.0 if latina else 0.85) else pt


if __name__ == "__main__" and "--preparar" in sys.argv:
    preparar(sys.argv[-1] if sys.argv[-1] in MODELOS else PASTA)
