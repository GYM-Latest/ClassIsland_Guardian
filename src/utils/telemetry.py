import platform

import sentry_sdk

from utils.database import Database
from utils.log import LogClass
from utils.version import CODENAME, VERSION


class TelemetryClass:
    def __init__(self, log: LogClass , db: Database):
        self.dsn = "https://814e71926a4c502da1971e0ee866bf54@o4512588887490560.ingest.de.sentry.io/4512588956958800"
        self.db = db
        self.log = log
        sentry_sdk.set_tag("os", platform.platform())
        sentry_sdk.set_tag("arch", platform.machine())
        sentry_sdk.set_tag("version", VERSION)
        sentry_sdk.set_tag("codename", CODENAME)
        sentry_sdk.set_user({"id": db.meta.get("device_id") or "unknown"})

    def initialize(self):
        sentry_sdk.init(
            dsn=self.dsn,
            release=VERSION,
            default_integrations=False
        )

    def upload(self):
        with self.db.state._lock:
            queue = self.db.state.get("telemetry_queue", [])
            self.db.state["telemetry_queue"] = []
        if not queue:
            return
        for item in queue:
            if item.get("level") == "info":
                continue
            try:
                with sentry_sdk.new_scope() as scope:
                    scope.fingerprint = ["{{ default }}", item.get("source", "unknown"), item.get("msg", "")[:100]]
                    scope.set_tag("source", item.get("source", "unknown"))
                    scope.set_extra("timestamp", item.get("time"))
                    scope.set_extra("run_hours", self.db.meta.get("run_hours"))
                    sentry_sdk.capture_message(
                        item.get("msg", ""), 
                        level=item.get("level", "error")
                    )
                with self.db.meta._lock:
                    self.db.meta["uploaded_telemetry_count"] += 1
            except Exception as e:
                self.log.info(f"上传遥测数据时出错，错误为：{e}") # 用info避免撑爆队列
                with self.db.state._lock:
                    self.db.state.get("telemetry_queue", []).append(item)