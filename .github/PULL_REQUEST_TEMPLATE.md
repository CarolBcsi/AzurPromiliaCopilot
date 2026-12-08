## 变更说明 / Summary

<!-- 简要说明本次 PR 新增了什么功能、修复了什么问题或补充了哪些素材 / Briefly describe what this PR adds or fixes -->

- 关联 Issue（如有 / Related Issue if any）：

## 验证方式 / Verification

<!-- 说明你在实机、云游戏或单元测试上是如何验证的 / Describe how you tested this change -->

- [ ] 本地静态检查与单元测试通过（`ruff check .`、`python dev_tools/check_apc.py`、`pytest`）
- [ ] 任务逻辑遵循 [开发指南](docs/DEVELOPMENT.md)（截图驱动 `self.loop()` 状态循环，未使用 `time.sleep` 盲等；固定 2D UI 优先使用 `.webp` 模板并通过 `python -m dev_tools.match_matrix` 核验）
- [ ] 如包含游戏截图或测试图片，已遮挡左下角与右下角 UID 及玩家昵称隐私信息
