# Roteiro da apresentação

**1. Tarefa e job.**
- Uma tarefa τ:(C, T) é um trabalho periódico: a cada T unidades ela libera um **job**,
  que precisa de C unidades de processador.
- O deadline é implícito: o job liberado em kT tem que terminar até (k+1)T.
- No slides.json, τ1:(1,3) libera J1 em 0, J2 em 3, J3 em 6, …

**2. Prioridade.**
- A cada evento, o escalonador escolhe o job pronto mais prioritário.
- Se chegar alguém mais prioritário, ele **preempta** quem está rodando.
- No código, um algoritmo é só uma função que dá um número ao job. Menor número, mais
  prioridade (`ALGORITMOS`).

**3. EDF e RM.**
- **EDF** (prioridade dinâmica): ganha o deadline absoluto mais próximo. Em 1 CPU, é
  escalonável se e somente se U = ΣC/T ≤ 1.
- **RM** (prioridade fixa): ganha o menor período. O teste de Liu-Layland, U ≤ n(2^(1/n) − 1),
  é suficiente mas não necessário. Entre esse limite e 1, o resultado é "inconclusivo".
- Mostrar o `slides.json` com os dois algoritmos: o escalonamento é igual e ninguém perde
  deadline.

**4. Avanço de evento em evento.**
- O tempo não anda de 1 em 1. Ele **salta** para o próximo evento, que é a próxima
  liberação, o fim do job que termina primeiro ou o horizonte (`proximo_instante`).
- No log do slides.json não há t=2 nem t=8, porque nada acontece nesses instantes.
- O laço faz o mesmo a cada passo:
  1. registra quem perdeu o deadline;
  2. libera os jobs;
  3. escolhe e aloca os jobs nos processadores;
  4. salta até o próximo evento;
  5. tira quem terminou.

**5. O cenário de comparação** (`comparacao.json`: τ1:(2,5), τ2:(4,7), U = 0,97).
- **RM:** em t=5, τ1/J2 chega e preempta τ2/J1, que ainda precisava de 1 unidade. τ2/J1
  perde o deadline em t=7 (o `!` no Gantt) e termina em t=8, com atraso de 1.
- **EDF:** em t=5, τ2/J1 tem deadline 7 e τ1/J2 tem deadline 10, então τ2 continua e
  termina em t=6. Ninguém perde deadline.
- **Moral:** com U > 0,83, o teste do RM não garante nada, e a simulação mostra a perda.
  O EDF aproveita o processador até U = 1.

**6. Multiprocessador e efeito Dhall.**
- **Global:** com N CPUs, rodam os N jobs mais prioritários, e um job preemptado pode
  voltar em outra CPU (migração).
- **Ganho:** o `dois_processadores.json` tem U = 1,33. Em 1 CPU não caberia; em 2, nenhum
  deadline é perdido.
- **Mas U/N ≤ 1 não garante nada.** No `dhall.json`, U/2 = 0,65:
  - em t=0, τ1 e τ2 (deadline 10) ocupam as duas CPUs, porque τ3 (deadline 11) é menos
    urgente;
  - τ3 precisa de 10 unidades e só começa em t=2, então perde o deadline em t=11.
  - Isso é o **efeito Dhall**: tarefas leves e urgentes atrasam uma tarefa pesada. Os testes
    de utilização só valem para 1 CPU, e por isso o resumo não dá veredito com mais de uma.
