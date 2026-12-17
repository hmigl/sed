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

import json
from collections import Counter
import math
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


def escolher_jobs(prontos, prioridade, n):
    """Os n jobs prontos de maior prioridade (menor valor): um por processador.

    Empate de prioridade: ganha quem foi liberado antes e, depois, o menor nome.
    """
    ordenados = sorted(
        prontos, key=lambda job: (prioridade(job), job["liberacao"], job["tarefa"])
    )
    return ordenados[:n]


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

    while t < horizonte:
        # 0. Quem chegou ao deadline sem terminar perdeu o deadline.
        verificar_deadlines(t, prontos, perdas, eventos)

        # 1. Novos jobs chegam no instante t.
        liberar_jobs(t, tarefas, proxima_liberacao, prontos, eventos)

        # 2. O escalonador põe nos N processadores os N jobs mais prioritários.
        escolhidos = escolher_jobs(prontos, prioridade, processadores)
        rodando = alocar(t, rodando, escolhidos, eventos)

        # 3. O tempo salta até o próximo evento, descontando o que cada job executou.
        proximo = proximo_instante(t, rodando, proxima_liberacao, horizonte)
        executar(t, proximo, rodando, linhas)
        t = proximo
        instantes.append(t)

        # 4. Quem terminou sai da fila de prontos e libera o seu processador.
        concluidos += concluir_jobs(t, rodando, prontos, eventos)

    # No fim do horizonte, confere quem ficou pendente no último instante.
    verificar_deadlines(t, prontos, perdas, eventos)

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


def main():
    if len(sys.argv) != 3:
        print("uso: python3 simulador.py <cenario.json> <" + "|".join(ALGORITMOS) + ">")
        sys.exit(1)
    caminho, algoritmo = sys.argv[1], sys.argv[2]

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


if __name__ == "__main__":
    main()
