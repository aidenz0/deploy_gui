#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
服务器列表数据模型
"""
from PyQt5.QtCore import Qt, QAbstractTableModel, QModelIndex
from PyQt5.QtGui import QColor


class ServerModel(QAbstractTableModel):
    """服务器列表表格模型"""
    
    HEADERS = ["IP", "用户名", "密码", "上传进度", "状态"]
    STATUS_WAITING = "等待中"
    STATUS_DEPLOYING = "部署中..."
    STATUS_SUCCESS = "成功"
    STATUS_FAILED = "失败"
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._data = []  # [(ip, username, password, upload_progress, status), ...]
    
    def rowCount(self, parent=QModelIndex()):
        return len(self._data)
    
    def columnCount(self, parent=QModelIndex()):
        return len(self.HEADERS)
    
    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        if role == Qt.DisplayRole:
            value = self._data[row][col]
            if col == 2:  # 密码列显示星号
                return "*" * len(str(value))
            if col == 3:  # 上传进度列
                progress = self._data[row][3]
                if progress < 0:
                    return "失败"
                elif progress == 0:
                    return "-"
                else:
                    return f"{progress}%"
            return value
        elif role == Qt.BackgroundRole:
            status = self._data[row][4]
            if status == self.STATUS_SUCCESS:
                return QColor(200, 255, 200)
            elif "失败" in status:
                return QColor(255, 200, 200)
            elif status == self.STATUS_DEPLOYING:
                return QColor(255, 255, 200)
        return None
    
    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.HEADERS[section]
        return None
    
    def flags(self, index):
        return Qt.ItemIsEnabled | Qt.ItemIsSelectable

    def add_server(self, ip, username, password):
        """添加服务器"""
        row = len(self._data)
        self.beginInsertRows(QModelIndex(), row, row)
        self._data.append([ip, username, password, 0, self.STATUS_WAITING])
        self.endInsertRows()
    
    def remove_server(self, row):
        """删除服务器"""
        if 0 <= row < len(self._data):
            self.beginRemoveRows(QModelIndex(), row, row)
            self._data.pop(row)
            self.endRemoveRows()
    
    def clear(self):
        """清空所有服务器"""
        self.beginResetModel()
        self._data.clear()
        self.endResetModel()
    
    def update_status(self, ip, status):
        """更新服务器状态"""
        for row, item in enumerate(self._data):
            if item[0] == ip:
                self._data[row][4] = status
                idx = self.index(row, 4)
                self.dataChanged.emit(idx, idx)
                break
    
    def update_upload_progress(self, ip, progress):
        """更新上传进度"""
        for row, item in enumerate(self._data):
            if item[0] == ip:
                self._data[row][3] = progress
                idx = self.index(row, 3)
                self.dataChanged.emit(idx, idx)
                break
    
    def reset_all_status(self):
        """重置所有状态为等待中"""
        for row in range(len(self._data)):
            self._data[row][3] = 0  # 重置进度
            self._data[row][4] = self.STATUS_WAITING
        if self._data:
            self.dataChanged.emit(
                self.index(0, 3), 
                self.index(len(self._data) - 1, 4)
            )
    
    def get_all_servers(self):
        """获取所有服务器信息"""
        return [
            {"ip": row[0], "username": row[1], "password": row[2]}
            for row in self._data
        ]
    
    def get_real_password(self, row):
        """获取真实密码"""
        if 0 <= row < len(self._data):
            return self._data[row][2]
        return None
