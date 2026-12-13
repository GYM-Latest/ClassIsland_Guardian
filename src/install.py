# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 GYM_Latest

import ctypes
import getpass
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import winreg

import psutil
from prompt_toolkit import prompt

from utils.bcd import BcdClass
from utils.database import Database
from utils.exec import ExecClass
from utils.log import LogClass
from utils.version import CODENAME, VERSION

log = LogClass("setup")
exec = ExecClass(log)
bcd = BcdClass(log)


class Config:
    classisland_path: str | None
    password: str
    driver_protection: bool

    def __init__(self) -> None:
        self.classisland_path = None
        self.password = ""
        self.driver_protection = False

    @staticmethod
    def generate_install_configuration_file(name: str) -> None:
        """生成安装配置文件（JSON）"""
        path = os.path.join(exec.get_exe_path(), name)
        data = {
            "version": VERSION,
            "classisland_path": Config.classisland_path,
            "password": Config.password,
            "driver_protection": Config.driver_protection,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)

    @staticmethod
    def read_install_configuration_file(name: str) -> None:
        """读取安装配置文件（JSON）"""
        path = os.path.join(exec.get_exe_path(), name)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        Config.classisland_path = data.get("classisland_path")
        Config.password = data.get("password", "")
        Config.driver_protection = data.get("driver_protection", False)


def find_classisland() -> str | None:
    """寻找 ClassIsland 的安装路径。 返回 ClassIsland 的安装路径(String)"""
    process_names = ["ClassIsland.Desktop.exe"]
    for proc in psutil.process_iter(["name", "exe"]):
        if proc.info["name"] in process_names:
            exe_path = proc.info["exe"]
            classisland_path = os.path.dirname(os.path.dirname(exe_path))
            return classisland_path
    return None


def create_initial_snapshot(db: Database, guardian_path: str) -> str | None:
    """创建安装后的初始快照。

    SnapshotClass 内部依赖 APScheduler，且会通过 scheduler_manager 的全局调度器
    查询任务状态，安装器里没有守护进程的调度器，所以这里临时启一个。
    """
    from apscheduler.schedulers.background import BackgroundScheduler

    from core import scheduler_manager
    from utils.snapshot import SnapshotClass

    scheduler = BackgroundScheduler()
    scheduler.start()
    previous_scheduler = getattr(scheduler_manager, "scheduler", None)
    scheduler_manager.scheduler = scheduler
    try:
        snapshot = SnapshotClass(db, log, scheduler)
        snapshot.snapshot_path = os.path.join(guardian_path, "data", "snapshot")
        result = snapshot.create_snapshot("安装时生成的初始快照")
        return result if isinstance(result, str) else None
    finally:
        scheduler.shutdown(wait=True)
        if previous_scheduler is not None:
            scheduler_manager.scheduler = previous_scheduler


def prepare_install_drivers() -> None:
    print("安装将在倒计时结束后开始")
    for i in range(5, 0, -1):
        print(i, end=" ", flush=True)
        time.sleep(1)

    if not bcd.set_testmode():
        print("启动测试模式失败，无法开启驱动级保护。")
        input("按回车关闭安装向导。")
        return
    if not exec.set_schtasks(
        "ClassIslandGuardianInstall",
        os.path.join(exec.get_exe_path(), exec.get_exe_name()),
    ):
        subprocess.run(
            ["bcdedit", "/set", "testsigning", "off"], capture_output=True, check=False
        )
        print("设置计划任务失败，无法开启驱动级保护。")
        input("按回车关闭安装向导。")
        return
    try:
        Config.generate_install_configuration_file("install_temp.json")
    except OSError as e:
        exec.unset_schtasks("ClassIslandGuardianInstall")
        subprocess.run(
            ["bcdedit", "/set", "testsigning", "off"], capture_output=True, check=False
        )
        print(f"写入安装临时配置失败，错误是：{e}")
        input("按回车关闭安装向导。")
        return
    print("安装程序需要重启才能继续，系统将在倒计时结束后重启")
    for i in range(15, 0, -1):
        print(i, end=" ", flush=True)
        time.sleep(1)
    subprocess.run(["shutdown", "/r", "/t", "1"], check=False)


def install() -> None:
    def _copy_and_log(src: str, dst: str) -> None:
        print(f"正在安装：{dst}")
        shutil.copy2(src, dst)

    exec.clear_terminal()

    # 安装前校验 ClassIsland 路径（无人值守/重启续装时配置来自 JSON，需要重新检查）
    classisland_path = Config.classisland_path
    if not classisland_path or not os.path.isfile(
        os.path.join(classisland_path, "ClassIsland.exe")
    ):
        print("ClassIsland 路径无效，请重新运行安装向导。")
        input("按回车关闭安装向导。")
        return

    try:
        classisland_entries = os.listdir(classisland_path)
    except OSError:
        classisland_entries = []
    if not any(
        name.startswith("app-")
        and os.path.isdir(os.path.join(classisland_path, name))
        for name in classisland_entries
    ):
        print("检测到 ClassIsland 1.x，当前版本暂不兼容，无法安装。")
        print("请将 ClassIsland 升级到 2.x 后再安装 ClassIsland Guardian。")
        input("按回车关闭安装向导。")
        return

    # 安装包完整性校验
    package_root = exec.get_exe_path()
    required_files = [
        os.path.join(package_root, "appdata", "guardian.exe"),
        os.path.join(package_root, "appdata", "launcher.exe"),
        os.path.join(package_root, "appdata", "uninstall.exe"),
        os.path.join(package_root, "recovery", "recovery.wim"),
    ]
    if Config.driver_protection:
        for driver_name in ("file.sys", "process.sys", "registry.sys"):
            required_files.append(os.path.join(package_root, "drivers", driver_name))
    missing_files = [path for path in required_files if not os.path.isfile(path)]
    if missing_files:
        print("安装包不完整，缺少以下文件：")
        for path in missing_files:
            print(f"  {path}")
        input("按回车关闭安装向导。")
        return

    print("安装将在倒计时结束后开始")
    for i in range(5, 0, -1):
        print(i, end=" ", flush=True)
        time.sleep(1)

    print("\n")

    # 关闭 ClassIsland 与旧的 Guardian 守护进程
    exec.kill_process("ClassIsland.Desktop.exe")
    # 覆盖安装时先停止并删除旧的守护服务，避免文件占用与服务重名
    subprocess.run(["sc", "stop", "launcher"], capture_output=True, check=False)
    subprocess.run(["sc", "delete", "launcher"], capture_output=True, check=False)
    exec.kill_process("guardian.exe")

    # 创建目录
    recovery_path = os.path.join(
        os.environ.get("SystemDrive", "C:") + "\\", "GuardianRecovery"
    )
    guardian_path = os.path.join(
        os.environ.get("ProgramFiles", r"C:\Program Files"), "Guardian"
    )

    if not os.path.exists(recovery_path):
        os.makedirs(recovery_path)
        print(f"已创建 {recovery_path}")

    # 生成配置文件
    password_hash = (
        hashlib.sha256(Config.password.encode("utf-8")).hexdigest()
        if Config.password
        else ""
    )
    os.makedirs(os.path.join(guardian_path, "data"), exist_ok=True)
    db = Database(os.path.join(guardian_path, "data", "config.db"))
    db.path["classisland_path"] = Config.classisland_path
    db.path["guardian_path"] = guardian_path
    db.config["password"] = password_hash
    if not db.new_database(log):
        print("创建 Guardian 配置文件失败。")
        input("按回车关闭安装向导。")
        return

    os.makedirs(os.path.join(recovery_path, "data"), exist_ok=True)
    db = Database(os.path.join(recovery_path, "data", "config.db"))
    db.path["classisland_path"] = Config.classisland_path
    db.path["guardian_path"] = guardian_path
    db.config["password"] = password_hash
    if not db.new_database(log):
        print("创建 GuardianRecovery 配置文件失败。")
        input("按回车关闭安装向导。")
        return
    print("配置文件已生成。\n")

    # 复制 guardian 目录
    shutil.copytree(
        os.path.join(exec.get_exe_path(), "appdata"),
        guardian_path,
        copy_function=_copy_and_log,
        dirs_exist_ok=True,
    )
    # 复制 GuardianRecovery\stable
    shutil.copytree(
        os.path.join(exec.get_exe_path(), "appdata"),
        os.path.join(recovery_path, "stable", "appdata"),
        copy_function=_copy_and_log,
        dirs_exist_ok=True,
    )
    shutil.copytree(
        os.path.join(exec.get_exe_path(), "drivers"),
        os.path.join(recovery_path, "stable", "drivers"),
        copy_function=_copy_and_log,
        dirs_exist_ok=True,
    )
    # 复制并注册内核驱动（仅当用户选择安装驱动级守护时）
    if Config.driver_protection:
        src_drivers_path = os.path.join(exec.get_exe_path(), "drivers")
        drivers_path = os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"), "System32", "drivers"
        )

        # 覆盖安装时先删除旧的驱动服务
        for driver_service in ("file", "process", "registry"):
            subprocess.run(
                ["sc", "delete", driver_service], capture_output=True, check=False
            )

        # file
        shutil.copy2(
            os.path.join(src_drivers_path, "file.sys"),
            os.path.join(drivers_path, "file.sys"),
        )
        subprocess.run(
            [
                "sc",
                "create",
                "file",
                "type=",
                "kernel",
                "start=",
                "boot",
                "binPath=",
                os.path.join(drivers_path, "file.sys"),
            ],
            capture_output=True,
            check=True,
        )
        key = winreg.CreateKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services\file\Instances\file_Instance",
        )
        winreg.SetValueEx(key, "Altitude", 0, winreg.REG_SZ, "325600")
        winreg.SetValueEx(key, "Flags", 0, winreg.REG_DWORD, 0)
        winreg.CloseKey(key)
        key = winreg.CreateKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services\file\Instances",
        )
        winreg.SetValueEx(key, "DefaultInstance", 0, winreg.REG_SZ, "file_Instance")
        winreg.CloseKey(key)
        print("file.sys 已就绪")

        # process
        shutil.copy2(
            os.path.join(src_drivers_path, "process.sys"),
            os.path.join(drivers_path, "process.sys"),
        )
        subprocess.run(
            [
                "sc",
                "create",
                "process",
                "type=",
                "kernel",
                "start=",
                "boot",
                "binPath=",
                os.path.join(drivers_path, "process.sys"),
            ],
            capture_output=True,
            check=True,
        )
        print("process.sys 已就绪")

        # registry
        shutil.copy2(
            os.path.join(src_drivers_path, "registry.sys"),
            os.path.join(drivers_path, "registry.sys"),
        )
        subprocess.run(
            [
                "sc",
                "create",
                "registry",
                "type=",
                "kernel",
                "start=",
                "boot",
                "binPath=",
                os.path.join(drivers_path, "registry.sys"),
            ],
            capture_output=True,
            check=True,
        )
        print("registry.sys 已就绪")
        print("驱动级守护已就绪，将于重启后生效")

    # 注册 guardian 守护进程服务
    launcher_exe_path = os.path.join(guardian_path, "launcher.exe")
    if os.path.exists(launcher_exe_path):
        # Belike 无保护单兵突入大气层
        subprocess.run(
            [
                "sc",
                "create",
                "launcher",
                "type=",
                "own",
                "start=",
                "auto",
                "binPath=",
                launcher_exe_path,
                "error=",
                "critical",
            ],
            capture_output=True,
            check=True,
        )
        subprocess.run(
            ["sc", "failure", "launcher", "reset=", "0", "actions=", "reboot/0"],
            capture_output=True,
            text=True,
            check=True,
        )
        print("guardian 守护进程已就绪")

    # 创建首个快照
    if not db.read_database(log):
        print("读取配置文件失败，无法创建初始快照。")
    else:
        snapshot_name = create_initial_snapshot(db, guardian_path)
        if snapshot_name:
            print(f"已创建初始快照：{snapshot_name}")
        else:
            print("创建初始快照失败，可稍后在 Guardian 界面手动创建。")

    # 创建预启动修复环境
    shutil.copy2(
        os.path.join(exec.get_exe_path(), "recovery", "recovery.wim"),
        os.path.join(recovery_path, "recovery.wim"),
    )
    # 覆盖安装时先移除旧的预启动修复项，避免重名导致创建失败
    bcd.remove_recovery_bcd()
    if not bcd.create_recovery_bcd():
        print("创建预启动修复环境失败（BCD/boot.sdi）。")
        sys.exit(1)

    print("安装完成，将于重启后生效")


def configure() -> None:
    # 安装模式
    mode = "install"

    # 起始页面
    while True:
        exec.clear_terminal()
        print("ClassIsland Guardian Installer")
        print(f"版本 {VERSION} | {CODENAME}")
        print("本向导将引导你完成 ClassIsland Guardian 的安装与配置。\n")
        print("输入 y 并按 ENTER 开始安装")
        print("输入 c 并按 ENTER 生成无人值守安装配置文件")
        print("输入 n 并按 ENTER 退出向导")
        result = input(">")
        if result == "y":
            mode = "install"
            break
        elif result == "n":
            return
        elif result == "c":
            mode = "config"
            break

    # 选择classisland路径
    while True:
        exec.clear_terminal()
        print("请输入 ClassIsland 的安装路径")
        print("输入完成后按 ENTER 确认")
        path = prompt(">", default=(find_classisland() or "")).strip()
        if path == "":
            print("路径不能为空")
            time.sleep(1)
            continue

        path = os.path.normpath(path)

        # 识别是否是 ClassIsland 安装目录
        if not os.path.isfile(os.path.join(path, "ClassIsland.exe")):
            # 支持直接选择 app- 开头的版本目录，向上补齐到安装根目录
            parent_path = os.path.dirname(path)
            if os.path.basename(path).startswith("app-") and os.path.isfile(
                os.path.join(parent_path, "ClassIsland.exe")
            ):
                path = parent_path
            else:
                print("未在指定路径下找到 ClassIsland.exe，请检查路径是否正确")
                time.sleep(1)
                continue

        try:
            entries = os.listdir(path)
        except OSError:
            print("无法读取指定的安装路径，请检查权限")
            time.sleep(1)
            continue

        # 识别是否没有 app- 开头的目录：没有则是 ClassIsland 1.x
        has_app_dir = False
        for name in entries:
            if name.startswith("app-") and os.path.isdir(os.path.join(path, name)):
                has_app_dir = True
                break

        if not has_app_dir:
            print("检测到 ClassIsland 1.x，当前版本暂不兼容，无法安装。")
            print("请将 ClassIsland 升级到 2.x 后再安装 ClassIsland Guardian。")
            input("按回车关闭安装向导。")
            return

        Config.classisland_path = path
        break

    # 选择密码保护
    while True:
        exec.clear_terminal()
        print("请设置管理密码（留空则不启用）。\n")
        print("为安全起见，输入内容不会显示。")
        password = getpass.getpass(">")
        if password:
            print("确认密码")
            password_twice = getpass.getpass(">")
            if password == password_twice:
                Config.password = password
                break
            else:
                print("两次输入的密码不一致，请重新输入。")
                time.sleep(1)
        else:
            break

    # 询问是否安装驱动级守护
    while True:
        exec.clear_terminal()
        print("是否安装驱动级守护？\n")
        print("驱动级守护可以阻止攻击者结束 ClassIsland 与守护进程，")
        print("将会自动开启 Windows 测试模式并重启以加载未签名驱动。")
        print("输入 y 安装驱动级守护，输入 n 仅使用应用层守护")
        choice = input(">")
        if choice == "y":
            Config.driver_protection = True
            break
        elif choice == "n":
            Config.driver_protection = False
            break

    # 直接安装应用层守护
    if mode == "install" and Config.driver_protection == False:
        while True:
            exec.clear_terminal()
            print("配置已完成。\n")
            print("输入 install 并按 ENTER 开始安装")
            print("安装过程中 ClassIsland 将短暂停止运行")
            print("若安装过程中被杀软拦截，请暂时关闭杀软后重试。")
            if input(">") == "install":
                install()
                break
    # 生成配置
    elif mode == "config":
        while True:
            exec.clear_terminal()
            Config.generate_install_configuration_file("install_config.json")
            print("已生成无人值守安装配置文件（JSON）。\n")
            print("配置文件包含 ClassIsland 路径、管理密码与驱动级守护选项，")
            print("密码以明文保存，请妥善保管，避免泄露。\n")
            input("按回车关闭安装向导。")
            return
    # 安装驱动级保护
    elif mode == "install" and Config.driver_protection:
        while True:
            exec.clear_terminal()
            print("配置已完成。\n")
            print("输入 install 并按 ENTER 开始安装")
            print("安装过程中 ClassIsland 将短暂停止运行")
            print("若安装过程中被杀软拦截，请暂时关闭杀软后重试。")
            if input(">") == "install":
                break
        prepare_install_drivers()


def main() -> None:
    def is_admin() -> bool:
        try:
            return ctypes.windll.shell32.IsUserAnAdmin()
        except:
            return False

    if not is_admin():
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, " ".join(sys.argv), None, 1
        )
        sys.exit(0)

    global Config
    Config = Config()

    install_temp_path = os.path.join(exec.get_exe_path(), "install_temp.json")
    if os.path.exists(install_temp_path):
        try:
            Config.read_install_configuration_file("install_temp.json")
            install()
        except Exception as e:
            print(f"安装过程中发生错误，错误是：{e}")
            input("按回车关闭安装向导。")
        finally:
            try:
                os.remove(install_temp_path)
            except OSError:
                pass
            exec.unset_schtasks("ClassIslandGuardianInstall")
    elif os.path.exists(os.path.join(exec.get_exe_path(), "install_config.json")):
        Config.read_install_configuration_file("install_config.json")
        if Config.driver_protection == True:
            prepare_install_drivers()
            return
        else:
            install()
    else:
        configure()


if __name__ == "__main__":
    main()
