# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 GYM_Latest

import time
from typing import Any

import win32api

from utils.database import Database
from utils.log import LogClass

# Ctrl + Alt + G
_VK_CONTROL = 0x11
_VK_MENU = 0x12
_VK_G = 0x47
_POLL_INTERVAL = 0.02


class HotkeyClass:
    """轮询 Ctrl+Alt+G（GetAsyncKeyState），按下瞬间回调一次。"""

    def __init__(self, log: LogClass, db: Database, scheduler: Any) -> None:
        self.log = log
        self.db = db
        self.scheduler = scheduler

    def start(self) -> None:
        while True:
            down = (
                bool(win32api.GetAsyncKeyState(_VK_CONTROL) & 0x8000)
                and bool(win32api.GetAsyncKeyState(_VK_MENU) & 0x8000)
                and bool(win32api.GetAsyncKeyState(_VK_G) & 0x8000)
            )
            if down:
                try:
                    self._open_main_window()
                except Exception as exc:
                    self.log.error(f"处理快捷键时出错，错误是：{exc}")
            time.sleep(_POLL_INTERVAL)

    def _open_main_window(self) -> None:
        """把打开主窗口的任务投递给调度器。"""
        from core.scheduler_manager import is_job_running
        from core.tasks import main_window

        if is_job_running("main_window"):
            return
        self.scheduler.add_job(
            main_window,
            "date",
            id="main_window",
            executor="main_window",
            max_instances=1,
        )
