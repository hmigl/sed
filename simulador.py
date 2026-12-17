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
# Simulação
# ---------------------------------------------------------------------------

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
      - "linha_do_tempo": por processador, a lista de (início, fim, tarefa);
      - "resumo": jobs concluídos e perdas de deadline.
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

    return {
        "eventos": eventos,
        "instantes": instantes,
        "linha_do_tempo": [linha],
        "resumo": {"concluidos": concluidos, "perdas": perdas},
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


def main():
    if len(sys.argv) != 3:
        print("uso: python3 simulador.py <cenario.json> <" + "|".join(ALGORITMOS) + ">")
        sys.exit(1)
    caminho, algoritmo = sys.argv[1], sys.argv[2]

    resultado = simular(ler_cenario(caminho), algoritmo)
    imprimir_log(resultado["eventos"], resultado["resumo"]["perdas"])


if __name__ == "__main__":
    main()
