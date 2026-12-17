"""Simulador de eventos discretos para escalonamento de tarefas de tempo real.

Modelo (o dos slides da disciplina):
  - cada tarefa τ:(C, T) tem tempo de execução no pior caso C e período T;
  - a tarefa libera um job em t = 0, T, 2T, ... (tarefas síncronas);
  - o deadline é implícito: o job liberado em kT deve terminar até (k+1)T;
  - o escalonamento é preemptivo e a troca de contexto não tem custo.

Com N processadores, o escalonamento é global: uma fila só de prontos e,
a cada evento, os N jobs mais prioritários ocupam os N processadores.
Um job preemptado pode voltar em outro processador (migração sem custo).

O tempo não anda de 1 em 1: ele salta direto para o próximo evento
(a próxima liberação ou o fim mais próximo de um job em execução).
"""

import html
import json
from collections import Counter
import math
import os
import sys


# ---------------------------------------------------------------------------
# Algoritmos: cada um é só uma função que dá a prioridade de um job.
# Quanto MENOR o valor devolvido, MAIS prioritário é o job.
# ---------------------------------------------------------------------------

def prioridade_edf(job):
    """EDF (Earliest Deadline First): ganha quem tem o deadline mais próximo."""
    return job["deadline"]


def prioridade_rm(job):
    """RM (Rate Monotonic): ganha a tarefa de menor período (prioridade fixa)."""
    return job["periodo"]


ALGORITMOS = {
    "edf": prioridade_edf,
    "rm": prioridade_rm,
}


# ---------------------------------------------------------------------------
# Teste de utilização (só vale para 1 processador): se U ≤ limite, o
# algoritmo garante todos os deadlines. Cada algoritmo tem o seu limite.
# ---------------------------------------------------------------------------

def limite_edf(n):
    """EDF: escalonável se e somente se U ≤ 1."""
    return 1


def limite_rm(n):
    """RM: limite de Liu-Layland, n(2^(1/n) - 1). Acima dele, o teste não decide."""
    return n * (2 ** (1 / n) - 1)


LIMITES = {
    "edf": limite_edf,
    "rm": limite_rm,
}


def veredito(u, limite):
    """Compara a utilização com o limite do algoritmo."""
    if u > 1 + 1e-9:
        return "não escalonável"  # pede mais que 100% do processador
    if limite is None:
        return "sem teste"  # algoritmo sem teste de utilização cadastrado
    if u <= limite + 1e-9:
        return "escalonável"
    return "inconclusivo"  # entre o limite e 1: só a simulação responde


# ---------------------------------------------------------------------------
# Validação: um cenário inválido vira uma mensagem clara, não um traceback.
# ---------------------------------------------------------------------------

class CenarioInvalido(Exception):
    """Erro na entrada (arquivo, cenário ou algoritmo), com mensagem em português."""


HORIZONTE_MAXIMO = 10_000  # o Gantt tem 1 caractere por unidade de tempo


def inteiro_positivo(valor):
    """True para 1, 2, 3, ... (bool conta como int em Python, então é barrado)."""
    return isinstance(valor, int) and not isinstance(valor, bool) and valor > 0


def validar(cenario, algoritmo):
    """Confere o cenário e o algoritmo antes de simular."""
    if algoritmo not in ALGORITMOS:
        disponiveis = ", ".join(ALGORITMOS)
        raise CenarioInvalido(
            f"algoritmo desconhecido: '{algoritmo}' (disponíveis: {disponiveis})"
        )
    if not isinstance(cenario, dict):
        raise CenarioInvalido("o cenário deve ser um objeto JSON: { \"tasks\": [...] }")
    if "tasks" not in cenario:
        raise CenarioInvalido("falta o campo 'tasks' (a lista de tarefas)")
    for campo in ("processors", "horizon"):
        if campo in cenario and not inteiro_positivo(cenario[campo]):
            raise CenarioInvalido(f"'{campo}' deve ser um inteiro positivo")

    tarefas = cenario["tasks"]
    if not isinstance(tarefas, list) or not tarefas:
        raise CenarioInvalido("'tasks' deve ser uma lista com pelo menos uma tarefa")
    nomes_usados = set()
    for i, tarefa in enumerate(tarefas, start=1):
        validar_tarefa(i, tarefa, nomes_usados)

    horizonte = cenario.get("horizon", hiperperiodo(tarefas))
    if horizonte > HORIZONTE_MAXIMO:
        raise CenarioInvalido(
            f"horizonte de {horizonte} unidades é grande demais (máximo {HORIZONTE_MAXIMO});"
            " defina um 'horizon' menor no cenário"
        )


def validar_tarefa(i, tarefa, nomes_usados):
    """Confere a i-ésima tarefa (contando de 1, como o usuário conta)."""
    if not isinstance(tarefa, dict):
        raise CenarioInvalido(f"tarefa {i}: deve ser um objeto com name, C e T")
    if "name" not in tarefa:
        raise CenarioInvalido(f"tarefa {i}: falta o campo 'name'")
    nome = tarefa["name"]
    if not isinstance(nome, str) or not nome:
        raise CenarioInvalido(f"tarefa {i}: 'name' deve ser um texto não vazio")

    # Daqui em diante, as mensagens já podem citar o nome da tarefa.
    rotulo = f"tarefa {i} ({nome})"
    if nome in nomes_usados:
        raise CenarioInvalido(f"{rotulo}: o nome '{nome}' já foi usado por outra tarefa")
    nomes_usados.add(nome)
    for campo in ("C", "T"):
        if campo not in tarefa:
            raise CenarioInvalido(f"{rotulo}: falta o campo '{campo}'")
        if not inteiro_positivo(tarefa[campo]):
            raise CenarioInvalido(f"{rotulo}: '{campo}' deve ser um inteiro positivo")
    if tarefa["C"] > tarefa["T"]:
        raise CenarioInvalido(
            f"{rotulo}: C = {tarefa['C']} é maior que T = {tarefa['T']}"
            " (o job não cabe no próprio período)"
        )


# ---------------------------------------------------------------------------
# Simulação
# ---------------------------------------------------------------------------

def utilizacao(tarefas):
    """U = soma de C/T: a fração do processador que as tarefas pedem."""
    return sum(tarefa["C"] / tarefa["T"] for tarefa in tarefas)


def hiperperiodo(tarefas):
    """MMC dos períodos: depois dele, o escalonamento se repete."""
    return math.lcm(*(tarefa["T"] for tarefa in tarefas))


def registrar_evento(eventos, t, tipo, job):
    """Anota um evento no log: (instante, tipo, tarefa, número do job)."""
    eventos.append((t, tipo, job["tarefa"], job["numero"]))


def liberar_jobs(t, tarefas, proxima_liberacao, prontos, eventos):
    """Cria um job novo para cada tarefa que libera no instante t."""
    for tarefa in tarefas:
        if proxima_liberacao[tarefa["name"]] == t:
            job = {
                "tarefa": tarefa["name"],
                "numero": t // tarefa["T"] + 1,  # J1, J2, ...
                "periodo": tarefa["T"],
                "liberacao": t,
                "deadline": t + tarefa["T"],  # deadline implícito: D = T
                "restante": tarefa["C"],  # quanto falta executar
                "perdeu": False,  # já perdeu o deadline?
            }
            prontos.append(job)
            registrar_evento(eventos, t, "liberação", job)
            proxima_liberacao[tarefa["name"]] = t + tarefa["T"]


def verificar_deadlines(t, prontos, perdas, eventos):
    """Registra a perda de todo job que chegou ao deadline sem terminar.

    O job atrasado NÃO é descartado: continua na fila até terminar.
    """
    for job in prontos:
        if job["deadline"] <= t and not job["perdeu"]:
            job["perdeu"] = True
            perdas.append((job["tarefa"], job["numero"], job["deadline"]))
            registrar_evento(eventos, t, "perda de deadline", job)


def ordenar_prontos(prontos, prioridade):
    """A fila de prontos na ordem de escolha: maior prioridade (menor valor) primeiro.

    Empate de prioridade: ganha quem foi liberado antes e, depois, o menor nome.
    """
    return sorted(prontos, key=lambda job: (prioridade(job), job["liberacao"], job["tarefa"]))


def escolher_jobs(prontos, prioridade, n):
    """Os n jobs prontos de maior prioridade: um por processador."""
    return ordenar_prontos(prontos, prioridade)[:n]


def retratar(t, prontos, rodando, prioridade):
    """O estado do escalonador em t, logo depois da alocação (para visualizar)."""
    return {
        "instante": t,
        "eventos": [],  # preenchidos no fim de simular()
        "prontos": [
            {
                "tarefa": job["tarefa"],
                "numero": job["numero"],
                "prioridade": prioridade(job),
                "deadline": job["deadline"],
                "restante": job["restante"],
            }
            for job in ordenar_prontos(prontos, prioridade)
        ],
        "processadores": [
            None if job is None else (job["tarefa"], job["numero"]) for job in rodando
        ],
    }


def alocar(t, rodando, escolhidos, eventos):
    """Põe os jobs escolhidos nos processadores e registra as trocas.

    `rodando[i]` é o job no processador i (None = ocioso).
      - quem continua escolhido fica no mesmo processador;
      - quem não foi escolhido sai (preempção);
      - quem entra ocupa o primeiro processador livre (início).
    Um job preemptado pode voltar depois em outro processador (migração).
    """
    novo = [job if job in escolhidos else None for job in rodando]
    for job in rodando:
        if job is not None and job not in escolhidos:
            registrar_evento(eventos, t, "preempção", job)
    for job in escolhidos:
        if job not in novo:
            novo[novo.index(None)] = job
            registrar_evento(eventos, t, "início", job)
    return novo


def proximo_instante(t, rodando, proxima_liberacao, horizonte):
    """O próximo evento: a próxima liberação ou o fim mais próximo de um job.

    É aqui que o tempo SALTA: não passamos pelos instantes do meio.
    """
    proximo = min(min(proxima_liberacao.values()), horizonte)
    for job in rodando:
        if job is not None:
            proximo = min(proximo, t + job["restante"])
    return proximo


def registrar_execucao(linha, inicio, fim, job):
    """Anota na linha do tempo que `job` rodou de `inicio` a `fim`.

    Se a mesma tarefa vinha rodando até `inicio`, só estica o último trecho.
    """
    if linha and linha[-1][1] == inicio and linha[-1][2] == job["tarefa"]:
        linha[-1] = (linha[-1][0], fim, job["tarefa"])
    else:
        linha.append((inicio, fim, job["tarefa"]))


def executar(t, proximo, rodando, linhas):
    """Cada processador ocupado executa o seu job de t até `proximo`."""
    for cpu, job in enumerate(rodando):
        if job is not None:
            job["restante"] -= proximo - t
            registrar_execucao(linhas[cpu], t, proximo, job)


def concluir_jobs(t, rodando, prontos, eventos):
    """Tira dos processadores os jobs que terminaram; devolve quantos foram."""
    terminados = 0
    for cpu, job in enumerate(rodando):
        if job is not None and job["restante"] == 0:
            registrar_evento(eventos, t, "fim", job)
            prontos.remove(job)
            rodando[cpu] = None
            terminados += 1
    return terminados


def simular(cenario, algoritmo):
    """Simula o cenário com o algoritmo dado e devolve o resultado como dados.

    Devolve um dicionário com:
      - "eventos": lista de (instante, tipo, tarefa, número do job);
      - "instantes": os instantes em que o laço parou (só onde há evento);
      - "horizonte": até onde a simulação foi (padrão: o hiperperíodo);
      - "linha_do_tempo": por processador, a lista de (início, fim, tarefa);
      - "passos": um retrato do escalonador para cada instante em "instantes":
        os eventos daquele instante, a fila de prontos (na ordem de escolha, com
        a prioridade e o restante de cada job) e o job em cada processador. Na
        parada do horizonte, só os eventos (lá ninguém é escolhido nem alocado);
      - "resumo": utilização (total e por processador), limite e veredito do
        teste de utilização (só com 1 processador), jobs concluídos e perdas.
    """
    validar(cenario, algoritmo)
    prioridade = ALGORITMOS[algoritmo]
    tarefas = cenario["tasks"]
    horizonte = cenario.get("horizon", hiperperiodo(tarefas))
    processadores = cenario.get("processors", 1)

    t = 0
    proxima_liberacao = {tarefa["name"]: 0 for tarefa in tarefas}
    prontos = []  # jobs liberados que ainda não terminaram
    rodando = [None] * processadores  # job em cada processador (None = ocioso)
    eventos = []
    linhas = [[] for _ in range(processadores)]  # linha do tempo de cada um
    concluidos = 0
    perdas = []  # (tarefa, número do job, deadline)
    instantes = [0]  # onde o laço parou: prova de que o tempo salta
    passos = []  # o retrato de cada parada, para a visualização

    while t < horizonte:
        # 0. Quem chegou ao deadline sem terminar perdeu o deadline.
        verificar_deadlines(t, prontos, perdas, eventos)

        # 1. Novos jobs chegam no instante t.
        liberar_jobs(t, tarefas, proxima_liberacao, prontos, eventos)

        # 2. O escalonador põe nos N processadores os N jobs mais prioritários.
        escolhidos = escolher_jobs(prontos, prioridade, processadores)
        rodando = alocar(t, rodando, escolhidos, eventos)
        passos.append(retratar(t, prontos, rodando, prioridade))

        # 3. O tempo salta até o próximo evento, descontando o que cada job executou.
        proximo = proximo_instante(t, rodando, proxima_liberacao, horizonte)
        executar(t, proximo, rodando, linhas)
        t = proximo
        instantes.append(t)

        # 4. Quem terminou sai da fila de prontos e libera o seu processador.
        concluidos += concluir_jobs(t, rodando, prontos, eventos)

    # No fim do horizonte, confere quem ficou pendente no último instante.
    verificar_deadlines(t, prontos, perdas, eventos)
    passos.append(retratar(t, [], [], prioridade))  # no horizonte, ninguém é escolhido

    # Cada evento vai para o passo do seu instante (os "fim" de t foram
    # registrados no fim da volta anterior do laço).
    passo_do_instante = {passo["instante"]: passo for passo in passos}
    for evento in eventos:
        passo_do_instante[evento[0]]["eventos"].append(evento)

    # O teste de utilização só vale para 1 processador: com mais, não há veredito.
    u = utilizacao(tarefas)
    limite = LIMITES[algoritmo](len(tarefas)) if algoritmo in LIMITES else None
    if processadores > 1:
        limite = None

    return {
        "eventos": eventos,
        "instantes": instantes,
        "horizonte": horizonte,
        "linha_do_tempo": linhas,
        "passos": passos,
        "resumo": {
            "utilizacao": u,
            "utilizacao_por_processador": u / processadores,
            "limite": limite,
            "veredito": veredito(u, limite) if processadores == 1 else None,
            "processadores": processadores,
            "concluidos": concluidos,
            "perdas": perdas,
        },
    }


# ---------------------------------------------------------------------------
# Entrada e saída: uma camada fina em volta de simular().
# ---------------------------------------------------------------------------

def ler_cenario(caminho):
    """Lê o cenário (processadores, horizonte e tarefas) de um arquivo JSON."""
    try:
        # utf-8-sig: aceita também o arquivo salvo com BOM (comum no Windows).
        with open(caminho, encoding="utf-8-sig") as arquivo:
            return json.load(arquivo)
    except FileNotFoundError:
        raise CenarioInvalido(f"arquivo '{caminho}' não encontrado") from None
    except json.JSONDecodeError as erro:
        raise CenarioInvalido(
            f"'{caminho}' não é um JSON válido (linha {erro.lineno}, coluna {erro.colno})"
        ) from None
    except (OSError, UnicodeDecodeError, RecursionError):
        raise CenarioInvalido(f"não foi possível ler o arquivo '{caminho}'") from None


def imprimir_log(eventos, perdas):
    """Uma linha por evento, por exemplo: t=7 liberação τ2/J2.

    O fim de um job que perdeu o deadline mostra também o atraso.
    """
    deadline_perdido = {(tarefa, numero): d for tarefa, numero, d in perdas}
    for t, tipo, tarefa, numero in eventos:
        linha = f"t={t} {tipo} {tarefa}/J{numero}"
        if tipo == "fim" and (tarefa, numero) in deadline_perdido:
            linha += f" (atraso de {t - deadline_perdido[(tarefa, numero)]})"
        print(linha)


def letras_das_tarefas(tarefas):
    """Dá uma letra a cada tarefa, na ordem do cenário: A, B, C, ..."""
    return {tarefa["name"]: chr(ord("A") + i) for i, tarefa in enumerate(tarefas)}


def regua(horizonte):
    """Duas linhas: um traço a cada 5 unidades e o instante embaixo dele."""
    tracos = [" "] * (horizonte + 1)
    numeros = [" "] * (horizonte + 3)
    for t in range(0, horizonte + 1, 5):
        tracos[t] = "|"
        for i, digito in enumerate(str(t)):
            numeros[t + i] = digito
    return "".join(tracos).rstrip(), "".join(numeros).rstrip()


def linha_de_perdas(perdas, horizonte):
    """Um "!" no instante de cada deadline perdido (ou quantos, se mais de um)."""
    quantas = Counter(deadline for _, _, deadline in perdas)  # perdas por instante
    marcas = [" "] * (horizonte + 1)
    for deadline, n in quantas.items():
        marcas[deadline] = "!" if n == 1 else str(min(n, 9))
    return "".join(marcas).rstrip()


def imprimir_gantt(linha_do_tempo, horizonte, letras, perdas):
    """Uma linha por processador; cada caractere é 1 unidade de tempo."""
    largura = len(f"CPU {len(linha_do_tempo)} | ")  # recuo da régua e das perdas

    print("Gantt (cada caractere = 1 unidade de tempo):")
    for cpu, linha in enumerate(linha_do_tempo, start=1):
        celulas = ["."] * horizonte  # "." = processador ocioso
        for inicio, fim, tarefa in linha:
            for unidade in range(inicio, fim):
                celulas[unidade] = letras[tarefa]
        print(f"CPU {cpu} | ".rjust(largura) + "".join(celulas))

    tracos, numeros = regua(horizonte)
    print(" " * largura + tracos)
    print(" " * largura + numeros)
    if perdas:
        print("perdas".ljust(largura) + linha_de_perdas(perdas, horizonte))

    legenda = ", ".join(f"{letra} = {nome}" for nome, letra in letras.items())
    print(f"Legenda: {legenda}, . = ocioso")


def formatar(x):
    """Número com 2 casas e vírgula decimal: 0.9714 -> "0,97"."""
    return f"{x:.2f}".replace(".", ",")


def imprimir_veredito(resumo, algoritmo):
    """O teste de utilização de 1 processador: limite do algoritmo e veredito."""
    limite = resumo["limite"]
    explicacao = {
        "escalonável": f"U ≤ {formatar(limite or 0)}, todos os deadlines garantidos",
        "inconclusivo": "U passa do limite mas não de 1: o teste não garante, a simulação decide",
        "não escalonável": "U > 1: nenhum algoritmo dá conta em 1 processador",
        "sem teste": "este algoritmo não tem teste de utilização",
    }[resumo["veredito"]]
    if limite is not None:
        print(f"  teste de utilização do {algoritmo.upper()}: limite = {formatar(limite)}")
    print(f"  veredito: {resumo['veredito']} ({explicacao})")


def ocupacao(linha, horizonte):
    """Fração do horizonte em que um processador ficou ocupado."""
    return sum(fim - inicio for inicio, fim, _ in linha) / horizonte


def imprimir_resumo(resumo, algoritmo, linha_do_tempo, horizonte):
    """Utilização (e veredito, com 1 CPU), jobs concluídos e perdas de deadline."""
    print("Resumo:")
    print(f"  utilização U = ΣC/T = {formatar(resumo['utilizacao'])}")
    if resumo["processadores"] == 1:
        imprimir_veredito(resumo, algoritmo)
    else:
        media = formatar(resumo["utilizacao_por_processador"])
        print(f"  utilização por processador: U/{resumo['processadores']} = {media}")
        for cpu, linha in enumerate(linha_do_tempo, start=1):
            print(f"    CPU {cpu} ficou ocupada {formatar(ocupacao(linha, horizonte))} do tempo")
        print("  sem veredito: os testes de utilização só valem para 1 processador")
    print(f"  jobs concluídos: {resumo['concluidos']}")
    print(f"  perdas de deadline: {len(resumo['perdas'])}")
    for tarefa, numero, deadline in resumo["perdas"]:
        print(f"    {tarefa}/J{numero} não terminou até o deadline t={deadline}")


# ---------------------------------------------------------------------------
# Visualização em HTML: um arquivo só, sem servidor e sem dependência, com
# todos os algoritmos lado a lado e um cursor que anda de evento em evento.
# A simulação é toda feita em Python: o JavaScript só desenha e navega pelos
# dados que simular() devolveu.
# ---------------------------------------------------------------------------

def gerar_html(cenario, nome, resultados):
    """O texto do HTML: o cenário e o resultado de simular() de cada algoritmo."""
    dados = {"arquivo": nome, "cenario": cenario, "resultados": resultados}
    # Dentro de <script>, um "</script>" no nome de uma tarefa fecharia o bloco
    # antes da hora: <, > e & viram escapes do JSON, que o navegador desfaz.
    texto = json.dumps(dados, ensure_ascii=False)
    for caractere, escape in (("&", "\\u0026"), ("<", "\\u003c"), (">", "\\u003e")):
        texto = texto.replace(caractere, escape)
    antes, depois = MODELO_HTML.split("__DADOS__")
    return antes.replace("__TITULO__", html.escape(nome)) + texto + depois


MODELO_HTML = """<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITULO__ · simulação</title>
<style>
  :root {
    --fundo: #f7f7f5; --cartao: #ffffff; --texto: #1d1d1f; --suave: #5f6368;
    --borda: #d9d9d6; --destaque: #1a56db; --perda: #c81e1e; --ocioso: #ececea;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 16px; background: var(--fundo); color: var(--texto);
    font: 18px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  }
  h1 { font-size: 26px; margin: 0 0 4px; }
  h2 { font-size: 22px; margin: 0; }
  h3 { font-size: 17px; margin: 14px 0 6px; color: var(--suave); }
  .tarefas { display: flex; flex-wrap: wrap; gap: 6px 16px; color: var(--suave); }
  .cor { display: inline-block; width: 14px; height: 14px; border-radius: 3px;
         vertical-align: -2px; margin-right: 4px; }
  .controles {
    position: sticky; top: 0; z-index: 1; display: flex; flex-wrap: wrap;
    align-items: center; gap: 12px; margin: 12px -16px; padding: 10px 16px;
    background: var(--fundo); border-bottom: 1px solid var(--borda);
  }
  button {
    font: inherit; padding: 6px 14px; border-radius: 8px; cursor: pointer;
    border: 1px solid var(--borda); background: var(--cartao); color: var(--texto);
  }
  button:disabled { opacity: .4; cursor: default; }
  .instante { font-size: 28px; font-weight: 700; min-width: 4.5em; text-align: center;
              font-variant-numeric: tabular-nums; }
  .algoritmos { display: grid; gap: 16px;
                grid-template-columns: repeat(auto-fit, minmax(min(100%, 460px), 1fr)); }
  .algoritmo { background: var(--cartao); border: 1px solid var(--borda);
               border-radius: 12px; padding: 16px; min-width: 0; }
  .regra { color: var(--suave); margin: 2px 0 8px; }
  .gantt { overflow-x: auto; border: 1px solid var(--borda); border-radius: 8px; }
  .gantt svg { display: block; cursor: pointer; }
  .gantt text { font: 15px system-ui, sans-serif; fill: var(--texto); }
  ul { margin: 0; padding-left: 20px; }
  .vazio { color: var(--suave); font-style: italic; }
  .ev-perda { color: var(--perda); font-weight: 700; }
  .ev-preempção { color: var(--destaque); font-weight: 700; }
  table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
  th, td { text-align: left; padding: 3px 8px; border-bottom: 1px solid var(--borda); }
  th { font-weight: 600; color: var(--suave); font-size: 15px; }
  tr.rodando td { font-weight: 700; }
  .atrasado { color: var(--perda); }
  .sem-evento { padding: 8px 12px; border-radius: 8px; background: var(--ocioso); }
  .resumo li { margin: 2px 0; }
  .dica { color: var(--suave); font-size: 15px; }
</style>
</head>
<body>
<h1 id="titulo"></h1>
<div class="tarefas" id="tarefas"></div>
<div class="controles">
  <button id="anterior" title="seta para a esquerda">◀ evento anterior</button>
  <div class="instante" id="instante"></div>
  <button id="proximo" title="seta para a direita">próximo evento ▶</button>
  <span class="dica" id="parada"></span>
  <span class="dica">setas ← →, Home e End; clique no Gantt para ir a um instante</span>
</div>
<div class="algoritmos" id="algoritmos"></div>
<script type="application/json" id="dados">__DADOS__</script>
<script>
"use strict";
const DADOS = JSON.parse(document.getElementById("dados").textContent);
const NAMESPACE_SVG = "http://www.w3.org/2000/svg";
const CORES = ["#2f6fdf", "#e8833a", "#2e9e5b", "#9b51e0", "#d64545", "#1aa3a3", "#b8860b", "#d14fa3"];
const REGRAS = {
  edf: "EDF: prioridade = deadline absoluto (menor ganha)",
  rm: "RM: prioridade = período da tarefa (menor ganha)",
};

const tarefas = DADOS.cenario.tasks;
const corDe = {};
tarefas.forEach((tarefa, i) => { corDe[tarefa.name] = CORES[i % CORES.length]; });
const algoritmos = Object.keys(DADOS.resultados);
const horizonte = DADOS.resultados[algoritmos[0]].horizonte;

// O cursor anda pela união dos instantes em que algum algoritmo parou.
const paradas = [...new Set(algoritmos.flatMap((algoritmo) => DADOS.resultados[algoritmo].instantes))]
  .sort((x, y) => x - y);
let atual = 0;  // índice em `paradas`

function elemento(tag, texto, classe) {
  const no = document.createElement(tag);
  if (texto !== undefined) no.textContent = texto;
  if (classe) no.className = classe;
  return no;
}

function elementoSvg(tag, atributos) {
  const no = document.createElementNS(NAMESPACE_SVG, tag);
  for (const [nome, valor] of Object.entries(atributos)) no.setAttribute(nome, valor);
  return no;
}

function nomeDoJob(tarefa, numero) { return tarefa + "/J" + numero; }

function formatar(x) { return x.toFixed(2).replace(".", ","); }

// ---- Cabeçalho ----
document.getElementById("titulo").textContent = "Simulação: " + DADOS.arquivo;
const caixaTarefas = document.getElementById("tarefas");
for (const tarefa of tarefas) {
  const item = elemento("span");
  const cor = elemento("span", undefined, "cor");
  cor.style.background = corDe[tarefa.name];
  item.append(cor, tarefa.name + ":(" + tarefa.C + "," + tarefa.T + ")");
  caixaTarefas.append(item);
}
const processadores = DADOS.resultados[algoritmos[0]].resumo.processadores;
caixaTarefas.append(elemento("span", processadores + (processadores === 1 ? " processador" : " processadores")
  + " · horizonte t=" + horizonte));

// ---- Um cartão por algoritmo ----
// MARGEM_DIR deixa caber o rótulo de uma perda de deadline no fim do horizonte.
const ALTURA_LINHA = 36, ALTURA_TAREFA = 20, MARGEM_ESQ = 56, MARGEM_DIR = 40, TOPO = 6;
let larguraUnidade = 20;  // definida quando o cartão já tem largura na tela

const cartoes = algoritmos.map((algoritmo) => {
  const resultado = DADOS.resultados[algoritmo];
  const cartao = elemento("section", undefined, "algoritmo");
  cartao.append(elemento("h2", algoritmo.toUpperCase()));
  cartao.append(elemento("p", REGRAS[algoritmo] || "prioridade: menor valor ganha", "regra"));
  const caixaGantt = elemento("div", undefined, "gantt");
  cartao.append(caixaGantt);
  cartao.append(elemento("p", "▲ liberação · ▽ deadline · "
    + "● parada do laço · ! perda de deadline", "dica"));
  const estado = elemento("div");
  cartao.append(estado);
  cartao.append(elemento("h3", "Resumo"));
  cartao.append(resumo(resultado.resumo, algoritmo));
  document.getElementById("algoritmos").append(cartao);
  return { resultado, estado, caixaGantt, cursor: null };
});

// O Gantt cabe na largura do cartão; com horizonte grande, rola na horizontal.
function desenharTudo() {
  const largura = cartoes[0].caixaGantt.clientWidth - MARGEM_ESQ - MARGEM_DIR;
  larguraUnidade = Math.max(6, Math.min(40, largura / horizonte));
  for (const cartao of cartoes) {
    cartao.caixaGantt.replaceChildren();
    cartao.cursor = desenharGantt(cartao.resultado, cartao.caixaGantt).cursor;
  }
}

function posicaoX(t) { return MARGEM_ESQ + t * larguraUnidade; }

function desenharGantt(resultado, caixa) {
  const cpus = resultado.linha_do_tempo.length;
  const inicioCpus = TOPO + tarefas.length * ALTURA_TAREFA + 4;
  const baseEixo = inicioCpus + cpus * ALTURA_LINHA;
  const raiz = elementoSvg("svg", { width: posicaoX(horizonte) + MARGEM_DIR, height: baseEixo + 44, role: "img",
    "aria-label": "Gantt: liberações por tarefa e uma linha por processador" });

  // Uma faixa por tarefa: liberações (▲) em 0, T, 2T, ... e deadlines (▽) em T, 2T, ...
  tarefas.forEach((tarefa, i) => {
    const y = TOPO + i * ALTURA_TAREFA;
    const rotulo = elementoSvg("text", { x: 4, y: y + 15 });
    rotulo.style.fontSize = "13px";
    rotulo.textContent = tarefa.name;
    raiz.append(rotulo);
    for (let t = 0; t <= horizonte; t += tarefa.T) {
      if (t < horizonte) {
        raiz.append(elementoSvg("path", { d: "M" + posicaoX(t) + " " + (y + 8) + " l5 9 h-10 z",
          fill: corDe[tarefa.name] }));
      }
      if (t > 0) {
        raiz.append(elementoSvg("path", { d: "M" + posicaoX(t) + " " + (y + 7) + " l-5 -7 h10 z",
          fill: "none", stroke: corDe[tarefa.name], "stroke-width": 1.5 }));
      }
    }
  });

  resultado.linha_do_tempo.forEach((linha, cpu) => {
    const y = inicioCpus + cpu * ALTURA_LINHA;
    const rotulo = elementoSvg("text", { x: 4, y: y + ALTURA_LINHA / 2 + 5 });
    rotulo.textContent = "CPU " + (cpu + 1);
    raiz.append(elementoSvg("rect", { x: posicaoX(0), y: y + 3, width: horizonte * larguraUnidade,
      height: ALTURA_LINHA - 6, fill: "var(--ocioso)" }), rotulo);
    for (const [inicio, fim, tarefa] of linha) {
      const bloco = elementoSvg("rect", { x: posicaoX(inicio), y: y + 3, width: (fim - inicio) * larguraUnidade,
        height: ALTURA_LINHA - 6, fill: corDe[tarefa], stroke: "#fff", "stroke-width": 1 });
      const dica = elementoSvg("title", {});
      dica.textContent = tarefa + " de t=" + inicio + " a t=" + fim;
      bloco.append(dica);
      raiz.append(bloco);
      if ((fim - inicio) * larguraUnidade >= 8 * tarefa.length + 6) {
        const nome = elementoSvg("text", { x: posicaoX(inicio) + 4, y: y + ALTURA_LINHA / 2 + 5, fill: "#fff" });
        nome.style.fill = "#fff";
        nome.textContent = tarefa;
        raiz.append(nome);
      }
    }
  });

  // Régua: um ponto em cada instante em que o laço parou (os outros foram pulados).
  raiz.append(elementoSvg("line", { x1: posicaoX(0), y1: baseEixo + 4, x2: posicaoX(horizonte), y2: baseEixo + 4,
    stroke: "var(--borda)" }));
  for (const t of resultado.instantes) {
    raiz.append(elementoSvg("circle", { cx: posicaoX(t), cy: baseEixo + 4, r: 3.5, fill: "var(--texto)" }));
  }
  const passoRotulo = Math.max(1, Math.ceil(36 / larguraUnidade));
  for (let t = 0; t <= horizonte; t += passoRotulo) {
    const rotulo = elementoSvg("text", { x: posicaoX(t), y: baseEixo + 22, "text-anchor": "middle" });
    rotulo.textContent = t;
    raiz.append(rotulo);
  }

  // Perdas de deadline: linha vermelha no instante e um "!".
  for (const [tarefa, numero, deadline] of resultado.resumo.perdas) {
    raiz.append(elementoSvg("line", { x1: posicaoX(deadline), y1: inicioCpus, x2: posicaoX(deadline), y2: baseEixo,
      stroke: "var(--perda)", "stroke-width": 2, "stroke-dasharray": "4 3" }));
    const marca = elementoSvg("text", { x: posicaoX(deadline), y: baseEixo + 40, "text-anchor": "middle" });
    marca.style.fill = "var(--perda)";
    marca.style.fontWeight = "700";
    marca.textContent = "! " + nomeDoJob(tarefa, numero);
    raiz.append(marca);
  }

  const cursor = elementoSvg("line", { y1: 0, y2: baseEixo + 8, stroke: "var(--destaque)", "stroke-width": 3 });
  raiz.append(cursor);

  // Clique no Gantt: vai para a última parada até o instante clicado.
  raiz.addEventListener("click", (evento) => {
    const caixaSvg = raiz.getBoundingClientRect();
    const t = (evento.clientX - caixaSvg.left - MARGEM_ESQ) / larguraUnidade;
    let indice = 0;
    paradas.forEach((parada, i) => { if (parada <= t + 0.5) indice = i; });
    irPara(indice);
  });

  caixa.append(raiz);
  return { cursor };
}

function resumo(dados, algoritmo) {
  const lista = elemento("ul", undefined, "resumo");
  lista.append(elemento("li", "utilização U = ΣC/T = " + formatar(dados.utilizacao)));
  if (dados.processadores === 1) {
    if (dados.limite !== null) {
      lista.append(elemento("li", "limite do " + algoritmo.toUpperCase() + " = " + formatar(dados.limite)
        + " → " + dados.veredito));
    }
  } else {
    lista.append(elemento("li", "U/" + dados.processadores + " = " + formatar(dados.utilizacao_por_processador)
      + " (sem veredito: os testes de utilização só valem para 1 processador)"));
  }
  lista.append(elemento("li", "jobs concluídos: " + dados.concluidos));
  const perdas = elemento("li", "perdas de deadline: " + dados.perdas.length);
  if (dados.perdas.length) perdas.className = "atrasado";
  lista.append(perdas);
  for (const [tarefa, numero, deadline] of dados.perdas) {
    lista.append(elemento("li", nomeDoJob(tarefa, numero) + " não terminou até o deadline t=" + deadline,
      "atrasado"));
  }
  return lista;
}

// ---- Estado de um algoritmo no instante t ----
function mostrarEstado(cartao, t) {
  const { resultado, estado } = cartao;
  estado.replaceChildren();
  const passo = resultado.passos.find((passo) => passo.instante === t);
  if (!passo) {
    const antes = Math.max(...resultado.instantes.filter((instante) => instante < t));
    const depois = Math.min(...resultado.instantes.filter((instante) => instante > t));
    estado.append(elemento("h3", "t=" + t));
    estado.append(elemento("p", "Sem evento neste instante: este algoritmo saltou de t=" + antes
      + " direto para t=" + depois + ".", "sem-evento"));
    return;
  }
  const deadlinePerdido = {};
  for (const [tarefa, numero, deadline] of resultado.resumo.perdas) {
    deadlinePerdido[nomeDoJob(tarefa, numero)] = deadline;
  }

  // O salto deste algoritmo até aqui (cada algoritmo para nos seus próprios instantes).
  const indice = resultado.instantes.indexOf(t);
  if (indice > 0) {
    const anterior = resultado.instantes[indice - 1];
    const pulados = t - anterior - 1;
    estado.append(elemento("p", "Parada anterior: t=" + anterior + (pulados === 0 ? " (nenhum instante pulado)"
      : " (pulou " + pulados + (pulados === 1 ? " instante sem evento)" : " instantes sem evento)")), "dica"));
  }
  estado.append(elemento("h3", "Eventos em t=" + t));
  if (passo.eventos.length === 0) {
    estado.append(elemento("p", "nenhum", "vazio"));
  } else {
    const lista = elemento("ul");
    for (const [instante, tipo, tarefa, numero] of passo.eventos) {
      const nome = nomeDoJob(tarefa, numero);
      let texto = tipo + " " + nome;
      if (tipo === "fim" && nome in deadlinePerdido) {
        texto += " (atraso de " + (instante - deadlinePerdido[nome]) + ")";
      }
      lista.append(elemento("li", texto, tipo === "perda de deadline" ? "ev-perda" : "ev-" + tipo));
    }
    estado.append(lista);
  }

  if (t === resultado.horizonte) {
    estado.append(elemento("p", "Fim do horizonte: o laço para aqui, sem escolher nem alocar.", "vazio"));
    return;
  }

  estado.append(elemento("h3", "Processadores"));
  const cpus = elemento("ul");
  passo.processadores.forEach((job, cpu) => {
    cpus.append(elemento("li", "CPU " + (cpu + 1) + ": " + (job ? nomeDoJob(job[0], job[1]) : "ociosa")));
  });
  estado.append(cpus);

  estado.append(elemento("h3", "Fila de prontos (na ordem de escolha)"));
  if (passo.prontos.length === 0) {
    estado.append(elemento("p", "vazia", "vazio"));
    return;
  }
  const rodando = new Set(passo.processadores.filter(Boolean).map(([tarefa, numero]) => nomeDoJob(tarefa, numero)));
  const tabela = elemento("table");
  const cabecalho = elemento("tr");
  for (const titulo of ["job", "prioridade", "deadline", "restante", ""]) cabecalho.append(elemento("th", titulo));
  tabela.append(cabecalho);
  for (const job of passo.prontos) {
    const nome = nomeDoJob(job.tarefa, job.numero);
    const linha = elemento("tr", undefined, rodando.has(nome) ? "rodando" : "");
    const celulaJob = elemento("td");
    const cor = elemento("span", undefined, "cor");
    cor.style.background = corDe[job.tarefa];
    celulaJob.append(cor, nome);
    const atrasado = nome in deadlinePerdido && deadlinePerdido[nome] <= t;
    linha.append(celulaJob, elemento("td", job.prioridade), elemento("td", job.deadline, atrasado ? "atrasado" : ""),
      elemento("td", job.restante), elemento("td", rodando.has(nome) ? "rodando" : (atrasado ? "atrasado" : "esperando"),
        atrasado ? "atrasado" : ""));
    tabela.append(linha);
  }
  estado.append(tabela);
}

// ---- Cursor ----
function irPara(indice) {
  atual = Math.max(0, Math.min(paradas.length - 1, indice));
  const t = paradas[atual];
  document.getElementById("instante").textContent = "t = " + t;
  document.getElementById("parada").textContent = "parada " + (atual + 1) + " de " + paradas.length;
  document.getElementById("anterior").disabled = atual === 0;
  document.getElementById("proximo").disabled = atual === paradas.length - 1;
  for (const cartao of cartoes) {
    cartao.cursor.setAttribute("x1", posicaoX(t));
    cartao.cursor.setAttribute("x2", posicaoX(t));
    // Com horizonte grande o Gantt rola: mantém o cursor à vista.
    const caixa = cartao.caixaGantt;
    if (posicaoX(t) < caixa.scrollLeft + MARGEM_ESQ || posicaoX(t) > caixa.scrollLeft + caixa.clientWidth - MARGEM_DIR) {
      caixa.scrollLeft = posicaoX(t) - caixa.clientWidth / 2;
    }
    mostrarEstado(cartao, t);
  }
}

document.getElementById("anterior").addEventListener("click", () => irPara(atual - 1));
document.getElementById("proximo").addEventListener("click", () => irPara(atual + 1));
document.addEventListener("keydown", (evento) => {
  const teclas = { ArrowLeft: atual - 1, ArrowRight: atual + 1, Home: 0, End: paradas.length - 1 };
  if (evento.key in teclas) {
    evento.preventDefault();
    irPara(teclas[evento.key]);
  }
});
let redimensionando;
window.addEventListener("resize", () => {
  clearTimeout(redimensionando);
  redimensionando = setTimeout(() => { desenharTudo(); irPara(atual); }, 150);
});
desenharTudo();
irPara(0);
</script>
</body>
</html>
"""


def gerar_visualizacao(caminho, saida):
    """Grava o HTML do cenário em `saida` (todos os algoritmos lado a lado)."""
    try:
        cenario = ler_cenario(caminho)
        resultados = {algoritmo: simular(cenario, algoritmo) for algoritmo in ALGORITMOS}
    except CenarioInvalido as erro:
        print(f"erro: {erro}", file=sys.stderr)
        sys.exit(1)
    conteudo = gerar_html(cenario, os.path.basename(caminho), resultados)
    try:
        with open(saida, "w", encoding="utf-8") as arquivo:
            arquivo.write(conteudo)
    except OSError:
        print(f"erro: não foi possível gravar o arquivo '{saida}'", file=sys.stderr)
        sys.exit(1)
    print(f"visualização gravada em {saida}")


def mostrar_no_terminal(caminho, algoritmo):
    """Log de eventos, Gantt em ASCII e resumo de um algoritmo."""
    try:
        cenario = ler_cenario(caminho)
        resultado = simular(cenario, algoritmo)
    except CenarioInvalido as erro:
        print(f"erro: {erro}", file=sys.stderr)
        sys.exit(1)
    perdas = resultado["resumo"]["perdas"]
    horizonte = resultado["horizonte"]

    print(f"Log de eventos ({algoritmo.upper()}):")
    imprimir_log(resultado["eventos"], perdas)
    print()
    imprimir_gantt(
        resultado["linha_do_tempo"], horizonte, letras_das_tarefas(cenario["tasks"]), perdas
    )
    print()
    imprimir_resumo(resultado["resumo"], algoritmo, resultado["linha_do_tempo"], horizonte)


USO = (
    "uso: python3 simulador.py <cenario.json> <" + "|".join(ALGORITMOS) + ">\n"
    "     python3 simulador.py <cenario.json> --html <saida.html>"
)


def main():
    argumentos = sys.argv[1:]
    if len(argumentos) == 3 and argumentos[1] == "--html":
        gerar_visualizacao(argumentos[0], argumentos[2])
    elif len(argumentos) == 2 and argumentos[1] != "--html":
        mostrar_no_terminal(*argumentos)
    else:
        print(USO)
        sys.exit(1)


if __name__ == "__main__":
    main()
