"""Testes do simulador: chamam só simular(cenario, algoritmo) e conferem o resultado.

Os valores esperados foram calculados à mão, unidade por unidade de tempo.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

from simulador import CenarioInvalido, ler_cenario, simular

# Exemplo dos slides da disciplina: τ1:(1,3) e τ2:(3,7), 1 processador.
SLIDES = {"tasks": [{"name": "τ1", "C": 1, "T": 3}, {"name": "τ2", "C": 3, "T": 7}]}


class TestExemploDosSlides(unittest.TestCase):
    def test_edf_gera_a_linha_do_tempo_esperada(self):
        resultado = simular(SLIDES, "edf")

        self.assertEqual(
            resultado["linha_do_tempo"],
            [
                [
                    (0, 1, "τ1"),
                    (1, 3, "τ2"),
                    (3, 4, "τ1"),  # τ1/J2 (d=6) preempta τ2/J1 (d=7)
                    (4, 5, "τ2"),
                    (6, 7, "τ1"),
                    (7, 9, "τ2"),
                    (9, 10, "τ1"),  # τ1/J4 (d=12) preempta τ2/J2 (d=14)
                    (10, 11, "τ2"),
                    (12, 13, "τ1"),
                    (14, 15, "τ2"),
                    (15, 16, "τ1"),  # τ1/J6 (d=18) preempta τ2/J3 (d=21)
                    (16, 18, "τ2"),
                    (18, 19, "τ1"),
                ]
            ],
        )

    def test_tempo_salta_de_evento_em_evento(self):
        resultado = simular(SLIDES, "edf")

        # O laço só para em liberações (múltiplos de 3 e de 7) e conclusões,
        # e no fim do horizonte (21); nunca em 2, 8, 17, 20...
        self.assertEqual(
            resultado["instantes"],
            [0, 1, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19, 21],
        )

    def test_edf_registra_a_preempcao_em_t3(self):
        eventos = simular(SLIDES, "edf")["eventos"]

        no_instante_3 = [e for e in eventos if e[0] == 3]
        self.assertEqual(
            no_instante_3,
            [
                (3, "liberação", "τ1", 2),
                (3, "preempção", "τ2", 1),
                (3, "início", "τ1", 2),
            ],
        )

    def test_edf_conclui_todos_os_jobs_sem_perdas(self):
        resumo = simular(SLIDES, "edf")["resumo"]

        # Em 21 unidades: 7 jobs de τ1 e 3 de τ2.
        self.assertEqual(resumo["concluidos"], 10)
        self.assertEqual(resumo["perdas"], [])

    def test_resumo_traz_a_utilizacao(self):
        resumo = simular(SLIDES, "edf")["resumo"]

        # U = 1/3 + 3/7 = 0,7619...
        self.assertAlmostEqual(resumo["utilizacao"], 0.7619, places=4)

    def test_rm_tambem_cumpre_todos_os_deadlines(self):
        resultado = simular(SLIDES, "rm")

        # τ1 tem o menor período, então ganha de τ2 em todo conflito,
        # como no EDF: a linha do tempo é a mesma.
        self.assertEqual(
            resultado["linha_do_tempo"], simular(SLIDES, "edf")["linha_do_tempo"]
        )
        self.assertEqual(resultado["resumo"]["concluidos"], 10)
        self.assertEqual(resultado["resumo"]["perdas"], [])


# Cenário de comparação: τ1:(2,5) e τ2:(4,7), 1 processador, U = 0,97.
COMPARACAO = {"tasks": [{"name": "τ1", "C": 2, "T": 5}, {"name": "τ2", "C": 4, "T": 7}]}


class TestCenarioDeComparacao(unittest.TestCase):
    def test_edf_cumpre_todos_os_deadlines(self):
        resumo = simular(COMPARACAO, "edf")["resumo"]

        # Em 35 unidades: 7 jobs de τ1 e 5 de τ2.
        self.assertEqual(resumo["concluidos"], 12)
        self.assertEqual(resumo["perdas"], [])
        # U = 2/5 + 4/7 = 0,9714...: cabe em 1 CPU, mas RM não dá conta.
        self.assertAlmostEqual(resumo["utilizacao"], 0.9714, places=4)

    def test_rm_perde_o_deadline_do_primeiro_job_de_t2(self):
        resumo = simular(COMPARACAO, "rm")["resumo"]

        # τ1 roda 0-2 e 5-7; τ2/J1 só consegue 2-5 e ainda deve 1 em t=7.
        self.assertEqual(resumo["perdas"], [("τ2", 1, 7)])
        self.assertEqual(resumo["concluidos"], 12)

    def test_rm_job_atrasado_continua_ate_o_fim_e_o_proximo_e_liberado_normalmente(self):
        eventos = simular(COMPARACAO, "rm")["eventos"]

        perto_da_perda = [e for e in eventos if e[0] in (7, 8)]
        self.assertEqual(
            perto_da_perda,
            [
                (7, "fim", "τ1", 2),
                (7, "perda de deadline", "τ2", 1),
                (7, "liberação", "τ2", 2),  # o período continua valendo
                (7, "início", "τ2", 1),  # mesma prioridade: J1 foi liberado antes
                (8, "fim", "τ2", 1),  # termina 1 depois do deadline
                (8, "início", "τ2", 2),
            ],
        )


class TestDesempate(unittest.TestCase):
    # Mesma prioridade e mesma liberação: decide o nome, não a ordem no arquivo.
    EMPATE = {"tasks": [{"name": "B", "C": 1, "T": 2}, {"name": "A", "C": 1, "T": 2}]}

    def test_empate_e_resolvido_pelo_nome_no_edf_e_no_rm(self):
        for algoritmo in ("edf", "rm"):
            with self.subTest(algoritmo=algoritmo):
                linha = simular(self.EMPATE, algoritmo)["linha_do_tempo"][0]
                self.assertEqual(linha, [(0, 1, "A"), (1, 2, "B")])


class TestVereditoDeUtilizacao(unittest.TestCase):
    """Teste de utilização em 1 CPU: U ≤ 1 no EDF; limite de Liu-Layland no RM."""

    def test_edf_com_u_ate_1_e_escalonavel(self):
        resumo = simular(COMPARACAO, "edf")["resumo"]

        self.assertEqual(resumo["limite"], 1)
        self.assertEqual(resumo["veredito"], "escalonável")

    def test_rm_abaixo_do_limite_de_liu_layland_e_escalonavel(self):
        resumo = simular(SLIDES, "rm")["resumo"]

        # 2 tarefas: limite = 2(2^(1/2) - 1) = 0,8284...; U = 0,76 fica abaixo.
        self.assertAlmostEqual(resumo["limite"], 0.8284, places=4)
        self.assertEqual(resumo["veredito"], "escalonável")

    def test_rm_entre_o_limite_e_1_e_inconclusivo(self):
        resumo = simular(COMPARACAO, "rm")["resumo"]

        # U = 0,97 passa do limite (0,83) sem passar de 1: o teste não decide,
        # e a simulação mostra a perda em t=7.
        self.assertEqual(resumo["veredito"], "inconclusivo")

    def test_u_acima_de_1_nao_e_escalonavel_em_nenhum_algoritmo(self):
        sobrecarga = {"tasks": [{"name": "τ1", "C": 2, "T": 3}, {"name": "τ2", "C": 2, "T": 3}]}
        for algoritmo in ("edf", "rm"):
            with self.subTest(algoritmo=algoritmo):
                resumo = simular(sobrecarga, algoritmo)["resumo"]
                self.assertEqual(resumo["veredito"], "não escalonável")


# Dois processadores: τ1:(2,3) e τ2:(2,3). U = 1,33 não cabe em 1 CPU.
DOIS_PROCESSADORES = {
    "processors": 2,
    "tasks": [{"name": "τ1", "C": 2, "T": 3}, {"name": "τ2", "C": 2, "T": 3}],
}


# τ1:(1,2), τ2:(1,2), τ3:(2,4) em 2 CPUs: uma fila só para os dois processadores.
TRES_TAREFAS_DUAS_CPUS = {
    "processors": 2,
    "tasks": [
        {"name": "τ1", "C": 1, "T": 2},
        {"name": "τ2", "C": 1, "T": 2},
        {"name": "τ3", "C": 2, "T": 4},
    ],
}

# τ1:(1,2), τ2:(3,3), τ3:(2,6) em 2 CPUs: τ3 é preemptado e volta em outra CPU.
MIGRACAO = {
    "processors": 2,
    "tasks": [
        {"name": "τ1", "C": 1, "T": 2},
        {"name": "τ2", "C": 3, "T": 3},
        {"name": "τ3", "C": 2, "T": 6},
    ],
}


class TestMultiprocessador(unittest.TestCase):
    def test_com_dois_processadores_ninguem_perde_deadline(self):
        for algoritmo in ("edf", "rm"):
            with self.subTest(algoritmo=algoritmo):
                resultado = simular(DOIS_PROCESSADORES, algoritmo)

                self.assertEqual(
                    resultado["linha_do_tempo"], [[(0, 2, "τ1")], [(0, 2, "τ2")]]
                )
                self.assertEqual(resultado["resumo"]["concluidos"], 2)
                self.assertEqual(resultado["resumo"]["perdas"], [])

    def test_edf_global_roda_os_dois_mais_prioritarios(self):
        resultado = simular(TRES_TAREFAS_DUAS_CPUS, "edf")

        # t=2: τ1, τ2 e τ3 têm deadline 4; τ3 (liberado antes) segue na CPU 1
        # e τ1/J2 entra na CPU livre, a 2.
        self.assertEqual(
            resultado["linha_do_tempo"],
            [
                [(0, 1, "τ1"), (1, 3, "τ3"), (3, 4, "τ2")],
                [(0, 1, "τ2"), (2, 3, "τ1")],
            ],
        )
        # τ3 continua rodando em t=2: não há novo "início" para ele.
        self.assertEqual(
            [e for e in resultado["eventos"] if e[0] == 2],
            [
                (2, "liberação", "τ1", 2),
                (2, "liberação", "τ2", 2),
                (2, "início", "τ1", 2),
            ],
        )
        self.assertEqual(resultado["resumo"]["perdas"], [])

    def test_rm_global_preempta_a_tarefa_de_maior_periodo(self):
        resultado = simular(TRES_TAREFAS_DUAS_CPUS, "rm")

        # t=2: τ1 e τ2 (período 2) voltam e tiram τ3 (período 4) da CPU 1.
        self.assertEqual(
            resultado["linha_do_tempo"],
            [
                [(0, 1, "τ1"), (1, 2, "τ3"), (2, 3, "τ1"), (3, 4, "τ3")],
                [(0, 1, "τ2"), (2, 3, "τ2")],
            ],
        )
        self.assertIn((2, "preempção", "τ3", 1), resultado["eventos"])
        self.assertEqual(resultado["resumo"]["perdas"], [])

    def test_rm_job_preemptado_volta_em_outro_processador(self):
        resultado = simular(MIGRACAO, "rm")

        # τ3/J1 roda na CPU 1 (1-2), é preemptado por τ1/J2 em t=2
        # e volta em t=3 na CPU 2, que ficou livre: migração sem custo.
        self.assertEqual(
            resultado["linha_do_tempo"],
            [
                [(0, 1, "τ1"), (1, 2, "τ3"), (2, 3, "τ1"), (3, 6, "τ2")],
                [(0, 3, "τ2"), (3, 4, "τ3"), (4, 5, "τ1")],
            ],
        )
        self.assertIn((2, "preempção", "τ3", 1), resultado["eventos"])
        self.assertIn((3, "início", "τ3", 1), resultado["eventos"])
        self.assertEqual(resultado["resumo"]["perdas"], [])

    def test_com_mais_de_um_processador_o_resumo_nao_da_veredito(self):
        resumo = simular(DOIS_PROCESSADORES, "edf")["resumo"]

        # Os testes de utilização (U ≤ 1, Liu-Layland) só valem para 1 CPU.
        self.assertIsNone(resumo["limite"])
        self.assertIsNone(resumo["veredito"])
        # U = 2/3 + 2/3 = 1,33, dividido por 2 processadores = 0,67.
        self.assertAlmostEqual(resumo["utilizacao_por_processador"], 0.6667, places=4)

    def test_um_processador_explicito_da_o_mesmo_resultado_que_o_padrao(self):
        for nome, cenario in (("slides", SLIDES), ("comparação", COMPARACAO)):
            for algoritmo in ("edf", "rm"):
                with self.subTest(cenario=nome, algoritmo=algoritmo):
                    explicito = dict(cenario, processors=1)
                    self.assertEqual(
                        simular(explicito, algoritmo), simular(cenario, algoritmo)
                    )



class TestCenarioInvalido(unittest.TestCase):
    def assertInvalido(self, cenario, algoritmo, *trechos):
        with self.assertRaises(CenarioInvalido) as erro:
            simular(cenario, algoritmo)
        for trecho in trechos:
            self.assertIn(trecho, str(erro.exception))

    def test_algoritmo_desconhecido_lista_os_disponiveis(self):
        self.assertInvalido(SLIDES, "fifo", "algoritmo desconhecido: 'fifo'", "edf, rm")

    def test_cenario_sem_tarefas(self):
        self.assertInvalido({}, "edf", "falta o campo 'tasks'")

    def test_lista_de_tarefas_vazia(self):
        self.assertInvalido({"tasks": []}, "edf", "'tasks' deve ser uma lista com pelo menos uma tarefa")

    def test_tarefa_sem_campo_obrigatorio(self):
        cenario = {"tasks": [{"name": "τ1", "T": 3}]}
        self.assertInvalido(cenario, "edf", "tarefa 1 (τ1): falta o campo 'C'")

    def test_horizonte_grande_demais(self):
        # Sem "horizon", vale o hiperperíodo: MMC(9973, 9967) = 99 400 891.
        primos = {"tasks": [{"name": "a", "C": 1, "T": 9973}, {"name": "b", "C": 1, "T": 9967}]}
        self.assertInvalido(primos, "edf", "horizonte de 99400891 unidades é grande demais")
        self.assertInvalido(dict(SLIDES, horizon=10_001), "edf", "grande demais (máximo 10000)")

    def test_raiz_que_nao_e_objeto(self):
        self.assertInvalido([], "edf", "o cenário deve ser um objeto JSON")

    def test_nome_que_nao_e_texto(self):
        for nome in (1, None, "", ["x"]):
            with self.subTest(nome=nome):
                cenario = {"tasks": [{"name": nome, "C": 1, "T": 3}]}
                self.assertInvalido(cenario, "edf", "tarefa 1: 'name' deve ser um texto não vazio")

    def test_nomes_repetidos(self):
        cenario = {"tasks": [{"name": "a", "C": 1, "T": 3}, {"name": "a", "C": 2, "T": 4}]}
        self.assertInvalido(cenario, "edf", "tarefa 2 (a): o nome 'a' já foi usado por outra tarefa")

    def test_tarefa_sem_nome(self):
        self.assertInvalido({"tasks": [{"C": 1, "T": 3}]}, "edf", "tarefa 1: falta o campo 'name'")

    def test_c_ou_t_nao_positivo(self):
        for campo, valor in [("C", 0), ("T", -3), ("C", 1.5), ("T", "7")]:
            tarefa = {"name": "τ1", "C": 1, "T": 3, campo: valor}
            with self.subTest(campo=campo, valor=valor):
                self.assertInvalido(
                    {"tasks": [tarefa]}, "edf",
                    f"tarefa 1 (τ1): '{campo}' deve ser um inteiro positivo",
                )

    def test_c_maior_que_t(self):
        cenario = {"tasks": [{"name": "τ1", "C": 4, "T": 3}]}
        self.assertInvalido(cenario, "edf", "tarefa 1 (τ1): C = 4 é maior que T = 3")

    def test_processadores_ou_horizonte_nao_positivo(self):
        for campo in ("processors", "horizon"):
            with self.subTest(campo=campo):
                self.assertInvalido(
                    dict(SLIDES, **{campo: 0}), "edf", f"'{campo}' deve ser um inteiro positivo"
                )


class TestLinhaDeComando(unittest.TestCase):
    """Erros na linha de comando: mensagem em português, saída != 0, sem traceback."""

    def rodar(self, conteudo, algoritmo="edf"):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, "cenario.json")
            if conteudo is not None:  # None: não cria o arquivo
                with open(caminho, "w", encoding="utf-8") as arquivo:
                    arquivo.write(conteudo)
            return subprocess.run(
                [sys.executable, "simulador.py", caminho, algoritmo],
                capture_output=True, text=True,
                cwd=os.path.dirname(os.path.abspath(__file__)),
            )

    def assertErro(self, processo, trecho):
        self.assertNotEqual(processo.returncode, 0)
        self.assertNotIn("Traceback", processo.stderr)
        self.assertIn(trecho, processo.stderr)

    def test_arquivo_inexistente(self):
        self.assertErro(self.rodar(None), "não encontrado")

    def test_json_invalido(self):
        self.assertErro(self.rodar('{"tasks": [}'), "não é um JSON válido (linha 1, coluna 12)")

    def test_cenario_invalido(self):
        self.assertErro(self.rodar('{"tasks": []}'), "'tasks' deve ser uma lista")

    def test_algoritmo_desconhecido(self):
        processo = self.rodar('{"tasks": [{"name": "τ1", "C": 1, "T": 3}]}', "fifo")
        self.assertErro(processo, "disponíveis: edf, rm")

    def test_arquivo_com_bom_e_aceito(self):
        processo = self.rodar('\ufeff{"tasks": [{"name": "τ1", "C": 1, "T": 3}]}')
        self.assertEqual(processo.returncode, 0, processo.stderr)

    def test_cenario_valido_continua_funcionando(self):
        processo = self.rodar('{"tasks": [{"name": "τ1", "C": 1, "T": 3}]}')
        self.assertEqual(processo.returncode, 0)
        self.assertIn("t=0 liberação τ1/J1", processo.stdout)


class TestArquivosDeExemplo(unittest.TestCase):
    """Os resultados que o README promete para cada arquivo em examples/."""

    # arquivo: {algoritmo: (jobs concluídos, perdas de deadline)}
    ESPERADO = {
        "slides.json": {"edf": (10, []), "rm": (10, [])},
        "comparacao.json": {"edf": (12, []), "rm": (12, [("τ2", 1, 7)])},
        "dois_processadores.json": {"edf": (6, []), "rm": (6, [])},
        # Efeito Dhall: U/2 = 0,65 e mesmo assim o EDF global perde τ3/J1.
        "dhall.json": {"edf": (7, [("τ3", 1, 11)]), "rm": (7, [("τ3", 1, 11), ("τ3", 2, 22)])},
    }

    def test_resultados_dos_exemplos(self):
        pasta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "examples")
        for arquivo, por_algoritmo in self.ESPERADO.items():
            cenario = ler_cenario(os.path.join(pasta, arquivo))
            for algoritmo, (concluidos, perdas) in por_algoritmo.items():
                with self.subTest(arquivo=arquivo, algoritmo=algoritmo):
                    resumo = simular(cenario, algoritmo)["resumo"]
                    self.assertEqual(resumo["concluidos"], concluidos)
                    self.assertEqual(resumo["perdas"], perdas)

    def test_dhall_edf_atrasa_a_tarefa_pesada(self):
        caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "examples", "dhall.json")
        resultado = simular(ler_cenario(caminho), "edf")

        self.assertEqual(
            resultado["linha_do_tempo"],
            [
                # τ1 e τ2 (d=10) ganham de τ3 (d=11) em t=0: τ3 só começa em t=2.
                [(0, 2, "τ1"), (2, 12, "τ3"), (12, 14, "τ2"), (20, 22, "τ1")],
                [(0, 2, "τ2"), (10, 12, "τ1"), (12, 22, "τ3")],  # τ3/J2 termina em d=22
            ],
        )


def job(tarefa, numero, prioridade, deadline, restante):
    """Um job na fila de prontos de um passo."""
    return {
        "tarefa": tarefa, "numero": numero, "prioridade": prioridade,
        "deadline": deadline, "restante": restante,
    }


def passo_em(resultado, t):
    """O passo (retrato do escalonador) do instante t."""
    return next(passo for passo in resultado["passos"] if passo["instante"] == t)


class TestPassos(unittest.TestCase):
    """O retrato do escalonador em cada instante em que o laço parou."""

    def test_um_passo_por_instante(self):
        resultado = simular(SLIDES, "edf")
        self.assertEqual(
            [passo["instante"] for passo in resultado["passos"]],
            [0, 1, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19, 21],
        )

    def test_slides_edf_em_t0(self):
        passo = passo_em(simular(SLIDES, "edf"), 0)
        self.assertEqual(
            passo["eventos"],
            [(0, "liberação", "τ1", 1), (0, "liberação", "τ2", 1), (0, "início", "τ1", 1)],
        )
        # EDF: a prioridade é o deadline absoluto.
        self.assertEqual(passo["prontos"], [job("τ1", 1, 3, 3, 1), job("τ2", 1, 7, 7, 3)])
        self.assertEqual(passo["processadores"], [("τ1", 1)])

    def test_slides_edf_em_t3_preempcao(self):
        passo = passo_em(simular(SLIDES, "edf"), 3)
        self.assertEqual(
            passo["eventos"],
            [(3, "liberação", "τ1", 2), (3, "preempção", "τ2", 1), (3, "início", "τ1", 2)],
        )
        # τ2/J1 rodou de 1 a 3: falta 1.
        self.assertEqual(passo["prontos"], [job("τ1", 2, 6, 6, 1), job("τ2", 1, 7, 7, 1)])
        self.assertEqual(passo["processadores"], [("τ1", 2)])

    def test_slides_edf_em_t5_processador_ocioso(self):
        passo = passo_em(simular(SLIDES, "edf"), 5)
        self.assertEqual(passo["eventos"], [(5, "fim", "τ2", 1)])
        self.assertEqual(passo["prontos"], [])
        self.assertEqual(passo["processadores"], [None])

    def test_parada_no_horizonte_nao_escolhe_nem_aloca(self):
        passo = passo_em(simular(SLIDES, "edf"), 21)
        self.assertEqual(passo, {"instante": 21, "eventos": [], "prontos": [], "processadores": []})

    def test_comparacao_em_t5_rm_preempta_e_edf_nao(self):
        cenario = {"tasks": [{"name": "τ1", "C": 2, "T": 5}, {"name": "τ2", "C": 4, "T": 7}]}

        rm = passo_em(simular(cenario, "rm"), 5)
        # RM: a prioridade é o período; τ2/J1 rodou de 2 a 5 e falta 1.
        self.assertEqual(rm["prontos"], [job("τ1", 2, 5, 10, 2), job("τ2", 1, 7, 7, 1)])
        self.assertEqual(rm["processadores"], [("τ1", 2)])

        edf = passo_em(simular(cenario, "edf"), 5)
        self.assertEqual(edf["prontos"], [job("τ2", 1, 7, 7, 1), job("τ1", 2, 10, 10, 2)])
        self.assertEqual(edf["processadores"], [("τ2", 1)])

    def test_dois_processadores_um_job_em_cada(self):
        cenario = {
            "processors": 2, "horizon": 9,
            "tasks": [{"name": "τ1", "C": 2, "T": 3}, {"name": "τ2", "C": 2, "T": 3}],
        }
        passo = passo_em(simular(cenario, "edf"), 2)
        self.assertEqual(passo["eventos"], [(2, "fim", "τ1", 1), (2, "fim", "τ2", 1)])
        self.assertEqual(passo["processadores"], [None, None])
        self.assertEqual(passo_em(simular(cenario, "edf"), 3)["processadores"], [("τ1", 2), ("τ2", 2)])


class TestVisualizacaoHtml(unittest.TestCase):
    """--html grava um HTML com EDF e RM lado a lado; os dados são os de simular()."""

    PASTA = os.path.dirname(os.path.abspath(__file__))
    INICIO_DADOS = '<script type="application/json" id="dados">'

    def gerar(self, conteudo, *argumentos):
        """Roda `simulador.py <cenario> --html <saida>` numa pasta temporária.

        Devolve o processo e o texto do HTML (None se o arquivo não foi criado).
        """
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, "cenario.json")
            with open(caminho, "w", encoding="utf-8") as arquivo:
                arquivo.write(conteudo)
            saida = os.path.join(pasta, "saida.html")
            argumentos = argumentos or ("--html", saida)
            processo = subprocess.run(
                [sys.executable, "simulador.py", caminho, *argumentos],
                capture_output=True, text=True, cwd=self.PASTA,
            )
            html = None
            if os.path.exists(saida):
                with open(saida, encoding="utf-8") as arquivo:
                    html = arquivo.read()
            return processo, saida, html

    def dados(self, html):
        """O JSON embutido no bloco de dados do HTML."""
        inicio = html.index(self.INICIO_DADOS) + len(self.INICIO_DADOS)
        return json.loads(html[inicio:html.index("</script>", inicio)])

    def test_grava_o_html_com_os_dados_de_simular(self):
        cenario = {"tasks": [{"name": "τ1", "C": 2, "T": 5}, {"name": "τ2", "C": 4, "T": 7}]}
        processo, saida, html = self.gerar(json.dumps(cenario))

        self.assertEqual(processo.returncode, 0, processo.stderr)
        self.assertIn(saida, processo.stdout)
        dados = self.dados(html)
        self.assertEqual(dados["cenario"], cenario)
        self.assertEqual(list(dados["resultados"]), ["edf", "rm"])
        for algoritmo in ("edf", "rm"):
            with self.subTest(algoritmo=algoritmo):
                # Tuplas viram listas no JSON: compara com o resultado já em JSON.
                esperado = json.loads(json.dumps(simular(cenario, algoritmo)))
                self.assertEqual(dados["resultados"][algoritmo], esperado)
        # Calculado à mão: em t=5, o RM dá a CPU a τ1/J2 e o EDF mantém τ2/J1.
        no_t5 = {
            algoritmo: next(p for p in dados["resultados"][algoritmo]["passos"] if p["instante"] == 5)
            for algoritmo in ("edf", "rm")
        }
        self.assertEqual(no_t5["rm"]["processadores"], [["τ1", 2]])
        self.assertEqual(no_t5["edf"]["processadores"], [["τ2", 1]])

    def test_nome_com_fechamento_de_script_nao_quebra_o_html(self):
        nome = "</script><b>&"
        processo, _, html = self.gerar(json.dumps({"tasks": [{"name": nome, "C": 1, "T": 2}]}))

        self.assertEqual(processo.returncode, 0, processo.stderr)
        self.assertEqual(html.count("</script>"), html.count("<script"))
        self.assertEqual(self.dados(html)["cenario"]["tasks"][0]["name"], nome)

    def test_cenario_invalido_nao_cria_o_arquivo(self):
        processo, _, html = self.gerar('{"tasks": []}')

        self.assertEqual(processo.returncode, 1)
        self.assertNotIn("Traceback", processo.stderr)
        self.assertIn("erro: 'tasks' deve ser uma lista", processo.stderr)
        self.assertIsNone(html)

    def test_argumentos_errados_mostram_o_uso(self):
        for argumentos in (("--html",), ("edf", "--html", "x.html"), ("--htm", "x.html")):
            with self.subTest(argumentos=argumentos):
                processo, _, _ = self.gerar('{"tasks": [{"name": "τ1", "C": 1, "T": 3}]}', *argumentos)
                self.assertEqual(processo.returncode, 1)
                self.assertIn("uso:", processo.stdout + processo.stderr)
                self.assertIn("--html", processo.stdout + processo.stderr)

    def test_caminho_impossivel_de_gravar(self):
        processo, _, _ = self.gerar(
            '{"tasks": [{"name": "τ1", "C": 1, "T": 3}]}',
            "--html", os.path.join(self.PASTA, "pasta-que-nao-existe", "saida.html"),
        )
        self.assertEqual(processo.returncode, 1)
        self.assertNotIn("Traceback", processo.stderr)
        self.assertIn("não foi possível gravar", processo.stderr)


if __name__ == "__main__":
    unittest.main()
