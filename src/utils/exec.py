# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 GYM_Latest

import ctypes
import os
import subprocess
import sys
import time
import winreg
from ctypes import wintypes

import win32con
import win32process
from pywintypes import HANDLEType as PyHANDLE

from utils.log import LogClass


class ExecClass:
    def __init__(self, log: LogClass) -> None:
        self.log = log

    # 获取当前运行目录
    def get_exe_path(self) -> str:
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
    # 获取当前程序进程名
    def get_exe_name(self) -> str:
        "返回当前程序进程名。"
        return os.path.basename(sys.argv[0])

    # 映像劫持清除
    def remove_ifeo(self, name: str) -> bool:
        "检测并尝试清除指定项的映像劫持。 传入要启动文件的名称(string) 成功返回True，失败返回False"
        try:
            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                f"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Image File Execution Options\\{name}",
                0,
                winreg.KEY_WRITE,
            )
            winreg.DeleteValue(key, "Debugger")
            winreg.CloseKey(key)
            winreg.DeleteKey(
                winreg.HKEY_LOCAL_MACHINE,
                f"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Image File Execution Options\\{name}",
            )
            self.log.warn(
                f"成功删除了映像劫持： SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Image File Execution Options\\{name}"
            )
            return True
        except FileNotFoundError:
            return True
        except OSError:
            return True
        except Exception as e:
            self.log.warn(f"尝试删除映像劫持失败，错误为：{e}")
            return False

    # 带映像劫持对抗的启动应用程序，并检查是否已启动
    def start_and_check(self, path: str, token: PyHANDLE) -> bool:
        "带映像劫持对抗的启动指定程序，并检查是否已启动成功。 传入要启动文件的路径(string) 成功返回True，失败返回False"
        if not self.start(path, token):
            return False
        for _ in range(50):
            time.sleep(0.1)
            if self.get_process_by_path(path) >= 1:
                return True
        return False

    # 带映像劫持对抗的启动应用程序
    def start(self, path: str, token: PyHANDLE) -> bool:
        "带映像劫持对抗的启动指定程序。 传入要启动文件的目录(string) 成功返回True，失败返回False"
        name = os.path.basename(path)
        if not self.remove_ifeo(name):
            return False

        if os.path.exists(os.path.dirname(path)):
            try:
                startup_info = win32process.STARTUPINFO()
                startup_info.dwFlags |= win32con.STARTF_USESHOWWINDOW
                startup_info.wShowWindow = win32con.SW_SHOWNORMAL
                startup_info.lpDesktop = "winsta0\\default"
                win32process.CreateProcessAsUser(
                    token,
                    path,
                    None,
                    None,
                    None,
                    False,
                    0,
                    None,
                    None,
                    startup_info,
                )
                return True
            except Exception as e:
                self.log.error(f"启动进程失败，错误是：{e}")
                return False
        else:
            self.log.error("启动进程失败，目录不存在")
            return False

    # 无需令牌与特殊权限的启动指定程序
    def start_without_token(self, path: str) -> bool:
        "无需令牌与特殊权限的启动指定程序。 传入要启动文件的路径(string) 成功返回True，失败返回False"
        name = os.path.basename(path)
        if not self.remove_ifeo(name):
            return False
        try:
            subprocess.Popen([path])
            return True
        except Exception as e:
            self.log.error(f"启动进程失败，错误是：{e}")
            return False

    # 结束指定进程
    def kill_process(self, name: str) -> bool:
        "结束指定进程。 传入要结束的进程名(string)。 成功返回True"
        import psutil

        name = name.lower()
        for proc in psutil.process_iter(["name"]):
            if proc.info.get("name") and proc.info["name"].lower() == name:
                try:
                    proc.kill()
                except psutil.NoSuchProcess:
                    pass
        return True

    # 清空控制台
    def clear_terminal(self) -> None:
        subprocess.run("cls", shell=True, check=False)

    # 标记为系统关键进程
    def make_process_critical(self) -> bool:
        """标记当前进程为系统关键进程。 成功返回 True (bool)， 失败返回 False (Bool)"""
        ntdll = ctypes.WinDLL("ntdll.dll")
        RtlSetProcessIsCritical = ntdll.RtlSetProcessIsCritical
        RtlSetProcessIsCritical.argtypes = [
            wintypes.BOOL,
            wintypes.PBOOL,
            wintypes.BOOL,
        ]
        RtlSetProcessIsCritical.restype = wintypes.LONG

        result = RtlSetProcessIsCritical(True, None, False)
        if result == 0:
            self.log.info("进程已成功标记为关键进程 ~")
            return True
        else:
            self.log.error(f"操作失败，错误码: {result}")
            return False

    # 取消标记为系统关键进程
    def unmake_process_critical(self) -> bool:
        """取消标记当前进程为系统关键进程。 成功返回 True (bool)， 失败返回 False (Bool)"""
        ntdll = ctypes.WinDLL("ntdll.dll")
        RtlSetProcessIsCritical = ntdll.RtlSetProcessIsCritical
        RtlSetProcessIsCritical.argtypes = [
            wintypes.BOOL,
            wintypes.PBOOL,
            wintypes.BOOL,
        ]
        RtlSetProcessIsCritical.restype = wintypes.LONG

        result = RtlSetProcessIsCritical(False, None, False)
        if result == 0:
            self.log.info("已成功取消标记为关键进程 ~")
            return True
        else:
            self.log.error(f"操作失败，错误码: {result}")
            return False

    # 检查指定进程数量
    def get_process_by_path(self, path: str) -> int:
        "通过进程的可执行文件路径检查进程数量，返回匹配路径的进程数量。"
        import psutil

        count = 0
        for proc in psutil.process_iter(["exe"]):
            try:
                if proc.info["exe"] and proc.info["exe"].lower() == path.lower():
                    count += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return count

    # 设置计划任务
    def set_schtasks(self, name: str, path: str) -> bool:
        "为指定的项创建计划任务。 传入任务名(string)与可执行文件路径(string)，成功返回 True ，失败返回 False"
        try:
            subprocess.run(
                [
                    "schtasks",
                    "/Create",
                    "/TN",
                    name,
                    "/TR",
                    path,
                    "/SC",
                    "ONLOGON",
                    "/RL",
                    "HIGHEST",
                    "/F",
                ],
                capture_output=True,
                check=True,
            )
            return True
        except Exception as e:
            print(f"创建失败，错误是：{e}")
            return False

    # 移除计划任务
    def unset_schtasks(self, name: str) -> bool:
        "为指定的项移除计划任务。 传入任务名称(String)，成功返回 True ，失败返回 False"
        try:
            subprocess.run(
                ["schtasks", "/delete", "/TN", name, "/F"],
                capture_output=True,
                check=True,
            )
            return True
        except Exception as e:
            print(f"移除失败，错误是：{e}")
            return False

    def delete_key_tree(self, root: int, sub_key: str) -> bool:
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
            self.delete_key_tree(root, f"{sub_key}\\{child}")
        winreg.DeleteKey(root, sub_key)
        return True