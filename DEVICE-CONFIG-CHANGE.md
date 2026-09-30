# 2026-09-09 外设配置变更

本补丁只安装配置文件，不重建容器、不触发 udev、不改变 CAN 状态。
当前 dev/cameras=none 容器保持运行；完整外设映射由 robot 模式提供。

稳定接口：

| 外设 | 名称 |
| --- | --- |
| 底盘 STM32/C63A 通信，serial 0002 | /dev/wheeltec_controller |
| M10P，serial 0001 | /dev/wheeltec_lidar |
| MR20，serial 0006 | /dev/wheeltec_mmwave_radar |
| 音箱控制串口，serial 0004 | /dev/wheeltec_mic |
| D435i、D405 | /dev/robot/cameras/d435i/usb、/dev/robot/cameras/d405/usb |
| 相机各 UVC 节点 | /dev/robot/cameras/<型号>/if-<USB接口>-index-<索引> |
| ASTRA S | /dev/robot/astra_s |
| 机械臂 | SocketCAN can_arm；/dev/robot/usb_can 仅作 USB 诊断 |
| 音箱播放 | /dev/robot/audio/speaker_control、speaker_playback |
| 音箱录音 | /dev/robot/audio/mic_control、mic_capture |

ALSA 程序使用 `plughw:CARD=Device,DEV=0`（播放）和
`plughw:CARD=XFMDPV0018,DEV=0`（录音），不是把 PCM 字符设备当 WAV 文件。
RealSense 驱动继续使用 SDK serial；固定 USB 名称不能替代 SDK 设备选择。
无序列号的扬声器、ASTRA S 不能保证区分多台同型号设备；扬声器预检拒绝歧义。
鼠标不映射。没有为鼠标增加 input 权限，也没有全量映射 /dev 或 /dev/snd。

启用阶段需管理员加载新规则并触发 tty/usb/video4linux/sound 的 add 事件，
先核验稳定名称和 devteam 权限，再通过 robot-dev-start 重建 robot 模式。
以上是 2026-09-09 的历史记录。当时运行镜像为
`nku/robot-dev:jp6.2-humble-isaac3.2-piper-v5`，Compose 默认镜像为 v3；这两项
均已过时。当前 Compose 默认镜像为
`nku/robot-dev:jp6.2-humble-isaac3.2-piper-v9-servo-reference`，但 robot 模式
会保留现有容器镜像。当前 `robot-dev-start` 不会自动配置或启用 CAN。
Docker devices 是创建时快照，热插拔后仍需重新预检、重建。

本次修正三路串口规则对 ttyCH343USB* 的限制，以兼容当前 cdc_acm/ttyACM*。
早于 vendor wheeltec*.rules 的最终赋值用于保持 devteam/0660。
安装文件不意味着当前设备权限或当前容器已变更。
