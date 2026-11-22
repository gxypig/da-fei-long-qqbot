# 大肥龙自主学习

此补丁适用于 [NickCharlie/astrbot_plugin_self_learning](https://github.com/NickCharlie/astrbot_plugin_self_learning) 4.9.5，源码提交为 `c5990ef7dce827cd03d6beacd3f74ca1996b2495`。上游使用 AGPL-3.0。保留上游元数据、作者和许可证。

将该版本解压到 AstrBot 的 `data/plugins/astrbot_plugin_self_learning`。进入这个插件目录，执行 `git apply --check <补丁绝对路径>`，再执行 `git apply <补丁绝对路径>`。已安装的实例应先备份本地配置、学习数据和人格。应用后通过 AstrBot 插件管理重载自主学习；聊天端的本群释义查询需要同时使用包含此适配的主动行为插件。

在插件配置中选择目标群（`group_群号`）和本机已有的学习模型。单机部署可选 SQLite。保留黑话联网释义开关，项目支持复用 AstrBot 已配置的 DeepSeek 搜索。使用内嵌面板时可关闭独立 Web 服务。

打开 **拓展功能 → 大肥龙自主学习 → 黑话学习 → 共享梗百科**。公共词条和本地梗记忆共享读取。自定义同名释义优先，原词条在控制面板维护。群内实际出现的黑话仍在黑话学习页审核。群内直接询问词义和查梗工具可读取本群已定稿的释义。共享词库不会写入群聊出现次数或审核统计。
