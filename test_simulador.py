"""Testes: python3 -m unittest"""
import unittest

from simulador import simular

SLIDES = [{"name": "τ1", "C": 1, "T": 3}, {"name": "τ2", "C": 3, "T": 7}]


class TestSimulador(unittest.TestCase):
    def test_edf_um_processador(self):
        log, gantt = simular(SLIDES, 1, "edf", 21)
        self.assertEqual(gantt, ["ABBAB.ABBAB.A.BABBA.."])
        self.assertNotIn("perda", "\n".join(log))

    def test_rm_perde_deadline_onde_edf_nao_perde(self):
        tarefas = [{"name": "τ1", "C": 2, "T": 5}, {"name": "τ2", "C": 4, "T": 7}]
        log_rm, _ = simular(tarefas, 1, "rm", 35)
        log_edf, _ = simular(tarefas, 1, "edf", 35)
        self.assertIn("t=7 perda de deadline τ2/J1", log_rm)
        self.assertNotIn("perda", "\n".join(log_edf))

    def test_dois_processadores(self):
        tarefas = [{"name": "τ1", "C": 2, "T": 10}, {"name": "τ2", "C": 2, "T": 10},
                   {"name": "τ3", "C": 10, "T": 11}]
        log, gantt = simular(tarefas, 2, "edf", 22)
        self.assertEqual(gantt, ["AACCCCCCCCCCBB......AA", "BB........AACCCCCCCCCC"])
        self.assertIn("t=11 perda de deadline τ3/J1", log)

    def test_tempo_salta_de_evento_em_evento(self):
        # τ:(1, 100) com horizonte 100: só há eventos em t=0 e t=1, nada mais.
        log, _ = simular([{"name": "τ", "C": 1, "T": 100}], 1, "edf", 100)
        self.assertEqual(log, ["t=0 liberação τ/J1", "t=1 fim τ/J1"])


if __name__ == "__main__":
    unittest.main()
