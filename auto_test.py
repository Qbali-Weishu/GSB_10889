#!/usr/bin/env python3
"""
完全自动化的内存泄漏测试脚本
使用 paramiko 处理 SSH 连接，支持特殊字符密码和 sudo 交互
"""

import os
import sys
import time
import re
from dotenv import load_dotenv

try:
    import paramiko
    from paramiko.ssh_exception import SSHException, AuthenticationException
except ImportError:
    print("错误: 缺少 paramiko 库")
    print("请先安装: pip install paramiko")
    sys.exit(1)


class AutoMemoryLeakTest:
    def __init__(self, host, username, password, sudo_password=None):
        self.host = host
        self.username = username
        self.password = password
        self.sudo_password = sudo_password or password
        self.ssh_client = None
        self.sftp = None
        self.remote_dir = "/home/ubuntu/memory_leak_test"
        self.test_pid = None
        
    def connect(self):
        """建立 SSH 连接"""
        print(f"正在连接到 {self.username}@{self.host}...")
        
        try:
            self.ssh_client = paramiko.SSHClient()
            self.ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            
            self.ssh_client.connect(
                hostname=self.host,
                username=self.username,
                password=self.password,
                timeout=10
            )
            
            self.sftp = self.ssh_client.open_sftp()
            print("✓ SSH 连接成功")
            return True
            
        except AuthenticationException:
            print(f"✗ 认证失败，请检查用户名和密码")
            return False
        except SSHException as e:
            print(f"✗ SSH 连接错误: {e}")
            return False
        except Exception as e:
            print(f"✗ 连接错误: {e}")
            return False
    
    def run_command(self, command, timeout=30, sudo=False, get_pty=True):
        """执行命令，支持 sudo"""
        if sudo:
            # 使用 sudo -S 从标准输入读取密码
            command = f"echo '{self.sudo_password}' | sudo -S {command}"
        
        try:
            stdin, stdout, stderr = self.ssh_client.exec_command(
                command,
                timeout=timeout,
                get_pty=get_pty
            )
            
            stdout_str = stdout.read().decode('utf-8', errors='replace')
            stderr_str = stderr.read().decode('utf-8', errors='replace')
            exit_code = stdout.channel.recv_exit_status()
            
            return {
                'success': exit_code == 0,
                'stdout': stdout_str,
                'stderr': stderr_str,
                'exit_code': exit_code
            }
            
        except Exception as e:
            return {
                'success': False,
                'stdout': '',
                'stderr': str(e),
                'exit_code': -1
            }
    
    def run_command_interactive(self, command, sudo=False, timeout=60):
        """执行交互式命令，用于需要等待输出的情况"""
        try:
            channel = self.ssh_client.invoke_shell()
            channel.settimeout(timeout)
            
            if sudo:
                full_cmd = f"sudo {command}\n"
            else:
                full_cmd = f"{command}\n"
            
            channel.send(full_cmd)
            
            if sudo:
                time.sleep(0.5)
                channel.send(f"{self.sudo_password}\n")
            
            # 等待命令执行
            output = ""
            end_time = time.time() + timeout
            
            while time.time() < end_time:
                if channel.recv_ready():
                    data = channel.recv(4096).decode('utf-8', errors='replace')
                    output += data
                
                # 检查命令提示符（表示命令执行完成）
                # 这是一个简化的检查
                if re.search(r'[$#] $', output.strip()):
                    break
                    
                time.sleep(0.1)
            
            channel.close()
            
            return {
                'success': True,
                'stdout': output,
                'stderr': '',
                'exit_code': 0
            }
            
        except Exception as e:
            return {
                'success': False,
                'stdout': '',
                'stderr': str(e),
                'exit_code': -1
            }
    
    def upload_file(self, local_path, remote_path):
        """上传文件到服务器"""
        try:
            self.sftp.put(local_path, remote_path)
            return True
        except Exception as e:
            print(f"    上传失败: {e}")
            return False
    
    def prepare_environment(self):
        """准备环境：安装依赖、上传文件、编译"""
        print("\n" + "="*60)
        print("步骤 1: 准备环境")
        print("="*60)
        
        # 创建远程目录
        print("\n创建远程目录...")
        result = self.run_command(f"mkdir -p {self.remote_dir}")
        if not result['success']:
            print(f"✗ 创建目录失败: {result['stderr']}")
            return False
        print("✓ 目录创建成功")
        
        # 上传文件
        print("\n上传文件...")
        local_dir = os.path.dirname(os.path.abspath(__file__))
        
        files_to_upload = [
            'memory_monitor_simple.py',
            'memory_leak_test.c'
        ]
        
        for filename in files_to_upload:
            local_path = os.path.join(local_dir, filename)
            if not os.path.exists(local_path):
                print(f"  ✗ 本地文件不存在: {filename}")
                return False
            
            remote_path = f"{self.remote_dir}/{filename}"
            print(f"  上传: {filename}...")
            
            if self.upload_file(local_path, remote_path):
                print(f"    ✓ 成功")
            else:
                return False
        
        # 检查并安装依赖
        print("\n检查并安装依赖...")
        
        # 检查 Python3
        result = self.run_command("python3 --version")
        if result['success']:
            print(f"  ✓ Python3 已安装: {result['stdout'].strip()}")
        else:
            print("  安装 Python3...")
            result = self.run_command("apt-get update && apt-get install -y python3", sudo=True, timeout=120)
            if not result['success']:
                print(f"    ✗ 安装 Python3 失败: {result['stderr']}")
                return False
            print("    ✓ 成功")
        
        # 检查 gcc
        result = self.run_command("gcc --version")
        if result['success']:
            print(f"  ✓ gcc 已安装: {result['stdout'].split(chr(10))[0]}")
        else:
            print("  安装 gcc...")
            result = self.run_command("apt-get install -y gcc", sudo=True, timeout=120)
            if not result['success']:
                print(f"    ✗ 安装 gcc 失败: {result['stderr']}")
                return False
            print("    ✓ 成功")
        
        # 编译 C 程序
        print("\n编译内存泄漏测试程序...")
        result = self.run_command(f"cd {self.remote_dir} && gcc -o memory_leak_test memory_leak_test.c")
        if not result['success']:
            print(f"✗ 编译失败: {result['stderr']}")
            return False
        print("✓ 编译成功")
        
        return True
    
    def start_test_program(self):
        """启动内存泄漏测试程序（后台运行）并获取 PID"""
        print("\n" + "="*60)
        print("步骤 2: 启动内存泄漏测试程序")
        print("="*60)
        
        # 使用简单的方法：先启动程序，然后用 pgrep 找 PID
        print("\n启动测试程序（后台运行）...")
        
        # 先杀掉可能存在的旧进程
        self.run_command("pkill -f memory_leak_test 2>/dev/null; sleep 1")
        
        # 方法：使用单独的脚本来启动程序并获取PID
        # 创建一个启动脚本
        start_script = f'''#!/bin/bash
cd {self.remote_dir}
./memory_leak_test > test_output.log 2>&1 &
echo "ML_TEST_PID:$!"
'''
        
        # 写入启动脚本
        self.run_command(f"cat > {self.remote_dir}/start_test.sh << 'ENDOFSCRIPT'\n{start_script}\nENDOFSCRIPT")
        self.run_command(f"chmod +x {self.remote_dir}/start_test.sh")
        
        # 执行启动脚本
        result = self.run_command(f"{self.remote_dir}/start_test.sh")
        
        print(f"启动输出: {result['stdout']}")
        print(f"启动错误: {result['stderr']}")
        
        # 从输出提取 PID
        import re
        match = re.search(r'ML_TEST_PID:(\d+)', result['stdout'])
        if match:
            self.test_pid = int(match.group(1))
            print(f"✓ 测试程序已启动，PID: {self.test_pid}")
        else:
            # 如果没有从输出获取到，尝试用 pgrep
            time.sleep(2)
            result = self.run_command("pgrep -f 'memory_leak_test'")
            if result['success'] and result['stdout'].strip():
                lines = result['stdout'].strip().split(chr(10))
                if lines:
                    self.test_pid = int(lines[0].strip())
                    print(f"✓ 通过 pgrep 找到 PID: {self.test_pid}")
        
        # 检查 test_output.log 看程序是否有输出或错误
        time.sleep(1)
        log_result = self.run_command(f"cat {self.remote_dir}/test_output.log")
        print(f"程序输出日志: {log_result['stdout']}")
        if log_result['stderr']:
            print(f"程序错误: {log_result['stderr']}")
        
        # 验证进程是否真的在运行 - 使用 pgrep
        result = self.run_command(f"pgrep -f 'memory_leak_test'")
        print(f"pgrep 结果: {result['stdout']}")
        
        if result['success'] and result['stdout'].strip():
            # 有进程在运行
            lines = result['stdout'].strip().split(chr(10))
            if lines:
                # 如果有多个进程，选择第一个
                found_pid = int(lines[0].strip())
                if not self.test_pid:
                    self.test_pid = found_pid
                
                print(f"✓ 验证进程正在运行，PID: {self.test_pid}")
                
                # 检查进程的内存
                result2 = self.run_command(f"ps -p {self.test_pid} -o pid=,rss=,vsz=,comm=")
                print(f"进程详细信息: {result2['stdout']}")
                
                return True
        
        # 进程似乎没有在运行，检查 test_output.log 是否有崩溃信息
        print("✗ 进程似乎没有在运行或启动后立即退出")
        
        # 尝试直接启动程序在前台运行几秒看输出
        print("\n尝试直接运行程序查看输出...")
        result = self.run_command(f"cd {self.remote_dir} && ./memory_leak_test & sleep 3 && ps aux | grep memory_leak", timeout=10)
        print(f"直接运行结果: {result['stdout']}")
        if result['stderr']:
            print(f"直接运行错误: {result['stderr']}")
        
        # 检查程序是否可执行
        result = self.run_command(f"ls -la {self.remote_dir}/memory_leak_test && file {self.remote_dir}/memory_leak_test")
        print(f"文件信息: {result['stdout']}")
        
        return False
    
    def run_monitor(self, duration_seconds=120, interval=2):
        """运行监控工具指定时间"""
        print("\n" + "="*60)
        print(f"步骤 3: 启动内存监控工具（运行 {duration_seconds} 秒）")
        print("="*60)
        print(f"\n目标 PID: {self.test_pid}")
        print(f"采样间隔: {interval} 秒")
        print(f"测试时长: {duration_seconds} 秒")
        print(f"预计采样数: {duration_seconds // interval}")
        
        # 启动监控程序，让它运行一段时间
        # 使用 timeout 命令限制运行时间
        
        monitor_cmd = f"""
        cd {self.remote_dir} && timeout {duration_seconds} python3 memory_monitor_simple.py \
            {self.test_pid} \
            -i {interval} \
            -m 5 \
            -t 0.85 \
            > monitor_output.log 2>&1
        echo "EXIT_CODE:$?"
        """
        
        print(f"\n启动监控工具...")
        print(f"预计等待 {duration_seconds} 秒...")
        
        # 执行监控命令
        result = self.run_command(monitor_cmd, timeout=duration_seconds + 30)
        
        print("\n监控结束，正在分析结果...")
        
        # 获取监控输出
        result_log = self.run_command(f"cat {self.remote_dir}/monitor_output.log")
        monitor_output = result_log['stdout'] if result_log['success'] else ""
        
        # 检查是否有告警
        has_critical_warning = "严重警告" in monitor_output or "【严重警告】" in monitor_output
        has_warning = "警告" in monitor_output and "严重警告" not in monitor_output
        
        # 提取 R² 值
        r2_matches = re.findall(r'R².*?[:：]\s*([0-9.]+)', monitor_output)
        r2_values = [float(m) for m in r2_matches if m]
        
        # 提取斜率
        slope_matches = re.findall(r'[斜斜][率率].*?[:：]\s*([0-9.-]+)', monitor_output)
        slope_values = [float(m) for m in slope_matches if m]
        
        # 查看CSV文件是否存在
        csv_check = self.run_command(f"ls -la {self.remote_dir}/memory_stats_*.csv 2>/dev/null || echo 'NO_CSV'")
        csv_files = []
        if "NO_CSV" not in csv_check['stdout']:
            csv_lines = csv_check['stdout'].strip().split(chr(10))
            for line in csv_lines:
                if 'memory_stats_' in line:
                    parts = line.split()
                    if parts:
                        csv_files.append(parts[-1])
        
        return {
            'has_critical_warning': has_critical_warning,
            'has_warning': has_warning,
            'r2_values': r2_values,
            'slope_values': slope_values,
            'monitor_output': monitor_output,
            'csv_files': csv_files
        }
    
    def cleanup(self):
        """清理：停止测试程序"""
        print("\n" + "="*60)
        print("步骤 4: 清理")
        print("="*60)
        
        if self.test_pid:
            print(f"\n停止测试程序 (PID: {self.test_pid})...")
            result = self.run_command(f"kill -9 {self.test_pid} 2>/dev/null; echo 'Done'")
            print("✓ 已停止")
        
        # 显示文件列表
        print("\n测试结果文件:")
        result = self.run_command(f"ls -la {self.remote_dir}/")
        if result['success']:
            print(result['stdout'])
    
    def close(self):
        """关闭连接"""
        if self.sftp:
            self.sftp.close()
        if self.ssh_client:
            self.ssh_client.close()
        print("\n✓ SSH 连接已关闭")


def main():
    print("="*60)
    print("内存泄漏测试 - 完全自动化版本")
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
    
    # 创建测试实例
    tester = AutoMemoryLeakTest(host, username, password)
    
    try:
        # 连接
        if not tester.connect():
            sys.exit(1)
        
        # 准备环境
        if not tester.prepare_environment():
            sys.exit(1)
        
        # 启动测试程序
        if not tester.start_test_program():
            sys.exit(1)
        
        # 等待几秒钟让测试程序分配一些内存
        print("\n等待 5 秒让测试程序开始分配内存...")
        time.sleep(5)
        
        # 运行监控 2 分钟（120秒）
        result = tester.run_monitor(duration_seconds=120, interval=2)
        
        # 报告结果
        print("\n" + "="*60)
        print("测试结果报告")
        print("="*60)
        
        print(f"\n【关键指标】")
        if result['r2_values']:
            max_r2 = max(result['r2_values'])
            print(f"  最大 R² 值: {max_r2:.4f}")
            if max_r2 >= 0.9:
                print(f"  判定: 极强的线性趋势（高度可疑泄漏）")
            elif max_r2 >= 0.7:
                print(f"  判定: 中等线性趋势")
            else:
                print(f"  判定: 无线性趋势")
        
        if result['slope_values']:
            # 过滤掉负数（表示内存下降）
            positive_slopes = [s for s in result['slope_values'] if s > 0]
            if positive_slopes:
                avg_slope = sum(positive_slopes) / len(positive_slopes)
                print(f"  平均增长率: {avg_slope:.4f} KB/秒")
                print(f"  预计每小时增长: {avg_slope * 3600:.2f} KB = {avg_slope * 3600 / 1024:.2f} MB")
        
        print(f"\n【告警检测】")
        if result['has_critical_warning']:
            print("  ✅ 检测到【严重警告】- 内存泄漏迹象显著！")
            print("     监控工具成功检测到了内存持续线性增长。")
        elif result['has_warning']:
            print("  ⚠️  检测到【警告】- 内存有增长趋势")
        else:
            print("  ❌ 未检测到警告")
            print("     可能原因：测试时间不够长，或监控输出异常")
        
        if result['csv_files']:
            print(f"\n【生成的文件】")
            for csv_file in result['csv_files']:
                print(f"  CSV数据文件: {csv_file}")
        
        # 显示监控输出的关键部分
        print(f"\n【监控输出摘要】")
        output_lines = result['monitor_output'].strip().split(chr(10))
        
        # 找包含警告或分析的行
        important_lines = []
        for line in output_lines:
            if any(keyword in line for keyword in ['警告', '告警', '分析', 'R²', '增长率', '样本', 'RSS', 'PSS']):
                important_lines.append(line)
        
        if important_lines:
            for line in important_lines[-20:]:  # 显示最后20行重要信息
                print(f"  {line}")
        else:
            print("  无法提取摘要，显示最后20行输出:")
            for line in output_lines[-20:]:
                print(f"  {line}")
        
        # 总结
        print("\n" + "="*60)
        print("总结")
        print("="*60)
        
        if result['has_critical_warning']:
            print("""
✓ 测试成功！

监控工具正确检测到了内存泄漏。测试程序每秒分配 1KB 内存不释放，
造成了完美的线性增长趋势。监控工具通过线性拟合分析，发现：
  - 增长率 > 0 (内存持续增长)
  - R² 值接近 1.0 (几乎完美的线性关系)

这证明监控工具能够有效地检测内存泄漏。

实际使用建议：
1. 对于真实服务，建议采样间隔 5-15 分钟
2. 长期观察，确认内存是否确实持续增长
3. 结合代码分析和日志，定位泄漏源头
            """)
        elif result['has_warning']:
            print("""
⚠️  测试部分成功，检测到警告。

可能需要更长的测试时间来确认是否为严重泄漏。
            """)
        else:
            print("""
❌ 测试未能检测到警告。

可能原因：
1. 测试时间不够长
2. 监控输出异常
3. 需要手动检查服务器上的日志文件

建议：
- 查看服务器上的 monitor_output.log 和 test_output.log
- 手动运行监控工具观察输出
            """)
        
        # 清理
        tester.cleanup()
        
    finally:
        tester.close()


if __name__ == '__main__':
    main()
