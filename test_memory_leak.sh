#!/bin/bash
# 内存泄漏测试启动脚本
# 在远程服务器上运行此脚本

set -e

echo "=== 内存泄漏测试环境准备 ==="

# 检查Python版本
echo "检查Python环境..."
python3 --version

# 检查pip
echo "检查pip..."
if command -v pip3 &> /dev/null; then
    PIP_CMD="pip3"
elif command -v pip &> /dev/null; then
    PIP_CMD="pip"
else
    echo "警告: 未找到pip命令"
    echo "尝试安装pip..."
    if command -v apt-get &> /dev/null; then
        sudo apt-get update
        sudo apt-get install -y python3-pip python3-numpy python3-scipy
        PIP_CMD="pip3"
    elif command -v yum &> /dev/null; then
        sudo yum install -y python3-pip python3-numpy python3-scipy
        PIP_CMD="pip3"
    else
        echo "错误: 无法自动安装pip，请手动安装"
        echo "然后运行: pip3 install numpy scipy"
        exit 1
    fi
fi

echo "使用pip命令: $PIP_CMD"

# 检查并安装依赖
echo "检查Python依赖..."

# 尝试使用系统包管理器安装（更可靠）
if command -v apt-get &> /dev/null; then
    echo "使用apt-get安装numpy和scipy..."
    sudo apt-get update
    sudo apt-get install -y python3-numpy python3-scipy || {
        echo "apt-get安装失败，尝试使用pip..."
        $PIP_CMD install numpy scipy --user
    }
elif command -v yum &> /dev/null; then
    echo "使用yum安装numpy和scipy..."
    sudo yum install -y python3-numpy python3-scipy || {
        echo "yum安装失败，尝试使用pip..."
        $PIP_CMD install numpy scipy --user
    }
else
    echo "尝试使用pip安装numpy和scipy..."
    $PIP_CMD install numpy scipy --user
fi

# 验证依赖
echo "验证依赖安装..."
python3 -c "import numpy; import scipy; print('numpy版本:', numpy.__version__); print('scipy版本:', scipy.__version__)"

# 编译C测试程序
echo "编译内存泄漏测试程序..."
if [ -f "memory_leak_test.c" ]; then
    gcc -o memory_leak_test memory_leak_test.c
    echo "编译成功: memory_leak_test"
else
    echo "错误: 找不到 memory_leak_test.c"
    exit 1
fi

# 检查所有文件
echo ""
echo "=== 检查测试文件 ==="
ls -la memory_monitor.py memory_leak_test.c memory_leak_test 2>/dev/null || true

echo ""
echo "=== 环境准备完成 ==="
echo ""
echo "使用方法:"
echo "1. 先在一个终端运行测试程序: ./memory_leak_test"
echo "   它会显示自己的PID，比如: PID: 12345"
echo ""
echo "2. 在另一个终端运行监控工具:"
echo "   python3 memory_monitor.py <PID> -i 2 -m 10"
echo ""
echo "参数说明:"
echo "   -i 2: 每2秒采样一次（默认5秒）"
echo "   -m 10: 累计10个样本后开始分析（默认10）"
echo ""
echo "预计在采集约10-20个样本（20-40秒）后，会检测到内存泄漏并发出警告。"
