# 更新日志

## v1.1.0 · 2026-11-15

- 新增全平台兼容层 `platform_compat.py`、Windows `start.bat` 与跨平台 `start.py` 启动器（覆盖 Windows / macOS / Linux）。
- 新增 Windows 回收站安全删除（`SHFileOperationW`）与 `explorer /select` 文件定位，支持 Web 端「删除作品 + 撤销」与四态工作流同步。
- 增强四级 AI 工具来源自动分类：新增 Windows NTFS `:Zone.Identifier` 追踪解析（与 macOS `WhereFroms` 并行识别即梦/可灵/海螺/Sora/Runway 域名），新增 `test_cross_platform.py` 单元测试。

## v1.0.0 · 2026-11-13

- 建立可追踪的版本记录，README、Skill 文件和 Git 标签保持一致。
- 后续功能变化、修复和兼容性调整会持续记录在本文件。

