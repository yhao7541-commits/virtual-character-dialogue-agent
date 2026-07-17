def test_build_memory_context_orders_low_importance_before_high_importance() -> None:
    context_builder = _context_builder()

    context = context_builder.build_memory_context(
        always_load=["用户偏好高优先级固定记忆"],
        topics=[
            {"name": "高优先级", "content": "- 高优先级主题", "priority": 5},
            {"name": "低优先级", "content": "- 低优先级主题", "priority": 1},
        ],
    )

    assert context.index("低优先级主题") < context.index("高优先级主题")
    assert context.index("高优先级主题") < context.index("用户偏好高优先级固定记忆")


def test_build_memory_context_handles_empty_inputs() -> None:
    context = _context_builder().build_memory_context(always_load=[], topics=[])

    assert context == "【长期记忆】\n无可用记忆。"


def _context_builder():
    try:
        from app.memory import context_builder
    except ImportError as exc:
        raise AssertionError("app.memory.context_builder is missing") from exc
    return context_builder

