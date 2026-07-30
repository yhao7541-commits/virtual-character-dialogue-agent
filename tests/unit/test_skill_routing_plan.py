from app.agent.router import (
    plan_skill_calls,
    should_check_safety,
    should_search_memory,
    should_use_rag,
    should_write_memory,
)


def test_plan_skill_calls_includes_default_per_turn_skills() -> None:
    assert plan_skill_calls("你好", context={}) == [
        "character.get_profile",
        "memory.search",
        "safety.check",
    ]


def test_plan_skill_calls_adds_rag_only_for_rag_intent() -> None:
    assert plan_skill_calls("查一下角色资料", context={}) == [
        "character.get_profile",
        "memory.search",
        "rag.search",
        "safety.check",
    ]
    assert "rag.search" not in plan_skill_calls("不用查资料，直接聊", context={})


def test_skill_routing_predicates_are_conservative() -> None:
    assert should_search_memory("你好") is True
    assert should_check_safety("你好") is True
    assert should_write_memory("哈哈", "好的") is False
    assert should_write_memory("请记住：我希望回答直接、严谨。", "好的") is True


def test_world_location_question_routes_to_rag() -> None:
    assert should_use_rag("北境边城是什么地方？") is True


def test_memory_statement_that_mentions_character_does_not_route_to_rag() -> None:
    assert should_use_rag("请记住：我在做一个本地虚拟角色项目。") is False


def test_route_node_stores_plan_on_state() -> None:
    from app.agent.nodes import route_node

    state = route_node({"message": "查一下角色资料", "character": {"id": "character_001"}})

    assert state["skill_plan"] == [
        "character.get_profile",
        "memory.search",
        "rag.search",
        "safety.check",
    ]
    assert state["route"]["rag"] is True
