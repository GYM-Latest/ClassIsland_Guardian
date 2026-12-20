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

log = LogClass("install")
exec = ExecClass(log)
bcd = BcdClass(log)

guardian_recovery_path = os.path.join(
        os.environ.get("SystemDrive", "C:") + "\\", "GuardianRecovery"
    )
guardian_path = os.path.join(
    os.environ.get("ProgramFiles", r"C:\Program Files"), "Guardian"
)
work_path = exec.get_exe_path()
drivers_path = os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"), "System32", "drivers"
    )

def find_classisland() -> str | None:
    """寻找 ClassIsland 的安装路径。 返回 ClassIsland 的安装路径(String)"""
    process_names = ["ClassIsland.Desktop.exe"]
    for proc in psutil.process_iter(["name", "exe"]):
        if proc.info["name"] in process_names:
            exe_path = proc.info["exe"]
            classisland_path = os.path.dirname(os.path.dirname(exe_path))
            return classisland_path
    return False

def prepare_install_driver() -> None:
    print("将在倒计时结束后开始安装 ~")
    for i in range(5, 0, -1):
        print(i, end=" ", flush=True)
        time.sleep(1)

    if not bcd.set_testmode():
        print("启动测试模式失败，无法开启驱动级保护。")
        input("按回车关闭安装向导......")
        return
    if not exec.set_schtasks(
        "ClassIslandGuardianInstall",
        os.path.join(exec.get_exe_path(), exec.get_exe_name()),
    ):
        print("设置计划任务失败，无法开启驱动级保护。")
        input("按回车关闭安装向导......")
        return

    for i in range(15, 0, -1):
        print(i, end=" ", flush=True)
        time.sleep(1)
    subprocess.run(["shutdown", "/r", "/t", "1"], check=False)

def install() -> None:
    def _copy_and_log(src: str, dst: str) -> None:
        print(f"正在安装：{dst}")
        shutil.copy2(src, dst)

    try:
        exec.clear_terminal()

        print("将在倒计时结束后开始安装 ~")
        for i in range(5, 0, -1):
            print(i, end=" ", flush=True)
            time.sleep(1)

        exec.clear_terminal()

        db = Database(os.path.join(work_path, "config.db"))
        db.read_database(log)

        # 生成配置文件
        os.makedirs(os.path.join(guardian_path, "data"), exist_ok=True)
        os.makedirs(os.path.join(guardian_recovery_path, "data"), exist_ok=True)
        _copy_and_log(
            os.path.join(work_path, "config.db"),
            os.path.join(guardian_path, "data", "config.db"),
        )
        _copy_and_log(
            os.path.join(work_path, "config.db"),
            os.path.join(guardian_recovery_path, "data", "config.db"),
        )
        print("配置文件已生成")

        # 复制 guardian 目录
        shutil.copytree(
            os.path.join(work_path, "appdata"),
            guardian_path,
            copy_function=_copy_and_log,
            dirs_exist_ok=True,
        )
        # 复制 GuardianRecovery\stable
        shutil.copytree(
            os.path.join(work_path, "appdata"),
            os.path.join(guardian_recovery_path, "stable", "appdata"),
            copy_function=_copy_and_log,
            dirs_exist_ok=True,
        )
        shutil.copytree(
            os.path.join(work_path, "drivers"),
            os.path.join(guardian_recovery_path, "stable", "drivers"),
            copy_function=_copy_and_log,
            dirs_exist_ok=True,
        )
        # 复制并注册内核驱动（仅当用户选择安装驱动级守护时）
        if db.config.get("driver_protection", False):
            src_drivers_path = os.path.join(work_path, "drivers")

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
            print("file.sys 注册表项创建成功")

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
            print("process.sys 注册表项创建成功")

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
            print("registry.sys 注册表项创建成功")

        # 注册 guardian 守护进程服务
        launcher_exe_path = os.path.join(guardian_path, "launcher.exe")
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
        print("guardian.exe 注册表项创建成功")

        # 创建预启动修复环境
        shutil.copy2(
            os.path.join(work_path, "recovery", "recovery.wim"),
            os.path.join(guardian_recovery_path, "recovery.wim"),
        )
        if not bcd.create_recovery_bcd():
            print("创建预启动修复环境失败（BCD/boot.sdi） ~")
            raise Exception("创建预启动修复环境失败（BCD/boot.sdi）")

    except Exception as e:
        log.error(f"安装失败: {e}")
        for service in ("launcher", "file", "process", "registry"):
            try:
                deleted = exec.delete_key_tree(
                    winreg.HKEY_LOCAL_MACHINE,
                    f"SYSTEM\\CurrentControlSet\\Services\\{service}",
                )
            except OSError as e:
                deleted = False
                log.warn(f"删除 {service} 服务注册表键失败，错误是：{e}")
            if deleted:
                log.info(f"{service} 服务已删除。")

        # 先删除 BCD 启动项
        bcd.remove_recovery_bcd()
        # 删除 GuardianRecovery 目录
        try:
            if os.path.exists(guardian_recovery_path):
                shutil.rmtree(guardian_recovery_path)
        except:
            pass
        # 删除 Guardian 安装目录
        try:
            if os.path.exists(guardian_path):
                shutil.rmtree(guardian_path)
        except:
            pass
        # 删除驱动文件
        for driver in ["file.sys", "process.sys", "registry.sys"]:
            driver_file = os.path.join(drivers_path, driver)
            if os.path.exists(driver_file):
                try:
                    os.remove(driver_file)
                except:
                    pass

    finally:
        # 删除临时配置文件
        try:
            if os.path.exists(os.path.join(work_path, "config.db")):
                os.remove(os.path.join(work_path, "config.db"))
        except:
            pass
        # 取消计划任务
        try:
            exec.unset_schtasks("ClassIslandGuardianInstall")
        except:
            pass
        print("安装程序需要重启才能继续，将在倒计时结束后重启")
        for i in range(15, 0, -1):
            print(i, end=" ", flush=True)
            time.sleep(1)
        subprocess.run(["shutdown", "/r", "/t", "1"], check=False)


def config():
    db = Database(os.path.join(work_path, "config.db"))

    # 选择classisland路径
    while True:
        exec.clear_terminal()
        print("请输入 ClassIsland 的路径。")
        print("按下 ENTER 以确定。")
        path = prompt(">", default=(find_classisland() or ""))
        if path != "":
            db.path["classisland_path"] = path
            break
        else:
            print("路径不能为空，请重新输入。")
            time.sleep(1)

    # 选择密码保护
    while True:
        exec.clear_terminal()
        print("请设置管理密码（留空则不启用）\n")
        print("为了安全起见，密码不会显示在屏幕上。")
        password = getpass.getpass(">")
        if password:
            print("确认密码")
            password_twice = getpass.getpass(">")
            if password == password_twice:
                db.config["password"] = password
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
        print("驱动级守护可以阻止攻击者结束 ClassIsland 与守护进程。")
        print("将会自动开启 Windows 测试模式并重启以加载未签名驱动。")
        print("输入 y 安装驱动级守护，输入 n 仅使用应用层守护")
        choice = input(">")
        if choice == "y":
            db.config["driver_protection"] = True
            break
        elif choice == "n":
            db.config["driver_protection"] = False
            break

    db._format_database()
    db.new_database(log)
    db.save_database(log)
    
    while True:
        exec.clear_terminal()
        print("配置结束\n")
        print("输入 install 再按 ENTER 以开始安装")
        print("若安装过程中杀毒软件阻止了安装，请尝试关闭杀毒软件后重新安装")
        if input(">") == "install":
            if db.config.get("driver_protection", False):
                prepare_install_driver()
            else:
                return

def main():
    # 自提权
    if not ctypes.windll.shell32.IsUserAnAdmin():
        exe_path = os.path.join(exec.get_exe_path(), exec.get_exe_name())
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"Start-Process -FilePath '{exe_path}' -Verb RunAs",
            ],
            check=False,
        )
        sys.exit(0)

    # 起始页面
    while True:
        exec.clear_terminal()
        print("ClassIsland Guardian Installer 2")
        print(f"版本 {VERSION} | {CODENAME}")
        print("欢迎，该配置向导会帮你完成 ClassIsland Guardian 的安装与配置.\n")
        print("要开始安装，请输入 y 再按 ENTER")
        print("要退出向导，请输入 n 再按 ENTER")
        result = input(">")
        if result == "y":
            break
        elif result == "n":
            return

    if not os.path.exists(os.path.join(work_path, "config.db")):
        config()

    install()

if __name__ == "__main__":
    main()