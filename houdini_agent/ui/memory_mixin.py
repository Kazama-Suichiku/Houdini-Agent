# -*- coding: utf-8 -*-
"""
Memory Mixin — 插件 Hook 系统

从 ai_tab.py 拆分：
  - _init_plugin_system / _fire_session_hook
"""


class MemoryMixin:
    """插件 Hook 系统"""

    def _init_plugin_system(self):
        """初始化插件系统：加载插件、设置 UI Bridge、挂载按钮"""
        try:
            from ..utils.hooks import get_hook_manager, PluginUIBridge, load_all_plugins

            manager = get_hook_manager()

            # 创建 UI Bridge 并关联到 HookManager
            bridge = PluginUIBridge()
            # 设置按钮容器引用
            if hasattr(self, '_plugin_button_container'):
                bridge.set_button_container(self._plugin_button_container)
            # 设置聊天区域布局（供 insert_chat_card 使用）
            if hasattr(self, 'chat_layout') and self.chat_layout:
                bridge.set_chat_layout(self.chat_layout)
            bridge.set_ai_tab(self)
            manager.set_ui_bridge(bridge)

            # 加载所有插件
            load_all_plugins()

            # 挂载插件按钮
            bridge.mount_buttons()

            print("[Hook] 插件系统初始化完成")
        except Exception as e:
            print(f"[Hook] 插件系统初始化失败 (非致命): {e}")

    def _fire_session_hook(self, event: str, session_id: str):
        """触发会话相关的 Hook 事件"""
        try:
            from ..utils.hooks import get_hook_manager
            get_hook_manager().fire(event, session_id=session_id)
        except Exception:
            pass
