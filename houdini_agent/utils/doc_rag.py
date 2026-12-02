# -*- coding: utf-8 -*-
"""
Houdini 文档轻量级索引系统（重写版）

替代旧的全量向量化 RAG，采用 **dict 索引** 实现 O(1) 查找：
  - 节点名 → 文档  (from nodes.zip)
  - VEX 函数 → 签名+描述  (from vex.zip)
  - HOM 类/方法 → 签名+描述  (from hom.zip)
  - 知识库 → 分段检索  (from Doc/*.txt)

数据源：Houdini help 目录下的 ZIP 文件（wiki 标记格式） + Doc/*.txt 知识库
"""

import os
import re
import json
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass


# ============================================================
# 数据结构
# ============================================================

@dataclass
class NodeDoc:
    """节点文档"""
    node_type: str          # 内部名, e.g. "attribwrangle"
    context: str            # sop / dop / obj / cop2 / ...
    title: str              # 显示名称
    description: str        # 简要描述 (≤300 chars)
    parameters: list        # [[name, description], ...]  (≤15 条)
    tags: str = ""          # 文档里的 #tags（检索用）
    deprecated: bool = False


@dataclass
class VexDoc:
    """VEX 函数文档"""
    name: str               # 函数名
    signature: str          # 完整签名
    description: str        # 简要描述
    category: str           # 分类, e.g. "attrib", "geo"


@dataclass
class HomDoc:
    """HOM 类/方法文档"""
    name: str               # 完整名称, e.g. "hou.Node"
    doc_type: str           # class / method / function / homclass
    signature: str          # 方法签名
    description: str        # 简要描述


@dataclass
class KnowledgeChunk:
    """知识库文档片段"""
    title: str              # 小节标题
    content: str            # 小节内容 (≤2000 chars)
    source: str             # 来源文件名
    keywords: List[str]     # 关键词列表 (小写)


_CACHE_VERSION = 3   # 解析或缓存结构变化时加一，旧缓存自动重建

# ============================================================
# 核心：轻量级文档索引
# ============================================================

class HoudiniDocIndex:
    """Houdini 文档轻量级索引

    使用 dict 实现 O(1) 查找，替代全量向量化。
    索引来源：$HFS/houdini/help 目录下的 ZIP 文件。
    """

    def __init__(self, help_dir: Optional[str] = None):
        self._help_dir = self._resolve_help_dir(help_dir)

        # 三大索引
        self.node_index: Dict[str, NodeDoc] = {}
        self.vex_index: Dict[str, VexDoc] = {}
        self.hom_index: Dict[str, HomDoc] = {}

        # 知识库索引
        self.knowledge_chunks: List[KnowledgeChunk] = []

        # 辅助索引
        self._node_aliases: Dict[str, str] = {}         # 别名(小写) → node_type
        self._vex_categories: Dict[str, List[str]] = {}  # category → [func_names]
        self._all_node_types: Optional[set] = None       # 懒初始化
        self._corpus_cache: Optional[list] = None        # 检索语料（懒构建）

        # 缓存
        project_root = Path(__file__).parent.parent.parent
        self._cache_dir = project_root / "cache" / "doc_index"
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._doc_dir = project_root / "Doc"

        self._load_or_build()
        self._load_knowledge_base()

    # ==========================================================
    # 帮助目录发现
    # ==========================================================

    @staticmethod
    def _resolve_help_dir(help_dir: Optional[str]) -> Optional[Path]:
        """自动发现文档目录（含 ZIP 文件）

        查找顺序：显式传入的路径 → 当前 Houdini（HFS）自带的帮助 → 程序自带的 Doc/
        """
        REQUIRED_ZIPS = ("nodes.zip", "vex.zip", "hom.zip")

        def _has_zips(d: Path) -> bool:
            return d.is_dir() and any((d / z).exists() for z in REQUIRED_ZIPS)

        # 0. 显式路径
        if help_dir:
            p = Path(help_dir)
            if _has_zips(p):
                return p

        # 1. 当前运行的 Houdini 自带的帮助（检索在 Houdini 进程里执行，版本与场景一致）
        hfs = os.environ.get("HFS")
        if hfs:
            p = Path(hfs) / "houdini" / "help"
            if _has_zips(p):
                return p
        try:
            import hou  # type: ignore
            hfs_val = hou.getenv("HFS", "")
            if hfs_val:
                p = Path(hfs_val) / "houdini" / "help"
                if _has_zips(p):
                    return p
        except Exception:
            pass

        # 2. 程序自带的 Doc/（没有 Houdini 环境时兜底）
        bundled = Path(__file__).parent.parent.parent / "Doc"
        if _has_zips(bundled):
            return bundled
        return None

    # ==========================================================
    # 索引加载 / 构建 / 缓存
    # ==========================================================

    def _load_or_build(self):
        cache_file = self._cache_dir / "houdini_doc_index.json"

        if cache_file.exists():
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("help_dir") == str(self._help_dir) and data.get("version") == _CACHE_VERSION:
                    self._load_from_cache(data)
                    print(f"[DocIndex] 缓存加载: {len(self.node_index)} 节点, "
                          f"{len(self.vex_index)} VEX, {len(self.hom_index)} HOM")
                    return
            except Exception as e:
                print(f"[DocIndex] 缓存失败: {e}")

        if not self._help_dir:
            print("[DocIndex] 未找到 Houdini help 目录，文档索引为空")
            return

        print(f"[DocIndex] 构建索引: {self._help_dir} ...")
        self._build_indexes()

        try:
            self._save_to_cache(cache_file)
            print(f"[DocIndex] 已缓存: {len(self.node_index)} 节点, "
                  f"{len(self.vex_index)} VEX, {len(self.hom_index)} HOM")
        except Exception as e:
            print(f"[DocIndex] 缓存保存失败: {e}")

    def _build_indexes(self):
        """从 ZIP 文件构建所有索引"""
        for name, builder in [("nodes.zip", self._build_node_index),
                               ("vex.zip",   self._build_vex_index),
                               ("hom.zip",   self._build_hom_index)]:
            zp = self._help_dir / name
            if zp.exists():
                print(f"[DocIndex]   解析 {name} ...")
                builder(zp)
        self._build_aliases()

    # ==========================================================
    # 知识库加载（Doc/*.txt 文件）
    # ==========================================================

    def _load_knowledge_base(self):
        """从 Doc/ 目录递归加载 .txt 知识库文件，按 ## 标题分段

        改进:
        1. 递归加载子目录 Doc/**/*.txt
        2. 知识库缓存: 将解析结果序列化到 JSON 缓存
        3. 增量检测: 按文件修改时间判断是否需要重新解析
        """
        if not self._doc_dir or not self._doc_dir.is_dir():
            return

        # 递归发现所有 .txt 文件
        txt_files = sorted(self._doc_dir.rglob("*.txt"))
        if not txt_files:
            return

        kb_cache_file = self._cache_dir / "knowledge_base_cache.json"

        # 构建文件指纹 {相对路径: mtime}
        file_fingerprints = {}
        for txt_path in txt_files:
            rel = txt_path.relative_to(self._doc_dir)
            file_fingerprints[str(rel)] = txt_path.stat().st_mtime

        # 尝试增量加载缓存
        if kb_cache_file.exists():
            try:
                with open(kb_cache_file, "r", encoding="utf-8") as f:
                    cache_data = json.load(f)
                cached_fingerprints = cache_data.get("fingerprints", {})
                # 比较指纹: 完全一致则直接加载缓存
                if cached_fingerprints == file_fingerprints:
                    for chunk_data in cache_data.get("chunks", []):
                        self.knowledge_chunks.append(KnowledgeChunk(
                            title=chunk_data["title"],
                            content=chunk_data["content"],
                            source=chunk_data["source"],
                            keywords=chunk_data["keywords"],
                        ))
                    print(f"[DocIndex] 知识库缓存加载: {len(self.knowledge_chunks)} 个片段 "
                          f"(来自 {len(txt_files)} 个文件)")
                    return
                else:
                    print(f"[DocIndex] 知识库文件变更，重新解析...")
            except Exception as e:
                print(f"[DocIndex] 知识库缓存读取失败: {e}")

        # 全量解析
        for txt_path in txt_files:
            try:
                text = txt_path.read_text(encoding="utf-8")
                # 使用相对路径作为 source（保留子目录信息）
                rel = txt_path.relative_to(self._doc_dir)
                source = str(rel.with_suffix("")).replace("\\", "/")
                chunks = self._parse_txt_sections(text, source)
                self.knowledge_chunks.extend(chunks)
            except Exception as e:
                print(f"[DocIndex] 读取知识库 {txt_path.name} 失败: {e}")

        if self.knowledge_chunks:
            print(f"[DocIndex] 知识库加载: {len(self.knowledge_chunks)} 个片段 "
                  f"(来自 {len(txt_files)} 个文件)")

            # 保存缓存
            try:
                cache_data = {
                    "fingerprints": file_fingerprints,
                    "chunks": [
                        {
                            "title": c.title,
                            "content": c.content,
                            "source": c.source,
                            "keywords": c.keywords,
                        }
                        for c in self.knowledge_chunks
                    ],
                }
                with open(kb_cache_file, "w", encoding="utf-8") as f:
                    json.dump(cache_data, f, ensure_ascii=False, separators=(",", ":"))
                print(f"[DocIndex] 知识库缓存已保存")
            except Exception as e:
                print(f"[DocIndex] 知识库缓存保存失败: {e}")

    @staticmethod
    def _parse_txt_sections(text: str, source: str) -> List[KnowledgeChunk]:
        """将 .txt 文件按 ## 标题分段

        每个以 ## 开头的行作为一个新段落的标题。
        段落内容最多保留 2000 字符。
        """
        chunks: List[KnowledgeChunk] = []
        current_title = ""
        current_lines: List[str] = []

        def _flush():
            if current_title and current_lines:
                content = '\n'.join(current_lines).strip()
                if len(content) > 30:  # 跳过过短的段落
                    # 提取关键词：英文标识符 + 中文词组
                    keywords_en = [w.lower() for w in
                                   re.findall(r'[a-zA-Z_@][a-zA-Z0-9_@.]*', current_title + ' ' + content)
                                   if len(w) >= 2]
                    keywords_cn = re.findall(r'[\u4e00-\u9fff]{2,}', current_title)
                    all_kw = list(set(keywords_en + keywords_cn))
                    chunks.append(KnowledgeChunk(
                        title=current_title,
                        content=content[:2000],
                        source=source,
                        keywords=all_kw[:50],  # 最多50个关键词
                    ))

        for line in text.split('\n'):
            # 匹配 "## 标题" (二级标题)
            m = re.match(r'^##\s+(.+)', line)
            if m:
                title_text = m.group(1).strip()
                # 跳过装饰分隔线 (如 "## ========" 或 "## ------")
                if re.match(r'^[=\-#*~]{3,}$', title_text):
                    continue
                _flush()
                current_title = title_text
                current_lines = []
            else:
                current_lines.append(line)

        _flush()
        return chunks

    def search_knowledge(self, query: str, top_k: int = 3) -> List[dict]:
        """在知识库中搜索与查询匹配的片段"""
        if not self.knowledge_chunks:
            return []

        ql = query.lower()
        # 提取查询中的关键词
        query_words = set(re.findall(r'[a-zA-Z_@][a-zA-Z0-9_@.]*', ql))
        query_cn = set(re.findall(r'[\u4e00-\u9fff]{2,}', query))

        scored: List[tuple] = []
        for chunk in self.knowledge_chunks:
            score = 0.0
            # 英文关键词匹配
            chunk_kw_set = set(chunk.keywords)
            matched = query_words & chunk_kw_set
            score += len(matched) * 0.3
            # 中文关键词匹配
            for cn in query_cn:
                if cn in chunk.title or cn in chunk.content[:200]:
                    score += 0.5
            # 精确子串匹配（标题）
            for w in query_words:
                if len(w) >= 3 and w in chunk.title.lower():
                    score += 0.8
            if score > 0.2:
                scored.append((score, chunk))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for score, chunk in scored[:top_k]:
            # 截取内容摘要
            snippet = chunk.content[:300]
            if len(chunk.content) > 300:
                snippet += "..."
            results.append({
                "type": "knowledge",
                "name": chunk.title,
                "snippet": f"[知识库] {chunk.title}\n{snippet}",
                "score": min(score, 1.0),
                "source": chunk.source,
            })
        return results

    # --- 缓存序列化 ---

    def _save_to_cache(self, path: Path):
        data = {
            "help_dir": str(self._help_dir),
            "version": _CACHE_VERSION,
            "nodes": [
                {"node_type": v.node_type, "context": v.context, "title": v.title,
                 "description": v.description, "parameters": v.parameters,
                 "tags": v.tags, "deprecated": v.deprecated}
                for v in self._unique_nodes()
            ],
            "vex": {
                k: {"name": v.name, "signature": v.signature,
                     "description": v.description, "category": v.category}
                for k, v in self.vex_index.items()
            },
            "hom": {
                k: {"name": v.name, "doc_type": v.doc_type,
                     "signature": v.signature, "description": v.description}
                for k, v in self.hom_index.items()
            },
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

    def _load_from_cache(self, data: dict):
        for v in data.get("nodes", []):
            self._register_node(NodeDoc(**v))

        for k, v in data.get("vex", {}).items():
            self.vex_index[k] = VexDoc(**v)
            if v.get("category"):
                self._vex_categories.setdefault(v["category"], []).append(k)

        for k, v in data.get("hom", {}).items():
            self.hom_index[k] = HomDoc(**v)

        self._build_aliases()

    # ==========================================================
    # Wiki 格式解析器
    # ==========================================================

    @staticmethod
    def _parse_wiki(text: str) -> dict:
        """解析 Houdini wiki 标记格式文档

        格式概要::

            = Title =
            #type: homclass
            #context: sop
            #internal: nodename

            \\"\\"\\"Brief description\\"\\"\\"

            Body text ...

            @parameters
            Param Name:
                Description

            @methods
            ::`methodName(args)`:
                Description
        """
        doc: Dict[str, Any] = {
            "title": "", "type": "", "context": "", "internal": "",
            "status": "", "tags": "",
            "description": "", "body": "", "sections": {},
        }

        lines = text.split("\n")
        i, n = 0, len(lines)

        # 头部：= Title = 与 #key: value 元数据，先后顺序不固定
        while i < n:
            line = lines[i].strip()
            if not line:
                i += 1
                continue
            m = re.match(r"^=\s+(.+?)\s+=\s*$", line)
            if m and not doc["title"]:
                doc["title"] = m.group(1).strip()
                i += 1
                continue
            m = re.match(r"^#(\w+):\s*(.*)", line)
            if m:
                key, val = m.group(1).lower(), m.group(2).strip()
                if key in doc and key not in ("description", "body", "sections"):
                    doc[key] = val
                i += 1
                continue
            break

        # """description"""
        while i < n and not lines[i].strip():
            i += 1
        if i < n and lines[i].strip().startswith('"""'):
            dl = lines[i].strip()
            if dl.endswith('"""') and len(dl) > 6:
                doc["description"] = dl[3:-3].strip()
                i += 1
            else:
                parts = [dl[3:]]
                i += 1
                while i < n:
                    if '"""' in lines[i]:
                        parts.append(lines[i].split('"""')[0])
                        i += 1
                        break
                    parts.append(lines[i])
                    i += 1
                doc["description"] = "\n".join(parts).strip()

        # Body + @sections
        cur_sec = "_body"
        buf: List[str] = []
        while i < n:
            line = lines[i]
            s = line.strip()
            if s.startswith("@") and len(s) > 1 and s[1:].split()[0].isalpha():
                # 保存上一段
                text_block = "\n".join(buf).strip()
                if text_block:
                    if cur_sec == "_body":
                        doc["body"] = text_block
                    else:
                        doc["sections"][cur_sec] = text_block
                cur_sec = s[1:].split()[0]
                buf = []
            else:
                buf.append(line)
            i += 1

        text_block = "\n".join(buf).strip()
        if text_block:
            if cur_sec == "_body":
                doc["body"] = text_block
            else:
                doc["sections"][cur_sec] = text_block

        return doc

    # ==========================================================
    # 节点索引  (nodes.zip)
    # ==========================================================

    def _build_node_index(self, zip_path: Path):
        count = 0
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for name in zf.namelist():
                    if not name.endswith(".txt") or "/_" in name or name.startswith("_"):
                        continue
                    try:
                        raw = zf.read(name).decode("utf-8", errors="ignore")
                        doc = self._parse_wiki(raw)

                        internal = doc.get("internal", "")
                        context = doc.get("context", "")
                        if not internal:
                            parts = name.replace("\\", "/").split("/")
                            internal = Path(parts[-1]).stem
                            if not context and len(parts) >= 3:
                                context = parts[-2] if parts[-2] != "nodes" else ""
                        if not internal:
                            continue

                        params = self._parse_parameters(
                            doc.get("sections", {}).get("parameters", "")
                        )

                        nd = NodeDoc(
                            node_type=internal,
                            context=context,
                            title=doc.get("title") or internal,
                            description=doc.get("description", "")[:300],
                            parameters=params[:15],
                            tags=doc.get("tags", ""),
                            deprecated=(doc.get("status", "").lower() == "deprecated"
                                        or "_deprecated" in raw[:3000]),
                        )
                        self._register_node(nd)
                        count += 1
                    except Exception:
                        continue
        except Exception as e:
            print(f"[DocIndex] nodes.zip 失败: {e}")
        print(f"[DocIndex]   -> {count} 节点文档")

    _CTX_PRIORITY = {"sop": 0, "obj": 1, "dop": 2, "lop": 3, "cop": 4, "vop": 5}

    def _register_node(self, nd: NodeDoc):
        """短名指向最常用的那个（SOP > OBJ > DOP > …，弃用的靠后）；context/短名 唯一。"""
        def rank(d):
            return (d.deprecated, self._CTX_PRIORITY.get(d.context, 99))
        existing = self.node_index.get(nd.node_type)
        if existing is None or rank(nd) < rank(existing):
            self.node_index[nd.node_type] = nd
        if nd.context:
            self.node_index[f"{nd.context}/{nd.node_type}"] = nd
        self._corpus_cache = None

    def _unique_nodes(self) -> List[NodeDoc]:
        seen, out = set(), []
        for d in self.node_index.values():
            if id(d) not in seen:
                seen.add(id(d))
                out.append(d)
        return out

    # ==========================================================
    # VEX 索引  (vex.zip)
    # ==========================================================

    def _build_vex_index(self, zip_path: Path):
        count = 0
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for name in zf.namelist():
                    if not name.endswith(".txt") or "/_" in name:
                        continue
                    try:
                        raw = zf.read(name).decode("utf-8", errors="ignore")
                        doc = self._parse_wiki(raw)
                        func_name = doc.get("internal", "") or Path(name).stem
                        if not func_name or func_name.startswith("_"):
                            continue

                        # 从 body / usage section 提取签名
                        sig_src = (doc.get("body", "") + "\n"
                                   + doc.get("sections", {}).get("usage", ""))
                        sig = ""
                        sig_m = re.search(r"`([^`]+)`", sig_src)
                        if sig_m:
                            sig = sig_m.group(1)

                        parts = name.replace("\\", "/").split("/")
                        cat = parts[-2] if len(parts) >= 2 and parts[-2] != "vex" else ""

                        self.vex_index[func_name] = VexDoc(
                            name=func_name,
                            signature=sig[:200],
                            description=doc.get("description", "")[:200],
                            category=cat,
                        )
                        if cat:
                            self._vex_categories.setdefault(cat, []).append(func_name)
                        count += 1
                    except Exception:
                        continue
        except Exception as e:
            print(f"[DocIndex] vex.zip 失败: {e}")
        print(f"[DocIndex]   → {count} VEX 函数")

    # ==========================================================
    # HOM 索引  (hom.zip)
    # ==========================================================

    def _build_hom_index(self, zip_path: Path):
        count = 0
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for name in zf.namelist():
                    if not name.endswith(".txt") or "/_" in name:
                        continue
                    try:
                        raw = zf.read(name).decode("utf-8", errors="ignore")
                        doc = self._parse_wiki(raw)
                        title = doc.get("title", "")
                        if not title:
                            title = "hou." + Path(name).stem

                        # 主条目
                        self.hom_index[title] = HomDoc(
                            name=title,
                            doc_type=doc.get("type", "") or "class",
                            signature="",
                            description=doc.get("description", "")[:300],
                        )
                        count += 1

                        # 提取方法（类的 @methods）与函数（模块的 @functions，如 hou.undos.group）
                        secs = doc.get("sections", {})
                        for sec in ("methods", "functions"):
                            if secs.get(sec):
                                count += self._extract_hom_methods(title, secs[sec])
                    except Exception:
                        continue
        except Exception as e:
            print(f"[DocIndex] hom.zip 失败: {e}")
        print(f"[DocIndex]   → {count} HOM 条目")

    def _extract_hom_methods(self, parent: str, text: str) -> int:
        """从 @methods / @functions 提取签名：  ::`name(args)`:  或  ::`name(args)` -> `Type`:"""
        count = 0
        for m in re.finditer(r"^::`(\w+)\(([^)]*)\)`(?:\s*->\s*(.+?))?\s*:\s*$", text, re.M):
            mname = m.group(1)
            margs = m.group(2)
            ret = re.sub(r"[`\[\]]|Hom:", "", m.group(3) or "").strip()
            full = f"{parent}.{mname}"

            # 取紧随其后的缩进行作为描述
            pos = m.end()
            desc_lines = []
            for line in text[pos:].split("\n"):
                stripped = line.strip()
                if not stripped:
                    continue
                if line.startswith("    ") or line.startswith("\t"):
                    if stripped.startswith("#"):      # #cppname: / #replaces: 等元数据
                        continue
                    desc_lines.append(stripped)
                    if len(desc_lines) >= 2:
                        break
                else:
                    break  # 非缩进行 = 描述结束

            self.hom_index[full] = HomDoc(
                name=full,
                doc_type="method",
                signature=f"{mname}({margs})" + (f" -> {ret}" if ret else ""),
                description=" ".join(desc_lines)[:200],
            )
            count += 1
        return count

    # ==========================================================
    # 参数解析
    # ==========================================================

    @staticmethod
    def _parse_parameters(text: str) -> list:
        """解析 @parameters 段落 → [[name, desc], ...]"""
        params: list = []
        if not text:
            return params
        cur_name = ""
        cur_desc: List[str] = []
        for line in text.split("\n"):
            s = line.strip()
            if not s:
                continue
            # 跳过 wiki include 指令
            if s.startswith(":include") or s.startswith("#include"):
                continue
            if s.endswith(":") and not line.startswith((" ", "\t")):
                if cur_name and not cur_name.startswith(":"):
                    params.append([cur_name, " ".join(cur_desc)[:150]])
                cur_name = s[:-1].strip()
                cur_desc = []
            elif cur_name and (line.startswith("    ") or line.startswith("\t")):
                cur_desc.append(s)
        if cur_name and not cur_name.startswith(":"):
            params.append([cur_name, " ".join(cur_desc)[:150]])
        return params

    # ==========================================================
    # 辅助索引
    # ==========================================================

    def _build_aliases(self):
        """构建别名（用于模糊匹配）"""
        self._node_aliases.clear()
        for ntype, doc in self.node_index.items():
            if "/" in ntype:
                continue
            low_title = doc.title.lower().replace(" ", "")
            self._node_aliases[low_title] = ntype
            self._node_aliases[ntype.lower()] = ntype
        self._all_node_types = {k for k in self.node_index if "/" not in k}

    # ==========================================================
    # 查询 API
    # ==========================================================

    def lookup_node(self, node_type: str) -> Optional[NodeDoc]:
        """精确查找节点"""
        doc = self.node_index.get(node_type)
        if doc:
            return doc
        alias = self._node_aliases.get(node_type.lower().replace(" ", ""))
        return self.node_index.get(alias) if alias else None

    def lookup_vex(self, func_name: str) -> Optional[VexDoc]:
        """精确查找 VEX 函数"""
        return self.vex_index.get(func_name) or self.vex_index.get(func_name.lower())

    def lookup_hom(self, name: str) -> Optional[HomDoc]:
        """精确查找 HOM 类/方法"""
        return self.hom_index.get(name)

    _QUERY_STOP = frozenset({"the", "a", "an", "to", "on", "of", "in", "for", "with", "and", "or",
                             "by", "from", "into", "at", "node", "nodes", "sop", "houdini", "how", "use"})

    def _corpus(self) -> list:
        """检索语料：(类型, 名字, 文档, 名字小写, 标题小写, 标签小写, 描述小写, context, 弃用)。"""
        if getattr(self, "_corpus_cache", None) is None:
            items = []
            for d in self._unique_nodes():
                items.append(("node", d.node_type, d, d.node_type.lower(), (d.title or "").lower(),
                              (d.tags or "").lower(), (d.description or "").lower(), d.context, d.deprecated))
            for k, d in self.vex_index.items():
                items.append(("vex", k, d, k.lower(), "", (d.category or "").lower(),
                              (d.description or "").lower(), "vex", False))
            for k, d in self.hom_index.items():
                items.append(("hom", k, d, k.lower(), k.rsplit(".", 1)[-1].lower(), "",
                              (d.description or "").lower(), "hom", False))
            self._corpus_cache = items
        return self._corpus_cache

    def search(self, query: str, top_k: int = 5, **_kw) -> List[dict]:
        """按相关度检索节点 / VEX / HOM / 知识库。

        打分：名字或标题完全一致 > 名字前缀 > 名字包含整个查询 > 各个词分别命中（名字 > 标题 > 标签 > 描述），
        多词查询按命中比例折算。APEX 节点只有查询明确指向 APEX 时才出现；弃用节点与旧 COP 降权。
        Returns: [{"type": "node"/"vex"/"hom"/"knowledge", "name", "snippet", "score"}, ...]
        """
        ql = query.lower().strip()
        if not ql:
            return []
        qn = ql.replace(" ", "")
        toks = [t for t in re.findall(r"[a-z0-9_:<>.]+", ql) if len(t) >= 2 and t not in self._QUERY_STOP]
        want_apex = "apex" in ql or "::" in ql or "<" in ql
        scored = []
        for kind, name, d, nl, tl, tg, dl, ctx, dep in self._corpus():
            if ctx == "apex" and not want_apex:
                continue
            s = 0.0
            if nl == ql or (tl and tl.replace(" ", "") == qn):
                s = 100.0
            elif kind == "hom" and nl.endswith("." + ql):
                s = 80.0
            elif nl.startswith(ql):
                s = 50.0
            elif len(ql) >= 3 and ql in nl:
                s = 35.0
            hit = 0
            for t in toks:
                if t in nl:
                    s += 8
                elif tl and t in tl:
                    s += 6
                elif tg and t in tg:
                    s += 4
                elif t in dl:
                    s += 2
                else:
                    continue
                hit += 1
            if s <= 0:
                continue
            if len(toks) > 1:
                s *= 0.4 + 0.6 * hit / len(toks)
            if dep:
                s *= 0.5
            if ctx in ("cop2", "shop"):          # 旧 COP / 旧 SHOP 上下文
                s *= 0.6
            if kind == "node" and ctx == "sop":
                s *= 1.1
            scored.append((s, kind, name, d, ctx))
        scored.sort(key=lambda x: -x[0])
        fmt = {"node": self._fmt_node, "vex": self._fmt_vex, "hom": self._fmt_hom}
        # (显示分, 原始分, 结果)。显示分：完全一致≈1；只靠词命中时约 3 个词命中名字就到 1
        ranked, seen = [], set()
        for sc, k, n, d, ctx in scored:
            key = (k, n, ctx)
            if key in seen:                       # 同一节点的多个版本只留排名最前的一个
                continue
            seen.add(key)
            ranked.append((min(1.0, sc / 25.0), sc,
                           {"type": k, "name": n, "snippet": fmt[k](d), "score": min(1.0, sc / 25.0)}))
            if len(ranked) >= top_k:
                break
        # 知识库（Doc/*.txt）：中文、用法类问题主要靠它；分数压低，不压过名字 / 描述确实命中的文档
        for kr in self.search_knowledge(query, top_k=top_k):
            kr["score"] = round(kr["score"] * 0.35, 3)
            ranked.append((kr["score"], 0.0, kr))
        ranked.sort(key=lambda x: (-x[0], -x[1]))
        return [x[2] for x in ranked[:top_k]]

    # --- 格式化 ---

    @staticmethod
    def _fmt_node(d: NodeDoc) -> str:
        s = f"[doc] {d.title} ({d.context}/{d.node_type})" + ("（已弃用）" if d.deprecated else "")
        if d.description:
            s += f": {d.description[:120]}"
        if d.parameters:
            names = ", ".join(p[0] for p in d.parameters[:6])
            s += f"\n   Params: {names}"
        return s

    @staticmethod
    def _fmt_vex(d: VexDoc) -> str:
        s = f"[VEX] {d.name}"
        if d.signature:
            s += f": {d.signature}"
        elif d.description:
            s += f": {d.description[:120]}"
        return s

    @staticmethod
    def _fmt_hom(d: HomDoc) -> str:
        s = f"[HOM] {d.name}"
        if d.signature:
            s += f": {d.signature}"
        if d.description:
            s += f": {d.description[:120]}"
        return s


# ============================================================
# 全局单例
# ============================================================

_index_instance: Optional[HoudiniDocIndex] = None


def get_doc_index(help_dir: Optional[str] = None) -> HoudiniDocIndex:
    """获取全局文档索引实例（单例）"""
    global _index_instance
    if _index_instance is None:
        _index_instance = HoudiniDocIndex(help_dir)
    return _index_instance


