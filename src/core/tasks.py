import gc
import os
from typing import Any

from ui.main_window import start_main_window
from utils.database import Database
from utils.exec import ExecClass
from utils.hotkey import HotkeyClass
from utils.log import LogClass
from utils.process import ProcessClass
from utils.snapshot import SnapshotClass
from utils.telemetry import TelemetryClass
from utils.tray import TrayClass
from utils.update import UpdateClass

scheduler: Any
db: Database


# 依赖保存函数
def task_dependency_init(_scheduler: Any, _db: Database) -> None:
    global scheduler, db
    scheduler = _scheduler
    db = _db


# 进程丢失后处理任务
def process_missing(
    log: LogClass, process: ProcessClass, snapshot: SnapshotClass
) -> None:
    # 回滚到最新快照（排除自动回滚前生成的备份）
    def _restore_latest_snapshot() -> None:
        snapshots = snapshot.list_snapshot()
        if snapshots:
            snapshots = [
                snapshot_row[0]
                for snapshot_row in snapshots
                if "自动回滚前生成的快照" not in snapshot_row[0]
            ]
        if not (snapshots and snapshot.restore_snapshot(snapshots[0])):
            log.error("恢复快照时出错，错误是：没有可用快照")

    # 拉起前回滚快照
    if db.config.get("rollback_before_launch"):
        _restore_latest_snapshot()

    # 直接启动
    if process.start_classisland():
        return
    log.info("拉起失败，ClassIsland进程仍未在运行。")

    # 拉起失败后回滚快照
    if db.config.get("rollback_on_fail"):
        _restore_latest_snapshot()

    # 再次尝试直接启动
    if process.start_classisland():
        return

    # 尝试逃逸式启动
    if db.config.get("escape_launch_ci"):
        log.info("尝试逃逸式启动。")
        if process.escape_start_classisland():
            log.info(
                f"逃逸式启动成功！当前 ClassIsland 目录：{db.path.get('classisland_path')} ，当前可执行文件名称：{db.path.get('classisland_process_name')}"
            )
            return

    log.info("拉起失败。")


# 重启 ClassIsland 任务
def reboot_classisland(process: ProcessClass) -> None:
    process.reboot_classisland()


# 回滚 ClassIsland 任务
def rollback_classisland(
    log: LogClass, process: ProcessClass, snapshot: SnapshotClass
) -> None:
    snapshot.restore_snapshot()


# 30s轮询检查classisland状态
def check_classisland_issue() -> None:
    from core.scheduler_manager import is_job_running

    log = LogClass("Task.check_classisland_issue", db)
    process = ProcessClass(db, log)
    if (
        db.config.get("auto_restart_frozen_ci")
        and process.get_classisland_status()
        and process.is_classisland_frozen()
        and not scheduler.get_job("fixing_classisland")
    ):
        log.info("日志文件超过 70s 无更新，认定卡死，开始重启。")
        if not is_job_running("fixing_classisland"):
            scheduler.add_job(
                reboot_classisland,
                "date",
                id="fixing_classisland",
                max_instances=1,
                args=[process],
            )

    if db.config.get("rollback_on_crash"):
        pass


# 监控classisland进程任务
def monitor_classisland_process() -> None:
    from core.scheduler_manager import is_job_running
    log = LogClass("Task.monitor_classisland_process", db)
    process = ProcessClass(db, log)
    snapshot = SnapshotClass(db, log, scheduler)

    # 查杀非目录进程
    if db.config.get("kill_non_install_ci"):
        process.kill_non_install_classisland()

    # 查杀多开进程
    if db.config.get("kill_multi_ci"):
        process.kill_multi_ci()

    # 检查进程状态
    if not process.get_classisland_status() and not is_job_running(
        "fixing_classisland"
    ):
        log.info("检测到ClassIsland进程丢失，尝试拉起ClassIsland。")
        scheduler.add_job(
            process_missing,
            "date",
            id="fixing_classisland",
            max_instances=1,
            args=[log, process, snapshot],
        )


# 检查更新任务
def check_update() -> None:
    log = LogClass("Task.update", db)
    update = UpdateClass(log, db)
    update.check_update()


# 更新任务
def update() -> None:
    log = LogClass("Task.update", db)
    update = UpdateClass(log, db)
    update.update(db.state["latest_release"])


# 更新后处理任务
def after_update() -> None:
    log = LogClass("Task.after_update", db)
    exec = ExecClass(log)
    if os.path.exists(os.path.join(exec.get_exe_path(), ".afterupdate")):
        os.remove(os.path.join(exec.get_exe_path(), ".afterupdate"))
        update = UpdateClass(log, db)
        update.after_update()


# UI主窗口任务
def main_window() -> None:
    log = LogClass("Task.ui_main_window", db)

    start_main_window(log, db, scheduler)


# 托盘图标任务
def tray() -> None:
    log = LogClass("Task.ui_tray", db)
    tray = TrayClass(log, db, scheduler)
    tray.start_tray()


# 全局快捷键任务
def hotkey() -> None:
    log = LogClass("Task.hotkey", db)
    HotkeyClass(log, db, scheduler).start()


# 创建快照任务
def create_snapshot(remark: str | None = None) -> None:
    log = LogClass("Task.create_snapshot", db)
    snapshot = SnapshotClass(db, log, scheduler)
    snapshot.create_snapshot(remark)


# 回滚快照任务
def restore_snapshot(name: str) -> None:
    log = LogClass("Task.restore_snapshot", db)
    snapshot = SnapshotClass(db, log, scheduler)
    snapshot.restore_snapshot(name)


# 删除快照任务
def remove_snapshot(name: str) -> None:
    log = LogClass("Task.remove_snapshot", db)
    snapshot = SnapshotClass(db, log, scheduler)
    snapshot.remove_snapshot(name)

# 定时维护任务
def scheduled_maintenance() -> None:
    log = LogClass("Task.scheduled_maintenance", db)
    exec = ExecClass(log)
    telemetry = TelemetryClass(log, db)
    db.save_database(log)
    count = gc.collect()
    log.info(f"自动垃圾回收了 {count} 个对象。")
    exec.remove_ifeo("guardian.exe")
    exec.remove_ifeo("launcher.exe")
    db.meta["run_hours"] = (db.meta.get("run_hours") or 0) + 5 / 60
    if db.config.get("telemetry"):
        telemetry.upload()

def test_task() -> None:
    log = LogClass("Task.test_task", db)
    log.info("这是一个测试任务。")
    raise SystemExit("这是一个测试任务，主动退出。")