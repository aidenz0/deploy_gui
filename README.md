# 部署工具 GUI

基于 PyQt5 的服务器批量部署工具。

## 安装依赖

```bash
cd deploy_gui
pip install -r requirements.txt
```

## 运行

```bash
python main.py
```

## 打包为 EXE

```bash
# 方式一：使用 spec 文件
pyinstaller build.spec

# 方式二：命令行
pyinstaller --onefile --windowed --name DeployTool main.py
```

打包后的 exe 文件在 `dist/` 目录下。

## 使用说明

1. 选择要部署的源文件夹
2. 加载 CSV 或手动添加服务器
3. 设置并发数
4. 点击"开始部署"

CSV 格式示例：
```csv
ip,username,password
192.168.1.100,root,123456
192.168.1.101,root,123456
```
