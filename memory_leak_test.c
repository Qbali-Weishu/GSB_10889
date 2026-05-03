/*
 * 内存泄漏测试程序
 * 每秒malloc 1KB不释放，用于测试内存泄漏监听工具
 * 优化版本：适合后台运行
 */

#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <signal.h>
#include <string.h>

#define ALLOCATION_SIZE 1024  // 每次分配1KB
#define ALLOCATION_INTERVAL 1  // 每秒分配一次

static void **allocations = NULL;
static size_t allocation_count = 0;
static size_t allocation_capacity = 0;
static volatile sig_atomic_t keep_running = 1;

void handle_signal(int sig) {
    keep_running = 0;
    fprintf(stderr, "\n[PID %d] 接收到信号 %d，总共分配了 %zu KB\n", 
            getpid(), sig, allocation_count * ALLOCATION_SIZE / 1024);
}

int main(int argc, char *argv[]) {
    int run_seconds = 0;  // 0 = 无限运行
    
    if (argc > 1) {
        run_seconds = atoi(argv[1]);
    }
    
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
    
    signal(SIGINT, handle_signal);
    signal(SIGTERM, handle_signal);
    signal(SIGHUP, SIG_IGN);  // 忽略挂起信号
    
    fprintf(stderr, "ML_TEST_STARTED PID:%d\n", getpid());
    fprintf(stderr, "每秒分配 %d 字节，持续分配不释放\n", ALLOCATION_SIZE);
    
    allocation_capacity = 1024 * 1024;  // 100万指针容量
    allocations = (void **)malloc(allocation_capacity * sizeof(void *));
    if (allocations == NULL) {
        fprintf(stderr, "内存分配失败\n");
        return 1;
    }
    
    int iterations = 0;
    time_t start_time = time(NULL);
    
    while (keep_running) {
        if (run_seconds > 0 && (time(NULL) - start_time) >= run_seconds) {
            fprintf(stderr, "达到指定运行时间 %d 秒，停止\n", run_seconds);
            break;
        }
        
        if (allocation_count >= allocation_capacity) {
            size_t new_capacity = allocation_capacity * 2;
            void **new_allocations = (void **)realloc(allocations, new_capacity * sizeof(void *));
            if (new_allocations == NULL) {
                fprintf(stderr, "扩展指针数组失败，继续运行但不保存新指针\n");
            } else {
                allocations = new_allocations;
                allocation_capacity = new_capacity;
            }
        }
        
        void *ptr = malloc(ALLOCATION_SIZE);
        if (ptr == NULL) {
            fprintf(stderr, "malloc失败\n");
            sleep(1);
            continue;
        }
        
        memset(ptr, 0xAA, ALLOCATION_SIZE);
        
        if (allocation_count < allocation_capacity) {
            allocations[allocation_count] = ptr;
        }
        
        allocation_count++;
        iterations++;
        
        if (iterations % 10 == 0) {
            fprintf(stderr, "ML_PROGRESS count:%zu kb:%zu\n", 
                    allocation_count, allocation_count * ALLOCATION_SIZE / 1024);
        }
        
        sleep(ALLOCATION_INTERVAL);
    }
    
    fprintf(stderr, "ML_TEST_ENDED total_kb:%zu\n", allocation_count * ALLOCATION_SIZE / 1024);
    
    if (allocations != NULL) {
        free(allocations);
    }
    
    return 0;
}
