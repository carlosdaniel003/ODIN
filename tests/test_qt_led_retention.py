import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from src.infra.production_log_repository import ProductionLogRepository
from src.infra.result_repository import ResultRepository


class RetentionTests(unittest.TestCase):
    def test_log_rotation_1000_and_ten_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ProductionLogRepository(Path(tmp) / "log_producao.txt")
            self.assertEqual(1000, repo.MAX_REGISTROS_POR_ARQUIVO)
            self.assertEqual(10, repo.MAX_ARQUIVOS_LOG)
            # Seed nine archives and one full current file without 10,000 writes.
            for i in range(9):
                repo.log_file.with_name(f"log_producao_20260101_00000{i}.txt").write_text(
                    "Configuração de LED: TESTE\nStatus: OK\n", encoding="utf-8")
            repo.log_file.write_text("Configuração de LED: TESTE\nStatus: OK\n" * 1000,
                                     encoding="utf-8")
            repo = ProductionLogRepository(repo.log_file)
            repo.registrar_inspecao("NOVO", "NG", 1001, 1000, 1, ["LED_001"])
            self.assertEqual(10, len(repo._listar_arquivos_log()))
            self.assertEqual(1, repo._contar_registros(repo.log_file))
            self.assertEqual("NOVO", repo.obter_ultimas_inspecoes()[-1]["configuracao"])

    def test_ng_retention_keeps_200_and_preserves_unrelated_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            base = datetime(2026, 1, 1)
            for i in range(200):
                stamp = (base + timedelta(seconds=i)).strftime("%Y%m%d_%H%M%S_%f")
                (folder / f"ng_{stamp}_producao_f2_TESTE.jpg").write_bytes(b"old")
            unrelated = folder / "ng_manual.jpg"
            unrelated.write_bytes(b"manual")
            before = sorted(folder.glob("ng_2*.jpg"))
            repo = ResultRepository(folder)
            frame = np.zeros((80,80,3), dtype=np.uint8)
            led = SimpleNamespace(id="LED_001", status="APAGADO", centro_x=40, centro_y=40, raio=8)
            try:
                with patch("src.infra.result_repository.cv2.imencode", return_value=(False, None)):
                    repo.salvar_foto_ng_assincrona(frame, [led], True, momento=base+timedelta(seconds=200))
                    repo._fila_fotos_ng.join()
                self.assertEqual(before, sorted(folder.glob("ng_2*.jpg")))
                repo.salvar_foto_ng_assincrona(frame, [led], False)
                repo.salvar_foto_ng_assincrona(frame, [SimpleNamespace(status="ACESO")], True)
                repo._fila_fotos_ng.join()
                self.assertEqual(before, sorted(folder.glob("ng_2*.jpg")))
                result = repo.salvar_foto_ng_assincrona(frame, [led], True, momento=base+timedelta(seconds=201))
                repo._fila_fotos_ng.join()
                self.assertEqual(200, len(list(folder.glob("ng_2*.jpg"))))
                self.assertFalse(before[0].exists())
                self.assertTrue(before[1].exists())
                self.assertTrue(result.caminho_resultado_imagem.exists())
                self.assertEqual(b"manual", unrelated.read_bytes())
                self.assertIsNone(repo.ultimo_erro_salvamento_ng)
                self.assertEqual([], list(folder.glob("*.tmp")))
            finally:
                repo._fila_fotos_ng.join()
                self.assertTrue(repo.close_when_idle())


if __name__ == "__main__":
    unittest.main()
