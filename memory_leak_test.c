/*
 * 内存泄漏测试程序
 * 每秒malloc 1KB不释放，用于测试内存泄漏监听工具
 */

#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <signal.h>
#include <string.h>

#define ALLOCATION_SIZE 1024  // 每次分配1KB
#define ALLOCATION_INTERVAL 1  // 每秒分配一次

// 全局变量，用于保存分配的内存指针，防止被优化掉
static void **allocations = NULL;
static size_t allocation_count = 0;
static size_t allocation_capacity = 0;
static volatile sig_atomic_t keep_running = 1;

// 信号处理函数
void handle_signal(int sig) {
    keep_running = 0;
    printf("\n接收到信号 %d，正在停止...\n", sig);
    printf("总共分配了 %zu 次，共计 %zu KB 内存\n", 
           allocation_count, allocation_count * ALLOCATION_SIZE / 1024);
}

int main() {
    // 注册信号处理
    signal(SIGINT, handle_signal);
    signal(SIGTERM, handle_signal);
    
    printf("内存泄漏测试程序启动\n");
    printf("PID: %d\n", getpid());
    printf("每秒分配 %d 字节内存，不释放\n", ALLOCATION_SIZE);
    printf("按 Ctrl+C 停止\n\n");
    
    // 初始化指针数组
    allocation_capacity = 1024;  // 初始容量
    allocations = (void **)malloc(allocation_capacity * sizeof(void *));
    if (allocations == NULL) {
        perror("初始化指针数组失败");
        return 1;
    }
    
    // 主循环
    while (keep_running) {
        // 如果需要，扩展指针数组
        if (allocation_count >= allocation_capacity) {
            size_t new_capacity = allocation_capacity * 2;
            void **new_allocations = (void **)realloc(allocations, new_capacity * sizeof(void *));
            if (new_allocations == NULL) {
                perror("扩展指针数组失败");
                // 继续运行，但不保存指针
            } else {
                allocations = new_allocations;
                allocation_capacity = new_capacity;
            }
        }
        
        // 分配内存
        void *ptr = malloc(ALLOCATION_SIZE);
        if (ptr == NULL) {
            perror("内存分配失败");
            sleep(1);
            continue;
        }
        
        // 写入一些数据，确保内存被实际使用
        memset(ptr, 0xAA, ALLOCATION_SIZE);
        
        // 保存指针，防止被优化掉
        if (allocation_count < allocation_capacity) {
            allocations[allocation_count] = ptr;
        }
        
        allocation_count++;
        
        // 打印进度（每10次打印一次）
        if (allocation_count % 10 == 0) {
            printf("已分配 %zu 次，共计 %zu KB\n", 
                   allocation_count, allocation_count * ALLOCATION_SIZE / 1024);
        }
        
        // 等待1秒
        sleep(ALLOCATION_INTERVAL);
    }
    
    // 清理（虽然不会释放，但为了程序完整性）
    if (allocations != NULL) {
        // 注意：这里不释放分配的内存，故意造成泄漏
        // 只释放指针数组本身
        free(allocations);
    }
    
    printf("程序结束\n");
    return 0;
}
