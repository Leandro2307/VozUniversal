# -*- coding: utf-8 -*-
"""
Testes rapidos (sem placa de video, sem tela) com casos REAIS que apareceram nos testes ao vivo.
Rode depois de mexer no codigo:   python testes\\unitarios.py
"""
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from nucleo.identidade import pistas_nome, pistas_texto           # noqa: E402
from nucleo.leitor import dividir_frases                          # noqa: E402
from nucleo.tela import (Dicionario, achar_legenda, caixa_alta, eh_interface, juntar_mesma_linha, limpar,  # noqa: E402
                         lixo_ocr, rotulos, separar_nome, DICA_CONTROLE)
from nucleo.vozes import MotorClonada, preparar_fala               # noqa: E402

dic = Dicionario()
falhas = []


def confere(nome, obtido, esperado):
    if obtido != esperado:
        falhas.append(f"{nome}: esperado {esperado!r}, veio {obtido!r}")


def L(t, x0=10, x1=None, y=0):
    return (t, x0, y, x1 or x0 + len(t) * 9, y + 20)


# ---- quem fala (nome no comeco da legenda)
casos_nome = [
    ("Swanson: A Abigail disse que ele tá morrendo, Dutch.", "Swanson"),
    ("l)utch: Deixem que eu cuido disso.", "Dutch"),
    ("I.enny: Tô escorregando!", "Lenny"),
    ("liosea: Tão inútil, não.", "Hosea"),
    ("I)utchí Isso, tire-o daqui.", "Dutch"),
    ("Pessoa desconhecida: Mas olha quem tá aqui...", "Pessoa desconhecida"),
    ("Guarda 2: Eu trabalho para o Cornwall.", "Guarda 2"),
    ("Ele disse: vamos embora.", ""),
    ("Atenção: o portão vai fechar.", ""),
    ("Capítulo 2: Mirante Horseshoe", ""),
    ("Sinopse: Depois que um assalto dá errado", ""),
    ("São 10:30 da manhã.", ""),
    ("Ninguém( sabe disso.", ""),
    ("- Ilosea: Ê melhor usar uma arma.", "Hosea"),
    ("Pessoa desconhecida 2: Saia daqui, amigo.", "Pessoa desconhecida 2"),
    ("- Não sei.", ""),
]

# nome muito estragado pelo OCR -> personagem ja conhecido
from nucleo.nucleo import Nucleo   # noqa: E402


class _Perfil:
    personagens = {"Arthur": {}, "Hosea": {}, "Dutch": {}, "Lenny": {}}


_n = Nucleo.__new__(Nucleo)
_n.perfil = _Perfil()
_n.dic = dic
for lido, certo in [("Aflhnr", "Arthur"), ("Allhur", "Arthur"), ("Imtny", "Lenny"), ("Dulch", "Dutch"),
                    ("Hosea", "Hosea"), ("Abigail", "Abigail"), ("Javier", "Javier")]:
    confere(f"nome conhecido {lido}", _n._nome_canonico(lido), certo)
for t, esperado in casos_nome:
    confere(f"nome em {t!r}", separar_nome([L(t)])[0], esperado)

# legendas empilhadas / nome no meio
confere("empilhadas", separar_nome([L("Dutch: Bom, antes de mais nada...", y=0), L("Dutch: e vai dar um jeito.", y=30)]),
        ("Dutch", [("e vai dar um jeito.",) + L("x", y=30)[1:]][0:0] or separar_nome([L("Dutch: e vai dar um jeito.", y=30)])[1]))
confere("nome no meio", separar_nome([L("...encontramos um deles. Arthur: Nesse frio?")])[0], "Arthur")
confere("nome conhecido sem pontuacao antes", separar_nome([L("Nossas necessidades, equipamentos Dutch: e uma saída.")])[0], "Dutch")

# nome em outra cor (pedacos separados na mesma linha)
for esq, dir_, esperado in [("Dutclv", "Vasculhem os corpos!", "Dutclv"), ("Hill(", "Reconhece algum deles?", "Hill"),
                            ("Eu", "não sei o que fazer.", ""), ("Derrote", "O atacante.", "")]:
    j = juntar_mesma_linha([L(esq, 10, 80, 100), L(dir_, 90, 400, 100)], 1300)
    confere(f"nome colorido {esq!r}", separar_nome(j)[0], esperado)

# ---- filtros do que NAO e legenda
for t, esperado in [("RICK STIRLING VALMOR GARCIA", True), ("JAMES WHITLHOFT", True), ("MICHAEL KANE", True),
                    ("NÃO ACREDITO NISSO", False), ("EU VOU TE MATAR", False)]:
    confere(f"creditos {t!r}", caixa_alta(t, dic), esperado)
for t, esperado in [("Q Pesquisar", True), ("Mostrar mais", True), ("651 mil visualizações há 3 anos", True),
                    ("Press Esc to exit full screen", True), ("Vamos pesquisar a cabana.", False),
                    ("A tela cheia de gente.", False), ("Dutch: Olá?", False)]:
    confere(f"interface {t!r}", eh_interface(t), esperado)
for t, esperado in [("Cadência Recarga Precisão Condição REGULAR", True), ("Bom te ver, Brian.", False)]:
    confere(f"rotulos {t!r}", rotulos(t), esperado)
for t, esperado in [("Aperte O para acalmar o cavalo.", True), ("Segure para mirar.", True),
                    ("Use isso com cuidado.", False), ("Investigue o celeiro.", False)]:
    confere(f"dica {t!r}", bool(DICA_CONTROLE.match(t)), esperado)
for t, lixo in [("Pez, c uisar", True), ("Arthur? Hosea?", False), ("Oi, Lori!", False)]:
    r, tot = lixo_ocr(t, dic)
    confere(f"lixo {t!r}", bool(tot and r / tot > 0.6 and tot <= 6), lixo)

# ---- conserto do texto lido
for t, esperado in [("Vocétá bem?", "Você tá bem?"), ("Comovocé tá aí?", "Como você tá aí?"),
                    ("É oque a gente tá fazendo.", "É o que a gente tá fazendo."),
                    ("Arthur, Lenny e Javier.", "Arthur, Lenny e Javier."),
                    ("Eles são títulos ao portador.", "Eles são títulos ao portador."),
                    ("Tào inútil, nào.", "Tão inútil, não."), ("Ele está à esquerda.", "Ele está à esquerda."),
                    ("Born, vamos ver.", "Bom, vamos ver."), ("Bern, conectei o fio.", "Bem, conectei o fio."),
                    ("Não me afundar ei mais, senhor.", "Não me afundarei mais, senhor."), ("1--losea, Bill, juntem-se à festa.", "Hosea, Bill, juntem-se à festa."),
                    ("aquele é 1--lobart Crawley...", "aquele é Hobart Crawley..."), ("Deportaçào?", "Deportação?"), ("Vou falar à ela.", "Vou falar à ela.")]:
    confere(f"conserto {t!r}", dic.consertar(t), esperado)

# frases da voz clonada que davam IndexError (sessao real das 03:31)
_m = MotorClonada.__new__(MotorClonada)
for t in ["Born. vamos ver se conseguimos rastreá lo. mas...", "Então, hã, quem vai dizer a ele que não conseguimos. nada pra comer?",
          "Mas se a gente fizer... a gente entra com tudo e resolve isso do jeito que a gente sabe. Certo?", "Sim."]:
    try:
        confere(f"frases da voz {t[:30]!r}", bool(_m._frases(preparar_fala(t))), True)
    except Exception as e:
        falhas.append(f"frases da voz {t[:30]!r}: {e!r}")
for t, esperado in [("0h... isso é...", "Oh... isso é..."), ("01?", "Oi?"), ("Faltam 01 dia", "Faltam 01 dia")]:
    confere(f"limpar {t!r}", limpar(t), esperado)

# ---- frases e voz
confere("abreviacao", dividir_frases("Srta. Jones, traga todos os cobertores."), ["Srta. Jones, traga todos os cobertores."])
confere("expande Sr.", preparar_fala("Sr. Pearson, veja."), "Senhor Pearson, veja.")
confere("sem ponto final", MotorClonada._sem_ponto("Cuidado com a ponte."), "Cuidado com a ponte")
confere("frase longa quebrada", all(len(p) <= 180 for p in MotorClonada._quebrar("palavra " * 60)), True)

# ---- sexo pelo nome e pelo texto
for n, s in [("Susan", "f"), ("Abigail", "f"), ("Hosea", "m"), ("Dutch", "m"), ("Srta. Jones", "f"), ("Vovó Apotecária", "f")]:
    confere(f"sexo {n}", next((v for d, v, *_ in pistas_nome(n) if d == "s"), None), s)
confere("obrigada", [v for d, v, *_ in pistas_texto("Muito obrigada!") if d == "s"], ["f"])

# ---- OCR piscando (sequencia real do RDR2): nao pode repetir a frase
from nucleo.leitor import Leitor   # noqa: E402
from nucleo.util import PADRAO     # noqa: E402
seq = [(0.0, "É assim que você se vê, não é? Como um maníaco?"), (0.1, "soo 62 CONO.k"),
       (0.2, "É assim que você se vê, não é? Como um maníaco?e"), (0.35, "t assim você se vê, é? como um maníaco?"),
       (0.6, "soo e."), (0.7, "É assim que você se vê, não é? Como um maníaco?"), (0.8, "'eq. CONO"),
       (0.95, "É assim que você se vê, não é? Como um maníaco?"), (1.3, ""),
       (1.5, "É assim que você se vê, não é? Como um maníaco?")]
lt, falado, i, t = Leitor(dict(PADRAO)), [], 0, 0.0
while t < 3.0:
    while i + 1 < len(seq) and seq[i + 1][0] <= t:
        i += 1
    falado += [f for f, _, _ in lt.tick(seq[i][1], t)]
    t += 0.11
confere("OCR piscando nao repete", " ".join(falado), "É assim que você se vê, não é? Como um maníaco?")


# "Pessoa desconhecida 1/2" sao pessoas diferentes, mesmo com sujeira do OCR antes
for t, esperado in [("V)essoa desconhecida 2: Felizmente pra vocês dois.", "Pessoa desconhecida 2"),
                    ("-4 Pessoa desconhecida 2: Consegue imaginar?", "Pessoa desconhecida 2"),
                    ("av-Pessoa desconhecida 1: E agora você é", "Pessoa desconhecida 1"),
                    ("Pessoa desconhecida: Sente-se.", "Pessoa desconhecida")]:
    confere(f"pessoa desconhecida {t[:25]!r}", separar_nome([(t, 0, 0, 300, 20)])[0], esperado)

# OCR piscando "fechava" a frase numa palavra que nunca termina frase ("...olhada nesse." + "monstro.")
lt = Leitor(dict(PADRAO))
seq = [(74.69, "Jogue-o aqui, no chão. Quero dar uma boa olfiada nesse"),
       (74.96, "Jogue-o aqui, no chão. Quero dar uma boa olhada nesse monstro."),
       (75.32, "Jogue-o aqui, no chão. Quero dar uma boa olhada nesse"),
       (75.42, "Jogue-o aqui, no chão. Quero dar uma boa olhada nesse. Po há o A chão.'"),
       (75.52, "Jogue-o aqui, no chão. Quero dar uma boa olhada nesse monstro."),
       (76.0, "Jogue-o aqui, no chão. Quero dar uma boa olhada nesseL monstro."),
       (76.34, "Jogue-o aqui, no chão. Quero dar uma boa olhada nesse monstro.")]
t, i, falado = 74.6, 0, []
while t < 78:
    while i + 1 < len(seq) and seq[i + 1][0] <= t:
        i += 1
    if seq[i][0] <= t:
        falado += [f for f, _, _ in lt.tick(seq[i][1], t)]
    t += 0.11
confere("frase nao termina em 'nesse'", "nesse." not in " ".join(falado) and "nesse monstro." in " ".join(falado), True)

# legenda seguinte que so muda o COMECO e outra fala (nao a mesma legenda continuando)
for seg, esperado in [("Tipo, eu nem quero ouvir essa merda.", 2), ("Wano... eu nem quero ouvir essa merda.", 1)]:
    lt, falado, t = Leitor(dict(PADRAO)), [], 0.0
    while t < 6:
        falado += [f for f, _, _ in lt.tick("Mano... eu nem quero ouvir essa merda." if t < 2.5 else seg, t)]
        t += 0.11
    confere(f"so o comeco muda: {seg[:12]!r}", len(falado), esperado)

# OCR piscando no fundo claro (cada leitura perde um pedaco diferente): junta as leituras e fala a
# frase COMPLETA, uma vez so (15/11, GTA 6: saia "Sabe, o você tá ... já tá bem vamos saindo?")
from nucleo.tela import Dicionario as _D   # noqa: E402
_D()
seq = [(69.546, "Sabe, o que você ta vestindo agora já tá bem vamos saindo?"),
       (69.686, "Sabe, oq e você tá vestindo agora lá tá bem bo ito, então... vamos saindo?"),
       (69.764, "Sabe, oq e você tá vestindo agora já tá bem bo ito, então... vamos saindo?"),
       (69.88, "Sabe, oq e você tá vestindo agora já tá bem bo vamos saindo?"),
       (70.025, "Sabe, o que você tá vestindo agora já tá bemb vamos saindo?"),
       (70.107, "Sabe, o você tá vestindo agora já tá bem vamos saindo?"),
       (70.2, "Sabe, o você tá vestindo agora já tá bem vamos saindo?"),
       (72.0, "")]
lt, falado, i, t = Leitor(dict(PADRAO)), [], -1, 69.5
while t < 73:
    while i + 1 < len(seq) and seq[i + 1][0] <= t:
        i += 1
    if i >= 0:
        falado += [f for f, _, _ in lt.tick(seq[i][1], t)]
    t += 0.11
confere("junta leituras do OCR piscando", falado,
        ["Sabe, o que você tá vestindo agora já tá bem bonito, então... vamos saindo?"])

# nome escrito no meio de uma fala ("O Signor Bronte vai ficar...") nao vira outro da lista ("Bonnie")
_n.palavras_vistas = {"bronte": 0.0, "luca": 0.0}
confere("Bronte visto no texto", _n._nome_canonico("Bronte"), "Bronte")
confere("Luca visto no texto", _n._nome_canonico("Luca"), "Luca")
_n.palavras_vistas = {}

# painel do jogo em maiusculas (Cyberpunk) nao e fala; grito em maiusculas e
from nucleo.tela import caixa_alta   # noqa: E402
for t, esperado in [("SISTEMA OE APOIO VITAL:", True), ("ENVIANDO SINAL OE EMERGÊNCIA ERRO ERRO 23a", True),
                    ("E TIMATIVA DÊ CHEGADA: 191 s", True), ("NÃO ACREDITO NISSO!", False),
                    ("SOCORRO! ME AJUDA!", False), ("JACKIE: Pega a seringa!", False)]:
    confere(f"maiusculas {t!r}", caixa_alta(t, dic), esperado)

# barra de comandos do jogo (Zelda) nao e fala
from nucleo.tela import eh_barra_de_comandos   # noqa: E402
for t, esperado in [("Mover para frente trás Co Girar (segurar) n Cancelar", True), ("Girar na vertical", True),
                    ("Mover para frente trás 020", True), ("Girar (Segurar): Separar Q Cancelar O", True),
                    ("Eu estava esperando por você.", False), ("Agora, é um lugar solitário", False),
                    ("Use o laço", False), ("Tilly e diga pro resto dos primos dele", False),
                    ("Acoplar um material 020", True), ("Vamos!", False)]:
    confere(f"barra de comandos {t!r}", eh_barra_de_comandos(t), esperado)
confere("item em maiusculas", caixa_alta("OFERENDA LUMINOSA", dic), True)

# palavra sozinha: fala de verdade ("Vamos.") x botao/rotulo ("Use") x pedaco do OCR ("ão.")
from nucleo.tela import palavra_que_e_fala   # noqa: E402
for t, esperado in [("Vamos.", True), ("Vamos!", True), ("Não.", True), ("Valeu.", True), ("Oi.", True),
                    ("Amigão...", True), ("Ei…", True), ("Sério?", True), ("Uhum.", True), ("\"Certo.\"", True),
                    ("Use", False), ("Vamos", False), ("CÂMERA", False), ("ão.", False), ("erda.", False),
                    ("bar.", False), ("Susan:", False), ("000.", False), ("HRP.", False), ("A.", False)]:
    confere(f"palavra solta {t!r}", palavra_que_e_fala(t), esperado)
confere("grito sem ponto", caixa_alta("NÃO ACREDITO NISSO", dic), False)

# ---- escuta da voz original: legenda SEM nome vira "Homem/Mulher (pela voz)"; incerta fica no narrador
from nucleo.identidade import Elenco, pistas_voz   # noqa: E402


class _PerfilE:
    def __init__(self):
        self.personagens = {}

    def salvar(self):
        pass


class _Banco:
    vozes = {v: {"nome": v} for v in ("homem_1", "homem_2", "mulher_1", "mulher_2", "menino_1", "menina_1",
                                      "idoso_1", "idosa_1", "narrador")}

    def da_categoria(self, c):
        return [v for v in self.vozes if v.startswith(c + "_")]


class _Escuta:
    ativa = True

    def __init__(self, res):
        self.res = res

    def ouvir(self, visto, ate=None, esperar=0.0, minimo=0.45):
        return dict(self.res)


def _res(sexo, certeza, crianca=0.0, voz_s=1.0):
    return {"sexo": sexo, "p_m": 0.9 if sexo == "m" else 0.1, "crianca": crianca, "idade": 35.0,
            "voz_s": voz_s, "certeza": certeza, "rms": 0.01}


_e = Nucleo.__new__(Nucleo)
_e.cfg = {"escuta": True, "escuta_espera_s": 0.0}
_e.perfil = _PerfilE()
_e.elenco = Elenco(_e.perfil, _Banco())
_e._voz_pag = {}
_e.emitir = lambda *a, **k: None
_e.personagens = lambda: []
import time as _t   # noqa: E402
_e.escuta = _Escuta(_res("m", 0.9))
r = _e._resolver_voz(1, "Ei, que porra é essa?", "narrador", 1.0, 1.0, "", "narrador", _t.time())
confere("legenda sem nome, voz de homem", (r[3], r[4], r[0].startswith("homem")) if r else None,
        ("Homem (pela voz)", "homem", True))
_e.escuta = _Escuta(_res("f", 0.8))
confere("pedaco da MESMA legenda nao troca de voz", _e._resolver_voz(1, "...continua", "narrador", 1, 1, "", "narrador",
                                                                     _t.time())[3], "Homem (pela voz)")
r = _e._resolver_voz(2, "Mais três champanhes, obrigada.", "narrador", 1.0, 1.0, "", "narrador", _t.time())
confere("legenda sem nome, voz de mulher", (r[3], r[0].startswith("mulher")) if r else None, ("Mulher (pela voz)", True))
# legenda com duas pessoas ("- Isso. - E você é o motorista?"): a 2a parte sai com a voz oposta
_e._oposto = {21: 20}
_e._voz_pag[20] = ("homem_1", 1.0, 1.0, "Homem (pela voz)", "homem")
r = _e._resolver_voz(21, "E você é o motorista?", "narrador", 1, 1, "", "narrador", _t.time())
confere("2a pessoa do dialogo com voz oposta", r[4] if r else None, "mulher")
confere("separa '- A. - B.'", Nucleo._RE_DIALOGO.match("- Isso. - E você é o motorista?").groups(),
        ("Isso.", "E você é o motorista?"))
confere("nao separa fala com um travessao", Nucleo._RE_DIALOGO.match("- Tipo, eu nem quero ouvir essa merda."), None)
_e.escuta = _Escuta(_res("m", 0.1))
confere("voz incerta fica no narrador", _e._resolver_voz(3, "Hã.", "narrador", 1, 1, "", "narrador", _t.time()), None)
# sem certeza, mas pendendo CLARAMENTE para um lado (certeza 0,2+): usa o palpite (15/11: "Lantejoulas?"
# pendia para mulher e saia na voz de homem)
_e.escuta = _Escuta(_res("f", 0.25))
r = _e._resolver_voz(5, "Lantejoulas?", "narrador", 1, 1, "", "narrador", _t.time())
confere("palpite da voz (mulher, pouca certeza)", r[3] if r else None, "Mulher (pela voz)")
_e.escuta = _Escuta(_res(None, 0.0, voz_s=0.0))
confere("sem fala (so musica) fica no narrador", _e._resolver_voz(4, "Polícia!", "narrador", 1, 1, "", "narrador",
                                                                  _t.time()), None)
# personagem com nome novo: a voz original decide a 1a voz dele
_e.escuta = _Escuta(_res("f", 0.9))
_e.elenco.observar("Lu")                                # nome sem pista nenhuma -> homem (padrao)
r = _e._resolver_voz(5, "Cobertura!", "homem_1", 1, 1, "Lu", "homem", _t.time())
confere("nome novo + voz de mulher -> mulher", r[4] if r else None, "mulher")
confere("pista de voz fraca nao vale", pistas_voz(_res("m", 0.1)), [])

# OCR comeu a 1a letra (legenda branca sobre fundo colorido, GTA V 14/11)
for t, esperado in [("o roblema de lidar", "o problema de lidar"), ("com as essoas", "com as pessoas"),
                    ("uando todo mundo", "quando todo mundo"), ("o osso quebrou", "o osso quebrou"),
                    ("Arthur e Dutch", "Arthur e Dutch")]:
    confere(f"letra perdida {t!r}", dic.consertar(t), esperado)
confere("outra leitura viu a 1a letra", dic.fundir("osso disfarce vai ser", "Nosso disfarce vai ser"),
        "Nosso disfarce vai ser")

# ---- sessao de 18/11 (GTA 6 no PS5, 2h16): casos reais
# marcacao de idioma com o "[" lido como letra/numero, e no meio da legenda
for t, esperado in [("I Espanhol Um café, por favor.", "Um café, por favor."),
                    ("3 Espanhol Esses filhotes são maiores que um pitbull.", "Esses filhotes são maiores que um pitbull."),
                    ("Espanhol Bom dia.4 Espanhol Bom did.", "Bom dia. Bom did."),
                    ("Ele fala espanhol. Eu não.", "Ele fala espanhol. Eu não."), ("Inglês? Não falo.", "Inglês? Não falo.")]:
    confere(f"idioma {t[:25]!r}", limpar(t), esperado)
# virgula grudada no meio da palavra
for t, esperado in [("Agora não, t,á?", "Agora não, tá?"), ("Droga, eu devia ter pedido r,nais.", "Droga, eu devia ter pedido mais."),
                    ("A gen,te vai só o quê?", "A gente vai só o quê?"), ("Custa 1,5 mil.", "Custa 1,5 mil."),
                    ("Suba em todas elas evocê,revelará o mapa.", "Suba em todas elas e você, revelará o mapa.")]:
    confere(f"virgula {t[:25]!r}", dic.consertar(t), esperado)
# cargo com 2a palavra minuscula no meio da legenda (era falado na voz de quem falou antes)
for t, esperado in [("Foi pega por multa de trânsito com dois baseados. Policial penal: Melendez, não me vem com essa cara.",
                     ("Policial penal", "Melendez, não me vem com essa cara.")),
                    ("Dinheiro no balcão, agora, porra!' Pessoa local: Que bairro de merda.", ("Pessoa local", "Que bairro de merda.")),
                    ('adam smith a san hages "benta gatei Pessoa desconhecida: Ok, acho que tá tudo bem.',
                     ("Pessoa desconhecida", "Ok, acho que tá tudo bem.")),
                    ("Presta atenção: isso é sério.", ("", "Presta atenção: isso é sério.")),
                    ("Eu falei com o Gerente: ele disse que não.", ("", "Eu falei com o Gerente: ele disse que não.")),
                    ("Lembra disso: nada de gracinha.", ("", "Lembra disso: nada de gracinha."))]:
    nm, corpo = separar_nome([L(t)])
    confere(f"cargo no meio {t[:30]!r}", (nm, " ".join(c[0] for c in corpo)), esperado)
confere("linha de baixo comeca com cargo", separar_nome([L("Foi pega por multa.", y=0), L("Policial penal: Mãos na parede.", y=30)])[0],
        "Policial penal")

# aviso/texto legal comprido e creditos em ingles nao sao legenda; legenda comprida de verdade e
from PIL import Image as _Img   # noqa: E402
_img = _Img.new("RGB", (1300, 300))


def _bloco(t, y=200):
    return [(t, 650 - len(t) * 3, y, 650 + len(t) * 3, y + 24)]


_legal = ("1997 - 2026. Rockstar Games, Grand Theft Auto, Grand Theft Auto VI, VI, Vice City e logotipos relacionados são "
          "marcas comerciais e direitos autorais da Take-Two Interactive Software, Inc. Todas as outras marcas comerciais "
          "pertencem aos seus respectivos donos. Todos os direitos reservados.")
confere("texto legal comprido", achar_legenda(_img, linhas=_bloco(_legal), dic=dic), None)
confere("creditos em ingles", achar_legenda(_img, linhas=_bloco("den11ifen xalbe manx adam san dan dan chew Rowan haa,i nab spampmara"),
                                            dic=dic), None)
_farcry = ("Vá, use as torres para mapear a ilha e localizar seus homens. Os encriptadores bloqueiam o acesso. "
           "Nosso povo não está interessado nesses dispositivos.")
confere("legenda comprida de verdade", bool(achar_legenda(_img, linhas=_bloco(_farcry), dic=dic)), True)

# nome lido CERTO nao vira outro personagem parecido; erro de OCR continua sendo consertado
class _PerfilGTA:
    personagens = {k: {} for k in ["Jason", "Lucia", "Clarice", "Bonnie", "Kevin", "Antonio", "Stefanie Gates",
                                   "Policial Daniels", "Cal", "Donnie", "Brian", "Pessoa local", "Isabella"]}


_g = Nucleo.__new__(Nucleo)
_g.perfil, _g.dic, _g.palavras_vistas = _PerfilGTA(), dic, {}
for lido, certo in [("Cliente", "Cliente"), ("Connie", "Connie"), ("Antonia", "Antonia"), ("Isabelle", "Isabelle"),
                    ("Stefanie", "Stefanie Gates"), ("Policial penal", "Policial penal"), ("Policial", "Policial"),
                    ("Pessoas locais", "Pessoa local"), ("Cak", "Cal"), ("Lucjp", "Lucia"), ("Donoje", "Donnie"),
                    ("Brjpn", "Brian"), ("D6nnie", "Donnie")]:
    confere(f"nome GTA {lido}", _g._nome_canonico(lido), certo)
# resto de nome cortado e letra solta no comeco da fala
for f, esperado in [("ia: Só água.", "Só água."), ("lá: Vai na minha, ok?", "Vai na minha, ok?"),
                    ("s Não, não, tá de boa.", "Não, não, tá de boa."), ("a gente vai", "a gente vai"),
                    ("e Você?", "e Você?")]:
    confere(f"comeco sujo {f!r}", _g._nome_na_fala(f)[1], esperado)
# nome conhecido colado na fala sem ":" (GTA 6 22/11: saia na voz do narrador)
for f, esperado in [("Jason Você dormiu bem?", ("Jason", "Você dormiu bem?")),
                    ("Lucia Pessoas que não são presas,", ("Lucia", "Pessoas que não são presas,")),
                    ("Pessoa local Que porra que deu em você?", ("Pessoa local", "Que porra que deu em você?")),
                    ("Jason Duval.", ("", "Jason Duval.")),
                    ("Talvez depois que eu buscar a Lucia", ("", "Talvez depois que eu buscar a Lucia"))]:
    confere(f"nome sem dois-pontos {f!r}", _g._nome_na_fala(f), esperado)

# cargo "-ista" nao e masculino nem feminino
confere("motorista sem sexo", [v for d, v, *_ in pistas_nome("Motorista") if d == "s"], [])
confere("Mattia e homem", next((v for d, v, *_ in pistas_nome("Mattia") if d == "s"), None), "m")
confere("banda sem sexo", [v for d, v, *_ in pistas_nome("Banda") if d == "s"], [])
# objetivo grudado no fim da legenda nao ganha o nome de quem falava (22/11 17:30)
import time as _t   # noqa: E402
_g._nomes_hist = [("Lori", _t.time() - 1, "Ei, vamos sentar, amor. Passe um tempo com seus amigos..."),
                  ("", _t.time() - 0.5, "Passe um tempo com seus amigos.")]
confere("objetivo sozinho", _g._objetivo_sozinho("Passe um tempo com seus amigos.", _t.time()), True)
_g._nomes_hist = [("Lucia", _t.time() - 1, "Espere aí, Jason."), ("", _t.time() - 0.5, "Espere aí, Jason.")]
confere("fala com verbo nao e objetivo", _g._objetivo_sozinho("Espere aí, Jason.", _t.time()), False)

# 2a frase da MESMA legenda nao acelera so por ter esperado a 1a tocar (18/11: 204 de 311 aceleradas)
from nucleo.vozes import Narrador   # noqa: E402
_nv = Narrador.__new__(Narrador)
_nv.cfg = {"acelerar_max": 1.5}
_nv.pag, _nv.chegada, _nv.ideal_fim, _nv.mudas = 1, {}, {}, set()
_agora = _t.time()
_nv.ideal_fim[1] = (_agora - 6.0) + 5.4          # legenda vista ha 6 s; a 1a frase tem 5,4 s de fala
_info = {"visto": _agora - 6.0}
_info["ideal"] = _nv._inicio_ideal(1, _info["visto"])
confere("2a frase em dia nao acelera", _nv._ritmo_inicial(1, _info, 2.5), 1.0)
_nv.ideal_fim[1] = (_agora - 6.0) + 2.0           # a legenda inteira esta 4 s atrasada: acelera
_info["ideal"] = _nv._inicio_ideal(1, _info["visto"])
confere("legenda atrasada acelera", 1.2 < _nv._ritmo_inicial(1, _info, 2.5) <= 1.3, True)
_info2 = {"visto": _agora - 2.2}                  # fala curta que so saiu atrasada, ninguem esperando: quase normal
_info2["ideal"] = _nv._inicio_ideal(2, _info2["visto"])
confere("so atrasada, sem fila: pouca pressa", 1.0 < _nv._ritmo_inicial(2, _info2, 1.2) < 1.15, True)
confere("fala nova: inicio ideal e quando apareceu", _nv._inicio_ideal(2, _agora - 1.0), _agora - 1.0)
# a mesma fala lida de novo com 1-2 letras diferentes nao repete
import collections as _col   # noqa: E402
import numpy as np   # noqa: E402
_nv.recentes = _col.deque(maxlen=12)
confere("1a vez fala", _nv._repetido("Ei, essa... essa parece que tá certa."), False)
confere("lida diferente nao repete", _nv._repetido("Ei, essas essa parece que tá certa."), True)
confere("fala parecida mas outra frase", _nv._repetido("Eu não sei o que fazer agora."), False)
confere("outra frase parecida", _nv._repetido("Ninguém sabe o que fazer agora."), False)

# legendas encavaladas: a do MEIO so e pulada se ja estiver atrasada demais (pular sempre perdia 1 de
# cada 7 falas numa conversa rapida, bateria do GTA 6 19/11)
def _narrador_tocando(chegou_9_ha):
    nv = Narrador.__new__(Narrador)
    nv.cfg = {"pular_atrasada_s": 3.0, "pular_atual_apos": 3}
    nv.tocando, nv.acabou_atual, nv.no_toque, nv.ult_fim_toque = 8, False, True, _t.time()
    nv.pular_ate, nv.puladas, nv.mudas, nv.ideal_fim = 0, set(), set(), {}
    agora = _t.time()
    nv.chegada = {8: agora - 5.0, 9: agora - chegou_9_ha, 10: agora}
    nv.pag = 10
    nv._pular_meio()
    return nv


confere("do meio pouco atrasada fica", 9 in _narrador_tocando(0.6).puladas, False)
confere("do meio atrasada demais e pulada", 9 in _narrador_tocando(3.4).puladas, True)
_nv2 = _narrador_tocando(0.6)
confere("a que toca nao e cortada com 2 atras", _nv2.pular_ate, 0)
confere("na hora de tocar: atrasada com legenda nova esperando pula",
        _nv2._atrasada_demais(9, {"visto": _t.time() - 3.5}), True)
confere("na hora de tocar: pouco atrasada toca", _nv2._atrasada_demais(9, {"visto": _t.time() - 1.0}), False)
confere("na hora de tocar: a mais nova nunca pula", _nv2._atrasada_demais(10, {"visto": _t.time() - 9.0}), False)

# figurante (multidao) esperando na fila e pulado bem antes de quem importa
_nv3 = _narrador_tocando(1.4)
confere("pessoa importante 1,4 s atrasada fica", 9 in _nv3.puladas, False)
_nv4 = Narrador.__new__(Narrador)
_nv4.cfg = {"pular_atrasada_s": 3.0, "pular_atual_apos": 3, "pular_figurante_s": 1.0}
_nv4.tocando, _nv4.acabou_atual, _nv4.no_toque, _nv4.ult_fim_toque = 8, False, True, _t.time()
_nv4.pular_ate, _nv4.puladas, _nv4.mudas, _nv4.ideal_fim, _nv4.pags_figurante = 0, set(), set(), {}, {9}
_nv4.chegada = {8: _t.time() - 5.0, 9: _t.time() - 1.4, 10: _t.time()}
_nv4.pag = 10
_nv4._pular_meio()
confere("figurante 1,4 s atrasado e pulado", 9 in _nv4.puladas, True)

# velocidade automatica: segue a fila, volta ao normal sozinha (26/12)
def _na_fila(espera, *letras):
    """Tocando a legenda 1; as outras (com tantas letras) esperam, a 1a delas ha `espera` s."""
    nv = Narrador.__new__(Narrador)
    nv.cfg = {"velocidade": 1.2}
    nv.pag, nv.puladas, nv.mudas, nv.pular_ate = 1 + len(letras), set(), set(), 0
    nv.chegada = {p: _t.time() - espera for p in range(2, nv.pag + 1)}
    nv.letras_pag = dict(enumerate(letras, 2))
    return nv
confere("ninguem esperando: normal", _na_fila(0)._ritmo(1, 3.0, 1.5), 1.0)
confere("1 esperando ha pouco, fala acabando: quase normal", 1.0 < _na_fila(0.5, 30)._ritmo(1, 1.2) < 1.15, True)
confere("1 esperando, 2 s na frente: fala rapida, longe do teto", 1.15 < _na_fila(0.6, 10)._ritmo(1, 2.0) < 1.3, True)
confere("fala que ja vai ser pulada (3 s): pressa de verdade", 1.3 <= _na_fila(1.5, 10)._ritmo(1, 2.0) < 1.5, True)
confere("mais encavalado, mais rapido", _na_fila(0.5, 30, 30)._ritmo(1, 1.2) > _na_fila(0.5, 30)._ritmo(1, 1.2), True)
confere("muito encavalado: so ate o teto", _na_fila(2.0, 60, 60, 60)._ritmo(1, 3.0), 1.5)     # era 1,6 ate 28/12
confere("quase no fim: nao muda", _na_fila(0.5, 30)._ritmo(1, 0.2, 1.2), 1.2)
_nm = _na_fila(5.0, 30)
_nm.mudas = {2}
confere("legenda repetida (muda) nao acelera", _nm._ritmo(1, 3.0), 1.0)
_npg = Nucleo.__new__(Nucleo)
_npg.na_sala, _npg.exe_frente = (lambda: False), "chrome.exe"
_npg.titulo_frente = "Conferir falas - Google Chrome"
confere("a pagina Conferir falas nao e lida", _npg._pagina_sem_video(), True)
# a fala ainda sendo gerada: o que falta e o PREVISTO pelas letras, nao so o 1o pedaco (o ritmo ja comeca certo)
import queue as _fq   # noqa: E402
_nf = _na_fila(0.5, 30)
_nf.audio, _nf._fala_prev = _fq.Queue(), (7, 2.4)
confere("falta = previsto enquanto gera", _nf._falta(1, 7, 0.4, 0.0), 2.4)
confere("previsto desconta o que ja tocou", round(_nf._falta(1, 7, 0.4, 1.0), 2), 1.4)
_nf.audio.put((0, 1, None, 24000, {"id": 7, "fim": True}))
confere("fala toda gerada: falta o que esta na fila", _nf._falta(1, 7, 0.4, 0.0), 0.4)
confere("outra fala: so o gerado", _nf._falta(1, 8, 0.4, 0.0), 0.4)
_r, _passos = 1.4, 0
while _r > 1.04 and _passos < 50:
    _r, _passos = Narrador._proximo_ritmo(_r, 1.0), _passos + 1
confere("volta ao normal em ~1 s, aos poucos", 6 <= _passos <= 12, True)
confere("sobe sem tranco (0,06 por passo)", round(Narrador._proximo_ritmo(1.0, 1.3), 2), 1.06)
# volume da voz clonada: o mesmo ganho do comeco ao fim da fala, aprendido da propria voz (29/12)
from nucleo.vozes import NivelVoz as _NV, ReamostradorFino as _RF, Timbre as _TB, correcao_timbre as _ct, TIMBRE_BANDAS as _TBD   # noqa: E402
# tom da voz clonada com filtro de verdade: o mesmo tamanho do Reamostrador, em pedacos, sem perder o fim
_rf = _RF(0.884)
_x = (np.sin(2 * np.pi * 8000 * np.arange(72000) / 24000) * 0.3).astype(np.float32)     # 8 kHz: onde o simples perdia 3,6 dB
_y = np.concatenate([_rf(_x[a:a + 9000]) for a in range(0, 72000, 9000)] + [_rf.fim()])
confere("tom fino: tamanho certo (com o fim)", abs(len(_y) - int(72000 / 0.884)) <= 2, True)
confere("tom fino: nao come o agudo", abs(20 * np.log10(np.sqrt((_y[4800:-4800] ** 2).mean()) / (0.3 / 2 ** 0.5))) < 0.5, True)
confere("tom 1.0: devolve igual", _RF(1.0)(_x[:100]) is not None and len(_RF(1.0).fim()), 0)
# timbre: a correcao leva a voz gerada para o espectro da amostra, com freio
_ger, _am = np.zeros(len(_TBD) - 1), np.zeros(len(_TBD) - 1)
_ger[-3:] = 10.0                      # chiado sobrando 10 dB nos agudos
_am[9:12] = 20.0                      # amostra com muito mais corpo
_c = _ct(_ger, _am)
confere("timbre: corta o chiado ate o limite", round(float(_c[-1]), 1), -6.0)
confere("timbre: sobe o corpo so ate +3 dB", round(float(_c[10]), 1), 3.0)
confere("timbre: nao mexe abaixo de 110 Hz", float(_c[0]), 0.0)
_fl = _TB(_TB.filtro(np.zeros(len(_TBD) - 1)))
# estilo vivo: so fala exaltada, xingamento ou pergunta; e o pedaco da amostra com a entonacao mais variada
from nucleo.vozes import fala_viva as _fv, pedaco_vivo as _pv   # noqa: E402
confere("xingamento pede estilo vivo", _fv("Vai se foder"), True)
confere("exclamacao pede estilo vivo", _fv("Ah, porra!"), True)
confere("pergunta pede estilo vivo", _fv("O que você tá fazendo com o carro da minha mãe, hein?"), True)
confere("afirmacao calma fica no estilo medio", _fv("A gente tava brigando pra ver quem ia dirigir"), False)
confere("'deputado' nao e xingamento", _fv("O deputado chegou cedo"), False)
def _voz_falsa(hz, vai, seg=6.0):
    """Um "tom de voz" de mentira: sobe e desce `vai` semitons em volta de `hz`."""
    t = np.arange(int(22050 * seg)) / 22050
    f = hz * 2 ** (vai * np.sin(2 * np.pi * 0.7 * t) / 12)
    return (0.3 * np.sign(np.sin(2 * np.pi * np.cumsum(f) / 22050)) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t) ** 2)).astype(np.float32)
_am = np.concatenate([_voz_falsa(130, 0.5), _voz_falsa(130, 0.5), _voz_falsa(135, 5.0), _voz_falsa(130, 0.5), _voz_falsa(130, 0.5)])
confere("pedaco vivo: o de tom mais variado", _pv(_am, 22050), 12.0)
_am2 = np.concatenate([_voz_falsa(130, 0.5), _voz_falsa(130, 0.5), _voz_falsa(135, 3.0), _voz_falsa(200, 5.0), _voz_falsa(130, 0.5)])
confere("pedaco vivo: nao o de tom muito acima do normal da voz", _pv(_am2, 22050, passo=6.0), 12.0)   # (janelas inteiras)
confere("amostra curta: sem estilo vivo", _pv(_voz_falsa(130, 3.0, 9.0), 22050), None)
_z = np.concatenate([_fl(_x[a:a + 6000]) for a in range(0, 24000, 6000)])
confere("timbre zerado: som igual (so 5 ms depois)", float(np.abs(_z[120:] - _x[:24000 - 120]).max()) < 0.01, True)
_nvz = _NV()
confere("voz nova: ganho do XTTS tipico", round(_nvz.ganho("x"), 2), round(_NV.ALVO / _NV.TIPICO, 2))
_som = (np.sin(2 * np.pi * 150 * np.arange(48000) / 24000) * 0.4).astype(np.float32)
_soma = [0.0, 0]
_NV.medir(_som, 24000, _soma)
_NV.medir(np.zeros(24000, np.float32), 24000, _soma)      # silencio nao entra na conta
_nvz.aprender("x", _soma, 24000)
confere("aprende o volume da voz (sem o silencio)", abs(_nvz.nivel["x"] - 0.4 / 2 ** 0.5) < 0.01, True)
confere("voz alta ganha menos", _nvz.ganho("x") < _nvz.ganho("outra"), True)
_soma = [0.0, 0]
_NV.medir(_som[:4800] * 0.1, 24000, _soma)
_nvz.aprender("y", _soma, 24000)
confere("fala curta demais nao ensina o volume", "y" in _nvz.nivel, False)
import numpy as _npr   # noqa: E402
_tom = _npr.sin(2 * _npr.pi * 150 * _npr.arange(48000) / 24000).astype(_npr.float32) * 0.3
from nucleo.vozes import acelerar as _acel   # noqa: E402
_rap = _acel(_tom, 1.5, 24000)
_resto, _ = Narrador._trocar_ritmo(_rap, 9600, _tom, 14400, 1.0, 24000)
_junto = _npr.concatenate([_rap[:9600], _resto])
confere("troca de velocidade sem estalo", float(_npr.abs(_npr.diff(_junto[9500:9900])).max()) < 0.02, True)

# o jogo volta assim que a voz acaba: o silencio do fim da fala nao segura o som abafado
_ns = _na_fila(0)
_ns.audio, _ns.tocando, _ns.acabou_atual, _ns.no_toque, _ns.so_silencio = __import__("queue").Queue(), 1, False, True, False
confere("voz saindo abafa", _ns.som_ligado(), True)
_ns.so_silencio = True
confere("so silencio nao abafa", (_ns.som_ligado(), _ns.vem_fala()), (False, False))
from nucleo.vozes import como_se_fala   # noqa: E402
confere("carros como se fala", como_se_fala("Ladra de carros. Carros! O carro."), "Ladra de carrus. Carrus! O carro.")
confere("pior no fim da frase", como_se_fala("Você é muito pior. Pior que ele!"), "Você é muito pió. Pior que ele!")
confere("legal e caralho no fim da frase", como_se_fala("Num lugar legal. Legal demais, pra caralho!"),
        "Num lugar legau. Legal demais, pra carálho!")
confere("passageiros no fim da frase", como_se_fala("Os passageiros não pode receber passageiros"), "Os passageiros não pode receber passageirus")
confere("travessao nao se perde", Leitor._com_travessao("CONTA SUSPENSA Devido a isso", "CONTA SUSPENSA - Devido a isso"), "CONTA SUSPENSA - Devido a isso")
# legenda lida sem a ultima linha: espera ela em vez de falar a frase cortada
_lc, _ditas, _tc = Leitor(dict(PADRAO)), [], 0.0
for _tc in [k * 0.11 for k in range(14)]:
    _ditas += [f for f, *_ in _lc.tick("Ainda não acredito que me juntei com uma ladra de" + (" carros." if _tc > 0.6 else ""), 100 + _tc)]
confere("frase cortada espera a ultima linha", " ".join(_ditas), "Ainda não acredito que me juntei com uma ladra de carros.")

from nucleo.vozes import encurtar_final   # noqa: E402
_tt = _npr.arange(24000) / 24000
_ah = (_npr.sin(2 * _npr.pi * 130 * _tt) + 0.8 * _npr.sin(2 * _npr.pi * 1300 * _tt)).astype(_npr.float32) * 0.15
_uh = (_npr.sin(2 * _npr.pi * 130 * _tt) + 0.6 * _npr.sin(2 * _npr.pi * 390 * _tt)).astype(_npr.float32) * 0.15
_pal = _npr.concatenate([_ah[:7200], _uh[:4800], _npr.zeros(2400, _npr.float32)])      # 0,3 s de "a" + 0,2 s de "u"
_cur = encurtar_final(_pal, 24000)
confere("ultima vogal encurtada", 0.09 <= (len(_pal) - len(_cur)) / 24000 <= 0.15, True)
confere("o resto da palavra fica igual", bool((_cur[:7000] == _pal[:7000]).all()), True)
confere("vogal curta nao muda", len(encurtar_final(_npr.concatenate([_ah[:7200], _uh[:1800], _npr.zeros(2400, _npr.float32)]), 24000)), 11400)

_le, _t0 = Leitor(dict(PADRAO)), None
for _t, _f in [(0.0, "leche caliente, algo assim?"), (0.13, "leche caliente, algo assim?"), (0.27, "algo assim?"), (0.36, "leche caliente, algo assim?"),
               (0.5, "leche caliente, algo assim?"), (0.6, "leche caliente, algo assim?"), (0.75, "leche caliente, algo assim?")]:
    if _le.tick("Outra? Não quer um " + _f, 70 + _t) and _t0 is None:
        _t0 = _t
confere("espanhol lido igual 3x nao espera", _t0 is not None and _t0 <= 0.6, True)
from nucleo.util import normalizar   # noqa: E402
_q = "Outra? Não quer um leche caliente, algo assim?"
_lg, _dg = Leitor(dict(PADRAO)), []
for _t, _f in [(35.819, _q), (35.963, "Garçonete " + _q), (36.048, _q), (36.307, "OUtra" + _q[5:]), (36.4, _q), (36.729, _q[:34]),
               (36.842, _q), (37.06, _q[:34]), (37.157, _q), (37.445, _q[7:]), (37.71, _q[:36]), (37.8, _q)]:
    _dg += [f for f, *_ in _lg.tick(_f, _t)]
confere("nome colado nao repete a 1a frase", normalizar(" ".join(_dg)), normalizar(_q))
_lg, _dg = Leitor(dict(PADRAO)), []
for _t, _f in [(33.199, "Dois, e o menu."), (33.298, "Dois, eso menu."), (33.454, "Dois, e o menu."), (33.6, "Dois, e o menu.")]:
    _dg += [f for f, *_ in _lg.tick(_f, _t)]
confere("leitura repetida ganha da que saiu 1x", _dg, ["Dois, e o menu."])
# leituras de verdade (26/12): "foda" e cinza no jogo e o OCR ora ve, ora nao; e o letreiro da cena colado
from nucleo.limpeza import capitulo_do_video, letras_apagadas, sem_letreiro   # noqa: E402
for _t, _esp in [("Esse lugar é f da.", "Esse lugar é foda."), ("Nem vale a peña ir.", "Nem vale a pena ir."),
                 ("O Peña chegou.", "O Peña chegou."),
                 ("Você hão pode.", "Você não pode."), ("Eles hão de vir.", "Eles hão de vir."), ("Eu vi o f dado.", "Eu vi o f dado.")]:
    confere(f"letra apagada {_t!r}", letras_apagadas(_t, {"pena"}.__contains__), _esp)
_seq = [(45.815, "é"), (45.96, "é"), (46.16, "é"), (46.238, "é"), (46.365, "é f da."), (46.471, "é foda"), (46.75, "é"),
        (46.886, "é"), (47.05, "é foda."), (47.184, "é foda."), (47.332, "é"), (47.45, "é foda."), (47.622, "é foda.")]
_lf, _ditas = Leitor(dict(PADRAO)), []
for _t, _f in _seq:
    _ditas += [f for f, *_ in _lf.tick("Mano, tô te falando, esse lugar " + _f, _t)]
_lp, _ditp = Leitor(dict(PADRAO)), []
for _t, _f in [(0.0, "é"), (0.15, "é"), (0.3, "é foda."), (0.45, "é foda."), (0.6, "é"), (0.75, "é")]:
    _ditp += [(f, round(_t, 2)) for f, *_ in _lp.tick("Mano, tô te falando, esse lugar " + _f, 50 + _t)]
confere("palavra cinza lida 2x nao espera a 3a", _ditp[-1:] and _ditp[-1][0].endswith("esse lugar é foda.") and _ditp[-1][1] <= 0.6, True)
confere("palavra cinza nao vira outra fala", _ditas, ["Mano, tô te falando,", "esse lugar é foda."])
for _t, _esp in [("Esse lugar é foda. NOVE MESES ATRÁS", "Esse lugar é foda."), ("Quero ver. NOVE MESES Atrás", "Quero ver."),
                 ("Outros lugares. [NOVE MESES ATRÁS]", "Outros lugares."),
                 ("Sai daqui. VAI EMBORA!", "Sai daqui. VAI EMBORA!"), ("Olha. É o FIB DE NOVO.", "Olha. É o FIB DE NOVO.")]:
    confere(f"letreiro {_t!r}", sem_letreiro(_t), _esp)
confere("capitulo do YouTube", [capitulo_do_video(t) for t in (
    "Lucia na prisão (Hamlet Correctional Facility)", "Oi, tudo bem?", "Eu vi (de longe) o cara")], [True, False, False])

# o OCR come as palavras do meio (fundo claro): sobra um buraco na linha
from nucleo.tela import tem_buraco   # noqa: E402
_bl = [("Nem vale a outros lugares.", 0, 0, 700, 24)]
confere("buraco no meio da linha", (tem_buraco(_bl, [(0, 0, 200, 24), (212, 0, 300, 24), (500, 0, 700, 24)]),
                                    tem_buraco(_bl, [(0, 0, 200, 24), (212, 0, 480, 24), (495, 0, 700, 24)])), (True, False))
_nb = Nucleo.__new__(Nucleo)
confere("leitura com buraco espera so 0,7 s", [_nb._faltam_palavras(b, t) for b, t in (
    (True, 10.0), (True, 10.3), (False, 10.4), (True, 10.5), (True, 11.1), (True, 11.3))], [True, True, False, True, True, False])

# "[Espanhol] ...": a etiqueta sai do texto e a fala fica marcada para a voz ler com sotaque
from nucleo import util as _ut   # noqa: E402
from nucleo.tela import limpar as _lim   # noqa: E402
from nucleo.limpeza import tirar_idioma   # noqa: E402
_ut._ESPANHOL.clear()
confere("etiqueta espanhol sai", (_lim("[Espanhol] Um café, por favor."), tirar_idioma("Ilsspanh ll Qual é seu problema, porra?"),
        tirar_idioma("Italiano Bom dia, senhor.")), ("Um café, por favor.", "Qual é seu problema, porra?", "Bom dia, senhor."))
confere("fala marcada espanhol", [_ut.em_espanhol(t) for t in (
    "Um café, por favor.", "Qual é seu problema, porra", "Bom dia, senhor.", "Me vê outra água com gelo, por favor?")],
    [True, True, False, False])
confere("marca vence", _ut.em_espanhol("Um café, por favor.", __import__("time").time() + 60), False)

for _t, _esp in [("Esppnhol. Um café, por favor.", "Um café, por favor."), ("EspanhoUPois, e o menu.", "Pois, e o menu."),
                 ("Espan ql pois, é o menu.", "pois, é o menu."), ("Espanh91 eum dafé, por favor.", "eum dafé, por favor."),
                 ("Espanlnell Dois, e o menu.", "Dois, e o menu."), ("Espanhol é difícil.", "Espanhol é difícil."),
                 ("Espanha é linda.", "Espanha é linda."), ("Espera um pouco.", "Espera um pouco."), ("Espantoso! Que lindo.", "Espantoso! Que lindo."), ("Especial Kelly!", "Especial Kelly!")]:
    confere(f"etiqueta {_t!r}", tirar_idioma(_t), _esp)
# letreiro da cena entre colchetes: o narrador le uma vez, sozinho na tela
# (leituras de verdade: a placa "FRUIT APPLIANCES" era lida, e cada letreiro umas 10 vezes)
_nl, _lt = Nucleo.__new__(Nucleo), []
_nl.dic = type("D", (), {"ok": True, "conhece": lambda self, p: p in ("dinheiro", "na", "hora", "nove", "meses", "atrás")})()
_nl.narr = type("N", (), {"falar": lambda self, t, v, **k: _lt.append((t, v))})()
_reais = [
    (27.899, [("EVIS'ON 'SEAMERAS", False), ('FRUIT, APPLIANCES', False), ('NA HORA', True)]),
    (28.034, [('EWS\'ON " a,MERAS', False), ('FRUIT APPLIANCES', False), ('NA HORA', True)]),
    (28.126, [("EVIS'ON...CAVERAS", False), ('FRUIT, APPLIANCES', True)]),
    (28.228, [("FRUIT ' APPLIANCES", True), ('DINHEIÑP NA HORA', True)]),
    (28.363, [('EV\'S\'ON QC"MERAS', False), ('APPLIANCES', False), ('NA HORA', True)]),
    (28.45, [('CAMERAS', False), ('APPLIANCES', False)]),
    (28.562, [('DINHEINO NA HORA', True)]),
    (28.701, [("NEWS'ON.C'MERAS", False), ('APPLIANCES', False), ('NA HORA', True)]),
    (28.78, [("EVIS'ON ' CtMERAS", False), ("FRUIT APPL'ANCES", False), ('NA HORA', True)]),
    (28.894, [('CAMERAS', False), ('APPLIANCES', False), ('DINHàRO NA HORA', True)]),
    (29.03, [('CAMERAS', False), ('FRUIT APPLIANCES', False), ('DINHEhO NA HORA', True)]),
    (29.119, [('CAMERAS', False), ('FRUIT APPLIANCES', False), ('DINHEhO NA HORA', True)]),
    (29.226, [('TAMERAS', False), ('APPLIANCES', False), ('DINHEikO NA HORA', True)]),
    (29.369, [('TEEV\'SION C"MERAS', False), ('FRUIT APPLIANCES', False), ('DINHqo NA HORA', False)]),
    (29.449, [("NEVIS'ON.cnf,'ERAS", False), ('FRUIT APPLIANCES', False), ('DINHEIRO NA HORA', True)]),
    (29.559, [('APPLIANCES', False), ('DINHEIÑO NA HORA', True)]),
    (29.7, [("NEWS'ON...C MERAS", False), ('IFRUIT, APPLIANCES', False), ('DINHÉTtO NA HORA', True)]),
]
for _t, _l in _reais:
    _nl._ver_letreiro(_l, False, _t)
confere("letreiro na voz do narrador, uma vez", _lt, [("Dinheiro na hora.", "narrador")])
for _k in range(12):
    _nl._ver_letreiro([("NOVE MESES ATRÁS", True)], True, 60 + _k * 0.15)
confere("letreiro junto com a fala tambem e do narrador", _lt[1:], [("Nove meses atrás.", "narrador")])

# print da tela nao e video novo; objetivo na voz do narrador; legenda grande mais rapida (27/12)
from nucleo.nucleo import tirando_print
confere("ferramenta de captura", tirando_print("x.exe", "Sobreposição da Ferramenta de Captura"), True)
confere("video normal nao e captura", tirando_print("chrome.exe", "GTA 6 #1 - Início de Gameplay!!!"), False)
_no, _ob = Nucleo.__new__(Nucleo), []
_no.cfg, _no._sem_nome = {}, type("S", (), {"ditas": []})()
_no.narr = type("N", (), {"falar": lambda self, t, v, **k: _ob.append((t, v))})()
_no._falar_objetivo("vá com o policial penal',", True, 0)
confere("objetivo com o narrador", _ob, [("Vá com o policial penal.", "narrador")])
_no._sem_nome.ditas = [["x", 0]]
_no._falar_objetivo("Vá com o poíidil penxl", True, 0)
confere("objetivo estragado espera a leitura certa", (len(_ob), _no._sem_nome.ditas), (1, []))
_ng = _na_fila(0)
_ng.letras_pag = {1: 92}
confere("legenda grande acelera de leve", 1.1 < _ng._ritmo(1, 3.0) <= 1.2, True)
_ng.letras_pag = {1: 40}
confere("legenda curta fica normal", _ng._ritmo(1, 3.0), 1.0)

# legenda branca em cima de fundo claro que a leitura normal perde (27/12)
from PIL import Image as _Im, ImageDraw as _ID, ImageFont as _IF
from nucleo.tela import resgatar_legenda, linhas_de_texto_branco
_q = _Im.new("RGB", (1900, 590), (128, 158, 178))
confere("fundo sem letra nao gasta OCR", resgatar_legenda(_q, 200), (None, False))
_dq, _ft = _ID.Draw(_q), _IF.truetype("arialbd.ttf", 34)
_dq.text((780, 480), "Policial Wilson:", font=_ft, fill=(150, 255, 200), stroke_width=3, stroke_fill=(10, 10, 10))
_dq.text((1062, 480), "Anda!", font=_ft, fill=(255, 255, 255), stroke_width=3, stroke_fill=(10, 10, 10))
_rb, _ = resgatar_legenda(_q, 200)
confere("resgate da legenda", normalizar(" ".join(l[0] for l in _rb or [])).startswith("policialwilson"), True)
_nr = Nucleo.__new__(Nucleo)
_nr.dic = type("D", (), {"ok": True, "desconhecidas": lambda self, t: 1 if "Atida" in t else 0})()
confere("leitura ruim", [_nr._leitura_ruim(b) for b in ([], [("Atida!",)], [("Anda!",)], [("Lucia: Atida!",)])],
        [True, True, False, False])

# "Lucia: Lucia tá bom." (o nome faz parte da fala) e pagina da internet que nao e legenda (27/12)
_nd = Nucleo.__new__(Nucleo)
_nd._disse_o_nome = ("lucia", 100.0)
confere("diz o proprio nome", [_nd._disse_nome(t, 101) for t in ("Lucia tá bom.", "Lucia.", "Tá bom.")], [True, True, False])
confere("nome dito ha muito tempo nao vale", _nd._disse_nome("Lucia tá bom.", 110), False)
import time as _tn
_nd.perfil = type("P", (), {"personagens": {"Lucia": {}}})()
_nd.dic = type("D", (), {"ok": False})()
_nd.ult_nomes, _nd.ult_nomes_t = ["Lucia"], [_tn.time()]
_nd._disse_o_nome = None
confere("sem ':' na tela o nome sai", _nd._nome_na_fala("Lucia tá bom."), ("Lucia", "tá bom."))
_nd._disse_o_nome = ("lucia", _tn.time())
confere("Lucia: Lucia ta bom.", _nd._nome_na_fala("Lucia tá bom."), ("", "Lucia tá bom."))
_nd.na_sala, _nd.exe_frente, _nd.titulo_frente = (lambda: False), "chrome.exe", "Conheça o Colab - Google Chrome"
confere("legenda normal no navegador", _nd._texto_de_pagina("Só água.", 100), False)
confere("texto de pagina", _nd._texto_de_pagina("Para executar o código clique nela e " * 7, 100), True)
confere("pedaco da mesma pagina", _nd._texto_de_pagina("É possível", 105), True)
_nd.titulo_frente = "GTA 6 #1 - YouTube - Google Chrome"
confere("voltou ao video: le na hora", _nd._texto_de_pagina("Só água.", 105), False)

# tres pessoas empilhadas, a de cima acabando em virgula; e "Tá..." (27/12)
from nucleo.tela import separar_falantes as _sf
_ln = lambda *t: [(x, 700, 400 + 30 * k, 1200, 425 + 30 * k) for k, x in enumerate(t)]
confere("empilhada depois de virgula", _sf(_ln("Niomi: Bom, a gente era, quando ela só", "tinha mais dois meses de sentença,",
                                               "Policial Wilson: Tá na área há dez anos.")),
        [("Niomi", "Bom, a gente era, quando ela só tinha mais dois meses de sentença,"),
         ("Policial Wilson", "Tá na área há dez anos.")])
confere("frase com : no comeco da linha", len(_sf(_ln("Niomi: Eu te falei,", "Olha: esquece isso."))), 1)
_nd._nome_canonico = lambda n: n
confere("fala de 2 letras", [_nd._sim_curto("Lucia", t) for t in ("Tá...", "Ok.", "xk.", "Tá", "Tá na.")], [True, True, False, False, False])
confere("2 letras de quem nao conhece", _nd._sim_curto("Fxz", "Tá..."), False)

# conjugacao fora do dicionario nao e palavra grudada (27/12)
from nucleo.tela import Dicionario as _Dic
_dv = _Dic()
if _dv.ok:
    confere("fofocam", _dv.consertar("Sim. As detentas fofocam."), "Sim. As detentas fofocam.")
    confere("forma de verbo", [_dv.forma_de_verbo(p) for p in ("fofocam", "fofocavam", "celularam", "euvou", "queisso")],
            [True, True, False, False, False])

# "Pessoa local" picotada pelo OCR no meio da multidao (27/12)
confere("pessoa picada", _sf(_ln("Pés s a beal: Ah, não, sério?", "Lucia: Olha, não quero machucar ninguém.")),
        [("Pessoa local", "Ah, não, sério?"), ("Lucia", "Olha, não quero machucar ninguém.")])
confere("pessoa inteira fica igual", _sf(_ln("Pessoa desconhecida: Ei, você aí."))[0], ("Pessoa desconhecida", "Ei, você aí."))

# resposta em cinza, sem nome, embaixo da legenda branca: outra pessoa (27/12)
from nucleo.tela import separar_cinza
_qc = _Im.new("RGB", (900, 120), (40, 40, 45))
_dc = _ID.Draw(_qc)
_dc.text((100, 10), "Lucia: não posso ser presa agora!", font=_ft, fill=(252, 252, 252))
_dc.text((250, 60), "O que ela tá dizendo?", font=_ft, fill=(149, 149, 149))
_lc = [("Lucia: não posso ser presa agora!", 100, 10, 640, 45), ("O que ela tá dizendo?", 250, 60, 610, 95)]
confere("linha cinza e outra pessoa", [[l[0] for l in g] for g in separar_cinza(_qc, _lc)], [[_lc[0][0]], [_lc[1][0]]])
confere("legenda branca de 2 linhas fica junta", len(separar_cinza(_qc, [_lc[0], _lc[0]])[0]), 2)

# nome e sobrenome: a mesma pessoa, uma voz so (27/12)
_c = lambda *ns: {normalizar(x): x for x in ns}
_ns = Nucleo.__new__(Nucleo)
confere("sobrenome junta com o primeiro nome", _ns._nome_e_sobrenome("Stefanie Gates", _c("Stefanie", "Stefanie Gates")), "Stefanie")
confere("so o completo existe", _ns._nome_e_sobrenome("Stefanie", _c("Stefanie Gates")), "Stefanie Gates")
confere("Lucia continua Lucia", [_ns._nome_e_sobrenome(x, _c("Lucia", "Jason")) for x in ("Lucia", "Lucia Caminos")], ["", "Lucia"])
confere("cargo nao junta", [_ns._nome_e_sobrenome(x, _c("Policial", "Turista", "Policial Wilson")) for x in
                            ("Policial Daniels", "Turista Laranja", "Policial")], ["", "", ""])

# de quem e a resposta em cinza (27/12)
_qr = Nucleo.__new__(Nucleo)
_qr._nome_canonico = lambda n: n
_qr._nomes_hist = [("Garçonete", 100.0, "Ei."), ("Lucia", 102.0, "Então, se puder ficar de olho...")]
confere("a outra pessoa da conversa responde", _qr._quem_responde("Lucia", 104.2), "Garçonete")
confere("a conversa continua", _qr._quem_responde("Lucia", 111.0), "Garçonete")
_qr._cinza_quem = None
confere("ninguem por perto: desconhecida", _qr._quem_responde("Lucia", 130.0), "Pessoa desconhecida")

# cartao "CAPÍTULO 1" (o OCR le "l") (27/12)
_lt.clear()
_nl._letreiros, _nl._letreiros_ditos = [], []
_nl.dic = type("D", (), {"ok": True, "conhece": lambda self, p: p == "capítulo"})()
for _k, _t in enumerate(["CAPITULO l", "CAPÍTULO l", "CÓPÍTULO l", "CAPÍTULO", "CAPÍTULO l", "CAPÍTULO", "CAPÍTULO", "CAPÍTULO"]):
    _nl._ver_letreiro([(_t, True)], False, 200 + _k * 0.3)
confere("capitulo com o numero, uma vez", _lt, [("Capítulo 1.", "narrador")])

# entre [ ] e sempre do narrador (27/12)
from nucleo.tela import separar_colchetes as _sc
for _e, _f, _t in (("[Nove meses atrás]", [], ["Nove meses atrás"]),
                   ("Cliente: Que lugar bom. [NOVE MESES ATRÁS]", ["Cliente: Que lugar bom."], ["NOVE MESES ATRÁS"]),
                   ("[DINHEIRO NA HORA", [], ["DINHEIRO NA HORA"]),
                   ("[Espanhol] Um café, por favor.", ["[Espanhol] Um café, por favor."], []),
                   ("[Esppnhol] Pois, é o menu.", ["[Esppnhol] Pois, é o menu."], []),
                   ("[Espanlnpll] Oi.", ["[Espanlnpll] Oi."], []), ("[PRÓLOGO]", [], ["PRÓLOGO"]),
                   ("Lucia: Só água.", ["Lucia: Só água."], [])):
    _a, _b = _sc([(_e, 0, 0, 9, 9)])
    confere(f"colchete {_e!r}", ([l[0] for l in _a], _b), (_f, _t))

from nucleo.vozes import como_se_fala as _csf
confere("Vice City em ingles", _csf("Vice city, dois anos atrás. O vice City Bar. Vice-presidente."), "Vaiss Siti, dois anos atrás. O Vaiss Siti Bar. Vice-presidente.")
confere("real nao perde o e", _csf("Na real, eu roubei ele. Que ideal! REAL. Real demais."), "Na reáu, eu roubei ele. Que ideáu! REÁU. Real demais.")
from nucleo.vozes import emendar_interjeicao as _emi, TiraSilencio as _Tir
def _som_e(*partes, e=True):
    x = np.concatenate([np.full(int(24000 * s), 0.0 if s_ else 0.2, np.float32) for s, s_ in partes])
    t = _Tir(24000, depois_do_e=e)
    return round(sum(len(t(p)) for p in np.array_split(x, 7)) / 24000 + len(t.fim()) / 24000, 2)
_seq = ((0.8, 0), (0.3, 1), (0.26, 0), (0.4, 1), (0.9, 0))          # "Ok, beleza." "É," "eu só tava zoando"
confere("É no meio: so o silencio depois dele encurta", (_som_e(*_seq), _som_e(*_seq, e=False)), (2.4, 2.66))
for _t, _e in (("Ok, beleza. É, eu só tava zoando.", "Ok, beleza. É, eu só tava zoando."), ("É, bom, vê se troca", "É, bom, vê se troca"),
               ("É, é mesmo.", "É, é mesmo."), ("Isso é, sei lá, ruim.", "Isso é, sei lá, ruim.")):
    confere(f"É sem buraco {_t!r}", _emi(_t), _e)
confere("DNA soletrado", _csf("pra roubar meu DNA?"), "pra roubar meu dê ene á?")
# a leitura cortada ganhava da completa, que tem siglas (27/12)
from nucleo.tela import sem_pedacos as _sp
from nucleo.leitor import Leitor as _Lt
_int = "Ah, qual é, mano. A IAA, o FIB, CC, Globopol."
for _cd, _ce in (([_int, "Ah, qual é, mano. A IAA o", "Ah, qual é, mano. A"], _int),
                 (["A porra do frango do Bell...", "A porra do frango do Cluckin' Bell..."], "A porra do frango do Cluckin' Bell..."),
                 (["Eu não sei.", "Eu não sei. xqzt wrk"], "Eu não sei.")):
    confere(f"fica a inteira {_ce!r}", max(_sp(_cd, _cd[:1], _Lt._conhecida), key=_Lt._nota), _ce)
from nucleo.tela import nome_minusculo as _nm
confere("nome em minuscula", [_nm(x, ["Cal", "Lucia"]) for x in ("cal. Ah, qual é", "cal Ah, qual é", "Cal, vem cá", "cala a boca", "mano, Ei")],
        ["Cal: Ah, qual é", "Cal: Ah, qual é", "Cal, vem cá", "cala a boca", "mano, Ei"])
from nucleo.tela import _acrescentar as _ac
for _a, _b, _r in (
        ("Cal: Mas quer saber? E-e-eu não vou deixar isso estragar minha vida,",
         "Cal: Mas quensaber? E-e-eu não vou dei»ar isso estragar minha vida, @k?",
         "Cal: Mas quer saber? E-e-eu não vou deixar isso estragar minha vida, ok?"),
        ("Cal: Ah, qual é, mano. A IAA,", "Cal: Ah, qual é, mano. A IAA, @ FIB, CC, Cl@bopol.",
         "Cal: Ah, qual é, mano. A IAA, o FIB, CC, Globopol."),
        ("que você fica, tipo, um pouco famoso,", "Cal: Logo que você fica, tipo, um pouco famoso,",
         "Cal: Logo que você fica, tipo, um pouco famoso,"),
        ("Cal: Todos eles, cara! Políticos,", "Cal: Todos eles, cara! Políticos, atocs...", "Cal: Todos eles, cara! Políticos,")):
    confere(f"acrescenta {_r[-20:]!r}", _ac(_a, _b, _Lt._conhecida), _r)
confere("c cedilha lido como e", Dicionario().consertar("Aquele gordo engraeado de Dad Mom."), "Aquele gordo engraçado de Dad Mom.")
from nucleo.tela import limpar as _limpa_x
confere("x lido como »", [_limpa_x(x) for x in ("E-e-eu não vou dei»ar isso", "bai»o", "Políticos,»atores", "mano»Ei")],
        ["E-e-eu não vou deixar isso", "baixo", "Políticos, atores", "mano Ei"])
# fim da linha perdido pelo OCR (27/12)
from nucleo.tela import _leitura_mais_inteira as _mi, limpar as _lp
confere("fim recuperado", _mi("Cal: Ah, qual é, mano. A IAA", "Cal: Ah, qual é, mano. A IAA, o FIB, CC, Globopol."), True)
confere("outra legenda nao serve", _mi("Cal: Ah, qual é, mano", "Jason: Quem convida pra ir no iate"), False)
confere("menor nao serve", _mi("Cal: A IAA, o FIB, CC,", "Cal: A IAA"), False)
confere("nomes do GTA partidos", [_lp(x) for x in ("CC, Cl bopol.", "CC, Globopol.", "do eluckinl Bell..", "do euckin' Bell...", "do Cluckin' Bell...")],
        ["CC, Globopol.", "CC, Globopol.", "do Cluckin' Bell...", "do Cluckin' Bell...", "do Cluckin' Bell..."])
confere("zero no lugar do artigo", [_lp(x) for x in ("A IAA, 0 FIB, CC,", "A IAA 0", "Ganhou de 2 a 0 ontem", "São 10, 20, 0")],
        ["A IAA, o FIB, CC,", "A IAA o", "Ganhou de 2 a 0 ontem", "São 10, 20, 0"])

# nome estragado nao toma o lugar do certo na mesma frase (27/12)
_md = Nucleo.__new__(Nucleo)
_md.perfil = type("P", (), {"personagens": {"Cal": {}, "Bronte": {}, "Donnie": {}}})()
confere("dono da frase", [_md._mesmo_dono(*x) for x in (("Cal", "Donnie, você tá aí?", 10.0), ("BORN Tc", "Donnie, você tá aí?", 10.2),
        ("Donnie", "Peixe-boi Um, aqui é Flamingo Seis!", 11.0), ("Brian", "Outra frase bem diferente.", 11.5))], ["Cal", "Cal", "Donnie", "Brian"])
confere("crase no meio da palavra", _limpa_x("E bàrracudas. Vou à praia, às duas, àquela hora."), "E barracudas. Vou à praia, às duas, àquela hora.")
confere("deixar com letra a mais", [Dicionario().consertar(_limpa_x(x)) for x in ("não vou deixoar isso", "não vou deiyar isso")], ["não vou deixar isso"] * 2)

# objetivo que o narrador ja disse nao vai para o personagem (27/12)
from nucleo.limpeza import Objetivos as _Ob
_ob = _Ob()
_tx = "Não quero nem saber, não vou mergulhar aí! Pegue o pacote."
confere("antes de dito fica", _ob.tirar(_tx, 5.0), _tx)
_ob.dito("Pegue o pacote.", 5.0)
confere("objetivo dito sai da fala", _ob.tirar(_tx, 30.0).strip(), "Não quero nem saber, não vou mergulhar aí!")

# placa do cenario no lugar do comeco da legenda (27/12)
def _placa(seq):
    lt, out = Leitor({**PADRAO, "intervalo_ms": 110, "estabilidade_ms": 110}), []
    for t, x in seq:
        out += [f for f, _n, _v in lt.tick(x, t)]
    return out
_cp = 'Cara, eu passo reto por placas de "Pare" desde sempre e olha pra mim.'
_sp = [(10.0, 'Cara, euoasso reto por placas de "Pare desde sempre e olha pra mim.'), (10.23, "Cara, eu passo reto por placas de sempre e BOATWORKS olha pra mim."),
       (10.34, 'Cara, eu passo reto placas de "Pare" desde sempre e'), (10.51, "Boa i WORKS olha pra mim."), (10.63, "BOAIWORKS olha pra mim."),
       (10.75, "BOAIWORKS olha pra mim.")] + [(10.9 + k * .13, _cp) for k in range(12)]
_rp = _placa(_sp)
confere("placa nao e falada", (any("ORKS" in x for x in _rp), any("olha pra mim" in x for x in _rp)), (False, True))
confere("frase com maiuscula sozinha sai", _placa([(20 + k * .13, "O FBI olha pra mim.") for k in range(12)]), ["O FBI olha pra mim."])

import os as _os, tempfile as _tf
from nucleo.limpeza import Objetivos, rotulo_estragado as _re7   # noqa: E402
_dv = "Ei, você tem que ir devagar pra eu conseguir pegar!"
confere("rotulo estragado", [_re7("seal: " + _dv, _dv), _re7("olha: não é isso, cara.", _dv), _re7(_dv, _dv)], [_dv, None, None])
from nucleo.tela import limpar as _l7
confere("ACabou", [_l7("ACabou, acabou!"), _l7("O DJzin e a IAA.")], ["Acabou, acabou!", "O DJzin e a IAA."])
confere("pela frente", [_l7("A gente não pode ir, pé lá frente,"), _l7("Põe o pé lá dentro.")], ["A gente não pode ir pela frente,", "Põe o pé lá dentro."])
confere("provinha e Aí", [_l7("pegou uma pro vinha,"), _l7("AI', galera do burguer."), _l7("vai pro vinhedo")],
        ["pegou uma provinha,", "Aí, galera do burguer.", "vai pro vinhedo"])
confere("objetivo sabido desde a 1a vez", Objetivos(arquivo=_os.path.join(_tf.mkdtemp(), "o.json")).tirar("Trabalho feito, porra. Pegue o pacote.", 1), "Trabalho feito, porra.")

import collections as _c8
_g8 = Nucleo.__new__(Nucleo)
_f8 = []
_g8.narr = type("N", (), {"recentes": [], "ocupado": lambda s: False, "falar": lambda s, t, *a, **k: _f8.append(t)})()
_g8.elenco, _g8.perfil = None, None
_g8._protagonista_pela_cor = lambda *a: ""
_g8._nome_canonico = lambda n: n
_t8 = "O quê? Ah. Nada. Acidente de barbear."
_g8.narr.recentes = [(normalizar(_t8), set(), 100.0)]
_g8._empilhadas = [("Donnie", _t8)]
for _k in range(3):
    _g8._falar_empilhadas(100.3 + _k * .1)
_n8 = list(_f8)
_g8._empilhadas = [("Cal", "Sai daí agora, cara. Corre.")]
for _k in range(3):
    _g8._falar_empilhadas(101.3 + _k * .1)
confere("legenda ja dita nao repete ao subir", (_n8, _f8), ([], ["Sai daí agora, cara.", "Corre."]))
_f8.clear()
_g8.narr.recentes = []
for _i, _x in enumerate(["Mas moça...", "moça...", "Moça!"]):
    _g8._empilhadas = [("Garçonete", _x)]
    for _k in range(3):
        _g8._falar_empilhadas(200 + _i * 1.5 + _k * .1)
confere("final da empilhada nao repete", _f8, ["Mas moça...", "Moça!"])
confere("resto de nome com espaço", _g8._nome_na_fala("I s: Vem com a gente.")[1], "Vem com a gente.")

# a leitura picotada nao ganha da que se repetiu (27/12)
_pp = "É isso, última carga! Papito de saída!"
_lt6, _r6 = Leitor({**PADRAO, "intervalo_ms": 110, "estabilidade_ms": 110}), []
for _k6, _x6 in enumerate(["É isso, última carga! safra!"] + [_pp] * 8):
    _r6 += [f for f, _n, _v in _lt6.tick(_x6, 50 + _k6 * .13)]
confere("Papito de saída", " ".join(_r6), _pp)
_lt6, _r6 = Leitor({**PADRAO, "intervalo_ms": 110, "estabilidade_ms": 110}), []
_lt6.recentes_raw.append((48.6, "Ei, mais devagar, ou eu vou errar!"))
for _k6, _x6 in enumerate(["Ei, devagar, ou eu vou errar!", "- - Ei, devagar, ou eu vou errar!"]):
    _r6.append(_lt6._melhor_versao(_x6, 50 + _k6 * .12)) if _k6 else _lt6.recentes_raw.append((50.0, _x6))
confere("tracinho solto nao conta como palavra", "mais devagar" in _r6[0], True)

from nucleo.vozes import Narrador as _N9
_n9 = _N9.__new__(_N9)
_n9.cfg, _n9.pags_figurante, _n9.pag = {"pular_atrasada_s": 3.0}, {5, 6}, 6
_l9 = [_n9._limite_atraso(5)]
_n9.pag = 7                                            # a mais nova e do Jason
_l9 += [_n9._limite_atraso(5), _n9._limite_atraso(7)]
confere("figurante conversando espera mais", _l9, [2.0, 1.0, 3.0])

from nucleo.limpeza import DitaHaPouco as _D9
_d9 = _D9()
_ni9 = "Bom, a gente era, quando ela só tinha mais dois meses de sentença,"
_d9.repetida("Niomi", _ni9, 10.0)
_po9 = "Tá na área há dez anos, sempre segue as regras. É tudo que eu sei."
confere("legenda de cima com virgula", [_d9.tirar_ja_dita(q, x, 13.7) for q, x in (
    ("Policial Daniels", _ni9 + " " + _po9), ("Policial Daniels", _po9), ("Niomi", _ni9 + " " + _po9), ("Lucia", "Bom, a gente era feliz."))],
    [_po9, _po9, _ni9 + " " + _po9, "Bom, a gente era feliz."])

_oj = Nucleo.__new__(Nucleo)
_oj.leitor = type("L", (), {"recentes_raw": [(1.0 + k * .12, x) for k, x in enumerate([
    "Dirija até a do Cal.", "Dirija até a casa do Cal. casa", "Dirija até a casa do Cal.", "Dirija até a casa do Cal. casa",
    "Dirija até a casa do cal. casa", "Dirija até a do Cal. casa do cal. casa"])]})()
confere("objetivo mais lido", [_oj._objetivo_mais_lido(x) for x in ("Dirija até a do Cal casa do cal casa", "Pegue o pacote.")],
        ["Dirija até a casa do Cal.", "Pegue o pacote."])

# a voz parou no meio da legenda (27/12)
import numpy as _np5
from nucleo.vozes import MotorClonada as _MC
_mc = _MC.__new__(_MC)
_fm = "Aí, como tá aquela sua mina, cara? Detenta 69, qual o nome dela?"
for _ in range(8):
    _mc._faltou("rafael_2", _fm, 4.0, 1.2)
confere("voz parou cedo", [_mc._faltou("rafael_2", _fm, d, 1.2) for d in (2.52, 5.13, 3.3)], ["Detenta 69, qual o nome dela?", "", ""])
confere("uma frase so nao repete", _mc._faltou("rafael_2", "Cala a boca e pega um tijolo agora.", 0.9, 1.2), "")
import torch as _t5
_mc.cfg, _mc.torch, _mc.stream_ok, _pedidos = {}, _t5, True, []
import threading as _th5
_mc.trava, _mc.latentes = _th5.Lock(), (lambda v: (None, None))
def _st5(frase, *a):
    _pedidos.append(frase)
    yield _t5.from_numpy((_np5.random.rand(int(24000 * (2.5 if len(_pedidos) == 1 else 2.2))).astype("float32") - .5) * .4)
_mc._stream = _st5
_seg = sum(len(w) for w, _s, _p in _mc._gerar(_fm, "rafael_2", 1.0, 1.2)) / 24000
confere("gera so o que faltou", (_pedidos, _seg > 4.4), ([_fm, "Detenta 69, qual o nome dela?"], True))

# objetivo colado na fala, sem nunca ter aparecido sozinho, e lembrado na proxima sessao (27/12)
import os as _os, tempfile as _tf
from nucleo.limpeza import Objetivos   # noqa: E402
_arq = _os.path.join(_tf.mkdtemp(), "objetivos.json")
_o1 = Objetivos(arquivo=_arq)
confere("1a legenda nao mexe", _o1.tirar("O sabão tá no balde, vem fazer a limpa! Encontre o barco.", 1), "O sabão tá no balde, vem fazer a limpa! Encontre o barco.")
confere("mesma legenda relida nao conta", _o1.tirar("sabão tá no balde, vem fazer a limpa! Encontre o barco.", 2), "sabão tá no balde, vem fazer a limpa! Encontre o barco.")
confere("outra legenda: e objetivo", _o1.tirar("Não quero nem saber, não vou mergulhar aí! Encontre o barco.", 3), "Não quero nem saber, não vou mergulhar aí!")
_o1.dito("Ache a doca.", 4)
_o2 = Objetivos(arquivo=_arq)
confere("lembra na outra sessao", _o2.tirar("Vem fazer a limpa! Ache a doca.", 99999), "Vem fazer a limpa!")
from nucleo.limpeza import SemNomeRepetida as _SR  # noqa: E402
_go = Nucleo.__new__(Nucleo); _go.cfg = dict(PADRAO); _go._sem_nome = _SR(180); _go._objetivos = Objetivos(); _go.dic = Dicionario()
_ditos = []
_go.narr = type("N", (), {"falar": lambda s, t, v, **k: _ditos.append((t, v))})()
_go._guardar_objetivo(" Pegue o paeo±e.", 1.0); _go._guardar_objetivo(" Pegue o pacote.", 1.1)
_go._dizer_objetivo_guardado(1.5); _n1 = len(_ditos)
_go._dizer_objetivo_guardado(2.4); _go._guardar_objetivo(" Pegue o pacote.", 3.0); _go._dizer_objetivo_guardado(9.0)
confere("narrador diz uma vez, depois da fala", (_n1, _ditos), (0, [("Pegue o pacote.", "narrador")]))

# modo PC livre (27/12)
from nucleo.util import pedacos_voz as _pv
_cn = {"intervalo_ms": 110, "xtts_pedacos": [16, 20, 28, 32]}
confere("normal nao muda", _pv(_cn), [16, 20, 28, 32])
confere("pc livre fala antes", _pv({**_cn, "pc_livre": True})[0], 12)
from PIL import Image as _Im
from nucleo.tela import capturar as _cap  # noqa: F401
_sl = Nucleo.__new__(Nucleo)
_sl.dic = Dicionario()
_im2 = _Im.new("RGB", (900, 200), (40, 40, 45))
from PIL import ImageDraw as _Dr, ImageFont as _Fo
_Dr.Draw(_im2).text((60, 80), "Lucia: Então, se puder ficar de olho...", font=_Fo.truetype("arialbd.ttf", 34), fill=(255, 255, 255))
_bl = [("Lucia: Então, se puder ficar de olho...", 60, 80, 720, 118)]
_rs = []
for _lv in (False, True):
    _sl.cfg, _sl._cache_2a = {"pc_livre": _lv}, None
    _rs.append(_sl._segunda_leitura(_im2, _bl)[1])
confere("releituras juntas dao o mesmo", (_rs[0] == _rs[1], bool(_rs[0] and _rs[0][0])), (True, True))

# falas estranhas guardadas para conferir (26/12)
import json as _js, os as _os, tempfile as _tmp   # noqa: E402,E401
from nucleo.suspeitas import Suspeitas, vogal_mais_longa   # noqa: E402
with _tmp.TemporaryDirectory() as _pasta:
    _su = Suspeitas({"velocidade": 1.2}, None, pasta=_pasta, thread=False)
    def _fala_su(i, t, texto, seg, lidas=()):
        _su.tratar("ev", {"ev": "fala", "id": i, "t": t, "texto": texto, "quem": "Jason", "voz": "jason"})
        _su.tratar("audio", (i, _npr.zeros(2400, _npr.float32), 24000, texto))
        _su.tratar("ev", {"ev": "gerar_fim", "id": i, "t": t + 1, "audio_s": seg, "motor": "clonada"})
        for l in lidas:
            _su.tratar("ev", {"ev": "leitura", "t": t + 0.3, "nome": "Jason", "texto": l})
        _su.tratar("ev", {"ev": "tocar_fim", "id": i, "t": t + seg})
        _su.t = t + seg + 2
        _su.conferir()
    _fala_su(1, 10, "Vamos embora daqui agora.", 1.9)
    confere("fala normal entra so nas ultimas falas", [i["motivos"] for i in _su.itens], [[]])
    _su.itens.clear()
    _fala_su(2, 20, "Ainda não acredito que me juntei com uma ladra de", 4.3, ["Ainda não acredito que me juntei com uma ladra de carros."])
    confere("fala esticada e cortada e guardada com os motivos", [m.split(":")[0].split(" (")[0] for m in _su.itens[0]["motivos"]],
            ["comprida demais", "a frase parece cortada", "faltou o resto da legenda"])
    _su.tratar("ev", {"ev": "sujeira_no_comeco", "t": 30, "lido": "Lucia.", "virou": "", "quem": "Lucia"})
    confere("legenda apagada pela limpeza e guardada", _su.itens[-1]["texto"], "Lucia.")
    _fala_su(3, 40, "Você é muito pior.", 1.3)
    _su.tratar("marca", None)
    _rel = _js.load(open(_os.path.join(_pasta, "relatorio.json"), encoding="utf-8"))
    _su.tratar("nota", (_rel[-1]["n"], "piár"))
    confere("botao da pagina guarda o que foi ouvido", (_su.itens[-1]["nota"], "Você ouviu: piár" in open(
        _os.path.join(_pasta, "relatorio.html"), encoding="utf-8").read()), ("piár", True))
    for _k in range(70):
        _fala_su(100 + _k, 100 + _k * 10, f"Vamos embora daqui agora {_k}.", 1.9)
    confere("so as 60 ultimas normais ficam", (sum(not i["motivos"] for i in _su.itens),
            sum(a.endswith(".wav") for a in _os.listdir(_pasta)) <= 63), (60, True))
    confere("F9 guarda a ultima fala, com o som", (_rel[-1]["texto"], _rel[-1]["marcada"], _os.path.exists(_os.path.join(_pasta, _rel[-1]["audio"]))),
            ("Você é muito pior.", True, True))
confere("som parado e medido", 0.9 < vogal_mais_longa(_tom[:24000], 24000) <= 1.0, True)

# camada de fundo: soma por baixo da voz principal, sem passar de 1
import threading as _th   # noqa: E402
import numpy as _np       # noqa: E402
_nv5 = Narrador.__new__(Narrador)
_nv5.trava_fundo = _th.Lock()
_nv5.fundo = _np.full(30, 0.5, _np.float32)
_saiu = []
_nv5._escrever = lambda b, sr: _saiu.append(_np.array(b))
_nv5._escrever_mix(_np.full(20, 0.8, _np.float32), 24000)
confere("fundo somado e limitado a 1", (_saiu[0].max() <= 1.0, len(_nv5.fundo)), (True, 10))
_nv5._escrever_mix(_np.zeros(20, _np.float32), 24000)
confere("fundo toca no silencio e acaba", (round(float(_saiu[1][:10].mean()), 2), float(_saiu[1][10:].max()), len(_nv5.fundo)),
        (0.5, 0.0, 0))

# legendas empilhadas de pessoas diferentes (assalto do GTA 6, 18/11 00:15): uma fala por pessoa
from nucleo.tela import eh_figurante, separar_falantes, tirar_idioma   # noqa: E402
for t, esperado in [
        ("Lucia: Você! Dinheiro no balcão, agora, porra! Pessoa local: Que bairro de merda, cara. Não dá pra fazer nada aqui.",
         [("Lucia", "Você! Dinheiro no balcão, agora, porra!"),
          ("Pessoa local", "Que bairro de merda, cara. Não dá pra fazer nada aqui.")]),
        ("Você! Dinheiro no balcão, agora, porra! Pessoa loeal;. Que bairro de merda, cara.",
         [("", "Você! Dinheiro no balcão, agora, porra!"), ("Pessoa local", "Que bairro de merda, cara.")]),
        ("Pessoa local: Que bairro de merda. Atendente: Ah! Tá, tá, só fica calma.",
         [("Pessoa local", "Que bairro de merda."), ("Atendente", "Ah! Tá, tá, só fica calma.")]),
        ("Só quero a grana. Pessoa local: Espanhol ' Ai, Santa Bárbara, me protege.",
         [("", "Só quero a grana."), ("Pessoa local", "Ai, Santa Bárbara, me protege.")]),
        ("Eu falei com o Gerente: ele disse que não.", [("", "Eu falei com o Gerente: ele disse que não.")]),
        ("Presta atenção: isso é sério.", [("", "Presta atenção: isso é sério.")]),
        ("Swanson: A Abigail disse que ele tá morrendo, Dutch.",
         [("Swanson", "A Abigail disse que ele tá morrendo, Dutch.")])]:
    confere(f"empilhadas {t[:35]!r}", separar_falantes([L(t)]), esperado)
confere("empilhadas em linhas", separar_falantes([L("Lucia: Rápido, porra!", y=0), L("Atendente: Pronto!", y=30)]),
        [("Lucia", "Rápido, porra!"), ("Atendente", "Pronto!")])
for n, esperado in [("Pessoa local", True), ("Pessoas locais", True), ("Turista 2", True), ("Lucia", False),
                    ("Policial", False), ("Atendente", False)]:
    confere(f"figurante {n!r}", eh_figurante(n), esperado)
# nivelador: o volume nao da degrau na emenda de dois pedacos ("A culpa é sua" em pedacos, 20/11)
from nucleo.vozes import Nivelador   # noqa: E402
_niv = Nivelador()
_p1 = _niv(_np.sin(_np.linspace(0, 600, 12000)).astype(_np.float32) * 0.05, 24000)
_p2 = _niv(_np.sin(_np.linspace(0, 600, 12000)).astype(_np.float32) * 0.2, 24000)
_ganho_fim1 = float(_np.abs(_p1[-600:]).max() / 0.05)
_ganho_ini2 = float(_np.abs(_p2[:600]).max() / 0.2)
confere("nivelador sem degrau na emenda", abs(_ganho_fim1 - _ganho_ini2) < 0.05 * _ganho_fim1, True)

# duas "Pessoa local" empilhadas com o nome em cores diferentes = duas pessoas (print do GTA 6, 20/11)
from PIL import ImageDraw as _Draw, ImageFont as _Fonte   # noqa: E402
from nucleo.tela import cor_do_nome, nome_da_cor   # noqa: E402
_im = _Img.new("RGB", (900, 70), (90, 90, 90))
_d = _Draw.Draw(_im)
try:
    _f = _Fonte.truetype("arial.ttf", 30)
except Exception:
    _f = None
_d.text((20, 10), "Pessoa local:", fill=(240, 150, 160), font=_f)
_d.text((215, 10), "Ah, olha só você!", fill=(255, 255, 255), font=_f)
_h_rosa = cor_do_nome(_im, ("Pessoa local: Ah, olha só você!", 20, 8, 500, 45))
confere("cor do nome rosa", _h_rosa is not None and nome_da_cor(_h_rosa), "rosa")
confere("fala branca nao tem cor de nome", cor_do_nome(_im, ("Ah, olha só você!", 215, 8, 500, 45)), None)
_n_cor = Nucleo.__new__(Nucleo)
_dup = [("Pessoa local", "Ah, olha só você!"), ("Pessoa local", "Belo trabalho, demente!")]
_im2 = _Img.new("RGB", (900, 120), (90, 90, 90))
_d2 = _Draw.Draw(_im2)
for _y, _cor, _fala in [(10, (240, 150, 160), "Ah, olha só você!"), (65, (150, 230, 230), "Belo trabalho, demente!")]:
    _d2.text((20, _y), "Pessoa local:", fill=_cor, font=_f)
    _d2.text((215, _y), _fala, fill=(255, 255, 255), font=_f)
_bl = [("Pessoa local: Ah, olha só você!", 20, 8, 470, 45), ("Pessoa local: Belo trabalho, demente!", 20, 63, 560, 100)]
_sep = [n for n, _ in _n_cor._separar_por_cor(_dup, _bl, _im2, 1.0)]
confere("empilhadas mesmo nome, cores diferentes", len(set(_sep)) == 2 and all(s.startswith("Pessoa local (") for s in _sep), True)
_sem_cor = [n for n, _ in Nucleo.__new__(Nucleo)._separar_por_cor(_dup, _bl, _Img.new("RGB", (900, 120)), 1.0)]
confere("empilhadas sem cor lida: numeradas diferentes", len(set(_sem_cor)), 2)

# voz pelo TOM da voz original + "Pessoa desconhecida" homem e mulher separados (20/11)
from nucleo.identidade import Elenco as _Elenco   # noqa: E402


class _BancoTom:
    vozes = {"h_grave": {"categoria": "homem", "nome": "G"}, "h_media": {"categoria": "homem", "nome": "M"},
             "m_1": {"categoria": "mulher", "nome": "F"}}
    tons = {"h_grave": 100.0, "h_media": 135.0, "m_1": 230.0}

    def da_categoria(self, c):
        return [k for k, v in self.vozes.items() if v["categoria"] == c]

    def tom(self, v):
        return self.tons.get(v)


class _PerfilVazio:
    def __init__(self):
        self.personagens = {}

    def salvar(self):
        pass


_el = _Elenco(_PerfilVazio(), _BancoTom())
confere("tom grave -> voz grave", _el._voz_para("A", "homem", 98)[0], "h_grave")
confere("tom medio -> voz media", _el._voz_para("B", "homem", 140)[0], "h_media")
confere("ajuste fino no maximo 5%", _el._voz_para("C", "homem", 60)[1], 0.95)
_el.perfil.personagens["Pessoa desconhecida"] = {"categoria": "homem", "voz": "h_grave", "tom": 1.0, "vel": 1.0}
confere("variante mulher", _el.variante("Pessoa desconhecida", "mulher", 210)[0], "Pessoa desconhecida (mulher)")
confere("variante usa voz de mulher", _el.perfil.personagens["Pessoa desconhecida (mulher)"]["voz"], "m_1")

# erros de OCR das falas do GTA 6 (18-20/11)
for lido, certo in [("Fica atrás de mim, amor, fiea atrás de mim.", "Fica atrás de mim, amor, fica atrás de mim."),
                    ("Não tem nâda aqui.", "Não tem nada aqui."), ("Vem çom a gente.", "Vem com a gente."),
                    ("Qual é, maño!", "Qual é, mano!"), ("Que porrra é essa?", "Que porra é essa?"),
                    ("Nâo sei.", "Não sei."), ("kkkk muito bom", "kkkk muito bom"), ("AAA!", "AAA!")]:
    confere(f"ocr {lido!r}", dic.consertar(lido), certo)

# "É" que o OCR leu sem acento: a voz lia "e" (teste do assalto, 20/11)
for t, esperado in [("E um assalto!", "É um assalto!"), ("E claro.", "É claro."), ("E isso.", "É isso."),
                    ("E isso que você fez?", "E isso que você fez?"), ("E mesmo assim ele foi.", "E mesmo assim ele foi."),
                    ("E um dia ele voltou pra casa.", "E um dia ele voltou pra casa."), ("E você?", "E você?"),
                    ("Isso. E sério?", "Isso. É sério?"),
                    # GTA 6, 20/11 09:37: legenda "Escuta, mano. É seu dia de sorte."
                    ("Escutar mano. E seu dia de sorte.", "Escuta, mano. É seu dia de sorte."),
                    ("E seu irmão?", "E seu irmão?"), ("E meu pai morreu ontem.", "E meu pai morreu ontem."),
                    ("Vou falar cara a cara.", "Vou falar cara a cara.")]:
    confere(f"acento no É {t!r}", preparar_fala(t), esperado)
confere("etiqueta de idioma",tirar_idioma("(Espanhol) Ai, Santa Bárbara."), "Ai, Santa Bárbara.")
confere("sem etiqueta", tirar_idioma("Espanta os pombos."), "Espanta os pombos.")

# "Ah..." esticado pelo XTTS (22/11): encurta a 1a vogal sem estalo e sem mexer no resto
from nucleo.vozes import comeca_com_interjeicao, encurtar_interjeicao   # noqa: E402
for t, esp in [("Ah...", True), ("Ah, merda.", True), ("Hum, legal.", True), ("Hm... Sim.", True), ("Oh.", True),
               ("Agora não.", False), ("É isso.", False), ("Oi!", False), ("Ahmed chegou.", False), ("Uhum.", False)]:
    confere(f"interjeicao {t!r}", comeca_com_interjeicao(t), esp)
_sr = 24000
_tt = _np.arange(int(_sr * 0.6)) / _sr
_f0 = 180 - 60 * _tt                                  # tom caindo, como no "aaah" do XTTS
_vog = (0.5 * _np.sin(2 * _np.pi * _np.cumsum(_f0) / _sr)).astype(_np.float32)
_aud = _np.concatenate([_np.zeros(1200, _np.float32), _vog, _np.zeros(6000, _np.float32)])
_cur = encurtar_interjeicao(_aud, _sr, sozinha=True)
from nucleo.vozes import so_interjeicao   # noqa: E402
for t, esp in [("Ah...", True), ("Oh.", True), ("Hm", True), ("Ah, merda.", False), ("Hm... Sim.", False)]:
    confere(f"so interjeicao {t!r}", so_interjeicao(t), esp)
confere("vogal de 0,6 s encurtada", round((len(_aud) - len(_cur)) / _sr, 1), 0.3)
confere("sem estalo na emenda", float(_np.abs(_np.diff(_cur)).max()) <= float(_np.abs(_np.diff(_aud)).max()) * 1.2, True)
_curta = _np.concatenate([_np.zeros(1200, _np.float32), _vog[:int(_sr * 0.3)], _np.zeros(6000, _np.float32)])
confere("vogal normal fica igual", len(encurtar_interjeicao(_curta, _sr, sozinha=True)), len(_curta))

# GTA 6 22/11 (noite): nome com lixo, palavra partida, nome picotado antes do ":" e lixo curto
import time as _time   # noqa: E402


class _PerfilGta:
    personagens = {"Jason": {}, "Lucia": {}, "Pessoa local": {}, "Policiais": {}, "Policial": {}}


_q = Nucleo.__new__(Nucleo)
_q.perfil, _q.dic, _q.ult_nomes, _q.ult_nomes_t = _PerfilGta(), dic, [], []
_q._falou_t = {"lucia": _time.time()}
for lido, certo in [("VIL'frcia", "Lucia"), ("Úucia", "Lucia"), ("Marcia", "Marcia")]:
    confere(f"nome com lixo {lido}", _q._nome_canonico(lido), certo)
_q._falou_t = {}
confere("so corrige quem falou ha pouco", _q._nome_canonico("VIL'frcia") != "Lucia", True)
confere("nome picotado antes do :", _q._nome_na_fala("Pés s a l cal: Mas que merda?"), ("Pessoa local", "Mas que merda?"))
confere("frase com : nao e nome", _q._nome_na_fala("Eu disse: vai embora agora."), ("", "Eu disse: vai embora agora."))
for t, esp in [("Bté F.", True), ("too se oe).", True), ("Ná-ã!", False), ("Vai se lascar!", False),
               ("Até mais, Dezão.", False), ("Liberalóide.", False), ("Urgh, brega.", False), ("Ué, ui.", False)]:
    confere(f"lixo curto {t!r}", _q._lixo_curto(t), esp)
confere("palavra partida pelo OCR", Leitor._juntar(["Só... man dá uma mensagem quand e chegar.", "Só... manda uma mensagem quando chegar."]),
        "Só... manda uma mensagem quando chegar.")
confere("de mais x demais fica", Leitor._juntar(["Eu falei de mais hoje.", "Eu falei demais hoje."]), "Eu falei de mais hoje.")
from nucleo.identidade import eh_plural   # noqa: E402
for n_, esp in [("Turistas", True), ("Policiais", True), ("Banda", True), ("Marcus", False), ("Lucia", False), ("Pessoa local", False)]:
    confere(f"grupo {n_}", eh_plural(n_), esp)

# GTA 6 23/11: etiqueta de idioma, resto do nome na fala, objetivo repetido e nome estragado
from nucleo.limpeza import SemNomeRepetida, consertar_palavras_do_nome, sujeira_no_comeco, tirar_idioma   # noqa: E402
for t, esp in [("Ilsspanh ll Que se foda isso!", "Que se foda isso!"), ("Espanhol Meu carro! Socorro!", "Meu carro! Socorro!"),
               ("Fspanhol Meu carro!", "Meu carro!"), ("flespanh lil (Que se foda isso!", "Que se foda isso!"),
               ("Espanhol, eu?", "Espanhol, eu?"), ("Espera Aí, mano.", "Espera Aí, mano."),
               ("Pessoas Que vão embora.", "Pessoas Que vão embora."), ("Que se foda isso!", "Que se foda isso!")]:
    confere(f"idioma {t!r}", tirar_idioma(t), esp)
for t, n_, esp in [("Pessoas locais.sai da frente!", "Pessoa local", "Sai da frente!"), ("Pessoa local.", "Pessoa local", ""),
                   ("loca;: Ei! Segura o volante!", "Pessoa local", "Ei! Segura o volante!"),
                   ("Pessoa loca;: Ei! Segura o volante!", "Pessoa local", "Ei! Segura o volante!"),
                   ('t": Ei cara, o que você tá querendo?', "Turista", "Ei cara, o que você tá querendo?"),
                   ("Potici?iis:' Não se mexe!", "Policiais", "Não se mexe!"),
                   ("A COUNTY Mas porra, tô de condicional.", "Desconhecidos", "Mas porra, tô de condicional."),
                   ("Olha só: eu não sei.", "Jason", "Olha só: eu não sei."), ("Jason, vem cá!", "Lucia", "Jason, vem cá!"),
                   ("É o FIB Aqui.", "Jason", "É o FIB Aqui."), ("Não. Para com isso.", "Pessoa local", "Não. Para com isso.")]:
    confere(f"sujeira {t!r}", sujeira_no_comeco(t, n_), esp)
confere("nome com maiuscula no fim", consertar_palavras_do_nome("TrabalhadoreS", {}), "Trabalhadores")
confere("nome com cedilha falsa", consertar_palavras_do_nome("Desçonhecidos", {"desconhecidos": 900}), "Desconhecidos")
_sn = SemNomeRepetida(180)
_ouv = [_sn.repetida(t, i * 10.0) for i, t in enumerate(
    ["Fale com o policial penal.", "Não acredito que voc...", "policial penal.", "Fale dom o policial penal.",
     "Não acredito que voc.", "policial per gal.", "ale com o policial penal.", "Dirija até a prisão.", "Vá até a recepção."])]
confere("objetivo repetido", _ouv, [False, False, True, True, True, True, True, False, False])
confere("volta a falar depois do prazo", _sn.repetida("Dirija até a prisão.", 300.0), False)
for t, n_, esp in [("Pessoas Da próxima vez, não deixa ter uma próxima vez!", "Pessoa local", "Da próxima vez, não deixa ter uma próxima vez!"),
                   ("ã! Não!", "Jason", "Não!"), ("0-agente da condicional tá no meu pé.", "Lucia", "O agente da condicional tá no meu pé."),
                   ("E, convenhamos, mas... você é muito pior.", "Lucia", "E, convenhamos, mas... você é muito pior."),
                   ("E, preciso disso mais do que você.", "Jason", "É, preciso disso mais do que você."),
                   ("Vai' tomar no cul Você precisa.", "Turista", "Vai tomar no cu Você precisa."),
                   ("Ah! Não!", "Jason", "Ah! Não!"), ("E eu com isso?", "Jason", "E eu com isso?"),
                   ("não me toca!.", "Turista", "não me toca!")]:
    confere(f"sujeira {t!r}", sujeira_no_comeco(t, n_), esp)
from nucleo.limpeza import DitaHaPouco, aviso_do_ps5, botao_do_jogo   # noqa: E402
_dh = DitaHaPouco(4.0)
for q_, t, s_, esp in [("Lucia", "Meu Deus, para... Me encontra no banco, ok?", 0, False), ("Lucia", "Ah, meu banco, ok?", 0.4, True),
                       ("Turista", "não, não, não, não, não me toca, não me toca!", 1, False),
                       ("Pessoa local", "Cara... vai se foder... merda...", 2, False),
                       ("Turista", "Não, não, não, não, não, não me toca, toca!", 3, True),
                       ("Lucia", "Preciso de um lugar pra depositar meus, sei lá,", 10, False), ("Lucia", "sei lá,", 10.5, True),
                       ("Lucia", "dois dólares por hora.", 11, False), ("Jason", "Não!", 12, False), ("Jason", "Não!", 13, False),
                       ("Policiais", "Para esse veículo!", 20, False), ("Policiais", "Para agora mesmo!", 22, False),
                       ("Policiais", "Para esse veículo!", 27, False)]:
    confere(f"dita ha pouco {t!r}", _dh.repetida(q_, t, s_), esp)
for t, esp in [("E quase um garotinho.", "É quase um garotinho."), ("E isso, tô indo pra cama.", "É isso, tô indo pra cama."),
               ("E isso que você fez?", "E isso que você fez?"), ("Ali, nossa.", "Ah, nossa."), ("Ali, perto da porta.", "Ali, perto da porta."),
               ("Jay, você trá me encarando.", "Jay, você tá me encarando."), ("I: Ah, merda.", "Ah, merda."), ("ppra usar.", "pra usar.")]:
    confere(f"sujeira {t!r}", sujeira_no_comeco(t, "Lucia"), esp)
from nucleo.limpeza import nome_sem_fala, placar   # noqa: E402
confere("fala no nome", [nome_sem_fala("VJasorli Manda um", "Manda um Buckme."), nome_sem_fala("Pessoa local", "Local errado.")],
        ["VJasorli", "Pessoa local"])
confere("placar", [placar("100 4.900 para a próxima meta"), placar("12."), placar("100 dólares por hora.")], [True, False, False])
for t, n_, esp in [("Lucia, Oi? O que foi?", "Lucia", "Oi? O que foi?"), ("Lucia, vem cá.", "Jason", "Lucia, vem cá."),
                   ("Gosto do seu cabelo assina-o SENTAR", "Jason", "Gosto do seu cabelo."),
                   ("Não tô pedindo pro Donnie;-tô pedindo pra você.", "Brian", "Não tô pedindo pro Donnie, tô pedindo pra você."),
                   ("Claro. Sim, sem-problema.", "Jason", "Claro. Sim, sem problema."), ("Aproxime-se, cara.", "Jason", "Aproxime-se, cara."),
                   ("Se divirtam, pombinhoS!", "Cal", "Se divirtam, pombinhos!"), ("Fala com a polícia do FIB!", "Cal", "Fala com a polícia do FIB!"),
                   ("da.';t- Porque tô pouco me fodendo.", "Jason", "Porque tô pouco me fodendo."),
                   ("eu... Não sei.", "Jason", "eu... Não sei.")]:
    confere(f"sujeira {t!r}", sujeira_no_comeco(t, n_), esp)
confere("tô nao vira tio", Leitor._juntar(["TIO os Kingfishers num ouvido e com ele no outro.", "Tô com os Kingfishers num ouvido e com ele no outro."]),
        "Tô com os Kingfishers num ouvido e com ele no outro.")
_lp = Leitor(dict(PADRAO))
_saiu = []
for _i, _t in enumerate(["Ei, Você não disse que ela te deu um pé na bunda", "Ei, você não disse que ela deu um pé na bunda",
                         "Ei, você não disse deu um pé na bunda", "você não disse que ela te deu um pé na bunda",
                         "Cali-Ei você não disse que ela te deu um pé na bunda", "Ei, você não disse que ela te deu um pé-na bunda",
                         # (cena embaralhada: a nova espera ~0,9 s juntando leituras; a legenda fica na tela)
                         ] + ["quando você não quis levar ela?"] * 9):
    _saiu += [f for f, _, _ in _lp.tick(_t, 100 + _i * 0.13)]
confere("legenda sem ponto que sumiu", (len(_saiu), _saiu[0].endswith("que ela te deu um pé na bunda"), _saiu[-1]),
        (2, True, "quando você não quis levar ela?"))
for t, n_, esp in [("Agente da condicional Nah, minha perna.", "Agente da condicional", "Nah, minha perna."),
                   ("Temos que ir Espanhol Passa a grana!", "Jason", "Temos que ir."),
                   ("O Brian disse que o atravessa dor cuidava disso.", "Jason", "O Brian disse que o atravessador cuidava disso."),
                   ("Ah, por ra, é a gente?", "Lucia", "Ah, porra, é a gente?"), ("T á, peraí.", "Lucia", "Tá, peraí."),
                   ("Pouso s repetidos no Delta.", "Segurança", "Pousos repetidos no Delta."), ("Herda!", "Lucia", "Merda!"),
                   ("Merda, Lu!Sua tornozeleira disparou?", "Jason", "Merda, Lu! Sua tornozeleira disparou?"),
                   ("Tô com 30 chamadas. perdidas do agente.", "Lucia", "Tô com 30 chamadas perdidas do agente."),
                   ("vai- pra casa agora.", "Lucia", "vai pra casa agora."), ('Há..." Tá meio longe.', "Jason", "Há... Tá meio longe."),
                   ("Merda... vou dar um jeito.", "Jason", "Merda... vou dar um jeito."), ("Você não tava atendendo o celular:", "Joe", "Você não tava atendendo o celular.")]:
    confere(f"sujeira {t!r}", sujeira_no_comeco(t, n_), esp)
from nucleo.limpeza import Objetivos   # noqa: E402
_ob = Objetivos()
_ob.viu("Voe até um local de entrega.", 0); _ob.viu("Voe até um local de entrega.", 0.2); _ob.viu("Esconda os narcóticos no depósito.", 1)
_ob.viu("Esconda os narcóticos no depósito.", 1.2)
confere("objetivo colado", [_ob.tirar(t, 5) for t in ["Você tá bem? Voe até um local de entrega.", "Voe até um Iocal de entrega.", "Esconda os narcóticos no",
        "A gente tá chegando na entrega. Pronta?", "Espere aí. Eu vou.", "Tá, vamos pensar a respeito, ok?"]],
        ["Você tá bem?", "", "", "A gente tá chegando na entrega. Pronta?", "Espere aí. Eu vou.", "Tá, vamos pensar a respeito, ok?"])
from nucleo.limpeza import tirar_dica   # noqa: E402
confere("dica colada", [tirar_dica(t) for t in ["Tô fazendo certo? Eu respiro estranho? Use e O para direcionar sua atenção.", "Use O e O para direcionar sua atenção.",
        "Você já parece mais em paz. Solte e para expirar.", "use e para deixar o pensamento passar.", "Use isso para abrir a porta.",
        "Segura firme.", "Solta ele pra mim.", "Mova essa bunda pra cá."]],
        ["Tô fazendo certo? Eu respiro estranho?", "", "Você já parece mais em paz.", "", "Use isso para abrir a porta.",
         "Segura firme.", "Solta ele pra mim.", "Mova essa bunda pra cá."])
confere("nome com numeros", sujeira_no_comeco("Pessoas210cais: Ei! Eu vi tudo.", "Pessoa local"), "Ei! Eu vi tudo.")
confere("ena nada", sujeira_no_comeco("Foca na respiração. E não pensa ena nada.", "Lucia"), "Foca na respiração. E não pensa em nada.")
confere("e so sentar", sujeira_no_comeco("E só sentar e respirar.", "Lucia"), "É só sentar e respirar.")
_le, _ecos = Leitor(dict(PADRAO)), []
for _i, _t in enumerate(["Meditar."] * 4 + [""] * 6 + ["Meditar?"] * 5):
    _ecos += [f for f, _, _ in _le.tick(_t, 200 + _i * 0.13)]
confere("pergunta de volta", _ecos, ["Meditar.", "Meditar?"])
confere("pergunta de volta na voz", [_nv._repetido("Meditar.", "Lucia"), _nv._repetido("Meditar?", "Jason"), _nv._repetido("Meditar?", "Jason")],
        [False, False, True])
confere("aviso do PS5", [aviso_do_ps5("E Ver tela de você"), aviso_do_ps5("Vai ver só.")], [True, False])
confere("botao", [botao_do_jogo("O DEFINIR DESTINO,"), botao_do_jogo("Obrigado!")], [True, False])
confere("objetivo nao e nome", _q._nome_canonico("Fale.com o"), "")

# ---- GTA 6, 24/11 (sessao 12:51): nome colado sem ":", cargo comprido, objetivo na voz de alguem
from nucleo.util import normalizar   # noqa: E402
from nucleo.vozes import acentuar_e   # noqa: E402
from nucleo.limpeza import objetivo_com_dono, pedaco_de_objetivo, prefixo_estragado, resto_do_nome   # noqa: E402
for t, n_, esp in [("Mattia Depois você volta", "Mattia", "Depois você volta"), ("tia Eu falei, viu?", "Mattia", "Eu falei, viu?"),
                   ("ia Olha eles aí.", "Mattia", "Olha eles aí."), ("Mattia.", "Mattia", ""), ("Mattia!", "Mattia", "Mattia!"),
                   ("focal Quer atenção ou o quê?", "Pessoa local", "Quer atenção ou o quê?"), (")cal. Eu vou só embora...", "Pessoa local", "Eu vou só embora..."),
                   ("Pete Vou pousar aqui.", "Piloto Pete", "Vou pousar aqui."), ("li Não foi por falta de aviso!", "Donnie", "Não foi por falta de aviso!"),
                   ("Capítulo Fipa17 Conta logo!", "Capítulo Final", "Conta logo!"), ("i annie: Tá, bora voltar pro avião!", "Donnie", "Tá, bora voltar pro avião!"),
                   ("Pessoas locais. O Dr. Furacão vai sugar você!", "Pessoas locais amarelo", "O Dr. Furacão vai sugar você!"),
                   ("Pessoas eu podia ter morrido.", "Pessoa local", "eu podia ter morrido."),
                   # fala de verdade fica
                   ("do Brian e da Kat.", "Jason", "do Brian e da Kat."), ("com Donnie não dá.", "Jason", "com Donnie não dá."),
                   ("Jason Duval.", "Jason", "Jason Duval."), ("Jason, vem cá.", "Lucia", "Jason, vem cá."),
                   ("Não, não, tá de boa.", "Lucia", "Não, não, tá de boa.")]:
    confere(f"resto do nome {t!r}", resto_do_nome(t, n_), esp)
for t, esp in [("Do:. De nada.", "De nada."), ("faca:.: e daí terem que comprar", "e daí terem que comprar"), ("IA: Você tá bem?", "Você tá bem?"),
               ("Cara, que: porra foi aquela?", "Cara, que porra foi aquela?"), ("Jason:. Oi, cara.", "Jason: Oi, cara."),
               ("Eu disse: vai embora.", "Eu disse: vai embora."), (": O Brian sabe.", "O Brian sabe.")]:
    confere(f"prefixo {t!r}", prefixo_estragado(t), esp)
confere("objetivo com dono", [objetivo_com_dono(t) for t in ["Siga o Donnie.", "Entre no seu carro.", "Pilote a lancha.", "Resgate o Donnie de novo.",
        "Segue o Donnie.", "Espere aí!", "Espere, eu vou com você.", "Entra no carro.", "Vai pro avião!", "Fale com ele, porra."]],
        [True, True, True, True, False, False, False, False, False, False])
confere("pedaco de objetivo", [pedaco_de_objetivo(t) for t in ["até a pista de pouso.", "taco de sinuca.", "para a Shirley.", "prisão.",
        "o mágico, caralho.", "não se preocupa.", "Até a próxima.", "claro."]],
        [True, True, True, True, False, False, False, False])
for t, esp in [("Contato da Doze do Diabo: Estão vindo.", "Contato da Doze do Diabo"), ("O que eu quero saber de você: nada.", ""),
               ("Siga o Donnie até o Bar da Esquina: agora", "")]:
    confere(f"cargo comprido {t!r}", separar_nome([L(t)])[0], esp)
_q.perfil.personagens.update({"Contato da Doze do Diabo": {}, "Capítulo Final": {}})
_q._falou_t = {normalizar("Capítulo Final"): _time.time(), "lucia": _time.time()}
confere("cargo comprido com erro", [_q._nome_canonico("Contato Na Doze do Diabo"), _q._nome_canonico("Contato da Doze Ido Diabo")],
        ["Contato da Doze do Diabo"] * 2)
confere("fim do nome e a mesma pessoa", _q._nome_canonico("Final"), "Capítulo Final")
confere("cargo com virgula", _q._nome_na_fala("Pessoa local, Toma juízo, pode ser?"), ("Pessoa local", "Toma juízo, pode ser?"))
confere("chamado com virgula nao e nome", _q._nome_na_fala("Lucia, Você vem?")[0], "")
confere("nome cortado", _q._nome_na_fala("Luci Bom, ouvi falar que sim."), ("Lucia", "Bom, ouvi falar que sim."))
_dt = DitaHaPouco()
confere("sem nome e depois com nome", [_dt.repetida("", "Cara, que porra foi aquela? Quem faz isso?", 0), _dt.repetida("Donnie", "Cara, que porra foi aquela? Quem faz isso?", 2),
        _dt.repetida("Lucia", "Donnie!", 2.1)], [False, True, False])
confere("E bom / E so", [acentuar_e(t) for t in ["E só superstição!", "E bom você pagar!", "E só a TV que ficou ligada.", "E alugado!", "E só depois ele veio.",
        "E obrigado!", "E a Lucia?"]], ["É só superstição!", "É bom você pagar!", "É só a TV que ficou ligada.", "É alugado!", "E só depois ele veio.",
        "E obrigado!", "E a Lucia?"])
confere("placar meta", placar("4900 para a próxima meta Poupança família"), True)

# ---- GTA 6, 24/11 (sessao 20:41): voz trocada, acento do "É" pela imagem, buraco depois do "Ah"
from nucleo.tela import acento_em_cima, consertar_prefixo, cor_da_paleta   # noqa: E402
from nucleo.identidade import eh_generico   # noqa: E402
from nucleo.vozes import em_silencio, emendar_interjeicao, encurtar_pausa, preparar_fala as _prep   # noqa: E402
confere("mamae urso nao e crianca", [p for p in pistas_texto("Aguenta firme, mamãe urso!") + pistas_texto(
    "quer que o papai peça desculpas pra mamãe por ele") if p[1] == "crianca"], [])
confere("crianca chamando", [p[1] for p in pistas_texto("Mamãe, olha isso!")], ["crianca"])
confere("fala da esposa nao e crianca", _Elenco._decidir({"s": {"m": 5.7}, "i": {"crianca": 1.6, "adulto": 1}})[0], "homem")
_el2 = _Elenco(_PerfilVazio(), _BancoTom())
for _k in range(30):
    _el2.observar("Brian", "Vamos embora logo.")
_v0 = _el2.ficha("Brian")["voz"]
for _k in range(4):
    _el2.observar("Brian", "Mamãe, vem cá!")
confere("depois de 20 falas a idade nao muda", (_el2.ficha("Brian")["categoria"], _el2.ficha("Brian")["voz"]), ("homem", _v0))
_el2.perfil.personagens["Pessoa desconhecida"] = {"categoria": "mulher", "voz": "m_1", "tom": 1.0, "vel": 1.0, "falas": 98,
    "fixo": False, "pistas": ["disse “obrigada”"], "pontos": {"s": {"f": 6.4}}, "mudou_tarde": True, "confianca": 0.6}
_el2.observar("Pessoa desconhecida", "Muito obrigada!")
confere("generico nao guarda sexo do texto", _el2.ficha("Pessoa desconhecida")["categoria"], "homem")
_vp = _el2.ficha("Pessoa desconhecida")["voz"]
_el2.observar("Pessoa desconhecida", "Obrigada!")
confere("generico: voz nao muda", _el2.ficha("Pessoa desconhecida")["voz"], _vp)
confere("eh generico", [eh_generico(x) for x in ["Pessoa local", "Policiais", "Turista", "Jason", "Kingfishers", "Aviador"]],
        [True, True, True, False, False, False])
confere("paleta", [cor_da_paleta(h) for h in (30, 60, 72, 158, 172, 181, 300, 351, 2)],
        ["laranja", "amarelo", "amarelo", "verde", "ciano", "ciano", "roxo", "rosa", "rosa"])
import collections as _col   # noqa: E402
import numpy as np   # noqa: E402
_nf = Nucleo.__new__(Nucleo)
_nf.elenco = _el2
_fb = _el2.ficha("Pessoa desconhecida")
_nf._cores_lidas = _col.deque([(_time.time(), "Pessoa desconhecida", 61, "Ei, quem é você?"), (_time.time(), "Pessoa desconhecida", 157, "Sou o cara da festa."),
                               (_time.time(), "Pessoa desconhecida", 298, "Que talento, obrigada!")])
_ag = _time.time()
_a = _nf._voz_do_figurante("Pessoa desconhecida", "Ei, quem é você?", _fb, True, _ag)
_b = _nf._voz_do_figurante("Pessoa desconhecida", "Sou o cara da festa.", _fb, True, _ag)
_c = _nf._voz_do_figurante("Pessoa desconhecida", "Que talento, obrigada!", _fb, True, _ag)
confere("1o figurante usa a voz da ficha", _a["voz"], _fb["voz"])
confere("outra cor, outra voz", _b["voz"] != _a["voz"], True)
confere("so quem disse obrigada e mulher", (_a["categoria"], _b["categoria"], _c["categoria"]), ("homem", "homem", "mulher"))
confere("mesma legenda nao troca", _nf._voz_do_figurante("Pessoa desconhecida", "Ei, quem é você?", _fb, False, _ag + 1)["voz"], _c["voz"])
confere("mesma cor volta com a mesma voz", _nf._voz_do_figurante("Pessoa desconhecida", "Ei, quem é você?", _fb, True, _ag + 2)["voz"], _a["voz"])
# GTA 6, comeco do jogo: "Pessoa desconhecida" lilas = Jason, amarelo-limao = Lucia, ate os 2 nomes (26/12)
class _PerfilIni:
    def __init__(self):
        self.personagens = {}
    def salvar(self):
        pass
class _BancoIni:
    def do_personagem(self, n):
        return n.lower() if n in ("Jason", "Lucia") else None
class _ElencoIni:
    def __init__(self):
        self.perfil, self.banco = _PerfilIni(), _BancoIni()
    def ficha(self, n):
        return self.perfil.personagens.get(n)
_ni = Nucleo.__new__(Nucleo)
_ni.elenco = _ElencoIni()
_ni.perfil = _ni.elenco.perfil
_pd = "Pessoa desconhecida"
_ni._cores_lidas = _col.deque([(_ag, _pd, 71.5, "O que você tá fazendo com o carro da minha mãe, ok?"), (_ag, _pd, 71.5, "O que você tá fazendo com o carro da minha mãe, ok?"),
                               (_ag, _pd, 300.0, "Ok..."), (_ag, _pd, 157, "Sou o cara da festa.")])
def _ini(fala, base=_pd, nova=True):
    return _ni._protagonista_pela_cor(base, fala, nova, _ag)
confere("inicio: lilas e o Jason", _ini("Ok..."), "Jason")
confere("inicio: continuacao da legenda nao troca", _ini("Sou o cara da festa.", nova=False), "Jason")
confere("inicio: amarelo e a Lucia", _ini("O que você tá fazendo com o carro da minha mãe, ok?"), "Lucia")
confere("inicio: outra cor segue figurante", _ini("Sou o cara da festa."), None)
# resposta em cinza, sem nome nem cor (28/12)
def _cinza_ini(ultimo, dono, quem=_pd, dt=2):
    _ni._ini_quem, _ni._cinza_quem = (ultimo, _ag - dt), (dono, quem, _ag)
    return _ni._protagonista_em_cinza(quem, _ag)
confere("inicio em cinza: embaixo de um dos dois e o outro", (_cinza_ini("Lucia", _pd), _cinza_ini("Jason", _pd)), ("Jason", "Lucia"))
confere("inicio em cinza: embaixo do policial, 'Ah, merda.' e 'Idiota.'",
        (_cinza_ini("Lucia", "Policial"), _ni._protagonista_em_cinza(_pd, _ag + 3)), ("Jason", "Lucia"))
confere("inicio em cinza: outro nome ou conversa velha nao entra", (_cinza_ini("Lucia", _pd, "Policial"), _cinza_ini("Lucia", _pd, dt=30)), (None, None))
from PIL import Image as _ImC, ImageDraw as _DrC, ImageFont as _FoC   # noqa: E402
# cinza sobre fundo claro (a pele) continua cinza; duas linhas brancas nao se separam (28/12)
from nucleo.tela import separar_cinza as _sepc   # noqa: E402
import numpy as _npc   # noqa: E402
def _duas(b1, b2):
    a = _npc.full((100, 400, 3), 60, _npc.uint8)
    a[5:40:3], a[60:95:3] = b1, b2
    return len(_sepc(_ImC.fromarray(a), [("Pessoa desconhecida: Roubei pra minha mãe.", 0, 0, 399, 45), ("Uau.", 0, 55, 399, 99)])[1])
confere("cinza: fundo escuro, fundo claro, branca", (_duas(245, 150), _duas(225, 173), _duas(245, 225)), (1, 1, 0))
# ":" lido como ".": a cor do nome vale igual (28/12)
_imc = _ImC.new("RGB", (900, 60), (45, 38, 42))
_foc = _FoC.truetype("arial.ttf", 32)
_dc = _DrC.Draw(_imc)
_dc.text((10, 10), "Pessoa desconhecida:", font=_foc, fill=(250, 170, 250))
_xc = 10 + _dc.textlength("Pessoa desconhecida: ", font=_foc)
_dc.text((_xc, 10), "Ah, é? Como assim?", font=_foc, fill=(248, 248, 248))
_fimc = _xc + _dc.textlength("Ah, é? Como assim?", font=_foc)
for _lido in ("Pessoa desconhecida. Ah, é? Como assim?", "pessoa desconhecida: Ah, é? Como assim?", "Pessoa 'desconhecida. Ah, é? Como assim?"):
    _antes_c, _ni._cores_lidas = _ni._cores_lidas, _col.deque(maxlen=80)
    _ni._separar_por_cor([("", _lido)], [(_lido, 10, 8, _fimc, 50)], _imc, 1.0)
    confere(f"inicio: cor de {_lido[:22]!r}", _ni._protagonista_pela_cor(_pd, "Ah, é? Como assim?", True, _time.time()), "Jason")
    _ni._cores_lidas = _antes_c
_ni._ini_ult = (_pd, None, _ag)
confere("inicio: outro nome generico nao entra", _ini("Ok...", base="Pessoa local"), None)
for _nome_i in ("Jason", "Lucia"):
    confere(f"inicio: vale antes de aparecer {_nome_i}", _ini("Ok..."), "Jason")
    _ni._marcar_nome_visto(_nome_i, _ni.perfil.personagens.setdefault(_nome_i, {}))
confere("inicio: acaba com os 2 nomes vistos", _ini("Ok..."), None)
_ni.perfil.salvar = lambda: None
_ni._recomeco_do_jogo("Dois anos atrás eu tava em Vice City.")
confere("inicio: frase comum nao religa", _ini("Ok..."), None)
_ni.cfg, _ni.dic = dict(PADRAO), Dicionario()
_ni.narr = type("N", (), {"falar": lambda s, *a, **k: None, "ocupado": lambda s: False, "recentes": []})()
for _k in range(12):
    _ni._ver_letreiro([("VICE CITY, DOIS ANOS ATRÁS", True)], False, 900 + _k * 0.15)
confere("inicio: o titulo do comeco religa as cores", (_ini("Ok..."), _ini("O que você tá fazendo com o carro da minha mãe, ok?")), ("Jason", "Lucia"))
for _nome_i in ("Jason", "Lucia"):
    _ni._marcar_nome_visto(_nome_i, _ni.perfil.personagens[_nome_i])
confere("inicio: sem o titulo, a fala da cena religa", (_ini("Ok..."), _ini("O que você tá fazendo com o carro da minha mãe, ok?"), _ini("Ok...")), (None, "Lucia", "Jason"))
_ni._figs = {("x", 1): {"voz": "marcos_1", "categoria": "homem", "t": 0}}
_v9 = [(_ni._voto_da_escuta("marcos_1", {"sexo": s}, c) or (None,))[0] for s, c in
       (("m", True), ("f", True), ("f", False), ("f", True), ("f", True))]
confere("a voz da cor so troca com maioria", _v9, ["m", "m", "m", "f", "f"])
confere("voz que nao e de cor", _ni._voto_da_escuta("jason", {"sexo": "f"}, True), None)
for _nome_i in ("Jason", "Lucia"):
    _ni._marcar_nome_visto(_nome_i, _ni.perfil.personagens[_nome_i])
del _ni.perfil.personagens["Jason"]
confere("inicio: apagar o Jason da lista liga de novo", _ini("Ok..."), "Jason")
confere("nome proprio nao muda", _nf._voz_do_figurante("Jason", "Oi.", {"voz": "jason"}, True, _ag)["voz"], "jason")
for _t, _esp in [("Pessoa: desconhecida: Não grita comigo!", "Pessoa desconhecida: Não grita comigo!"),
                 ("pessoas locais: Ei se liga", "Pessoas locais: Ei se liga"), ("F) desconhecida: No verão", "Pessoa desconhecida: No verão"),
                 ("Pessoa local: Oi.", "Pessoa local: Oi."), ("Banco local: aberto", "Banco local: aberto")]:
    confere(f"prefixo generico {_t!r}", consertar_prefixo((_t, 0, 0, 1, 1))[0], _esp)


def _letra(txt, fundo):
    im = _Img.new("RGB", (120, 80), fundo)
    _Draw.Draw(im).text((30, 25), txt, fill=(245, 245, 245), font=_f, stroke_width=2, stroke_fill=(0, 0, 0))
    x0, y0, x1, y1 = _Draw.Draw(im).textbbox((30, 25), "E", font=_f)
    return acento_em_cima(im, x0, y0, x1 - x0, y1 - y0)


for _fundo in [(20, 20, 20), (120, 110, 90), (235, 235, 240)]:
    confere(f"acento do É na imagem, fundo {_fundo}", (_letra("É", _fundo), _letra("E", _fundo)), (True, False))
_dk = Dicionario()
confere("fundir prefere o acento", _dk.fundir("E melhor abaixar.", "É melhor abaixar."), "É melhor abaixar.")
for _t, _esp in [("Ah, sabe como é.", "Ah sabe como é."), ("Hã, qual é?", "Hã qual é?"), ("Ah... você vem?", "Ah você vem?"),
                 ("Ah! Lucia!", "Ah! Lucia!"), ("Ah, ah, Mattia.", "Ah ah Mattia."), ("Olha, vai.", "Olha, vai."), ("Ah...", "Ah..."),
                 ("O quê? Ah, sim.", "O quê? Ah sim.")]:
    confere(f"emendar {_t!r}", emendar_interjeicao(_t), _esp)
confere("há vira hã so na hesitacao", [_prep(x) for x in ["Ah, há, posso pegar?", "Há... sinto muito", "Não há nada aqui.", "Há dois dias."]],
        ["Ah, hã, posso pegar?", "Hã, sinto muito", "Não há nada aqui.", "Há dois dias."])
_tt = np.arange(int(24000 * .33)) / 24000
_vog = (0.3 * np.sin(2 * np.pi * 120 * _tt)).astype(np.float32)
_bur = np.concatenate([_vog, np.zeros(int(24000 * .55), np.float32), _vog])
confere("buraco depois do Ah", abs(len(encurtar_pausa(_bur, 24000, 0.06)) / 24000 - 0.72) < 0.03, True)
from nucleo.vozes import arrumar_interjeicao as _arr   # noqa: E402
confere("É, com virgula: silencio encurtado no som", (len(_arr(_bur, 24000, "É, bom, vê se troca")) < len(_bur), len(_arr(np.concatenate([_vog, _vog]), 24000, "É, bom")) == 2 * len(_vog)), (True, True))
confere("sem buraco fica igual", len(encurtar_pausa(np.concatenate([_vog, _vog]), 24000, 0.06)), 2 * len(_vog))
confere("pausa que nao acabou", (em_silencio(_bur[:int(24000 * .8)], 24000), em_silencio(_bur, 24000)), (True, False))

# ---- 29/11 (GTA 6, mergulho no barco)
# objetivo grudado no fim da fala de alguem
from nucleo.limpeza import DitaHaPouco as _DH, objetivo_no_fim   # noqa: E402
for _t, _esp in [("Qual e, por favor... Decida o que fazer com o Arnold.", "Qual e, por favor..."),
                 ("Só não deixa os pontos abrirem! Defenda o Jason.", "Só não deixa os pontos abrirem!"),
                 ("Na escuta? Ei, ei! Responde! Rasteje até a arma.", "Na escuta? Ei, ei! Responde!"),
                 ("Eu vou. Siga em frente, você.", "Eu vou. Siga em frente, você."), ("Lide com o Kolts.", "Lide com o Kolts.")]:
    confere(f"objetivo no fim {_t!r}", objetivo_no_fim(_t)[0], _esp)
# legenda de cima (ja dita) lida junto com a nova
_d2 = _DH()
_d2.repetida("Kyle", "Foi só uma vez!", 0)
_d2.repetida("Kyle", "Quem é que faz paraquedismo às seis da manhã?", 1)
confere("empilhadas ja ditas", _d2.tirar_ja_dita("Kyle", "Foi só uma vez! Quem é que faz paraquedismo às seis da manhã?", 3), "")
_d2.repetida("Lucia", "Você tá mal, Jay, temos que ir...", 10)
confere("empilhada de outra pessoa", _d2.tirar_ja_dita("Jason", "Você tá mal, Jay, temos que ir... Não me leva pro hospital.", 12),
        "Não me leva pro hospital.")
confere("resposta igual fica", _d2.tirar_ja_dita("Jason", "Meditar?", 12), "Meditar?")
_d2.repetida("Jason", "Assim você cala a boca.", 20)
confere("nome com virgula repetindo", _d2.repetida("", "Jason, Assim você cala a boca.", 21), True)
# nome estragado salvo no perfil volta a ser quem fala muito
_n.perfil.personagens = {"Vicki": {"falas": 144}, "Vieki": {"falas": 11}, "Taxista": {"falas": 2}, "Turista": {"falas": 200},
                         "Motoristas": {"falas": 16}, "Motorista": {"falas": 127}}
confere("nomes estragados", [_n._nome_canonico(x) for x in ["Vieki", "Wcki", "Taxista", "Motoristas"]],
        ["Vicki", "Vicki", "Taxista", "Motoristas"])
# pontuacao do OCR no meio da palavra
for _t, _esp in [("As pesso.as não precisam", "As pessoas não precisam"), ("Essa-é-a beleza", "Essa é a beleza"),
                 ("chegar-no lugar", "chegar no lugar"), ("certo.?", "certo?"), (", Eu tenho!", "Eu tenho!"),
                 ("umas lembran-ças", "umas lembranças"), ("Fale-me agora.", "Fale-me agora."), ("um guarda-chuva", "um guarda-chuva"),
                 ("Kyle:Tô aqui", "Kyle:Tô aqui")]:
    confere(f"pontuacao no meio {_t!r}", _dk._pontuacao_no_meio(_t), _esp)
# legenda com palavras do MEIO comidas, logo depois da inteira: nao fala o pedaco
_lq = Leitor(dict(PADRAO))
_sq = []
_seqq = (["Se fizerem isso, vão voltar umas lembranças.épeicas.", "Se fizerem isso, vão vPlfrar umas lembranças.épicás.",
          "Se fizerem isso, vão vdl trar umas lembranças épicas.", "Se fizerem isso, vão voltar turnas lembrança épicas.",
          "Se fizerem isso, vão voltar umas lembrançasvépicas.", "Se fizerem isso, vão voltar umas lembranças épicas.",
          "Se fizerem isso, vão voltar umas lembranqsvépicas.", "Se fizerem isso, vão umas lembranqaS'épicase",
          "se fizerem isso, épicas.", "se fizerem isso, épicas.", "Se fizerem isso, vão umas",
          "se fizerem isso, épicas.", "Se fizerem isso, vão umas lembran-ças épicas;"] + ["Se fizerem isso, vão voltar umas lembranças épicas."] * 6)
for _i, _t in enumerate(_seqq):
    _sq += [f for f, _, _ in _lq.tick(_t, 200 + _i * 0.15)]
confere("pedaco com o meio comido", _sq, ["Se fizerem isso, vão voltar umas lembranças épicas."])

# relatorio de 02/12 (GTA 6): nome estragado salvo no perfil, rotulo falado em voz alta, garçonete homem
from nucleo.limpeza import consertar_nome_estragado, tirar_dica as _td, tirar_rotulos   # noqa: E402
from nucleo.tela import _FREQ as _F   # noqa: E402
from nucleo.identidade import pistas_nome as _pn   # noqa: E402
_fal = {"Pessoas locais amarelo": 662, "Pessoa local": 1703, "Xésoas locais": 407, "Paramédicos": 5, "Paramé icos": 4,
        "Vicki": 144, "Vieki": 11, "Visagista": 11, "Manifestante": 3, "Burim": 3, "Kingfishers": 370, "Policial": 378,
        "Policiais": 482, "Turista verde-limão": 37, "Maleek Rivers": 24}
for _t, _esp in [("Xésoas locais", "Pessoas locais"), ("TrabalhadoreS", "Trabalhadores"), ("Preêidiária", "Presidiária"),
                 ("Desconhegidos", "Desconhecidos"), ("Paramé icos", "Paramédicos"), ("Pessoa l eal", "Pessoa local"),
                 ("Vieki", "Vicki"), ("Visagista", "Visagista"), ("Manifestante", "Manifestante"), ("Burim", "Burim"),
                 ("Kingfishers", "Kingfishers"), ("Policial", "Policial"), ("Turista verde-limão", "Turista verde-limão"),
                 ("Maleek Rivers", "Maleek Rivers"), ("Pesp a beal", "Pesp a beal"), ("Collection", "Collection")]:
    confere(f"nome estragado {_t!r}", consertar_nome_estragado(_t, _F, _fal), _esp)
_nms = ["Donnie", "Lucia", "Viciado", "Pessoa local", "Turistas", "Cal", "Gerente", "Policiais", "Gravação da prisão"]
for _t, _esp in [("D annie: Cacete!", "Cacete!"), ("lado: Eu só vou precisar pegar.", "Eu só vou precisar pegar."),
                 ("Lu ia: Ah!", "Ah!"), ("Foda-se! Pessoa local: Não tem por que fazer isso!", "Foda-se! Não tem por que fazer isso!"),
                 ("Olha pra dentro de si! cr-.k?is: Ei, só deixa a gente ir!", "Olha pra dentro de si! Ei, só deixa a gente ir!"),
                 ("oe ente: A gente não sabe.", "A gente não sabe."), ("c cia prisão: Chamada gratuita de.", "Chamada gratuita de."),
                 ("Notícia urgente: cê é irrelevante pra nós!", "Notícia urgente: cê é irrelevante pra nós!"),
                 ("Primeira pergunta: como veio parar aqui?", "Primeira pergunta: como veio parar aqui?"),
                 ("É só que, eu... você sabe:::", "É só que, eu... você sabe:::"),
                 ("Escuta: Vai embora!", "Escuta: Vai embora!"), ("Pega essa arrogância e enfia no:cu!", "Pega essa arrogância e enfia no:cu!")]:
    confere(f"rotulo na fala {_t!r}", tirar_rotulos(_t, _nms), _esp)
confere("dica sem o p do para", [_td("Segure ara interagir com o Andrew."), _td("Ela vai ara casa.")], ["", "Ela vai ara casa."])
confere("garçonete e mulher", [p[1] for p in _pn("Garçonete")], ["f"])

# ---- placas em ingles (27/12)
from nucleo.placas import Foco, agrupar, comum_em_portugues, em_frases, em_ingles, limpar_placa   # noqa: E402
_EN = set("husband drunk at your kid's kid basketball game again get relief with no parking road work ahead stop hotel for sale".split())
_en = lambda p: p.lower() in _EN
_ing = lambda t: em_ingles(t, _en, comum_em_portugues(dic))
confere("placa em ingles", [_ing("HUSBAND DRUNK AT YOUR KID'S BASKETBALL GAME AGAIN?"), _ing("NO PARKING"), _ing("ROAD WORK AHEAD"),
                            _ing("Vá até o carro"), _ing("HOTEL"), _ing("STOP"), _ing("Lucia: Mas ainda tá com isso."), _ing("xk rrt")],
        [True, True, True, False, False, True, False, False])
confere("placa sem sujeira", limpar_placa("u' GAME AGAIN?"), "GAME AGAIN?")
confere("placa em frases", em_frases("DRUNK AGAIN? GET RELIEF WITH ZOMBIX", _en), ["Drunk again?", "Get relief with Zombix"])
confere("placa com letra miuda mal lida", em_frases("HUSBAND DRUNK AGAIN? ca HEADACHE wiTHZombiX", _en), ["Husband drunk again?"])
confere("linhas da placa", [len(b) for b in agrupar([("A", 500, 109, 659, 127), ("B", 505, 129, 628, 146), ("longe", 900, 400, 990, 420)])], [2, 1])


def _olhada(pos, n=8, passo=0.6, foco=None, t0=0.0):
    foco = foco or Foco(3.0)      # com "placas_espera" ligado
    return [i for i in range(n) if foco.leitura([("NO PARKING", *pos(i), 0.03, (0, 0, 1, 1))], t0 + i * passo)], foco


confere("placa parada 3 s", _olhada(lambda i: (0.4, 0.3))[0], [5])
confere("placa passando", _olhada(lambda i: (0.15 + 0.1 * i, 0.3))[0], [])
_r, _f = _olhada(lambda i: (0.4, 0.3), n=3)
confere("olhou, saiu e voltou", _olhada(lambda i: (0.4, 0.3), foco=_f, t0=4.0)[0], [5])
from nucleo.placas import Placas                                       # noqa: E402
confere("placa na hora: segunda leitura igual", _olhada(lambda i: (0.4, 0.3), passo=0.2, foco=Foco())[0], [1])
_f2 = Foco()
_l2 = [[(t, 0.4, y, 0.03, (0, 0, 1, 1)) for t, y in (("Low Clearance", 0.4), ("ENTRANCE", 0.3))]] * 3
confere("duas placas juntas, de cima para baixo", [[v["textos"][-1] for v in _f2.leitura(q, i * 0.2)] for i, q in enumerate(_l2)], [[], ["ENTRANCE", "Low Clearance"], []])
_f3 = Foco()
confere("leitura mudando espera um pouco", [len(_f3.leitura([(t, 0.4, 0.3, 0.03, (0, 0, 1, 1))], i * 0.3)) for i, t in enumerate(("LOCAL DEL", "LOCAL DELIVERI", "EXCEPT LOCAL DELIVERIES", "EXCEPT LOCAL DELIVERIES"))], [0, 0, 0, 1])
confere("seta lida como letra e palavra partida", [limpar_placa(t) for t in ("9ENTRANCE9", "VENTRANCEV", "CENTRANCE&", "ENTRANCE", "Par king Lot doses at 10pm", "We ' re hiring!", "TIRES", "5.1G")],
        ["ENTRANCE", "ENTRANCE", "ENTRANCE", "ENTRANCE", "Parking Lot closes at 10pm", "We're hiring!", "TIRES", "5.1G"])
from nucleo.placas import Linguas                                      # noqa: E402
_lg = Linguas()
confere("lingua da placa", [_lg.qual(t) for t in ("CERRADO LOS DOMINGOS", "SORTIE", "VIETATO L'ACCESSO", "NO SWIMMING", "Vá até o carro", "COMIDA", "para jogar", "Missão concluída", "Lucia: Mas ainda tá com isso.")],
        ["es", "fr", "it", "en", "pt", "pt", "pt", "pt", "pt"])
confere("placas de todo dia", [Placas({}, dic).traduzir(t) for t in ("low C)earonce", "NO SWIMMING", "I WARNING WE OPERATE CAMERAS IN THIS AREA.", "PARKING ANY TIME", "ABIERTO")],
        ["Altura limitada.", "Proibido nadar.", "Atenção: área monitorada por câmeras.", "Proibido estacionar a qualquer hora.", "Aberto."])
confere("nome do jogo e placa pronta", [Placas({}, dic).traduzir(t) for t in ("VICE BEACH", "ONE WAY")], ["", "Mão única."])

# ---- tela da Sala lida como legenda, rotulo falado junto e aviso que virava personagem (27/12)
from nucleo.limpeza import aviso_do_jogo, rotulo_sem_dois_pontos, texto_da_sala    # noqa: E402
for _t in ("mandando 59 quadros s, 4,4 Mbps", "mandando 59 quadros/s, 4,4 Mbps", "Lan ho use Pessoas Jogos do PC", "Ver teclas",
           "Ajustando a conexão com o PS5: a imagem volta em instantes 25", "Ele não s 5 min de teste sem cadastro",
           "Lucia: Eu Jogar grátis blemas.", "Teclado e mouse au controle. F8 sai da jogo.", "Fulano Silva jogando",
           "jogar grátis cadasuo controve:FB sã do jogo."):
    confere(f"tela da Sala {_t!r}", texto_da_sala(_t), True)
for _t in ("Dá pra jogar grátis lá, mano.", "A gente tava jogando.", "Lucia: O Jason tá jogando", "Uns quadros sumiram da casa.",
           "Vou te ver, teclas ou não.", "Mandando ver, hein?"):
    confere(f"fala parecida com a Sala {_t!r}", texto_da_sala(_t), False)


class _Img:
    size = (1000, 300)


_leg, _mb = ("Lucia: Só água.", 400, 200, 600, 225), ("mandando 60 quadros/s, 4,2 Mbps", 350, 228, 650, 253)
confere("legenda com a Sala embaixo", [l[0] for l in achar_legenda(_Img, linhas=[_leg, _mb], dic=dic) or []], ["Lucia: Só água."])
confere("so a Sala na tela", achar_legenda(_Img, linhas=[_mb], dic=dic), None)

for _t, _esp in [("Pessoa Vai lá fazer o teste.", ("Pessoa", "Vai lá fazer o teste.")),
                 ("Pessoas Quê? Que foi?", ("Pessoas", "Quê? Que foi?")),
                 ("Pés soa Você surtou, porra?", ("Pessoa", "Você surtou, porra?")),
                 ("Pessoa local Chega!", ("Pessoa local", "Chega!")), ("Pessoa local i Chega!", ("Pessoa local", "Chega!")),
                 ("Pessoas locais:AVai embora", ("Pessoas locais", "AVai embora")),
                 ("Pessoa local?-Tá, foda-se", ("Pessoa local", "Tá, foda-se")),
                 ("Desconhecido Epa, epa, olha por onde anda...", ("Pessoa desconhecida", "Epa, epa, olha por onde anda...")),
                 ("Policial Liberem a área, pessoal. Agora!", ("Policial", "Liberem a área, pessoal. Agora!")),
                 ("Policiais Mãos! Agora!", ("Policiais", "Mãos! Agora!"))] + [
                 (_x, ("", _x)) for _x in ("Policial ferido!", "Policial no chão!", "Policiais corruptos, é?", "Pessoas de grana.",
                                           "Motoristas de Leonida...", "Segurança! Invasão!", "Policial Daniels, cuidado!",
                                           "Pessoa boa, essa aí.", "Pessoas locais não gostam disso.")]:
    confere(f"rotulo sem dois-pontos {_t!r}", rotulo_sem_dois_pontos(_t, dic.conhece, ("Jason", "Policial Daniels")), _esp)

_av = "CONTA DE MOTORISTA SUSPENSA - Devido a avaliações negativas, você não pode receber passageiros"
for _t, _n, _esp in [(_av, "", True), (_av, "CONT TORIS", True), ("CONTA SUSPENSA Devido a avaliações negativas", "", True),
                     ("SPENSX: Devido a avaliações nega você não pode", "DE MOTORIS", True), (_av, "Jason", False),
                     ("NÃO ACREDITO Jason", "", False), ("Ei, para com isso!", "", False), ("Tá bom. Vamos.", "ARTHUR MORGAN", False)]:
    confere(f"aviso do jogo {_t[:30]!r} de {_n!r}", aviso_do_jogo(_t, _n), _esp)

print(f"{'TUDO CERTO' if not falhas else 'FALHAS'}: {len(falhas)} problema(s)")
for f in falhas:
    print("  ✗", f)
sys.exit(1 if falhas else 0)
