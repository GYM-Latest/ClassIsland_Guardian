# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 GYM_Latest

from typing import Any

try:
    import os
    import sys
    import threading
    from datetime import datetime

    import win32api
    import win32event
    from apscheduler.executors.pool import ThreadPoolExecutor
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.schedulers.base import STATE_STOPPED
    from winerror import ERROR_ALREADY_EXISTS

    import core.exit_app
    import core.scheduler_manager
    from utils.database import Database
    from utils.exec import ExecClass
    from utils.log import LogClass
    from utils.telemetry import TelemetryClass
    from utils.version import CODENAME, VERSION

    import_error = None

except Exception as e:
    import_error = e

import_error: Exception | None

# 互斥锁句柄
_instance_mutex: Any = None

# 热重启次数记录
hot_reboot_time: int = 0
# 热重启竞态检测标识
is_reboot: bool = False
scheduler: Any
db: Any = None


# 检查并创建互斥锁
def prevent_multiple_instances() -> None:
    """防止多实例启动，若已有实例则退出程序"""
    try:
        global _instance_mutex
        mutex_name = "Global\\ClassIslandGuardian_Instance"
        _instance_mutex = win32event.CreateMutex(None, False, mutex_name)
        if win32api.GetLastError() == ERROR_ALREADY_EXISTS:
            sys.exit(0)
    except:
        sys.exit(0)


# 热重启函数
def hot_reboot() -> None:
    log = LogClass("Service.hot_reboot", db)
    exec = ExecClass(log)
    try:
        global is_reboot
        global hot_reboot_time
        if not is_reboot:
            is_reboot = True
            if scheduler.state != STATE_STOPPED:
                scheduler.shutdown(True)
            if hot_reboot_time >= 5:
                log.info("热重启次数达到上限，不再重启并关闭进程。")
                exec.unmake_process_critical()
                os._exit(0)
            hot_reboot_time += 1
            log.info(f"这是第 {hot_reboot_time} 次热重启。")
            main()
    except:
        exec.unmake_process_critical()
        os._exit(0)


# 守护进程主入口
def main() -> None:
    try:
        global scheduler, is_reboot, db

        # 导入失败直接退出，这里后续可以弹窗
        if import_error:
            sys.exit(1)

        # 初始化日志和 BCD
        log = LogClass("Service.start_app")
        exec = ExecClass(log)

        # 初始化调度器与热重启标志
        executors = {
            "default": ThreadPoolExecutor(10),
            "main_window": ThreadPoolExecutor(1),
        }
        scheduler = BackgroundScheduler(executors=executors)
        is_reboot = False

        # 初始化数据库
        db = Database(os.path.join(exec.get_exe_path(), "data", "config.db"))
        log.db = db
        if not db.read_database(log) and os.path.exists(
            os.path.join(exec.get_exe_path(), "data", "guardian_config.db")
        ):
            log.info("检测到数据库需要迁移，正在迁移...")
            db.database_path = os.path.join(
                exec.get_exe_path(), "data", "guardian_config.db"
            )
            if db.read_v0_4_x_database(log):
                db.database_path = os.path.join(
                    exec.get_exe_path(), "data", "config.db"
                )
                if db.new_database(log):
                    log.info("数据库迁移成功。")
        db.save_database(log)

        # 按照配置标记关键进程
        if db.config.get("debug_mode") and db.config.get("critical_process"):
            log.info("调试模式已启用，关键进程标记功能已禁用。")
        elif not db.config.get("debug_mode") and db.config.get("critical_process"):
            exec.make_process_critical()

        log.info(f"ClassIsland Guardian 已启动 ~ | 版本：{VERSION} ({CODENAME})")

        if db.config.get("debug_mode"):
            log.info("正以调试模式运行ClassIsland Guardian！")
        
        # 注册守护任务
        core.scheduler_manager.init_tasks(scheduler, db)
        scheduler.start()
        # 初始化遥测SDK
        telemetry = TelemetryClass(log, db)
        telemetry.initialize()

        # 运行 Service.app_exit()
        core.exit_app.init(scheduler, db)

    except Exception as e:
        log = LogClass("Service.hot_reboot")
        try:
            log.error(f"发生无法处理的错误：{e}")
            log.error("触发热重启 ~")
        except:
            compiled = globals().get("__compiled__")
            if compiled is not None and getattr(compiled, "onefile", False):
                exe_dir = compiled.containing_dir
            else:
                exe_dir = (
                    os.path.dirname(sys.executable)
                    if getattr(sys, "frozen", False)
                    else os.path.dirname(__file__)
                )
            logfile = os.path.join(exe_dir, "guardian.log")
            with open(logfile, "a") as f:
                f.write(f"{datetime.now()}: {e}\n")
        # 尝试热重启，避免程序崩溃
        threading.Thread(target=hot_reboot, daemon=True).start()


if __name__ == "__main__":
    prevent_multiple_instances()
    main()
