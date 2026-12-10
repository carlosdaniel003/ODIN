"""Engineering session: read existing LED projects, edit a draft, inspect snapshots.

No production scheduler, no persistence writes and no alternate classifier.
"""
from __future__ import annotations

from dataclasses import dataclass

from src.core.operation_engine import OperationEngine
from src.core.roi_geometry import roi_dentro_imagem
from src.core.visual_renderer import criar_pacote_renderizacoes_visuais
from src.infra.config_repository import ConfigRepository
from src.models.led_selection import LedSelection
from src.platform.led_project_repository import instalar_repositorio_projetos_led
from src.platform.reference_project_sets import agregar_features_referencias
from src.platform.reference_project_store import obter_referencias_ativas, TIPOS_REFERENCIA


def resolution_of(frame):
    return (int(frame.shape[1]), int(frame.shape[0]))


def validate_geometry(rois, resolution):
    width, height = resolution
    if any(not roi_dentro_imagem(roi, width, height) for roi in rois):
        raise ValueError("Há ROI fora dos limites da imagem.")
    if len({roi.id for roi in rois}) != len(rois):
        raise ValueError("Há identificadores de LED repetidos.")


@dataclass
class ProjectDraft:
    name: str
    resolution: tuple[int, int] | None
    rois: list[LedSelection]
    references: dict

    def validate_frame(self, frame):
        if frame is None:
            raise ValueError("Carregue uma imagem ou selecione uma câmera.")
        size = resolution_of(frame)
        if self.resolution is not None and self.resolution != size:
            raise ValueError(
                f"Resolução incompatível: projeto {self.resolution[0]} × {self.resolution[1]}, "
                f"imagem {size[0]} × {size[1]}. Não será feito redimensionamento das ROIs."
            )
        if self.rois and self.resolution is None:
            raise ValueError("Projeto com ROIs sem resolução mestre comprovada.")
        validate_geometry(self.rois, size)
        return size


class EngineeringSession:
    def __init__(self, repository=None):
        instalar_repositorio_projetos_led()
        self.repository = repository if repository is not None else ConfigRepository()
        self.draft = ProjectDraft("", None, [], {})

    def projects(self):
        return self.repository.listar_projetos_led()

    def read_project(self, name):
        if name not in self.projects():
            raise ValueError("Projeto LED não encontrado.")
        resolution = self.repository.obter_resolucao_mestra_projeto_led(name)
        rois = self.repository.carregar_leds_fixos(name)
        cfg = self.repository.carregar_configuracao_existente_sem_alerta()
        references = {kind: obter_referencias_ativas(cfg, name, kind)
                      for kind in TIPOS_REFERENCIA}
        return ProjectDraft(name, resolution, rois, references)

    def use_project(self, draft):
        self.draft = draft

    def apply_rois(self, rois, resolution):
        if self.draft.resolution is not None and self.draft.resolution != resolution:
            raise ValueError("A resolução do rascunho não corresponde à do projeto.")
        validate_geometry(rois, resolution)
        self.draft.rois = [roi.com_normalizacao(*resolution) for roi in rois]
        self.draft.resolution = resolution

    def analysis_inputs(self, frame):
        size = self.draft.validate_frame(frame)
        if not self.draft.rois:
            raise ValueError("Selecione ao menos um LED.")
        on = agregar_features_referencias(self.draft.references.get("on", []))
        off = agregar_features_referencias(self.draft.references.get("off", []))
        if on is None or off is None:
            raise ValueError("Carregue um projeto com referências ACESO e APAGADO.")
        rois = [LedSelection.from_dict(roi.to_dict()) for roi in self.draft.rois]
        return rois, size, on, off, bool(self.draft.references.get("low_light"))


def analyze_snapshot(frame, inputs):
    rois, size, on, off, low_light = inputs
    engine = OperationEngine()
    engine.prepare(on, off, rois, *size)
    engine.definir_diagnostico_pouca_luz_habilitado(low_light)
    result = engine.analyze(frame)
    # O engine já usa a máscara poligonal; preservar também a geometria na
    # apresentação do resultado, sem alterar a decisão ou o frame original.
    for roi, item in zip(rois, result.results):
        if roi.pontos_segmento_livre:
            item.pontos_segmento_livre = list(roi.pontos_segmento_livre)
    return result, criar_pacote_renderizacoes_visuais(frame, result.results)
