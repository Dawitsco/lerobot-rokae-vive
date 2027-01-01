[English](../github_upload.md) | **简体中文**

# 将准备好的仓库上传到 GitHub

主仓库已发布在 https://github.com/Dawitsco/lerobot-rokae-vive。
更新已有仓库时，提交修改后运行 `git push`，不要再次运行 `gh repo create`。

以下步骤用于**首次发布新的仓库或 fork**。
请将 `YOUR_USERNAME` 和 `YOUR_REPO` 替换为你的选择。
最初准备的目录是一个独立的 Git 仓库，分支为 `main`，文件已暂存以供首次提交。

## 检查并创建首次提交

在准备上传的目录中运行，不要在用于硬件运行的原项目中执行：

```bash
git status --short
git diff --cached --stat
python scripts/setup/apply_patches.py --check
git ls-files --stage lerobot rokae_python_wrapper third_party/libsurvive
```

最后一个命令应显示三个依赖的模式均为 `160000`，表示它们是子模块，
而不是直接提交到主仓库的源码副本。对应地址为公开 HTTPS URL。
设置后 LeRobot 和 wrapper 子模块会因为本地补丁显示为已修改，这是正常的。
它们的基础提交保持固定，补丁由主仓库跟踪保存。
除非有意维护并发布自己的 fork，否则不要在这些依赖内部创建新提交。

若尚未配置提交身份，可仅在本仓库中设置：

```bash
git config user.name "YOUR_NAME"
git config user.email "YOUR_GITHUB_COMMIT_EMAIL"
git add .
git commit -m "Add Rokae Vive teleoperation, Orbbec cameras and setup guides"
```

## 创建并推送（二选一）

安装 GitHub CLI 后：

```bash
gh auth login
gh repo create YOUR_USERNAME/YOUR_REPO --private --source=. --remote=origin --push
```

如需公开仓库，可将 `--private` 改为 `--public`。
身份验证由 GitHub CLI 处理；不要把令牌写入脚本、远程 URL 或配置文件。

也可以在 GitHub 网站创建一个**空仓库**。
不要勾选自动创建 README、.gitignore 或许可证，因为本地已经有这些文件：

```bash
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

若发布到你自己的新仓库，请将 `README.md`、`README.zh-CN.md` 以及中英文安装指南中的
克隆地址一起替换为你的实际 URL，然后提交并推送这项文档修改。
初始布局不要求创建 wrapper 或 LeRobot 的 fork：公开固定提交加上主仓库中的补丁即可复现。

## 验证其他用户获得的内容

从另一个目录执行：

```bash
git clone --recurse-submodules https://github.com/YOUR_USERNAME/YOUR_REPO.git verify-rokae
cd verify-rokae
python scripts/setup/apply_patches.py --check
python scripts/setup/apply_patches.py
```

接着在新的 conda 环境中按照[安装指南](installation.md)操作。
如果 Git LFS 资源不可用，请参照 wrapper/厂商 SDK 说明。
录制数据集和厂商 wheel 不属于主 Git 仓库内容。

后续更新按通常方式提交并推送集成代码即可。
更新依赖时，应选用可以从公开仓库获取的提交，同步更新 gitlink 和 `dependencies.lock.json`，
重新生成并验证补丁，再一起提交。不要让主仓库引用未发布的本地依赖提交。

[返回中文首页](../../README.zh-CN.md)
