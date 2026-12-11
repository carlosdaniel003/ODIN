"""Qt engineering adapter to the existing F2 calibration persistence contracts.

No camera ownership, tracker, classifier or production scheduler.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np

from src.core.roi_geometry import pontos_segmento, roi_dentro_imagem
from src.infra.image_io import carregar_imagem_opencv, salvar_imagem_opencv
from src.models.led_selection import LedSelection
from src.platform.f2_board_presence_references import (
    F2_BOARD_REF_SLOTS, definir_referencia_presenca_projeto,
    obter_referencias_presenca_projeto,
)
from src.platform.f2_board_shape_editor import (
    F2_BOARD_SHAPE_ALLOWED_SLOTS, definir_contorno_placa_projeto,
    obter_contorno_placa_projeto,
)
from src.platform.f2_object_tracking_visual_overlay import (
    transformar_pontos_rastreamento_f2, transformar_rois_para_frame_atual_f2,
)
from src.platform.f2_tracking_orientation_references import (
    F2_ORIENTATION_SLOTS, definir_referencia_orientacao_projeto,
    obter_referencias_orientacao_projeto, referencia_orientacao_calibrada,
    matriz_orientacao_np, matriz_nominal_contorno_f2,
)
from src.platform.f2_tracking_orientation_vertex_editor import (
    F2_ORIENTATION_BOARD_POINTS_KEY, instalar_preservacao_pontos_orientacao_f2,
)
from src.platform.freeform_segment_roi import criar_segmento_livre_por_pontos
from src.ui.qt.engineering import resolution_of


def now():
    return datetime.now(timezone.utc).isoformat()


def points_of(roi):
    return np.asarray(pontos_segmento(roi), dtype=np.float32).reshape(-1, 2)


class F2Calibration:
    def __init__(self, session):
        self.session = session
        self.repository = session.repository
        instalar_preservacao_pontos_orientacao_f2()

    def context(self, *, require_clean=True):
        name = self.session.draft.name
        cfg = self.repository.carregar_configuracao_estrita()
        if not name or name not in cfg.get("led_projects", {}):
            raise ValueError("Salve ou carregue um projeto antes da calibração F2.")
        saved = self.session.read_project(name)
        if require_clean and saved.resolution is None:
            raise ValueError("Conecte a câmera para definir a resolução automaticamente, ou capture/carregue a primeira foto de presença.")
        if require_clean and self.session._signature(saved) != self.session._signature(self.session.draft):
            raise ValueError("Salve as alterações de ROIs antes de calibrar o F2.")
        return cfg, name, saved

    def entries(self, *, require_clean=True):
        cfg, name, _ = self.context(require_clean=require_clean)
        return {**obter_referencias_presenca_projeto(cfg, name),
                **obter_referencias_orientacao_projeto(cfg, name)}

    def shape(self, *, require_clean=True):
        cfg, name, saved = self.context(require_clean=require_clean)
        shape = obter_contorno_placa_projeto(cfg, name)
        size = shape["base_resolution"]
        if (size["width"], size["height"]) != saved.resolution or len(shape["rois"]) != 1:
            return None, None
        roi = LedSelection.from_dict(shape["rois"][0])
        if not roi or not roi.eh_segmento_livre:
            return None, None
        if not roi_dentro_imagem(roi, *saved.resolution):
            raise ValueError("Contorno canônico fora da resolução mestre.")
        return roi, shape["updated_at"]

    def validate_image(self, frame):
        _, _, saved = self.context()
        if frame is None or not getattr(frame, "size", 0):
            raise ValueError("Nenhuma imagem válida.")
        if resolution_of(frame) != saved.resolution:
            raise ValueError(f"Imagem incompatível com a resolução mestre {saved.resolution}.")
        return saved.resolution

    def load(self, slot):
        entry = self.entries().get(slot, {})
        path = entry.get("image_path")
        if not path:
            raise ValueError("Nenhuma foto cadastrada neste slot.")
        frame = carregar_imagem_opencv(path)
        self.validate_image(frame)
        return frame

    def save_photo(self, slot, frame):
        if slot not in (*F2_BOARD_REF_SLOTS, *F2_ORIENTATION_SLOTS):
            raise ValueError("Slot F2 inválido.")
        # Explicit first presence photo is also a valid offline source.
        if slot in F2_BOARD_REF_SLOTS and self.session.draft.resolution is None:
            self.session.ensure_master_resolution(frame)
        width, height = self.validate_image(frame)
        cfg, name, _ = self.context()
        directory = self.repository.config_file.parent / "f2_qt_references"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{slot}_{uuid4().hex}.png"
        entry = {"image_path": str(path), "width": width, "height": height, "updated_at": now()}
        if slot in F2_ORIENTATION_SLOTS:
            shape, stamp = self.shape()
            if shape is None or not stamp:
                raise ValueError("Desenhe o contorno canônico da placa primeiro.")
            entry.update(canonical_to_reference=matriz_nominal_contorno_f2(shape, slot).tolist(),
                         calibrated=False, base_shape_updated_at=stamp)
            updated = definir_referencia_orientacao_projeto(cfg, name, slot, entry)
        else:
            updated = definir_referencia_presenca_projeto(cfg, name, slot, entry)
        try:
            if not salvar_imagem_opencv(path, frame):
                raise OSError("Falha ao salvar fotografia.")
            self.repository.escrever_configuracao_atomica(updated)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return entry

    def remove_photo(self, slot):
        cfg, name, _ = self.context()
        if slot in F2_ORIENTATION_SLOTS:
            updated = definir_referencia_orientacao_projeto(cfg, name, slot, None)
        elif slot in F2_BOARD_REF_SLOTS:
            updated = definir_referencia_presenca_projeto(cfg, name, slot, None)
        else:
            raise ValueError("Slot F2 inválido.")
        self.repository.escrever_configuracao_atomica(updated)

    def save_shape(self, slot, points, expected_path):
        cfg, name, saved = self.context()
        if slot not in F2_BOARD_SHAPE_ALLOWED_SLOTS:
            raise ValueError("Use a fotografia canônica de placa acesa ou apagada.")
        current = obter_referencias_presenca_projeto(cfg, name)[slot]
        if not expected_path or current.get("image_path") != expected_path:
            raise ValueError("Carregue a foto canônica salva antes de desenhar.")
        roi = criar_segmento_livre_por_pontos(points, "F2_BOARD_SHAPE")
        if not roi_dentro_imagem(roi, *saved.resolution):
            raise ValueError("Contorno fora da imagem.")
        width, height = saved.resolution
        updated = definir_contorno_placa_projeto(cfg, name, [roi.com_normalizacao(width, height).to_dict()],
                                                width, height)
        self.repository.escrever_configuracao_atomica(updated)
        # O timestamp novo invalida as calibrações angulares antigas pelo contrato existente.
        return roi

    def orientation(self, slot, *, require_clean=True):
        shape, stamp = self.shape(require_clean=require_clean)
        if shape is None or not stamp:
            raise ValueError("Contorno canônico não cadastrado.")
        entry = self.entries(require_clean=require_clean).get(slot, {})
        if not entry or slot not in F2_ORIENTATION_SLOTS:
            raise ValueError("Salve primeiro a foto da orientação.")
        calibrated = referencia_orientacao_calibrada(entry, stamp)
        matrix = matriz_orientacao_np(entry) if calibrated else matriz_nominal_contorno_f2(shape, slot)
        points = transformar_pontos_rastreamento_f2(points_of(shape), matrix)
        local = entry.get(F2_ORIENTATION_BOARD_POINTS_KEY) if calibrated else None
        if local is not None and np.asarray(local).shape == points.shape:
            points = np.asarray(local, dtype=np.float32)
        return matrix, points, stamp

    def preview_orientation(self, matrix, points, *, saved=None):
        # The editor passes its immutable session geometry to avoid config I/O
        # at mouse-move frequency. Persistence always reloads/validates context.
        if saved is None:
            _, _, saved = self.context()
        board = criar_segmento_livre_por_pontos(points, "F2_BOARD_SHAPE")
        leds = transformar_rois_para_frame_atual_f2(saved.rois, matrix, *saved.resolution)
        return [board, *leds]

    def save_orientation(self, slot, matrix, points, expected_path, expected_stamp):
        cfg, name, saved = self.context()
        shape, stamp = self.shape()
        if shape is None or stamp != expected_stamp:
            raise ValueError("Contorno base alterado. Reabra a calibração.")
        entry = obter_referencias_orientacao_projeto(cfg, name).get(slot, {})
        if not expected_path or entry.get("image_path") != expected_path:
            raise ValueError("Foto alterada. Reabra a calibração.")
        matrix = np.asarray(matrix, dtype=np.float32).reshape(2, 3)
        points = np.asarray(points, dtype=np.float32)
        if not np.all(np.isfinite(matrix)) or not np.all(np.isfinite(points)):
            raise ValueError("Geometria inválida.")
        if points.shape != points_of(shape).shape or np.linalg.det(matrix[:, :2]) <= 1e-6:
            raise ValueError("Transformação ou quantidade de vértices incompatível.")
        width, height = saved.resolution
        if np.any(points < 0) or np.any(points[:, 0] >= width) or np.any(points[:, 1] >= height):
            raise ValueError("Vértice do contorno fora da imagem.")
        rois = self.preview_orientation(matrix, points, saved=saved)
        if len(rois) != len(saved.rois) + 1 or any(not roi_dentro_imagem(roi, *saved.resolution) for roi in rois):
            raise ValueError("Contorno ou máscara fora dos limites da foto.")
        entry.update(canonical_to_reference=matrix.tolist(), calibrated=True,
                     base_shape_updated_at=stamp, updated_at=now())
        entry[F2_ORIENTATION_BOARD_POINTS_KEY] = points.tolist()
        self.repository.escrever_configuracao_atomica(
            definir_referencia_orientacao_projeto(cfg, name, slot, entry))
