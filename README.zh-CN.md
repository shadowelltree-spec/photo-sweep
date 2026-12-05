# photo-sweep（相册大扫除）

一个 Python 命令行工具，用于清理本地相册：完全重复、近似重复、模糊照片、
截图和连拍——**安全第一**。

> **安全第一。** `photo-sweep` 绝不硬删除任何文件。默认只做 dry-run 预览；
> 只有显式使用 `--clean --yes` 才会移动文件；移动到的位置是回收站文件夹
> （不是删除），并写入一份可恢复 30 天的 manifest 清单。所有处理都在
> **本地**完成，照片不会上传到任何地方。

[English](README.md)

## 能发现什么

| 检查 | 原理 |
|---|---|
| 完全重复 | SHA-256 文件哈希 |
| 近似重复 | 感知哈希（`imagehash` 的 dHash），汉明距离阈值可调（`--threshold`，默认 5）；每组保留最清晰的一张 |
| 模糊照片 | 拉普拉斯方差低于阈值（`--blur-threshold`，默认 100）。已安装 OpenCV 时用 OpenCV，否则用纯 NumPy 实现同一 3×3 拉普拉斯核——度量相同，结果一致 |
| 截图 | 启发式（仅供参考）：文件名模式（`Screenshot`、`Screen Shot` 等）、PNG 格式、极端长宽比、常见截图分辨率、扁平 UI 式纯色。启发式可能误判，因此务必先看 dry-run 预览 |
| 连拍 | EXIF 拍摄时间相隔 N 秒以内（`--burst-seconds`，默认 3）；保留最清晰的一张 |

## 安装

```bash
git clone https://github.com/<you>/photo-sweep.git
cd photo-sweep
pip install -r requirements.txt
# 可选：使用 OpenCV 做模糊检测
# pip install opencv-python-headless
```

需要 Python 3.9+，依赖 `Pillow`、`imagehash`、`numpy`。OpenCV 为可选依赖：
未安装时自动用 NumPy 回退，程序会打印
`Blur detection: NumPy fallback (opencv not installed)`。

## 用法

```bash
# 查看全部选项
python -m photo_sweep --help

# 用自带的合成样例照片演示（dry run）
python -m photo_sweep --demo

# 预览自己相册的清理结果（默认就是 dry run，不动任何文件）
python -m photo_sweep --path ~/Pictures --dry-run

# 真正清理——需要显式确认
python -m photo_sweep --path ~/Pictures --clean --yes

# 用某次清理生成的 manifest 把文件恢复回去
python -m photo_sweep --restore ~/Pictures/.photo-sweep-trash/20261205T100007Z/manifest.json

# 调整检测器
python -m photo_sweep --path ~/Pictures --threshold 8 --blur-threshold 80 --burst-seconds 5
```

`--clean` 不带 `--yes` 会直接报错拒绝执行，不存在误清理的可能。

## 安全清理流程

1. **Dry-run 预览（默认）。** 不移动任何文件；报告列出每个候选文件、
   被标记的原因，以及可释放的空间。
2. **显式确认。** `--clean` 必须配合 `--yes`。
3. **移入回收站，不删除。** 候选文件移到
   `<照片目录>/.photo-sweep-trash/<UTC 时间戳>/`，保留相对路径。
4. **恢复清单。** 回收站内会写入 `manifest.json`，记录每个文件的原始
   路径、大小和原因，以及 `restore_before`（清理后 30 天）。用
   `--restore <manifest>` 恢复；如果原位置已出现同名新文件，恢复的
   文件会以 `.restored` 后缀保存，不会覆盖。

## 示例运行

`python -m photo_sweep --demo` 的真实输出（自带样例数据，未安装
OpenCV，使用 NumPy 回退），完整版见 `demo-output.txt`：

```
Demo: scanning bundled sample data (dry run)
Scanned: /home/hatch/workspace/github-projects/photo-sweep/sample-data  (8 image files)
Blur detection: NumPy fallback (opencv not installed)

Exact duplicate groups: 1
  exact duplicates:
    photo_sharp.jpg
    photo_sharp_copy.jpg
Near-duplicate groups: 2
  near-duplicates:
    burst_001.jpg
    burst_002.jpg
    burst_003.jpg
  near-duplicates:
    photo_blurry.jpg
    photo_near.jpg
    photo_sharp.jpg
    photo_sharp_copy.jpg
Blurry photos: 4
  Screenshot_2026-12-05-100500.png  (Laplacian variance 68.4)
  burst_001.jpg  (Laplacian variance 12.4)
  burst_003.jpg  (Laplacian variance 12.5)
  photo_blurry.jpg  (Laplacian variance 2.0)
Screenshots (heuristic): 1
  Screenshot_2026-12-05-100500.png  (filename matches Screenshot/Screen Shot pattern; ...)
Burst groups: 1
  burst:
    burst_001.jpg
    burst_002.jpg
    burst_003.jpg

Candidates to move to trash: 6 file(s), 495.1 KB would be freed
...
DRY RUN: nothing was moved or deleted. Run with --clean --yes to move candidates to trash.
```

保留的两张是 `photo_sharp.jpg` 和连拍中最清晰的 `burst_002.jpg`，
它们永远不会成为候选。已安装 OpenCV 时同一演示结果完全相同（模糊
分数、6 个候选均一致），只有 `Blur detection:` 一行变为 `OpenCV`。

已在样例副本上验证清理 + 恢复闭环：不带 `--yes` 的 `--clean` 报错且
不移动任何文件；`--clean --yes` 移动 6 个文件、保留 2 张；用 manifest
`--restore` 后 6 个文件全部回来。

## 样例数据

`sample-data/` 中的 8 张小图由 `tools/make_sample_photos.py` 用 Pillow
程序生成（不下载、不含真实照片）：

- `photo_sharp.jpg` —— 清晰的保留图；`photo_sharp_copy.jpg` —— 字节完全相同的副本
- `photo_near.jpg` —— 同一场景，稍亮稍柔（近似重复）
- `photo_blurry.jpg` —— 同一场景的重度模糊版
- `Screenshot_2026-12-05-100500.png` —— 高瘦扁平配色的假截图
- `burst_001/002/003.jpg` —— EXIF 时间相隔 1 秒的三张连拍，中间一张最清晰

随时可用 `python tools/make_sample_photos.py` 重新生成。

## 测试

```bash
python -m unittest discover -s tests -v   # 5 个测试，含清理+恢复闭环
```

## 项目结构

```
photo-sweep/
├── photo_sweep/
│   ├── __init__.py      # 版本号
│   ├── __main__.py      # python -m photo_sweep
│   ├── cli.py           # 参数解析、报告输出、安全关卡
│   └── core.py          # 哈希、模糊检测、截图启发式、连拍、回收站/恢复
├── tools/
│   └── make_sample_photos.py
├── tests/
│   └── test_photo_sweep.py
├── sample-data/         # 生成的演示照片
├── demo-output.txt      # 真实的 --demo 输出
├── requirements.txt
├── pyproject.toml
├── README.md
├── README.zh-CN.md
└── LICENSE
```

## 致谢 / 灵感来源

本项目为本仓库从零编写，未复制任何现有项目的代码。其*想法*受到以下
知名工具的启发，如果需要图形界面或其他功能，可以参考它们：

- [dupeGuru](https://dupe-guru.github.io/) —— 跨平台重复文件查找器
- [czkawka](https://github.com/qarmin/czkawka) —— 快速重复/相似图片查找器（Rust）
- [VisiPics](http://www.visipics.info/) —— 经典相似图片查找器
- [fdupes](https://github.com/adrianlopezroche/fdupes) / [jdupes](https://github.com/jbruchon/jdupes) —— 精确重复查找器

`photo-sweep` 的不同之处在于把五种检查集中在一个小巧的 CLI 里，并以
安全流程为核心：默认 dry-run、回收站 + 30 天恢复清单、绝不硬删除。

## 许可证

MIT，见 [LICENSE](LICENSE)。
