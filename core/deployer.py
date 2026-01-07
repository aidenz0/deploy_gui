#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
部署核心逻辑 - 使用 FTP 上传文件夹
"""
import asyncio
import telnetlib3
import ftplib
import os
from concurrent.futures import ThreadPoolExecutor


def get_folder_size(folder_path):
    """计算文件夹总大小"""
    total_size = 0
    for root, dirs, files in os.walk(folder_path):
        for f in files:
            fp = os.path.join(root, f)
            if os.path.isfile(fp):
                total_size += os.path.getsize(fp)
    return total_size


def ftp_upload_folder(ip, username, password, local_folder, remote_base_path,
                      progress_callback=None, stop_event=None, log_callback=None):
    """
    通过 FTP 上传整个文件夹，带进度回调
    
    Args:
        ip: FTP 服务器 IP
        username: 用户名
        password: 密码
        local_folder: 本地文件夹路径
        remote_base_path: 远程基础路径
        progress_callback: 进度回调 (bytes_sent, total_bytes, percent)
        stop_event: 停止事件
        log_callback: 日志回调
    
    Returns:
        (bool, str): (是否成功, 消息)
    """
    def log(msg):
        if log_callback:
            log_callback(msg)
    
    try:
        # 计算总大小
        total_size = get_folder_size(local_folder)
        bytes_sent = 0
        
        # 连接 FTP
        ftp = ftplib.FTP()
        ftp.connect(ip, 21, timeout=30)
        ftp.login(username, str(password))
        ftp.set_pasv(True)
        
        def ensure_remote_dir(remote_dir):
            """确保远程目录存在"""
            dirs = remote_dir.strip('/').split('/')
            current = ''
            for d in dirs:
                current += '/' + d
                try:
                    ftp.cwd(current)
                except ftplib.error_perm:
                    try:
                        ftp.mkd(current)
                    except:
                        pass
        
        def upload_file(local_path, remote_path):
            """上传单个文件"""
            nonlocal bytes_sent
            
            if stop_event and stop_event.is_set():
                raise Exception("上传已取消")
            
            file_size = os.path.getsize(local_path)
            remote_dir = os.path.dirname(remote_path)
            remote_filename = os.path.basename(remote_path)
            
            # 确保目录存在
            ensure_remote_dir(remote_dir)
            ftp.cwd(remote_dir)
            
            # 上传文件
            def callback(block):
                nonlocal bytes_sent
                if stop_event and stop_event.is_set():
                    raise Exception("上传已取消")
                bytes_sent += len(block)
                if progress_callback and total_size > 0:
                    percent = int((bytes_sent / total_size) * 100)
                    progress_callback(bytes_sent, total_size, percent)
            
            with open(local_path, 'rb') as f:
                ftp.storbinary(f'STOR {remote_filename}', f, blocksize=65536, callback=callback)
        
        # 遍历本地文件夹并上传
        file_count = 0
        for root, dirs, files in os.walk(local_folder):
            for filename in files:
                if stop_event and stop_event.is_set():
                    ftp.quit()
                    return False, "已取消"
                
                local_path = os.path.join(root, filename)
                # 计算相对路径
                rel_path = os.path.relpath(local_path, local_folder)
                # 构建远程路径
                remote_path = os.path.join(remote_base_path, rel_path).replace('\\', '/')
                
                upload_file(local_path, remote_path)
                file_count += 1
        
        ftp.quit()
        return True, f"上传成功，共 {file_count} 个文件"
        
    except ftplib.error_perm as e:
        return False, f"FTP 权限错误: {e}"
    except ftplib.error_temp as e:
        return False, f"FTP 临时错误: {e}"
    except Exception as e:
        if "已取消" in str(e):
            return False, "已取消"
        return False, f"FTP 错误: {e}"


async def ftp_upload_folder_async(ip, username, password, local_folder, remote_base_path,
                                   progress_callback=None, stop_event=None, log_callback=None):
    """异步 FTP 上传文件夹"""
    loop = asyncio.get_event_loop()
    with ThreadPoolExecutor(max_workers=1) as executor:
        result = await loop.run_in_executor(
            executor,
            ftp_upload_folder,
            ip, username, password, local_folder, remote_base_path,
            progress_callback, stop_event, log_callback
        )
    return result


async def deploy_to_server(ip, username, password, source_folder,
                           log_callback=None, stop_event=None,
                           upload_progress_callback=None):
    """
    部署到单个服务器
    
    Args:
        ip: 服务器 IP
        username: 用户名
        password: 密码
        source_folder: 本地源文件夹路径
        log_callback: 日志回调函数
        stop_event: 停止事件
        upload_progress_callback: 上传进度回调 (ip, bytes_sent, total_bytes, percent)
    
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

        # 通过 FTP 上传文件夹到 /hmi/build 目录
        log("正在通过 FTP 上传文件...")
        
        total_size = get_folder_size(source_folder)
        log(f"文件夹大小: {total_size / 1024 / 1024:.2f} MB")
        
        last_percent = -1
        def progress_cb(bytes_sent, total_bytes, percent):
            nonlocal last_percent
            if upload_progress_callback:
                upload_progress_callback(ip, bytes_sent, total_bytes, percent)
            # 每 10% 输出一次日志
            if percent >= last_percent + 10:
                last_percent = (percent // 10) * 10
                size_mb = bytes_sent / 1024 / 1024
                total_mb = total_bytes / 1024 / 1024
                log(f"上传进度: {percent}% ({size_mb:.1f}/{total_mb:.1f} MB)")
        
        # FTP 路径 /hmi/build 对应系统路径 /ftpshare/hmi/build
        remote_base_path = "/hmi/build"
        success, msg = await ftp_upload_folder_async(
            ip, username, password, source_folder, remote_base_path,
            progress_callback=progress_cb,
            stop_event=stop_event,
            log_callback=lambda m: log(m)
        )
        
        if not success:
            log(f"上传失败: {msg}")
            # 失败也要重启
            log("发送重启命令...")
            writer.write("reboot\n")
            await asyncio.sleep(1)
            writer.close()
            return False, msg
        
        log("上传完成")
        
        # 等待文件系统同步
        await asyncio.sleep(2)

        if stop_event and stop_event.is_set():
            # 即使取消也要重启
            log("发送重启命令...")
            writer.write("reboot\n")
            await asyncio.sleep(1)
            writer.close()
            return False, "已取消"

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
                log("发送重启命令...")
                writer.write("reboot\n")
                await asyncio.sleep(1)
                writer.close()
            except:
                pass
        return False, "连接超时"
    except Exception as e:
        log(f"错误: {e}")
        if writer:
            try:
                log("发送重启命令...")
                writer.write("reboot\n")
                await asyncio.sleep(1)
                writer.close()
            except:
                pass
        return False, str(e)
