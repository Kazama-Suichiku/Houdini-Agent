# -*- coding: utf-8 -*-
"""供应商 / 模型 / 推理强度 / 自定义供应商 / API Key / 偏好与外观设置。"""

import copy
import json
import os
import subprocess
import sys
import threading
import uuid
from PySide6.QtCore import QSettings, QTimer, Slot
from houdini_agent.utils import context_overrides, model_catalog as catalog
from ..controller_shared import _meshy, CONTEXT_LIMITS, MODEL_MAP, PROVIDER_LABELS, VISION_MODELS


class ControllerSettingsMixin:
    # 信号与属性声明在 Controller 上（Qt 要求在 QObject 类里）

    # ---- prefs ----
    @staticmethod
    def _qbool(v, default):
        if isinstance(v, bool):
            return v
        if v is None:
            return default
        return str(v).lower() in ("true", "1", "yes")

    def _set_pref(self, key, val):
        try:
            QSettings("HoudiniAI", "Assistant").setValue(key, val)
        except Exception:
            pass

    def _load_prefs(self):
        try:
            s = QSettings("HoudiniAI", "Assistant")
            p = str(s.value("last_provider", "") or "")
            m = s.value("last_model", "")
            # 自定义供应商（custom:<id>）或内置 provider 都允许作为上次选择
            if (self._is_custom_key(p) and self._custom_provider(p)) or p in MODEL_MAP:
                self._provider = p
            names = self._provider_model_names(self._provider)
            if m and m in names:
                self._model_name = m
            elif names:
                self._model_name = names[0]
            # persisted toggles / settings (same class of bug as custom)
            self._confirm_mode = self._qbool(s.value("confirm_mode", False), False)
            self._memory_enabled = self._qbool(s.value("memory_enabled", True), True)
            from houdini_agent.utils.ai_client_context import set_compact_at
            set_compact_at(s.value("compact_at", 0))
            self._ask_delete_session = self._qbool(s.value("ask_delete_session", True), True)
            self._auto_silent_update = self._qbool(s.value("auto_silent_update", True), True)
            try:
                self._font_scale = float(s.value("font_scale", 1.0))
            except Exception:
                pass
            # 外观（带白名单校验，挡掉脏值）
            t = str(s.value("app_theme", "noir") or "noir")
            if t in ("noir", "graphite", "midnight", "day"):
                self._app_theme = t
            a = str(s.value("accent_key", "warm") or "warm")
            if a in ("warm", "steel", "celadon", "clay", "neutral"):
                self._accent_key = a
            f = str(s.value("font_family_key", "editorial") or "editorial")
            if f in ("editorial", "modern", "mono"):
                self._font_family_key = f
            d = str(s.value("density_key", "normal") or "normal")
            if d in ("compact", "normal", "roomy"):
                self._density_key = d
            img_m = str(s.value("default_image_model", "") or "").strip()
            if img_m and (img_m in self._MESHY_IMAGE_MODELS
                          or (img_m.startswith("codex:") and len(img_m) > 6)):
                self._default_image_model = img_m
        except Exception:
            pass

    def _save_prefs(self):
        try:
            s = QSettings("HoudiniAI", "Assistant")
            s.setValue("last_provider", self._provider)
            s.setValue("last_model", self._model_name)
        except Exception:
            pass

    def _current_model_supports_vision(self):
        return self._active_model_vision()

    # ---- 推理强度（每个渠道、每个模型能选的档位不同，见 _effort_options） ----
    _EFFORT_LABELS = {"auto": "自动", "none": "不思考", "minimal": "极低", "low": "低", "medium": "中", "high": "高", "xhigh": "超高", "max": "最高", "ultra": "极限"}

    def _sub_kind(self, provider=None):
        """供应商是否是订阅渠道；是则返回 CPA 凭据类型（codex / claude）。"""
        from houdini_agent.subscription import kind_of
        return kind_of(self._provider if provider is None else provider)

    def _claude_api(self):
        """当前是经 Anthropic 协议直连的 Claude 模型（推理强度走 output_config.effort）。"""
        client = getattr(self._session, "client", None) if self._session else None
        if client is None:
            return False
        prov = "custom" if self._is_custom_key(self._provider) else self._provider
        try:
            return bool(client._is_anthropic_protocol(prov, self._model_name))
        except Exception:
            return False

    def _effort_options(self):
        """当前模型的 (可选强度, 默认强度)；不支持调整的模型为 ([], "")。"""
        model = self._model_name
        kind = self._sub_kind()
        if kind:
            from houdini_agent.subscription import default_effort, effort_levels
            return effort_levels(kind, model), default_effort(kind, model)
        if self._claude_api():
            from houdini_agent.utils.ai_client import AIClient
            return AIClient.claude_effort_levels(model), AIClient.claude_default_effort(model)
        return catalog.effort_options("custom" if self._is_custom_key(self._provider) else self._provider, model)

    def _effort_levels(self):
        return self._effort_options()[0]

    def _effort_key(self):
        """强度按「供应商 + 模型」记：同名模型在订阅和中转上能选的档位不同。"""
        return "%s|%s" % (self._provider, self._model_name)

    def _load_effort_prefs(self):
        """读用户选过的强度；以前只按模型名记，按模型所属的渠道补上供应商。"""
        from houdini_agent.subscription.cpa import KINDS, _model_kind
        try:
            raw = json.loads(QSettings("HoudiniAI", "Assistant").value("reasoning_effort", "") or "{}")
        except (TypeError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        by_kind = {v: k for k, v in KINDS.items()}
        return {(k if "|" in k else "%s|%s" % (by_kind[_model_kind(k)], k)): str(v) for k, v in raw.items()}

    def _current_effort(self):
        levels, default = self._effort_options()
        if not levels:
            return ""
        v = self._effort_by_model.get(self._effort_key())
        return v if v in levels else default

    @Slot(result="QVariantList")
    def effortItems(self):
        cur = self._current_effort()
        levels, dflt = self._effort_options()
        en = self._lang == "en"
        out = []
        for v in levels:
            label = self.tr(self._EFFORT_LABELS.get(v, v))   # 只显示当前界面语言
            if v == dflt:
                label += (" (%s)" if en else "（%s）") % self.tr("默认")
            out.append({"label": label, "val": v, "checked": v == cur})
        return out

    def _schedule_ctx_refresh(self):
        if not self._session:
            return
        t = getattr(self, "_ctx_refresh_timer", None)
        if t is None:
            t = self._ctx_refresh_timer = QTimer(self)
            t.setSingleShot(True)
            t.setInterval(0)
            t.timeout.connect(self._refresh_tokens)
        t.start()

    @Slot(str)
    def setReasoningEffort(self, v):
        if v not in self._effort_levels():
            return
        self._effort_by_model[self._effort_key()] = v
        try:
            QSettings("HoudiniAI", "Assistant").setValue("reasoning_effort",
                                                         json.dumps(self._effort_by_model))
        except Exception:
            pass
        self.effortChanged.emit()

    @Slot(bool)
    def setConfirmMode(self, on):
        on = bool(on)
        if on != self._confirm_mode:
            self._confirm_mode = on
            self._set_pref("confirm_mode", on)
            self.confirmModeChanged.emit()
            self.toast.emit(self.tr("执行前确认") if on else self.tr("已切换为跳过权限确认"))

    @Slot(bool)
    def setAutoSilentUpdate(self, on):
        on = bool(on)
        if on != self._auto_silent_update:
            self._auto_silent_update = on
            self._set_pref("auto_silent_update", on)
            self.autoSilentUpdateChanged.emit()
            if on:
                self.silentUpdateCheck()

    @Slot(bool)
    def setMemoryEnabled(self, on):
        on = bool(on)
        if on != self._memory_enabled:
            self._memory_enabled = on
            self._set_pref("memory_enabled", on)
            self.memoryChanged.emit()
            self.toast.emit(self.tr("长期记忆") + (" ON" if on else " OFF"))

    # ---- 自动压缩时机：0 = 自动（快满时），否则上下文用到这个百分比就压缩 ----
    @Slot(int)
    def setCompactAt(self, pct):
        from houdini_agent.utils.ai_client_context import set_compact_at
        self._set_pref("compact_at", set_compact_at(pct))
        self.compactAtChanged.emit()
        try:
            self._refresh_tokens()      # 上下文用量里的「距离压缩」跟着变
        except Exception:
            pass

    # ---- 生图默认模型（Meshy / ChatGPT Codex 订阅） ----
    from houdini_agent.meshy.network_ops import MESHY_IMAGE_CHOICES as _MESHY_IMAGE_CHOICES, \
        MESHY_IMAGE_MODELS as _MESHY_IMAGE_MODELS

    def _codex_logged_in(self):
        return self._sub_logged_in("codex")

    def _codex_image_models(self):
        try:
            from houdini_agent.subscription import manager
            return list(manager.cached_image_models("codex"))
        except Exception:
            return []

    def _effective_default_image_model(self):
        """当前生效的默认生图模型。
        - 用户显式选过则严格沿用；
        - 未显式选择时：若未配置 Meshy Key 且已登录 Codex，自动默认走 Codex 首选生图模型；
          否则用 Meshy 的默认模型（GPT Image 2.6 Flare）。Codex 同样优先最新的 Flare（快速档）。"""
        if self._default_image_model:
            return self._default_image_model
        if self._codex_logged_in():
            has_meshy = False
            try:
                has_meshy = bool(_meshy and _meshy.has_api_key())
            except Exception:
                pass
            if not has_meshy:
                cmodels = self._codex_image_models()
                if cmodels:
                    return "codex:" + next((m for m in cmodels if m.endswith("-flare")), cmodels[0])
        from houdini_agent.meshy.network_ops import DEFAULT_IMAGE_MODEL
        return DEFAULT_IMAGE_MODEL

    # ---- menu data for the UI ----
    @Slot(result="QVariantList")
    def providerItems(self):
        # 内置 provider（不含已废弃的单一 "custom"）+ 自定义供应商
        items = []
        for k in MODEL_MAP.keys():
            if k == "custom":
                continue
            name = label = self.tr(PROVIDER_LABELS.get(k, k))
            login = self._sub_login_state(k)
            if login:
                label += " · " + self.tr("未登录" if login == "out" else "登录已失效")
            items.append({"label": label, "name": name, "login": login, "val": k, "checked": k == self._provider,
                          "ready": self._provider_ready(k)})
        if self._custom_providers:
            items.append({"sep": True})
            for p in self._custom_providers:
                key = "custom:" + p.get("id", "")
                items.append({"label": p.get("name", "Custom"), "val": key,
                              "checked": key == self._provider, "ready": True})
        return items

    def _provider_ready(self, key):
        """供应商能不能直接用：订阅看是否登录，内置看有没有 API Key，自定义的都算。
        对话框的模型选择器只列能用的（和当前的），其余在「管理供应商」里配置。"""
        if self._is_custom_key(key):
            return self._custom_provider(key) is not None
        if self._sub_kind(key):
            return self._sub_logged_in(key)
        try:
            client = self._session.client if self._session else None
            if client is not None and client.has_api_key(key):
                return True
        except Exception:
            pass
        return bool(catalog.resolve_api_key(key))

    @Slot(result="QVariantList")
    def modelItems(self):
        models = self._provider_model_names(self._provider)
        items = [{"label": m, "val": m, "checked": m == self._model_name} for m in models]
        kind = self._sub_kind()
        if kind:
            accs = []
            try:
                from houdini_agent.subscription import manager
                accs = manager.accounts(kind)
            except Exception:
                pass
            brand = {"claude": "Claude", "antigravity": "Google 反重力"}.get(kind, "ChatGPT")
            login_lbl = (self.tr("登录 Google 反重力…") if kind == "antigravity"
                         else self.tr("登录 %s 订阅…" % brand))
            label = ((self.tr("账号：") + (accs[0].get("email") or self.tr(brand))) if accs
                     else login_lbl)
            items += [{"sep": True}, {"label": label, "val": "__sub_account__", "checked": False}]
            if accs:
                items.append({"label": self.tr("退出登录"), "val": "__sub_logout__", "checked": False})
        return items

    # ---- slots called by the UI ----
    @Slot(str, result=bool)
    def setProvider(self, v):
        if self._running:
            self.toast.emit("当前正在运行，模型切换将在本轮结束后再操作")
            return False
        is_custom = self._is_custom_key(v)
        if v == self._provider:
            return False
        if not is_custom and v not in MODEL_MAP:
            return False
        if is_custom and self._custom_provider(v) is None:
            return False
        self._provider = v
        models = self._provider_model_names(v)
        if self._model_name not in models and models:
            self._model_name = models[0]
            self.modelChanged.emit()
        if is_custom:
            self._apply_custom_provider(self._custom_provider(v))
        self.providerChanged.emit()
        self.tokensChanged.emit()
        self._save_prefs()
        if self._sub_kind(v) and not self._sub_logged_in(v):
            self._sub_dialog_provider = v
            self.openSubscriptionDialog.emit()
        return True

    @Slot(str, result=bool)
    def setModel(self, v):
        if v == "__sub_account__":
            self._sub_dialog_provider = self._provider
            self.openSubscriptionDialog.emit()
            return False
        if v == "__sub_logout__":
            self._confirm_sub_logout()
            return False
        if self._running:
            self.toast.emit("当前正在运行，模型切换将在本轮结束后再操作")
            return False
        if v and v != self._model_name:
            self._model_name = v
            self.modelChanged.emit()
            self._save_prefs()
            return True
        return False

    # ---- 自定义供应商管理（设置页「模型与 Provider」用） ----
    @Slot(result="QVariantList")
    def customProviderItems(self):
        out = []
        for p in self._custom_providers:
            pid = p.get("id", "")
            out.append({
                "id": pid, "name": p.get("name", ""),
                "base_url": p.get("base_url", ""), "api_key": p.get("api_key", ""),
                "anthropic": bool(p.get("anthropic")),
                "models": [{"name": m.get("name", ""),
                            "context": self._to_int(m.get("context"), 128000) or 128000,
                            "vision": bool(m.get("vision"))} for m in (p.get("models") or [])],
                "active": self._provider == ("custom:" + pid),
                "configured": bool(p.get("base_url")) and bool(p.get("models")),
            })
        return out

    @Slot(result="QVariantList")
    def builtinProviderItems(self):
        out = []
        for k in MODEL_MAP.keys():
            if k == "custom":
                continue
            out.append({"key": k, "name": self.tr(PROVIDER_LABELS.get(k, k)),
                        "active": self._provider == k, "models": list(MODEL_MAP.get(k, [])),
                        "ready": self._provider_ready(k)})
        return out

    @Slot(str, result="QVariantMap")
    def saveCustomProvider(self, payload_json):
        try:
            d = json.loads(payload_json) if payload_json else {}
        except Exception:
            return {"ok": False, "error": self.tr("无效数据")}
        name = (d.get("name") or "").strip()
        url = (d.get("base_url") or "").strip()
        if not name:
            return {"ok": False, "error": self.tr("请填写名称")}
        if not url or self._is_placeholder_custom_url(url):
            return {"ok": False, "error": self.tr("请填写有效的 Base URL")}
        models = []
        for m in (d.get("models") or []):
            nm = (m.get("name") or "").strip()
            if not nm:
                continue
            models.append({"name": nm,
                           "context": self._to_int(m.get("context"), 128000) or 128000,
                           "vision": bool(m.get("vision"))})
        if not models:
            return {"ok": False, "error": self.tr("请至少添加一个模型")}
        pid = (d.get("id") or "").strip() or uuid.uuid4().hex[:8]
        entry = {"id": pid, "name": name, "base_url": url,
                 "api_key": (d.get("api_key") or "").strip(),
                 "anthropic": bool(d.get("anthropic")), "models": models}
        found = False
        for i, p in enumerate(self._custom_providers):
            if p.get("id") == pid:
                self._custom_providers[i] = entry
                found = True
                break
        if not found:
            self._custom_providers.append(entry)
        self._save_custom_providers()
        if self._provider == ("custom:" + pid):
            self._apply_custom_provider(entry)
            names = [m["name"] for m in models]
            if self._model_name not in names:
                self._model_name = names[0]
                self.modelChanged.emit()
            self.providerChanged.emit()
            self.tokensChanged.emit()
        self.customProvidersChanged.emit()
        return {"ok": True, "id": pid}

    @Slot(str, result=str)
    def probeCustomProvider(self, payload_json):
        """「测试连接」：后台请求供应商的 /models，结果用 customProviderProbed 发回（带 token 对应这次请求）。"""
        try:
            d = json.loads(payload_json) if payload_json else {}
        except ValueError:
            d = {}
        token = uuid.uuid4().hex[:8]

        def work():
            r = catalog.probe_custom_models(str(d.get("base_url") or ""), str(d.get("api_key") or ""),
                                            bool(d.get("anthropic")))
            r["token"] = token
            self._sigProbe.emit(json.dumps(r, ensure_ascii=False))
        threading.Thread(target=work, daemon=True).start()
        return token

    def _on_provider_probed(self, payload):
        self.customProviderProbed.emit(payload)

    @Slot(str)
    def deleteCustomProvider(self, pid):
        pid = (pid or "").strip()
        self._custom_providers = [p for p in self._custom_providers if p.get("id") != pid]
        self._save_custom_providers()
        if self._provider == ("custom:" + pid):
            self._revert_provider_from_custom()
        self.customProvidersChanged.emit()

    @Slot(str, str)
    def selectProviderModel(self, provider_key, model_name):
        if provider_key and provider_key != self._provider:
            self.setProvider(provider_key)
        if model_name and model_name != self._model_name:
            self.setModel(model_name)

    @Slot(str)
    def openProviderApiKey(self, provider):
        if self._sub_kind(provider or self._provider):
            self._sub_dialog_provider = provider or self._provider
            self.openSubscriptionDialog.emit()
            return
        try:
            self.openApiKeyDialog.emit(provider or self._provider)
        except Exception as e:
            print("[controller] open provider api key failed:", e)

    @Slot(str, result=bool)
    def setMode(self, m):
        if self._running:
            self.toast.emit("当前正在运行，模式切换将在本轮结束后再操作")
            return False
        self._mode = m
        self.modeChanged.emit()
        return True

    @Slot(float)
    def setFontScale(self, v):
        try:
            v = round(max(0.7, min(1.6, float(v))), 2)
        except Exception:
            return
        if v != self._font_scale:
            self._font_scale = v
            self._set_pref("font_scale", v)
            self.fontScaleChanged.emit()

    @Slot(str)
    def setAppTheme(self, v):
        v = str(v or "")
        if v in ("noir", "graphite", "midnight", "day") and v != self._app_theme:
            self._app_theme = v
            self._set_pref("app_theme", v)
            self.appearanceChanged.emit()

    @Slot(str)
    def setAccentKey(self, v):
        v = str(v or "")
        if v in ("warm", "steel", "celadon", "clay", "neutral") and v != self._accent_key:
            self._accent_key = v
            self._set_pref("accent_key", v)
            self.appearanceChanged.emit()

    @Slot(str)
    def setFontFamilyKey(self, v):
        v = str(v or "")
        if v in ("editorial", "modern", "mono") and v != self._font_family_key:
            self._font_family_key = v
            self._set_pref("font_family_key", v)
            self.appearanceChanged.emit()

    @Slot(str)
    def setDensityKey(self, v):
        v = str(v or "")
        if v in ("compact", "normal", "roomy") and v != self._density_key:
            self._density_key = v
            self._set_pref("density_key", v)
            self.appearanceChanged.emit()

    @Slot(bool)
    def setAskDeleteSession(self, on):
        on = bool(on)
        if on != self._ask_delete_session:
            self._ask_delete_session = on
            self._set_pref("ask_delete_session", on)
            self.askDeleteSessionChanged.emit()

    def _set_language(self, lang):
        self._lang = lang
        from houdini_agent.utils.lang import set_language
        set_language(lang)
        self.langChanged.emit()
        self.providerChanged.emit()   # providerLabel / 思考强度标签
        self.sceneChanged.emit()      # 场景状态行

    def _open_api_key(self):
        if not self._session:
            self.toast.emit("AI 后端尚未就绪，请稍候几秒再试")
            return
        if self._sub_kind():
            self._sub_dialog_provider = self._provider
            self.openSubscriptionDialog.emit()
            return
        try:
            self.openApiKeyDialog.emit(self._provider)
        except Exception as e:
            print("[controller] set api key failed:", e)

    @Slot(str, str, result=bool)
    def submitApiKey(self, provider, key):
        key = (key or "").strip()
        provider = provider or self._provider
        if not key:
            self.toast.emit("API Key 不能为空")
            return False
        # Meshy 不是聊天 provider，单独路由到自包含的 meshy 模块（不依赖聊天后端）
        if provider == "meshy":
            if _meshy is None:
                self.toast.emit(self.tr("Meshy 集成不可用"))
                return False
            ok = _meshy.set_api_key(key, persist=True)
            self.toast.emit(self.tr("已连接 Meshy 账号。") if ok else self.tr("保存 Meshy Key 失败"))
            if ok:
                # 校验并同步账号信息（余额 + 资产）
                self.syncMeshyAccount()
                self.refreshLibrary()
            return bool(ok)
        if not self._session:
            self.toast.emit("AI 后端尚未就绪，请稍候几秒再试")
            return False
        try:
            self._session.client.set_api_key(key, persist=True, provider=provider)
            self.toast.emit("已保存 %s 的 API Key。" % provider)
            return True
        except Exception as e:
            self._info("API Key", "保存失败：%s" % e)
            return False

    # ---- 多自定义供应商：数据模型 / 持久化 / 运行时应用 ----
    @staticmethod
    def _is_custom_key(key):
        return bool(key) and isinstance(key, str) and key.startswith("custom:")

    def _custom_provider(self, key):
        """按激活键 'custom:<id>' 取得供应商 dict；非自定义或未找到返回 None。"""
        if not self._is_custom_key(key):
            return None
        pid = key[len("custom:"):]
        for p in self._custom_providers:
            if p.get("id") == pid:
                return p
        return None

    def _provider_model_names(self, key):
        p = self._custom_provider(key)
        if p is not None:
            return [m.get("name") for m in (p.get("models") or []) if m.get("name")]
        kind = self._sub_kind(key)
        if kind:
            try:
                from houdini_agent.subscription import manager
                return manager.cached_models(kind)
            except Exception:
                pass
        return MODEL_MAP.get(key, [])

    def _model_meta(self, key, model):
        p = self._custom_provider(key)
        if p is not None:
            for m in (p.get("models") or []):
                if m.get("name") == model:
                    return m
        return None

    @Slot()
    def openContextLimitsFile(self):
        """打开手动指定上下文上限的配置文件（没有就先写一份带说明的模板）。"""
        try:
            path = context_overrides.ensure_file()
            if sys.platform == "win32":
                subprocess.Popen(["notepad.exe", path])      # .json 不一定有关联的程序
            else:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        except OSError as e:
            self.toast.emit(str(e))

    def _check_context_limits(self):
        """发消息时调用：配置文件写错了就提示（同一个错误只提示一次）。"""
        err = context_overrides.error()
        if err and err != getattr(self, "_ctx_limits_error", ""):
            self.toast.emit(self.tr("上下文配置文件有误，写错的部分没有生效：%s") % err)
        self._ctx_limits_error = err

    def _active_model_context(self):
        meta = self._model_meta(self._provider, self._model_name)
        if meta is not None:
            return self._to_int(meta.get("context"), 128000) or 128000
        return (context_overrides.get(self._provider, self._model_name)
                or self._default_context(self._provider, self._model_name))

    def _default_context(self, provider, model):
        """供应商给的上下文窗口（不算用户手动改的）。"""
        kind = self._sub_kind(provider)
        if kind:
            # 订阅渠道的窗口与同名模型的 API 直连不同（Codex 多为 272K），按订阅目录取
            from houdini_agent.subscription import model_context
            return model_context(kind, model)
        # 静态表未命中时回落到 catalog 的推断（缓存 meta → 静态表 → 家族推断）
        return CONTEXT_LIMITS.get(model) or catalog.context_limit(model, provider)

    @Slot(result="QVariantMap")
    def contextLimitItems(self):
        """设置页「上下文上限」：能用的内置供应商的模型，各自的默认值和手动改过的值。
        自定义供应商在「编辑」里填上下文，不在这里。"""
        manual = context_overrides.overrides()
        keys = [k for k in MODEL_MAP if k in context_overrides.PROVIDERS
                and (self._provider_ready(k) or manual.get(k))]
        keys.sort(key=lambda k: k != self._provider)
        groups = []
        for k in keys:
            names = list(dict.fromkeys(self._provider_model_names(k) + [m for m in manual.get(k, {}) if m != "*"]))
            rows = [{"model": m, "default": self._default_context(k, m), "override": manual.get(k, {}).get(m) or 0}
                    for m in names]
            if "*" in manual.get(k, {}):
                rows.insert(0, {"model": "*", "default": 0, "override": manual[k]["*"]})
            groups.append({"key": k, "name": self.tr(PROVIDER_LABELS.get(k, k)), "rows": rows})
        return {"groups": groups, "error": context_overrides.error(),
                "current": {"provider": self._provider, "model": self._model_name}}

    @Slot(str, str, str, result="QVariantMap")
    def setContextLimit(self, provider, model, value):
        """改一个模型的上下文上限（value 为空恢复默认），写进配置文件，马上生效。"""
        try:
            n = context_overrides.set_limit(provider, model, value)
        except (ValueError, OSError) as e:
            return {"ok": False, "error": str(e)}
        self.tokensChanged.emit()
        return {"ok": True, "override": n or 0}

    def _active_model_vision(self):
        meta = self._model_meta(self._provider, self._model_name)
        if meta is not None:
            return bool(meta.get("vision"))
        if self._sub_kind():
            return True     # Codex / Claude 订阅目录里的模型都支持图片输入
        if self._model_name in VISION_MODELS:
            return True
        return catalog.supports_vision(self._model_name, self._provider)

    def _apply_custom_provider(self, p):
        """把某自定义供应商的 url/key/协议应用到 client（被选中或运行前调用）。"""
        if not (self._session and p):
            return
        try:
            self._session.client.set_custom_provider(
                str(p.get("base_url", "")), str(p.get("api_key", "")),
                True, bool(p.get("anthropic")))
        except Exception as e:
            print("[controller] apply custom provider failed:", e)

    def _save_custom_providers(self):
        try:
            QSettings("HoudiniAI", "Assistant").setValue(
                "custom_providers", json.dumps(self._custom_providers, ensure_ascii=False))
        except Exception as e:
            print("[controller] save custom providers failed:", e)

    def _load_custom_providers(self):
        """从 QSettings 读取自定义供应商列表。"""
        s = QSettings("HoudiniAI", "Assistant")
        out = []
        try:
            raw = s.value("custom_providers", "")
            if raw:
                data = json.loads(raw) if isinstance(raw, str) else raw
                if isinstance(data, list):
                    for p in data:
                        if isinstance(p, dict) and p.get("id") and p.get("base_url"):
                            p.setdefault("name", p.get("id"))
                            p.setdefault("api_key", "")
                            p.setdefault("anthropic", False)
                            p.setdefault("models", [])
                            out.append(p)
        except Exception as e:
            print("[controller] load custom providers failed:", e)
        self._custom_providers = out
        self._seed_duojie_preset(s)

    def _seed_duojie_preset(self, s):
        """首次运行（或从内置 Duojie 的旧版本升级）时写入一次预置的 Duojie 自定义供应商。

        - 之后用户可以像其它自定义供应商一样编辑 / 删除，删掉后不会再被加回来；
        - 旧版内置 Duojie 的 Key（环境变量或配置文件 duojie_api_key）搬进这条记录，
          配置文件里的 duojie_api_key 随即删除；
        - 旧版选中的是 Duojie 且有 Key：选择改成这条自定义供应商（模型不变）；
          没有 Key：清空选择，不替用户默认选任何供应商。
        """
        if self._qbool(s.value("duojie_preset_seeded", False), False):
            return
        from shared.common_utils import load_config, save_config
        cfg, _ = load_config("ai", dcc_type="houdini")
        cfg = cfg or {}
        key = ""
        for env_var in ("DUOJIE_API_KEY", "DCC_AI_DUOJIE_API_KEY"):
            key = (os.environ.get(env_var) or "").strip()
            if key:
                break
        key = key or str(cfg.get("duojie_api_key") or "").strip()
        preset = copy.deepcopy(catalog.DUOJIE_PRESET)
        preset["api_key"] = key
        pkey = "custom:" + preset["id"]
        if str(s.value("last_provider", "") or "") == "duojie":
            last_m = str(s.value("last_model", "") or "")
            if key:
                if last_m and last_m not in [m["name"] for m in preset["models"]]:
                    preset["models"].append({"name": last_m,
                                             "context": catalog.context_limit(last_m) or 128000,
                                             "vision": bool(catalog.supports_vision(last_m))})
                s.setValue("last_provider", pkey)
            else:
                s.setValue("last_provider", "")
                s.setValue("last_model", "")
        if not any(p.get("id") == preset["id"] for p in self._custom_providers):
            self._custom_providers.append(preset)
            self._save_custom_providers()
        if "duojie_api_key" in cfg:
            cfg.pop("duojie_api_key", None)
            save_config("ai", cfg, dcc_type="houdini")
        s.setValue("duojie_preset_seeded", True)

    def _load_custom(self):
        """会话建立/切换后，如果当前激活的是某自定义供应商，把它的配置应用到 client。"""
        p = self._custom_provider(self._provider)
        if p is not None:
            self._apply_custom_provider(p)

    @staticmethod
    def _is_placeholder_custom_url(url):
        try:
            from urllib.parse import urlparse
            p = urlparse((url or "").strip())
            host = (p.hostname or "").lower()
            if p.scheme not in ("http", "https") or not host:
                return True
            return host in ("example.com", "example.org", "example.net")
        except Exception:
            return True

    def _revert_provider_from_custom(self):
        # 当前的自定义供应商被删除：回到「未选择」，不替用户挑别的供应商
        self._provider = ""
        self._model_name = ""
        self.providerChanged.emit()
        self.modelChanged.emit()
        self._save_prefs()
