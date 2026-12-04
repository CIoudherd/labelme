# Labelme Custom：开发、发布与安装

本项目使用自己的 GitHub Releases 发布 Windows 安装包。源码位于
`E:\Projects\labelme`，应用默认安装到 `E:\Apps\Labelme Custom`。
程序每次启动检查一次更新，运行期间不做周期检查；“帮助”菜单提供手动检查和启动检查开关。

## 一次性准备

构建环境为 Conda `labelme-build`（Python 3.12 x64）。构建机需要 Git、GitHub CLI
`gh`、Inno Setup 7，以及项目依赖、PyInstaller 和 cryptography。应用使用者无需安装这些工具。

```powershell
cd E:\Projects\labelme
conda run -n labelme-build python -m pip install -e . pyinstaller==6.22.3 cryptography pytest pytest-qt pytest-xdist hypothesis uv rust-just
```

Inno Setup 编译器默认查找 `E:\Apps\Inno Setup 7\ISCC.exe`；其他位置可用
`build.py --iscc "完整路径\ISCC.exe"` 指定。WinSparkle 0.9.4 在构建时下载，检查固定
SHA-256 后使用官方 x64 DLL，同时打包其许可文件。

GitHub CLI 可通过 `gh auth login` 登录，也支持此电脑已登录的 Git Credential Manager。
脚本从凭据管理器读取令牌，仅在子进程环境中使用，不打印或写入仓库。

首个发行版已经生成签名密钥，不要再次执行 `init-key`。私钥存于
`%LOCALAPPDATA%\LabelmeCustom\release-key.dpapi`，通过当前 Windows 用户的 DPAPI 加密。
公钥提交在 `labelme/_custom/build_info.json`，客户端只接受该密钥签名的安装包。
GitHub Actions Secret `LABELME_CUSTOM_ED25519_KEY` 持有用于云端发布的副本。
GitHub 不允许读取 Secret，因此它不是可下载的私钥备份；丢失本地密钥时仍可通过该工作流签名发布。
本地 DPAPI 文件不能直接搬到其他 Windows 用户下使用；更换构建机时应安全转移同一私钥，
不得随意更换公钥，否则已安装的旧版本无法验证新安装包。

需要重新同步现有密钥到 GitHub Actions 时：

```powershell
conda run -n labelme-build python tools/windows/release.py sync-secret
```

## 跟进官方正式版

检查 [上游 Releases](https://github.com/wkentaro/labelme/releases)，选定正式版 tag。
当前首次发行基线来自上游开发分支，不应为了匹配旧正式版而回退源码。

```powershell
git switch custom
git pull --ff-only origin custom
git fetch upstream --tags
git switch -c feature/update-upstream-X.Y.Z
git merge vX.Y.Z
```

冲突由维护者手动解决。不要使用强制 reset 覆盖定制功能或尚未提交的工作。
在 feature 分支运行针对性测试，再运行完整测试，通过后合并到 `custom`。
新功能、修复和安全更新按仓库规则增加 `changelog.d` fragment，不直接编辑上游 CHANGELOG。

## 准备定制发行版

1. 修改 `labelme/_custom/build_info.json` 的 `version`，使用独立递增的三段数字，
   如 `1.0.0` → `1.0.1`。保留 `public_key`、`repository` 和 `feed_url`。
2. 修改 `tools/windows/release-notes.md`，写明本次功能、上游版本和主要修复。
3. 合并 feature 分支到 `custom`，提交并推送。
4. 完整测试通过后再构建正式安装包。

```powershell
# 在已激活的开发环境中；Windows 需要 Git Bash 在 PATH 中
just test
git switch custom
git merge --no-ff feature/你的功能分支
git push origin custom
conda run -n labelme-build python -m pip install --no-deps -e .
conda run -n labelme-build python tools/windows/build.py
```

如果没有激活环境，可以先设置：

```powershell
$env:PATH = 'E:\Apps\miniconda3\envs\labelme-build\Scripts;E:\Apps\miniconda3\envs\labelme-build;E:\Apps\Git\bin;' + $env:PATH
$env:UV_PROJECT_ENVIRONMENT = 'E:\Apps\miniconda3\envs\labelme-build'
$env:UV_NO_SYNC = '1'
$env:PYTEST_XDIST_AUTO_NUM_WORKERS = '4'
just test
```

安装包位于 `dist\custom\版本号\LabelmeCustom-版本号-Setup.exe`。
每次合并上游后重新执行可编辑安装，以刷新包版本元数据；`--no-deps` 会保留已准备好的依赖。
同目录包含程序目录、构建信息及 SHA-256。不要在构建后再修改代码或合并提交；
发布脚本会检查构建时提交与当前 HEAD 一致，确保安装包与对应源码可追溯。

## 发布到自己的 GitHub Releases

确保 `gh` 在 PATH，工作区干净且构建对应提交已推送到 `origin/custom`：

```powershell
conda run -n labelme-build python tools/windows/release.py publish
```

脚本会使用 `custom-v版本号` 标签，在 **CIoudherd/labelme** 中创建草稿 Release，
只上传 `LabelmeCustom-版本号-Setup.exe`。Release 页面仅保留三个下载项：

- `LabelmeCustom-版本号-Setup.exe`
- GitHub 自动生成的 `Source code (zip)`
- GitHub 自动生成的 `Source code (tar.gz)`

`SHA256SUMS.txt`、`build_info.json`、安装包签名 `.sig` 和 `appcast.xml` 仍在本地
`dist\custom\版本号` 生成，用于校验和追溯，不作为 Release 附件上传。
安装包上传成功后才发布 Release，并最后更新 `updates` 分支的固定更新清单：

`https://raw.githubusercontent.com/CIoudherd/labelme/updates/appcast.xml`

更新清单内包含安装包下载地址、大小和 Ed25519 签名；客户端直接读取该清单验证安装包，
无需单独下载 `.sig`、哈希或构建信息附件。

GitHub 自动提供该 tag 的源码 ZIP/TAR；根目录 LICENSE 和这些源码对应本次安装包。
不要覆盖已发布版本的附件；需要修正时递增定制版本。
草稿阶段失败可修复后重试；如果 Release 已成功但清单发布失败，可以执行：

```powershell
conda run -n labelme-build python tools/windows/release.py publish --feed-only
```

不要把安装包上传到 `wkentaro/labelme`，不要使用上游 `v*` 标签来发行定制版；
上游的原有工作流可能将这些标签视为 PyPI 发行。

也可以在 fork 的 Actions 中手动运行 **Release Labelme Custom for Windows**，
选择 `custom` 分支，自动完成测试、构建、签名和发布。工作流读取同一版本文件，
因此运行前仍需更新版本号并提交。该工作流入口需要位于 fork 默认分支。

## 首次安装与之后更新

首次构建不等于已安装。运行 Setup.exe，选择安装目录即可创建桌面、开始菜单快捷方式及卸载入口。
安装到 Apps 的是应用文件，源码和 Conda 构建环境不复制进去。

后续每次启动自动读取自己的清单；确认更新后，WinSparkle 下载并验证安装包。
Labelme 正常关闭、等待后台保存完成后，安装程序等待旧进程退出，沿用旧目录安装并重新启动。
安装程序会重新创建仅存放打包运行库的 `_internal` 目录，避免旧依赖或版本元数据残留。
取消关闭时不会开始安装；模型、标注和 `~/.labelmerc` 保留。

“不再自动提示”会写入 `~/.labelmerc` 的 `custom_update_check: false`。
可以从“帮助 → 启动时检查更新”重新开启；手动检查始终有效。
网络异常时自动检查安静结束，手动检查会说明失败原因。

如需回退，先退出应用，再运行保留的旧版本安装包；不要删除标注和模型缓存。
软件不要求开机自启，也不会在应用退出后常驻检查更新。
