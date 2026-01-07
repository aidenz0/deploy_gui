#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
部署工作线程 - 使用 FTP 上传文件夹
"""
import os
import asyncio
import threading
from PyQt5.QtCore import QThread, pyqtSignal
from core.deployer import deploy_to_server, get_folder_size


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
        self._loop = None
        self._tasks = []
    
    def stop(self):
        """停止部署"""
        self.stop_event.set()
        # 取消所有正在运行的异步任务
        if self._loop and self._tasks:
            for task in self._tasks:
                if not task.done():
                    self._loop.call_soon_threadsafe(task.cancel)
    
    def force_stop(self):
        """强制停止（用于关闭窗口时）"""
        self.stop()
        # 强制终止线程
        self.terminate()
        self.wait(1000)  # 等待最多1秒
    
    def run(self):
        """执行部署"""
        try:
            self._run_deploy()
        except Exception as e:
            self.log_signal.emit(f"[ERROR] 部署异常: {e}")
            self.finished_signal.emit(False)
    
    def _run_deploy(self):
        try:
            # 计算文件夹大小
            total_size = get_folder_size(self.source_folder)
            self.log_signal.emit(f"[INFO] 源文件夹: {self.source_folder}")
            self.log_signal.emit(f"[INFO] 文件夹大小: {total_size / 1024 / 1024:.2f} MB")
            
            if self.stop_event.is_set():
                self.finished_signal.emit(False)
                return

            # 执行异步部署
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            try:
                all_success = self._loop.run_until_complete(self._deploy_all())
            except asyncio.CancelledError:
                self.log_signal.emit("[WARN] 部署已取消")
                all_success = False
            finally:
                # 清理未完成的任务
                pending = asyncio.all_tasks(self._loop)
                for task in pending:
                    task.cancel()
                # 等待所有任务完成取消
                if pending:
                    self._loop.run_until_complete(
                        asyncio.gather(*pending, return_exceptions=True)
                    )
                self._loop.close()
                self._loop = None
            
            self.finished_signal.emit(all_success)
            
        except Exception as e:
            self.log_signal.emit(f"[ERROR] 部署过程出错: {e}")
            self.finished_signal.emit(False)

    async def _deploy_all(self):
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
                    source_folder=self.source_folder,
                    log_callback=lambda m: self.log_signal.emit(m),
                    stop_event=self.stop_event,
                    upload_progress_callback=make_upload_progress_callback(ip)
                )
                
                async with lock:
                    results["completed"] += 1
                    if success:
                        results["success"] += 1
                        self.status_signal.emit(ip, "成功")
                        self.upload_progress_signal.emit(ip, 100)
                    else:
                        self.status_signal.emit(ip, f"失败: {msg}")
                        self.upload_progress_signal.emit(ip, -1)
                    self.progress_signal.emit(results["completed"], total)

        self._tasks = [asyncio.create_task(deploy_one(s)) for s in self.servers]
        await asyncio.gather(*self._tasks, return_exceptions=True)
        
        self.log_signal.emit(f"[INFO] 部署完成: {results['success']}/{total} 成功")
        return results["success"] == total
