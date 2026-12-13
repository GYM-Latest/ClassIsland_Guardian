import os
import subprocess
import winreg
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from utils.database import Database
from utils.exec import ExecClass
from utils.log import LogClass
from utils.process import ProcessClass
from utils.snapshot import SnapshotClass


def _delete_key_tree(root: int, sub_key: str) -> bool:
    """递归删除注册表键（含子键和值）。成功返回 True，键不存在返回 False。"""
    try:
        key = winreg.OpenKey(root, sub_key, 0, winreg.KEY_READ)
    except FileNotFoundError:
        return False
    subkeys = []
    try:
        i = 0
        while True:
            try:
                subkeys.append(winreg.EnumKey(key, i))
                i += 1
            except OSError:
                break
    finally:
        winreg.CloseKey(key)
    for child in subkeys:
        _delete_key_tree(root, f"{sub_key}\\{child}")
    winreg.DeleteKey(root, sub_key)
    return True


class UiBackend(QObject):
    dataChanged = Signal()
    showTransition = Signal()
    hideTransition = Signal()

    def __init__(self, scheduler: Any, db: Database, log: LogClass) -> None:
        super().__init__()
        self.scheduler = scheduler
        self.db = db
        self.log = log
        if self.log.db is None:
            self.log.db = db
        self.snapshot = SnapshotClass(self.db, self.log, self.scheduler)

        # 定时重新抓取数据
        self.timer = QTimer()
        self.timer.timeout.connect(self.dataChanged.emit)
        self.timer.start(500)

    @Property("QVariantMap", notify=dataChanged)
    def path(self) -> dict[str, Any]:
        return dict(self.db.path.copy())

    @Property("QVariantMap", notify=dataChanged)
    def state(self) -> dict[str, Any]:
        return dict(self.db.state.copy())

    @Property("QVariantMap", notify=dataChanged)
    def config(self) -> dict[str, Any]:
        return dict(self.db.config.copy())

    @Property("QVariantMap", notify=dataChanged)
    def meta(self) -> dict[str, Any]:
        return dict(self.db.meta.copy())

    @Slot(str, str, "QVariant")
    def set_value(self, target: str, key: str, value: Any) -> None:
        match target:
            case "path":
                self.db.path[key] = value
            case "state":
                self.db.state[key] = value
            case "config":
                self.db.config[key] = value
            case "meta":
                self.db.meta[key] = value

    @Slot()
    def temp_stop_protection(self) -> None:
        from core.scheduler_manager import PROTECT_JOB_LIST

        self.log.info("用户UI请求临时停止保护。")
        self.set_value("config", "protect_state", "tempstop")
        self.showTransition.emit()
        for job_id in PROTECT_JOB_LIST:
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)

        self._wait_guardian_jobs_end()

    @Slot()
    def stop_protection(self) -> None:
        from core.scheduler_manager import remove_protect_job

        self.log.info("用户UI请求停止保护。")
        self.showTransition.emit()
        self.set_value("config", "protect_state", "stop")
        remove_protect_job()

        self._wait_guardian_jobs_end()

    def _wait_guardian_jobs_end(self) -> None:
        from core.scheduler_manager import is_guardian_jobs_running

        if is_guardian_jobs_running():
            QTimer.singleShot(100, self._wait_guardian_jobs_end)
        else:
            self.hideTransition.emit()

    @Slot()
    def resume_protection(self) -> None:
        from core.scheduler_manager import add_protect_job

        self.log.info("用户UI请求恢复保护。")
        self.set_value("config", "protect_state", "running")
        add_protect_job()

    @Slot()
    def uninstall(self) -> None:
        """准备卸载：停止保护任务，交给后台任务删除服务并注册自动卸载。"""
        self.log.info("用户UI请求卸载 ClassIsland Guardian。")
        try:
            for service in ("launcher", "file", "process", "registry"):
                try:
                    deleted = _delete_key_tree(
                        winreg.HKEY_LOCAL_MACHINE,
                        f"SYSTEM\\CurrentControlSet\\Services\\{service}",
                    )
                except OSError as e:
                    deleted = False
                    self.log.warn(f"删除 {service} 服务注册表键失败，错误是：{e}")
                if deleted:
                    self.log.info(f"{service} 服务已删除。")

            exe_path = ExecClass(self.log).get_exe_path()
            with open(os.path.join(exe_path, ".uninstall"), "w") as f:
                f.write("")

            uninstall_exe = os.path.join(exe_path, "uninstall.exe")
            task_result = subprocess.run(
                [
                    "schtasks",
                    "/Create",
                    "/TN",
                    "ClassIslandGuardianUninstall",
                    "/TR",
                    f'"{uninstall_exe}"',
                    "/SC",
                    "ONLOGON",
                    "/RL",
                    "HIGHEST",
                    "/F",
                ],
                capture_output=True,
                check=False,
            )
            if task_result.returncode != 0:
                self.log.error("创建卸载计划任务失败，重启后可能不会自动卸载。")
            else:
                self.log.info("卸载准备完成，重启后将在登录时自动卸载。")
        except Exception as e:
            self.log.error(f"卸载准备失败，错误是：{e}")

    @Slot()
    def restart_classisland(self) -> None:
        from core.tasks import reboot_classisland

        self.log.info("用户UI请求重启 ClassIsland 进程。")
        process = ProcessClass(self.db, self.log)
        self.scheduler.add_job(
            reboot_classisland,
            "date",
            args=[process],
            id="fixing_classisland",
            max_instances=1,
        )

    @Slot()
    def check_update(self) -> None:
        from core.tasks import check_update

        self.log.info("用户UI请求检查更新。")
        self.scheduler.add_job(
            check_update,
            "date",
            id="check_update_once",
            max_instances=1,
            replace_existing=True,
        )

    @Slot()
    def update(self) -> None:
        from core.tasks import update

        self.log.info("用户UI请求更新。")
        self.scheduler.add_job(
            update,
            "date",
            id="update",
            max_instances=1,
            replace_existing=True,
        )

    @Slot(result="QVariantList")
    def get_snapshot_list(self) -> list[dict[str, Any]]:
        snapshots = self.snapshot.list_snapshot()
        if not snapshots:
            return []
        return [
            {"name": name, "time": created, "size": size}
            for name, created, size in snapshots
        ]

    @Slot(str)
    def create_snapshot(self, remark: str | None = None) -> None:
        from core.tasks import create_snapshot

        self.log.info("用户UI请求创建快照。")
        self.showTransition.emit()
        QTimer.singleShot(100, lambda: self._wait_jobs_end("create_snapshot"))
        self.scheduler.add_job(
            create_snapshot,
            "date",
            args=[remark],
            id="create_snapshot",
            max_instances=1,
            replace_existing=True,
        )

    @Slot(str)
    def restore_snapshot(self, name: str) -> None:
        from core.tasks import restore_snapshot

        self.log.info(f"用户UI请求恢复快照：{name}。")
        self.showTransition.emit()
        QTimer.singleShot(100, lambda: self._wait_jobs_end("fixing_classisland"))
        self.scheduler.add_job(
            restore_snapshot,
            "date",
            args=[name],
            id="fixing_classisland",
            max_instances=1,
            replace_existing=True,
        )

    @Slot(str)
    def remove_snapshot(self, name: str) -> None:
        from core.tasks import remove_snapshot

        self.log.info(f"用户UI请求删除快照：{name}。")
        self.showTransition.emit()
        QTimer.singleShot(100, lambda: self._wait_jobs_end("remove_snapshot"))
        self.scheduler.add_job(
            remove_snapshot,
            "date",
            args=[name],
            id="remove_snapshot",
            max_instances=1,
            replace_existing=True,
        )

    def _wait_jobs_end(self, job_id: str) -> None:
        from core.scheduler_manager import is_job_running

        if is_job_running(job_id):
            QTimer.singleShot(100, lambda: self._wait_jobs_end(job_id))
        else:
            self.hideTransition.emit()
