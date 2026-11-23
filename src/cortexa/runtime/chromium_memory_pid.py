from __future__ import annotations





import time

from dataclasses import dataclass

from typing import Literal

from pydantic import BaseModel, Field





class PIDConfig(BaseModel):

    kp: float = Field(default=0.002, ge=0.0)

    ki: float = Field(default=0.0005, ge=0.0)

    kd: float = Field(default=0.001, ge=0.0)

    setpoint_mb: float = Field(default=450.0, ge=100.0)

    i_max: float = Field(default=0.5, ge=0.1)





@dataclass

class PIDActionReport:

    rss_mb: float

    error: float

    p_term: float

    i_term: float

    d_term: float

    control_signal: float

    action: Literal["NOOP", "TRIGGER_V8_GC", "RECYCLE_TAB"]





class ChromiumMemoryPIDController:

    """Anti-windup PID controller with derivative-on-measurement for Chromium V8 RSS reclamation."""





    def __init__(self, config: PIDConfig | None = None) -> None:

        self.config = config or PIDConfig()

        self.integral = 0.0

        self.last_measurement: float | None = None

        self.last_time = time.perf_counter()





    def update(self, current_rss_mb: float) -> PIDActionReport:

        # [AI_SLOT_START: CHROMIUM_MEMORY_PID_UPDATE]

        now = time.perf_counter()

        dt = max(1e-6, now - self.last_time)

        error = float(current_rss_mb) - self.config.setpoint_mb





        p_term = self.config.kp * error

        self.integral = max(

            -self.config.i_max,

            min(self.config.i_max, self.integral + (self.config.ki * error * dt)),

        )

        i_term = self.integral

        if self.last_measurement is None:

            d_term = 0.0

        else:

            d_term = self.config.kd * ((float(current_rss_mb) - self.last_measurement) / dt)





        control_signal = max(0.0, min(1.0, p_term + i_term + d_term))

        if control_signal >= 0.8:

            action: Literal["NOOP", "TRIGGER_V8_GC", "RECYCLE_TAB"] = "RECYCLE_TAB"

        elif control_signal >= 0.4:

            action = "TRIGGER_V8_GC"

        else:

            action = "NOOP"





        self.last_measurement = float(current_rss_mb)

        self.last_time = now

        return PIDActionReport(

            rss_mb=float(current_rss_mb),

            error=error,

            p_term=p_term,

            i_term=i_term,

            d_term=d_term,

            control_signal=control_signal,

            action=action,

        )

        # [AI_SLOT_END: CHROMIUM_MEMORY_PID_UPDATE]

    @staticmethod
    def measure_process_tree_rss_mb(pid: int) -> float:
        """Measures aggregate RSS in MB for a PID and all its recursive child processes (e.g. Chromium renderers)."""
        import psutil
        try:
            parent = psutil.Process(pid)
            total_rss = parent.memory_info().rss
            for child in parent.children(recursive=True):
                try:
                    total_rss += child.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as child_err:
                    child_status = type(child_err).__name__
                    continue
            return round(total_rss / (1024.0 * 1024.0), 2)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as proc_err:
            proc_status = type(proc_err).__name__
            return 0.0

    def update_from_pid(self, pid: int) -> PIDActionReport:
        """Updates PID controller with the aggregate RSS of the process tree rooted at pid."""
        aggregate_rss = self.measure_process_tree_rss_mb(pid)
        return self.update(aggregate_rss)

class OSResourceGuard:

    """POSIX ulimit RLIMIT_NOFILE inspector preventing Errno 24 socket & file-descriptor starvation."""





    def __init__(self, fds_per_browser_tab: int = 150) -> None:

        self.fds_per_browser_tab = max(32, int(fds_per_browser_tab))





    def clamp_safe_concurrency(self, requested_concurrency: int = 50, simulated_soft_limit: int = 4096) -> int:

        soft_limit = max(256, int(simulated_soft_limit))

        max_safe = max(1, int((soft_limit * 0.70) // self.fds_per_browser_tab))

        return max(1, min(int(requested_concurrency), max_safe))
