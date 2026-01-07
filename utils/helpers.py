#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
工具函数
"""
import os
import sys
import socket


def resource_path(relative_path):
    """获取资源路径（支持打包后）"""
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


def get_local_ip():
    """获取本机 IP"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    finally:
        s.close()
