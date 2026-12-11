"""Host F2 sem widgets, com o dispatch e os mixins canônicos do desktop.

O chamador é proprietário da aquisição, do agendamento e da apresentação.
Nenhum timer, thread ou regra de classificação é criado aqui.
"""
from __future__ import annotations

import time
from pathlib import Path

from src.core.operation_engine import OperationEngine
from src.platform.desktop_profile import DesktopODINApp
from src.platform.desktop_settings import OPERATION_RESULT_DISPLAY_MS
from src.platform.f2_automatic_analysis import F2AutomaticAnalysisMixin
from src.platform.f2_automatic_cycle_guard import F2AutomaticCycleGuardMixin
from src.platform.f2_automatic_presence_cycle_policy import F2AutomaticPresenceCyclePolicyMixin
from src.platform.f2_board_shape_editor import carregar_contorno_placa_leds
from src.platform.f2_board_status_display import F2BoardStatusDisplayMixin
from src.platform.f2_object_tracking import F2ObjectTrackingMixin
from src.platform.f2_object_tracking_visual_overlay import instalar_overlay_visual_rastreamento_f2
from src.platform.f2_object_tracking_runtime_fix import instalar_correcao_runtime_rastreamento_f2
from src.platform.f2_object_tracking_multiview import instalar_banco_multivista_rastreamento_f2
from src.platform.f2_object_tracking_cardinal_rotation_fix import instalar_correcao_rotacao_cardinal_rastreamento_f2
from src.platform.f2_object_tracking_real_orientations import instalar_banco_referencias_reais_orientacao_f2
from src.platform.f2_tracking_presence_status_bridge import instalar_presenca_por_referencias_angulares_f2
from src.platform.f2_object_tracking_hold_reacquire import instalar_reaquisicao_durante_hold_f2
from src.platform.f2_tracking_analysis_rois import instalar_analise_em_rois_rastreadas_f2
from src.platform.f2_tracking_hold_analysis_guard import instalar_guarda_analise_pose_fresca_f2
from src.platform.production_log import ProductionLogMixin


def install_tracking_runtime():
    """Mesma ordem de autoridades operacionais usada pelo bootstrap desktop."""
    instalar_overlay_visual_rastreamento_f2()
    instalar_correcao_runtime_rastreamento_f2()
    instalar_banco_multivista_rastreamento_f2()
    instalar_correcao_rotacao_cardinal_rastreamento_f2()
    instalar_banco_referencias_reais_orientacao_f2()
    instalar_presenca_por_referencias_angulares_f2()
    instalar_reaquisicao_durante_hold_f2()
    instalar_analise_em_rois_rastreadas_f2()
    instalar_guarda_analise_pose_fresca_f2()


class _DispatchHost:
    # Não copia o julgamento/contadores do desktop: usa exatamente o método
    # canônico. Somente os ports de agenda, preparação e apresentação mudam.
    disparar_inspecao_operacao = DesktopODINApp.disparar_inspecao_operacao
    _mostrar_erro_operacao = DesktopODINApp._mostrar_erro_operacao
    _retornar_aguardando_operacao = DesktopODINApp._retornar_aguardando_operacao

    def __init__(self, repository, page, project, inputs, log_repository, trace_path):
        self.config_repository = repository
        self.operacao_window = page
        self.projeto_led_ativo = project
        self.production_log_repository = log_repository
        self._f2_optical_trace_path = Path(trace_path)
        self.salvar_resultados_analise = False  # validação não grava evidências industriais
        self.operacao_ativa = False
        self.operacao_processando = False
        self.operacao_total = self.operacao_ok = self.operacao_ng = 0
        self.operacao_engine = OperationEngine()
        self.operacao_leds_preview = list(inputs[0])
        self.operacao_board_shape_preview = []
        self._inputs = inputs
        self._operacao_resultado_after_id = None
        self._operacao_preview_after_id = None
        self.camera_frame_atual = None
        self.camera_ultimo_frame_id = None
        self.camera_desconectada = True

    def _projeto_referencia_ativo(self):
        return self.projeto_led_ativo

    def _flush_operacao_ui(self):
        # A UI consome o lote na thread gráfica após o trabalho.
        pass

    def _agendar_preview_operacao(self, *_):
        # O único tick vem do consumidor latest-frame já existente.
        pass

    def _cancelar_preview_operacao(self):
        pass

    def _cancelar_retorno_aguardando(self):
        self._operacao_resultado_after_id = None

    def _agendar_retorno_aguardando(self):
        self._operacao_resultado_after_id = time.monotonic() + OPERATION_RESULT_DISPLAY_MS / 1000

    def _schedule_production_record(self, callback):
        # Já estamos no executor de visão, sem acesso a widgets.
        callback()

    def preparar_tela_operacao(self):
        rois, size, on, off, low_light = self._inputs
        self.operacao_engine.prepare(on, off, rois, *size)
        self.operacao_engine.definir_diagnostico_pouca_luz_habilitado(low_light)
        self.operacao_board_shape_preview = carregar_contorno_placa_leds(
            self._f2_board_presence_refs, self.projeto_led_ativo, *size)
        self.operacao_window.show_waiting(len(rois), self.operacao_total, self.operacao_ok, self.operacao_ng)


class F2RuntimeHost(
    F2ObjectTrackingMixin,
    F2BoardStatusDisplayMixin,
    F2AutomaticPresenceCyclePolicyMixin,
    F2AutomaticCycleGuardMixin,
    F2AutomaticAnalysisMixin,
    ProductionLogMixin,
    _DispatchHost,
):
    """Instância exclusiva de sessão; todas as chamadas são serializadas."""
    def __init__(self, repository, page, project, inputs, log_repository, trace_path, *, automatic, tracking, result_repository=None):
        install_tracking_runtime()
        # O mixin de log precisa do destino antes de executar super().__init__.
        self.production_log_repository = log_repository
        super().__init__(repository, page, project, inputs, log_repository, trace_path)
        self.result_repository = result_repository
        self.salvar_resultados_analise = result_repository is not None
        self.analise_automatica_f2 = bool(automatic)
        self.rastreamento_automatico_f2 = bool(tracking)
        self._f2_auto_reset_runtime()
        self._f2_tracking_reset_runtime()
        self.preparar_tela_operacao()
        if automatic and not self._f2_board_presence_refs.ready:
            raise ValueError("Validação automática exige as três referências físicas de presença.")
        if tracking and not self._f2_tracking_prepare():
            raise ValueError("Rastreamento sem calibração ou descritores válidos.")
        self.operacao_ativa = True
        self._f2_auto_apply_window_mode()

    def _atualizar_painel_log_producao(self):
        self.operacao_window.set_history(self.production_log_repository.obter_ultimas_inspecoes(10))

    def _gravar_registro_producao(self, nome_configuracao, status, total, ok_count,
                                 ng_count, leds_apagados, momento):
        # Same completed dispatch and same result held by ProductionLogMixin;
        # never publish the optical probes used to decide when to trigger.
        super()._gravar_registro_producao(nome_configuracao, status, total, ok_count,
                                         ng_count, leds_apagados, momento)
        self.operacao_window.set_inspection_debug(
            self.ultimo_resultado_operacao, project=nome_configuracao,
            total=total, ok_count=ok_count, ng_count=ng_count,
            frame_id=self.camera_ultimo_frame_id, status=status,
            log_error=self.ultimo_erro_log_producao, completed_at=momento,
        )

    def recover_capture(self):
        """Invalidate transient evidence only; retain the inspected-board latch."""
        self.camera_frame_atual = None
        self.camera_ultimo_frame_id = None
        self._f2_tracking_reset_runtime()
        self._f2_tracking_analysis_raw_frame = None
        self._f2_tracking_analysis_frame_id = None
        self._f2_tracking_analysis_rois = ()
        self._f2_auto_last_analysis_s = 0.0
        self._f2_auto_last_frame_id = None
        self._f2_auto_last_states = {}
        self._f2_auto_last_raw_states = {}
        self._f2_auto_cycle.trigger_on_frames = 0
        self._f2_auto_latch.off_frames = 0
        self._f2_auto_reference_empty_frames = 0
        self._f2_auto_reset_quick_empty_evidence()
        self._f2_auto_new_board_off_frames = 0
        self._f2_auto_new_board_gap_frames = 0
        self._f2_auto_visual_removal.previous_frame = None
        self._f2_auto_visual_removal.confirmation_frames = 0

    def step(self, frame, frame_id, *, manual=False):
        if not self.operacao_ativa:
            return
        if frame is None or not getattr(frame, "size", 0) or tuple(frame.shape[:2][::-1]) != self._inputs[1]:
            self.operacao_ativa = False
            self.camera_desconectada = True
            self._mostrar_erro_operacao("Frame inválido ou resolução incompatível. Reinicie a validação.")
            return
        if frame_id == self.camera_ultimo_frame_id:
            return
        self.camera_frame_atual = frame
        self.camera_ultimo_frame_id = frame_id
        self.camera_desconectada = False
        deadline = self._operacao_resultado_after_id
        if deadline is not None and time.monotonic() >= deadline:
            self._retornar_aguardando_operacao()
        if manual:
            # A ação manual e a automática percorrem a mesma cadeia de guards.
            self.disparar_inspecao_operacao()
        self._atualizar_preview_operacao()
        if self.ultimo_erro_log_producao:
            self.operacao_window.history_error(self.ultimo_erro_log_producao)
