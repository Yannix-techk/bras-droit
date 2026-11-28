"""Entrée du service initiatives. Charge config.yaml, planifie chaque initiative, lance APScheduler."""
import importlib
import logging
import signal
import sys
import time
from pathlib import Path

import yaml
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from . import models
from .models import Initiative, record_run

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("initiatives.main")

CONFIG_PATH = Path(__file__).parent / "config.yaml"


def load_initiatives() -> list[Initiative]:
    if not CONFIG_PATH.exists():
        raise SystemExit(f"{CONFIG_PATH} absent : copier config.yaml.example en config.yaml, puis l'adapter")
    data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
    out: list[Initiative] = []
    for entry in data.get("initiatives", []):
        out.append(Initiative(
            name=entry["name"],
            handler=entry["handler"],
            trigger=entry.get("trigger", {}),
            autonomy=int(entry.get("autonomy", 0)),
            max_cost=entry.get("max_cost", {}),
            objective=entry.get("objective", ""),
            state=entry.get("state", "enabled"),
        ))
    return out


def _resolve(handler: str):
    mod_name, func_name = handler.split(":")
    mod = importlib.import_module(mod_name)
    return getattr(mod, func_name)


def _wrap(init: Initiative):
    """Wrap le handler pour journaliser dans SQLite et capturer les exceptions."""
    fn = _resolve(init.handler)

    def _tick():
        started = time.time()
        log.info("[%s] tick", init.name)
        try:
            r = fn()
        except Exception as e:  # noqa: BLE001
            log.exception("[%s] handler a leve %s", init.name, type(e).__name__)
            from .models import RunResult
            r = RunResult(status="error", reason=f"{type(e).__name__}: {e}",
                          duration_s=round(time.time() - started, 2))
        rid = record_run(init.name, started, r)
        log.info("[%s] run=%s status=%s tokens=%s api=%s dur=%ss",
                 init.name, rid, r.status, r.tokens, r.api_calls, r.duration_s)

    _tick.__name__ = f"tick_{init.name}"
    return _tick


TIMEZONE = "Europe/Paris"


def _trigger(spec: dict):
    # Fuseau explicite : sans lui, CronTrigger prend celui du CT (UTC) et 7h30 devient 9h30 à Paris.
    t = spec.get("type")
    kw = {k: v for k, v in spec.items() if k != "type"}
    if t == "interval":
        return IntervalTrigger(**kw, timezone=TIMEZONE)
    if t == "cron":
        return CronTrigger(**kw, timezone=TIMEZONE)
    if t == "date":  # job unique (ex. matinée tour du 24/09)
        return DateTrigger(run_date=kw["run_date"], timezone=TIMEZONE)
    raise ValueError(f"trigger type inconnu: {t}")


def main() -> int:
    models.init_db()
    initiatives = load_initiatives()
    if not initiatives:
        log.error("aucune initiative dans %s", CONFIG_PATH)
        return 2
    log.info("plafond d'autonomie applique : %d", models.MAX_AUTONOMY)

    sched = BackgroundScheduler(timezone=TIMEZONE)
    for init in initiatives:
        if init.state != "enabled":
            log.info("[%s] desactivee (state=%s)", init.name, init.state)
            continue
        capped = init.capped_autonomy()
        if capped < init.autonomy:
            log.warning("[%s] autonomie demandee=%d, plafond=%d applique", init.name, init.autonomy, capped)
        sched.add_job(_wrap(init), trigger=_trigger(init.trigger),
                      id=init.name, name=init.name, replace_existing=True,
                      max_instances=1,
                      # un job unique rate si le service redemarre a la mauvaise minute : 50 min de rattrapage
                      misfire_grace_time=3000 if init.trigger.get("type") == "date" else 60)
        log.info("[%s] planifiee : %s (autonomy=%d, budget=%s)",
                 init.name, init.trigger, capped, init.max_cost)
    sched.start()
    for job in sched.get_jobs():
        log.info("[%s] prochaine execution : %s", job.id, job.next_run_time.isoformat())

    stop = {"go": False}

    def _sig(_signo, _frame):
        log.info("signal recu, arret propre")
        stop["go"] = True

    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)
    while not stop["go"]:
        time.sleep(1.0)
    sched.shutdown(wait=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
