# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 GYM_Latest

import os
import sys
from datetime import datetime

import win32evtlog
import win32evtlogutil

from utils.database import Database


class LogClass:
    def __init__(self, source: str | None = None, db: Database | None = None) -> None:
        self.db = db
        def get_exe_path() -> str:
            "返回当前程序运行的目录。"
            compiled = globals().get("__compiled__")
            if compiled is not None:
                if getattr(compiled, "onefile", False):
                    return os.path.abspath(compiled.containing_dir)
                if getattr(compiled, "standalone", False):
                    return os.path.abspath(compiled.python_runtime_dir)
            if getattr(sys, "frozen", False):
                return os.path.dirname(os.path.abspath(sys.executable))
            return os.path.dirname(os.path.abspath(sys.argv[0]))
        self.logfile = os.path.join(
            get_exe_path(),
            "data",
            "log",
            "guardian.log"
        )
        if source:
            self.log_source = source
        else:
            self.log_source = os.path.splitext(os.path.basename(sys.argv[0]))[0]

    def _write(self, msg: str) -> None:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{timestamp}] {msg}"
        print(line)
        try:
            os.makedirs(os.path.dirname(self.logfile), exist_ok=True)
            with open(self.logfile, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    def _write_event_log(self, msg: str, event_type: int) -> None:
        try:
            win32evtlogutil.ReportEvent(
                "ClassIslandGuardian",
                0,
                eventType=event_type,
                strings=[f"[{self.log_source}] {msg}"],
            )
        except Exception:
            pass

    def _write_queue(self, msg: str, level: str) -> None:
        if self.db:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with self.db.state._lock:
                queue = self.db.state.get("telemetry_queue", [])
                queue.append(
                    {"time": timestamp, "source": self.log_source, "msg": msg, "level": level}
                )
                self.db.state["telemetry_queue"] = queue

    def log(self, msg: str) -> None:
        self._write(f"[annotation] [{self.log_source}] {msg}")

    def info(self, msg: str) -> None:
        self._write(f"[info] [{self.log_source}] {msg}")

    def warn(self, msg: str) -> None:
        self._write(f"[warn] [{self.log_source}] {msg}")
        self._write_event_log(msg, win32evtlog.EVENTLOG_WARNING_TYPE)
        self._write_queue(msg, "warning") # warning方便sentry识别

    def error(self, msg: str) -> None:
        self._write(f"[error] [{self.log_source}] {msg}")
        self._write_event_log(msg, win32evtlog.EVENTLOG_ERROR_TYPE)
        self._write_queue(msg, "error")

    # 日志轮转
    def organize_log(self) -> None:
        os.makedirs(os.path.dirname(self.logfile), exist_ok=True)
        if os.path.exists(self.logfile):
            try:
                if os.path.getsize(self.logfile) > 1024 * 1024:  # 1MB
                    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                    new_logfile = os.path.join(
                        os.path.dirname(self.logfile),
                        f"guardian_{timestamp}.log"
                    )
                    for i in range(5):
                        try:
                            os.rename(self.logfile, new_logfile)
                            break
                        except Exception as e:
                            if i == 4:
                                self.error(f"日志轮转时出错，错误为：{e}")
            except Exception as e:
                self.error(f"日志轮转时出错，错误为：{e}")
