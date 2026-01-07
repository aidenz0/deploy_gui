#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
主窗口 UI
"""
import os
import csv
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QLineEdit, QPushButton, QSpinBox, QTableView,
    QTextEdit, QFileDialog, QMessageBox, QProgressBar,
    QHeaderView, QDialog, QFormLayout, QDialogButtonBox,
    QStyledItemDelegate, QStyleOptionProgressBar, QApplication, QStyle
)
from PyQt5.QtCore import Qt, QRect
from PyQt5.QtGui import QFont
from models.server_model import ServerModel
from core.worker import DeployWorker


class ProgressBarDelegate(QStyledItemDelegate):
    """进度条委托，用于在表格中显示进度条"""
    
    def paint(self, painter, option, index):
        # 获取进度值
        progress = index.data(Qt.DisplayRole)
        
        if progress == "-" or progress is None:
            # 未开始，显示默认文本
            super().paint(painter, option, index)
            return
        
        if progress == "失败":
            # 失败状态，显示红色背景
            painter.save()
            painter.fillRect(option.rect, Qt.red)
            painter.setPen(Qt.white)
            painter.drawText(option.rect, Qt.AlignCenter, "失败")
            painter.restore()
            return
        
        # 解析进度百分比
        try:
            percent = int(progress.replace("%", ""))
        except:
            super().paint(painter, option, index)
            return
        
        # 绘制进度条
        progress_bar_option = QStyleOptionProgressBar()
        progress_bar_option.rect = option.rect
        progress_bar_option.minimum = 0
        progress_bar_option.maximum = 100
        progress_bar_option.progress = percent
        progress_bar_option.text = f"{percent}%"
        progress_bar_option.textVisible = True
        
        QApplication.style().drawControl(
            QStyle.CE_ProgressBar, progress_bar_option, painter
        )


class AddServerDialog(QDialog):
    """添加服务器对话框"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("添加服务器")
        self.setMinimumWidth(300)
        
        layout = QFormLayout(self)
        
        self.ip_edit = QLineEdit()
        self.ip_edit.setPlaceholderText("192.168.1.100")
        layout.addRow("IP 地址:", self.ip_edit)
        
        self.user_edit = QLineEdit()
        self.user_edit.setText("root")
        layout.addRow("用户名:", self.user_edit)
        
        self.pwd_edit = QLineEdit()
        self.pwd_edit.setEchoMode(QLineEdit.Password)
        layout.addRow("密码:", self.pwd_edit)
        
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
    
    def get_data(self):
        return (
            self.ip_edit.text().strip(),
            self.user_edit.text().strip(),
            self.pwd_edit.text()
        )


class MainWindow(QMainWindow):
    """主窗口"""
    
    def __init__(self):
        super().__init__()
        self.worker = None
        self.source_folder = ""
        self.init_ui()
    
    def init_ui(self):
        self.setWindowTitle("部署工具 v1.0")
        self.setMinimumSize(800, 600)
        
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        
        # 文件选择区
        layout.addWidget(self._create_file_group())
        
        # 服务器列表区
        layout.addWidget(self._create_server_group())
        
        # 操作按钮区
        layout.addWidget(self._create_action_group())
        
        # 日志区
        layout.addWidget(self._create_log_group())
    
    def _create_file_group(self):
        group = QGroupBox("文件选择")
        layout = QHBoxLayout(group)
        
        layout.addWidget(QLabel("源文件夹:"))
        self.folder_edit = QLineEdit()
        self.folder_edit.setReadOnly(True)
        self.folder_edit.setPlaceholderText("选择要部署的文件夹...")
        layout.addWidget(self.folder_edit, 1)
        
        btn = QPushButton("浏览...")
        btn.clicked.connect(self._select_folder)
        layout.addWidget(btn)
        
        return group
    
    def _create_server_group(self):
        group = QGroupBox("服务器列表")
        layout = QVBoxLayout(group)
        
        # 按钮行
        btn_layout = QHBoxLayout()
        
        btn_load = QPushButton("加载 CSV")
        btn_load.clicked.connect(self._load_csv)
        btn_layout.addWidget(btn_load)
        
        btn_add = QPushButton("添加")
        btn_add.clicked.connect(self._add_server)
        btn_layout.addWidget(btn_add)
        
        btn_remove = QPushButton("删除")
        btn_remove.clicked.connect(self._remove_server)
        btn_layout.addWidget(btn_remove)
        
        btn_clear = QPushButton("清空")
        btn_clear.clicked.connect(self._clear_servers)
        btn_layout.addWidget(btn_clear)
        
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        # 表格
        self.server_model = ServerModel()
        self.server_table = QTableView()
        self.server_table.setModel(self.server_model)
        self.server_table.setSelectionBehavior(QTableView.SelectRows)
        self.server_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.server_table.setMinimumHeight(150)
        
        # 为上传进度列设置进度条委托
        self.progress_delegate = ProgressBarDelegate()
        self.server_table.setItemDelegateForColumn(3, self.progress_delegate)
        
        layout.addWidget(self.server_table)
        
        return group

    def _create_action_group(self):
        group = QGroupBox("操作")
        layout = QHBoxLayout(group)
        
        self.btn_start = QPushButton("开始部署")
        self.btn_start.setMinimumHeight(40)
        self.btn_start.clicked.connect(self._start_deploy)
        layout.addWidget(self.btn_start)
        
        self.btn_stop = QPushButton("停止")
        self.btn_stop.setMinimumHeight(40)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop_deploy)
        layout.addWidget(self.btn_stop)
        
        layout.addStretch()
        
        layout.addWidget(QLabel("并发数:"))
        self.concurrent_spin = QSpinBox()
        self.concurrent_spin.setRange(1, 50)
        self.concurrent_spin.setValue(10)
        layout.addWidget(self.concurrent_spin)
        
        layout.addStretch()
        
        self.progress_label = QLabel("进度: 0/0")
        layout.addWidget(self.progress_label)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimumWidth(200)
        layout.addWidget(self.progress_bar)
        
        return group
    
    def _create_log_group(self):
        group = QGroupBox("日志")
        layout = QVBoxLayout(group)
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 9))
        layout.addWidget(self.log_text)
        
        return group
    
    # ========== 槽函数 ==========
    
    def _select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择文件夹")
        if folder:
            self.source_folder = folder
            self.folder_edit.setText(folder)
    
    def _load_csv(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择 CSV 文件", "", "CSV Files (*.csv)"
        )
        if path:
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    reader = csv.DictReader(f)
                    self.server_model.clear()
                    count = 0
                    for row in reader:
                        self.server_model.add_server(
                            str(row['ip']),
                            str(row['username']),
                            str(row['password'])
                        )
                        count += 1
                self._log(f"[INFO] 已加载 {count} 台服务器")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"加载 CSV 失败: {e}")
    
    def _add_server(self):
        dialog = AddServerDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            ip, user, pwd = dialog.get_data()
            if ip:
                self.server_model.add_server(ip, user, pwd)
    
    def _remove_server(self):
        indexes = self.server_table.selectionModel().selectedRows()
        for idx in sorted(indexes, reverse=True):
            self.server_model.remove_server(idx.row())
    
    def _clear_servers(self):
        self.server_model.clear()

    def _start_deploy(self):
        # 验证
        if not self.source_folder:
            QMessageBox.warning(self, "警告", "请先选择源文件夹")
            return
        
        servers = self.server_model.get_all_servers()
        if not servers:
            QMessageBox.warning(self, "警告", "请先添加服务器")
            return
        
        # 重置状态
        self.server_model.reset_all_status()
        self.log_text.clear()
        self.progress_bar.setValue(0)
        self.progress_bar.setMaximum(len(servers))
        
        # 创建工作线程
        self.worker = DeployWorker(
            servers=servers,
            source_folder=self.source_folder,
            max_concurrent=self.concurrent_spin.value()
        )
        self.worker.log_signal.connect(self._log)
        self.worker.status_signal.connect(self._update_status)
        self.worker.progress_signal.connect(self._update_progress)
        self.worker.upload_progress_signal.connect(self._update_upload_progress)
        self.worker.finished_signal.connect(self._on_finished)
        
        # 更新 UI 状态
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        
        self.worker.start()
    
    def _stop_deploy(self):
        if self.worker:
            self._log("[WARN] 正在停止部署...")
            self.worker.stop()
    
    def _log(self, msg):
        self.log_text.append(msg)
        # 滚动到底部
        scrollbar = self.log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
    
    def _update_status(self, ip, status):
        self.server_model.update_status(ip, status)
    
    def _update_upload_progress(self, ip, progress):
        self.server_model.update_upload_progress(ip, progress)
    
    def _update_progress(self, current, total):
        self.progress_bar.setValue(current)
        self.progress_label.setText(f"进度: {current}/{total}")
    
    def _on_finished(self, success):
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.worker = None
        
        if success:
            QMessageBox.information(self, "完成", "所有服务器部署成功!")
        else:
            QMessageBox.warning(self, "完成", "部署已完成，部分服务器可能失败")
    
    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            reply = QMessageBox.question(
                self, "确认", "部署正在进行中，确定要退出吗?",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self._log("[WARN] 正在强制停止部署...")
                self.worker.force_stop()
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()
