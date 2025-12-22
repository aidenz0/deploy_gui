#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
部署核心逻辑
"""
import asyncio
import telnetlib3
import http.server
import socketserver
import threading
from utils.helpers import get_local_ip


class HttpServerManager:
    """HTTP 服务管理器"""
    
    def __init__(self, port=8000):
        self.port = port
        self.httpd = None
        self.thread = None
    
    def start(self):
        """启动 HTTP 服务"""
        handler = http.server.SimpleHTTPRequestHandler
        self.httpd = socketserver.TCPServer(("", self.port), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return f"http://{get_local_ip()}:{self.port}/"
    
    def stop(self):
        """停止 HTTP 服务"""
        if self.httpd:
            self.httpd.shutdown()
            self.httpd = None


async def deploy_to_server(ip, username, password, zip_name, http_url, 
                           log_callback=None, stop_event=None):
    """
    部署到单个服务器
    
    Args:
        ip: 服务器 IP
        username: 用户名
        password: 密码
        zip_name: 压缩包名称
        http_url: HTTP 服务地址
        log_callback: 日志回调函数
        stop_event: 停止事件
    
    Returns:
        (bool, str): (是否成功, 消息)
    """
    def log(msg):
        if log_callback:
            log_callback(f"[{ip}] {msg}")
    
    if stop_event and stop_event.is_set():
        return False, "已取消"
    
    log("正在连接...")
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            telnetlib3.open_connection(ip, 23, shell=None),
            timeout=10
        )

        await reader.readuntil(b"login:")
        writer.write(username + "\n")
        await asyncio.sleep(0.5)
        writer.write(str(password) + "\n")
        await asyncio.sleep(1)
        log("登录成功")

        if stop_event and stop_event.is_set():
            writer.close()
            return False, "已取消"

        # 查找进程
        writer.write("ps -ef | grep -E '[S]RVulMainWindow|[v]ncServer'\n")
        await asyncio.sleep(1)
        output = await reader.read(2048)

        srv_pids = []
        vnc_pids = []
        for line in output.splitlines():
            line = line.strip()
            if line and len(line) > 0:
                try:
                    if line[0].isdigit():
                        parts = line.split()
                        if len(parts) > 0 and parts[0].isdigit():
                            if 'SRVulMainWindow' in line:
                                srv_pids.append(parts[0])
                            elif 'vncServer' in line:
                                vnc_pids.append(parts[0])
                except:
                    pass

        # 终止进程
        all_pids = srv_pids + vnc_pids
        if all_pids:
            log(f"终止进程: {all_pids}")
            for pid in all_pids:
                writer.write(f"kill -9 {str(pid)}\n")
                await asyncio.sleep(1)
        else:
            log("未找到需要终止的进程")

        if stop_event and stop_event.is_set():
            writer.close()
            return False, "已取消"

        # 删除旧文件
        writer.write(f"rm -f /ftpshare/{zip_name}\n")
        await asyncio.sleep(1)
        log("已删除旧文件")
        
        # 下载更新包（后台执行）
        log("正在下载更新包...")
        await reader.read(4096)  # 清空缓冲区
        
        # 后台启动 wget，使用 nohup 确保不会被中断
        writer.write(f"nohup wget {http_url}{zip_name} -O /ftpshare/{zip_name} > /tmp/wget.log 2>&1 &\n")
        await asyncio.sleep(2)
        
        # 轮询检查下载进度
        last_size = 0
        stable_count = 0
        max_wait = 300  # 最大等待 5 分钟
        check_interval = 3  # 每 3 秒检查一次
        elapsed = 0
        
        while elapsed < max_wait:
            if stop_event and stop_event.is_set():
                writer.close()
                return False, "已取消"
            
            await asyncio.sleep(check_interval)
            elapsed += check_interval
            
            # 检查 wget 进程是否还在运行
            await reader.read(4096)
            writer.write("pgrep -x wget > /dev/null && echo 'WGET_RUNNING' || echo 'WGET_DONE'\n")
            await asyncio.sleep(0.5)
            proc_output = await reader.read(1024)
            proc_str = proc_output.decode('utf-8', errors='ignore') if isinstance(proc_output, bytes) else str(proc_output)
            
            # 获取当前文件大小
            await reader.read(4096)
            writer.write(f"stat -c %s /ftpshare/{zip_name} 2>/dev/null || echo '0'\n")
            await asyncio.sleep(0.5)
            size_output = await reader.read(1024)
            size_str = size_output.decode('utf-8', errors='ignore') if isinstance(size_output, bytes) else str(size_output)
            
            current_size = 0
            for line in size_str.splitlines():
                line = line.strip()
                if line.isdigit():
                    current_size = int(line)
                    break
            
            # 显示进度
            if current_size > 0:
                size_mb = current_size / 1024 / 1024
                log(f"下载中... {size_mb:.2f} MB")
            
            # 检查是否完成
            if 'WGET_DONE' in proc_str:
                # wget 已结束，检查是否成功
                await reader.read(4096)
                writer.write("cat /tmp/wget.log | tail -5\n")
                await asyncio.sleep(0.5)
                log_output = await reader.read(2048)
                log_str = log_output.decode('utf-8', errors='ignore') if isinstance(log_output, bytes) else str(log_output)
                
                if current_size < 1024:
                    log("下载失败：文件大小异常")
                    writer.close()
                    return False, "下载失败"
                
                log(f"下载完成，文件大小: {current_size / 1024 / 1024:.2f} MB")
                break
            
            # 检查下载是否卡住
            if current_size == last_size and current_size > 0:
                stable_count += 1
                if stable_count >= 10:  # 30 秒没有变化
                    log("下载超时：文件大小长时间无变化")
                    writer.close()
                    return False, "下载超时"
            else:
                stable_count = 0
            
            last_size = current_size
        else:
            log("下载超时：超过最大等待时间")
            writer.close()
            return False, "下载超时"
        
        # 最终验证文件
        await reader.read(4096)
        writer.write(f"ls -l /ftpshare/{zip_name} 2>&1\n")
        await asyncio.sleep(1)
        output = await reader.read(2048)
        output_str = output.decode('utf-8', errors='ignore') if isinstance(output, bytes) else str(output)
        
        if "No such file" in output_str or "cannot access" in output_str:
            log("下载失败：文件不存在")
            writer.close()
            return False, "下载失败"

        if stop_event and stop_event.is_set():
            writer.close()
            return False, "已取消"

        # 解压（后台执行）
        log("正在解压...")
        await reader.read(4096)  # 清空缓冲区
        
        # 后台启动解压
        writer.write(f"nohup unzip -o /ftpshare/{zip_name} -d /ftpshare/hmi/build/ > /tmp/unzip.log 2>&1 &\n")
        await asyncio.sleep(2)
        
        # 轮询检查解压进度
        max_wait = 180  # 最大等待 3 分钟
        check_interval = 3
        elapsed = 0
        
        while elapsed < max_wait:
            if stop_event and stop_event.is_set():
                writer.close()
                return False, "已取消"
            
            await asyncio.sleep(check_interval)
            elapsed += check_interval
            
            # 检查 unzip 进程是否还在运行
            await reader.read(4096)
            writer.write("pgrep -x unzip > /dev/null && echo 'UNZIP_RUNNING' || echo 'UNZIP_DONE'\n")
            await asyncio.sleep(0.5)
            proc_output = await reader.read(1024)
            proc_str = proc_output.decode('utf-8', errors='ignore') if isinstance(proc_output, bytes) else str(proc_output)
            
            if 'UNZIP_DONE' in proc_str:
                # 检查解压日志
                await reader.read(4096)
                writer.write("cat /tmp/unzip.log | tail -3\n")
                await asyncio.sleep(0.5)
                log_output = await reader.read(2048)
                log_str = log_output.decode('utf-8', errors='ignore') if isinstance(log_output, bytes) else str(log_output)
                
                if 'error' in log_str.lower() or 'cannot' in log_str.lower():
                    log("解压失败")
                    writer.close()
                    return False, "解压失败"
                
                log("解压完成")
                break
            else:
                log("解压中...")
        else:
            log("解压超时")
            writer.close()
            return False, "解压超时"

        # 清理
        writer.write(f"rm -f /ftpshare/{zip_name}\n")
        await asyncio.sleep(1)
        log("已清理临时文件")

        # 重启
        log("发送重启命令...")
        writer.write("reboot\n")
        await asyncio.sleep(1)

        writer.close()
        log("部署完成")
        return True, "成功"

    except asyncio.TimeoutError:
        log("连接超时")
        if writer:
            try:
                writer.close()
            except:
                pass
        return False, "连接超时"
    except Exception as e:
        log(f"错误: {e}")
        if writer:
            try:
                writer.close()
            except:
                pass
        return False, str(e)
