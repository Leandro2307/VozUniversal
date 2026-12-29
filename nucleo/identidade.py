# -*- coding: utf-8 -*-
"""Quem esta falando? Descobre se o personagem e menino, menina, homem, mulher, idoso ou idosa
juntando tres tipos de pista, e da a ele uma voz do banco que ainda nao foi usada no jogo.

  1. o NOME   ("Vovó Apotecária", "Dona", "Rei", "Garotinha", "Vendedora", nomes terminados em -a)
  2. o TEXTO  ("estou cansada", "obrigado", "meu jovem", "quando eu crescer")
  3. a IMAGEM (CLIP: modelo que compara a tela com frases como "uma garotinha", "um velho")

Cada pista soma pontos para um sexo (m/f) e uma idade (crianca/adulto/idoso). A ficha guarda
os pontos, entao o personagem vai ficando mais certo a cada fala; quando o usuario corrige no
painel, a ficha fica travada.
"""
import hashlib
import math
import re
import threading
import time

from .util import log, sem_acento

CATEGORIAS = ["menino", "menina", "homem", "mulher", "idoso", "idosa"]
ROTULOS = {"menino": "Menino", "menina": "Menina", "homem": "Homem", "mulher": "Mulher",
           "idoso": "Idoso", "idosa": "Idosa", "narrador": "Narrador"}
SEXO = {"menino": "m", "homem": "m", "idoso": "m", "menina": "f", "mulher": "f", "idosa": "f"}
IDADE = {"menino": "crianca", "menina": "crianca", "homem": "adulto", "mulher": "adulto",
         "idoso": "idoso", "idosa": "idoso"}


def categoria_de(sexo, idade):
    return {("m", "crianca"): "menino", ("f", "crianca"): "menina", ("m", "adulto"): "homem",
            ("f", "adulto"): "mulher", ("m", "idoso"): "idoso", ("f", "idoso"): "idosa"}[(sexo, idade)]


# ----------------------------------------------------------------- pistas do nome
# (palavra -> lista de (dimensao, valor, peso)). Com acento: "vovó" e "vovô" sao pessoas diferentes.
_NOME = {}


def _pal(palavras, *efeitos):
    for p in palavras.split():
        _NOME[p.replace("_", " ")] = list(efeitos)


_pal("vovó avó vó velha velhinha anciã matriarca bruxa grandma granny", ("s", "f", 3), ("i", "idoso", 3))
_pal("vovô avô vô velho velhinho ancião sábio eremita patriarca grandpa elder sage", ("s", "m", 3), ("i", "idoso", 3))
_pal("menina garota garotinha mocinha filhinha princesinha girl", ("s", "f", 3), ("i", "crianca", 3))
_pal("menino garoto garotinho moleque guri filhinho rapazinho boy kid", ("s", "m", 3), ("i", "crianca", 3))
_pal("criança pequeno pequena pirralho pirralha child little", ("i", "crianca", 1.5))
_pal("mulher senhora dona rainha mãe mamãe mama tia irmã moça dama lady woman queen mother miss mrs madame "
     "esposa noiva viúva freira enfermeira bruxa feiticeira sacerdotisa guerreira princesa duquesa condessa",
     ("s", "f", 3), ("i", "adulto", 1.2))
_pal("homem senhor seu sr rei pai papai tio irmão moço cavalheiro man king father sir mr lord "
     "marido noivo viúvo padre guarda soldado capitão cavaleiro general príncipe duque conde barão",
     ("s", "m", 3), ("i", "adulto", 1.2))

_pal("srta sra senhorita miss mrs ms dra madame lady", ("s", "f", 3), ("i", "adulto", 1.0))
_pal("sr mr dr monsieur sir", ("s", "m", 3), ("i", "adulto", 1.0))

_MASC_EM_A = set("""mattia luca nicola elia joshua ezra jonah misha
 batista akira kenta yuta""".split())

_FEM_SUFIXO = re.compile(r"(ora|eira|ária|aria|esa|isa|triz|ã|ina|ona|[^d]ete)$")    # "garçonete" (02/12: virou homem)
_MAS_SUFIXO = re.compile(r"(or|eiro|ário|ario|ês|ão|ino|ão|ista)$")
_NEUTRAS = {"testemunha", "pessoa", "crianca", "vitima", "guarda", "sentinela", "recruta", "pirata",
            "guia", "vigia", "celebridade", "autoridade", "criatura", "figura", "sombra", "voz",
            "multidao", "plateia", "tripulacao", "gangue", "turma", "equipe", "patrulha"}


_NOMES_PROPRIOS = {}


def nomes_proprios():
    """recursos\nomes.txt: nome proprio -> 'f' ou 'm' (Susan, Abigail, Hosea, Dutch...)."""
    if not _NOMES_PROPRIOS:
        import os
        from .util import RECURSOS
        try:
            for linha in open(os.path.join(RECURSOS, "nomes.txt"), encoding="utf-8"):
                p = linha.split()
                if len(p) == 2 and p[1] in ("f", "m") and not linha.startswith("#"):
                    _NOMES_PROPRIOS[p[0].lower()] = p[1]
        except Exception:
            _NOMES_PROPRIOS["_"] = ""
    return _NOMES_PROPRIOS


_AUTO, _AUTO_SUF, _COMUNS = {}, {}, {}


def _carregar_auto():
    """recursos\nomes_auto.txt (gerado por instalador\gerar_nomes_auto.py, IBGE + EUA):
    ~100 mil nomes -> probabilidade de ser mulher, e as terminacoes ("~ele 0.94 945")."""
    if _AUTO:
        return
    import os
    from .util import RECURSOS
    try:
        for linha in open(os.path.join(RECURSOS, "nomes_auto.txt"), encoding="utf-8"):
            p = linha.split()
            if linha.startswith("#") or len(p) < 2:
                continue
            if p[0].startswith("~") and len(p) == 3:
                _AUTO_SUF[p[0][1:]] = (float(p[1]), int(p[2]))
            else:
                _AUTO[p[0]] = float(p[1])
        # palavras do portugues ("atendente", "motorista"): cargo, nao nome proprio -> a terminacao
        # nao vale para elas (nome raro/inventado de verdade nao esta nas 50 mil palavras)
        for linha in open(os.path.join(RECURSOS, "palavras_pt.txt"), encoding="utf-8"):
            p = linha.split()
            if len(p) == 2 and p[1].isdigit():
                _COMUNS[sem_acento(p[0])] = int(p[1])
    except Exception:
        pass
    _AUTO.setdefault("_", 0.5)


def _palavra(p):
    """"Dre'Quan" -> "drequan", "Lúcia:" -> "lucia" (so letras, sem acento)."""
    return "".join(c for c in sem_acento(p or "") if c.isalpha())


def palpite_nome(palavra):
    """Sexo de um nome que NINGUEM pos na lista, analisado na hora:
      1. esta entre os ~100 mil nomes do IBGE/EUA ("Rochele" -> 99% mulher)
      2. senao, pela terminacao ("Marizete": nomes em -ete sao 96% de mulher)
    -> (sexo, certeza 0.5..1, "nome"|"terminacao") ou None (nome de homem e mulher, ou sem pista)."""
    _carregar_auto()
    p = _palavra(palavra)
    if len(p) < 2:
        return None
    if p in _AUTO:
        pf = _AUTO[p]
        return ("f", pf, "nome") if pf >= 0.8 else (("m", 1 - pf, "nome") if pf <= 0.2 else None)
    if p in _COMUNS or len(p) < 4:
        return None               # palavra do dia a dia (cargo, apelido curto): fica para as outras regras
    for k in range(min(5, len(p) - 1), 1, -1):
        s = _AUTO_SUF.get(p[-k:])
        if s and s[1] >= 30:
            pf = s[0]
            if pf >= 0.75:
                return "f", pf, "terminacao"
            if pf <= 0.25:
                return "m", 1 - pf, "terminacao"
            return None           # terminacao que serve para os dois ("-el": Rachel, Daniel)
    return None


def nome_valido(nome):
    """O nome (1 palavra) existe de verdade: esta em recursos\\nomes.txt ou entre os ~100 mil nomes do
    IBGE/EUA ("Connie", "Antonia", "Stefanie"). Lido assim, nao e erro de OCR de outro nome."""
    _carregar_auto()
    p = _palavra(nome)
    return len(p) >= 2 and (p in _AUTO or p in nomes_proprios())


def sexo_do_nome(nome):
    """Sexo de um nome proprio CONHECIDO: "Catherine" -> "f". Senao "".
    Primeiro recursos\nomes.txt (o usuario manda), depois os nomes do IBGE/EUA quando quase
    certos (95%+). Vale mais que a voz ouvida: na legenda a escuta muitas vezes pega o outro
    personagem falando (a Catherine do RDR2 ficou com voz de homem idoso por isso, 15/11)."""
    lista = nomes_proprios()
    palavras = [p.strip(".,:;!?'\"()") for p in (nome or "").lower().split()]
    for p in palavras:
        g = lista.get(p) or lista.get(sem_acento(p)) or lista.get(_palavra(p))
        if g in ("f", "m"):
            return g
    if palavras and not any(_NOME.get(p) for p in palavras):
        pal = palpite_nome(palavras[0])          # so o 1o nome ("Brian Heder" -> Brian)
        if pal and pal[2] == "nome" and pal[1] >= 0.95:
            return pal[0]
    return ""


def _sexo_da_categoria(cat):
    return "f" if cat in ("menina", "mulher", "idosa") else ("m" if cat else "")


def pistas_nome(nome):
    saida = []
    if not nome:
        return saida
    palavras = [p.strip(".,:;!?'\"()") for p in nome.lower().split()]
    achou = False
    for p in palavras:
        for ef in _NOME.get(p, []):
            saida.append((*ef, f"nome tem “{p}”"))
            achou = True
    if achou:
        return saida
    # nome proprio conhecido (vale o primeiro que achar: "Arthur Morgan" -> Arthur)
    lista = nomes_proprios()
    for p in palavras:
        g = lista.get(p) or lista.get(sem_acento(p))
        if g:
            return [("s", g, 2.5, f"“{p.title()}” é nome {'feminino' if g == 'f' else 'masculino'}")]
    p0 = palavras[0] if palavras else ""
    # analisa o nome na hora: base de nomes do IBGE/EUA ou, se nao estiver la, a terminacao
    pal = palpite_nome(p0)
    if not pal and _palavra(p0) in _AUTO:
        return saida              # nome de homem e de mulher (Taylor, Jordan): sem pista pelo nome
    if pal:
        g, cert, fonte = pal
        gen = "feminino" if g == "f" else "masculino"
        if fonte == "nome":
            return [("s", g, round(2.5 * (cert - 0.5) * 2, 2), f"“{p0.title()}” é nome {gen} ({cert * 100:.0f}%)")]
        return [("s", g, round(0.6 + 6.4 * (cert - 0.75), 2),     # 75% -> 0,6 ... 100% -> 2,2
                 f"“{p0.title()}” tem terminação de nome {gen} ({cert * 100:.0f}%)")]
    # palavras femininas na gramatica mas que servem pra homem e mulher: sem pista nenhuma
    if sem_acento(p0) in _NEUTRAS:
        return saida
    # "-ista" serve para os dois ("Motorista", "Turista", "Jornalista"): antes contava como palavra
    # masculina (18/11: "Motorista → Homem [“motorista” é palavra masculina]")
    if re.search(r"istas?$", p0):
        return saida
    if _FEM_SUFIXO.search(p0) and len(p0) > 3:
        saida.append(("s", "f", 1.4, f"“{p0}” é palavra feminina"))
    elif _MAS_SUFIXO.search(p0) and len(p0) > 3:
        saida.append(("s", "m", 1.4, f"“{p0}” é palavra masculina"))
    else:
        ult = sem_acento(palavras[-1] if len(palavras) == 1 else p0)
        # ("y" nao entra: Tony, Billy, Jimmy, Davey, Trelawny sao homens)
        # homens com nome terminado em "a" (Mattia do GTA 6 comecou com voz de mulher, 22/11)
        if ult in _MASC_EM_A:
            saida.append(("s", "m", 1.4, f"“{p0.title()}” é nome masculino"))
        elif ult in ("banda", "plateia", "multidao", "galera", "turma", "gente", "equipe", "torcida"):
            pass                                   # grupo de pessoas: nem homem nem mulher
        elif ult.endswith(("a", "ine", "elle", "ette")):
            saida.append(("s", "f", 0.7, "nome com cara de feminino"))
        elif ult.endswith(("o", "us", "os", "or", "er", "k", "d", "n", "r")):
            saida.append(("s", "m", 0.5, "nome com cara de masculino"))
    return saida


# ----------------------------------------------------------------- pistas da fala
# verbos na 1a pessoa ("estava"/"tava" tambem sao de "ele", entao so valem com "eu" antes)
_RE_ADJ = re.compile(
    r"(?:\b(?:estou|tô|sou|fiquei|fico|ando|serei|estarei|me sinto|sinto-me|vou ficar|continuo|nasci)"
    r"|\beu (?:estava|tava|era|fui|fiquei|estou|sou))"
    r"\s+(?:muito |tão |tao |meio |bem |um pouco |super |todo |toda |completamente )?([a-zà-ÿ]{3,})s?\b")
_ADJ_CONHECIDOS = set("""cansad preocupad sozinh nov velh pront bonit louc perdid cert seri ocupad
 assustad apaixonad casad solteir orgulhos ansios curios feliz contente furios nervos chatead
 animad empolgad encantad emocionad surpres obrigad sentad deitad acordad molhad machucad ferid
 cansadinh quiet calad ric pobr magr gord fort fraco fraca bravo brav sadi doent""".split())

_PISTAS_TEXTO = [
    (r"\bobrigada\b", [("s", "f", 1.6)], "disse “obrigada”"),
    (r"\bobrigado\b", [("s", "m", 1.2)], "disse “obrigado”"),
    (r"\beu mesma\b", [("s", "f", 1.6)], "disse “eu mesma”"),
    (r"\beu mesmo\b", [("s", "m", 1.2)], "disse “eu mesmo”"),
    (r"\bsou (?:uma |a )?(?:menina|garota|garotinha)\b", [("s", "f", 3), ("i", "crianca", 3)], "disse que é menina"),
    (r"\bsou (?:um |o )?(?:menino|garoto|garotinho)\b", [("s", "m", 3), ("i", "crianca", 3)], "disse que é menino"),
    (r"\bsou (?:uma |a )?(?:velha|senhora de idade|idosa)\b", [("s", "f", 3), ("i", "idoso", 3)], "disse que é velha"),
    (r"\bsou (?:um |o )?(?:velho|idoso)\b", [("s", "m", 3), ("i", "idoso", 3)], "disse que é velho"),
    (r"\bsou (?:uma |a )mulher\b", [("s", "f", 3), ("i", "adulto", 1.5)], "disse que é mulher"),
    (r"\bsou (?:um |o )homem\b", [("s", "m", 3), ("i", "adulto", 1.5)], "disse que é homem"),
    (r"\bquando eu crescer\b|\bquando eu for grande\b|\bminha mamãe\b|\bmeu papai\b",
     [("i", "crianca", 2)], "fala como criança"),
    # so CHAMANDO ("Mamãe, olha!"): "Aguenta firme, mamãe urso!" e o Brian falando da mulher e ele virou
    # menino no meio da missao (24/11; nas sessoes guardadas, os 5 usos eram de adultos)
    (r"(?:^\s*|[.!?,…]\s*)(?:mamãe|papai)\s*[,.!?…]", [("i", "crianca", 0.8)], "chama mamãe/papai"),
    (r"\bminha (?:mãe|mae) (?:disse|falou|mandou|deixa|não deixa)\b", [("i", "crianca", 1.2)], "fala da mãe como criança"),
    (r"\bmeu jovem\b|\bminha jovem\b|\bjovenzinho\b|\brapazinho\b|\bminha criança\b|\bmeu filho\b.{0,30}\bvelho\b",
     [("i", "idoso", 1.5)], "trata o outro como jovem"),
    (r"\bmeus? net[oa]s?\b|\bminhas? netas?\b", [("i", "idoso", 2)], "fala dos netos"),
    (r"\bna minha idade\b|\bnos meus tempos\b|\bno meu tempo\b|\bquando eu era (?:jovem|moç[oa]|novinh[oa])\b|"
     r"\bmeus velhos ossos\b|\besses velhos olhos\b|\bjá estou velh[oa]\b|\banos atrás, quando\b",
     [("i", "idoso", 2)], "fala como pessoa idosa"),
    (r"\bmeu marido\b|\bmeu noivo\b", [("s", "f", 2), ("i", "adulto", 1)], "fala do marido"),
    (r"\bminha esposa\b|\bminha mulher\b|\bminha noiva\b", [("s", "m", 2), ("i", "adulto", 1)], "fala da esposa"),
    (r"\bmeus filhos\b|\bminha filha\b|\bmeu filho\b", [("i", "adulto", 0.7)], "fala dos filhos"),
]
_PISTAS_TEXTO = [(re.compile(r, re.I), ef, mot) for r, ef, mot in _PISTAS_TEXTO]


def pistas_texto(texto):
    saida = []
    t = " " + (texto or "").lower() + " "
    for rx, efeitos, motivo in _PISTAS_TEXTO:
        if rx.search(t):
            for ef in efeitos:
                saida.append((*ef, motivo))
    for m in _RE_ADJ.finditer(t):
        palavra = m.group(1)
        if palavra.endswith("s"):
            palavra = palavra[:-1]
        if palavra[-1:] not in "ao" or palavra.endswith("ndo"):
            continue
        raiz = palavra[:-1]
        if raiz in _ADJ_CONHECIDOS or re.search(r"(ad|id|os|inh)$", raiz) and len(raiz) >= 4:
            saida.append(("s", "f" if palavra.endswith("a") else "m", 1.0, f"falou de si: “{palavra}”"))
    return saida


# ----------------------------------------------------------------- pistas da imagem (CLIP)
_FRASES = {
    "menino": ["a little boy", "a young boy child", "a kid boy character"],
    "menina": ["a little girl", "a young girl child", "a kid girl character"],
    "homem": ["an adult man", "a young man", "a grown man with a beard"],
    "mulher": ["an adult woman", "a young woman", "a lady"],
    "idoso": ["an old man with white hair", "an elderly grandfather", "an old bearded man"],
    "idosa": ["an old woman with white hair", "an elderly grandmother", "an old lady"],
    "outro": ["a monster", "an animal", "a landscape with no people", "a menu screen"],
}


class Visao:
    """Olha a imagem do jogo com o CLIP (roda na placa de video, ~20 ms por imagem).
    O modelo (~600 MB) e baixado sozinho na primeira vez."""

    NOME_MODELO = "openai/clip-vit-base-patch32"

    def __init__(self):
        self.pronta = False
        self.carregando = False
        self.so_cpu = False
        self.erro = ""
        self.prox_tentativa = 0.0
        self.trava = threading.Lock()

    def preparar(self):
        """Carrega so quando precisar (1o personagem novo), e so se houver memoria sobrando."""
        if self.pronta or self.carregando or time.time() < self.prox_tentativa:
            return
        from .util import cabe
        self.so_cpu = False
        if not cabe("a visão", ram_gb=3.0, vram_gb=1.5, avisar=False):
            # placa de video cheia (o jogo ocupa: RDR2 deixava 1,2 GB livres): o CLIP e pequeno,
            # roda no processador. So desiste se faltar RAM tambem.
            if not cabe("a visão", ram_gb=2.0, vram_gb=0):
                self.prox_tentativa = time.time() + 300      # tenta de novo daqui a 5 min
                return
            self.so_cpu = True
        self.carregando = True
        threading.Thread(target=self._carregar, daemon=True).start()

    def _carregar(self):
        try:
            t0 = time.time()
            import torch
            torch.set_num_threads(2)
            from .util import TRAVA_IMPORTACAO
            with TRAVA_IMPORTACAO:
                from transformers import CLIPModel, CLIPProcessor
            log("Visão: carregando o modelo CLIP (a 1ª vez baixa ~600 MB)...")
            self.torch = torch
            self.dev = "cuda" if torch.cuda.is_available() and not self.so_cpu else "cpu"
            # na placa ja carrega em meia precisao: ~900 MB a menos de memoria do que carregar
            # inteiro e converter depois (medido as 04:25)
            tipo = torch.float16 if self.dev == "cuda" else torch.float32
            self.modelo = CLIPModel.from_pretrained(self.NOME_MODELO, torch_dtype=tipo).to(self.dev).eval()
            self.proc = CLIPProcessor.from_pretrained(self.NOME_MODELO)
            self.chaves, frases = [], []
            for k, fs in _FRASES.items():
                for f in fs:
                    self.chaves.append(k)
                    frases.append(f"a video game character: {f}" if k != "outro" else f"a video game screenshot of {f}")
            with torch.inference_mode():
                ent = self.proc(text=frases, return_tensors="pt", padding=True).to(self.dev)
                emb = self.modelo.get_text_features(**ent)
                self.textos = emb / emb.norm(dim=-1, keepdim=True)
            self.pronta = True
            import gc
            gc.collect()
            if self.dev == "cuda":
                torch.cuda.empty_cache()
            log(f"Visão pronta em {time.time() - t0:.1f}s ({self.dev}).")
        except Exception as e:
            self.erro = repr(e)
            log("Visão indisponível (segue só com nome e texto):", repr(e), tipo="aviso")
        finally:
            self.carregando = False

    def descarregar(self):
        """Solta o CLIP (~0,7 GB de RAM) quando o PC fica sem memoria no meio do jogo."""
        with self.trava:
            if not self.pronta:
                return False
            self.pronta = False
            self.modelo = self.proc = self.textos = None
        import gc
        gc.collect()
        try:
            if self.dev == "cuda":
                self.torch.cuda.empty_cache()
        except Exception:
            pass
        self.prox_tentativa = time.time() + 300          # so tenta carregar de novo daqui a 5 min
        return True

    def classificar(self, imagens):
        """imagens: lista de PIL -> {categoria: probabilidade} (media das imagens), ou None."""
        if not self.pronta or not imagens:
            return None
        torch = self.torch
        with self.trava, torch.inference_mode():
            ent = self.proc(images=imagens, return_tensors="pt").to(self.dev)
            if self.dev == "cuda":
                ent["pixel_values"] = ent["pixel_values"].half()
            emb = self.modelo.get_image_features(**ent)
            emb = emb / emb.norm(dim=-1, keepdim=True)
            logit = (100.0 * emb @ self.textos.T).float()
            # media das frases de cada categoria, depois softmax entre categorias
            cats = list(_FRASES)
            por_cat = torch.stack([logit[:, [i for i, k in enumerate(self.chaves) if k == c]].mean(1) for c in cats], 1)
            prob = por_cat.softmax(1).mean(0).cpu().tolist()
        return dict(zip(cats, prob))


def pistas_visao(prob):
    """Probabilidades do CLIP -> pistas (com peso menor que nome e texto: a imagem engana)."""
    if not prob:
        return []
    pessoa = sum(v for k, v in prob.items() if k != "outro")
    if pessoa < 0.35 or max(prob[c] for c in CATEGORIAS) < 0.25:
        return []                  # imagem sem pessoa clara: nao opina
    pm = sum(prob[c] for c in ("menino", "homem", "idoso")) / pessoa
    pi = {i: sum(prob[c] for c in CATEGORIAS if IDADE[c] == i) / pessoa for i in ("crianca", "adulto", "idoso")}
    saida = []
    top = max(CATEGORIAS, key=lambda c: prob[c])
    motivo = f"imagem parece {ROTULOS[top].lower()} ({prob[top] * 100:.0f}%)"
    if abs(pm - 0.5) > 0.1:
        saida.append(("s", "m" if pm > 0.5 else "f", min(0.8, abs(pm - 0.5) * 2), motivo))
    i_top = max(pi, key=pi.get)
    if pi[i_top] > 0.65 and i_top != "adulto":
        saida.append(("i", i_top, min(0.5, (pi[i_top] - 0.6) * 2), motivo))
    return saida


def pistas_voz(res):
    """Analise da voz ORIGINAL do jogo (escuta.analisar) -> pistas. Com certeza alta vale tanto
    quanto um nome claro ("Dona", "Rei"); com certeza baixa quase nada (musica, duas vozes)."""
    if not res or not res.get("sexo") or res.get("certeza", 0) < 0.25:
        return []
    p_m = float(res.get("p_m", 0.5))
    chance = p_m if res["sexo"] == "m" else 1 - p_m
    hz = f", {res['f0']:.0f} Hz" if res.get("f0") else ""
    saida = [("s", res["sexo"], round(3.0 * res["certeza"], 2),
              f"voz original {'masculina' if res['sexo'] == 'm' else 'feminina'} ({chance * 100:.0f}%{hz})")]
    if res.get("crianca", 0) >= 0.5 and res["certeza"] >= 0.4:
        saida.append(("i", "crianca", round(1.5 * res["crianca"], 2),
                      f"voz original de criança ({res['crianca'] * 100:.0f}%)"))
    return saida


# ----------------------------------------------------------------- elenco: fichas + escolha de voz
# tom (reamostragem) so +-5%: acima disso a voz fica fina/robotica ("tom 1.13" soava feio, 19/11).
# Os personagens se diferenciam mais pela voz do banco e pelo ritmo.
TOM_AUTO = (0.95, 1.05)
VARIACOES = [(1.0, 1.0), (1.03, 0.97), (0.97, 1.03), (1.05, 1.0), (0.95, 0.98), (1.02, 1.06), (0.98, 0.94),
             (1.04, 1.03), (0.96, 1.02), (1.01, 0.93)]
PRIOR = {"s": {"m": 0.3, "f": 0.0}, "i": {"crianca": 0.0, "adulto": 0.6, "idoso": 0.0}}


def eh_plural(nome):
    """ "Turistas", "Policiais", "Pessoas locais", "Banda": varias pessoas. Nome proprio terminado
    em s ("Marcus", "Douglas") nao e grupo."""
    from .util import normalizar
    p = normalizar((nome or "").split()[0] if (nome or "").split() else "")
    if p in ("banda", "plateia", "multidao", "galera", "turma", "gente", "equipe", "torcida", "gangue",
             "tripulacao", "patrulha", "todos", "todas", "grupo", "coro"):
        return True
    return len(p) >= 5 and p.endswith("s") and p not in nomes_proprios()


def eh_generico(nome):
    """Nome que o jogo da para gente diferente: "Pessoa desconhecida", "Pessoa local", "Turista", "Policial"."""
    from .tela import eh_figurante
    return eh_figurante(nome) or (nome or "").lower().split()[:1] in (["policial"], ["policiais"])


class Elenco:
    """Fichas dos personagens de um jogo (vivem no perfil do jogo)."""

    def __init__(self, perfil, banco):
        self.perfil = perfil
        self.banco = banco
        self.trava = threading.RLock()

    # -- pontos -> categoria
    @staticmethod
    def _decidir(pontos):
        s = {k: PRIOR["s"][k] + pontos.get("s", {}).get(k, 0) for k in ("m", "f")}
        i = {k: PRIOR["i"][k] + pontos.get("i", {}).get(k, 0) for k in ("crianca", "adulto", "idoso")}
        # fala da esposa/do marido/dos filhos: nao e crianca
        i["crianca"] -= 2 * pontos.get("i", {}).get("adulto", 0)
        sexo = max(s, key=s.get)
        idade = max(i, key=i.get)

        def certeza(d, k):
            outros = [v for kk, v in d.items() if kk != k]
            return 1 / (1 + math.exp(-(d[k] - max(outros))))

        conf = certeza(s, sexo) * certeza(i, idade)
        return categoria_de(sexo, idade), conf, certeza(s, sexo)

    @staticmethod
    def _certeza_troca(atual, cat, conf, conf_sexo):
        """Certeza para TROCAR de categoria. Se o que muda e o sexo, vale so a certeza do sexo: sem
        pista de idade a certeza total para em ~65% e a troca tardia (>= 70-80%) nunca acontecia
        (19/11: "Segurança" com 15 pontos de homem x 3 de mulher continuou com voz de mulher)."""
        if atual and _sexo_da_categoria(atual) != _sexo_da_categoria(cat):
            return conf_sexo
        return conf

    def _voz_para(self, nome, categoria, f0=None, ocupadas=()):
        """Escolhe a voz da categoria menos usada no jogo e uma variacao de tom/ritmo que
        ninguem usa ainda com essa voz -> nunca dois personagens com a mesma voz.
        f0 (tom da voz ORIGINAL do jogo, Hz): entre as menos usadas, a de tom mais parecido, com um
        ajuste fino de ate +-5% para chegar mais perto."""
        vozes = self.banco.da_categoria(categoria)
        if not vozes:
            return None, 1.0, 1.0
        tom_de = getattr(self.banco, "tom", lambda _v: None)
        if f0:
            pers0 = self.perfil.personagens
            uso0 = {v: 0 for v in vozes}
            for n, f in pers0.items():
                if n != nome and f.get("voz") in uso0:
                    uso0[f["voz"]] += 100 if time.time() - f.get("ultima_t", 0) < 180 else 1
            menor0 = min(uso0.values())
            medidas = [v for v in vozes if uso0[v] == menor0 and tom_de(v)]
            if medidas:
                voz = min(medidas, key=lambda v: abs(math.log(tom_de(v) / f0)))
                tom = round(max(TOM_AUTO[0], min(TOM_AUTO[1], f0 / tom_de(voz))), 2)
                return voz, tom, 1.0
        pers = self.perfil.personagens
        uso = {v: 0 for v in vozes}
        for v in ocupadas:                       # figurantes da cena (nao tem ficha)
            if v in uso:
                uso[v] += 100
        usadas = set()
        for n, f in pers.items():
            if n == nome:
                continue
            if f.get("voz") in uso:
                # quem falou nos ultimos 3 min esta NA CENA: pesa muito mais (o novo nao pode ter a
                # mesma voz de quem esta conversando com ele; medido as 05:11, Anthony = Arthur)
                recente = time.time() - f.get("ultima_t", 0) < 180
                uso[f["voz"]] += 100 if recente else 1
            usadas.add((f.get("voz"), round(f.get("tom", 1), 2), round(f.get("vel", 1), 2)))
        semente = int(hashlib.md5(nome.encode("utf-8")).hexdigest(), 16)
        menor = min(uso.values())
        candidatas = [v for v in vozes if uso[v] == menor]
        voz = candidatas[semente % len(candidatas)]
        # o 1o personagem de cada voz fica com ela "pura"; os seguintes ganham uma variacao livre
        ini = 0 if uso[voz] == 0 else 1 + (semente // 7) % (len(VARIACOES) - 1)
        for k in range(len(VARIACOES)):
            tom, vel = VARIACOES[(ini + k) % len(VARIACOES)]
            if (voz, round(tom, 2), round(vel, 2)) not in usadas:
                return voz, tom, vel
        return voz, round(1.0 + (semente % 11 - 5) / 100, 2), round(1.0 + (semente // 11 % 13 - 6) / 100, 2)

    # -- API
    def ficha(self, nome):
        return self.perfil.personagens.get(nome)

    def observar(self, nome, texto="", visao=None):
        """Junta as pistas desta fala na ficha do personagem. -> ficha (criada se for novo)."""
        with self.trava:
            pers = self.perfil.personagens
            novo = nome not in pers
            f = pers.setdefault(nome, {"categoria": None, "voz": None, "tom": 1.0, "vel": 1.0,
                                       "confianca": 0.0, "fixo": False, "pistas": [], "pontos": {},
                                       "falas": 0, "olhadas": 0, "primeira_vez": time.strftime("%d/%m %H:%M")})
            f["falas"] = f.get("falas", 0) + 1
            f["ultima_t"] = time.time()
            f["ultima_vez"] = time.time()
            reservada = getattr(self.banco, "do_personagem", lambda _n: None)(nome)
            if reservada and not f.get("fixo"):
                # personagem com voz propria no banco (ex.: Lucia): usa ela e trava a ficha
                v = self.banco.vozes[reservada]
                f.update(categoria=v.get("categoria", "mulher"), voz=reservada, tom=1.0, vel=1.0,
                         confianca=1.0, fixo=True, pistas=["voz exclusiva do banco"])
            pistas = []
            if novo or (not f.get("pistas") and not f.get("fixo") and f["falas"] <= 20):
                # ficha antiga sem pista nenhuma: as regras do nome podem ter melhorado ("Garçonete")
                pistas += pistas_nome(nome)
            if eh_generico(nome):
                # "Pessoa desconhecida" e muita gente: um "obrigada" de uma deixou TODAS com voz de mulher
                # (24/11). A pista do texto vale so para quem falou (Nucleo._voz_do_figurante)
                if not f.get("sem_texto"):
                    f["sem_texto"] = True
                    if not f.get("ouvidas") and not f.get("fixo") and not novo:
                        f["pontos"], f["pistas"], f["mudou_tarde"] = {}, [], False
                        f["falas"] = min(f["falas"], 1)
                        pistas += pistas_nome(nome)
            elif not eh_plural(nome):
                # grupo ("Turistas", "Policiais"): cada fala e de uma pessoa diferente; "Eu sou velha!"
                # de uma turista deixava todos os turistas com voz de idosa (22/11)
                pistas += pistas_texto(texto)
            if visao:
                pistas += pistas_visao(visao)
                f["olhadas"] = f.get("olhadas", 0) + 1
            pontos = f.setdefault("pontos", {})
            for dim, val, peso, motivo in pistas:
                d = pontos.setdefault(dim, {})
                d[val] = round(d.get(val, 0) + peso, 2)
                if motivo not in f["pistas"]:
                    f["pistas"] = (f["pistas"] + [motivo])[-8:]
            if not f.get("fixo"):
                cat, conf, conf_s = self._decidir(pontos)
                g = sexo_do_nome(nome)
                forcado = False
                if g and _sexo_da_categoria(cat) != g:
                    cat = categoria_de(g, IDADE[cat])
                    forcado = _sexo_da_categoria(f.get("categoria")) != g
                f["confianca"] = round(conf, 2)
                # troca de voz so no comeco (depois de muitas falas, so se o usuario mudar)
                # ...ou UMA vez mais tarde, se as pistas novas forem fortes (o Jack so chamou "mamãe"
                # depois de 6 falas e ficou com voz de homem adulto)
                troca = self._certeza_troca(f.get("categoria"), cat, conf, conf_s)
                tarde = (f["falas"] > 6 and troca >= 0.7 and not f.get("mudou_tarde") and not f.get("fixo"))
                if tarde and f["falas"] > 20 and f.get("categoria") and _sexo_da_categoria(f["categoria"]) == _sexo_da_categoria(cat):
                    tarde = False          # depois de 20 falas a idade nao muda mais (Brian e Lori, 24/11)
                if cat != f.get("categoria") and (f.get("categoria") is None or f["falas"] <= 6 or tarde or forcado):
                    if f["falas"] > 6:
                        f["mudou_tarde"] = True
                    if f.get("categoria"):
                        log(f"🔄 {nome}: agora parece {ROTULOS[cat].lower()} (antes {ROTULOS[f['categoria']].lower()}).")
                    f["categoria"] = cat
                    f["voz"], f["tom"], f["vel"] = self._voz_para(nome, cat)
            if not f.get("voz") or f["voz"] not in self.banco.vozes:
                f["voz"], f["tom"], f["vel"] = self._voz_para(nome, f["categoria"])
            if not f.get("fixo"):
                # fichas antigas tinham tom automatico ate 0,88-1,13 (voz fina/feia); o do usuario fica
                f["tom"] = max(TOM_AUTO[0], min(TOM_AUTO[1], float(f.get("tom", 1.0))))
            try:
                from .diagnostico import diag
                if novo or pistas:
                    diag.ev("ficha", nome=nome, novo=novo, categoria=f["categoria"], voz=f["voz"],
                            confianca=f["confianca"], pistas=[m for *_, m in pistas], pontos=pontos)
            except Exception:
                pass
            if novo:
                v = self.banco.vozes.get(f["voz"], {})
                log(f"🆕 Personagem novo: {nome} → {ROTULOS[f['categoria']]} "
                    f"({f['confianca'] * 100:.0f}% de certeza), voz {v.get('nome', f['voz'])}"
                    + (f" [{', '.join(f['pistas'][:3])}]" if f["pistas"] else ""), tipo="novo")
            self.perfil.salvar()
            return f

    def ouvir(self, nome, res):
        """Soma na ficha o que a voz original do jogo disse (homem/mulher/crianca). So as 6 primeiras
        falas ouvidas contam (depois a ficha ja esta decidida e nao fica mudando de voz)."""
        with self.trava:
            f = self.perfil.personagens.get(nome)
            if not f or f.get("fixo") or f.get("ouvidas", 0) >= 6:
                return f
            pistas = pistas_voz(res)
            g = sexo_do_nome(nome)
            if g:
                pistas = [pp for pp in pistas if not (pp[0] == "s" and pp[1] != g)]
            f0m = self._registrar_tom(f, res)
            if not pistas:
                if f0m and self._trocar_por_tom(nome, f, f0m):
                    self.perfil.salvar()
                return f
            f["ouvidas"] = f.get("ouvidas", 0) + 1
            pontos = f.setdefault("pontos", {})
            for dim, val, peso, motivo in pistas:
                d = pontos.setdefault(dim, {})
                d[val] = round(d.get(val, 0) + peso, 2)
                f["pistas"] = (f.get("pistas", []) + [motivo])[-8:]
            cat, conf, conf_s = self._decidir(pontos)
            f["confianca"] = round(conf, 2)
            tarde = f.get("falas", 0) > 6
            troca = self._certeza_troca(f.get("categoria"), cat, conf, conf_s)
            if cat != f.get("categoria") and (not tarde or (troca >= 0.8 and not f.get("mudou_tarde"))):
                if tarde:
                    f["mudou_tarde"] = True
                if f.get("categoria"):
                    log(f"🎧 {nome}: pela voz original parece {ROTULOS[cat].lower()} "
                        f"(antes {ROTULOS[f['categoria']].lower()}).")
                f["categoria"] = cat
                f["voz"], f["tom"], f["vel"] = self._voz_para(nome, cat, f0m)
                if f0m:
                    f["voz_por_tom"] = True
            elif f0m:
                self._trocar_por_tom(nome, f, f0m)
            try:
                from .diagnostico import diag
                diag.ev("ficha_voz", nome=nome, categoria=f["categoria"], voz=f["voz"], confianca=f["confianca"],
                        pistas=[m for *_, m in pistas], pontos=pontos)
            except Exception:
                pass
            self.perfil.salvar()
            return f

    @staticmethod
    def _registrar_tom(f, res):
        """Guarda o tom (Hz) da voz original ouvida nesta fala e devolve a mediana das ultimas."""
        f0 = (res or {}).get("f0")
        if f0 and (res or {}).get("voz_s", 0) >= 0.5:
            f["tons_orig"] = ((f.get("tons_orig") or []) + [round(f0, 1)])[-6:]
        tons = f.get("tons_orig") or []
        return sorted(tons)[len(tons) // 2] if tons else None

    def _trocar_por_tom(self, nome, f, f0):
        """Personagem novo (ate a 3a fala, uma vez so): voz do banco com o tom mais parecido com o da
        voz original. Depois disso a voz nao muda mais (trocar no meio da cena confunde)."""
        if f.get("fixo") or f.get("voz_por_tom") or f.get("falas", 0) > 3:
            return False
        voz, tom, vel = self._voz_para(nome, f.get("categoria"), f0)
        f["voz_por_tom"] = True
        if voz and (voz, tom) != (f.get("voz"), f.get("tom")):
            f["voz"], f["tom"], f["vel"] = voz, tom, vel
            v = self.banco.vozes.get(voz, {})
            log(f"🎚 {nome}: voz original ~{f0:.0f} Hz → voz {v.get('nome', voz)} "
                f"(~{getattr(self.banco, 'tom', lambda _v: 0)(voz) or 0:.0f} Hz, tom {tom:.2f})")
        return True

    def variante(self, quem, categoria, f0=None):
        """Nome generico usado por gente diferente ("Pessoa desconhecida" homem E mulher no GTA 6):
        a escuta ouviu o sexo OPOSTO ao da ficha -> ficha "Pessoa desconhecida (mulher)" com voz propria."""
        with self.trava:
            pers = self.perfil.personagens
            nome = f"{quem} ({'mulher' if _sexo_da_categoria(categoria) == 'f' else 'homem'})"
            novo = nome not in pers
            f = pers.setdefault(nome, {"categoria": categoria, "voz": None, "tom": 1.0, "vel": 1.0,
                                       "confianca": 1.0, "fixo": False, "pistas": ["voz original"], "pontos": {},
                                       "falas": 0, "olhadas": 0, "variante_de": quem,
                                       "primeira_vez": time.strftime("%d/%m %H:%M")})
            f["falas"] = f.get("falas", 0) + 1
            f["ultima_t"] = f["ultima_vez"] = time.time()
            if f0:
                f["tons_orig"] = ((f.get("tons_orig") or []) + [round(f0, 1)])[-6:]
            if not f.get("voz") or f["voz"] not in self.banco.vozes:
                f["voz"], f["tom"], f["vel"] = self._voz_para(nome, f["categoria"], f0)
                f["voz_por_tom"] = bool(f0)
            if novo:
                v = self.banco.vozes.get(f["voz"], {})
                log(f"🎧 {quem}: essa voz é de {'mulher' if _sexo_da_categoria(categoria) == 'f' else 'homem'} "
                    f"→ {nome}, voz {v.get('nome', f['voz'])}", tipo="novo")
            self.perfil.salvar()
            return nome, f

    def anonimo(self, categoria, f0=None):
        """Fala SEM nome (legenda de GTA, filme...) em que a voz original foi reconhecida -> ficha
        "Homem (pela voz)", "Mulher (pela voz)"... com voz propria (diferente dos personagens com
        nome que estao na cena). Corrigindo no painel, a correcao vale para as proximas."""
        with self.trava:
            pers = self.perfil.personagens
            nome = f"{ROTULOS[categoria]} (pela voz)"
            novo = nome not in pers
            f = pers.setdefault(nome, {"categoria": categoria, "voz": None, "tom": 1.0, "vel": 1.0,
                                       "confianca": 1.0, "fixo": False, "pistas": ["voz original"], "pontos": {},
                                       "falas": 0, "olhadas": 0, "anonimo": True,
                                       "primeira_vez": time.strftime("%d/%m %H:%M")})
            f["falas"] = f.get("falas", 0) + 1
            f["ultima_t"] = f["ultima_vez"] = time.time()
            if not f.get("voz") or f["voz"] not in self.banco.vozes:
                f["voz"], f["tom"], f["vel"] = self._voz_para(nome, f["categoria"], f0)
            if novo:
                v = self.banco.vozes.get(f["voz"], {})
                log(f"🎧 Voz original reconhecida: {nome} → voz {v.get('nome', f['voz'])}", tipo="novo")
            self.perfil.salvar()
            return nome, f

    def corrigir(self, nome, categoria=None, voz=None, tom=None, vel=None):
        """O usuario corrigiu no painel: trava a ficha."""
        with self.trava:
            f = self.perfil.personagens.get(nome)
            if not f:
                return None
            if categoria and categoria in CATEGORIAS and categoria != f.get("categoria"):
                f["categoria"] = categoria
                f["voz"], f["tom"], f["vel"] = self._voz_para(nome, categoria)
            if voz and voz in self.banco.vozes:
                f["voz"] = voz
            if tom is not None:
                f["tom"] = max(0.75, min(1.35, float(tom)))
            if vel is not None:
                f["vel"] = max(0.7, min(1.4, float(vel)))
            f["fixo"] = True
            f["confianca"] = 1.0
            self.perfil.salvar()
            return f

    def trocar_voz_desligada(self, vid):
        """A voz `vid` foi desligada no painel ("não usar"): os personagens que usavam ela (e nao
        foram travados pelo usuario) ganham outra voz da mesma categoria."""
        with self.trava:
            for nome, f in self.perfil.personagens.items():
                if f.get("voz") == vid and not f.get("fixo"):
                    f["voz"], f["tom"], f["vel"] = self._voz_para(nome, f.get("categoria"))
            self.perfil.salvar()

    def esquecer(self, nome):
        with self.trava:
            self.perfil.personagens.pop(nome, None)
            self.perfil.salvar()
