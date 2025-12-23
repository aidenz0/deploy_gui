#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
部署工作线程
"""
import os
import asyncio
import threading
from PyQt5.QtCore import QThread, pyqtSignal
from core.deployer import HttpServerManager, deploy_to_server
from utils.helpers import zip_folder, get_local_ip


class DeployWorker(QThread):
    """部署工作线程"""
    
    # 信号定义
    log_signal = pyqtSignal(str)           # 日志信号
    status_signal = pyqtSignal(str, str)   # 状态更新信号 (ip, status)
    progress_signal = pyqtSignal(int, int) # 进度信号 (current, total)
    upload_progress_signal = pyqtSignal(str, int)  # 上传进度信号 (ip, percent)
    finished_signal = pyqtSignal(bool)     # 完成信号 (是否全部成功)
    
    def __init__(self, servers, source_folder, max_concurrent=10, parent=None):
        super().__init__(parent)
        self.servers = servers
        self.source_folder = source_folder
        self.max_concurrent = max_concurrent
        self.stop_event = threading.Event()
        self.http_manager = None
        self.zip_name = "update.zip"
        self.http_port = 8000
    
    def stop(self):
        """停止部署"""
        self.stop_event.set()
        if self.http_manager:
            self.http_manager.stop()
    
    def run(self):
        """执行部署"""
        try:
            self._run_deploy()
        except Exception as e:
            self.log_signal.emit(f"[ERROR] 部署异常: {e}")
            self.finished_signal.emit(False)
    
    def _run_deploy(self):
        # 保存当前目录
        original_dir = os.getcwd()
        
        try:
            # 压缩文件
            self.log_signal.emit(f"[INFO] 正在压缩文件夹: {self.source_folder}")
            zip_path = os.path.join(original_dir, self.zip_name)
            zip_folder(self.source_folder, zip_path)
            self.log_signal.emit(f"[INFO] 压缩完成: {zip_path}")
            
            if self.stop_event.is_set():
                self.finished_signal.emit(False)
                return

            # 启动 HTTP 服务（在压缩包所在目录）
            self.http_manager = HttpServerManager(self.http_port)
            http_url = self.http_manager.start()
            self.log_signal.emit(f"[INFO] HTTP 服务已启动: {http_url}")
            self.log_signal.emit(f"[INFO] 服务目录: {os.getcwd()}")

            if self.stop_event.is_set():
                self.http_manager.stop()
                self.finished_signal.emit(False)
                return

            # 执行异步部署
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                all_success = loop.run_until_complete(
                    self._deploy_all(http_url)
                )
            finally:
                loop.close()

            # 停止 HTTP 服务
            self.http_manager.stop()
            self.log_signal.emit("[INFO] HTTP 服务已停止")
            
            # 清理压缩包
            if os.path.exists(zip_path):
                os.remove(zip_path)
                self.log_signal.emit("[INFO] 已清理本地压缩包")
            
            self.finished_signal.emit(all_success)
            
        except Exception as e:
            self.log_signal.emit(f"[ERROR] 部署过程出错: {e}")
            if self.http_manager:
                self.http_manager.stop()
            self.finished_signal.emit(False)
        finally:
            # 恢复原始目录
            os.chdir(original_dir)

    async def _deploy_all(self, http_url):
        """并发部署所有服务器"""
        semaphore = asyncio.Semaphore(self.max_concurrent)
        total = len(self.servers)
        results = {"completed": 0, "success": 0}
        lock = asyncio.Lock()
        
        def make_upload_progress_callback(server_ip):
            """创建上传进度回调"""
            def callback(ip, bytes_sent, total_bytes, percent):
                self.upload_progress_signal.emit(ip, percent)
            return callback

        async def deploy_one(server):
            async with semaphore:
                if self.stop_event.is_set():
                    return
                
                ip = server["ip"]
                self.status_signal.emit(ip, "部署中...")
                self.upload_progress_signal.emit(ip, 0)
                
                success, msg = await deploy_to_server(
                    ip=ip,
                    username=server["username"],
                    password=server["password"],
                    zip_name=self.zip_name,
                    http_url=http_url,
                    log_callback=lambda m: self.log_signal.emit(m),
                    stop_event=self.stop_event,
                    upload_progress_callback=make_upload_progress_callback(ip),
                    http_manager=self.http_manager
                )
                
                async with lock:
                    results["completed"] += 1
                    if success:
                        results["success"] += 1
                        self.status_signal.emit(ip, "成功")
                        self.upload_progress_signal.emit(ip, 100)
                    else:
                        self.status_signal.emit(ip, f"失败: {msg}")
                        self.upload_progress_signal.emit(ip, -1)  # -1 表示失败
                    self.progress_signal.emit(results["completed"], total)

        tasks = [asyncio.create_task(deploy_one(s)) for s in self.servers]
        await asyncio.gather(*tasks)
        
        self.log_signal.emit(f"[INFO] 部署完成: {results['success']}/{total} 成功")
        return results["success"] == total
