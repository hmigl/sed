"""Simulador de eventos discretos para escalonamento de tarefas de tempo real.

Modelo (o dos slides da disciplina):
  - cada tarefa τ:(C, T) tem tempo de execução no pior caso C e período T;
  - a tarefa libera um job em t = 0, T, 2T, ... (tarefas síncronas);
  - o deadline é implícito: o job liberado em kT deve terminar até (k+1)T;
  - o escalonamento é preemptivo e a troca de contexto não tem custo.

O tempo não anda de 1 em 1: ele salta direto para o próximo evento
(a próxima liberação ou o fim do job que está rodando).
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


def escolher_job(prontos, prioridade):
    """O job pronto de maior prioridade (menor valor), ou None se não há nenhum.

    Empate de prioridade: ganha quem foi liberado antes e, depois, o menor nome.
    """
    if not prontos:
        return None
    return min(prontos, key=lambda job: (prioridade(job), job["liberacao"], job["tarefa"]))


def trocar_job(t, rodando, escolhido, eventos):
    """Registra a troca no processador: quem sai (preempção) e quem entra (início)."""
    if escolhido is rodando:
        return  # o mesmo job continua rodando: nada muda
    if rodando is not None:
        registrar_evento(eventos, t, "preempção", rodando)
    if escolhido is not None:
        registrar_evento(eventos, t, "início", escolhido)


def proximo_instante(t, rodando, proxima_liberacao, horizonte):
    """O próximo evento: a próxima liberação ou o fim do job que está rodando.

    É aqui que o tempo SALTA: não passamos pelos instantes do meio.
    """
    proximo = min(min(proxima_liberacao.values()), horizonte)
    if rodando is not None:
        proximo = min(proximo, t + rodando["restante"])
    return proximo


def registrar_execucao(linha, inicio, fim, job):
    """Anota na linha do tempo que `job` rodou de `inicio` a `fim`.

    Se a mesma tarefa vinha rodando até `inicio`, só estica o último trecho.
    """
    if linha and linha[-1][1] == inicio and linha[-1][2] == job["tarefa"]:
        linha[-1] = (linha[-1][0], fim, job["tarefa"])
    else:
        linha.append((inicio, fim, job["tarefa"]))


def simular(cenario, algoritmo):
    """Simula o cenário com o algoritmo dado e devolve o resultado como dados.

    Devolve um dicionário com:
      - "eventos": lista de (instante, tipo, tarefa, número do job);
      - "instantes": os instantes em que o laço parou (só onde há evento);
      - "horizonte": até onde a simulação foi (padrão: o hiperperíodo);
      - "linha_do_tempo": por processador, a lista de (início, fim, tarefa);
      - "resumo": utilização, limite e veredito do teste de utilização,
        jobs concluídos e perdas de deadline.
    """
    prioridade = ALGORITMOS[algoritmo]
    tarefas = cenario["tasks"]
    horizonte = cenario.get("horizon", hiperperiodo(tarefas))

    t = 0
    proxima_liberacao = {tarefa["name"]: 0 for tarefa in tarefas}
    prontos = []  # jobs liberados que ainda não terminaram
    rodando = None  # job no processador (None = ocioso)
    eventos = []
    linha = []  # linha do tempo do processador
    concluidos = 0
    perdas = []  # (tarefa, número do job, deadline)
    instantes = [0]  # onde o laço parou: prova de que o tempo salta

    while t < horizonte:
        # 0. Quem chegou ao deadline sem terminar perdeu o deadline.
        verificar_deadlines(t, prontos, perdas, eventos)

        # 1. Novos jobs chegam no instante t.
        liberar_jobs(t, tarefas, proxima_liberacao, prontos, eventos)

        # 2. O escalonador põe no processador o job mais prioritário.
        escolhido = escolher_job(prontos, prioridade)
        trocar_job(t, rodando, escolhido, eventos)
        rodando = escolhido

        # 3. O tempo salta até o próximo evento, descontando o que o job executou.
        proximo = proximo_instante(t, rodando, proxima_liberacao, horizonte)
        if rodando is not None:
            rodando["restante"] -= proximo - t
            registrar_execucao(linha, t, proximo, rodando)
        t = proximo
        instantes.append(t)

        # 4. Se o job terminou, ele sai da fila de prontos e libera o processador.
        if rodando is not None and rodando["restante"] == 0:
            registrar_evento(eventos, t, "fim", rodando)
            prontos.remove(rodando)
            rodando = None
            concluidos += 1

    # No fim do horizonte, confere quem ficou pendente no último instante.
    verificar_deadlines(t, prontos, perdas, eventos)

    u = utilizacao(tarefas)
    limite = LIMITES[algoritmo](len(tarefas)) if algoritmo in LIMITES else None

    return {
        "eventos": eventos,
        "instantes": instantes,
        "horizonte": horizonte,
        "linha_do_tempo": [linha],
        "resumo": {
            "utilizacao": u,
            "limite": limite,
            "veredito": veredito(u, limite),
            "concluidos": concluidos,
            "perdas": perdas,
        },
    }


# ---------------------------------------------------------------------------
# Entrada e saída: uma camada fina em volta de simular().
# ---------------------------------------------------------------------------

def ler_cenario(caminho):
    """Lê o cenário (processadores, horizonte e tarefas) de um arquivo JSON."""
    with open(caminho, encoding="utf-8") as arquivo:
        return json.load(arquivo)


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


def imprimir_resumo(resumo, algoritmo):
    """Utilização e veredito do teste, jobs concluídos e perdas de deadline."""
    u, limite = formatar(resumo["utilizacao"]), resumo["limite"]
    print("Resumo:")
    print(f"  utilização U = ΣC/T = {u}")
    if limite is not None:
        print(f"  teste de utilização do {algoritmo.upper()}: limite = {formatar(limite)}")
    explicacao = {
        "escalonável": f"U ≤ {formatar(limite or 0)}, todos os deadlines garantidos",
        "inconclusivo": "U passa do limite mas não de 1: o teste não garante, a simulação decide",
        "não escalonável": "U > 1: nenhum algoritmo dá conta em 1 processador",
        "sem teste": "este algoritmo não tem teste de utilização",
    }[resumo["veredito"]]
    print(f"  veredito: {resumo['veredito']} ({explicacao})")
    print(f"  jobs concluídos: {resumo['concluidos']}")
    print(f"  perdas de deadline: {len(resumo['perdas'])}")
    for tarefa, numero, deadline in resumo["perdas"]:
        print(f"    {tarefa}/J{numero} não terminou até o deadline t={deadline}")


def main():
    if len(sys.argv) != 3:
        print("uso: python3 simulador.py <cenario.json> <" + "|".join(ALGORITMOS) + ">")
        sys.exit(1)
    caminho, algoritmo = sys.argv[1], sys.argv[2]

    cenario = ler_cenario(caminho)
    resultado = simular(cenario, algoritmo)
    perdas = resultado["resumo"]["perdas"]
    horizonte = resultado["horizonte"]

    print(f"Log de eventos ({algoritmo.upper()}):")
    imprimir_log(resultado["eventos"], perdas)
    print()
    imprimir_gantt(
        resultado["linha_do_tempo"], horizonte, letras_das_tarefas(cenario["tasks"]), perdas
    )
    print()
    imprimir_resumo(resultado["resumo"], algoritmo)


if __name__ == "__main__":
    main()
