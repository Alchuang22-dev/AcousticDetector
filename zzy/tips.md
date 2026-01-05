# 录制的前100ms时间读不到数值
+ 开两个线程，保证声卡常开

# 信号冲突导致server与client等待时间长
+ chirp信号测距+tone信号追踪
+ 设计正交信号
+ 在第一次测距后，协调server与client的发送slot，减少等待时间