# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 GYM_Latest

import os
import shutil
import tempfile

from PySide6.QtCore import QDir, QFile, QIODevice

from ui import resources_rc as _resources_rc  # noqa: F401  # 注册 qrc 资源

_QML_RESOURCE_ROOT = ":/ui"


def _copy_resource_tree(resource_dir: str, target_dir: str) -> None:
    os.makedirs(target_dir, exist_ok=True)
    directory = QDir(resource_dir)
    filters = QDir.Filter.NoDotAndDotDot | QDir.Filter.Files | QDir.Filter.Dirs
    for entry in directory.entryInfoList(filters):
        if entry.isDir():
            _copy_resource_tree(
                entry.filePath(), os.path.join(target_dir, entry.fileName())
            )
            continue

        file = QFile(entry.filePath())
        if not file.open(QIODevice.OpenModeFlag.ReadOnly):
            raise OSError(f"无法读取 QML 资源：{entry.filePath()}")
        try:
            with open(os.path.join(target_dir, entry.fileName()), "wb") as output:
                output.write(bytes(file.readAll()))
        finally:
            file.close()


def materialize_qml() -> str:
    """把 qrc 中的 QML 解到临时目录，返回 RinUIWindow.load 所需的根目录。

    RinUIWindow.load 会先用 Path.exists() 校验路径，不能直接接收 qrc:/ URL，
    因此运行时先把资源落到临时目录，退出时由 cleanup_qml 删除。
    """
    root = tempfile.mkdtemp(prefix="cig-qml-")
    try:
        _copy_resource_tree(_QML_RESOURCE_ROOT, os.path.join(root, "ui"))
    except Exception:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return root


def cleanup_qml(root: str | None) -> None:
    if root:
        shutil.rmtree(root, ignore_errors=True)
