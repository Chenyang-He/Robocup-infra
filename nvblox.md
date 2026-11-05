# Orin NX 上的 nvblox 安装

2026-11-05 在现有 `robot-dev` 容器验证安装。环境为 Orin NX 16GB、
ARM64 Ubuntu 22.04、CUDA 12.6.68、ROS 2 Humble、Isaac ROS 3.2。
宿主机 `/etc/nv_tegra_release` 为 R36.5.2；当前容器的 GPU 实测通过，
不将此结果等同于 NVIDIA 对该宿主机版本的完整认证。

官方 [Isaac ROS 3.2 支持矩阵](https://nvidia-isaac-ros.github.io/v/release-3.2/repositories_and_packages/isaac_ros_nvblox/index.html)
列出 Jetson Orin、JetPack 6.1/6.2 和 ROS 2 Humble。
使用该版本的 ARM64 Debian 包，无需切换 ROS 或源码编译。

## 安装内容

以下六个包均固定为 `3.2.5-0jammy`：

- `ros-humble-nvblox-ros`：核心 C++/CUDA 库、头文件及 ROS 节点。
- `ros-humble-nvblox-msgs`
- `ros-humble-nvblox-ros-common`
- `ros-humble-nvblox-ros-python-utils`
- `ros-humble-nvblox-nav2`
- `ros-humble-nvblox-rviz-plugin`

没有安装 `ros-humble-isaac-ros-nvblox` 元包，其示例依赖还会引入
视觉 SLAM、分割和模型安装包。需要这些示例时再按
[官方 quickstart](https://nvidia-isaac-ros.github.io/v/release-3.2/repositories_and_packages/isaac_ros_nvblox/isaac_ros_nvblox/index.html)
补齐。当前安装下载约 24.4 MB，增加约 176 MB；安装前后清单确认
只新增上述六包，已有包没有升级或移除，`dpkg --audit` 无输出。

## 镜像构建

共享 `Dockerfile` 提供 `nvblox-runtime` target，以当前运行的 V12 镜像及其
digest 为基础，固定上述六包版本；保留原默认 target。

```bash
cd /srv/dev-workspace/infra
docker build --network=host --target nvblox-runtime \
  -t nku/robot-dev:jp6.2-humble-isaac3.2-v13-nvblox .
```

已实际构建并在 `--runtime=nvidia --network=none` 的临时容器中复测成功，
得到相同的 48×80 切片与 1549 个已观测格子。新镜像 ID 为
`sha256:58aa17a1daee1d4246a3017f42ba12e895fd162acd1eb686d9d12d8e56a33284`。

该命令只构建镜像，不重建共享容器。当前容器已试装成功，但其镜像标签仍为 V12；
试装内容存在容器可写层。将来重建容器时必须显式选择含 nvblox 的镜像。
安装清单位于镜像/容器 `/opt/nankai/nvblox/install-manifest/`。

## 验证与边界

以普通开发用户在隔离 ROS 域 `217`、`ROS_LOCALHOST_ONLY=1` 下运行
`nvblox_ros/nvblox_node`，输入 160×120、32FC1、2 m 平面的合成深度图及
同时间戳 CameraInfo，提供固定光学相机 TF。
2 帧输入后收到 48×80、0.05 m 分辨率的 ESDF 距离切片，1549 个已观测格子。
这验证了实际 GPU 深度融合和 ESDF 输出，而非仅验证节点启动。
核心库、ROS 节点、Nav2/RViz 插件四个动态库的 `ldd` 均无缺失项；
核心库头文件及 `nvblox::nvblox_lib` CMake 导出已安装。
节点正常收到 SIGINT 退出；没有连接相机、启动导航或发送硬件控制。

临时自动探针及日志在当前容器 `/tmp/nvblox_install_probe.py`、
`/tmp/nvblox-node.log`，不属于镜像持久内容。复跑命令：

```bash
docker exec --user "$(id -u)" robot-dev bash -lc \
  'ROS_DOMAIN_ID=217 ROS_LOCALHOST_ONLY=1 python3 /tmp/nvblox_install_probe.py'
```

真实相机同步、移动相机位姿、长期内存及帧率、动态场景、RViz 实际渲染、
Nav2 插件运行尚未验收。安装插件不表示已接入项目现有建图或导航入口。
真实部署需提供深度、相机内参以及采集时刻的可靠位姿/TF。
