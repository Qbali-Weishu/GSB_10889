#!/usr/bin/env python3
"""
简单的测试执行脚本
上传文件到服务器，编译，然后执行服务器端 master 脚本
"""

import os
import sys
import time
from dotenv import load_dotenv

try:
    import paramiko
    from paramiko.ssh_exception import SSHException, AuthenticationException
except ImportError:
    print("错误: 缺少 paramiko 库")
    print("请先安装: pip install paramiko python-dotenv")
    sys.exit(1)


def main():
    print("="*60)
    print("内存泄漏测试 - 一键执行")
    print("="*60)
    
    # 加载环境变量
    print("\n加载环境变量...")
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    
    if not os.path.exists(env_path):
        print(f"✗ 找不到 .env 文件: {env_path}")
        sys.exit(1)
    
    load_dotenv(env_path)
    
    host = os.getenv('host')
    username = os.getenv('username')
    password = os.getenv('password')
    
    if not all([host, username, password]):
        print("✗ .env 文件缺少必要配置: host, username, password")
        sys.exit(1)
    
    print(f"✓ 配置加载成功")
    print(f"  主机: {host}")
    print(f"  用户: {username}")
    
    # 连接
    print(f"\n正在连接到 {username}@{host}...")
    ssh_client = paramiko.SSHClient()
    ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    try:
        ssh_client.connect(
            hostname=host,
            username=username,
            password=password,
            timeout=10
        )
        sftp = ssh_client.open_sftp()
        print("✓ SSH 连接成功")
    except Exception as e:
        print(f"✗ 连接失败: {e}")
        sys.exit(1)
    
    remote_dir = "/home/ubuntu/memory_leak_test"
    
    try:
        # 创建目录
        print(f"\n创建远程目录: {remote_dir}")
        stdin, stdout, stderr = ssh_client.exec_command(f"mkdir -p {remote_dir}")
        stdout.channel.recv_exit_status()
        print("✓ 目录创建成功")
        
        # 上传文件
        print("\n上传文件...")
        local_dir = os.path.dirname(os.path.abspath(__file__))
        
        files_to_upload = [
            'memory_monitor_simple.py',
            'memory_leak_test.c',
            'server_master.sh'
        ]
        
        for filename in files_to_upload:
            local_path = os.path.join(local_dir, filename)
            if not os.path.exists(local_path):
                print(f"  ✗ 本地文件不存在: {filename}")
                continue
            
            remote_path = f"{remote_dir}/{filename}"
            print(f"  上传: {filename}...")
            sftp.put(local_path, remote_path)
            print(f"    ✓ 成功")
        
        # 设置权限
        print("\n设置文件权限...")
        stdin, stdout, stderr = ssh_client.exec_command(f"chmod +x {remote_dir}/server_master.sh")
        stdout.channel.recv_exit_status()
        print("✓ 权限设置完成")
        
        # 编译 C 程序
        print("\n编译 C 程序...")
        cmd = f"cd {remote_dir} && gcc -o memory_leak_test memory_leak_test.c 2>&1"
        stdin, stdout, stderr = ssh_client.exec_command(cmd)
        exit_code = stdout.channel.recv_exit_status()
        compile_output = stdout.read().decode('utf-8')
        
        if exit_code == 0:
            print("✓ 编译成功")
        else:
            print(f"✗ 编译失败: {compile_output}")
            sys.exit(1)
        
        # 执行 master 脚本
        print("\n" + "="*60)
        print("开始执行测试（约需 3 分钟）...")
        print("="*60)
        
        # 使用 nohup 让脚本在后台运行，但我们会等待它完成
        # 实际上，直接运行并等待输出
        cmd = f"cd {remote_dir} && bash server_master.sh"
        print(f"\n执行命令: {cmd}")
        
        # 执行命令并实时显示输出
        stdin, stdout, stderr = ssh_client.exec_command(cmd, timeout=300)  # 5分钟超时
        
        print("\n========== 服务器输出开始 ==========")
        while not stdout.channel.exit_status_ready():
            if stdout.channel.recv_ready():
                data = stdout.channel.recv(4096).decode('utf-8', errors='replace')
                print(data, end='')
            if stderr.channel.recv_stderr_ready():
                data = stderr.channel.recv_stderr(4096).decode('utf-8', errors='replace')
                print(data, end='')
            time.sleep(0.1)
        
        # 读取剩余输出
        remaining = stdout.read().decode('utf-8', errors='replace')
        if remaining:
            print(remaining, end='')
        
        remaining_err = stderr.read().decode('utf-8', errors='replace')
        if remaining_err:
            print(remaining_err, end='')
        
        exit_code = stdout.channel.recv_exit_status()
        print("\n========== 服务器输出结束 ==========")
        print(f"\n脚本退出码: {exit_code}")
        
        # 检查结果文件
        print("\n" + "="*60)
        print("检查结果文件")
        print("="*60)
        
        # 获取 monitor_output.log
        try:
            stdin, stdout, stderr = ssh_client.exec_command(f"cat {remote_dir}/monitor_output.log 2>/dev/null")
            log_content = stdout.read().decode('utf-8')
            
            # 检查是否有严重警告
            if "严重警告" in log_content:
                print("\n" + "✅" * 20)
                print("✅ 测试成功！监控工具检测到了内存泄漏！")
                print("✅" * 20)
                
                # 提取关键信息
                import re
                r2_matches = re.findall(r'R².*?[:：]\s*([0-9.]+)', log_content)
                if r2_matches:
                    max_r2 = max(float(m) for m in r2_matches)
                    print(f"\n最大 R² 值: {max_r2:.4f}")
                    if max_r2 >= 0.9:
                        print("判定: 极强的线性趋势（确认为泄漏）")
                
                # 显示最后部分的警告
                print("\n关键告警信息:")
                lines = log_content.strip().split('\n')
                for line in lines:
                    if "严重警告" in line or "警告" in line or "R²" in line or "增长率" in line:
                        print(f"  {line}")
            else:
                print("\n⚠️  未检测到严重警告，可能需要更长测试时间")
                
        except Exception as e:
            print(f"读取日志失败: {e}")
        
        # 列出生成的文件
        print("\n生成的文件:")
        stdin, stdout, stderr = ssh_client.exec_command(f"ls -la {remote_dir}/memory_stats_*.csv 2>/dev/null || echo '无CSV文件'")
        print(stdout.read().decode('utf-8'))
        
    finally:
        # 清理：停止可能运行的进程
        print("\n清理服务器进程...")
        try:
            ssh_client.exec_command("pkill -f memory_leak_test 2>/dev/null; pkill -f memory_monitor 2>/dev/null")
        except:
            pass
        
        sftp.close()
        ssh_client.close()
        print("✓ SSH 连接已关闭")
    
    print("\n" + "="*60)
    print("测试完成！")
    print("="*60)


if __name__ == '__main__':
    main()
