# Simulador de escalonamento em tempo real

Simulador de eventos discretos que recebe um conjunto de tarefas periódicas
e gera o escalonamento em um ou mais processadores, com **EDF** ou **RM**.
O tempo avança de evento em evento (liberação ou fim de job), sem parar em
instantes onde nada acontece.

Python 3.9+, sem dependências.

## Uso

```sh
python3 simulador.py examples/slides.json edf
python3 simulador.py examples/slides.json rm
```

## Cenário (JSON)

```json
{
  "processors": 2,
  "horizon": 22,
  "tasks": [
    {"name": "τ1", "C": 2, "T": 10},
    {"name": "τ2", "C": 2, "T": 10},
    {"name": "τ3", "C": 10, "T": 11}
  ]
}
```

- `tasks`: cada tarefa com nome, C (execução) e T (período), inteiros.
- `processors`: opcional, padrão 1.
- `horizon`: opcional, padrão é o hiperperíodo (MMC dos períodos).

Modelo: deadline = período, todas as tarefas começam em t=0, preemptivo,
escalonamento global (os N jobs mais prioritários rodam nos N processadores).

## Saída

O log de eventos e um diagrama de Gantt, 1 caractere por unidade de tempo:

```
$ python3 simulador.py examples/dhall.json edf
t=0 liberação τ1/J1
...
t=11 perda de deadline τ3/J1
...

CPU 1 | AACCCCCCCCCCBB......AA
CPU 2 | BB........AACCCCCCCCCC
Legenda: A = τ1, B = τ2, C = τ3, . = ocioso
```

## Exemplos

| Arquivo | O que mostra |
|---|---|
| `examples/slides.json` | o exemplo dos slides, τ1:(1,3) e τ2:(3,7) |
| `examples/comparacao.json` | RM perde um deadline e EDF não (U ≈ 0,97) |
| `examples/dois_processadores.json` | 2 processadores, sem perdas |
| `examples/dhall.json` | 2 processadores com perda de deadline (efeito Dhall) |

## Testes

```sh
python3 -m unittest
```
