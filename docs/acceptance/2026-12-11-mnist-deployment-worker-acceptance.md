# 科研复刻Agent部署端Worker真实训练验收文档

## 1. 任务摘要

本任务通过部署到飞书组织中的“科研复刻Agent”创建并执行，用于验证以下完整链路：

```text
飞书机器人任务提交
    ↓
ECS 控制面接收、计划和持久化
    ↓
部署端 Windows 电脑领取任务
    ↓
本地创建隔离环境、安装依赖、训练模型
    ↓
测试集评估
    ↓
证据和指标回传 ECS
    ↓
飞书报告卡片回推
```

最终结论：**复现成功**。

| 项目 | 结果 |
|---|---|
| 任务 ID | `rt_48e3545f29dd44ef` |
| 运行 ID | `run_f01372f02c364493` |
| 仓库 | `https://gitee.com/tianyi7694/mnist-pth-lab` |
| Commit | `c6e57e620a737516cbb6400ceff8b186e221e7f8` |
| 任务类型 | PyTorch MNIST 手写数字分类 |
| 训练设备 | 部署端 CPU |
| 测试集样本数 | 10,000 |
| 论文/目标准确率 | 0.9800 |
| 实际测试准确率 | **0.9862** |
| 允许误差 | ±0.0196 |
| 是否通过 | **是** |
| 退出码 | 0 |
| 总执行耗时 | 175.594 秒 |
| 最终状态 | `SUCCEEDED` |
| 飞书诊断置信度 | 99% |

## 2. 架构验证

本次任务遵循“ECS 仅作为控制面、部署端电脑执行训练”的约束。

### ECS 控制面

- 提供 HTTPS 网页工作台。
- 提供飞书 OAuth 登录。
- 保存任务、运行记录、指标和报告。
- 负责 DeepSeek 指标诊断。
- 通过飞书机器人推送受理、结果和报告。
- `REPRODUTY_WORKER_ENABLED=false`，不在 ECS 上执行训练。

### 部署端 Worker

- Worker ID：`deployment-pc-windows`。
- 通过带专用令牌的 Worker API 领取任务。
- 在部署端本地目录克隆仓库、创建 `.venv` 并执行任务。
- 将日志摘要、Commit、指标和执行环境回传 ECS。
- 训练期间不占用 ECS CPU。

### 部署端环境

| 项目 | 实际值 |
|---|---|
| 主机 | HP OMEN by HP Gaming Laptop 16-xf0xxx |
| 操作系统 | Windows 11 `10.0.26200` |
| CPU | AMD Ryzen 7 7840H，8 核 / 16 线程 |
| 内存 | 15.3 GiB |
| Python | 3.12.16 |
| PyTorch | 2.15.0+cpu |
| TorchVision | 0.29.2+cpu |
| NumPy | 2.5.4 |
| scikit-learn | 1.10.0 |
| Matplotlib | 3.11.2 |
| Matplotlib 后端 | `Agg`，无图形界面依赖 |

## 3. 数据与模型

### 数据集

项目使用 torchvision 提供的 MNIST：

- 原始训练集：60,000 张。
- 从训练集随机划分 10% 作为验证集。
- 训练集：54,000 张。
- 验证集：6,000 张。
- 官方测试集：10,000 张。
- 图像尺寸：28×28 单通道灰度图。
- 类别数：10。
- 归一化：mean `0.1307`，std `0.3081`。
- 随机划分种子：42。

### 模型结构

仓库使用 `SimpleCNN`：

```text
Input: 1 × 28 × 28
    ↓
Conv2d(1, 32, kernel=3, padding=1) + ReLU + MaxPool(2)
    ↓
Conv2d(32, 64, kernel=3, padding=1) + ReLU + MaxPool(2)
    ↓
Flatten: 64 × 7 × 7 = 3136
    ↓
Linear(3136, 128) + ReLU + Dropout(0.5)
    ↓
Linear(128, 10)
```

### 训练超参数

| 参数 | 值 |
|---|---:|
| Epoch | 2 |
| Batch size | 128 |
| 初始学习率 | 0.001 |
| 优化器 | Adam |
| 损失函数 | CrossEntropyLoss |
| Dropout | 0.5 |
| 随机种子 | 42 |
| DataLoader workers | 0 |
| 训练设备 | CPU |

## 4. 执行过程

任务于 2026-12-11 01:25:27 在部署端开始执行，01:28:38 完成。

主要阶段：

1. ECS 创建任务并生成复现计划。
2. 部署端 Worker 领取任务并创建工作区。
3. 克隆 Gitee 仓库并切换到 Commit `c6e57e620a73`。
4. 创建任务专属 Python 虚拟环境。
5. 安装 CPU 版 PyTorch、TorchVision 和项目依赖。
6. 下载 MNIST 数据集。
7. 训练 CNN 2 个 epoch。
8. 在 10,000 张测试图像上执行评估。
9. 生成准确率、分类报告、混淆矩阵、训练曲线和错误样本图。
10. Worker 回传证据与 `accuracy=0.9862`。
11. ECS 评估指标并由 DeepSeek 生成诊断。
12. 飞书回推“已复现”报告卡片。

任务事件记录：

| 时间（UTC） | 事件 | 说明 |
|---|---|---|
| 17:25:21 | `TASK_CREATED` | 复现任务已创建 |
| 17:25:25 | `PLAN_READY` | 生成安装、训练、评估计划 |
| 17:25:25 | 状态变更 | 进入 `QUEUED` |
| 17:25:27 | 状态变更 | ECS 领取并创建运行记录 |
| 17:25:27 | 状态变更 | 部署端 Worker 开始执行 |
| 17:28:37 | 状态变更 | 部署端执行结束，进入评估 |
| 17:28:38 | 状态变更 | 指标通过，任务成功 |
| 17:28:38 | `REMOTE_WORKER_FINISHED` | 证据与结果完成归档 |

## 5. 训练结果

### 逐 epoch 指标

| Epoch | Train Loss | Train Accuracy | Val Loss | Val Accuracy | Epoch 耗时 |
|---:|---:|---:|---:|---:|---:|
| 1 | 0.2722 | 0.9156 | 0.0680 | 0.9810 | 19.40 s |
| 2 | 0.0872 | 0.9744 | 0.0540 | 0.9860 | 19.01 s |

训练总计耗时 38.42 秒，最佳验证集准确率 0.9860。

### 测试集分类报告

整体准确率：**0.9862**，即 10,000 个测试样本中 9,862 个分类正确，错误 138 个。

| 数字 | Precision | Recall | F1-score | Support |
|---:|---:|---:|---:|---:|
| 0 | 0.9809 | 0.9959 | 0.9884 | 980 |
| 1 | 0.9904 | 0.9947 | 0.9925 | 1,135 |
| 2 | 0.9854 | 0.9835 | 0.9845 | 1,032 |
| 3 | 0.9786 | 0.9970 | 0.9877 | 1,010 |
| 4 | 0.9929 | 0.9929 | 0.9929 | 982 |
| 5 | 0.9865 | 0.9809 | 0.9837 | 892 |
| 6 | 0.9968 | 0.9781 | 0.9874 | 958 |
| 7 | 0.9807 | 0.9874 | 0.9840 | 1,028 |
| 8 | 0.9896 | 0.9723 | 0.9808 | 974 |
| 9 | 0.9811 | 0.9772 | 0.9791 | 1,009 |
| Macro Avg | 0.9863 | 0.9860 | 0.9861 | 10,000 |
| Weighted Avg | 0.9862 | 0.9862 | 0.9862 | 10,000 |

## 6. 图表与错误样本

### 训练曲线

![训练与验证损失、准确率曲线](assets/rt_48e3545f29dd44ef/training_curves.png)

### 混淆矩阵

![MNIST 测试集混淆矩阵](assets/rt_48e3545f29dd44ef/confusion_matrix.png)

### 错误样本

仓库自动保存前五个错误样本。以下展示其中两个：

![真实标签 6，预测 0](assets/rt_48e3545f29dd44ef/mistake_0_T6_P0.png)

![真实标签 2，预测 7](assets/rt_48e3545f29dd44ef/mistake_1_T2_P7.png)

这些样本表明残余错误主要集中在笔画形态接近的数字组合，符合轻量 CNN 在 MNIST 上的常见误差模式。

## 7. 指标判定

| 项目 | 数值 |
|---|---:|
| 期望准确率 | 0.9800 |
| 容差 | 0.0196 |
| 允许下限 | 0.9604 |
| 实测准确率 | 0.9862 |
| 与目标差值 | +0.0062 |
| 是否在容差内 | 是 |

自动诊断结论：

> 运行成功，退出码为 0，未超时；评估报告中的 accuracy=0.9862 达到并超过期望值 0.98，指标校验通过。

- 失败分类：`NONE`
- 诊断模式：DeepSeek
- 诊断置信度：99%

## 8. 产物与完整性

主要产物：

| 产物 | 大小 | SHA-256 |
|---|---:|---|
| `models/mnist_cnn.pth` | 1,690,153 B | `0E54279389A14A09E62B3A29C15F327F5AF87CE2BA5E06D1EC33A085D234EDAC` |
| `experiments/training_curves.png` | 41,207 B | `9A5BC5BC7C98D4AE0A8C08BB25F2402798A0F31C33CE5FE33EA8E247CD935D06` |
| `experiments/training_log.csv` | 180 B | `C7A17DE40F15353901962266B3B799B088E2FC3C7DBD57BDBE046B2BAA779FD0` |
| `experiments/config.json` | 167 B | `83D6DF30ADABFB6FDBCDFEC648E9D04CE951EA218D15A852ED4A53DCC5D5B13C` |
| `experiments/output/confusion_matrix.png` | 43,329 B | `EDBF9272E877F8D74DA6734FC310FB2D3E0E5486ADCCC64D02F2F024D2F2E62C` |
| `experiments/output/eval_report.txt` | 802 B | `C8F868D812174827306B3AE4C10299978D7A2F5CB3A2EA785E1820BDD528CCAF` |

ECS 中保存的证据类型：

- `SMOKE_LOG`：语法编译检查通过。
- `RUN_LOG`：`training_completed=true`、`test_samples=10000`、`accuracy=0.9862`。
- `PROVENANCE_MANIFEST`：仓库文件哈希、Commit、运行命令和环境信息。

## 9. 验收中发现并修复的问题

真实训练经过三轮迭代才达到稳定成功：

1. `rt_d5f9c093921c4de2`
   - 自然语言规划器把 README 中的“1 epoch 快速训练”推断为冒烟命令。
   - 冒烟阶段被限制为 120 秒，MNIST 下载尚未完成即超时。
   - 修复：真实训练改用显式 `/repro`，冒烟阶段只做语法检查。

2. `rt_c69a6998a80c41ef`
   - 训练本身达到验证准确率 0.9860。
   - 训练结束后绘图阶段因无图形界面环境触发 Matplotlib backend 错误。
   - 修复：设置 `MPLBACKEND=Agg` 和独立 `MPLCONFIGDIR`。

3. `rt_1c079988df15424c`
   - 训练和测试评估实际完成，测试准确率高。
   - tqdm 和 Matplotlib 警告产生大量输出，日志截断策略保留头部，末尾的 `accuracy=` 被丢弃。
   - 修复：将训练和评估日志写入文件，仅在标准输出中打印最终结构化指标。

4. `rt_48e3545f29dd44ef`
   - 修正后一次成功。
   - 退出码 0，accuracy 0.9862，任务状态 `SUCCEEDED`。

## 10. 飞书与网页验收

- 飞书卡片包含“打开任务控制台”和“查看任务详情与完整日志”按钮。
- 卡片按钮已实际点击并能打开 HTTPS 工作台。
- 飞书应用 1.0.7 已发布。
- 桌面端和移动端默认能力均为网页应用。
- 从飞书工作台点击“科研复刻Agent”进入网页控制台。
- 飞书 OAuth 登录成功，租户成员可访问。
- 工作台展示任务状态、指标、日志和报告。

线上地址：

```text
https://reproduty.101.37.12.137.sslip.io
```

直接任务详情：

```text
https://reproduty.101.37.12.137.sslip.io/tasks/rt_48e3545f29dd44ef
```

## 11. 可复现命令摘要

训练命令参数：

```text
python -m mnist_pth_lab.train \
  --epochs 2 \
  --batch-size 128 \
  --lr 0.001 \
  --device cpu
```

评估命令：

```text
python -m mnist_pth_lab.eval \
  --model models/mnist_cnn.pth \
  --device cpu \
  --output-dir experiments/output
```

执行环境要求：

```text
MPLBACKEND=Agg
```

## 12. 局限与后续建议

- 本次是 MNIST 教学模型，不能代表大型论文或 GPU 训练任务的性能。
- 当前部署端 Worker 为单 Worker、单任务串行执行。
- 任务工作区当前只保存在部署端本地，后续可实现对象存储归档。
- 依赖安装仍占用了总耗时的大部分；生产环境可预构建镜像或共享依赖缓存。
- 下一阶段建议补充 GPU Worker、任务租约/心跳、断线恢复和集中日志。

## 13. 最终结论

本次真实任务通过了端到端验收：

```text
飞书提交 → ECS 控制 → 部署端训练 → 指标评估 → 证据回传 → 飞书报告
```

训练在部署端电脑执行，ECS 没有承担训练负载；最终测试准确率 0.9862，超过目标 0.98，任务和产物均可追溯。
