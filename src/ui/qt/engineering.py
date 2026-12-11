"""Engineering session: read existing LED projects, edit a draft, inspect snapshots.

No production scheduler or alternate classifier. Explicit writes reuse repositories.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import cv2

from src.core.feature_extractor import extrair_features_selecao
from src.infra.image_io import salvar_imagem_opencv, carregar_imagem_opencv
from src.platform.led_project_preview_store import definir_preview_projeto_led

from src.core.operation_engine import OperationEngine
from src.core.f2_shift_counter import DEFAULT_SHIFT_STARTS, normalize_shift_starts
from src.core.roi_geometry import roi_dentro_imagem
from src.core.visual_renderer import criar_pacote_renderizacoes_visuais
from src.infra.config_repository import ConfigRepository
from src.models.led_selection import LedSelection
from src.platform.led_project_repository import instalar_repositorio_projetos_led, normalizar_nome_projeto_led
from src.platform.camera_advanced_config import instalar_normalizacao_config_repository
from src.platform.f2_automatic_analysis import F2_AUTO_SETTING_KEY, carregar_analise_automatica_f2
from src.platform.f2_object_tracking import F2_OBJECT_TRACKING_SETTING_KEY, carregar_rastreamento_automatico_f2
from src.platform.f2_board_presence_references import (
    F2_BOARD_PRESENCE_KEY, normalizar_referencias_presenca,
)
from src.platform.f2_board_shape_editor import (
    F2_BOARD_SHAPE_KEY, obter_contorno_placa_projeto,
)
from src.platform.f2_tracking_orientation_references import (
    F2_TRACKING_ORIENTATION_KEY, normalizar_referencias_orientacao,
)
from src.platform.reference_project_sets import agregar_features_referencias
from src.platform.reference_capture import recortar_referencia_roi
from src.platform.reference_project_store import (
    obter_referencias_ativas, TIPOS_REFERENCIA, salvar_amostra_referencia,
    sincronizar_espelho_legado, escrever_configuracao, remover_amostra_referencia, mover_escopo_referencia,
)


def _has_advanced_project_metadata(raw):
    """Aceita somente os defaults vazios dos schemas F2 conhecidos.

    Compara o valor bruto: normalizar dados inválidos antes da comparação
    poderia ocultar uma calibração parcial ou metadados desconhecidos.
    """
    basic = {"name", "fixed_leds", "updated_at", "references", "master_resolution"}
    empty = {
        F2_BOARD_PRESENCE_KEY: normalizar_referencias_presenca({}),
        F2_BOARD_SHAPE_KEY: obter_contorno_placa_projeto({}, None),
        F2_TRACKING_ORIENTATION_KEY: normalizar_referencias_orientacao({}),
    }
    for key, value in raw.items():
        if key in basic:
            continue
        if key in empty and (value is None or value == {} or value == empty[key]):
            continue
        # Campos desconhecidos não pertencem ao editor comum.
        return True
    return False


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
        instalar_normalizacao_config_repository()
        self.repository = repository if repository is not None else ConfigRepository()
        self.draft = ProjectDraft("", None, [], {})
        self._loaded_geometry = None

    def projects(self):
        return self.repository.listar_projetos_led()

    def read_project(self, name):
        self._strict_config()
        if name not in self.projects():
            raise ValueError("Projeto LED não encontrado.")
        resolution = self.repository.obter_resolucao_mestra_projeto_led(name)
        rois = self.repository.carregar_leds_fixos(name)
        cfg = self.repository.carregar_configuracao_existente_sem_alerta()
        references = {kind: obter_referencias_ativas(cfg, name, kind)
                      for kind in TIPOS_REFERENCIA}
        return ProjectDraft(name, resolution, rois, references)

    @staticmethod
    def _signature(draft):
        return (draft.resolution, [roi.to_dict() for roi in draft.rois])

    def use_project(self, draft):
        self.draft = draft
        self._loaded_geometry = self._signature(draft) if draft.name else None

    def restore_active_project(self):
        self._strict_config()
        name = self.repository.obter_projeto_led_ativo()
        if name:
            self.use_project(self.read_project(name))
        return self.draft

    def activate_project(self, draft):
        cfg = self._strict_config()
        if not self._raw_project(cfg, draft.name):
            raise ValueError("Projeto LED não encontrado.")
        if self._signature(self.read_project(draft.name)) != self._signature(draft):
            raise ValueError("Projeto alterado desde a seleção. Recarregue.")
        if cfg.get("settings", {}).get("active_led_project") != draft.name:
            if not self.repository.definir_projeto_led_ativo(draft.name, sincronizar_referencias=True):
                raise ValueError("Não foi possível registrar o projeto ativo.")
        self.use_project(self.read_project(draft.name))
        return self.draft

    def _strict_config(self):
        return self.repository.carregar_configuracao_estrita()

    def _raw_project(self, cfg, name):
        projects = cfg.get("led_projects", {})
        if not isinstance(projects, dict):
            raise ValueError("Biblioteca de projetos inválida.")
        for key, entry in projects.items():
            if isinstance(entry, dict) and normalizar_nome_projeto_led(entry.get("name", key)) == name:
                return entry
        return {}

    def ensure_master_resolution(self, frame):
        """Initialize an uncalibrated saved project from an actual image, once.

        Never guess the coordinate system of existing legacy geometry or
        overwrite a resolution. Publish only the missing metadata field.
        """
        if frame is None or not getattr(frame, "size", 0):
            raise ValueError("Aguardando uma imagem válida para definir a resolução mestre.")
        size = resolution_of(frame)
        draft = self.draft
        if not draft.name:
            return size
        if draft.resolution is not None:
            return draft.validate_frame(frame)
        cfg = self._strict_config()
        raw = self._raw_project(cfg, draft.name)
        if not raw:
            raise ValueError("Carregue um projeto salvo.")
        saved = self.read_project(draft.name)
        if self._signature(saved) != self._loaded_geometry or self._signature(draft) != self._loaded_geometry:
            raise ValueError("O projeto foi alterado. Recarregue antes de definir a resolução.")
        if saved.resolution is not None:
            raise ValueError("O projeto já possui resolução mestre. Recarregue o projeto.")
        if raw.get("master_resolution") is not None or raw.get("fixed_leds") or draft.rois or _has_advanced_project_metadata(raw):
            raise ValueError("Projeto com geometria ou calibração sem resolução comprovada. Revise a origem antes de cadastrar uma nova base.")
        raw["master_resolution"] = {"width": size[0], "height": size[1]}
        raw["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.repository.escrever_configuracao_atomica(cfg)
        # Update the loaded baseline only after successful publication.
        draft.resolution = size
        self._loaded_geometry = self._signature(draft)
        return size

    def create_project(self, name):
        """Explicitly create an empty LED project via the canonical repository."""
        name = normalizar_nome_projeto_led(name)
        if not name:
            raise ValueError("Informe o nome do projeto.")
        self._strict_config()
        if name in self.projects():
            raise ValueError("Já existe um projeto com esse nome.")
        if not self.repository.adicionar_projeto_led(name):
            raise ValueError("Não foi possível criar o projeto.")
        return self.read_project(name)

    def save_project_rois(self, rois, resolution):
        """Save an explicit editor transaction to the loaded project."""
        if not self.draft.name:
            raise ValueError("Crie ou carregue um projeto antes de salvar os LEDs.")
        if self.draft.resolution is not None and self.draft.resolution != resolution:
            raise ValueError("A resolução das máscaras não corresponde à do projeto.")
        return self.save_project(self.draft.name, editor_geometry=(rois, resolution))

    def save_project(self, name, *, new=False, editor_geometry=None):
        """Grava somente após ação explícita, sem sobrescrever calibrações avançadas."""
        name = normalizar_nome_projeto_led(name)
        if not name:
            raise ValueError("Informe o nome do projeto.")
        rois, resolution = editor_geometry if editor_geometry is not None else (self.draft.rois, self.draft.resolution)
        if not rois or resolution is None:
            raise ValueError("Selecione ao menos uma ROI em uma imagem válida.")
        validate_geometry(rois, resolution)
        cfg = self._strict_config()
        exists = name in self.projects()
        if new:
            if exists:
                raise ValueError("Já existe um projeto com esse nome.")
        elif not exists or name != self.draft.name:
            raise ValueError("Use Salvar como novo para criar outro projeto.")
        else:
            stored = self.read_project(name)
            if self._signature(stored) != self._loaded_geometry:
                raise ValueError("O projeto foi alterado desde a leitura. Recarregue antes de salvar.")
            if stored.resolution and stored.resolution != resolution:
                raise ValueError("Não é permitido alterar a resolução mestre neste editor.")
            raw = self._raw_project(cfg, name)
            if editor_geometry is not None and stored.resolution == resolution:
                # Contour and orientation matrices describe the board, not the
                # masks. The canonical repository preserves these fields.
                known_f2 = {F2_BOARD_PRESENCE_KEY, F2_BOARD_SHAPE_KEY, F2_TRACKING_ORIENTATION_KEY}
                raw = {key: value for key, value in raw.items() if key not in known_f2}
            if _has_advanced_project_metadata(raw):
                raise ValueError("Projeto com metadados avançados não suportados por este editor.")
        self.repository.salvar_leds_fixos(rois, *resolution,
                                         projeto=name, sincronizar_referencias=True)
        self.use_project(self.read_project(name))
        return self.draft

    def move_project(self, name, delta):
        self._strict_config()
        names = self.projects()
        if name not in names:
            raise ValueError("Projeto não encontrado.")
        old = names.index(name)
        new = old + int(delta)
        if 0 <= new < len(names):
            names[old], names[new] = names[new], names[old]
            if not self.repository.reordenar_projetos_led(names):
                raise ValueError("Não foi possível reordenar os projetos.")

    def rename_project(self, old, name):
        name = normalizar_nome_projeto_led(name)
        cfg = self._strict_config()
        raw = self._raw_project(cfg, old)
        if not name or not raw:
            raise ValueError("Nome ou projeto inválido.")
        if name == old:
            return name
        if _has_advanced_project_metadata(raw) or old in cfg.get("led_project_previews", {}):
            raise ValueError("Projeto com calibração ou preview legado. Renomeie pelo runtime atual.")
        if self.draft.name == old and self._signature(self.draft) != self._loaded_geometry:
            raise ValueError("Salve o rascunho antes de renomear.")
        if not self.repository.renomear_projeto_led(old, name):
            raise ValueError("Nome em uso ou falha ao renomear.")
        if self.draft.name == old:
            self.use_project(self.read_project(name))
        return name

    def save_project_preview(self, frame):
        if frame is None or not getattr(frame, "size", 0):
            raise ValueError("Nenhuma fotografia válida.")
        cfg = self._strict_config()
        name = self.draft.name
        if not name or not self._raw_project(cfg, name):
            raise ValueError("Carregue um projeto salvo.")
        saved = self.read_project(name)
        # A foto de apresentação não grava nem recalibra geometria.
        # Quando existe resolução mestre, não apresentar guias incompatíveis.
        saved.validate_frame(frame)
        directory = Path(self.repository.config_file).parent / "led_project_previews"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"preview_qt_{uuid4().hex}.png"
        try:
            if not salvar_imagem_opencv(path, frame):
                raise OSError("Não foi possível gravar a foto.")
            if not definir_preview_projeto_led(self.repository, name, str(path), strict=True):
                raise ValueError("Não foi possível cadastrar a foto.")
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return path

    def capture_reference(self, frame, roi, kind, scope="project", index=None, *, previous_scope=None):
        if kind not in TIPOS_REFERENCIA or scope not in ("project", "global"):
            raise ValueError("Tipo ou escopo de referência inválido.")
        if frame is None or not getattr(frame, "size", 0):
            raise ValueError("Nenhuma fotografia válida.")
        if not roi_dentro_imagem(roi, *resolution_of(frame)):
            raise ValueError("ROI de referência fora da imagem.")
        cfg = self._strict_config()
        name = self.draft.name
        if not name or not self._raw_project(cfg, name):
            raise ValueError("Salve ou carregue um projeto já cadastrado antes de capturar referências.")
        crop = recortar_referencia_roi(frame, roi)
        if crop is None or not crop.size:
            raise ValueError("Não foi possível recortar a referência.")
        identifier = uuid4().hex
        path = Path(self.repository.config_file).parent / f"reference_qt_{identifier}.png"
        source_path = path.with_name(f"reference_source_qt_{identifier}.png")
        sample = {"id": identifier, "image_path": str(path),
                  "source_image_path": str(source_path),
                  "features": extrair_features_selecao(frame, roi).to_dict(),
                  "roi": roi.to_dict()}
        origin = previous_scope if previous_scope is not None else scope
        if origin not in ("project", "global") or (previous_scope is not None and index is None):
            raise ValueError("Escopo de origem inválido.")
        updated = salvar_amostra_referencia(cfg, name, kind, sample, scope=origin, index=index)
        if origin != scope:
            updated = mover_escopo_referencia(updated, name, kind, origin, index)
        active = self.repository.obter_projeto_led_ativo()
        updated = sincronizar_espelho_legado(updated, active)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            ok, encoded = cv2.imencode(".png", crop)
            if not ok:
                raise RuntimeError("Falha ao codificar a referência.")
            path.write_bytes(encoded.tobytes())
            if not salvar_imagem_opencv(source_path, frame):
                raise OSError("Não foi possível preservar a fotografia original.")
            escrever_configuracao(self.repository, updated)
        except Exception:
            path.unlink(missing_ok=True)
            source_path.unlink(missing_ok=True)
            raise
        self.refresh_references()

    def move_reference_scope(self, kind, scope, index):
        cfg = self._strict_config()
        if not self.draft.name or not self._raw_project(cfg, self.draft.name):
            raise ValueError("Selecione um projeto já cadastrado.")
        updated = mover_escopo_referencia(cfg, self.draft.name, kind, scope, index)
        active = self.repository.obter_projeto_led_ativo()
        escrever_configuracao(self.repository, sincronizar_espelho_legado(updated, active))
        self.refresh_references()

    def reference_source(self, kind, scope, index):
        # Legacy crops do not contain the original scene; never pretend they do.
        for entry in self.draft.references.get(kind, []):
            if entry["scope"] == scope and entry["index"] == index:
                sample = entry["sample"]
                path = sample.get("source_image_path")
                if path:
                    frame = carregar_imagem_opencv(path)
                    roi = LedSelection.from_dict(sample.get("roi"))
                    if frame is not None and roi is not None and roi_dentro_imagem(roi, *resolution_of(frame)):
                        return frame, roi
                raise ValueError("Esta referência antiga não possui foto original. Capture ou importe uma nova foto para editar o recorte.")
        raise ValueError("Referência não encontrada.")

    def remove_reference(self, kind, scope, index):
        cfg = self._strict_config()
        if not self.draft.name or not self._raw_project(cfg, self.draft.name):
            raise ValueError("Selecione um projeto já cadastrado.")
        updated, removed = remover_amostra_referencia(cfg, self.draft.name, kind, scope, index)
        if removed is None:
            raise ValueError("Referência não encontrada.")
        active = self.repository.obter_projeto_led_ativo()
        escrever_configuracao(self.repository, sincronizar_espelho_legado(updated, active))
        self.refresh_references()

    def refresh_references(self):
        cfg = self._strict_config()
        self.draft.references = {kind: obter_referencias_ativas(cfg, self.draft.name, kind)
                                 for kind in TIPOS_REFERENCIA}

    def enable_startup_automation(self):
        """Reset only the two F2 preferences at application startup."""
        cfg = self._strict_config()
        settings = cfg.setdefault("settings", {})
        if not isinstance(settings, dict):
            raise ValueError("Configurações do sistema inválidas.")
        keys = (F2_AUTO_SETTING_KEY, F2_OBJECT_TRACKING_SETTING_KEY)
        if all(settings.get(key) is True for key in keys):
            return
        settings.update(dict.fromkeys(keys, True))
        escrever_configuracao(self.repository, cfg)

    def production_settings(self):
        return {
            "automatic": carregar_analise_automatica_f2(self.repository),
            "tracking": carregar_rastreamento_automatico_f2(self.repository),
            "save_results": self.repository.obter_salvar_resultados_analise(),
        }

    def shift_starts(self):
        settings = self._strict_config().get("settings", {})
        return normalize_shift_starts(settings.get("f2_shift_starts", DEFAULT_SHIFT_STARTS))

    def save_production_settings(self, *, automatic, tracking, save_results, shift_starts=None):
        # Preserve the canonical settings keys; publish all three together.
        cfg = self._strict_config()
        settings = cfg.setdefault("settings", {})
        if not isinstance(settings, dict):
            raise ValueError("Configurações do sistema inválidas.")
        settings.update({
            F2_AUTO_SETTING_KEY: bool(automatic),
            F2_OBJECT_TRACKING_SETTING_KEY: bool(tracking),
            "save_analysis_results": bool(save_results),
        })
        if shift_starts is not None:
            settings["f2_shift_starts"] = list(normalize_shift_starts(shift_starts))
        escrever_configuracao(self.repository, cfg)

    def camera_settings(self):
        return self.repository.obter_configuracoes_camera()

    def save_camera_settings(self, updates):
        self._strict_config()
        settings = self.repository.obter_configuracoes_sistema()
        camera = dict(settings["camera"])
        camera.update(updates)
        self.repository.salvar_configuracoes_sistema(
            settings["save_analysis_results"], configuracoes_camera=camera,
        )
        return self.camera_settings()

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
