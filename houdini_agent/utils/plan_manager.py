# -*- coding: utf-8 -*-
"""Plan 模式的工具定义（OpenAI Function Calling 格式）：create_plan / update_plan_step / ask_question。
计划卡片的状态由 QML 控制器（ui_qml/mixins/plan_mixin.py）维护。"""


# ======================================================================
# Plan 工具定义（OpenAI Function Calling 格式）
# ======================================================================

PLAN_TOOL_CREATE = {
    "type": "function",
    "function": {
        "name": "create_plan",
        "description": (
            "Create a structured, engineering-grade execution plan for the user to review. "
            "The plan is displayed as an interactive card with DAG flow diagram. "
            "The user must confirm before execution begins.\n"
            "CRITICAL REQUIREMENTS:\n"
            "1. Every step MUST have depends_on set (even linear: step-2 depends_on step-1).\n"
            "2. Plans with 3+ steps MUST use phases for logical grouping.\n"
            "3. Each step needs detailed description with specific node paths, param names, values.\n"
            "4. steps.tools must list the exact Houdini tool names to use.\n"
            "5. depends_on drives the DAG layout — without it the flow diagram will be broken."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Plan title (concise, describes the goal)",
                },
                "overview": {
                    "type": "string",
                    "description": "Brief overview of the plan approach",
                },
                "complexity": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                    "description": "Overall complexity assessment",
                },
                "estimated_total_operations": {
                    "type": "integer",
                    "description": "Estimated total number of tool operations across all steps",
                },
                "phases": {
                    "type": "array",
                    "description": "REQUIRED for plans with 3+ steps. Group steps into logical phases. Each phase represents a logical stage (e.g., 'Phase 1: Base Setup'). All step IDs must be covered.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {
                                "type": "string",
                                "description": "Phase name, e.g. 'Phase 1: Base Geometry'",
                            },
                            "step_ids": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "List of step IDs belonging to this phase",
                            },
                        },
                        "required": ["name", "step_ids"],
                    },
                },
                "steps": {
                    "type": "array",
                    "description": "Ordered list of execution steps with detailed breakdown",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {
                                "type": "string",
                                "description": "Unique step ID, e.g. 'step-1'",
                            },
                            "title": {
                                "type": "string",
                                "description": "Short step title for display",
                            },
                            "description": {
                                "type": "string",
                                "description": "Detailed description including specific node paths, parameter names and values",
                            },
                            "sub_steps": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Atomic sub-operations within this step",
                            },
                            "tools": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Houdini tools to use in this step",
                            },
                            "depends_on": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "REQUIRED: IDs of steps this depends on. Must be set for every step except the first. Linear: [\"step-1\"] for step-2. Parallel branches share common ancestor.",
                            },
                            "expected_result": {
                                "type": "string",
                                "description": "Verifiable expected outcome after this step completes",
                            },
                            "risk": {
                                "type": "string",
                                "enum": ["low", "medium", "high"],
                                "description": "Risk level of this step",
                            },
                            "estimated_operations": {
                                "type": "integer",
                                "description": "Estimated number of tool operations in this step",
                            },
                            "fallback": {
                                "type": "string",
                                "description": "Fallback strategy if the primary approach fails",
                            },
                            "notes": {
                                "type": "string",
                                "description": "Technical notes or important considerations",
                            },
                        },
                        "required": ["id", "title", "description", "tools", "expected_result"],
                    },
                },
                "architecture": {
                    "type": "object",
                    "description": (
                        "REQUIRED: Describes the target Houdini node network architecture "
                        "that will be built/modified by this plan. This is the design blueprint, "
                        "NOT the execution steps. It shows what the final node graph looks like."
                    ),
                    "properties": {
                        "nodes": {
                            "type": "array",
                            "description": "All Houdini nodes in the target network",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {
                                        "type": "string",
                                        "description": "Unique node identifier (use the actual node name, e.g. 'grid1', 'mountain1')",
                                    },
                                    "label": {
                                        "type": "string",
                                        "description": "Display label (node type or descriptive name, e.g. 'Grid SOP', 'Mountain', 'Scatter')",
                                    },
                                    "type": {
                                        "type": "string",
                                        "enum": ["sop", "obj", "mat", "vop", "rop", "dop", "lop", "cop", "chop", "out", "subnet", "null", "other"],
                                        "description": "Houdini node category for visual styling",
                                    },
                                    "group": {
                                        "type": "string",
                                        "description": "Logical group name for visual grouping (e.g. 'Terrain', 'Scatter System', 'Materials')",
                                    },
                                    "is_new": {
                                        "type": "boolean",
                                        "description": "True if this node will be created by the plan; false if it already exists",
                                    },
                                    "params": {
                                        "type": "string",
                                        "description": "Key parameters to set (brief, e.g. 'Height=2, Noise=Perlin')",
                                    },
                                },
                                "required": ["id", "label", "type"],
                            },
                        },
                        "connections": {
                            "type": "array",
                            "description": "Connections between nodes (output → input)",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "from": {
                                        "type": "string",
                                        "description": "Source node ID",
                                    },
                                    "to": {
                                        "type": "string",
                                        "description": "Destination node ID",
                                    },
                                    "label": {
                                        "type": "string",
                                        "description": "Optional connection label (e.g. input index or semantic label like 'template')",
                                    },
                                },
                                "required": ["from", "to"],
                            },
                        },
                        "groups": {
                            "type": "array",
                            "description": "Visual grouping of nodes into logical sections",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": {
                                        "type": "string",
                                        "description": "Group display name (e.g. 'Terrain Generation', 'Scatter System')",
                                    },
                                    "node_ids": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                        "description": "Node IDs belonging to this group",
                                    },
                                    "color": {
                                        "type": "string",
                                        "description": "Optional hint color for the group (e.g. 'blue', 'green', 'purple')",
                                    },
                                },
                                "required": ["name", "node_ids"],
                            },
                        },
                    },
                    "required": ["nodes", "connections"],
                },
            },
            "required": ["title", "overview", "steps", "architecture"],
        },
    },
}

PLAN_TOOL_UPDATE_STEP = {
    "type": "function",
    "function": {
        "name": "update_plan_step",
        "description": (
            "Update the status of a plan step. Call this BEFORE starting a step "
            "(status='running') and AFTER completing it (status='done' or 'error'). "
            "This keeps the plan UI in sync with progress."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "step_id": {
                    "type": "string",
                    "description": "The step ID to update, e.g. 'step-1'",
                },
                "status": {
                    "type": "string",
                    "enum": ["running", "done", "error"],
                    "description": "New status for the step",
                },
                "result_summary": {
                    "type": "string",
                    "description": "Brief summary of what was done (for 'done') or what went wrong (for 'error')",
                },
            },
            "required": ["step_id", "status"],
        },
    },
}


PLAN_TOOL_ASK_QUESTION = {
    "type": "function",
    "function": {
        "name": "ask_question",
        "description": (
            "Ask the user clarifying questions before creating the plan. "
            "Use this when information is insufficient, ambiguous, or when multiple "
            "significantly different implementation approaches exist. "
            "Ask at most 1-2 key questions per call. Do not over-ask."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "questions": {
                    "type": "array",
                    "description": "List of questions to ask (max 2)",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {
                                "type": "string",
                                "description": "Unique question ID, e.g. 'q1'",
                            },
                            "prompt": {
                                "type": "string",
                                "description": "The question text to display",
                            },
                            "options": {
                                "type": "array",
                                "description": "Selectable options for this question",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "id": {
                                            "type": "string",
                                            "description": "Option ID",
                                        },
                                        "label": {
                                            "type": "string",
                                            "description": "Option display text",
                                        },
                                    },
                                    "required": ["id", "label"],
                                },
                            },
                            "allow_multiple": {
                                "type": "boolean",
                                "description": "If true, user can select multiple options (checkbox). Default false (radio).",
                            },
                            "allow_free_text": {
                                "type": "boolean",
                                "description": "If true, show a free text input for custom answer. Default false.",
                            },
                        },
                        "required": ["id", "prompt", "options"],
                    },
                },
            },
            "required": ["questions"],
        },
    },
}
