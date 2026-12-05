# -*- coding: utf-8 -*-
"""Houdini Agent 社区：账号登录、作品草稿打包、发布 / 更新（接口约定在私有仓库 houdini-agent-community 的 API.md）。

client   接口客户端（登录、token 持久化、multipart 上传）
bundle   草稿目录与作品包（本地校验限制、打 zip）
publish  发布流程：发布卡数据、来源信息（provenance）、确认后的上传
"""

from . import bundle, client, publish  # noqa: F401
