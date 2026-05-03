#!/usr/bin/env python3
"""
内存泄漏监听工具（简化版，不依赖numpy/scipy）
周期采样特定进程的RSS、VSZ和PSS，保存到CSV，并线性拟合增长率
如果持续增长且R²较高，则发出泄漏告警
"""

import argparse
import csv
import time
import os
import subprocess
import signal
import sys
from datetime import datetime


class SimpleLinearRegression:
    """简单线性回归实现，不依赖外部库"""
    
    def __init__(self, x, y):
        """
        计算线性回归参数 y = slope * x + intercept
        """
        n = len(x)
        if n < 2:
            raise ValueError("至少需要2个数据点")
        
        # 计算平均值
        sum_x = sum(x)
        sum_y = sum(y)
        sum_xy = sum(xi * yi for xi, yi in zip(x, y))
        sum_x2 = sum(xi ** 2 for xi in x)
        sum_y2 = sum(yi ** 2 for yi in y)
        
        # 计算斜率和截距
        numerator = n * sum_xy - sum_x * sum_y
        denominator = n * sum_x2 - sum_x ** 2
        
        if denominator == 0:
            self.slope = 0.0
            self.intercept = sum_y / n
            self.r_value = 0.0
            self.r2 = 0.0
            return
        
        self.slope = numerator / denominator
        self.intercept = (sum_y - self.slope * sum_x) / n
        
        # 计算相关系数 R
        ss_total = sum_y2 - (sum_y ** 2) / n
        ss_residual = sum((yi - (self.slope * xi + self.intercept)) ** 2 
                          for xi, yi in zip(x, y))
        
        if ss_total == 0:
            self.r_value = 0.0
            self.r2 = 0.0
        else:
            self.r2 = 1 - (ss_residual / ss_total)
            # R 值的符号与斜率一致
            self.r_value = (self.r2 ** 0.5) if self.slope >= 0 else -(self.r2 ** 0.5)


class MemoryMonitor:
    def __init__(self, pid, interval=5, csv_file=None, alert_threshold_r2=0.9, alert_min_samples=10):
        self.pid = pid
        self.interval = interval
        self.csv_file = csv_file or f"memory_stats_{pid}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        self.alert_threshold_r2 = alert_threshold_r2
        self.alert_min_samples = alert_min_samples
        self.samples = []
        self.running = True
        self.initial_alert_sent = False
        
        # 注册信号处理
        signal.signal(signal.SIGINT, self.signal_handler)
        signal.signal(signal.SIGTERM, self.signal_handler)
        
    def signal_handler(self, signum, frame):
        """处理终止信号"""
        print(f"\n接收到信号 {signum}，正在停止监控...")
        self.running = False
        
    def get_process_memory(self):
        """获取进程的内存使用情况：RSS、VSZ、PSS"""
        try:
            # 检查进程是否存在
            if not os.path.exists(f"/proc/{self.pid}"):
                print(f"进程 {self.pid} 不存在或已结束")
                return None
            
            # 使用 ps 命令获取 RSS 和 VSZ
            ps_result = subprocess.run(
                ['ps', '-p', str(self.pid), '-o', 'rss=,vsz='],
                capture_output=True,
                text=True
            )
            
            if ps_result.returncode != 0:
                print(f"获取进程 {self.pid} 的内存信息失败")
                return None
            
            output = ps_result.stdout.strip()
            if not output:
                print(f"进程 {self.pid} 没有内存信息")
                return None
            
            parts = output.split()
            if len(parts) < 2:
                print(f"进程 {self.pid} 的内存信息格式异常: {output}")
                return None
            
            rss = int(parts[0])  # KB
            vsz = int(parts[1])  # KB
            
            # 尝试从 /proc/pid/smaps 或 /proc/pid/smaps_rollup 获取 PSS
            pss = self._get_pss()
            
            return {
                'timestamp': time.time(),
                'datetime': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'rss': rss,
                'vsz': vsz,
                'pss': pss
            }
            
        except Exception as e:
            print(f"获取进程内存信息时出错: {e}")
            return None
    
    def _get_pss(self):
        """从 /proc/pid/smaps_rollup 或 /proc/pid/smaps 获取 PSS"""
        try:
            # 优先尝试 smaps_rollup（更高效）
            smaps_rollup_path = f"/proc/{self.pid}/smaps_rollup"
            if os.path.exists(smaps_rollup_path):
                with open(smaps_rollup_path, 'r') as f:
                    for line in f:
                        if line.startswith('Pss:'):
                            parts = line.split()
                            if len(parts) >= 2:
                                return int(parts[1])  # KB
            
            # 尝试 smaps
            smaps_path = f"/proc/{self.pid}/smaps"
            if os.path.exists(smaps_path):
                total_pss = 0
                with open(smaps_path, 'r') as f:
                    for line in f:
                        if line.startswith('Pss:'):
                            parts = line.split()
                            if len(parts) >= 2:
                                total_pss += int(parts[1])
                return total_pss
            
            # 如果都不可用，返回 None
            return None
            
        except Exception as e:
            return None
    
    def init_csv(self):
        """初始化CSV文件"""
        try:
            with open(self.csv_file, 'w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    'timestamp', 'datetime', 'rss_kb', 'vsz_kb', 'pss_kb',
                    'rss_slope', 'vsz_slope', 'pss_slope',
                    'rss_r2', 'vsz_r2', 'pss_r2',
                    'alert_level', 'alert_message'
                ])
            print(f"CSV文件已创建: {self.csv_file}")
        except Exception as e:
            print(f"初始化CSV文件时出错: {e}")
    
    def write_csv(self, sample, analysis=None):
        """写入一行数据到CSV"""
        try:
            with open(self.csv_file, 'a', newline='') as f:
                writer = csv.writer(f)
                
                row = [
                    sample['timestamp'],
                    sample['datetime'],
                    sample['rss'],
                    sample['vsz'],
                    sample['pss'] if sample['pss'] else '',
                ]
                
                if analysis:
                    row.extend([
                        analysis.get('rss_slope', ''),
                        analysis.get('vsz_slope', ''),
                        analysis.get('pss_slope', ''),
                        analysis.get('rss_r2', ''),
                        analysis.get('vsz_r2', ''),
                        analysis.get('pss_r2', ''),
                        analysis.get('alert_level', ''),
                        analysis.get('alert_message', '')
                    ])
                
                writer.writerow(row)
        except Exception as e:
            print(f"写入CSV文件时出错: {e}")
    
    def analyze_memory_trend(self):
        """分析内存使用趋势，进行线性拟合"""
        if len(self.samples) < 2:
            return None
        
        # 提取数据
        timestamps = [s['timestamp'] for s in self.samples]
        rss_values = [s['rss'] for s in self.samples]
        vsz_values = [s['vsz'] for s in self.samples]
        
        # 转换时间为相对时间（秒，从第一个样本开始）
        start_time = timestamps[0]
        relative_time = [t - start_time for t in timestamps]
        
        # 线性拟合
        analysis = {}
        
        try:
            # RSS 拟合
            rss_reg = SimpleLinearRegression(relative_time, rss_values)
            analysis['rss_slope'] = rss_reg.slope  # KB/秒
            analysis['rss_intercept'] = rss_reg.intercept
            analysis['rss_r2'] = rss_reg.r2
            
            # VSZ 拟合
            vsz_reg = SimpleLinearRegression(relative_time, vsz_values)
            analysis['vsz_slope'] = vsz_reg.slope  # KB/秒
            analysis['vsz_intercept'] = vsz_reg.intercept
            analysis['vsz_r2'] = vsz_reg.r2
            
            # PSS 拟合（如果有数据）
            pss_values = [s['pss'] for s in self.samples if s['pss'] is not None]
            if len(pss_values) >= 2 and len(pss_values) == len(self.samples):
                pss_reg = SimpleLinearRegression(relative_time, pss_values)
                analysis['pss_slope'] = pss_reg.slope  # KB/秒
                analysis['pss_intercept'] = pss_reg.intercept
                analysis['pss_r2'] = pss_reg.r2
        
        except Exception as e:
            print(f"线性回归分析出错: {e}")
            return None
        
        # 检测内存泄漏
        analysis = self.detect_leak(analysis)
        
        return analysis
    
    def detect_leak(self, analysis):
        """检测内存泄漏"""
        alert_level = 0  # 0: 正常, 1: 警告, 2: 严重
        alert_messages = []
        
        sample_count = len(self.samples)
        
        # 检查 RSS
        rss_slope = analysis.get('rss_slope', 0)
        rss_r2 = analysis.get('rss_r2', 0)
        
        if sample_count >= self.alert_min_samples:
            if rss_slope > 0:
                if rss_r2 >= self.alert_threshold_r2:
                    alert_level = max(alert_level, 2)
                    alert_messages.append(f"RSS增长趋势显著 (斜率: {rss_slope:.4f} KB/秒, R²: {rss_r2:.4f})")
                elif rss_r2 >= self.alert_threshold_r2 * 0.8:
                    alert_level = max(alert_level, 1)
                    alert_messages.append(f"RSS可能在增长 (斜率: {rss_slope:.4f} KB/秒, R²: {rss_r2:.4f})")
        
        # 检查 PSS（如果有）
        pss_slope = analysis.get('pss_slope', 0)
        pss_r2 = analysis.get('pss_r2', 0)
        
        if sample_count >= self.alert_min_samples and pss_slope > 0:
            if pss_r2 >= self.alert_threshold_r2:
                alert_level = max(alert_level, 2)
                alert_messages.append(f"PSS增长趋势显著 (斜率: {pss_slope:.4f} KB/秒, R²: {pss_r2:.4f})")
            elif pss_r2 >= self.alert_threshold_r2 * 0.8:
                alert_level = max(alert_level, 1)
                alert_messages.append(f"PSS可能在增长 (斜率: {pss_slope:.4f} KB/秒, R²: {pss_r2:.4f})")
        
        analysis['alert_level'] = alert_level
        analysis['alert_message'] = '; '.join(alert_messages) if alert_messages else '正常'
        
        return analysis
    
    def print_analysis(self, analysis):
        """打印分析结果"""
        if not analysis:
            return
        
        sample_count = len(self.samples)
        
        print(f"\n{'='*60}")
        print(f"内存趋势分析 (样本数: {sample_count})")
        print(f"{'='*60}")
        
        print(f"\nRSS (物理内存):")
        print(f"  增长率: {analysis.get('rss_slope', 0):.4f} KB/秒")
        print(f"  R² 值: {analysis.get('rss_r2', 0):.4f}")
        
        print(f"\nVSZ (虚拟内存):")
        print(f"  增长率: {analysis.get('vsz_slope', 0):.4f} KB/秒")
        print(f"  R² 值: {analysis.get('vsz_r2', 0):.4f}")
        
        if 'pss_slope' in analysis:
            print(f"\nPSS (比例集大小):")
            print(f"  增长率: {analysis.get('pss_slope', 0):.4f} KB/秒")
            print(f"  R² 值: {analysis.get('pss_r2', 0):.4f}")
        
        alert_level = analysis.get('alert_level', 0)
        alert_message = analysis.get('alert_message', '正常')
        
        if alert_level == 2:
            print(f"\n⚠️  【严重警告】检测到内存泄漏迹象!")
            print(f"   详情: {alert_message}")
            self.initial_alert_sent = True
        elif alert_level == 1:
            print(f"\n⚠️  【警告】内存使用有增长趋势")
            print(f"   详情: {alert_message}")
        else:
            print(f"\n✅ 内存使用趋势正常")
        
        print(f"{'='*60}\n")
    
    def run(self):
        """运行监控"""
        print(f"开始监控进程 {self.pid} 的内存使用...")
        print(f"采样间隔: {self.interval} 秒")
        print(f"输出文件: {self.csv_file}")
        print(f"告警阈值: R² >= {self.alert_threshold_r2}, 样本数 >= {self.alert_min_samples}")
        print("按 Ctrl+C 停止监控\n")
        
        # 初始化CSV
        self.init_csv()
        
        sample_count = 0
        
        while self.running:
            # 获取内存信息
            memory_info = self.get_process_memory()
            
            if memory_info is None:
                print(f"无法获取进程 {self.pid} 的内存信息，进程可能已结束")
                break
            
            # 保存样本
            self.samples.append(memory_info)
            sample_count += 1
            
            # 分析趋势
            analysis = self.analyze_memory_trend()
            
            # 写入CSV
            self.write_csv(memory_info, analysis)
            
            # 打印当前样本
            pss_display = f"{memory_info['pss']} KB" if memory_info['pss'] else "N/A"
            print(f"[{memory_info['datetime']}] 样本 #{sample_count}: "
                  f"RSS={memory_info['rss']} KB, VSZ={memory_info['vsz']} KB, PSS={pss_display}")
            
            # 定期打印分析结果（每10个样本或首次告警时）
            if sample_count % 10 == 0 or (analysis and analysis.get('alert_level', 0) >= 1 and not self.initial_alert_sent):
                self.print_analysis(analysis)
            
            # 等待下一次采样
            time.sleep(self.interval)
        
        print("\n监控结束")
        print(f"共采集 {len(self.samples)} 个样本")
        
        # 最后进行一次完整分析
        if len(self.samples) >= 2:
            final_analysis = self.analyze_memory_trend()
            self.print_analysis(final_analysis)


def main():
    parser = argparse.ArgumentParser(description='内存泄漏监听工具（简化版）')
    parser.add_argument('pid', type=int, help='要监控的进程ID')
    parser.add_argument('--interval', '-i', type=int, default=5, help='采样间隔（秒），默认5秒')
    parser.add_argument('--output', '-o', type=str, help='输出CSV文件路径')
    parser.add_argument('--threshold', '-t', type=float, default=0.9, help='R²告警阈值，默认0.9')
    parser.add_argument('--min-samples', '-m', type=int, default=10, help='告警所需最小样本数，默认10')
    
    args = parser.parse_args()
    
    # 创建监控器并运行
    monitor = MemoryMonitor(
        pid=args.pid,
        interval=args.interval,
        csv_file=args.output,
        alert_threshold_r2=args.threshold,
        alert_min_samples=args.min_samples
    )
    
    monitor.run()


if __name__ == '__main__':
    main()
