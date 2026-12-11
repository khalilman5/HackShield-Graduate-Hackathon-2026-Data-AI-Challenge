"""Per-run timings and provider token usage, without logging claim text or keys."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter, sleep
import os

_run = ContextVar("vericlaim_metrics", default=None)
_stage = ContextVar("vericlaim_stage", default="unknown")
_last_request = 0.0


def before_request():
    """Optional sequential pacing for low-quota demo accounts; SDK retries still apply."""
    global _last_request
    interval = max(0, float(os.environ.get("GROQ_REQUEST_INTERVAL_SECONDS", "0")))
    remaining = interval - (perf_counter() - _last_request)
    while remaining > 0:
        sleep(min(1, remaining))
        remaining = interval - (perf_counter() - _last_request)
    _last_request = perf_counter()


@contextmanager
def collect(metrics):
    token = _run.set(metrics)
    try:
        yield metrics
    finally:
        _run.reset(token)


@contextmanager
def stage(name):
    token = _stage.set(name)
    started = perf_counter()
    status = "ok"
    try:
        yield
    except Exception:
        status = "failed"
        raise
    finally:
        metrics = _run.get()
        if metrics is not None:
            metrics.setdefault("stages", []).append({"stage": name, "status": status,
                "seconds": round(perf_counter() - started, 4)})
        _stage.reset(token)


def record_usage(response, stage_name=None):
    metrics = _run.get()
    if metrics is None:
        return
    usage = getattr(response, "usage", None)
    if usage is not None:
        metrics.setdefault("provider_calls", []).append({"stage": stage_name or _stage.get(),
            "model": getattr(response, "model", "unknown"),
            "input_tokens": usage.prompt_tokens, "output_tokens": usage.completion_tokens})


def record_validation_error(message):
    metrics = _run.get()
    if metrics is not None:
        metrics.setdefault("validation_rejections", []).append({"stage": _stage.get(), "error": message})
