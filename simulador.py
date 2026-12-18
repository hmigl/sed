"""Simulador de eventos discretos para escalonamento de tarefas de tempo real.

Uso:
    python3 simulador.py <cenario.json> <edf|rm>

Exemplo de cenário (JSON):
    {
      "processors": 2,                      opcional, padrão 1
      "horizon": 22,                        opcional, padrão = hiperperíodo
      "tasks": [{"name": "τ1", "C": 2, "T": 10}, ...]
    }

Modelo:
  - cada tarefa τ:(C, T) libera um job em t = 0, T, 2T, ...;
  - cada job precisa de C unidades de processador;
  - o deadline de cada job é a próxima liberação da tarefa (D = T);
  - preemptivo: um job mais prioritário que chega tira outro do processador;
  - com N processadores, os N jobs mais prioritários rodam (escalonamento
    global: um job pode continuar em outro processador).

Evento discreto: o relógio não anda de 1 em 1. Ele salta direto para o
próximo instante em que algo acontece (uma liberação ou o fim de um job).
"""
import json
import math
import sys

# Os dois algoritmos diferem só na regra de prioridade (menor valor = mais
# prioritário). O resto da simulação é igual para os dois.
PRIORIDADE = {
    # EDF (Earliest Deadline First): prioridade dinâmica, vence o job
    # com o deadline absoluto mais próximo.
    "edf": lambda job: job["deadline"],
    # RM (Rate Monotonic): prioridade fixa por tarefa, vence a tarefa
    # com o menor período.
    "rm": lambda job: job["T"],
}
# Empates: sorted() mantém a ordem da fila de prontos, ou seja, quem foi
# liberado antes e, no mesmo instante, a ordem das tarefas no JSON.


def simular(tarefas, processadores, algoritmo, horizonte):
    """Simula de t=0 até o horizonte.

    Devolve o log de eventos (uma linha de texto por evento) e o diagrama de
    Gantt: um texto por processador, com 1 caractere por unidade de tempo.
    """
    log = []
    gantt = [["."] * horizonte for _ in range(processadores)]  # "." = ocioso
    prontos = []  # jobs já liberados que ainda não terminaram
    rodando = [None] * processadores  # o job em cada processador (None = livre)
    t = 0

    while t < horizonte:
        # 1. Liberação: no instante t, cada tarefa cujo período divide t
        #    libera um job novo.
        for i, tarefa in enumerate(tarefas):
            if t % tarefa["T"] == 0:
                nome = f"{tarefa['name']}/J{t // tarefa['T'] + 1}"  # ex.: τ2/J3
                prontos.append({
                    "nome": nome,
                    "letra": chr(ord("A") + i),  # letra no Gantt: A, B, C, ...
                    "T": tarefa["T"],
                    "deadline": t + tarefa["T"],
                    "restante": tarefa["C"],  # execução que ainda falta
                })
                log.append(f"t={t} liberação {nome}")

        # 2. Escalonamento: os N jobs mais prioritários ocupam os N
        #    processadores. Quem já estava rodando continua no mesmo
        #    processador; os demais pegam um processador livre.
        escolhidos = sorted(prontos, key=PRIORIDADE[algoritmo])[:processadores]
        rodando = [job if job in escolhidos else None for job in rodando]
        for job in escolhidos:
            if job not in rodando:
                rodando[rodando.index(None)] = job

        # 3. Próximo evento: o menor entre a próxima liberação de cada tarefa
        #    (que também é um deadline, pois D = T), o fim de cada job que
        #    está rodando e o horizonte. Entre t e esse instante nada muda,
        #    então não há por que parar no meio.
        proximo = min([horizonte]
                      + [(t // tarefa["T"] + 1) * tarefa["T"] for tarefa in tarefas]
                      + [t + job["restante"] for job in escolhidos])

        # 4. Execução: cada job escolhido roda de t até o próximo evento.
        for cpu, job in enumerate(rodando):
            if job is not None:
                gantt[cpu][t:proximo] = job["letra"] * (proximo - t)
                job["restante"] -= proximo - t
                if job["restante"] == 0:
                    log.append(f"t={proximo} fim {job['nome']}")
                    prontos.remove(job)
        t = proximo  # o salto do relógio

        # 5. Deadline: um job que chegou ao deadline sem terminar perdeu o
        #    deadline. Vem depois da execução porque terminar exatamente no
        #    deadline não é perda. O job atrasado continua na fila e termina
        #    depois, para que o atraso apareça no Gantt.
        for job in prontos:
            if job["deadline"] == t:
                log.append(f"t={t} perda de deadline {job['nome']}")

    return log, ["".join(linha) for linha in gantt]


def main():
    """Lê o cenário, simula e imprime o log e o Gantt."""
    if len(sys.argv) != 3 or sys.argv[2] not in PRIORIDADE:
        sys.exit("uso: python3 simulador.py <cenario.json> <edf|rm>")

    with open(sys.argv[1], encoding="utf-8") as arquivo:
        cenario = json.load(arquivo)
    tarefas = cenario["tasks"]
    processadores = cenario.get("processors", 1)
    # Padrão do horizonte: o hiperperíodo (MMC dos períodos). A partir dele,
    # o escalonamento se repete.
    horizonte = cenario.get("horizon", math.lcm(*(tarefa["T"] for tarefa in tarefas)))

    log, gantt = simular(tarefas, processadores, sys.argv[2], horizonte)

    print("\n".join(log))
    print()
    for cpu, linha in enumerate(gantt, start=1):
        print(f"CPU {cpu} | {linha}")
    legenda = [f"{chr(ord('A') + i)} = {tarefa['name']}" for i, tarefa in enumerate(tarefas)]
    print("Legenda:", ", ".join(legenda + [". = ocioso"]))


if __name__ == "__main__":
    main()
