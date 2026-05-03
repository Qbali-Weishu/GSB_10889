#!/usr/bin/env python3
"""
自动化部署和测试脚本
将内存泄漏测试工具部署到远程服务器并执行测试
"""

import subprocess
import sys
import os
import time
import re
from dotenv import load_dotenv

def load_env():
    """加载环境变量"""
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    if os.path.exists(env_path):
        load_dotenv(env_path)
        return {
            'host': os.getenv('host'),
            'username': os.getenv('username'),
            'password': os.getenv('password')
        }
    else:
        print(f"错误: 找不到环境变量文件: {env_path}")
        return None

def run_ssh_command(host, username, password, command, timeout=30):
    """通过SSH执行命令"""
    try:
        # 使用sshpass进行密码认证
        ssh_cmd = [
            'sshpass', '-p', password,
            'ssh', '-o', 'StrictHostKeyChecking=no',
            '-o', 'ConnectTimeout=10',
            f'{username}@{host}',
            command
        ]
        
        result = subprocess.run(
            ssh_cmd,
            capture_output=True,
            text=True,
            timeout=timeout
        )
        
        return {
            'success': result.returncode == 0,
            'stdout': result.stdout,
            'stderr': result.stderr,
            'returncode': result.returncode
        }
    except subprocess.TimeoutExpired:
        return {'success': False, 'error': '命令超时'}
    except Exception as e:
        return {'success': False, 'error': str(e)}

def scp_transfer(host, username, password, local_file, remote_dir):
    """通过SCP传输文件"""
    try:
        scp_cmd = [
            'sshpass', '-p', password,
            'scp', '-o', 'StrictHostKeyChecking=no',
            local_file,
            f'{username}@{host}:{remote_dir}'
        ]
        
        result = subprocess.run(
            scp_cmd,
            capture_output=True,
            text=True
        )
        
        return result.returncode == 0, result.stderr
    except Exception as e:
        return False, str(e)

def check_sshpass():
    """检查sshpass是否安装"""
    try:
        subprocess.run(['sshpass', '-V'], capture_output=True)
        return True
    except FileNotFoundError:
        return False

def main():
    print("="*60)
    print("内存泄漏测试 - 自动化部署脚本")
    print("="*60)
    
    # 加载环境变量
    env = load_env()
    if not env:
        print("无法加载环境变量，请确保.env文件存在且配置正确")
        print("需要配置: host, username, password")
        sys.exit(1)
    
    host = env['host']
    username = env['username']
    password = env['password']
    
    print(f"目标服务器: {username}@{host}")
    print()
    
    # 检查sshpass
    if not check_sshpass():
        print("错误: 系统未安装 sshpass")
        print("请先安装:")
        print("  macOS: brew install hudochenkov/sshpass/sshpass")
        print("  Ubuntu/Debian: sudo apt-get install sshpass")
        print()
        print("或者手动执行以下步骤:")
        print("1. 将以下文件上传到服务器:")
        print("   - memory_monitor.py")
        print("   - memory_leak_test.c")
        print("   - test_memory_leak.sh")
        print()
        print("2. 在服务器上运行:")
        print("   chmod +x test_memory_leak.sh")
        print("   ./test_memory_leak.sh")
        sys.exit(1)
    
    # 测试SSH连接
    print("测试SSH连接...")
    result = run_ssh_command(host, username, password, "echo '连接成功' && whoami")
    if not result['success']:
        print(f"SSH连接失败: {result.get('error', result.get('stderr', '未知错误'))}")
        sys.exit(1)
    print(f"连接成功: {result['stdout'].strip()}")
    print()
    
    # 创建远程目录
    remote_dir = "~/memory_leak_test"
    print(f"创建远程目录: {remote_dir}")
    result = run_ssh_command(host, username, password, f"mkdir -p {remote_dir}")
    if not result['success']:
        print(f"创建目录失败: {result['stderr']}")
        sys.exit(1)
    print("目录创建成功")
    print()
    
    # 上传文件
    local_files = [
        'memory_monitor.py',
        'memory_monitor_simple.py',  # 简化版，不依赖numpy/scipy
        'memory_leak_test.c',
        'test_memory_leak.sh'
    ]
    
    print("上传文件到服务器...")
    for local_file in local_files:
        if not os.path.exists(local_file):
            print(f"警告: 本地文件不存在: {local_file}")
            continue
        
        success, error = scp_transfer(host, username, password, local_file, remote_dir)
        if success:
            print(f"  ✓ 上传成功: {local_file}")
        else:
            print(f"  ✗ 上传失败: {local_file} - {error}")
            sys.exit(1)
    print()
    
    # 检查Python依赖是否已安装
    print("检查服务器上的Python依赖...")
    result = run_ssh_command(
        host, username, password,
        "python3 -c \"import numpy; import scipy; print('OK')\" 2>&1"
    )
    
    deps_installed = result['success'] and 'OK' in result['stdout']
    
    # 编译C程序
    print("编译内存泄漏测试程序...")
    result = run_ssh_command(
        host, username, password,
        f"cd {remote_dir} && gcc -o memory_leak_test memory_leak_test.c"
    )
    if result['success']:
        print("✓ 编译成功")
    else:
        print(f"编译失败: {result['stderr']}")
        print("请确保服务器上已安装gcc: sudo apt-get install gcc")
    
    print()
    print("="*60)
    print("部署完成!")
    print("="*60)
    print()
    print("提供了两个版本的监控工具:")
    print("  1. memory_monitor.py - 完整版（需要numpy和scipy）")
    print("  2. memory_monitor_simple.py - 简化版（只使用Python标准库）✅ 推荐")
    print()
    print("下一步操作:")
    print(f"1. SSH连接到服务器: ssh {username}@{host}")
    print(f"2. 进入测试目录: cd {remote_dir}")
    print()
    print("3. 在第一个终端启动内存泄漏测试程序:")
    print("   ./memory_leak_test")
    print("   注意记录显示的 PID (如: PID: 12345)")
    print()
    print("4. 在第二个终端启动内存监控工具（使用简化版，无需安装依赖）:")
    print("   python3 memory_monitor_simple.py <PID> -i 2 -m 10")
    print()
    print("参数说明:")
    print("   -i 2: 每2秒采样一次（默认5秒）")
    print("   -m 10: 累计10个样本后开始分析（默认10）")
    print("   -t 0.9: R²告警阈值，默认0.9")
    print()
    print("预计结果:")
    print("   测试程序每秒分配1KB内存不释放，内存会持续线性增长。")
    print("   监控工具采集约10-20个样本后（20-40秒），会检测到")
    print("   内存持续增长，R²值接近1.0，并发出【严重警告】。")
    print()
    print("按 Ctrl+C 可停止任何一个程序。")
    print()
    print("CSV输出文件:")
    print("   监控数据会保存到 memory_stats_<PID>_<时间戳>.csv")
    print("   包含: 时间戳、RSS、VSZ、PSS、增长率、R²值、告警级别等")


if __name__ == '__main__':
    main()
