# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 GYM_Latest

import sqlite3
import threading
import time
import uuid
from typing import Any, Literal

from utils.version import VERSION


# 安全字典
class SafeDict:
    def __init__(self) -> None:
        self._dict: dict[str, Any] = {}
        self._lock = threading.RLock()

    def __getitem__(self, key: str) -> Any:
        with self._lock:
            return self._dict[key]

    def __setitem__(self, key: str, value: Any) -> None:
        with self._lock:
            self._dict[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._dict.get(key, default)

    def copy(self) -> dict[str, Any]:
        with self._lock:
            return self._dict.copy()


# 封装数据库方法
class Database:
    def __init__(self, database_path: str) -> None:
        self.database_path = database_path

        # 路径表
        self.path: SafeDict = SafeDict()
        # 设置表
        self.config: SafeDict = SafeDict()
        # 运行时状态表
        self.state: SafeDict = SafeDict()
        # 元数据表
        self.meta: SafeDict = SafeDict()

    # 数据库格式转换
    def _format_database(self) -> None:
        self.path["classisland_process_name"] = (
            self.path.get("classisland_process_name") or "ClassIsland.Desktop.exe"
        )
        self.path["classisland_launcher_name"] = (
            self.path.get("classisland_launcher_name") or "ClassIsland.exe"
        )

        self.config["protect_state"] = self.config.get("protect_state") or "running"
        self.config["kill_non_install_ci"] = (
            str(self.config.get("kill_non_install_ci")).lower() == "true"
        )
        self.config["kill_multi_ci"] = (
            str(self.config.get("kill_multi_ci")).lower() == "true"
        )
        self.config["launch_ci_as_system"] = (
            str(self.config.get("launch_ci_as_system")).lower() == "true"
        )
        self.config["launch_ci_as_uiaccess"] = (
            str(self.config.get("launch_ci_as_uiaccess")).lower() == "true"
        )
        self.config["auto_restart_frozen_ci"] = (
            str(self.config.get("auto_restart_frozen_ci")).lower() != "false"
        )
        self.config["escape_launch_ci"] = (
            str(self.config.get("escape_launch_ci")).lower() != "false"
        )
        self.config["rollback_before_launch"] = (
            str(self.config.get("rollback_before_launch")).lower() == "true"
        )
        self.config["rollback_on_fail"] = (
            str(self.config.get("rollback_on_fail")).lower() != "false"
        )
        self.config["rollback_on_crash"] = (
            str(self.config.get("rollback_on_crash")).lower() != "false"
        )
        self.config["auto_cleanup_snapshot"] = (
            str(self.config.get("auto_cleanup_snapshot")).lower() != "false"
        )
        self.config["max_snapshot_count"] = int(
            self.config.get("max_snapshot_count") or 5
        )
        self.config["auto_install_dotnet"] = (
            str(self.config.get("auto_install_dotnet")).lower() == "true"
        )
        self.config["cig_professional"] = (
            str(self.config.get("cig_professional")).lower() == "true"
        )
        self.config["critical_process"] = (
            str(self.config.get("critical_process")).lower() != "false"
        )
        self.config["window_top_mode"] = (
            self.config.get("window_top_mode") or "uiaccess"
        )
        self.config["auto_check_update"] = (
            str(self.config.get("auto_check_update")).lower() != "false"
        )
        self.config["update_channel"] = self.config.get("update_channel") or "stable"
        self.config["tray_icon"] = str(self.config.get("tray_icon")).lower() != "false"
        self.config["notification"] = (
            str(self.config.get("notification")).lower() != "false"
        )
        self.config["telemetry"] = (
            str(self.config.get("telemetry")).lower() != "false"
        )
        self.config["task_error_mode"] = (
            self.config.get("task_error_mode") or "silent_disable"
        )
        self.config["service_error_mode"] = (
            self.config.get("service_error_mode") or "silent_restart"
        )
        self.config["debug_mode"] = (
            str(self.config.get("debug_mode")).lower() == "true"
        )

        self.meta["version"] = VERSION
        self.meta["create_time"] = self.meta.get("create_time") or time.asctime(
            time.localtime()
        )
        self.meta["run_hours"] = float(self.meta.get("run_hours") or 0)
        self.meta["device_id"] = self.meta.get("device_id") or str(uuid.uuid4())
        self.meta["uploaded_telemetry_count"] = int(self.meta.get("uploaded_telemetry_count") or 0)

    # 读取数据库，成功返回True，失败返回False
    def read_database(self, log: Any) -> bool:
        try:
            with sqlite3.connect(self.database_path) as conn:
                cursor = conn.cursor()
                # 读取
                for table, target in [
                    ("paths", self.path),
                    ("config", self.config),
                    ("meta", self.meta),
                ]:
                    cursor.execute(f"SELECT key, value FROM {table}")
                    for key, value in cursor.fetchall():
                        target[key] = value

                # 修正与格式转换
                self._format_database()

                return True

        except Exception as e:
            log.error(f"读取配置失败: {e}")
            return False

    # 创建数据库，成功返回数据库路径，失败返回False
    def new_database(self, log: Any) -> str | Literal[False]:
        try:
            with sqlite3.connect(self.database_path) as conn:
                cursor = conn.cursor()
                cursor.executescript("""
                    CREATE TABLE IF NOT EXISTS paths (
                        key   TEXT PRIMARY KEY,
                        value TEXT
                    );
                    CREATE TABLE IF NOT EXISTS config (
                        key   TEXT PRIMARY KEY,
                        value TEXT
                    );
                    CREATE TABLE IF NOT EXISTS meta (
                        key   TEXT PRIMARY KEY,
                        value TEXT
                    );
                            """)
                for table, data in [
                    ("paths", self.path.copy()),
                    ("config", self.config.copy()),
                    ("meta", self.meta.copy()),
                ]:
                    for key, value in data.items():
                        cursor.execute(
                            f"INSERT OR REPLACE INTO {table} (key, value) VALUES (?, ?)",
                            (key, str(value)),
                        )
                conn.commit()
            return self.database_path

        except Exception as e:
            log.error(f"创建数据库时出错，错误为: {e}")
            return False

    # 保存数据库
    def save_database(self, log: Any) -> bool:
        try:
            with sqlite3.connect(self.database_path) as conn:
                cursor = conn.cursor()

                for table, data in [
                    ("paths", self.path.copy()),
                    ("config", self.config.copy()),
                    ("meta", self.meta.copy()),
                ]:
                    for key, value in data.items():
                        # 不保存 classisland_process_name 防止逃逸启动脏名称污染配置
                        if key == "classisland_process_name":
                            continue
                        cursor.execute(
                            f"INSERT OR REPLACE INTO {table} (key, value) VALUES (?, ?)",
                            (key, str(value)),
                        )
                conn.commit()
                return True
        except Exception as e:
            log.error(f"保存数据库失败，错误是：{e}")
            return False

    # 读取v0.4.x及以下的数据库，成功返回True，失败返回False
    def read_v0_4_x_database(self, log: Any) -> bool:
        """读取 v0.4.x 及以下的数据库，成功返回 True，失败返回 False。"""
        try:
            with sqlite3.connect(self.database_path) as conn:
                cursor = conn.cursor()

                cursor.execute(
                    "SELECT classisland_path, classisland_process_name, "
                    "classisland_launcher_name FROM paths WHERE id=1"
                )
                row = cursor.fetchone()
                if row:
                    self.path["classisland_path"] = row[0] or ""
                    self.path["classisland_process_name"] = (
                        row[1] or "ClassIsland.Desktop.exe"
                    )
                    self.path["classisland_launcher_name"] = row[2] or "ClassIsland.exe"

                cursor.execute("SELECT password FROM config WHERE id=1")
                row = cursor.fetchone()
                if row:
                    self.config["password"] = row[0] or ""

                # 补齐字段
                self._format_database()

                return True

        except Exception as e:
            log.error(f"读取 v0.4.x 数据库失败: {e}")
            return False
