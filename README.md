# 小米手环 NFC 自制表盘

这个仓库用于整理和维护小米手环 NFC 自制表盘资源。

## 下载表盘

成品 `.bin` 文件放在 GitHub Releases 中，主分支不保存可安装成品文件。

- Release：`v1.0.0`
- 下载页面：https://github.com/sep1107/miband-watchfaces/releases/tag/v1.0.0

| 文件 | 说明 |
| --- | --- |
| `miband7.bin` | 小米手环 7 NFC 原始表盘 |

## 手环 7 NFC 额度表盘

`source/band7-quota/` 是手环 7 横屏额度表盘。阅读时的格局是 490×192，沿用 TIME FLIES：左侧顶部实时显示手环电量图标与百分比（≤20% 低电量变红），中间大时间与日期，下方 DeepSeek 余额；右侧四张卡片为 Claude Code、Codex S、Codex C、AG Gemini，统一显示 5H 和 7D 剩余比例（进度条越满表示剩余越多，缺失窗口时显示 `--`）。Grok 不显示。

手环屏幕本身是 192×490。表盘把这张横屏图顺时针转进竖屏像素，把屏幕逆时针转 90° 即可正常横向阅读。底色与卡片内底均为纯黑 `#000000`（仅保留细线边框），全表盘采用桌面易读的大字号粗体排版，开启 `lockscreen: 1` 后亮屏与息屏显示（AOD）共用同一套图层，全屏 OPR 低于 10%。`assets/quota.json` 里是示例数字；`refresh_quota.py` 将实时额度打进 `dist/band7-quota.bin`，并调用 `ble_push.py` 由 macOS 蓝牙（BLE）直接向手环完成 ECDH-B163/AES 鉴权、系统对时与表盘 DFU 推送，无需连接安卓手机（本机蓝牙密钥保存在仓库外的私有配置）。改画面后运行 `python3 source/band7-quota/build_face.py`，脚本会在 `source/band7-quota/build/` 生成横屏校验图 `band7-mapping-check.png` 和竖屏预览图 `band7-device-preview.png` 并校验映射与 OPR；确认画面后再打包生成 `source/band7-quota/dist/band7-quota.bin`（不提交到主分支）。

## Xiaomi Smart Band 10 Pro 开发状态

当前研究版本为 **v0.8.0**。真实设备和 Mi Fitness 表盘缓存已经确认官方目标：

```text
设备型号：M2551B1
系统：Xiaomi HyperOS 3.101.030
表盘目标：P67
Watch OS：vela
画布：336×480
分辨率代号：XMHD03
包类型：BIN
能力协议：1.9.4
图片格式：indexed8
压缩：RLEReversed
```

项目已加入：

- 脱敏的 P67 真机包基准；
- `p67-336x480` 正式目标 profile；
- P67 profile 提取器；
- `resource.bin` 头部解析；
- target schema、profile 校验和遗留画布检查；
- GitHub Actions 自动重建并核对 P67 profile。

官方包目标已经验证，但自制 BIN 的真机安装仍未验证。当前重点是复现 `manifest.xml + indexed8/RLEReversed 资源 -> resource.bin` 的生成链。

## 仓库结构

```text
source/miband10pro/
├── reference/real-device/
│   ├── M2551B1.json
│   └── P67-baseline/
├── project/
│   ├── REAL_DEVICE_PACKAGE.md
│   └── targets/p67-336x480.json
└── tools/
    ├── extract_p67_profile.py
    ├── validate_target_profiles.py
    └── check_no_legacy_canvas.py
```

## 文件信息

- `miband7.bin`：约 209 KB
- SHA-256：`8caf6df2d77a6829545ddfbe3ec6ff8f9e380e2bfebdaeb76dcb1a75352df1e4`
