# 发版检查清单

按顺序执行；任一步失败先修复再继续。命令均在仓库根目录执行，除特别标注。

## 0. 版本号同步

- [ ] `code/gui/core.py` 的 `APP_VERSION`
- [ ] `CHANGELOG.md`：把 `Unreleased` 归并到新版本条目
- [ ] `code/apk/src/main/AndroidManifest.xml` 的 `versionName` / `versionCode`
      （`versionCode` 必须单调递增，否则 `adb install -r` 会被判为降级）
- [ ] `code/packaging/version_info.txt` 的 `filevers` / `prodvers` 与字符串
- [ ] `code/gui/ui_theme.py` 如改了配色/尺寸，确认 README 截图或说明无需更新
- [ ] git tag 与 `APP_VERSION` 完全一致（CI 会断言，`-ci` 演练 tag 除外）

## 1. 静态检查

```sh
python -m compileall -q code/gui tests
python -m unittest discover -s tests -v
python tests/_gui_smoke.py          # 需要图形环境，CI 不跑
shellcheck -S warning -f gcc code/tools/*.sh code/apk/src/main/assets/fix.sh code/apk/build.sh
```

- [ ] 单测全绿（纯函数，无需真机；含文档链接与目录树覆盖校验）
- [ ] GUI 冒烟输出 `app smoke ok`（构造 App、遍历 12 个模式、状态页渲染、日志裁剪）
- [ ] shellcheck 零告警（warning 级）

## 2. 构建产物

```bat
code\apk\build.cmd D:\Android\Sdk
```

- [ ] 构建日志前两行显示选中的 build-tools / platform
      （多版本 SDK 共存时确认选中的不是旧版本，脚本会打印 `using ...`）

```sh
cd code
python -m PyInstaller --noconfirm --clean packaging\RootTool.spec
```

- [ ] APK 签名校验：`apksigner verify --verbose code\apk\dist\ZygiskFix.apk`
- [ ] exe 版本资源：`(Get-Item code\dist\RootTool.exe).VersionInfo` 显示正确版本
- [ ] 产物大小合理（APK 约 42 KB，exe 约 20 MB）

## 3. 文档与兼容性

- [ ] README 徽章版本、模式说明与当前功能一致
- [ ] `code/README.md` 的模式表 / 目录树是否包含新模块
- [ ] `docs/firmware-compatibility.md` 的实测记录是否需要补一行
- [ ] CHANGELOG 的链接、措辞与版本号

## 4. 发布

- [ ] 打 tag `vX.Y.Z` 并推送，等待 CI 完成（Windows 构建 + 单测 + tag 断言）
- [ ] 检查 Release Assets：`RootTool.exe`、`ZygiskFix.apk`
- [ ] Release Notes 从 CHANGELOG 对应版本复制，不手写新内容
- [ ] 附件包仅在首个版本上传，后续版本不再重复

## 5. 发版后抽查

- [ ] 下载 Release 产物，核对 SHA-256 与构建日志一致
- [ ] 在干净目录运行 exe，确认自检、界面、日志目录正常
- [ ] APK 安装后核对版本号与「一键激活」入口
