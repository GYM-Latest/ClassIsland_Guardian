# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 GYM_Latest

import os
from typing import Any

from lightpytray import LightPyTray

from utils.database import Database
from utils.exec import ExecClass
from utils.log import LogClass


class TrayClass:
    """托盘图标与通知气泡。"""

    def __init__(self, log: LogClass, db: Database, scheduler: Any) -> None:
        self.log = log
        self.db = db
        self.exec = ExecClass(log, db)
        self.scheduler = scheduler
        self.tray: LightPyTray | None = None

    def start_tray(self) -> None:
        """创建并运行托盘图标（阻塞直到托盘退出）。"""
        # 打包时得改
        if self.db.config.get("debug_mode"):
            ROOT_DIR = os.path.dirname(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            )
            icon_path = os.path.join(ROOT_DIR, "icon", "icon.ico")
        else:
            icon_path = os.path.join(self.exec.get_exe_dir(), "icon.ico")

        def on_left_click() -> None:
            self.log.info("托盘图标被左键单击！")
            from core.tasks import main_window

            self.scheduler.add_job(
                main_window,
                "date",
                id="main_window",
                executor="main_window",
                max_instances=1,
            )

        self.tray = LightPyTray(
            icon_path=icon_path,
            tooltip="ClassIsland Guardian",
            menu_items=None,
            on_left_click=on_left_click,
            quit_button=(None, None),
        )
        
        # 启动通知队列轮询
        self.scheduler.add_job(
            self.notify_notification,
            "interval",
            seconds=1,
            id="notify_notification",
            max_instances=1,
        )

        self.tray._run()

    @staticmethod
    def notify(db: Database, title: str, message: str) -> None:
        """把一条通知放进 state 队列。"""
        if not db.config.get("notification"):
            return

        queue = db.state.get("notification_queue") or []
        db.state["notification_queue"] = queue + [
            {"title": title, "message": message}
        ]

    def notify_notification(self) -> None:
        """取出队列中的所有通知并弹出托盘气泡。"""
        queue = self.db.state.get("notification_queue") or []
        if not queue or self.tray is None:
            return

        self.db.state["notification_queue"] = []

        for index, item in enumerate(queue):
            try:
                self.tray.show_balloon(
                    str(item.get("title", "")),
                    str(item.get("message", "")),
                    icon_type=0,
                )
            except RuntimeError:
                self.db.state["notification_queue"] = queue[index:]
                return
            except Exception as e:
                self.log.error(f"发送通知失败，错误是：{e}")
                continue

            self.log.info(f"已发送通知「{item.get('title', '')}」")
