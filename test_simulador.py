"""Testes do simulador: chamam só simular(cenario, algoritmo) e conferem o resultado.

Os valores esperados foram calculados à mão, unidade por unidade de tempo.
"""

import unittest

from simulador import simular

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
        # Ainda não prova nada: a detecção de perdas chega na issue #3.
        self.assertEqual(resumo["perdas"], [])


if __name__ == "__main__":
    unittest.main()
