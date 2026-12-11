"""Qt presentation adapter for the existing desktop camera service.

Discovery owns preview handles until release; the service owns live capture.
Only the UI timer consumes the latest snapshot. No frame signal backlog.
"""
from __future__ import annotations

import base64
import queue
import sys
import threading
import time

from PySide6.QtCore import QObject, QRunnable, QTimer, Signal
from PySide6.QtGui import QImage

from src.infra.config_repository import ConfigRepository
from src.platform.camera_selection import (
    CAMERA_SELECTOR_RELEASE_GRACE_MS, criar_classe_camera_indice_estrito,
)
from src.platform.desktop_settings import FRAME_INTERVAL_MS
from src.platform.live_fixed_full_hd_camera_service import (
    LiveFixedFullHdCameraService, LINUX_CAMERA_START_RESOLUTION,
)
from src.platform.responsive_camera_selection import executar_busca_camera_em_background
from src.platform.windows_camera_handoff import (
    _instalar_preferencia_backend_na_classe, espera_assentamento_preview_windows,
)


def preferred_camera_index(candidates, platform):
    """Prefer index zero; Linux also accepts a unique nonzero device."""
    indices = sorted(candidates)
    if platform.startswith("linux"):
        return 0 if 0 in candidates else indices[0] if len(indices) == 1 else None
    if platform.startswith("win"):
        return 0 if 0 in candidates else None
    return None


def create_camera(index, backend, resolution):
    cls = criar_classe_camera_indice_estrito(LiveFixedFullHdCameraService)
    _instalar_preferencia_backend_na_classe(cls, backend, resolution)
    service = cls(indice_camera=index, configuracoes_camera=ConfigRepository().obter_configuracoes_camera())
    if sys.platform.startswith("linux"):
        # The selector proved this device/backend delivered an image.
        # Still validate the actual master resolution in the capture worker.
        service._linux_prefer_v4l2 = str(backend).upper() == "V4L2"
        service._linux_owner_release = True
    return service


class _Task(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function

    def run(self):
        self.function()


class CameraController(QObject):
    state_changed = Signal(str)
    status_changed = Signal(str)
    candidate_found = Signal(int, str, object)
    preview_changed = Signal(int, QImage)
    snapshot_changed = Signal(object)
    selection_required = Signal()

    def __init__(self, pool, parent=None, *, search=executar_busca_camera_em_background,
                 factory=create_camera, settle=None):
        super().__init__(parent)
        self.pool = pool
        self.search = search
        self.factory = factory
        self.settle = settle or self._settle
        self.state = "idle"
        self.service = None
        self.index = None
        self.master_resolution = None
        self.candidates = {}
        self._automatic = False
        self._scan_more = None
        self._choice_at = None
        self._released_at = None
        self._service_at = None
        self._connect_duration = None
        self._pending = None
        self._deadline = None
        self._last_frame_id = -1
        self._last_status = None
        self._last_previews = {}
        self._events = queue.Queue()
        self._previews = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._released = threading.Event()
        self._stop_done = threading.Event()
        self._stop_error = None
        self._stop_started_at = None
        self._capture_thread = None
        self.timer = QTimer(self)
        self.timer.setInterval(FRAME_INTERVAL_MS)
        self.timer.timeout.connect(self._tick)

    @staticmethod
    def _settle(backend):
        return (espera_assentamento_preview_windows(backend)
                if sys.platform.startswith("win") else CAMERA_SELECTOR_RELEASE_GRACE_MS) / 1000

    def _set_state(self, state):
        self.state = state
        if state in ("idle", "stop_error"):
            self.timer.stop()
        elif not self.timer.isActive():
            self.timer.start()
        self.state_changed.emit(state)

    def _status(self, text):
        if text != self._last_status:
            self._last_status = text
            self.status_changed.emit(text)

    def live_control_context(self):
        if self.state != "live" or self.service is None:
            return None
        service = self.service
        snapshot = service.obter_snapshot()
        if snapshot.estado != "conectada":
            return None
        return {
            "settings": service.obter_configuracoes_camera(),
            "status": service.obter_status_controles_camera(),
            "values": service.obter_valores_controles_camera_ao_vivo(),
            "pending": service.tem_configuracoes_camera_ao_vivo_pendentes(),
        }

    def apply_live_controls(self, updates):
        """Submit only optical/UVC settings through the canonical capture worker."""
        context = self.live_control_context()
        if context is None:
            raise RuntimeError("A câmera não está conectada.")
        if context["pending"]:
            raise RuntimeError("Há ajustes anteriores aguardando aplicação pela câmera.")
        from src.platform.camera_live_control_service import CameraLiveControlServiceMixin
        manual = CameraLiveControlServiceMixin._PROPRIEDADES_MANUAIS
        automatic = CameraLiveControlServiceMixin._CONTROLES_AUTOMATICOS
        allowed = set(manual) | {key + "_enabled" for key in manual} | set(automatic)
        if set(updates) - allowed:
            raise ValueError("Resolução, FPS, formato e rotação exigem câmera parada.")
        previous = context["settings"]
        current = dict(previous)
        current.update(updates)
        current = ConfigRepository.normalizar_configuracoes_camera(current)
        changed = {key for key in allowed if previous.get(key) != current.get(key)}
        # Explicit Apply means enabling manual also applies the chosen value.
        for key in manual:
            if key + "_enabled" in changed and current.get(key + "_enabled"):
                changed.add(key)
        if "focus_enabled" in changed and "focus_auto" in automatic:
            changed.add("focus_auto")
        if changed:
            self.service.atualizar_configuracoes_camera_ao_vivo(current, sorted(changed))
        return bool(changed)

    def set_master_resolution(self, resolution):
        if self.state != "idle":
            raise RuntimeError("Pare a câmera antes de trocar a resolução mestre.")
        self.master_resolution = tuple(resolution) if resolution is not None else None

    def discover(self, *, automatic=False):
        if self.state != "idle":
            return
        if (sys.platform.startswith("linux") and self.master_resolution is not None
                and self.master_resolution != LINUX_CAMERA_START_RESOLUTION):
            self._status("O perfil industrial Linux exige projeto de 640 × 480. Selecione outro projeto.")
            return
        self._automatic = automatic
        self._scan_more = (threading.Event()
                           if ((sys.platform.startswith("win") and not automatic)
                               or sys.platform.startswith("linux"))
                           and self.search is executar_busca_camera_em_background else None)
        self._choice_at = self._released_at = self._service_at = self._connect_duration = None
        self.candidates.clear()
        self._last_previews.clear()
        self._events = queue.Queue()
        self._previews = {}
        self._stop = threading.Event()
        self._released = threading.Event()
        self._pending = None
        self._deadline = None
        self._set_state("discovering")
        self._status("Procurando câmeras disponíveis…")

        def scan():
            try:
                options = {"continuar_busca": self._scan_more} if self._scan_more is not None else {}
                self.search(self._stop, self._events, self._previews, self._lock, self._released, **options)
            except Exception as exc:
                self._events.put(("error", str(exc)))
            finally:
                self._released.set()

        self.pool.start(_Task(scan))

    def can_search_more(self):
        return (self.state == "discovering" and bool(self.candidates)
                and self._scan_more is not None and not self._scan_more.is_set())

    def search_more(self):
        if self.can_search_more():
            self._scan_more.set()
            self._status("Procurando outras câmeras…")

    def choose(self, index):
        if self.state != "discovering" or index not in self.candidates:
            return
        backend, resolution = self.candidates[index]
        self._pending = (index, backend, resolution)
        self._choice_at = time.monotonic()
        self._stop.set()
        self._set_state("handoff")
        self._status(f"Câmera {index} selecionada. Aguardando liberação da prévia…")

    def stop(self):
        if self.state in ("discovering", "handoff", "canceling"):
            self._pending = None
            self._stop.set()
            self._set_state("canceling")
            self._status("Liberando câmeras da prévia…")
        elif self.state == "live":
            service = self.service
            self._capture_thread = getattr(service, "_capture_thread", None)
            self._stop_done.clear()
            self._stop_error = None
            self._stop_started_at = time.monotonic()
            # Do not wait behind the shared technical-view worker to signal stop.
            request_stop = getattr(service, "solicitar_parada", None)
            if callable(request_stop):
                request_stop()
            self._set_state("stopping")
            self._status("Encerrando captura…")

            def stop_service():
                try:
                    service.parar()
                except Exception as exc:
                    self._stop_error = str(exc)
                finally:
                    self._stop_done.set()

            self.pool.start(_Task(stop_service), 1)

    def _tick(self):
        if self.state == "discovering":
            self._poll_discovery()
        elif self.state in ("handoff", "canceling"):
            # A confirmação de release é obrigatória em ambas as plataformas.
            # Nunca abrir outra captura por timeout de um driver bloqueado.
            if not self._released.is_set() or self.pool.activeThreadCount():
                if self.state == "handoff" and self._choice_at is not None:
                    elapsed = time.monotonic() - self._choice_at
                    if elapsed >= 2:
                        self._status(f"Aguardando liberação da prévia · {elapsed:.0f}s.")
                return
            if self.state == "canceling":
                self._set_state("idle")
                self._status("Seleção cancelada. Câmera parada.")
                return
            if self._deadline is None:
                self._released_at = time.monotonic()
                self._deadline = self._released_at + self.settle(self._pending[1])
                self._status("Prévia liberada · preparando abertura do dispositivo…")
            if time.monotonic() >= self._deadline:
                self._start_live()
        elif self.state == "live":
            snap = self.service.obter_snapshot(self._last_frame_id)
            if snap.frame is not None:
                self._last_frame_id = snap.frame_id
            self.snapshot_changed.emit(snap)
            suffix = ""
            if self._choice_at is not None and self._service_at is not None:
                if self._connect_duration is None and snap.frame is not None and getattr(snap, "estado", None) == "conectada":
                    self._connect_duration = time.monotonic() - self._choice_at
                    release = self._released_at - self._choice_at
                    opening = time.monotonic() - self._service_at
                    suffix = f" · abertura {self._connect_duration:.2f}s (liberação {release:.2f}s, serviço {opening:.2f}s)"
                elif self._connect_duration is None:
                    suffix = f" · abertura {time.monotonic() - self._choice_at:.0f}s"
                    phase = getattr(self.service, "obter_etapa_driver", None)
                    if sys.platform.startswith("linux") and callable(phase):
                        suffix += " · " + phase()
                else:
                    suffix = f" · abertura {self._connect_duration:.2f}s"
            self._status(f"Câmera {self.index} · {snap.mensagem}{suffix}")
        elif self.state == "stopping":
            elapsed = time.monotonic() - self._stop_started_at
            if not self._stop_done.is_set() or self.pool.activeThreadCount():
                if elapsed >= 2:
                    phase = getattr(self.service, "obter_etapa_driver", None)
                    detail = phase() if callable(phase) else ""
                    self._status(f"Encerrando captura · {elapsed:.0f}s · "
                                 + (detail or "aguardando liberação do serviço/driver."))
                return
            if self._stop_error is not None:
                self._set_state("stop_error")
                self._status(f"Falha ao liberar câmera: {self._stop_error}. Reinicie o programa.")
                return
            if self._capture_thread is not None and self._capture_thread.is_alive():
                if elapsed >= 2:
                    self._status(f"Encerrando captura · {elapsed:.0f}s · thread de captura ainda ativa; reconexão bloqueada.")
                return
            self.service = None
            self.index = None
            self._capture_thread = None
            self._stop_started_at = None
            self._set_state("idle")
            self._status(f"Câmera parada · {elapsed:.2f}s.")

    def _poll_discovery(self):
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                break
            kind, *values = event
            if kind == "testando":
                self._status(f"Procurando câmera {values[0]}…")
            elif kind == "encontrada":
                index, backend, resolution = values
                self.candidates[index] = (backend, resolution)
                self.candidate_found.emit(index, backend, resolution)
                if self._automatic and sys.platform.startswith(("win", "linux")) and index == 0:
                    self._automatic = False
                    self.choose(index)
                    return
                if self._automatic and self._scan_more is not None:
                    # A nonzero first device does not prove uniqueness.
                    self._scan_more.set()
                self._status("Selecione a câmera pelo preview ou busque outras câmeras."
                             if self.can_search_more() else "Selecione a câmera pelo preview.")
            elif kind == "concluida":
                if self._automatic:
                    self._automatic = False
                    index = preferred_camera_index(self.candidates, sys.platform)
                    if index is not None:
                        self.choose(index)
                        return
                    self._status("Selecione a câmera pelo preview." if values[0] else "Nenhuma câmera encontrada. Volte e tente novamente.")
                    self.selection_required.emit()
                else:
                    self._status("Selecione a câmera pelo preview." if values[0] else "Nenhuma câmera encontrada. Volte e tente novamente.")
            elif kind == "error":
                self._status(f"Falha na busca: {values[0]}")
                if self._automatic:
                    self._automatic = False
                    self.selection_required.emit()
        with self._lock:
            previews = dict(self._previews)
        for index, data in previews.items():
            if index not in self.candidates or self._last_previews.get(index) == data:
                continue
            self._last_previews[index] = data
            image = QImage.fromData(base64.b64decode(data))
            if not image.isNull():
                self.preview_changed.emit(index, image)

    def _start_live(self):
        index, backend, resolution = self._pending
        self._pending = None
        self._deadline = None
        self._last_frame_id = -1
        try:
            self.service = self.factory(index, backend, resolution)
            self.index = index
            if self.master_resolution is not None:
                self.service.definir_resolucao_travada(*self.master_resolution)
            # iniciar() do serviço threaded apenas inicia seu worker.
            self._service_at = time.monotonic()
            self.service.iniciar()
        except Exception as exc:
            if self.service is not None:
                self._set_state("live")
                self.stop()
            else:
                self._set_state("idle")
            self._status(f"Falha ao iniciar câmera: {exc}")
            return
        self._set_state("live")
        self._status(f"Câmera {index} · conectando…")
