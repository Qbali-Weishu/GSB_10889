#!/bin/bash
# 服务器端主控脚本
# 自动启动内存泄漏测试程序和监控工具，收集结果

set -e

echo "========================================"
echo "内存泄漏测试 - 服务器端主控脚本"
echo "========================================"

# 配置
TEST_DURATION=150  # 测试总时长（秒）
SAMPLE_INTERVAL=2   # 采样间隔（秒）
WORK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "工作目录: $WORK_DIR"
cd "$WORK_DIR"

# 检查文件
echo ""
echo "检查必要文件..."
for f in memory_leak_test memory_monitor_simple.py; do
    if [[ ! -f "$f" ]]; then
        echo "错误: 找不到 $f"
        exit 1
    fi
done
echo "✓ 所有文件就绪"

# 停止可能存在的旧进程
echo ""
echo "清理旧进程..."
pkill -f "memory_leak_test" 2>/dev/null || true
pkill -f "memory_monitor" 2>/dev/null || true
sleep 1

# 启动内存泄漏测试程序（后台运行）
echo ""
echo "启动内存泄漏测试程序..."
./memory_leak_test > test_output.log 2>&1 &
TEST_PID=$!
echo "测试程序 PID: $TEST_PID"

# 等待程序启动并验证
sleep 2
if ps -p "$TEST_PID" > /dev/null 2>&1; then
    echo "✓ 测试程序正在运行"
else
    echo "✗ 测试程序未能启动"
    echo "程序输出:"
    cat test_output.log 2>/dev/null || true
    exit 1
fi

# 显示程序输出
echo ""
echo "程序输出:"
cat test_output.log 2>/dev/null || true

# 等待几秒钟让程序分配一些内存
echo ""
echo "等待 5 秒让程序开始分配内存..."
sleep 5

# 启动监控工具
echo ""
echo "========================================"
echo "启动内存监控工具"
echo "========================================"
echo "目标 PID: $TEST_PID"
echo "采样间隔: $SAMPLE_INTERVAL 秒"
echo "测试时长: $TEST_DURATION 秒"
echo ""

# 运行监控工具，使用 timeout 限制时间
timeout "$TEST_DURATION" python3 memory_monitor_simple.py \
    "$TEST_PID" \
    -i "$SAMPLE_INTERVAL" \
    -m 5 \
    -t 0.85 \
    > monitor_output.log 2>&1 || true

echo ""
echo "========================================"
echo "监控结束，正在分析结果..."
echo "========================================"

# 显示监控输出
echo ""
echo "=== 监控输出 ==="
cat monitor_output.log

# 检查是否有告警
echo ""
echo "========================================"
echo "结果分析"
echo "========================================"

if grep -q "严重警告" monitor_output.log 2>/dev/null; then
    echo ""
    echo "✅ 测试成功！检测到【严重警告】"
    echo "监控工具正确识别了内存泄漏！"
    echo ""
    echo "泄漏检测结果:"
    grep -E "(严重警告|R²|增长率|RSS增长)" monitor_output.log | tail -10
elif grep -q "警告" monitor_output.log 2>/dev/null; then
    echo ""
    echo "⚠️  检测到【警告】"
    grep -E "(警告|R²|增长率)" monitor_output.log | tail -10
else
    echo ""
    echo "❌ 未检测到警告"
    echo "可能原因：测试时间不够长，或程序异常"
fi

# 停止测试程序
echo ""
echo "========================================"
echo "清理"
echo "========================================"
if ps -p "$TEST_PID" > /dev/null 2>&1; then
    echo "停止测试程序 (PID: $TEST_PID)..."
    kill "$TEST_PID" 2>/dev/null || true
    sleep 1
    if ps -p "$TEST_PID" > /dev/null 2>&1; then
        kill -9 "$TEST_PID" 2>/dev/null || true
    fi
fi

# 列出生成的文件
echo ""
echo "生成的文件:"
ls -la memory_stats_*.csv test_output.log monitor_output.log 2>/dev/null || echo "  （无CSV文件）"

echo ""
echo "========================================"
echo "测试完成"
echo "========================================"
