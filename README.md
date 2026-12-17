# Simulador de escalonamento de tempo real

Simulador de eventos discretos que recebe um conjunto de tarefas de tempo real e gera o
escalonamento delas em um ou mais processadores, com **EDF** ou **RM**. O tempo avança de
evento em evento, sem passar pelos instantes em que nada acontece.

## Como rodar

Só precisa de Python 3.9 ou mais novo. Não há nada para instalar.

```sh
python3 simulador.py examples/comparacao.json edf
python3 simulador.py examples/comparacao.json rm
```

A saída tem três partes:

- **Log de eventos:** uma linha por evento, por exemplo `t=7 liberação τ2/J2`. Os tipos
  são liberação, início, preempção, fim e perda de deadline. Um job que terminou atrasado
  mostra `(atraso de N)`.
- **Gantt em ASCII:** uma linha por processador e uma letra por tarefa, com `.` para
  ocioso. Embaixo vêm a régua do tempo, os `!` nos instantes de perda de deadline e a
  legenda.
- **Resumo:**
  - a utilização U = ΣC/T;
  - com 1 processador, o teste de utilização do algoritmo e o veredito;
  - com mais de 1, U/N e quanto cada CPU ficou ocupada;
  - os jobs concluídos e as perdas de deadline.

Um cenário inválido gera uma mensagem de erro em português e código de saída 1.

### Visualização em HTML

```sh
python3 simulador.py examples/comparacao.json --html comparacao.html
```

Gera um arquivo HTML só, que abre direto no navegador, sem servidor e sem internet. Ele
mostra todos os algoritmos lado a lado para o mesmo cenário:

- um Gantt por algoritmo, com as liberações (▲), os deadlines (▽), as paradas do laço (●)
  e as perdas de deadline (!);
- um cursor que anda só pelos instantes em que o laço parou, com os botões, as setas do
  teclado ou um clique no Gantt;
- em cada parada, os eventos do instante, o job em cada processador e a fila de prontos
  na ordem de escolha, com a prioridade, o deadline e o restante de cada job;
- o resumo de cada algoritmo.

A simulação é toda feita em Python: o HTML só desenha e navega pelos dados que
`simular()` devolveu.

**`comparacao.json` em t=5:** τ1/J2 chega. No RM (período 5 < 7), ele preempta τ2/J1, que
ainda precisava de 1 unidade e vai perder o deadline em t=7. No EDF (deadline 7 < 10),
τ2/J1 continua.

![comparacao.json em t=5: o RM preempta τ2/J1 e o EDF não](imagens/comparacao.png)

**`dhall.json` em t=11:** os dois algoritmos registram a perda de τ3/J1. No EDF, ele está
rodando e termina em t=12. No RM, τ1 e τ2 ocupam as duas CPUs e τ3/J1 espera atrasado.

![dhall.json em t=11: τ3/J1 perde o deadline nos dois algoritmos](imagens/dhall.png)

## Modelo

É o modelo dos slides da disciplina:

- **Tarefas:** cada tarefa é τ:(C, T), com C = tempo de execução no pior caso (WCET) e
  T = período.
- **Jobs:** a tarefa libera um job em t = 0, T, 2T, … (tarefas periódicas e síncronas).
  Os jobs são numerados J1, J2, …
- **Deadline implícito:** o job liberado em kT deve terminar até (k+1)T.
- **Preempção:** o escalonamento é preemptivo. Troca de contexto e migração não têm custo.
  O tempo e os valores são inteiros.
- **Prioridade:**
  - **EDF** dá prioridade ao job com o deadline absoluto mais próximo;
  - **RM** dá prioridade à tarefa de menor período;
  - os empates são resolvidos pela ordem de liberação e, depois, pelo nome da tarefa.
- **Perda de deadline:** um job ainda pendente no seu deadline é registrado como perda
  naquele instante. Ele continua executando até terminar, e o job seguinte da tarefa é
  liberado normalmente.
- **Multiprocessador:** o escalonamento é global, com uma fila de prontos só. A cada
  evento, os N jobs mais prioritários ocupam os N processadores, e um job preemptado pode
  voltar em outro processador. Depois de uma perda de deadline, o job atrasado e o job
  seguinte da mesma tarefa podem rodar ao mesmo tempo em CPUs diferentes, porque o modelo
  não proíbe isso.
- **Teste de utilização:** só vale para 1 processador.
  - EDF: escalonável se e somente se U ≤ 1.
  - RM: o limite de Liu-Layland, n(2^(1/n) − 1), é suficiente mas não necessário. Acima
    dele, o resultado é "inconclusivo" e a simulação decide.

Para criar um algoritmo novo, basta escrever uma função de prioridade e registrá-la no
dicionário `ALGORITMOS`. O laço de eventos não muda.

## Formato do cenário

```json
{
  "processors": 2,
  "horizon": 9,
  "tasks": [
    {"name": "τ1", "C": 2, "T": 3},
    {"name": "τ2", "C": 2, "T": 3}
  ]
}
```

| Campo        | Obrigatório | Significado                                              |
|--------------|-------------|----------------------------------------------------------|
| `tasks`      | sim         | lista não vazia de tarefas `{name, C, T}`: `name` é um texto não vazio e único; C e T são inteiros com 1 ≤ C ≤ T |
| `processors` | não         | número de processadores, inteiro positivo (padrão: 1)    |
| `horizon`    | não         | até onde simular, inteiro positivo (padrão: o hiperperíodo, MMC dos T; máximo 10 000) |

O algoritmo é escolhido na linha de comando, não no arquivo.

## Resultados esperados

Para ver cada caso passo a passo, gere o HTML do arquivo (veja
[Visualização em HTML](#visualização-em-html)).

O teste `TestArquivosDeExemplo` lê cada arquivo e confere os jobs concluídos e as perdas de
cada linha da tabela. As linhas do tempo de cada caso são conferidas nos outros testes.

| Cenário (`examples/`)    | Tarefas                       | CPUs | U    | EDF                | RM                         |
|--------------------------|-------------------------------|------|------|--------------------|----------------------------|
| `slides.json`            | τ1:(1,3), τ2:(3,7)            | 1    | 0,76 | 10 jobs, 0 perdas  | 10 jobs, 0 perdas          |
| `comparacao.json`        | τ1:(2,5), τ2:(4,7)            | 1    | 0,97 | 12 jobs, 0 perdas  | 12 jobs, 1 perda (τ2/J1 em t=7) |
| `dois_processadores.json`| τ1:(2,3), τ2:(2,3), até t=9   | 2    | 1,33 | 6 jobs, 0 perdas   | 6 jobs, 0 perdas           |
| `dhall.json`             | τ1:(2,10), τ2:(2,10), τ3:(10,11), até t=22 | 2 | 1,31 | 7 jobs, 1 perda    | 7 jobs, 2 perdas           |

- **`slides.json`:** é o exemplo dos slides. Os dois algoritmos geram o mesmo
  escalonamento, e os dois passam no teste de utilização (U = 0,76; limite do RM = 0,83).
- **`comparacao.json`:** o EDF cumpre tudo. No RM, τ1 preempta τ2/J1 em t=5, e τ2/J1
  perde o deadline em t=7 e termina em t=8, com atraso de 1. O teste do RM dá
  "inconclusivo" (U = 0,97 > 0,83), e a simulação mostra que há perda.
- **`dois_processadores.json`:** U = 1,33 não caberia em 1 CPU. Em 2 CPUs, cada tarefa
  fica numa delas.
- **`dhall.json`:** é o efeito Dhall. A carga média por CPU é U/2 = 0,65, e mesmo assim os
  dois algoritmos perdem deadlines.
  - **EDF:** em t=0, τ1 e τ2 (deadline 10) ganham de τ3 (deadline 11) e ocupam as duas
    CPUs. τ3 só começa em t=2, perde o deadline em t=11 e termina em t=12.
  - **RM:** τ1 e τ2 (período 10) sempre ganham de τ3 (período 11). Eles preemptam τ3 em
    t=10 e t=20, e τ3/J1 e τ3/J2 perdem o deadline em t=11 e t=22.
  - **Jobs da mesma tarefa em paralelo:** no RM, de t=12 a t=14, o job atrasado τ3/J1 e
    o job seguinte τ3/J2 rodam ao mesmo tempo, um em cada CPU.

## Testes

```sh
python3 -m unittest -v test_simulador
```

Os testes chamam `simular(cenario, algoritmo)` e conferem o resultado: a linha do tempo,
os instantes em que o laço parou, o retrato do escalonador em cada parada (fila de prontos
e alocação), as perdas de deadline e o resumo. Os valores esperados foram calculados à mão.

Também há testes da linha de comando: cenários inválidos e o `--html` (o arquivo gerado
traz os mesmos dados de `simular()`). O JavaScript da página não tem teste automático, porque o
projeto usa só a biblioteca padrão; ele foi conferido no navegador com os quatro exemplos.
